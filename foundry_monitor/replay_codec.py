"""Bounded streaming of the existing canonical v1 JSON representation.

The aggregate contract is the replay schema's 32 MiB/3,600-frame/10,000-row
limits plus the storage file's 64 MiB cap. No whole-document generic JSON tree
is parsed. Keys and scalars are limited to 2 KiB, reports to 2 MiB; every such
fragment still uses the storage strict decoder (including its node/depth cap).
Process rows are strict fragments of at most 16 KiB, validated before retaining.
Known schema objects/arrays are assembled explicitly, with bounded cardinality.
The complete reconstructed payload and derived report are validated separately.
"""
from __future__ import annotations

import json

from foundry_monitor.replay import (
    FRAME_FIELDS, MAX_BYTES, MAX_EVENTS, MAX_FRAMES, MAX_PROCESSES, PROCESS_FIELDS,
    STATUSES, STREAMS, SYSTEM_FIELDS, _validate_process_row, _validation_checkpoint,
)

CHUNK_BYTES = 64 * 1024
SCALAR_BYTES = 2048
ROW_BYTES = 16 * 1024
REPORT_BYTES = 2 * 1024 * 1024
_ROW_FIELDS = frozenset(PROCESS_FIELDS)


def checkpoint(cancel=None):
    if cancel is not None and cancel.is_set():
        raise InterruptedError('Incident operation cancelled before publication.')
    _validation_checkpoint()
    if cancel is not None and cancel.is_set():
        raise InterruptedError('Incident operation cancelled before publication.')


def canonical_chunks(value, *, cancel=None):
    """Same bytes as canonical json.dumps, without its aggregate C encoder call."""
    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, allow_nan=False,
                               separators=(',', ':'))
    markers = set()

    def tokens(item):
        if isinstance(item, dict) and set(item) == _ROW_FIELDS:
            # A C encode is bounded to one fully checked row, never a frame or
            # payload. Invalid row-shaped generic JSON takes the normal path.
            try:
                _validate_process_row(item)
            except (ValueError, TypeError):
                pass
            else:
                yield encoder.encode(item)
                return
        if isinstance(item, (dict, list, tuple)):
            marker = id(item)
            if marker in markers:
                raise ValueError('Circular JSON value.')
            markers.add(marker)
            try:
                if isinstance(item, dict):
                    # Valid incident/report object keys are strings. Preserve
                    # the generic encoder's semantics for other Python inputs.
                    if not all(isinstance(key, str) for key in item):
                        yield from encoder.iterencode(item, _one_shot=False)
                        return
                    yield '{'
                    for index, key in enumerate(sorted(item)):
                        if index:
                            yield ','
                        yield encoder.encode(key)
                        yield ':'
                        yield from tokens(item[key])
                    yield '}'
                else:
                    yield '['
                    for index, child in enumerate(item):
                        if index:
                            yield ','
                        yield from tokens(child)
                    yield ']'
            finally:
                markers.remove(marker)
        else:
            yield encoder.encode(item)

    pending = bytearray()
    checkpoint(cancel)
    try:
        for token in tokens(value):
            encoded = token.encode('utf-8', errors='strict')
            for offset in range(0, len(encoded), CHUNK_BYTES):
                part = encoded[offset:offset + CHUNK_BYTES]
                remaining = CHUNK_BYTES - len(pending)
                pending.extend(part[:remaining])
                if len(pending) == CHUNK_BYTES:
                    yield bytes(pending)
                    pending.clear()
                    checkpoint(cancel)
                pending.extend(part[remaining:])
        if pending:
            yield bytes(pending)
    except (TypeError, ValueError, UnicodeError, OverflowError, RecursionError) as error:
        raise ValueError('The incident is not bounded, valid UTF-8 JSON.') from error
    checkpoint(cancel)


class ChunkSource:
    """Small file-like adapter; never joins an entire canonical document."""

    def __init__(self, chunks):
        self.chunks = iter(chunks)
        self.pending = b''

    def read(self, size):
        if not self.pending:
            self.pending = next(self.chunks, b'')
        result, self.pending = self.pending[:size], self.pending[size:]
        return result


class IncidentReader:
    """Schema-aware JSON framing; strict fragment parsing accepts normal v1 JSON.

    Arbitrary key order, JSON whitespace and escaped keys/strings are accepted.
    Duplicate/unknown keys, overlong fragments, excessive nesting/cardinality,
    truncated input and trailing data are rejected before a payload is returned.
    """

    def __init__(self, stream, decode, *, max_bytes, max_depth, cancel=None):
        self.stream, self.decode = stream, decode
        self.max_bytes, self.max_depth, self.cancel = max_bytes, max_depth, cancel
        self.buffer, self.position, self.total, self.depth = b'', 0, 0, 0
        self.frame_bytes = 0

    def peek(self):
        if self.position == len(self.buffer):
            checkpoint(self.cancel)
            self.buffer = self.stream.read(CHUNK_BYTES)
            self.position = 0
            self.total += len(self.buffer)
            if self.total > self.max_bytes:
                raise ValueError('The incident exceeds the bounded file limit.')
        return self.buffer[self.position] if self.position < len(self.buffer) else None

    def take(self):
        value = self.peek()
        if value is None:
            raise ValueError('The incident contains truncated JSON.')
        self.position += 1
        return value

    def whitespace(self):
        while self.peek() in (9, 10, 13, 32):
            self.position += 1

    def expect(self, expected):
        self.whitespace()
        if self.take() != expected:
            raise ValueError('The incident contains invalid JSON structure.')

    def enter(self):
        self.depth += 1
        if self.depth > self.max_depth:
            raise ValueError('The incident exceeds the JSON nesting limit.')

    def fragment(self, limit=SCALAR_BYTES, *, scalar=False):
        self.whitespace()
        first = self.peek()
        if first is None or first in (44, 93, 125):
            raise ValueError('The incident contains a missing JSON value.')
        if scalar and first in (91, 123):
            raise ValueError('A schema scalar cannot contain an object or array.')
        data = bytearray()
        quoted = escaped = False
        nesting = 0
        done = False
        while not done:
            if self.peek() is None:
                if quoted or nesting:
                    raise ValueError('The incident contains truncated JSON.')
                break
            # Scan one bounded input buffer with local positions. Calling
            # peek/take for every byte dominated the original source profile.
            buffer, position, end = self.buffer, self.position, len(self.buffer)
            while position < end:
                value = buffer[position]
                if not quoted and not nesting and data and value in (9, 10, 13, 32, 44, 93, 125):
                    done = True
                    break
                position += 1
                # Preserve one separator: invalid `1 2` must not become `12`.
                if not quoted and value in (9, 10, 13, 32):
                    if data and data[-1] != 32:
                        if len(data) >= limit:
                            raise ValueError('The incident exceeds the JSON fragment limit.')
                        data.append(32)
                    continue
                if len(data) >= limit:
                    raise ValueError('The incident exceeds the JSON fragment limit.')
                data.append(value)
                if quoted:
                    if escaped:
                        escaped = False
                    elif value == 92:
                        escaped = True
                    elif value == 34:
                        quoted = False
                        if not nesting:
                            done = True
                            break
                elif value == 34:
                    quoted = True
                elif value in (91, 123):
                    nesting += 1
                    if self.depth + nesting > self.max_depth:
                        raise ValueError('The incident exceeds the JSON nesting limit.')
                elif value in (93, 125):
                    nesting -= 1
                    if nesting <= 0:
                        done = True
                        break
            self.position = position
        return self.decode(bytes(data))

    def scalar(self):
        return self.fragment(scalar=True)

    def object(self, fields, *, required=None):
        self.expect(123)
        self.enter()
        result = {}
        self.whitespace()
        if self.peek() == 125:
            self.take()
            self.depth -= 1
            if required:
                raise ValueError('Missing required incident fields.')
            return result
        while True:
            key = self.scalar()
            if not isinstance(key, str):
                raise ValueError('JSON object keys must be strings.')
            if key in result:
                raise ValueError('Duplicate JSON keys are not accepted.')
            if key not in fields:
                raise ValueError('Unexpected incident fields.')
            self.expect(58)
            result[key] = fields[key]()
            self.whitespace()
            separator = self.take()
            if separator == 125:
                self.depth -= 1
                if required is not None and not required <= result.keys():
                    raise ValueError('Missing required incident fields.')
                return result
            if separator != 44:
                raise ValueError('The incident contains invalid JSON structure.')

    def array(self, read_item, limit):
        self.expect(91)
        self.enter()
        result = []
        self.whitespace()
        if self.peek() == 93:
            self.take()
            self.depth -= 1
            return result
        while True:
            if len(result) >= limit:
                raise ValueError('The incident exceeds its array cardinality limit.')
            result.append(read_item())
            if len(result) % 256 == 0:
                checkpoint(self.cancel)
            self.whitespace()
            separator = self.take()
            if separator == 93:
                self.depth -= 1
                return result
            if separator != 44:
                raise ValueError('The incident contains invalid JSON structure.')

    def row(self):
        row = self.fragment(ROW_BYTES)
        _validate_process_row(row)
        return row

    def rows(self):
        seen = set()

        def unique_row():
            row = self.row()
            if row['pid'] in seen:
                raise ValueError('Invalid or duplicate PID.')
            seen.add(row['pid'])
            return row
        return self.array(unique_row, MAX_PROCESSES)

    def frame(self):
        data_fields = dict.fromkeys((*SYSTEM_FIELDS, 'reason', 'logical_cpus', 'truncated'), self.scalar)
        data_fields['quality'] = lambda: self.object(dict.fromkeys(SYSTEM_FIELDS, self.scalar))
        data_fields['rows'] = self.rows
        event_fields = dict.fromkeys(('kind', 'frame_id', 'previous_frame_id', 'pid',
                                     'identity', 'name', 'reason', 'metric'), self.scalar)
        fields = dict.fromkeys(('id', 'stream', 'sampled_at', 'recorded_at_utc', 'utc_source',
                               'source', 'status', 'complete', 'interval_ms'), self.scalar)
        fields['data'] = lambda: self.object(data_fields)
        fields['events'] = lambda: self.array(lambda: self.object(event_fields), MAX_EVENTS)
        frame = self.object(fields, required=FRAME_FIELDS)
        stream, status, data = frame['stream'], frame['status'], frame['data']
        if not isinstance(stream, str) or stream not in STREAMS or not isinstance(status, str) or status not in STATUSES:
            raise ValueError('Invalid frame stream/status.')
        expected = ({'reason'} if status in ('gap', 'error') else
                    {'rows', 'logical_cpus', 'truncated'} if stream == 'process' else {*SYSTEM_FIELDS, 'quality'})
        if set(data) != expected:
            raise ValueError('Invalid frame data fields.')
        if 'quality' in data and set(data['quality']) != set(SYSTEM_FIELDS):
            raise ValueError('Invalid metric quality.')
        self.frame_bytes += sum(len(chunk) for chunk in canonical_chunks(frame, cancel=self.cancel))
        if self.frame_bytes > MAX_BYTES:
            raise ValueError('Incident exceeds its byte limit.')
        return frame

    def payload(self):
        fields = dict.fromkeys(('schema', 'session_id', 'created_utc', 'selected_id', 'retention_seconds'), self.scalar)
        limit_keys = {'max_bytes', 'max_frames', 'max_processes'}
        fields['limits'] = lambda: self.object(dict.fromkeys(limit_keys, self.scalar), required=limit_keys)
        fields['frames'] = lambda: self.array(self.frame, MAX_FRAMES)
        return self.object(fields, required=set(fields))

    def document(self):
        fields = {'format': self.scalar, 'payload': self.payload,
                  'report': lambda: self.fragment(REPORT_BYTES), 'sha256': self.scalar}
        return self.object(fields, required=set(fields))

    def finish(self):
        self.whitespace()
        if self.peek() is not None:
            raise ValueError('The incident contains trailing JSON data.')
        checkpoint(self.cancel)

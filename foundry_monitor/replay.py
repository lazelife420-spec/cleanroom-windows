"""Bounded local evidence frames. Recorded observations are never live controls."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import heapq
import json
import math
import re
import threading
import time
from types import MappingProxyType
from uuid import uuid4

SCHEMA = 'shadow-state/replay-v1'
MAX_BYTES = 32 * 1024 * 1024
MAX_FRAMES = 3600
MAX_PROCESSES = 10_000
MAX_EVENTS = 256
STREAMS = frozenset(('process', 'system'))
STATUSES = frozenset(('ok', 'partial', 'error', 'unavailable', 'gap'))
GAP_REASONS = frozenset(('paused', 'resumed', 'collection_stopped', 'missed_samples'))
QUALITY = frozenset(('ok', 'baseline', 'reset', 'unavailable', 'gap'))
PROCESS_STATES = frozenset(('running', 'sleeping', 'disk-sleep', 'stopped', 'tracing-stop', 'zombie',
                           'dead', 'wake-kill', 'waking', 'idle', 'locked', 'waiting', 'parked', 'Unavailable'))
SYSTEM_FIELDS = ('cpu_percent', 'ram_percent', 'ram_used', 'ram_total', 'disk_read_bps',
                 'disk_write_bps', 'net_recv_bps', 'net_sent_bps', 'gpu_percent', 'gpu_memory_percent')
RATE_FIELDS = ('cpu_percent', 'read_bps', 'write_bps')
PROCESS_FIELDS = ('pid', 'ppid', 'name', 'created', 'native_created', 'identity', 'identity_quality',
                  'status', 'cpu_percent', 'rss', 'read_bps', 'write_bps', 'num_threads', 'num_handles', 'rate_quality')
FRAME_FIELDS = frozenset(('id', 'stream', 'sampled_at', 'recorded_at_utc', 'utc_source', 'source',
                          'status', 'interval_ms', 'complete', 'data', 'events'))
SOURCES = frozenset(('Windows native', 'psutil fallback', 'Process sampler', 'System counters', 'Collection status'))
LIMITATIONS = (
    'These are sampled observations. Correlation does not establish causation.',
    'Process I/O transfer rates are not physical-disk attribution. Network and GPU usage have no process attribution here.',
    'CPU is a share of total logical CPU capacity. RSS is working-set memory; shared pages can be counted more than once.',
    'Lifecycle events describe observation boundaries, not exact process start or exit times. Short-lived processes may be missed.',
    'Executable paths, usernames, arguments, environment, endpoints and memory contents are excluded from replay.',
)


def _number(value, *, integer=False, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite or value < 0 or (integer and not isinstance(value, int)):
        return None
    return None if maximum is not None and value > maximum else value


def _text(value, limit=96):
    value = str(value or '')[:limit]
    return value if value.isprintable() else ''.join(c for c in value if c.isprintable())


def _name(value):
    # OS process names should already be basenames; never retain a supplied path.
    return _text(str(value or 'Unavailable').replace('\\', '/').rsplit('/', 1)[-1]) or 'Unavailable'


def _utc(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError('Invalid UTC timestamp.')
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError as error:
        raise ValueError('Invalid UTC timestamp.') from error
    if stamp.utcoffset() != timedelta(0):
        raise ValueError('An explicit UTC timestamp is required.')
    return stamp.isoformat()


def _encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')


def _identity(row, frame_id):
    pid = row['pid']
    native = row.get('native_created')
    created = row.get('created')
    if isinstance(native, int) and not isinstance(native, bool) and 0 < native <= 2**63 - 1:
        return f'native:{pid}:{native}', 'native'
    if _number(created) is not None and created > 0:
        return f'created:{pid}:{created:.17g}', 'created'
    return f'unknown:{frame_id}:{pid}', 'unknown'


def frame_summary(frame):
    """Small metadata for painting a timeline without repeatedly decoding rows."""
    data = frame['data']
    result = {key: data.get(key) if frame['stream'] == 'system' else None for key in SYSTEM_FIELDS}
    rows = data.get('rows', [])
    result['process_count'] = len(rows) if frame['stream'] == 'process' and 'rows' in data else None
    result['max_process_cpu_percent'] = max((row['cpu_percent'] for row in rows
                                            if row['cpu_percent'] is not None), default=None)
    result['interval_ms'] = frame['interval_ms']
    result['event_counts'] = {kind: sum(event['kind'] == kind for event in frame['events'])
                              for kind in ('first_observed', 'no_longer_observed', 'counter_reset', 'collection_gap')}
    references = {}
    for event in frame['events']:
        if event['kind'] in ('first_observed', 'no_longer_observed'):
            counts = references.setdefault(event['previous_frame_id'], {'first_observed': 0, 'no_longer_observed': 0})
            counts[event['kind']] += 1
    result['lifecycle_references'] = references
    result['events_limited'] = len(frame['events']) == MAX_EVENTS
    return result


@dataclass(frozen=True)
class Frame:
    id: str
    stream: str
    sampled_at: float
    recorded_at_utc: str
    status: str
    summary: object
    complete: bool
    source: str
    interval_ms: int
    _encoded: bytes

    @classmethod
    def from_dict(cls, frame, *, encoded_data=None):
        summary = frame_summary(frame)
        summary['event_counts'] = MappingProxyType(summary['event_counts'])
        summary['lifecycle_references'] = MappingProxyType({key: MappingProxyType(value)
                                                           for key, value in summary['lifecycle_references'].items()})
        if encoded_data is None:
            encoded = _encoded(frame)
        else:
            # Worker-owned, canonical privacy-allowlisted process data. The
            # frame envelope and lifecycle evidence still belong to the ring.
            # Split the sorted envelope at its actual data key, never search or
            # substitute inside an arbitrary string supplied by a process.
            keys = sorted(frame)
            encoded = b'{' + b','.join(_encoded(key) + b':' +
                (encoded_data if key == 'data' else _encoded(frame[key])) for key in keys) + b'}'
        return cls(*(frame[key] for key in ('id', 'stream', 'sampled_at', 'recorded_at_utc', 'status')),
                   MappingProxyType(summary), frame['complete'], frame['source'],
                   frame['interval_ms'], encoded)

    @property
    def byte_size(self):
        return len(self._encoded)

    def decode(self):
        return json.loads(self._encoded)


def _process_binding(result):
    return (result.get('sampled_at'), result.get('recorded_at_utc'), result.get('source'),
            result.get('logical_cpus'), bool(result.get('truncated')), bool(result.get('cancelled')),
            bool(result.get('error')), bool(result.get('cached')))


def _process_signatures(rows):
    return tuple((row.get('pid'), row.get('created'), row.get('native_created')) if isinstance(row, dict) else None
                 for row in rows[:MAX_PROCESSES])


@dataclass
class PreparedProcess:
    """One worker-produced snapshot, privately owned until a single GUI claim."""
    _source_rows: object
    _binding: tuple
    _signatures: tuple
    _rows: list
    _resets: tuple
    _raw_count: int
    _invalid: bool
    _encoded_data: bytes | None
    _claimed: bool = False

    def claim(self, result):
        raw = result.get('rows', [])
        if (self._claimed or result.get('rows') is not self._source_rows or
                _process_binding(result) != self._binding or len(raw) != self._raw_count or
                _process_signatures(raw) != self._signatures):
            raise ValueError('Prepared process data is consumed or belongs to a different observation.')
        self._claimed = True
        rows, resets, invalid, encoded_data = self._rows, self._resets, self._invalid, self._encoded_data
        self._rows, self._source_rows, self._signatures = [], None, ()
        self._encoded_data = None
        return rows, resets, invalid, self._raw_count, encoded_data


def prepare_process(result):
    """Normalize expensive metadata on the existing process query worker.

    No ring, QObject, sampler input, persistence or lifecycle state is mutated.
    The returned object transfers its fresh private rows once at GUI commit.
    """
    if result.get('cached'):
        return None
    raw = result.get('rows', [])
    if not isinstance(raw, (list, tuple)):
        raise ValueError('Process rows must be a list.')
    signatures = _process_signatures(raw)
    rows, pids, resets = [], set(), []
    invalid = False
    on_worker = threading.current_thread() is not threading.main_thread()
    for row_index, item in enumerate(raw[:MAX_PROCESSES]):
        if on_worker and row_index and row_index % 500 == 0:
            time.sleep(.0005)
        if not isinstance(item, dict):
            invalid = True
            continue
        pid = _number(item.get('pid'), integer=True, maximum=0xffffffff)
        if pid is None or pid in pids:
            invalid = True
            continue
        pids.add(pid)
        state = item.get('status')
        row = {'pid': pid, 'ppid': _number(item.get('ppid'), integer=True, maximum=0xffffffff),
               'name': _name(item.get('name')), 'created': _number(item.get('created')),
               'native_created': _number(item.get('native_created'), integer=True, maximum=2**63 - 1),
               'status': state if isinstance(state, str) and state in PROCESS_STATES else 'Unavailable'}
        row['identity'], row['identity_quality'] = _identity(row, '')
        for field in ('cpu_percent', 'rss', 'read_bps', 'write_bps', 'num_threads', 'num_handles'):
            row[field] = _number(item.get(field), maximum=100 if field == 'cpu_percent' else 2**63 - 1)
        supplied = item.get('rate_quality') if isinstance(item.get('rate_quality'), dict) else {}
        row['rate_quality'] = {}
        for field in RATE_FIELDS:
            quality = supplied.get(field)
            if quality not in QUALITY:
                quality = 'ok' if row[field] is not None else 'unavailable'
            if quality != 'ok':
                row[field] = None
            elif row[field] is None:
                quality = 'unavailable'
            row['rate_quality'][field] = quality
            if quality == 'reset' and len(resets) < MAX_EVENTS:
                resets.append((len(rows), field))
        rows.append(row)
    # Known generation identities are already final. Preparing their bytes on
    # the collection worker avoids reserializing every numeric field on the GUI
    # thread. Unknown identities and collection gaps use the ordinary encoding
    # path after the ring has assigned its frame ID and rebaselined rates.
    logical_cpus = _number(result.get('logical_cpus'), integer=True, maximum=65536) or 1
    truncated = bool(result.get('truncated') or len(raw) > MAX_PROCESSES)
    data = {'rows': rows, 'logical_cpus': logical_cpus, 'truncated': truncated}
    if not all(row['identity_quality'] != 'unknown' for row in rows):
        encoded_data = None
    elif len(rows) <= 500 or not on_worker:
        encoded_data = _encoded(data)
    else:
        row_chunks = []
        for start in range(0, len(rows), 500):
            row_chunks.append(json.dumps(rows[start:start + 500], sort_keys=True, separators=(',', ':'),
                                         ensure_ascii=False, allow_nan=False)[1:-1].encode('utf-8'))
            if start + 500 < len(rows):
                time.sleep(.0005)
        encoded_data = (
            b'{"logical_cpus":' + _encoded(logical_cpus)
            + b',"rows":[' + b','.join(row_chunks)
            + b'],"truncated":' + _encoded(truncated) + b'}'
        )
    return PreparedProcess(result.get('rows'), _process_binding(result), signatures, rows,
                           tuple(resets), len(raw), invalid, encoded_data)


@dataclass(frozen=True)
class IncidentCapture:
    """Cheap immutable ownership of frames; materialize only on the IO worker."""
    frames: tuple
    session_id: str
    created_utc: str
    selected_id: str
    retention_seconds: int
    max_bytes: int
    max_frames: int

    def materialize(self, *, cancel=None):
        frames = []
        for frame in self.frames:
            _validation_checkpoint(cancel)
            frames.append(frame.decode())
        retained_ids = {frame['id'] for frame in frames}
        for frame in frames:
            frame['events'] = [event for event in frame['events']
                               if event.get('previous_frame_id', frame['id']) in retained_ids]
        return validate_incident({'schema': SCHEMA, 'session_id': self.session_id, 'created_utc': self.created_utc,
            'selected_id': self.selected_id, 'retention_seconds': self.retention_seconds,
            'limits': {'max_bytes': self.max_bytes, 'max_frames': self.max_frames, 'max_processes': MAX_PROCESSES},
            'frames': frames}, cancel=cancel)


class ReplayBuffer:
    """GUI-thread-owned compact ring. No IO, extra sampler, timer or Qt dependency."""
    def __init__(self, retention_seconds=300, max_bytes=MAX_BYTES, max_frames=MAX_FRAMES,
                 clock=time.monotonic, utc_clock=None):
        if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or not 1024 <= max_bytes <= MAX_BYTES:
            raise ValueError('Replay byte limit must be between 1 KiB and 32 MiB.')
        if not isinstance(max_frames, int) or isinstance(max_frames, bool) or not 1 <= max_frames <= MAX_FRAMES:
            raise ValueError('Replay frame limit must be between 1 and 3600.')
        self.clock = clock
        self._anchor = float(clock())
        self._utc_anchor = (utc_clock or (lambda: datetime.now(timezone.utc)))()
        self.created_utc = _utc(self._utc_anchor.isoformat())
        self.session_id = uuid4().hex
        self.max_bytes, self.max_frames = max_bytes, max_frames
        self.frames = deque()
        self.bytes_used = self.evicted_frames = self.rejected_frames = self.sequence = 0
        self._last_at = {}
        self._lineage = None
        self._rebaseline = set()
        self.set_retention(retention_seconds)

    def set_retention(self, seconds):
        if not isinstance(seconds, int) or isinstance(seconds, bool) or not 30 <= seconds <= 3600:
            raise ValueError('Replay retention must be 30–3600 seconds.')
        self.retention_seconds = seconds
        self._trim()

    def _trim(self):
        newest = max((frame.sampled_at for frame in self.frames), default=0)
        while self.frames and (self.frames[0].sampled_at < newest - self.retention_seconds or
                               self.bytes_used > self.max_bytes or len(self.frames) > self.max_frames):
            removed = self.frames.popleft()
            self.bytes_used -= removed.byte_size
            self.evicted_frames += 1

    def get(self, frame_id):
        return next((frame for frame in self.frames if frame.id == frame_id), None)

    def _base(self, stream, result, interval_ms):
        if stream not in STREAMS:
            raise ValueError('Unknown replay stream.')
        if not isinstance(interval_ms, int) or isinstance(interval_ms, bool) or not 250 <= interval_ms <= 10_000:
            raise ValueError('Sampling interval must be 250–10000 ms.')
        at = _number(result.get('sampled_at'), maximum=10_000_000_000)
        if at is None:
            raise ValueError('A finite monotonic capture timestamp is required.')
        if at <= self._last_at.get(stream, float('-inf')) or result.get('cached'):
            self.rejected_frames += 1
            return None
        self.sequence += 1
        captured = result.get('recorded_at_utc')
        try:
            stamp = _utc(captured)
            utc_source = 'captured'
        except ValueError:
            stamp = (self._utc_anchor + timedelta(seconds=at - self._anchor)).isoformat()
            utc_source = 'anchored'
        source = result.get('source')
        source = source if isinstance(source, str) and source in SOURCES else 'Process sampler' if stream == 'process' else 'System counters'
        return {'id': f'{self.session_id}:{self.sequence}', 'stream': stream, 'sampled_at': float(at),
                'recorded_at_utc': stamp, 'utc_source': utc_source, 'source': source, 'status': 'ok',
                'interval_ms': interval_ms, 'complete': True, 'data': {}, 'events': []}

    def _append(self, frame, *, encoded_data=None):
        value = Frame.from_dict(frame, encoded_data=encoded_data)
        if value.byte_size > self.max_bytes:
            self.rejected_frames += 1
            self._lineage = None
            self._rebaseline.add(frame['stream'])
            return None
        self._last_at[frame['stream']] = frame['sampled_at']
        # Two independent samplers can arrive out of capture-time order.
        if self.frames and value.sampled_at < self.frames[-1].sampled_at:
            self.frames = deque(sorted((*self.frames, value), key=lambda item: (item.sampled_at, int(item.id.rsplit(':', 1)[1]))))
        else:
            self.frames.append(value)
        self.bytes_used += value.byte_size
        self._trim()
        return value

    def _has_gap(self, frame):
        previous = self._last_at.get(frame['stream'])
        return (frame['stream'] in self._rebaseline or previous is not None and
                frame['sampled_at'] - previous > max(3.0, frame['interval_ms'] / 1000 * 3))

    def mark_gap(self, stream, reason='paused'):
        if reason not in GAP_REASONS:
            raise ValueError('Unknown collection gap reason.')
        at = max(float(self.clock()), self._last_at.get(stream, 0) + .000001)
        frame = self._base(stream, {'sampled_at': at, 'source': 'Collection status'}, 1000)
        frame.update(status='gap', complete=False, data={'reason': reason},
                     events=[{'kind': 'collection_gap', 'frame_id': frame['id'], 'reason': reason}])
        self._rebaseline.add(stream)
        if stream == 'process':
            self._lineage = None
        return self._append(frame)

    def add_error(self, stream, error='', *, sampled_at=None, recorded_at_utc=None, interval_ms=1000):
        # Raw OS errors may contain paths or endpoint text. Never retain them.
        frame = self._base(stream, {'sampled_at': self.clock() if sampled_at is None else sampled_at,
                                   'recorded_at_utc': recorded_at_utc, 'source': 'Collection status'}, interval_ms)
        if frame is None:
            return None
        frame.update(status='error', complete=False, data={'reason': 'collection_failed'})
        self._rebaseline.add(stream)
        if stream == 'process':
            self._lineage = None
        return self._append(frame)

    def add_process(self, result, interval_ms=1000, prepared=None):
        frame = self._base('process', result, interval_ms)
        if frame is None:
            return None
        gap = self._has_gap(frame)
        if gap:
            self._lineage = None
            frame['events'].append({'kind': 'collection_gap', 'frame_id': frame['id'], 'reason': 'missed_samples'})
        prepared = prepare_process(result) if prepared is None else prepared
        if not isinstance(prepared, PreparedProcess):
            raise ValueError('Process preparation must come from the local query worker.')
        rows, resets, invalid, raw_count, encoded_data = prepared.claim(result)
        for row in rows:
            if row['identity_quality'] == 'unknown':
                row['identity'] = f"unknown:{frame['id']}:{row['pid']}"
            if gap:
                for field in RATE_FIELDS:
                    row[field], row['rate_quality'][field] = None, 'gap'
        if not gap:
            for row_index, field in resets:
                row = rows[row_index]
                frame['events'].append({'kind': 'counter_reset', 'frame_id': frame['id'],
                    'pid': row['pid'], 'identity': row['identity'], 'name': row['name'], 'metric': field})
        truncated = bool(result.get('truncated') or raw_count > MAX_PROCESSES)
        complete = not (truncated or invalid or result.get('cancelled') or result.get('error'))
        frame.update(complete=complete, status='ok' if complete else 'partial',
                     data={'rows': rows, 'logical_cpus': _number(result.get('logical_cpus'), integer=True, maximum=65536) or 1,
                           'truncated': truncated})
        known = {row['identity']: {key: row[key] for key in ('pid', 'identity_quality', 'name')}
                 for row in rows if row['identity_quality'] != 'unknown'}
        current_unknown = {row['pid'] for row in rows if row['identity_quality'] == 'unknown'}
        if self._lineage is not None:
            _, previous, previous_unknown, previous_source = self._lineage
            previous_quality = {row['pid']: row['identity_quality'] for row in previous.values()}
            previous_quality.update(dict.fromkeys(previous_unknown, 'unknown'))
            changed_quality = any(row['pid'] in previous_quality and
                                  previous_quality[row['pid']] != row['identity_quality'] for row in rows)
            if previous_source != frame['source'] or changed_quality:
                # A different provider/identity representation is a new
                # observation baseline, never evidence of launch or exit.
                self._lineage = None
        if complete and self._lineage is not None:
            previous_id, previous, previous_unknown, _ = self._lineage
            for kind, identities, source in (('first_observed', known.keys() - previous.keys(), known),
                                             ('no_longer_observed', previous.keys() - known.keys(), previous)):
                for identity in sorted(identities):
                    if len(frame['events']) >= MAX_EVENTS:
                        break
                    row = source[identity]
                    if row['pid'] in (previous_unknown if kind == 'first_observed' else current_unknown):
                        continue
                    frame['events'].append({'kind': kind, 'frame_id': frame['id'], 'previous_frame_id': previous_id,
                                            'pid': row['pid'], 'identity': identity, 'name': row['name']})
        self._lineage = (frame['id'], known, current_unknown, frame['source']) if complete else None
        self._rebaseline.discard('process')
        return self._append(frame, encoded_data=encoded_data if not gap else None)

    def add_system(self, snapshot, interval_ms=1000):
        frame = self._base('system', snapshot, interval_ms)
        if frame is None:
            return None
        gap = self._has_gap(frame)
        if gap:
            frame['events'].append({'kind': 'collection_gap', 'frame_id': frame['id'], 'reason': 'missed_samples'})
        data = {}
        for field in SYSTEM_FIELDS:
            value = _number(snapshot.get(field), maximum=100 if field.endswith('_percent') else 2**63 - 1)
            if gap and (field == 'cpu_percent' or field.endswith('_bps')):
                value = None
            data[field] = value
        supplied = snapshot.get('quality') if isinstance(snapshot.get('quality'), dict) else {}
        data['quality'] = {}
        for field in SYSTEM_FIELDS:
            quality = 'gap' if gap and (field == 'cpu_percent' or field.endswith('_bps')) else supplied.get(field)
            if quality not in QUALITY:
                quality = 'ok' if data[field] is not None else 'unavailable'
            if quality != 'ok':
                data[field] = None
            elif data[field] is None:
                quality = 'unavailable'
            data['quality'][field] = quality
        present = any(data[key] is not None for key in SYSTEM_FIELDS)
        complete = not snapshot.get('error') and all(data[key] is not None for key in SYSTEM_FIELDS[:8])
        frame.update(data=data, complete=bool(complete), status='ok' if complete else 'partial' if present else 'unavailable')
        self._rebaseline.discard('system')
        return self._append(frame)

    def analyze(self, frame_id):
        chosen = self.get(frame_id)
        if chosen is None:
            raise ValueError('The selected frame is no longer retained.')
        context = max((frame for frame in self.frames if frame.stream == 'process' and
                       frame.sampled_at <= chosen.sampled_at), key=lambda frame: frame.sampled_at, default=None)
        selected = [chosen.decode()]
        if context is not None and context.id != chosen.id:
            selected.append(context.decode())
        return _analyze(selected, frame_id)

    def capture(self, start_at=None, end_at=None, selected_id=None):
        frames = tuple(frame for frame in self.frames
                  if (start_at is None or frame.sampled_at >= start_at) and
                  (end_at is None or frame.sampled_at <= end_at))
        if not frames:
            raise ValueError('No retained frames exist in the selected interval.')
        if selected_id is None:
            selected_id = frames[-1].id
        if not any(frame.id == selected_id for frame in frames):
            raise ValueError('The selected frame is not retained in the incident interval.')
        return IncidentCapture(frames, self.session_id, self.created_utc, selected_id,
                               self.retention_seconds, self.max_bytes, self.max_frames)

    def incident(self, start_at=None, end_at=None, selected_id=None):
        return self.capture(start_at, end_at, selected_id).materialize()


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _validation_checkpoint(cancel=None):
    """Let Qt acquire the GIL during bounded background evidence validation."""
    if cancel is not None and cancel.is_set():
        raise InterruptedError('Incident operation cancelled before publication.')
    if threading.current_thread() is not threading.main_thread():
        # A zero-duration Windows yield can let this worker immediately retake
        # the GIL before Qt's waiting callback is runnable. A positive wait gives
        # that callback a scheduling opportunity without changing validation.
        time.sleep(.001)
    if cancel is not None and cancel.is_set():
        raise InterruptedError('Incident operation cancelled before publication.')


def _validate_process_row(row, frame_id=None):
    """Validate a bounded row before retaining it; defer only unknown frame binding."""
    _require(isinstance(row, dict) and set(row) == set(PROCESS_FIELDS), 'Unexpected process fields.')
    pid = _number(row['pid'], integer=True, maximum=0xffffffff)
    _require(pid is not None, 'Invalid process PID.')
    for field in ('ppid', 'native_created'):
        _require(row[field] is None or _number(row[field], integer=True,
                 maximum=0xffffffff if field == 'ppid' else 2**63 - 1) is not None, 'Invalid process identity number.')
    for field in ('created', 'cpu_percent', 'rss', 'read_bps', 'write_bps', 'num_threads', 'num_handles'):
        _require(row[field] is None or _number(row[field], maximum=100 if field == 'cpu_percent' else 2**63 - 1)
                 is not None, 'Invalid process counter.')
    _require(isinstance(row['name'], str) and row['name'] == _name(row['name']) and
             isinstance(row['status'], str) and row['status'] in PROCESS_STATES, 'Unsafe process text.')
    identity, quality = _identity(row, frame_id)
    if frame_id is None and quality == 'unknown':
        _require(row['identity_quality'] == 'unknown' and isinstance(row['identity'], str) and
                 re.fullmatch(r'unknown:[0-9a-f]{32}:[1-9][0-9]{0,12}:' + str(pid), row['identity']),
                 'Invalid unbound process identity.')
    else:
        _require((row['identity'], row['identity_quality']) == (identity, quality), 'Process identity mismatch.')
    _validate_quality(row['rate_quality'], RATE_FIELDS, row)
    return pid


def validate_incident(payload, *, cancel=None):
    """Strict bounded, data-only schema. No object deserialization or paths."""
    _require(isinstance(payload, dict) and set(payload) == {'schema', 'session_id', 'created_utc', 'selected_id',
             'retention_seconds', 'limits', 'frames'}, 'Unexpected incident fields.')
    _require(payload['schema'] == SCHEMA, 'Unsupported replay schema.')
    session = payload['session_id']
    _require(isinstance(session, str) and re.fullmatch('[0-9a-f]{32}', session), 'Invalid session identity.')
    _utc(payload['created_utc'])
    retention = payload['retention_seconds']
    _require(isinstance(retention, int) and not isinstance(retention, bool) and 30 <= retention <= 3600, 'Invalid retention.')
    limits = payload['limits']
    _require(isinstance(limits, dict) and set(limits) == {'max_bytes', 'max_frames', 'max_processes'}, 'Invalid limits.')
    _require(all(isinstance(value, int) and not isinstance(value, bool) for value in limits.values()), 'Invalid limit types.')
    _require(1024 <= limits['max_bytes'] <= MAX_BYTES and 1 <= limits['max_frames'] <= MAX_FRAMES and
             limits['max_processes'] == MAX_PROCESSES, 'Unsafe incident limits.')
    frames = payload['frames']
    _require(isinstance(frames, list) and 1 <= len(frames) <= limits['max_frames'], 'Invalid frame count.')
    ids, last = set(), {}
    last_position = None
    encoded_bytes = 0
    for frame in frames:
        _validation_checkpoint(cancel)
        _require(isinstance(frame, dict) and set(frame) == FRAME_FIELDS, 'Unexpected frame fields.')
        fid, stream = frame['id'], frame['stream']
        _require(isinstance(fid, str) and re.fullmatch(re.escape(session) + r':[1-9][0-9]{0,12}', fid) and fid not in ids,
                 'Invalid or duplicate frame identity.')
        ids.add(fid)
        _require(isinstance(stream, str) and stream in STREAMS, 'Invalid stream.')
        at = _number(frame['sampled_at'], maximum=10_000_000_000)
        _require(at is not None and at > last.get(stream, float('-inf')), 'Invalid or repeated stream time.')
        position = at, int(fid.rsplit(':', 1)[1])
        _require(last_position is None or position > last_position, 'Frames are not in global capture-time order.')
        last_position = position
        last[stream] = at
        _utc(frame['recorded_at_utc'])
        _require(frame['utc_source'] in ('captured', 'anchored') and isinstance(frame['source'], str) and
                 frame['source'] in SOURCES, 'Invalid observation source.')
        _require(isinstance(frame['status'], str) and frame['status'] in STATUSES and
                 isinstance(frame['complete'], bool), 'Invalid collection status.')
        _require(frame['complete'] == (frame['status'] == 'ok'), 'Collection status contradicts completeness.')
        _require(isinstance(frame['interval_ms'], int) and not isinstance(frame['interval_ms'], bool) and
                 250 <= frame['interval_ms'] <= 10_000, 'Invalid sampling interval.')
        data = frame['data']
        _require(isinstance(data, dict), 'Invalid frame data.')
        if frame['status'] in ('gap', 'error'):
            _require(not frame['complete'] and set(data) == {'reason'} and isinstance(data['reason'], str) and
                     data['reason'] in (GAP_REASONS if frame['status'] == 'gap' else ('collection_failed',)), 'Invalid gap/error.')
        elif stream == 'process':
            _require(set(data) == {'rows', 'logical_cpus', 'truncated'} and isinstance(data['truncated'], bool), 'Invalid process data.')
            _require(_number(data['logical_cpus'], integer=True, maximum=65536) not in (None, 0), 'Invalid CPU count.')
            rows = data['rows']
            _require(isinstance(rows, list) and len(rows) <= MAX_PROCESSES, 'Invalid process row count.')
            pids = set()
            for row_index, row in enumerate(rows):
                if row_index and row_index % 256 == 0:
                    _validation_checkpoint(cancel)
                pid = _validate_process_row(row, fid)
                _require(pid not in pids, 'Invalid or duplicate PID.')
                pids.add(pid)
            _require(not (frame['complete'] and data['truncated']), 'A truncated inventory cannot be complete.')
        else:
            _require(set(data) == {*SYSTEM_FIELDS, 'quality'}, 'Unexpected system fields.')
            for field in SYSTEM_FIELDS:
                _require(data[field] is None or _number(data[field], maximum=100 if field.endswith('_percent') else 2**63 - 1)
                         is not None, 'Invalid system counter.')
            _validate_quality(data['quality'], SYSTEM_FIELDS, data)
        events = frame['events']
        _require(isinstance(events, list) and len(events) <= MAX_EVENTS, 'Invalid event count.')
        for event in events:
            _require(isinstance(event, dict) and {'kind', 'frame_id'} <= set(event) <=
                     {'kind', 'frame_id', 'previous_frame_id', 'pid', 'identity', 'name', 'reason', 'metric'}, 'Invalid event fields.')
            _require(event['frame_id'] == fid and event['kind'] in ('first_observed', 'no_longer_observed',
                     'counter_reset', 'collection_gap'), 'Invalid event identity.')
            _require(all(isinstance(value, (str, int)) and not isinstance(value, bool) and len(str(value)) <= 160
                         for value in event.values()), 'Invalid event value.')
            if event['kind'] == 'collection_gap':
                _require(set(event) == {'kind', 'frame_id', 'reason'} and event['reason'] in GAP_REASONS, 'Invalid gap event.')
            else:
                required = {'kind', 'frame_id', 'pid', 'identity', 'name',
                            'metric' if event['kind'] == 'counter_reset' else 'previous_frame_id'}
                _require(set(event) == required and _number(event['pid'], integer=True, maximum=0xffffffff) is not None
                         and event['name'] == _name(event['name']), 'Invalid process event.')
                if event['kind'] == 'counter_reset':
                    _require(event['metric'] in RATE_FIELDS, 'Invalid reset metric.')
                else:
                    _require(re.fullmatch(re.escape(session) + r':[1-9][0-9]{0,12}', event['previous_frame_id']), 'Invalid lifecycle reference.')
        encoded_bytes += len(_encoded(frame))
        _require(encoded_bytes <= limits['max_bytes'], 'Incident exceeds its byte limit.')
    _require(isinstance(payload['selected_id'], str) and payload['selected_id'] in ids,
             'The selected frame is not retained in the incident.')
    _require(frames[-1]['sampled_at'] - frames[0]['sampled_at'] <= retention, 'Frames exceed declared retention.')
    _validate_events(frames, cancel=cancel)
    _validation_checkpoint(cancel)
    # This is exactly the canonical payload byte length: the empty frames
    # brackets stay in the envelope; insert frame bytes and inter-frame commas.
    # Avoid an aggregate 32 MiB encoding while retaining the identical limit.
    payload_bytes = len(_encoded(dict(payload, frames=[]))) + encoded_bytes + max(0, len(frames) - 1)
    _require(payload_bytes <= MAX_BYTES + 4096, 'Incident exceeds the payload limit.')
    _validation_checkpoint(cancel)
    return payload


def _validate_quality(quality, fields, values):
    _require(isinstance(quality, dict) and set(quality) == set(fields), 'Invalid metric quality fields.')
    for field in fields:
        _require(isinstance(quality[field], str) and quality[field] in QUALITY, 'Invalid metric quality.')
        _require((quality[field] == 'ok') == (values[field] is not None), 'Metric quality contradicts its value.')


def _validate_events(frames, *, cancel=None):
    """Imported lifecycle assertions need their actual supporting snapshots."""
    previous = None
    for frame in frames:
        _validation_checkpoint(cancel)
        rows = {row['identity']: row for row in frame['data'].get('rows', [])}
        for event_index, event in enumerate(frame['events']):
            if event_index and event_index % 16 == 0:
                _validation_checkpoint(cancel)
            kind = event['kind']
            if kind == 'collection_gap':
                continue
            _require(frame['stream'] == 'process', 'Process event attached to a system frame.')
            identity = event['identity']
            if kind == 'counter_reset':
                row = rows.get(identity)
                _require(row is not None and row['rate_quality'][event['metric']] == 'reset', 'Reset event lacks counter evidence.')
            else:
                _require(previous is not None and previous['id'] == event['previous_frame_id'] and
                         previous['complete'] and frame['complete'], 'Lifecycle event lacks consecutive complete samples.')
                _require(previous['source'] == frame['source'], 'Lifecycle event crosses a provider change.')
                _require(frame['sampled_at'] - previous['sampled_at'] <= max(3.0, frame['interval_ms'] / 1000 * 3) and
                         not any(item['kind'] == 'collection_gap' for item in frame['events']), 'Lifecycle event crosses a collection gap.')
                earlier = {row['identity']: row for row in previous['data'].get('rows', [])}
                earlier_quality = {row['pid']: row['identity_quality'] for row in earlier.values()}
                _require(not any(row['pid'] in earlier_quality and earlier_quality[row['pid']] != row['identity_quality']
                                 for row in rows.values()), 'Lifecycle event crosses an identity-quality change.')
                present, absent = (rows, earlier) if kind == 'first_observed' else (earlier, rows)
                row = present.get(identity)
                _require(row is not None and row['identity_quality'] != 'unknown' and identity not in absent,
                         'Lifecycle event contradicts its samples.')
                _require(not any(item['pid'] == row['pid'] and item['identity_quality'] == 'unknown'
                                 for item in absent.values()), 'Unknown process generation prevents lifecycle inference.')
            _require(row['pid'] == event['pid'] and row['name'] == event['name'], 'Event metadata differs from its sample.')
        if frame['stream'] == 'process':
            previous = frame


def _analyze(frames, frame_id):
    chosen = next((frame for frame in frames if frame['id'] == frame_id), None)
    if chosen is None:
        raise ValueError('The selected frame is no longer retained.')
    result = {'frame_id': frame_id, 'recorded_at_utc': chosen['recorded_at_utc'], 'status': chosen['status'],
              'summary': frame_summary(chosen), 'contributors': [], 'context_frame_id': None,
              'context_age_seconds': None, 'limitations': list(LIMITATIONS)}
    if len(chosen['events']) == MAX_EVENTS:
        result['limitations'].append('The event summary reached its 256-event cap; additional transitions may be omitted.')
    if chosen['status'] in ('error', 'unavailable', 'gap'):
        result['limitations'].append('No contributor analysis is available for a missing or interrupted observation.')
        return result
    candidates = [frame for frame in frames if frame['stream'] == 'process' and frame['sampled_at'] <= chosen['sampled_at']]
    context = max(candidates, key=lambda frame: frame['sampled_at'], default=None)
    if context is None or context['status'] in ('error', 'unavailable', 'gap'):
        result['limitations'].append('No preceding process sample is available at this time.')
        return result
    age = chosen['sampled_at'] - context['sampled_at']
    allowed = min(10.0, max(3.0, context['interval_ms'] / 1000 * 3))
    if age > allowed:
        result['limitations'].append('The preceding process sample is too old for contributing-process context.')
        return result
    result['context_frame_id'], result['context_age_seconds'] = context['id'], round(age, 6)
    if not context['complete']:
        result['limitations'].append('The contributing process inventory is partial; rankings cover observed rows only.')
    rows = context['data'].get('rows', [])
    for metric, unit in (('cpu_percent', '% total CPU'), ('rss', 'bytes working set'),
                         ('read_bps', 'bytes/s process I/O read'), ('write_bps', 'bytes/s process I/O write')):
        ranked = heapq.nsmallest(5, (row for row in rows if row['pid'] != 0 and row[metric] is not None and row[metric] > 0),
                                key=lambda row: (-row[metric], row['pid']))
        for row in ranked:
            result['contributors'].append({'identity': row['identity'], 'pid': row['pid'], 'name': row['name'],
                'metric': metric, 'value': row[metric], 'unit': unit, 'frame_id': context['id'],
                'sampled_at': context['sampled_at'], 'recorded_at_utc': context['recorded_at_utc']})
    return result


def analyze_incident(payload, frame_id, *, cancel=None):
    return _analyze(validate_incident(payload, cancel=cancel)['frames'], frame_id)


def analyze_frames(frames, frame_id):
    """Analyze already validated immutable import data without revalidating on every scrub."""
    return _analyze(frames, frame_id)

"""Bounded, local incident custody. Hashes establish integrity, not authenticity."""
from __future__ import annotations

from collections import Counter
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
from uuid import uuid4

from foundry_monitor.replay import _validation_checkpoint, analyze_frames, analyze_incident, validate_incident
from foundry_monitor.replay_codec import ChunkSource, IncidentReader, canonical_chunks, checkpoint

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_JSON_DEPTH = 32
MAX_JSON_NODES = 2_500_000
INCIDENT_FORMAT = 'shadow-state/incident-v1'
REPORT_FORMAT = 'shadow-state/report-v1'
REPORT_LIMITS = (
    'Samples establish observations and temporal association, not causation.',
    'Polling can miss short-lived processes; disappearance is not an exact exit timestamp.',
    'Process I/O counters include more than physical disk I/O. Aggregate network/GPU counters do not establish per-process attribution.',
    'Process and system streams are sampled separately; use their individual timestamps and coverage.',
    'Missing, partial, error and gap frames remain unavailable; they are not zero activity.',
    'SHA-256 checks byte integrity, not publisher authenticity or an unalterable chain of custody.',
)


def _canonical(value):
    _validation_checkpoint()
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                          separators=(',', ':')).encode('utf-8', errors='strict')
    except (TypeError, ValueError, UnicodeError, OverflowError, RecursionError) as error:
        raise ValueError('The incident is not bounded, valid UTF-8 JSON.') from error
    finally:
        _validation_checkpoint()


def _check_depth(text, *, cooperate=True):
    """Reject excessive nesting before the JSON parser allocates its object tree."""
    quoted = escaped = False
    depth = 0
    # Keep quote, escape and nesting state across chunks. Cooperative worker
    # checkpoints change scheduling only; every character is still checked.
    for offset in range(0, len(text), 64 * 1024):
        for character in text[offset:offset + 64 * 1024]:
            if quoted:
                if escaped:
                    escaped = False
                elif character == '\\':
                    escaped = True
                elif character == '"':
                    quoted = False
            elif character == '"':
                quoted = True
            elif character in '[{':
                depth += 1
                if depth > MAX_JSON_DEPTH:
                    raise ValueError('The incident exceeds the JSON nesting limit.')
            elif character in ']}':
                depth -= 1
        if cooperate:
            _validation_checkpoint()


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON keys are not accepted.')
        result[key] = value
    return result


def _nonfinite(_value):
    raise ValueError('Non-finite JSON numbers are not accepted.')


def _strict_json(data, *, cooperate=True):
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_FILE_BYTES:
        raise ValueError('The incident is empty or exceeds the 64 MiB limit.')
    try:
        text = data.decode('utf-8', errors='strict')
        _check_depth(text, cooperate=cooperate)
        value = json.loads(text, object_pairs_hook=_pairs, parse_constant=_nonfinite)
        if cooperate:
            _validation_checkpoint()
    except (UnicodeError, RecursionError, OverflowError) as error:
        raise ValueError('The incident contains invalid UTF-8 or excessive nesting.') from error
    stack, nodes = [value], 0
    while stack:
        item = stack.pop()
        nodes += 1
        if cooperate and nodes % 1024 == 0:
            _validation_checkpoint()
        if nodes > MAX_JSON_NODES:
            raise ValueError('The incident exceeds the JSON item limit.')
        if isinstance(item, str):
            try:
                item.encode('utf-8', errors='strict')
            except UnicodeError as error:
                raise ValueError('Invalid Unicode scalar in incident.') from error
        elif isinstance(item, dict):
            stack.extend(item.keys())
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, float) and not math.isfinite(item):
            raise ValueError('Non-finite JSON number in incident.')
    return value


def _build_report(payload, *, validated=False, cancel=None):
    """Recompute every observation from validated samples; import no diagnoses."""
    if not validated:
        validate_incident(payload, cancel=cancel)
    checkpoint(cancel)
    frames = payload['frames']
    selected = payload['selected_id'] or (frames[-1]['id'] if frames else None)
    coverage = {}
    for stream in ('process', 'system'):
        stream_frames = [frame for frame in frames if frame['stream'] == stream]
        statuses = Counter(frame['status'] for frame in stream_frames)
        coverage[stream] = {
            'samples': len(stream_frames),
            'complete_samples': sum(frame['complete'] for frame in stream_frames),
            'statuses': dict(sorted(statuses.items())),
            'supporting_sample_ids': [frame['id'] for frame in stream_frames],
        }
    return {
        'schema': 'shadow-state/diagnostic-v1',
        'product': 'Shadow State',
        'session_id': payload['session_id'],
        'selected_id': selected,
        'retained_samples': len(frames),
        'retention_seconds': payload['retention_seconds'],
        'first_sample_utc': frames[0]['recorded_at_utc'] if frames else None,
        'last_sample_utc': frames[-1]['recorded_at_utc'] if frames else None,
        'coverage': coverage,
        'analysis': analyze_frames(frames, selected) if selected else None,
        'limitations': list(REPORT_LIMITS),
        'privacy': {
            'included': 'Process basenames, PID/creation identities, timestamps, lifecycle observations and allowlisted numeric counters.',
            'excluded': 'Usernames, full paths, command lines, environment variables, endpoint addresses and memory contents.',
            'destination': 'Explicit local file only; no upload or network request.',
        },
    }


def diagnostic_report(payload, *, cancel=None):
    """Recompute every observation from validated samples; import no diagnoses."""
    return _build_report(payload, validated=False, cancel=cancel)


def _reader(stream, *, cancel=None):
    # Reader checkpoints by byte/row batches. Tiny scalar fragments retain all
    # strict checks without adding a millisecond sleep for each scalar value.
    return IncidentReader(stream, lambda data: _strict_json(data, cooperate=len(data) > 64 * 1024),
                          max_bytes=MAX_FILE_BYTES, max_depth=MAX_JSON_DEPTH, cancel=cancel)


def _digest(value, *, cancel=None):
    digest = hashlib.sha256()
    for chunk in canonical_chunks(value, cancel=cancel):
        digest.update(chunk)
    return digest.hexdigest()


def _document(payload, kind, *, cancel=None):
    validate_incident(payload, cancel=cancel)
    # Encode and hash the canonical payload once into bounded immutable chunks,
    # then run the strict bounded IncidentReader to verify limits and isolate
    # caller-owned data without re-encoding or re-validating six times.
    payload_chunks = []
    payload_hash = hashlib.sha256()
    payload_size = 0
    for chunk in canonical_chunks(payload, cancel=cancel):
        payload_size += len(chunk)
        if payload_size > MAX_FILE_BYTES:
            raise ValueError('The complete incident/report exceeds the 64 MiB limit.')
        payload_hash.update(chunk)
        payload_chunks.append(chunk)
    reader = _reader(ChunkSource(payload_chunks), cancel=cancel)
    frozen = reader.payload()
    reader.finish()
    report = _build_report(frozen, validated=True, cancel=cancel)
    kind_bytes = b''.join(canonical_chunks(kind, cancel=cancel))
    report_bytes = b''.join(canonical_chunks(report, cancel=cancel))
    body_hash = hashlib.sha256()
    prefix = b'{"format":' + kind_bytes + b',"payload":'
    middle = b',"report":' + report_bytes
    body_hash.update(prefix)
    for chunk in payload_chunks:
        body_hash.update(chunk)
    body_hash.update(middle)
    body_hash.update(b'}')
    checksum = body_hash.hexdigest()
    sha256_bytes = b''.join(canonical_chunks(checksum, cancel=cancel))
    suffix = middle + b',"sha256":' + sha256_bytes + b'}\n'

    def chunks():
        checkpoint(cancel)
        yield prefix
        for chunk in payload_chunks:
            checkpoint(cancel)
            yield chunk
        checkpoint(cancel)
        yield suffix
    return chunks(), payload_hash.hexdigest()


def _local_path(value, *, writing):
    path = Path(value)
    if not path.is_absolute():
        raise ValueError('Choose an absolute local file path.')
    # A crashed writer may leave a complete, checksummed staging file before
    # publication. Its reserved name is still unpublished custody, not an
    # incident the application may reopen or use as an explicit destination.
    if path.name.casefold().endswith('.partial'):
        raise ValueError('The .partial extension is reserved for unpublished staging files.')
    if sys.platform == 'win32':
        reserved = os.path.isreserved(path) if hasattr(os.path, 'isreserved') else path.is_reserved()
        if (len(path.drive) != 2 or path.drive[1] != ':' or reserved or
                any(':' in part or part.rstrip(' .') != part for part in path.parts[1:])):
            raise ValueError('Device paths, network paths and alternate data streams are not accepted.')
    parent = path.parent.resolve(strict=True)
    if not parent.is_dir():
        raise NotADirectoryError('The selected parent is not a directory.')
    path = parent / path.name
    if sys.platform == 'win32':
        import win32file
        if len(path.drive) != 2 or win32file.GetDriveType(path.anchor) != 3:
            raise ValueError('Choose an ordinary file on a local fixed drive.')
    if path.is_symlink():
        raise ValueError('Incident paths cannot be symbolic links.')
    if writing and os.path.lexists(path):
        raise FileExistsError('The selected file already exists. Choose a new filename.')
    return path


def _private_open(path):
    if sys.platform == 'win32':
        import msvcrt
        import pywintypes
        import win32con
        import win32file
        import win32security
        attributes = pywintypes.SECURITY_ATTRIBUTES()
        attributes.bInheritHandle = False
        attributes.SECURITY_DESCRIPTOR = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
            'D:P(A;;FA;;;OW)(A;;FA;;;SY)', 1)
        try:
            handle = win32file.CreateFile(str(path), win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                                         0, attributes, win32con.CREATE_NEW, win32con.FILE_ATTRIBUTE_NORMAL, None)
        except pywintypes.error as error:
            import ctypes
            raise ctypes.WinError(error.winerror) from error
        native = handle.Detach()
        try:
            descriptor = msvcrt.open_osfhandle(native, os.O_RDWR | os.O_BINARY)
        except BaseException:
            win32file.CloseHandle(native)
            raise
    else:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(descriptor, 'wb')


def _commit(staging, destination):
    # Same-directory link publication is atomic and fails if the target exists.
    # It also retains the staging file's owner-only permissions. No overwrite
    # fallback is allowed on filesystems that cannot provide this operation.
    os.link(staging, destination)


def _atomic_write(path, data, *, cancel=None):
    destination = _local_path(path, writing=True)
    staging = destination.parent / ('.shadow-state-' + uuid4().hex + '.partial')
    owned = False
    try:
        stream = _private_open(staging)
        owned = True
        with stream:
            for chunk in (data,) if isinstance(data, bytes) else data:
                checkpoint(cancel)
                stream.write(chunk)
            stream.flush()
            os.fsync(stream.fileno())
        checkpoint(cancel)
        _commit(staging, destination)
    finally:
        # Remove only this invocation's unpredictable, exclusively created file.
        if owned:
            staging.unlink(missing_ok=True)
    return destination


def _save(path, payload, kind, *, cancel=None):
    _local_path(path, writing=True)
    data, payload_checksum = _document(payload, kind, cancel=cancel)
    digest, length = hashlib.sha256(), 0

    def bounded_chunks():
        nonlocal length
        for chunk in data:
            length += len(chunk)
            if length > MAX_FILE_BYTES:
                raise ValueError('The complete incident/report exceeds the 64 MiB limit.')
            digest.update(chunk)
            yield chunk

    destination = _atomic_write(path, bounded_chunks(), cancel=cancel)
    return {'path': str(destination), 'bytes': length, 'sha256': digest.hexdigest(),
            'payload_sha256': payload_checksum, 'kind': kind}


def save_incident(path, payload, *, cancel=None):
    """Publish one private, complete snapshot; never overwrite an existing file."""
    return _save(path, payload, INCIDENT_FORMAT, cancel=cancel)


def export_report(path, payload, *, cancel=None):
    """Export a portable factual JSON report with its supporting replay samples."""
    return _save(path, payload, REPORT_FORMAT, cancel=cancel)


def load_incident(path, *, cancel=None):
    """Read at most 64 MiB, verify integrity and recompute the supported analysis."""
    path = _local_path(path, writing=False)
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= MAX_FILE_BYTES:
            raise ValueError('The selected incident is not a bounded regular file.')
        reader = _reader(stream, cancel=cancel)
        document = reader.document()
        reader.finish()
        after = os.fstat(stream.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError('The incident changed while being read.')
    if type(document) is not dict or set(document) != {'format', 'payload', 'report', 'sha256'}:
        raise ValueError('Unrecognized incident wrapper.')
    if document['format'] not in (INCIDENT_FORMAT, REPORT_FORMAT):
        raise ValueError('Unsupported incident format.')
    checksum = document['sha256']
    if not isinstance(checksum, str) or re.fullmatch(r'[0-9a-f]{64}', checksum) is None:
        raise ValueError('Invalid incident checksum.')
    body = {key: document[key] for key in ('format', 'payload', 'report')}
    if not hmac.compare_digest(checksum, _digest(body, cancel=cancel)):
        raise ValueError('Incident checksum mismatch; the file is damaged or changed.')
    payload = validate_incident(document['payload'], cancel=cancel)
    if _canonical(document['report']) != _canonical(_build_report(payload, validated=True, cancel=cancel)):
        raise ValueError('The stored report does not match the supporting samples.')
    checkpoint(cancel)
    return payload

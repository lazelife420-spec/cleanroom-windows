"""Native process metadata parser, counter generations and safe fallback contracts."""
import ctypes
import os
import struct
import threading
from types import SimpleNamespace

import psutil
import pytest

from foundry_monitor.windows_processes import (
    FILETIME_EPOCH, HEADER_BYTES, THREAD_BYTES, NativeProcessQuery, NativeSnapshotError,
    WindowsProcessSampler, _hold_native_generation, parse_process_buffer,
)


def native_row(pid=50, created=1000., cpu=1., read=100, write=200):
    return {'pid': pid, 'ppid': 5, 'native_created': FILETIME_EPOCH + round(created * 10_000_000),
            'name': 'fixture.exe', 'cpu_total': cpu, 'read_bytes': read, 'write_bytes': write,
            'rss': 8192, 'num_threads': 2, 'num_handles': 12, 'status': 'running'}


def native_buffer(pids=(50,), *, states=((5, 5), (5, 5))):
    name = 'fixture.exe'.encode('utf-16-le')
    stride = (HEADER_BYTES + THREAD_BYTES * len(states) + len(name) + 7) // 8 * 8
    buffer = ctypes.create_string_buffer(stride * len(pids))
    for index, pid in enumerate(pids):
        offset = index * stride
        struct.pack_into('<II', buffer, offset, stride if index < len(pids) - 1 else 0, len(states))
        struct.pack_into('<qqq', buffer, offset + 32, FILETIME_EPOCH + 1000 * 10_000_000, 20_000_000, 30_000_000)
        start = offset + HEADER_BYTES + THREAD_BYTES * len(states)
        struct.pack_into('<HH', buffer, offset + 56, len(name), len(name))
        struct.pack_into('<Q', buffer, offset + 64, ctypes.addressof(buffer) + start)
        struct.pack_into('<QQI', buffer, offset + 80, pid, 5, 12)
        struct.pack_into('<Q', buffer, offset + 144, 8192)
        struct.pack_into('<qq', buffer, offset + 232, 100, 200)
        for thread, (state, reason) in enumerate(states):
            struct.pack_into('<II', buffer, offset + HEADER_BYTES + THREAD_BYTES * thread + 68, state, reason)
        buffer[start:start + len(name)] = name
    return buffer


class Provider:
    def __init__(self):
        self.created = {50: 1000., 51: 1000.}
        self.calls = []

    def cpu_count(self):
        return 4

    def Process(self, pid):
        self.calls.append(pid)
        return SimpleNamespace(create_time=lambda: self.created[pid],
                               exe=lambda: os.path.abspath('fixture.exe'), username=lambda: 'fixture')


def test_native_parser_reads_only_metadata_and_linked_records():
    buffer = native_buffer((50, 51))
    rows, truncated = parse_process_buffer(buffer, ctypes.sizeof(buffer))
    assert len(rows) == 2 and not truncated
    assert rows[0] == dict(native_row(), cpu_total=5., status='stopped')
    assert rows[1]['pid'] == 51
    rows, truncated = parse_process_buffer(buffer, ctypes.sizeof(buffer), limit=1)
    assert len(rows) == 1 and truncated
    mixed = native_buffer(states=((5, 5), (2, 0)))
    assert parse_process_buffer(mixed, ctypes.sizeof(mixed))[0][0]['status'] == 'running'


@pytest.mark.parametrize('offset,format_,value', [
    (0, '<I', 8),                  # A next entry cannot overlap its own header.
    (0, '<I', 1000000),           # Next entry is outside the result.
    (4, '<I', 0xffffffff),        # Thread count cannot cause an out-of-bounds walk.
    (56, '<H', 3),               # UTF-16 names require complete code units.
    (64, '<Q', 1),               # Do not dereference an arbitrary name pointer.
    (80, '<Q', 0xffffffffffff),  # Windows process identifiers fit a DWORD.
    (232, '<q', -1),             # Negative counters cannot become telemetry.
])
def test_native_parser_rejects_invalid_buffer_offsets(offset, format_, value):
    buffer = native_buffer()
    struct.pack_into(format_, buffer, offset, value)
    with pytest.raises(NativeSnapshotError):
        parse_process_buffer(buffer, ctypes.sizeof(buffer))


def test_native_parser_rejects_duplicate_identifiers_and_invalid_lengths():
    buffer = native_buffer((50, 50))
    with pytest.raises(NativeSnapshotError, match='duplicate'):
        parse_process_buffer(buffer, ctypes.sizeof(buffer))
    for length in (HEADER_BYTES - 1, ctypes.sizeof(buffer) + 1):
        with pytest.raises(NativeSnapshotError, match='length'):
            parse_process_buffer(buffer, length)
    cancelled = threading.Event()
    cancelled.set()
    assert parse_process_buffer(buffer, ctypes.sizeof(buffer), cancel=cancelled) == ([], False)


def test_native_delta_identity_cache_and_generation_reuse():
    provider, now = Provider(), [1.]
    rows = [native_row()]
    sampler = WindowsProcessSampler(provider, lambda: now[0], query=lambda **_: (rows, False))
    first = sampler.sample()['rows'][0]
    assert first['created'] == provider.created[50] and first['identity_available']
    assert first['cpu_percent'] is None and first['read_bps'] is None
    assert provider.calls == [50, 50]
    now[0] = 3.
    rows[:] = [native_row(cpu=3., read=300, write=600)]
    second = sampler.sample()['rows'][0]
    assert (second['cpu_percent'], second['read_bps'], second['write_bps']) == (25., 100., 200.)
    assert provider.calls == [50, 50]  # No per-process Windows calls after warm-up.
    provider.created[50] = 2000.
    now[0] = 4.
    rows[:] = [native_row(created=2000.)]
    reused = sampler.sample()['rows'][0]
    assert reused['cpu_percent'] is None and reused['created'] == 2000.
    assert provider.calls == [50, 50, 50, 50] and len(sampler.metadata) == 1


def test_native_metadata_budget_keeps_unverified_rows_visible_but_not_actionable():
    provider = Provider()
    sampler = WindowsProcessSampler(provider, query=lambda **_: ([native_row(50), native_row(51)], False),
                                    metadata_limit=1)
    first = sampler.sample()
    assert first['metadata_pending'] == 1
    pending = first['rows'][1]
    assert pending['metadata_state'] == 'pending' and not pending['identity_available']
    assert pending['created'] is None and pending['rss'] == 8192
    assert sampler.sample()['metadata_pending'] == 0
    assert provider.calls == [50, 50, 51, 51]


def test_native_metadata_must_match_native_generation():
    provider = Provider()
    provider.created[50] = 2000.
    sampler = WindowsProcessSampler(provider, query=lambda **_: ([native_row()], False))
    row = sampler.sample()['rows'][0]
    assert row['metadata_state'] == 'changed' and row['created'] is None
    assert not row['identity_available'] and not row['executable']


def test_native_fallback_is_explicit_cached_and_periodically_retried():
    now, calls = [1.], []

    def fail(**_):
        calls.append('native')
        raise NativeSnapshotError('fixture native failure')

    def fallback_sample(cancel):
        calls.append('fallback')
        return {'rows': [dict(native_row(), cpu_percent=17.)], 'sampled_at': now[0], 'cancelled': False}

    sampler = WindowsProcessSampler(Provider(), lambda: now[0], query=fail,
                                    fallback=SimpleNamespace(sample=fallback_sample))
    first = sampler.sample()
    assert first['source'] == 'psutil fallback' and first['recommended_interval_ms'] == 2000
    assert first['fallback_warning'] == 'fixture native failure' and not first['cached']
    now[0] = 1.5
    cached = sampler.sample()
    assert cached['cached'] and cached['sampled_at'] == 1.
    assert cached['rows'][0]['cpu_percent'] == 17.  # Preserve real counters, never fabricate zeros.
    now[0] = 4.
    assert not sampler.sample()['cached']
    assert calls == ['native', 'fallback', 'fallback']
    now[0] = 12.
    sampler.sample()
    assert calls[-2:] == ['native', 'fallback']


@pytest.mark.skipif(os.name != 'nt' or ctypes.sizeof(ctypes.c_void_p) != 8, reason='Native x64 Windows binding')
def test_native_query_bounds_retries_and_errors_without_allocating_unbounded_memory():
    query = NativeProcessQuery()
    calls = []

    def oversized(_class, _buffer, capacity, returned):
        calls.append(capacity)
        returned._obj.value = 65 * 1024 * 1024
        return 0xc0000004

    query.function = oversized
    with pytest.raises(NativeSnapshotError, match='64 MiB'):
        query()
    assert calls == [1024 * 1024]
    query.function = lambda *_: 0xc0000022
    with pytest.raises(NativeSnapshotError, match='c0000022'):
        query()
    query.function = lambda *_: 0  # Success without a valid returned length is still invalid.
    with pytest.raises(NativeSnapshotError, match='length'):
        query()
    cancel = threading.Event()
    cancel.set()
    query.function = lambda *_: pytest.fail('Cancelled queries must not call the API.')
    assert query(cancel=cancel) == ([], False)


@pytest.mark.skipif(os.name != 'nt' or ctypes.sizeof(ctypes.c_void_p) != 8, reason='Native x64 Windows telemetry')
def test_native_real_readonly_snapshot_matches_current_process_metadata():
    native, truncated = NativeProcessQuery()()
    own = next(row for row in native if row['pid'] == os.getpid())
    process = psutil.Process()
    assert not truncated and own['name'].lower().startswith('python')
    assert own['num_threads'] >= 1 and own['num_handles'] > 0 and own['rss'] > 0
    assert abs((own['native_created'] - FILETIME_EPOCH) / 10_000_000 - process.create_time()) < 0.00001
    with pytest.raises(ProcessLookupError, match='generation changed'):
        with _hold_native_generation(os.getpid(), own['native_created'] + 1):
            pytest.fail('A one-tick mismatch must not become an actionable identity.')
    # Only this process's metadata is queried. No host arguments or environment.
    sampler = WindowsProcessSampler(query=lambda **_: ([own], False))
    identity = sampler.sample()['rows'][0]
    assert identity['identity_available'] and identity['created'] == process.create_time()
    assert os.path.normcase(identity['executable']) == os.path.normcase(process.exe())

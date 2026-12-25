"""Bounded Windows process telemetry from one native system snapshot.

Only metadata returned by SystemProcessInformation is read. No target memory,
arguments, environment, or handles' object contents are inspected. The fixed
x64 layout follows Microsoft's winternl documentation and System Informer's
phnt/ntexapi.h. An unsupported ABI/API falls back explicitly to psutil.
"""
from __future__ import annotations

import ctypes
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import os
import struct
import threading
import time

import psutil

from .backend import ProcessSampler, counter_quality


FILETIME_EPOCH = 116444736000000000
HEADER_BYTES = 256
THREAD_BYTES = 80
MAX_BUFFER = 64 * 1024 * 1024


class NativeSnapshotError(RuntimeError):
    """Native telemetry was unavailable or its buffer failed validation."""


@contextmanager
def _hold_native_generation(pid, created):
    """Pin the exact native generation while canonical psutil metadata warms."""
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.restype = ctypes.c_int
    kernel.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(ctypes.c_uint64)] * 4
    kernel.GetProcessTimes.restype = ctypes.c_int
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        times = [ctypes.c_uint64() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(value) for value in times)):
            raise ctypes.WinError(ctypes.get_last_error())
        if times[0].value != created:
            raise ProcessLookupError('The process generation changed while metadata was warming.')
        # Windows retains the process object/PID while this handle remains held.
        yield
    finally:
        kernel.CloseHandle(handle)


def parse_process_buffer(buffer, length, *, limit=10_000, cancel=None):
    """Parse only validated offsets in an owned x64 native result buffer."""
    if length < HEADER_BYTES or length > ctypes.sizeof(buffer) or length > MAX_BUFFER:
        raise NativeSnapshotError('Windows returned an invalid process buffer length.')
    if not 1 <= limit <= 10_000:
        raise ValueError('Process row limit must be between 1 and 10000.')
    address = ctypes.addressof(buffer)
    rows, offset, seen = [], 0, set()
    while True:
        if cancel is not None and cancel.is_set():
            return rows, False
        if offset + HEADER_BYTES > length:
            raise NativeSnapshotError('Windows returned a truncated process header.')
        step, threads = struct.unpack_from('<II', buffer, offset)
        end = offset + step if step else length
        if (step and (step % 8 or step < HEADER_BYTES)) or end > length:
            raise NativeSnapshotError('Windows returned an invalid process record offset.')
        if threads > (end - offset - HEADER_BYTES) // THREAD_BYTES:
            raise NativeSnapshotError('Windows returned a truncated process thread list.')
        created, user, kernel = struct.unpack_from('<qqq', buffer, offset + 32)
        name_length, name_maximum = struct.unpack_from('<HH', buffer, offset + 56)
        name_pointer = struct.unpack_from('<Q', buffer, offset + 64)[0]
        pid, ppid, handles = struct.unpack_from('<QQI', buffer, offset + 80)
        rss = struct.unpack_from('<Q', buffer, offset + 144)[0]
        read_bytes, write_bytes = struct.unpack_from('<qq', buffer, offset + 232)
        if pid > 0xffffffff or ppid > 0xffffffff or pid in seen:
            raise NativeSnapshotError('Windows returned duplicate or invalid process identifiers.')
        if min(created, user, kernel, read_bytes, write_bytes) < 0:
            raise NativeSnapshotError('Windows returned invalid process counters.')
        seen.add(pid)
        if name_length % 2 or name_length > name_maximum:
            raise NativeSnapshotError('Windows returned an invalid process name length.')
        if name_length:
            start = name_pointer - address
            if start < 0 or start + name_length > length:
                raise NativeSnapshotError('Windows returned a process name outside its result buffer.')
            # Slice the owned local result, never dereference a returned pointer.
            name = bytes(buffer[start:start + name_length]).decode('utf-16-le', errors='replace')
        else:
            name = 'System Idle Process' if pid == 0 else 'System' if pid == 4 else 'Unavailable'
        suspended = bool(threads)
        for index in range(threads):
            state, reason = struct.unpack_from('<II', buffer, offset + HEADER_BYTES + index * THREAD_BYTES + 68)
            # KTHREAD_STATE Waiting=5, KWAIT_REASON Suspended=5; same rule as psutil.
            if state != 5 or reason != 5:
                suspended = False
                break
        rows.append({'pid': pid, 'ppid': ppid, 'native_created': created, 'name': name,
                     'cpu_total': (user + kernel) / 10_000_000, 'read_bytes': read_bytes,
                     'write_bytes': write_bytes, 'rss': rss, 'num_threads': threads,
                     'num_handles': handles, 'status': 'stopped' if suspended else 'running'})
        if not step:
            return rows, False
        if len(rows) >= limit:
            return rows, True
        offset = end


class NativeProcessQuery:
    """Own the DLL binding and strictly bounded output allocations."""

    def __init__(self):
        self.capacity = 1024 * 1024
        self.function = None

    def __call__(self, cancel=None, limit=10_000):
        if os.name != 'nt' or ctypes.sizeof(ctypes.c_void_p) != 8:
            raise NativeSnapshotError('The native process sampler requires 64-bit Windows.')
        if self.function is None:
            dll = ctypes.WinDLL('ntdll')
            self.function = dll.NtQuerySystemInformation
            self.function.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                      ctypes.POINTER(ctypes.c_uint32)]
            self.function.restype = ctypes.c_int32
        for _ in range(6):
            if cancel is not None and cancel.is_set():
                return [], False
            buffer = ctypes.create_string_buffer(self.capacity)
            returned = ctypes.c_uint32()
            status = self.function(5, buffer, self.capacity, ctypes.byref(returned)) & 0xffffffff
            if status == 0:
                return parse_process_buffer(buffer, returned.value, limit=limit, cancel=cancel)
            if status not in (0xc0000004, 0xc0000023):
                raise NativeSnapshotError(f'Windows process telemetry failed (NTSTATUS 0x{status:08x}).')
            capacity = max(self.capacity * 2, returned.value + 65536)
            if capacity > MAX_BUFFER:
                raise NativeSnapshotError('Windows process telemetry exceeded the 64 MiB safety limit.')
            self.capacity = capacity
        raise NativeSnapshotError('Windows process telemetry changed too quickly to capture.')


class WindowsProcessSampler:
    """Fast native counters; bounded, one-time identity metadata per generation.

    Metadata is warmed incrementally so a large process list does not monopolize
    Python's interpreter or block Qt timers. An unverified row remains visible,
    but cannot be acted on until canonical psutil identity metadata is ready.
    """

    def __init__(self, provider=psutil, clock=time.monotonic, limit=10_000, *, query=None,
                 metadata_budget=0.035, metadata_limit=64, fallback=None):
        if not 1 <= limit <= 10_000:
            raise ValueError('Process row limit must be between 1 and 10000.')
        self.provider, self.clock, self.limit = provider, clock, limit
        self.query = query or NativeProcessQuery()
        self.metadata_budget, self.metadata_limit = metadata_budget, metadata_limit
        self.metadata, self.baselines = {}, {}
        self.fallback = fallback or ProcessSampler(provider=provider, clock=clock, limit=limit)
        self.fallback_result, self.fallback_at = None, float('-inf')
        self.retry_native_at = float('-inf')
        self.native_error = ''

    def _metadata(self, row):
        guard = (_hold_native_generation(row['pid'], row['native_created'])
                 if self.provider is psutil and os.name == 'nt' and row['pid'] > 4 else nullcontext())
        with guard:
            return self._canonical_metadata(row)

    def _canonical_metadata(self, row):
        data = {'created': None, 'executable': '', 'username': 'Unavailable',
                'identity_available': False, 'metadata_state': 'restricted'}
        if row['pid'] <= 4:
            return data
        process = self.provider.Process(row['pid'])
        created = process.create_time()
        native_created = (row['native_created'] - FILETIME_EPOCH) / 10_000_000
        if abs(created - native_created) > 0.00001:
            data['metadata_state'] = 'changed'
            return data
        data['created'] = created  # Exact canonical psutil value, not FILETIME float arithmetic.
        for key, getter in (('executable', process.exe), ('username', process.username)):
            try:
                data[key] = getter() or data[key]
            except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                pass
        if self.provider.Process(row['pid']).create_time() != created:
            return {'created': None, 'executable': '', 'username': 'Unavailable',
                    'identity_available': False, 'metadata_state': 'changed'}
        data['identity_available'] = bool(created and os.path.isabs(data['executable']))
        data['metadata_state'] = 'complete' if data['identity_available'] else 'restricted'
        return data

    def _fallback(self, cancel, now):
        # Legacy collection can be expensive. Cache visibly and retry native at
        # a bounded cadence instead of repeating a slow full enumeration at 250ms.
        if self.fallback_result is None or now - self.fallback_at >= 2.0:
            self.fallback_result = self.fallback.sample(cancel)
            self.fallback_at = self.clock()
            cached = False
        else:
            cached = True
        return dict(self.fallback_result, source='psutil fallback', fallback_warning=self.native_error,
                    cached=cached, recommended_interval_ms=2000, cancelled=cancel.is_set())

    def sample(self, cancel=None):
        cancel = cancel or threading.Event()
        now = self.clock()
        recorded_at_utc = datetime.now(timezone.utc).isoformat()
        if now < self.retry_native_at:
            return self._fallback(cancel, now)
        try:
            native_rows, truncated = self.query(cancel=cancel, limit=self.limit)
        except (NativeSnapshotError, OSError, AttributeError) as error:
            self.native_error = str(error)
            self.retry_native_at = now + 10.0
            self.baselines.clear()
            return self._fallback(cancel, now)
        logical = self.provider.cpu_count() or 1
        keys = {(row['pid'], row['native_created']) for row in native_rows}
        self.metadata = {key: value for key, value in self.metadata.items() if key in keys}
        deadline = time.monotonic() + max(0, self.metadata_budget)
        attempted = 0
        for row in native_rows:
            key = (row['pid'], row['native_created'])
            if key in self.metadata:
                continue
            if cancel.is_set() or attempted >= self.metadata_limit or time.monotonic() >= deadline:
                break
            try:
                self.metadata[key] = self._metadata(row)
            except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                self.metadata[key] = {'created': None, 'executable': '', 'username': 'Unavailable',
                                      'identity_available': False, 'metadata_state': 'restricted'}
            attempted += 1
            time.sleep(0)  # Give Qt's Python slots a turn during metadata warm-up.
        rows, baselines = [], {}
        for row in native_rows:
            if cancel.is_set():
                break
            key = (row['pid'], row['native_created'])
            current = (now, row['cpu_total'], row['read_bytes'], row['write_bytes'])
            previous = self.baselines.get(key)
            elapsed = now - previous[0] if previous is not None else 0
            rate_quality = {field: counter_quality(current[index], previous[index] if previous else None,
                            elapsed, has_baseline=previous is not None)
                            for index, field in enumerate(('cpu_percent', 'read_bps', 'write_bps'), 1)}
            usage = read_rate = write_rate = None
            if previous is not None and now > previous[0]:
                elapsed = now - previous[0]
                if current[1] >= previous[1]:
                    usage = min(100.0, (current[1] - previous[1]) / elapsed / logical * 100)
                if current[2] >= previous[2]:
                    read_rate = (current[2] - previous[2]) / elapsed
                if current[3] >= previous[3]:
                    write_rate = (current[3] - previous[3]) / elapsed
            baselines[key] = current
            metadata = self.metadata.get(key, {'created': None, 'executable': '', 'username': 'Warming up',
                                               'identity_available': False, 'metadata_state': 'pending'})
            rows.append({**{field: row[field] for field in ('pid', 'ppid', 'name', 'rss', 'status', 'native_created',
                                                           'num_threads', 'num_handles')}, **metadata,
                         'cpu_percent': usage if row['pid'] else None,
                         'cpu_idle_percent': usage if row['pid'] == 0 else None,
                         'read_bps': read_rate, 'write_bps': write_rate, 'rate_quality': rate_quality})
        self.baselines = baselines
        return {'rows': rows, 'sampled_at': now, 'recorded_at_utc': recorded_at_utc, 'truncated': truncated, 'cancelled': cancel.is_set(),
                'logical_cpus': logical, 'source': 'Windows native', 'cached': False,
                'metadata_pending': sum(row['metadata_state'] == 'pending' for row in rows)}

"""Read-only Windows CPU/memory counters without GIL-held extension calls.

WinDLL releases the GIL around each native query. All structures and pointer
types are stable; output allocations and topology-change retries are bounded.
An unavailable API raises instead of falling back to a GIL-holding provider.

Layouts/API contracts:
https://learn.microsoft.com/windows/win32/api/winternl/nf-winternl-ntquerysysteminformation
https://learn.microsoft.com/windows/win32/api/psapi/ns-psapi-performance_information
https://learn.microsoft.com/windows/win32/api/powerbase/nf-powerbase-callntpowerinformation
"""
from __future__ import annotations

from collections import namedtuple
import ctypes as c
from functools import lru_cache
import os
from types import SimpleNamespace


_MAX_PROCESSORS = 1024
_TICKS_PER_SECOND = 10_000_000
_RESIZE_STATUSES = (0xC0000004, 0xC0000023)  # INFO_LENGTH_MISMATCH, BUFFER_TOO_SMALL
_CpuTimes = namedtuple('CpuTimes', 'user system idle')
_Memory = namedtuple('Memory', 'total available percent used free')
_Frequency = namedtuple('Frequency', 'current min max')


class WindowsCounterError(OSError):
    """A native counter failed or returned an invalid bounded result."""


class _ProcessorPerformance(c.Structure):
    # Use the documented reserved fields, not undocumented ISR/DPC layouts.
    _fields_ = [('IdleTime', c.c_int64), ('KernelTime', c.c_int64),
                ('UserTime', c.c_int64), ('Reserved1', c.c_int64 * 2),
                ('Reserved2', c.c_uint32)]


class _PerformanceInformation(c.Structure):
    _fields_ = [('cb', c.c_uint32)] + [(name, c.c_size_t) for name in (
        'CommitTotal', 'CommitLimit', 'CommitPeak', 'PhysicalTotal',
        'PhysicalAvailable', 'SystemCache', 'KernelTotal', 'KernelPaged',
        'KernelNonpaged', 'PageSize')] + [
        ('HandleCount', c.c_uint32), ('ProcessCount', c.c_uint32),
        ('ThreadCount', c.c_uint32)]


class _ProcessorPower(c.Structure):
    _fields_ = [(name, c.c_uint32) for name in (
        'Number', 'MaxMhz', 'CurrentMhz', 'MhzLimit', 'MaxIdleState', 'CurrentIdleState')]


def _system_dll(name):
    if os.name != 'nt':
        raise WindowsCounterError('Native CPU and memory counters require Windows.')
    # LOAD_LIBRARY_SEARCH_SYSTEM32; never load a DLL beside a working directory.
    return c.WinDLL(name, use_last_error=True, winmode=0x800)


@lru_cache(maxsize=1)
def _native_api():
    kernel = _system_dll('kernel32.dll')
    nt = _system_dll('ntdll.dll')
    psapi = _system_dll('psapi.dll')
    power = _system_dll('powrprof.dll')
    count = kernel.GetActiveProcessorCount
    count.argtypes, count.restype = [c.c_uint16], c.c_uint32
    query = nt.NtQuerySystemInformation
    query.argtypes = [c.c_uint32, c.c_void_p, c.c_uint32, c.POINTER(c.c_uint32)]
    query.restype = c.c_int32
    memory = psapi.GetPerformanceInfo
    memory.argtypes = [c.POINTER(_PerformanceInformation), c.c_uint32]
    memory.restype = c.c_int32
    frequency = power.CallNtPowerInformation
    frequency.argtypes = [c.c_uint32, c.c_void_p, c.c_uint32, c.c_void_p, c.c_uint32]
    frequency.restype = c.c_int32
    return SimpleNamespace(processor_count=count, query_times=query, memory=memory,
                           frequency=frequency)


@lru_cache(maxsize=16)
def _array_type(record_type, count):
    if not 1 <= count <= _MAX_PROCESSORS:
        raise WindowsCounterError('Windows processor count exceeds the supported 1–1024 range.')
    return record_type * count


class WindowsCpuProvider:
    """psutil-shaped values for the Monitor's aggregate/per-core collectors.

    ``system`` excludes idle but includes interrupt/DPC execution exactly once.
    Extra interrupt/DPC subfields would be double-counted by a sum of fields.
    Aggregate CPU is summed from the same native record format as per-core CPU,
    rather than GetSystemTimes' potentially processor-group-limited totals.
    No process handles, mutable system settings, or shutdown work are owned.
    """

    def __init__(self, *, api=None):
        self._api = api if api is not None else _native_api()

    def _processor_count(self):
        count = int(self._api.processor_count(0xFFFF))  # ALL_PROCESSOR_GROUPS
        if not 1 <= count <= _MAX_PROCESSORS:
            raise WindowsCounterError('Windows processor count exceeds the supported 1–1024 range.')
        return count

    def cpu_times(self, percpu=False):
        count = self._processor_count()
        record_size = c.sizeof(_ProcessorPerformance)
        for _ in range(3):
            records = _array_type(_ProcessorPerformance, count)()
            capacity = c.sizeof(records)
            returned = c.c_uint32()
            status = int(self._api.query_times(8, records, capacity,
                                              c.byref(returned))) & 0xFFFFFFFF
            if status == 0:
                length = returned.value
                if length == 0 or length > capacity or length % record_size:
                    raise WindowsCounterError('Windows returned an invalid CPU counter buffer length.')
                values = []
                for record in records[:length // record_size]:
                    idle, kernel, user = record.IdleTime, record.KernelTime, record.UserTime
                    if min(idle, kernel, user) < 0 or kernel < idle:
                        raise WindowsCounterError('Windows returned invalid CPU timing counters.')
                    values.append(_CpuTimes(user / _TICKS_PER_SECOND,
                                            (kernel - idle) / _TICKS_PER_SECOND,
                                            idle / _TICKS_PER_SECOND))
                if percpu:
                    return values
                return _CpuTimes(*(sum(value[index] for value in values) for index in range(3)))
            if status not in _RESIZE_STATUSES:
                raise WindowsCounterError(f'Windows CPU query failed (NTSTATUS 0x{status:08X}).')
            # Processor hot-add can invalidate the count between the two APIs.
            required = returned.value
            if required and required % record_size:
                raise WindowsCounterError('Windows returned an invalid CPU counter buffer length.')
            count = max(count + 1, required // record_size, self._processor_count())
            if count > _MAX_PROCESSORS:
                raise WindowsCounterError('Windows CPU query exceeded the 1024-processor limit.')
        raise WindowsCounterError('Windows CPU topology changed too quickly to sample.')

    def virtual_memory(self):
        value = _PerformanceInformation()
        value.cb = c.sizeof(value)
        if not self._api.memory(c.byref(value), value.cb):
            raise WindowsCounterError(c.get_last_error(), 'GetPerformanceInfo failed.')
        total = int(value.PhysicalTotal) * int(value.PageSize)
        available = int(value.PhysicalAvailable) * int(value.PageSize)
        if total <= 0 or not 0 <= available <= total:
            raise WindowsCounterError('Windows returned invalid physical memory counters.')
        used = total - available
        return _Memory(total, available, round(used * 100.0 / total, 1), used, available)

    def cpu_freq(self, percpu=False):
        for _ in range(3):
            count = self._processor_count()
            records = _array_type(_ProcessorPower, count)()
            status = int(self._api.frequency(11, None, 0, records,
                                            c.sizeof(records))) & 0xFFFFFFFF
            if status == 0:
                # Like psutil on Windows, the default is the first processor's
                # reported frequency, not an invented effective-clock estimate.
                if any(record.MaxMhz == 0 for record in records):
                    raise WindowsCounterError('Windows processor frequency is unavailable.')
                values = [_Frequency(float(record.CurrentMhz), 0.0, float(record.MaxMhz))
                          for record in records]
                return values if percpu else values[0]
            if status not in _RESIZE_STATUSES:
                raise WindowsCounterError(f'Windows CPU frequency query failed (NTSTATUS 0x{status:08X}).')
        raise WindowsCounterError('Windows CPU topology changed too quickly to sample frequency.')

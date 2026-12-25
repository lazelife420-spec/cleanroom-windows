"""QA-only self-resource measurements, isolated from the Qt GUI thread.

This module reads only the calling process's timing/accounting counters. The
current-process pseudo-handle needs no close and cannot select another target.
Native reads release GIL; immutable publications never hold a lock during I/O.
"""
from __future__ import annotations

import ctypes as c
from dataclasses import dataclass, replace
from functools import lru_cache
import os
import threading
import time
from types import SimpleNamespace


class _ProcessMemory(c.Structure):
    _fields_ = [('cb', c.c_uint32), ('PageFaultCount', c.c_uint32)] + [
        (name, c.c_size_t) for name in (
            'PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
            'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage',
            'PagefileUsage', 'PeakPagefileUsage', 'PrivateUsage')]


@lru_cache(maxsize=1)
def _self_api():
    if os.name != 'nt':
        raise OSError('Native runtime resource acceptance requires Windows.')
    kernel = c.WinDLL('kernel32.dll', use_last_error=True, winmode=0x800)
    psapi = c.WinDLL('psapi.dll', use_last_error=True, winmode=0x800)
    current = kernel.GetCurrentProcess
    current.argtypes, current.restype = [], c.c_void_p
    times = kernel.GetProcessTimes
    times.argtypes = [c.c_void_p] + [c.POINTER(c.c_uint64)] * 4
    times.restype = c.c_int32
    memory = psapi.GetProcessMemoryInfo
    memory.argtypes = [c.c_void_p, c.POINTER(_ProcessMemory), c.c_uint32]
    memory.restype = c.c_int32
    handles = kernel.GetProcessHandleCount
    handles.argtypes = [c.c_void_p, c.POINTER(c.c_uint32)]
    handles.restype = c.c_int32
    uptime = kernel.GetTickCount64
    uptime.argtypes, uptime.restype = [], c.c_uint64
    return SimpleNamespace(times=times, memory=memory, handles=handles, uptime=uptime, current=current)


@dataclass(frozen=True)
class ResourceSample:
    generation: int
    observed_at: float
    cpu_seconds: float
    rss: int
    handles: int
    started_at: float
    completed_at: float
    # (API name, monotonic start, elapsed milliseconds)
    reads: tuple[tuple[str, float, float], ...] = ()
    uptime_ms: int = 0


class NativeSelfReader:
    def __init__(self, *, api=None, clock=time.monotonic):
        self.api = api if api is not None else _self_api()
        self.clock = clock
        self.last_reads = ()
        self._handle = c.c_void_p(self.api.current())
        if not self._handle:
            raise OSError('Windows did not return the current-process pseudo-handle.')

    def sample(self):
        started = self.clock()
        reads = []
        def read(name, function, *args):
            before = self.clock()
            try:
                if not function(self._handle, *args):
                    raise OSError(c.get_last_error(), name + ' failed.')
            finally:
                reads.append((name, before, (self.clock() - before) * 1000))
                self.last_reads = tuple(reads)
        times = [c.c_uint64() for _ in range(4)]
        read('GetProcessTimes', self.api.times, *(c.byref(value) for value in times))
        cpu_observed = self.clock()
        uptime_ms = int(self.api.uptime())
        memory = _ProcessMemory()
        memory.cb = c.sizeof(memory)
        read('GetProcessMemoryInfo', self.api.memory, c.byref(memory), memory.cb)
        handles = c.c_uint32()
        read('GetProcessHandleCount', self.api.handles, c.byref(handles))
        if memory.WorkingSetSize == 0:
            raise OSError('Windows returned an empty self working set.')
        return ResourceSample(0, cpu_observed, (times[2].value + times[3].value) / 10_000_000,
                              int(memory.WorkingSetSize), handles.value, started,
                              self.clock(), tuple(reads), uptime_ms)


class ResourceSampler:
    """One latest sample and bounded diagnostics; no GUI-owned object retained.

    ``request`` marks a fresh boundary: an already in-flight read cannot satisfy
    it. ``stop`` has a fixed wait bound and reports any unreturned native read,
    so a failed QA worker cannot silently pass or prevent process shutdown.
    """
    def __init__(self, *, reader_factory=NativeSelfReader, interval=0.2):
        self._factory = reader_factory
        self._interval = max(0.02, float(interval))
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._generation = 0
        self._latest = None
        self._phase = 'construction'
        self._reads = 0
        self._slow_reads = []
        self._errors = []
        self._thread = threading.Thread(target=self._run, name='Foundry QA resources', daemon=True)
        self._thread.start()

    def request(self):
        with self._lock:
            self._generation += 1
            generation = self._generation
        self._wake.set()
        return generation

    def latest(self):
        with self._lock:
            return self._latest

    def set_phase(self, phase):
        with self._lock:
            self._phase = str(phase)

    def _run(self):
        reader = None
        try:
            reader = self._factory()
            while not self._stop.is_set():
                self._wake.clear()
                with self._lock:
                    generation, phase = self._generation, self._phase
                sample = replace(reader.sample(), generation=generation)
                if self._stop.is_set():
                    break
                with self._lock:
                    self._latest = sample
                    self._reads += 1
                    for name, started, elapsed in sample.reads:
                        if elapsed >= 40 and len(self._slow_reads) < 500:
                            self._slow_reads.append({'api': name, 'monotonic': round(started, 6),
                                'milliseconds': round(elapsed, 3), 'phase': phase,
                                'sample_cpu_monotonic': sample.observed_at,
                                'sample_cpu_uptime_ms': sample.uptime_ms})
                self._wake.wait(self._interval)
        except Exception as error:
            with self._lock:
                self._errors.append({'monotonic': round(time.monotonic(), 6),
                                     'error': f'{type(error).__name__}: {error}',
                                     'native_reads': list(getattr(reader, 'last_reads', ()))})

    def diagnostics(self):
        with self._lock:
            return {'interval_ms': self._interval * 1000, 'samples': self._reads,
                    'slow_native_reads': list(self._slow_reads), 'errors': list(self._errors),
                    'latest_cpu_monotonic': self._latest.observed_at if self._latest else None,
                    'latest_cpu_uptime_ms': self._latest.uptime_ms if self._latest else None,
                    'worker_alive': self._thread.is_alive()}

    def stop(self, timeout=2.0):
        self._stop.set()
        self._wake.set()
        self._thread.join(max(0, min(2.0, timeout)))
        return not self._thread.is_alive()


class BackgroundHeartbeat:
    """Independent Python scheduler witness, separate from GUI and native reads."""
    def __init__(self, *, interval=0.016):
        self._interval = max(0.005, float(interval))
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._phase = 'construction'
        self._phases = {}
        self._slow = []
        self._errors = []
        self._thread = threading.Thread(target=self._run, name='Foundry QA heartbeat', daemon=True)
        self._thread.start()

    def set_phase(self, phase):
        with self._lock:
            self._phase = str(phase)

    def _run(self):
        try:
            self._observe()
        except Exception as error:
            with self._lock:
                self._errors.append(f'{type(error).__name__}: {error}')

    def _observe(self):
        last = time.monotonic()
        uptime = _self_api().uptime if os.name == 'nt' else None
        while not self._stop.wait(self._interval):
            now = time.monotonic()
            gap = (now - last) * 1000
            last = now
            uptime_ms = int(uptime()) if gap > 100 and uptime is not None else None
            with self._lock:
                phase = self._phase
                values = self._phases.setdefault(phase, {'beats': 0, 'maximum_gap_ms': 0.0})
                values['beats'] += 1
                values['maximum_gap_ms'] = max(values['maximum_gap_ms'], round(gap, 3))
                if gap > 100 and len(self._slow) < 500:
                    self._slow.append({'monotonic': round(now, 6),
                                       'milliseconds': round(gap, 3), 'phase': phase,
                                       'uptime_ms': uptime_ms})

    def diagnostics(self):
        with self._lock:
            return {'interval_ms': self._interval * 1000,
                    'phases': {name: dict(values) for name, values in self._phases.items()},
                    'slow_heartbeats': list(self._slow), 'errors': list(self._errors),
                    'worker_alive': self._thread.is_alive()}

    def stop(self, timeout=2.0):
        self._stop.set()
        self._thread.join(max(0, min(2.0, timeout)))
        return not self._thread.is_alive()

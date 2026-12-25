"""Read-only system counters and optional Windows PDH GPU engine measurements."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from functools import lru_cache
import math
import os
import re
import time

import psutil

from final_zero.telemetry import MetricCollector


class WindowsCounterProvider:
    """Native Windows reads release the GIL while the operating system works.

    Keeping psutil's synchronous Windows C calls on a Python worker thread is
    insufficient: those calls hold the interpreter lock and can freeze Qt's
    Python callbacks. This provider never silently falls back to those calls.
    """
    def __init__(self):
        from foundry_monitor.windows_cpu import WindowsCpuProvider
        from foundry_monitor.windows_io import WindowsIoProvider
        self.cpu = WindowsCpuProvider()
        self.io = WindowsIoProvider()

    def cpu_times(self, percpu=False):
        return self.cpu.cpu_times(percpu=percpu)

    def virtual_memory(self):
        return self.cpu.virtual_memory()

    def cpu_freq(self):
        return self.cpu.cpu_freq()

    def disk_io_counters(self, perdisk=False, nowrap=False):
        return self.io.disk_io_counters(perdisk=perdisk, nowrap=nowrap)

    def net_io_counters(self, pernic=False, nowrap=False):
        return self.io.net_io_counters(pernic=pernic, nowrap=nowrap)

    def net_if_stats(self):
        return self.io.net_if_stats()

    def net_if_addrs(self):
        return self.io.net_if_addrs()

    def reset(self):
        self.io.reset()

    def close(self):
        for provider in (self.io, self.cpu):
            close = getattr(provider, 'close', None)
            if close:
                close()


@lru_cache(maxsize=1)
def _windows_memory_api():
    """ctypes pointer types must be stable: its global type cache owns them."""
    import ctypes
    from ctypes import wintypes
    class Information(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD)] + [(name, ctypes.c_size_t) for name in (
            'CommitTotal', 'CommitLimit', 'CommitPeak', 'PhysicalTotal', 'PhysicalAvailable',
            'SystemCache', 'KernelTotal', 'KernelPaged', 'KernelNonpaged', 'PageSize')] + [
            ('HandleCount', wintypes.DWORD), ('ProcessCount', wintypes.DWORD), ('ThreadCount', wintypes.DWORD)]
    dll = ctypes.WinDLL('psapi', use_last_error=True)
    dll.GetPerformanceInfo.argtypes = [ctypes.POINTER(Information), wintypes.DWORD]
    dll.GetPerformanceInfo.restype = wintypes.BOOL
    return dll.GetPerformanceInfo, Information


def windows_memory():
    if os.name != 'nt':
        return {}
    import ctypes
    read, Information = _windows_memory_api()
    value = Information()
    value.cb = ctypes.sizeof(value)
    if not read(ctypes.byref(value), value.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return {'commit_used': value.CommitTotal * value.PageSize,
            'commit_limit': value.CommitLimit * value.PageSize,
            'commit_peak': value.CommitPeak * value.PageSize,
            'system_cache': value.SystemCache * value.PageSize,
            'kernel_paged': value.KernelPaged * value.PageSize,
            'kernel_nonpaged': value.KernelNonpaged * value.PageSize,
            'process_count': value.ProcessCount, 'thread_count': value.ThreadCount,
            'handle_count': value.HandleCount}


@lru_cache(maxsize=1)
def _gpu_item_type():
    import ctypes
    from ctypes import wintypes as wt
    class ValueUnion(ctypes.Union):
        _fields_ = [('longValue', wt.LONG), ('doubleValue', ctypes.c_double), ('largeValue', ctypes.c_longlong), ('stringValue', wt.LPCWSTR)]
    class Value(ctypes.Structure):
        _anonymous_ = ('value',)
        _fields_ = [('status', wt.DWORD), ('value', ValueUnion)]
    class Item(ctypes.Structure):
        _fields_ = [('name', wt.LPWSTR), ('value', Value)]
    return Item


def group_gpu_engines(values):
    """PDH exposes each process's engine use; sum by physical engine, then max."""
    engines = {}
    for name, value in values:
        if not math.isfinite(value) or value < 0:
            continue
        match = re.search(r'(luid_.*?_phys_\d+_eng_\d+_engtype_.+)', name)
        if match is None:
            continue
        key = match.group(1)
        engines[key] = min(100.0, engines.get(key, 0.0) + value)
    rows = [{'engine': key, 'percent': round(value, 2)} for key, value in sorted(engines.items())]
    return rows, max((row['percent'] for row in rows), default=None)


class GpuCollector:
    """An optional per-worker PDH query; no driver or privileged helper is installed."""
    def __init__(self, path=r'\GPU Engine(*)\Utilization Percentage'):
        self.query = None
        self.counter = None
        self.error = ''
        self._samples = 0
        if os.name != 'nt':
            self.error = 'GPU engine counters require Windows.'
            return
        import ctypes
        from ctypes import wintypes
        self.ctypes, self.wintypes = ctypes, wintypes
        self.dll = ctypes.WinDLL('pdh')
        self.dll.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)]
        self.dll.PdhOpenQueryW.restype = wintypes.LONG
        self.dll.PdhAddEnglishCounterW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE)]
        self.dll.PdhAddEnglishCounterW.restype = wintypes.LONG
        self.dll.PdhCollectQueryData.argtypes = [wintypes.HANDLE]
        self.dll.PdhCollectQueryData.restype = wintypes.LONG
        self.dll.PdhGetFormattedCounterArrayW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        self.dll.PdhGetFormattedCounterArrayW.restype = wintypes.LONG
        self.dll.PdhCloseQuery.argtypes = [wintypes.HANDLE]
        self.dll.PdhCloseQuery.restype = wintypes.LONG
        query, counter = wintypes.HANDLE(), wintypes.HANDLE()
        code = self.dll.PdhOpenQueryW(None, 0, ctypes.byref(query))
        if not code:
            self.query = query
            code = self.dll.PdhAddEnglishCounterW(query, path, 0, ctypes.byref(counter))
        if code:
            self.error = f'GPU counters unavailable (PDH 0x{code & 0xffffffff:08X}).'
            self.close()
        else:
            self.counter = counter

    def raw_sample(self):
        if not self.query:
            return [], self.error
        ctypes, wt = self.ctypes, self.wintypes
        code = self.dll.PdhCollectQueryData(self.query)
        self._samples += 1
        if code or self._samples < 2:
            return [], f'GPU counters unavailable (PDH 0x{code & 0xffffffff:08X}).' if code else 'GPU counters warming up.'
        Item = _gpu_item_type()
        for _ in range(3):
            size, count = wt.DWORD(), wt.DWORD()
            code = self.dll.PdhGetFormattedCounterArrayW(self.counter, 0x200, ctypes.byref(size), ctypes.byref(count), None)
            if (code & 0xffffffff) != 0x800007d2 or not 0 < size.value <= 16 * 1024 * 1024:
                break
            buffer = ctypes.create_string_buffer(size.value)
            code = self.dll.PdhGetFormattedCounterArrayW(self.counter, 0x200, ctypes.byref(size), ctypes.byref(count), buffer)
            if (code & 0xffffffff) == 0x800007d2:
                continue
            if code or count.value > 100_000 or count.value * ctypes.sizeof(Item) > size.value:
                break
            items = ctypes.cast(buffer, ctypes.POINTER(Item))
            values = [(items[i].name, items[i].value.doubleValue) for i in range(count.value)
                      if items[i].value.status in (0, 1) and items[i].name]
            return values, '' if values else 'The driver or virtual machine exposes no accessible counter instances.'
        return [], f'GPU sample unavailable (PDH 0x{code & 0xffffffff:08X}).'

    def sample(self):
        values, error = self.raw_sample()
        rows, busiest = group_gpu_engines(values)
        return {'gpu_engines': rows, 'gpu_percent': busiest, 'gpu_error': error}

    def close(self):
        if self.query:
            self.dll.PdhCloseQuery(self.query)
            self.query = None


class IoSnapshotProvider:
    """Share one OS I/O snapshot between totals and individual devices.

    psutil's Windows disk and all-platform network aggregate functions sum
    the same underlying named tuples returned by their per-device variants.
    Linux disk totals intentionally use different partition semantics.
    """
    def __init__(self, provider):
        self.provider = provider
        self.combine_disks = os.name == 'nt' or provider is not psutil
        self.cache, self.names, self.changed = {}, {}, set()

    def reset(self):
        self.cache.clear()
        self.changed.clear()
        reset = getattr(self.provider, 'reset', None)
        if reset:
            reset()

    def __getattr__(self, name):
        return getattr(self.provider, name)

    def _read(self, name, per_device, nowrap):
        if name not in self.cache:
            try:
                values = getattr(self.provider, name)(**{per_device: True, 'nowrap': nowrap}) or {}
                self.cache[name] = values
                identifiers = frozenset(values)
                if self.names.get(name) != identifiers:
                    self.changed.add(name)
                self.names[name] = identifiers
            except Exception:
                self.cache[name] = None
                self.names.pop(name, None)
        values = self.cache[name]
        if values is None:
            raise OSError('Device counters unavailable.')
        return values

    @staticmethod
    def _sum(values):
        if not values:
            return None
        records = list(values.values())
        return type(records[0])(*(sum(fields) for fields in zip(*records)))

    def disk_io_counters(self, perdisk=False, nowrap=False):
        if not self.combine_disks and not perdisk:
            return self.provider.disk_io_counters(nowrap=nowrap)
        values = self._read('disk_io_counters', 'perdisk', nowrap)
        return values if perdisk else self._sum(values)

    def net_io_counters(self, pernic=False, nowrap=False):
        values = self._read('net_io_counters', 'pernic', nowrap)
        return values if pernic else self._sum(values)


class SystemCollector:
    """One sample owns aggregate, per-core, per-device and optional GPU counters."""
    def __init__(self, provider=None, clock=time.monotonic, gpu_factory=GpuCollector, memory_reader=windows_memory,
                 sensors_factory=None):
        native_sensors = provider is None or provider is psutil
        if provider is None:
            provider = WindowsCounterProvider() if os.name == 'nt' else psutil
        self.provider, self.clock = provider, clock
        self.io_provider = IoSnapshotProvider(provider)
        self.aggregate = MetricCollector(self.io_provider, clock)
        try:
            self.gpu = gpu_factory()
        except Exception:
            self.gpu = None
        self.memory_reader = memory_reader
        self._cores, self._disks, self._net = None, {}, {}
        self._metadata_at = None
        self._adapter_metadata = {}
        self._metadata_error = ''
        self.sensors = None
        try:
            if sensors_factory is None and native_sensors:
                from foundry_monitor.sensors import SensorCollector
                sensors_factory = SensorCollector
            if sensors_factory is not None:
                self.sensors = sensors_factory()
        except Exception:
            pass

    @staticmethod
    def _delta(current, previous, fields, now):
        if previous is None or now <= previous[0]:
            return {field: None for field in fields}
        result = {}
        for field in fields:
            value, before = getattr(current, field, None), getattr(previous[1], field, None)
            result[field] = ((value - before) / (now - previous[0])
                             if value is not None and before is not None and value >= before else None)
        return result

    def sample(self):
        self.io_provider.reset()
        result = asdict(self.aggregate.sample())
        for name, fields in (('disk_io_counters', ('disk_read_bps', 'disk_write_bps')),
                             ('net_io_counters', ('net_recv_bps', 'net_sent_bps'))):
            if name in self.io_provider.changed:
                # Adding/removing a device changes the cumulative sum itself;
                # that discontinuity is a fresh baseline, not transfer traffic.
                for field in fields:
                    result[field] = None
        result['recorded_at_utc'] = datetime.now(timezone.utc).isoformat()
        now = result['sampled_at']
        issues = [result['error']] if result['error'] else []
        result.update(cpu_cores=[], disks=[], adapters=[], memory={}, cpu_frequency_mhz=None,
                      gpu_engines=[], gpu_percent=None, gpu_error='')
        try:
            current = [MetricCollector._cpu_values(value) for value in self.provider.cpu_times(percpu=True)[:1024]]
            if self._cores is None or len(current) != len(self._cores):
                result['cpu_cores'] = [None] * len(current)
            else:
                for latest, previous in zip(current, self._cores):
                    deltas = {key: latest[key] - previous.get(key, latest[key]) for key in latest}
                    total = sum(deltas.values()) - deltas.get('guest', 0) - deltas.get('guest_nice', 0)
                    valid = total > 0 and min(deltas.values()) >= 0
                    result['cpu_cores'].append(max(0, min(100, (total - deltas['idle'] - deltas.get('iowait', 0)) / total * 100)) if valid else None)
            self._cores = current
        except Exception:
            self._cores = None
            issues.append('Per-core CPU unavailable')
        try:
            frequency = self.provider.cpu_freq()
            if frequency:
                result['cpu_frequency_mhz'] = frequency.current
        except Exception:
            issues.append('CPU frequency unavailable')
        try:
            result['memory'] = self.memory_reader()
        except Exception:
            issues.append('Commit/kernel memory unavailable')
        try:
            disks = dict(list(self.io_provider.disk_io_counters(perdisk=True, nowrap=False).items())[:256])
            for name, counters in disks.items():
                rates = self._delta(counters, self._disks.get(name), ('read_bytes', 'write_bytes', 'read_count', 'write_count', 'busy_time'), now)
                result['disks'].append({'name': name, 'read_bps': rates['read_bytes'], 'write_bps': rates['write_bytes'],
                    'read_iops': rates['read_count'], 'write_iops': rates['write_count'],
                    'busy_percent': min(100, rates['busy_time'] / 10) if rates['busy_time'] is not None else None})
            self._disks = {name: (now, counters) for name, counters in disks.items()}
        except Exception:
            self._disks = {}
            issues.append('Per-disk counters unavailable')
        try:
            # The native provider owns the ten-second address/membership cache;
            # stacking another timer can keep labels stale for twenty seconds.
            if (isinstance(self.provider, WindowsCounterProvider) or self._metadata_at is None or
                    now < self._metadata_at or now - self._metadata_at >= 10):
                try:
                    stats, addresses = self.provider.net_if_stats(), self.provider.net_if_addrs()
                    self._adapter_metadata = {name: {'up': value.isup, 'speed_mbps': value.speed,
                        'addresses': [entry.address for entry in addresses.get(name, [])[:32]]}
                        for name, value in list(stats.items())[:256]}
                    self._metadata_error = ''
                except Exception:
                    self._adapter_metadata = {}
                    self._metadata_error = 'Network adapter metadata unavailable'
                self._metadata_at = now
            if self._metadata_error:
                issues.append(self._metadata_error)
            network = dict(list(self.io_provider.net_io_counters(pernic=True, nowrap=False).items())[:256])
            for name, counters in network.items():
                rates = self._delta(counters, self._net.get(name), ('bytes_recv', 'bytes_sent', 'packets_recv', 'packets_sent', 'errin', 'errout', 'dropin', 'dropout'), now)
                result['adapters'].append({'name': name, 'recv_bps': rates['bytes_recv'], 'sent_bps': rates['bytes_sent'],
                    'recv_pps': rates['packets_recv'], 'sent_pps': rates['packets_sent'],
                    'errors_per_sec': None if rates['errin'] is None or rates['errout'] is None else rates['errin'] + rates['errout'],
                    'drops_per_sec': None if rates['dropin'] is None or rates['dropout'] is None else rates['dropin'] + rates['dropout'],
                    **self._adapter_metadata.get(name, {})})
            self._net = {name: (now, counters) for name, counters in network.items()}
        except Exception:
            self._net = {}
            issues.append('Network adapter counters unavailable')
        try:
            if self.gpu is None:
                result['gpu_error'] = 'GPU engine counters could not be initialized.'
            else:
                result.update(self.gpu.sample())
        except Exception:
            result['gpu_error'] = 'GPU engine query unavailable.'
        result.update(sensor_devices=[], sensor_error='Hardware sensors unavailable.', gpu_memory=[],
                      npu_error='NPU monitoring is unavailable in this build.')
        if self.sensors is not None:
            try:
                result.update(self.sensors.sample())
            except Exception:
                result['sensor_error'] = 'Hardware sensor query unavailable.'
        result['error'] = '; '.join(issues)
        return result

    def close(self):
        try:
            if self.gpu is not None:
                self.gpu.close()
        finally:
            try:
                if self.sensors is not None:
                    self.sensors.close()
            finally:
                close = getattr(self.provider, 'close', None)
                if close:
                    close()

"""Optional, read-only installed NVML sensors and Windows GPU memory counters.

No SDK, service or driver is installed. NVML is loaded only from trusted absolute
driver locations. Unsupported WDDM fields stay None, including memory use.
"""
from __future__ import annotations

import ctypes
from functools import lru_cache
import math
import os
from pathlib import Path


@lru_cache(maxsize=1)
def _nvml_types():
    class Memory(ctypes.Structure):
        _fields_ = [('total', ctypes.c_ulonglong), ('free', ctypes.c_ulonglong), ('used', ctypes.c_ulonglong)]
    class Utilization(ctypes.Structure):
        _fields_ = [('gpu', ctypes.c_uint), ('memory', ctypes.c_uint)]
    return Memory, Utilization


def _load_nvml():
    if os.name != 'nt':
        raise OSError('NVML requires Windows in this build.')
    candidates = [Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/nvml.dll',
        Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'NVIDIA Corporation/NVSMI/nvml.dll']
    for path in candidates:
        if path.is_absolute() and path.is_file():
            # LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS.
            return ctypes.CDLL(str(path), winmode=0x1100)
    raise OSError('An installed NVIDIA management library was not found.')


class NvmlSensors:
    def __init__(self, loader=_load_nvml):
        self.dll = None
        self.devices = []
        self.error = ''
        self.functions = {}
        try:
            self.dll = loader()
            init = self._function('nvmlInit_v2', [])
            if init is None or init():
                self.dll = None
                self.error = 'Installed NVIDIA sensors could not be initialized.'
                return
            count = ctypes.c_uint()
            read_count = self._function('nvmlDeviceGetCount_v2', [ctypes.POINTER(ctypes.c_uint)])
            handle_at = self._function('nvmlDeviceGetHandleByIndex_v2', [ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)])
            if read_count is None or handle_at is None or read_count(ctypes.byref(count)):
                self.error = 'NVIDIA device enumeration is unavailable.'
                return
            for index in range(min(count.value, 32)):
                handle = ctypes.c_void_p()
                if not handle_at(index, ctypes.byref(handle)):
                    self.devices.append((index, handle))
            if not self.devices:
                self.error = 'No accessible NVIDIA sensor devices.'
        except Exception:
            self.close()
            self.error = 'NVIDIA sensors unavailable; an installed compatible management library is required.'

    def _function(self, name, arguments):
        if name not in self.functions:
            function = getattr(self.dll, name, None)
            if function is not None:
                function.argtypes, function.restype = arguments, ctypes.c_int
            self.functions[name] = function
        return self.functions[name]

    def _unsigned(self, name, handle, *extra):
        value = ctypes.c_uint()
        function = self._function(name, [ctypes.c_void_p] + [ctypes.c_uint] * len(extra) + [ctypes.POINTER(ctypes.c_uint)])
        return value.value if function is not None and not function(handle, *extra, ctypes.byref(value)) else None

    def sample(self):
        Memory, Utilization = _nvml_types()
        rows = []
        for index, handle in self.devices:
            name = ctypes.create_string_buffer(128)
            function = self._function('nvmlDeviceGetName', [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint])
            title = name.value.decode('utf-8', errors='replace') if function and not function(handle, name, len(name)) else f'NVIDIA GPU {index}'
            identifier = ctypes.create_string_buffer(128)
            identity_function = self._function('nvmlDeviceGetUUID', [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint])
            stable_id = identifier.value.decode('ascii', errors='replace') if identity_function and not identity_function(handle, identifier, len(identifier)) else ''
            stable_id = stable_id if stable_id.startswith('GPU-') and stable_id.isprintable() else ''
            row = {'id': 'nvml:' + stable_id if stable_id else '', 'index': index, 'name': title, 'source': 'Installed NVIDIA NVML',
                   'temperature_c': self._unsigned('nvmlDeviceGetTemperature', handle, 0),
                   'fan_percent': self._unsigned('nvmlDeviceGetFanSpeed', handle),
                   'power_w': None, 'memory_used': None, 'memory_total': None, 'memory_percent': None,
                   'gpu_percent': None}
            power = self._unsigned('nvmlDeviceGetPowerUsage', handle)
            row['power_w'] = power / 1000 if power is not None else None
            memory = Memory()
            function = self._function('nvmlDeviceGetMemoryInfo', [ctypes.c_void_p, ctypes.POINTER(Memory)])
            if function and not function(handle, ctypes.byref(memory)) and 0 <= memory.used <= memory.total < 2**63 and memory.total:
                row.update(memory_used=memory.used, memory_total=memory.total, memory_percent=memory.used / memory.total * 100)
            utilization = Utilization()
            function = self._function('nvmlDeviceGetUtilizationRates', [ctypes.c_void_p, ctypes.POINTER(Utilization)])
            if function and not function(handle, ctypes.byref(utilization)) and utilization.gpu <= 100:
                row['gpu_percent'] = utilization.gpu
            rows.append(row)
        return rows

    def close(self):
        if self.dll is not None:
            shutdown = getattr(self.dll, 'nvmlShutdown', None)
            if shutdown is not None:
                shutdown.argtypes, shutdown.restype = [], ctypes.c_int
                shutdown()
            self.dll = None
        self.devices.clear()


class SensorCollector:
    def __init__(self, nvml_factory=NvmlSensors, counter_factory=None):
        if counter_factory is None:
            from foundry_monitor.counters import GpuCollector
            counter_factory = GpuCollector
        self.nvml = nvml_factory()
        self.counters = {}
        for field, name in (('dedicated_used', 'Dedicated Usage'), ('shared_used', 'Shared Usage')):
            try:
                self.counters[field] = counter_factory('\\GPU Adapter Memory(*)\\' + name)
            except Exception:
                pass

    def sample(self):
        rows, errors = {}, []
        for field, counter in self.counters.items():
            try:
                values, error = counter.raw_sample()
                if error:
                    errors.append(error)
                for name, value in values[:256]:
                    if math.isfinite(value) and 0 <= value < 2**63:
                        rows.setdefault(name, {'id': name, 'dedicated_used': None, 'shared_used': None})[field] = int(value)
            except Exception:
                errors.append('Windows GPU memory sample unavailable.')
        try:
            sensor_rows, sensor_error = self.nvml.sample(), self.nvml.error
        except Exception:
            sensor_rows, sensor_error = [], 'Installed NVIDIA sensor query unavailable.'
        return {'sensor_devices': sensor_rows, 'sensor_error': sensor_error,
                'gpu_memory': list(rows.values()), 'gpu_memory_error': '; '.join(dict.fromkeys(errors))}

    def close(self):
        self.nvml.close()
        for counter in self.counters.values():
            counter.close()

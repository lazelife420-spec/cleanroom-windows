"""The live Windows sampler must not re-enter GIL-holding psutil APIs."""
import os
import time

import psutil
import pytest

from foundry_monitor.counters import SystemCollector, WindowsCounterProvider


@pytest.mark.skipif(os.name != 'nt', reason='Native Windows counter integration')
def test_default_collector_uses_native_reads_without_psutil_fallback(monkeypatch):
    forbidden_calls = []
    def forbidden(*args, **kwargs):
        forbidden_calls.append(True)
        raise AssertionError('The native Windows sampler re-entered psutil.')
    for name in ('cpu_times', 'cpu_freq', 'virtual_memory', 'disk_io_counters',
                 'net_io_counters', 'net_if_stats', 'net_if_addrs'):
        monkeypatch.setattr(psutil, name, forbidden)
    class NoGpu:
        def sample(self):
            return {'gpu_percent': None, 'gpu_error': 'Fixture provider unavailable'}
        def close(self):
            pass
    collector = SystemCollector(gpu_factory=NoGpu, sensors_factory=lambda: None)
    try:
        first = collector.sample()
        time.sleep(.06)
        second = collector.sample()
        assert isinstance(collector.provider, WindowsCounterProvider)
        assert not forbidden_calls
        assert first['cpu_percent'] is None
        assert second['cpu_percent'] is not None and 0 <= second['cpu_percent'] <= 100
        assert second['cpu_cores'] and all(value is None or 0 <= value <= 100 for value in second['cpu_cores'])
        assert second['ram_total'] > 0 and 0 <= second['ram_percent'] <= 100
        assert second['adapters'] and len({row['name'] for row in second['adapters']}) == len(second['adapters'])
    finally:
        collector.close()

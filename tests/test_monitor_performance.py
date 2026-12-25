from collections import namedtuple
import csv
import ctypes
import os

import pytest

from foundry_monitor.counters import SystemCollector, group_gpu_engines, windows_memory, _gpu_item_type
from foundry_monitor.performance import PerformancePage, export_history, history_value
from tests.test_monitor_tray import app as app_fixture, tray as tray_fixture, sample, dispose

app = app_fixture
tray = tray_fixture


Cpu = namedtuple('Cpu', 'user system idle')
Memory = namedtuple('Memory', 'total available')
Disk = namedtuple('Disk', 'read_bytes write_bytes read_count write_count busy_time')
Network = namedtuple('Network', 'bytes_recv bytes_sent packets_recv packets_sent errin errout dropin dropout')


class NoGpu:
    def sample(self):
        return {'gpu_percent': None, 'gpu_engines': [], 'gpu_error': 'Not exposed by this device.'}
    def close(self): pass


class Provider:
    def __init__(self): self.tick = 0
    def cpu_times(self, percpu=False):
        value = Cpu(100+self.tick*2, 100+self.tick, 800+self.tick*7)
        return [value, value] if percpu else value
    def virtual_memory(self): return Memory(1000, 400)
    def cpu_freq(self): return namedtuple('Frequency', 'current')(3600)
    def disk_io_counters(self, perdisk=False, nowrap=False):
        value = Disk(1000+self.tick*100, 2000+self.tick*200, 10+self.tick, 20+self.tick*2, 100+self.tick*100)
        return {'Disk0': value} if perdisk else value
    def net_io_counters(self, pernic=False, nowrap=False):
        value = Network(1000+self.tick*300, 2000+self.tick*400, 1+self.tick, 2+self.tick, 0, 0, 0, 0)
        return {'Ethernet': value} if pernic else value
    def net_if_stats(self): return {'Ethernet': namedtuple('Stats', 'isup speed')(True, 1000)}
    def net_if_addrs(self): return {'Ethernet': [namedtuple('Address', 'address')('192.0.2.1')]}


def test_real_delta_semantics_warmup_reset_and_individual_devices():
    provider = Provider()
    collector = SystemCollector(provider, lambda: provider.tick, NoGpu, lambda: {'commit_used': 10})
    first = collector.sample()
    assert first['cpu_percent'] is None and first['cpu_cores'] == [None, None]
    assert first['disks'][0]['read_bps'] is None
    provider.tick = 2
    second = collector.sample()
    assert second['cpu_percent'] == 30
    assert second['cpu_cores'] == [30, 30]
    assert second['disks'][0]['read_bps'] == 100
    assert second['disks'][0]['busy_percent'] == 10
    assert second['adapters'][0]['recv_bps'] == 300
    assert second['adapters'][0]['addresses'] == ['192.0.2.1']
    provider.tick = 1
    reset = collector.sample()
    assert reset['cpu_percent'] is None and reset['disks'][0]['read_bps'] is None
    assert reset['gpu_percent'] is None and reset['gpu_error']


def test_gpu_total_is_busiest_engine_not_sum_of_independent_engines():
    rows, percent = group_gpu_engines([
        ('pid_1_luid_0x0_0x1_phys_0_eng_0_engtype_3D', 40),
        ('pid_2_luid_0x0_0x1_phys_0_eng_0_engtype_3D', 35),
        ('pid_1_luid_0x0_0x1_phys_0_eng_1_engtype_Copy', 50),
        ('pid_3_luid_0x0_0x1_phys_0_eng_0_engtype_3D', float('nan'))])
    assert len(rows) == 2 and percent == 75


def test_counter_failure_is_partial_without_inventing_zero():
    provider = Provider()
    provider.disk_io_counters = lambda **kwargs: (_ for _ in ()).throw(OSError('Unavailable'))
    collector = SystemCollector(provider, lambda: provider.tick, NoGpu, lambda: {})
    first = collector.sample()
    assert first['disk_read_bps'] is None and first['disks'] == []
    assert first['ram_percent'] == 60
    assert 'Disk' in first['error'] or 'disk' in first['error']


def test_totals_and_device_rates_share_one_windows_query_and_timestamp():
    provider = Provider()
    calls = {'disk': 0, 'network': 0}
    original_disk, original_network = provider.disk_io_counters, provider.net_io_counters
    def disk(**kwargs):
        calls['disk'] += 1
        assert kwargs == {'perdisk': True, 'nowrap': False}
        return original_disk(**kwargs)
    def network(**kwargs):
        calls['network'] += 1
        assert kwargs == {'pernic': True, 'nowrap': False}
        return original_network(**kwargs)
    provider.disk_io_counters, provider.net_io_counters = disk, network
    collector = SystemCollector(provider, lambda: provider.tick, NoGpu, lambda: {})
    try:
        collector.sample()
        provider.tick = 2
        row = collector.sample()
        assert calls == {'disk': 2, 'network': 2}
        assert row['disk_read_bps'] == row['disks'][0]['read_bps'] == 100
        assert row['net_recv_bps'] == row['adapters'][0]['recv_bps'] == 300
    finally:
        collector.close()


def test_failed_shared_counter_read_is_not_retried_within_the_same_frame():
    provider = Provider()
    calls = []
    original = provider.net_io_counters
    def network(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise OSError('Temporary counter failure')
        return original(**kwargs)
    provider.net_io_counters = network
    collector = SystemCollector(provider, lambda: provider.tick, NoGpu, lambda: {})
    try:
        row = collector.sample()
        assert len(calls) == 1 and row['net_recv_bps'] is None and row['adapters'] == []
        provider.tick = 1
        recovered = collector.sample()
        assert len(calls) == 2 and recovered['net_recv_bps'] is None
        provider.tick = 2
        assert collector.sample()['net_recv_bps'] == 300 and len(calls) == 3
    finally:
        collector.close()


def test_device_addition_rebaselines_total_without_truncating_totals_to_display_limit():
    provider = Provider()
    count = [300]
    provider.net_io_counters = lambda **kwargs: {
        f'NIC {index}': Network(1000 + provider.tick * 100, 0, 0, 0, 0, 0, 0, 0) for index in range(count[0])}
    collector = SystemCollector(provider, lambda: provider.tick, NoGpu, lambda: {})
    try:
        collector.sample()
        provider.tick = 1
        row = collector.sample()
        assert len(row['adapters']) == 256 and row['net_recv_bps'] == 30_000
        count[0] += 1
        provider.tick = 2
        added = collector.sample()
        assert added['net_recv_bps'] is None and added['adapters'][0]['recv_bps'] == 100
        provider.tick = 3
        assert collector.sample()['net_recv_bps'] == 30_100
    finally:
        collector.close()


def test_optional_gpu_and_interface_metadata_failure_preserve_live_counters():
    provider = Provider()
    def unavailable():
        raise OSError('Not supported')
    provider.net_if_stats = unavailable
    provider.cpu_freq = unavailable
    collector = SystemCollector(provider, lambda: provider.tick, unavailable, lambda: {})
    collector.sample()
    provider.tick = 1
    second = collector.sample()
    assert second['cpu_percent'] == 30
    assert second['cpu_cores'] == [30, 30] and second['cpu_frequency_mhz'] is None
    assert second['adapters'][0]['recv_bps'] == 300
    assert 'metadata unavailable' in second['error']
    assert second['gpu_percent'] is None and 'initialized' in second['gpu_error']
    collector.close()


@pytest.mark.parametrize('initial_state', ['empty', 'stats_error', 'addresses_error'])
def test_empty_or_failed_adapter_metadata_waits_ten_seconds_before_retry(initial_state):
    provider = Provider()
    calls = {'stats': 0, 'addresses': 0}
    original_stats, original_addresses = provider.net_if_stats, provider.net_if_addrs

    def stats():
        calls['stats'] += 1
        if provider.tick < 10:
            if initial_state == 'stats_error':
                raise OSError('Temporary inventory failure')
            if initial_state == 'empty':
                return {}
        return original_stats()

    def addresses():
        calls['addresses'] += 1
        if provider.tick < 10 and initial_state == 'addresses_error':
            raise OSError('Temporary address failure')
        return original_addresses()

    provider.net_if_stats, provider.net_if_addrs = stats, addresses
    collector = SystemCollector(provider, lambda: provider.tick, NoGpu, lambda: {})
    try:
        first = collector.sample()
        expected = {'stats': 1, 'addresses': 0 if initial_state == 'stats_error' else 1}
        assert calls == expected, 'The first sample must query even at monotonic time zero.'
        assert 'addresses' not in first['adapters'][0]
        for tick in (.5, 1, 9.999):
            provider.tick = tick
            row = collector.sample()
            assert calls == expected
            assert row['adapters'][0]['recv_bps'] == pytest.approx(300)
            assert ('metadata unavailable' in row['error']) == (initial_state != 'empty')
        provider.tick = 10
        recovered = collector.sample()
        assert calls == {name: count + 1 for name, count in expected.items()}
        assert recovered['adapters'][0]['addresses'] == ['192.0.2.1']
        assert 'metadata unavailable' not in recovered['error']
        provider.tick = 19.999
        collector.sample()
        assert calls['stats'] == 2
        provider.tick = 20
        collector.sample()
        assert calls['stats'] == 3
    finally:
        collector.close()


@pytest.mark.skipif(os.name != 'nt', reason='Windows native API')
def test_native_counter_structures_do_not_accumulate_per_sample():
    first = windows_memory()
    pointer = ctypes.POINTER(_gpu_item_type())
    before = len(ctypes._pointer_type_cache)
    for _ in range(30):
        assert windows_memory()['commit_limit'] > 0
        assert ctypes.POINTER(_gpu_item_type()) is pointer
    assert first['commit_limit'] > 0
    assert len(ctypes._pointer_type_cache) == before


def test_performance_page_uses_existing_sampler_and_exposes_missing_state(tray, app):
    controller, _ = tray
    page = PerformancePage(controller)
    page.show()
    app.processEvents()
    controller._sample(dict(sample(), cpu_cores=[10, None], disks=[], adapters=[], memory={},
                            gpu_engines=[], gpu_percent=None, gpu_error='Driver does not expose GPU counters'))
    app.processEvents()
    assert page.cores.rowCount() == 0, 'Hidden table tabs defer their work until selected.'
    assert 'Unavailable' in page.cards['gpu'].reading.text()
    assert page.cards['cpu'].graph.history[-1]['cpu_percent'] == 37
    assert 'Driver' in page.note.text()
    page.tabs.setCurrentIndex(1)
    assert page.cores.rowCount() == 2
    assert page.cores.item(1, 1).text() == 'Unavailable'
    page.cores.selectRow(1)
    assert page.device_cards['core'].graph.fields == (('core', 1),)
    assert history_value(controller.history[-1], ('core', 0)) == 10
    assert history_value(controller.history[-1], ('core', 1)) is None
    assert history_value(controller.history[-1], ('core', 5)) is None
    controller._sample(dict(sample(), cpu_cores=[], disks=[], adapters=[]))
    assert page.cores.rowCount() == 0
    assert 'Unavailable' in page.device_cards['core'].reading.text()
    controller.set_paused(True)
    assert 'PAUSED' in page.state.text()
    page.close()
    dispose(page)


def test_device_histories_retain_numeric_samples_without_interface_metadata(tray):
    controller, _ = tray
    controller._sample(dict(sample(), cpu_cores=[25],
        disks=[{'name': 'Disk0', 'read_bps': 100, 'write_bps': 200, 'busy_percent': None}],
        adapters=[{'name': 'Ethernet', 'recv_bps': 300, 'sent_bps': 400, 'addresses': ['192.0.2.1']}]))
    row = controller.history[-1]
    assert history_value(row, ('disk_history', 'Disk0', 'read_bps')) == 100
    assert history_value(row, ('network_history', 'Ethernet', 'sent_bps')) == 400
    assert history_value(row, ('disk_history', 'Gone', 'read_bps')) is None
    assert 'addresses' not in row['network_history']['Ethernet']


def test_csv_export_preserves_missing_values_and_exact_retained_samples(tmp_path):
    path = tmp_path/'history.csv'
    export_history([dict(sample(10), cpu_percent=None, recorded_at_utc='2026-11-04T00:00:00+00:00')], path)
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1 and rows[0]['cpu_percent'] == ''
    assert rows[0]['ram_percent'] == '62'
    assert rows[0]['recorded_at_utc'].endswith('+00:00')


def test_csv_export_neutralizes_formula_injection(tmp_path):
    path = tmp_path / 'history_formula.csv'
    hostile = [
        {
            'recorded_at_utc': '=cmd|/c calc',
            'sampled_at': '@SUM(A1)',
            'cpu_percent': '+100',
            'ram_percent': '-50',
            'disk_read_bps': 0,
            'disk_write_bps': 0,
            'net_recv_bps': 0,
            'net_sent_bps': 0,
            'gpu_percent': 0,
        }
    ]
    export_history(hostile, path)
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]['recorded_at_utc'] == "'=cmd|/c calc"
    assert rows[0]['sampled_at'] == "'@SUM(A1)"
    assert rows[0]['cpu_percent'] == "'+100"
    assert rows[0]['ram_percent'] == "'-50"

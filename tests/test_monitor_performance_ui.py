"""Data-driven instrument states and identity-preserving native selections."""
from PySide6.QtCore import QTimer, Qt
import pytest

from foundry_monitor.performance import PerformancePage
from foundry_monitor.visuals import COLORS
from tests.test_monitor_tray import app as app_fixture, tray as tray_fixture, dispose, sample

app = app_fixture
tray = tray_fixture


@pytest.fixture
def instruments(tray, app):
    controller, _ = tray
    page = PerformancePage(controller)
    page.resize(1100, 750)
    page.show()
    app.processEvents()
    yield page, controller
    page.close()
    dispose(page)
    app.processEvents()


def disk(name, read=100):
    return {'name': name, 'read_bps': read, 'write_bps': 0, 'read_iops': 1,
            'write_iops': 0, 'busy_percent': None}


def test_utilization_bands_use_real_values_and_explain_the_colors(instruments):
    page, controller = instruments
    for value, tone, text in ((0, 'active', 'Live'), (69.9, 'active', 'Live'),
                              (70, 'warning', 'High use'), (90, 'danger', 'Very high use')):
        controller._sample(sample(cpu=value))
        assert page.cards['cpu'].status.property('monitorTone') == tone + ':1'
        assert page.cards['cpu'].status.text() == text
        assert page.cards['cpu'].reading.text().startswith(f'{value:.1f}%')
    assert '70' in page.legend.text() and '90' in page.legend.text()
    assert 'not a fault' in page.cards['cpu'].reading.toolTip()
    assert [item.text() for item in page.cards['disk'].legends] == ['● Read', '● Write']
    assert [item.text() for item in page.cards['network'].legends] == ['● Receive', '● Send']


def test_missing_counters_never_render_zero_capacity_or_healthy_status(instruments):
    page, controller = instruments
    controller._sample(dict(sample(cpu=None, ram=None), ram_used=0, ram_total=0,
                            gpu_percent=None, disk_read_bps=None, disk_write_bps=None))
    assert page.cards['ram'].reading.text() == 'Unavailable'
    for name in ('cpu', 'ram', 'gpu', 'disk'):
        assert page.cards[name].status.text() == 'Unavailable'
        assert page.cards[name].status.property('monitorTone') == 'unavailable:1'
    page.tabs.setCurrentIndex(4)
    assert page.gpu.rowCount() == 0
    assert 'No GPU engine counters' in page.note.text()
    page.tabs.setCurrentIndex(5)
    assert not page.sensors.isVisible()
    assert page.gpu_memory.rowCount() == 0
    assert 'No Windows GPU adapter memory counters' in page.sensor_note.text()


def test_pause_resume_and_stale_retained_readings_share_the_existing_sampler(instruments, monkeypatch):
    page, controller = instruments
    sampler = controller.sampler
    row = sample(cpu=91)
    controller._sample(row)
    history = tuple(controller.history)
    assert not page.findChildren(QTimer), 'The instruments must not create another timer or sampler.'
    page.pause.click()
    assert controller.paused and not sampler.active
    assert page.pause.text() == 'Resume counters'
    assert 'showing retained readings' in page.state.text()
    assert page.cards['cpu'].status.text() == 'PAUSED · retained'
    assert page.cards['cpu'].status.property('monitorTone') == 'paused:1'
    assert page.cards['cpu'].reading.text().startswith('91.0%')
    assert tuple(controller.history) == history
    page.pause.click()
    assert not controller.paused and controller.sampler is sampler and sampler.active
    assert page.cards['cpu'].status.text() == 'Very high use'
    monkeypatch.setattr('foundry_monitor.performance.time.monotonic', lambda: row['sampled_at'] + 30)
    page._state()
    assert 'STALE' in page.state.text()
    assert page.cards['cpu'].status.text() == 'STALE · retained'
    assert page.cards['cpu'].reading.property('monitorTone') == 'unavailable:0'
    assert tuple(controller.history) == history


def test_device_selection_tracks_identity_across_reorder_disappearance_and_return(instruments):
    page, controller = instruments
    page.tabs.setCurrentIndex(2)
    controller._sample(dict(sample(), disks=[disk('Disk A'), disk('Disk B', 200)]))
    page.disks.selectRow(1)
    assert page.device_cards['disk'].graph.fields[0] == ('disk_history', 'Disk B', 'read_bps')
    controller._sample(dict(sample(), disks=[disk('Disk B', 300), disk('Disk A')]))
    assert page.disks.currentRow() == 0
    assert page.disks.item(0, 0).data(Qt.ItemDataRole.UserRole) == 'Disk B'
    assert page.device_cards['disk'].heading.text().startswith('Disk B')
    assert '300.0 B/s' in page.device_cards['disk'].reading.text()
    controller._sample(dict(sample(), disks=[disk('Disk A')]))
    assert page.disks.currentRow() == -1
    assert page.device_cards['disk'].heading.text().startswith('Disk B')
    assert 'selected device is absent' in page.device_cards['disk'].reading.text()
    assert page.device_cards['disk'].graph.fields[0][1] == 'Disk B'
    controller._sample(dict(sample(), disks=[disk('Disk A'), disk('Disk B', 400)]))
    assert page.disks.currentRow() == 1
    assert '400.0 B/s' in page.device_cards['disk'].reading.text()
    page.disks.selectRow(0)
    assert page.device_cards['disk'].graph.fields[0][1] == 'Disk A'


def test_network_link_unknown_is_distinct_from_down_and_error_counts_are_highlighted(instruments):
    page, controller = instruments
    page.tabs.setCurrentIndex(3)
    rows = [
        {'name': 'Unknown NIC', 'recv_bps': None, 'sent_bps': None},
        {'name': 'Down NIC', 'up': False, 'recv_bps': 0, 'sent_bps': 0, 'speed_mbps': 0},
        {'name': 'Live NIC', 'up': True, 'recv_bps': 500, 'sent_bps': 0, 'errors_per_sec': 2, 'drops_per_sec': 0}]
    controller._sample(dict(sample(), adapters=rows))
    assert [page.network.item(index, 1).text() for index in range(3)] == ['Unknown', 'Down', 'Up']
    assert page.network.item(0, 7).text() == 'Unavailable'
    assert page.network.item(1, 2).text() == '0.0 B/s'
    assert page.network.item(0, 2).foreground().color().name() == COLORS['unavailable']
    assert page.network.item(2, 2).foreground().color().name() == COLORS['info']
    assert page.network.item(2, 5).foreground().color().name() == COLORS['warning']
    assert page.network.item(2, 6).foreground().color().name() == COLORS['idle']
    assert 'Unknown means link metadata is unavailable' in page.note.text()
    page.network.selectRow(2)
    controller._sample(dict(sample(), adapters=list(reversed(rows))))
    assert page.network.currentRow() == 0
    assert page.device_cards['network'].graph.fields[0][1] == 'Live NIC'


def test_sensor_temperature_has_no_invented_thermal_threshold(instruments):
    page, controller = instruments
    page.tabs.setCurrentIndex(5)
    controller._sample(dict(sample(), sensor_devices=[{'name': 'Fixture GPU', 'source': 'NVML',
        'id': 'nvml:fixture', 'temperature_c': 99, 'memory_percent': 95, 'fan_percent': None}]))
    assert page.sensors.item(0, 1).text() == '99.0 °C'
    assert page.sensors.item(0, 1).foreground().color().name() == COLORS['idle']
    assert page.sensors.item(0, 4).foreground().color().name() == COLORS['danger']
    assert page.sensors.item(0, 6).text() == 'Unavailable'

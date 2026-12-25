import json
import time

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QMainWindow

from foundry_monitor.preferences import load_preferences, normalize_preferences, save_preferences
from foundry_monitor.tray import (
    PREVIEW_PIXEL_SIZES, MonitorPreferencesDialog, MonitorTray, SystemSampler,
    icon_history, instrument_tooltip,
)


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def dispose(*widgets):
    """Release native fixtures while their QApplication still owns a backend."""
    for widget in widgets:
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class FakeSampler(QObject):
    snapshotReady = Signal(object)
    def __init__(self, parent=None, collector_factory=None):
        super().__init__(parent)
        self.active = False
    def start(self, interval=1000):
        self.active, self.interval = True, interval
    def stop(self):
        self.active = False


class FakeIcon(QObject):
    activated = Signal(object)
    def __init__(self, image, parent=None):
        super().__init__(parent)
        self.image, self.visible, self.messages = image, False, []
    def setIcon(self, image): self.image = image
    def setContextMenu(self, menu): self.menu = menu
    def setToolTip(self, tooltip): self.tooltip = tooltip
    def show(self): self.visible = True
    def hide(self): self.visible = False
    def showMessage(self, *args): self.messages.append(args)


def sample(at=None, cpu=37, ram=62):
    return {'sampled_at': time.monotonic() if at is None else at, 'cpu_percent': cpu,
            'ram_percent': ram, 'ram_used': 10*2**30, 'ram_total': 16*2**30,
            'disk_read_bps': 1024., 'disk_write_bps': 2048., 'net_recv_bps': 4096.,
            'net_sent_bps': 8192., 'gpu_percent': 14.5, 'error': ''}


@pytest.fixture
def tray(app, monkeypatch, tmp_path):
    monkeypatch.setattr('foundry_monitor.tray.system_tray_available', lambda: True)
    window = QMainWindow()
    window.show()
    value = MonitorTray(window, tmp_path/'preferences.json', sampler_factory=FakeSampler, icon_factory=FakeIcon)
    yield value, window
    value.stop()
    window.close()
    dispose(window)
    app.processEvents()


def test_preferences_are_independent_normalized_and_atomic(tmp_path, monkeypatch):
    path = tmp_path/'preferences.json'
    first = save_preferences({'icons': [{'mode': 'gpu', 'style': 'number'}], 'history_seconds': 600}, path)
    assert first['icons'][0]['mode'] == 'gpu'
    assert first['close_to_tray'] is False
    assert load_preferences(path)[0] == first
    previous = path.read_bytes()
    monkeypatch.setattr('foundry_monitor.preferences.os.replace', lambda *a: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError, match='disk full'):
        save_preferences({'close_to_tray': True}, path)
    assert path.read_bytes() == previous and not list(tmp_path.glob('*.tmp'))
    malformed = normalize_preferences({'interval_ms': True, 'history_seconds': True,
        'close_to_tray': 'yes', 'icons': [{}]*200, 'alerts': {'enabled': 'true'}})
    assert len(malformed['icons']) == 6
    assert malformed['history_seconds'] == 120
    assert not malformed['close_to_tray'] and not malformed['alerts']['enabled']
    assert not normalize_preferences({'tray_enabled': False, 'alerts': {'enabled': True}})['alerts']['enabled']


def test_corrupt_preferences_do_not_disappear_or_silently_claim_saved(tmp_path):
    path = tmp_path/'preferences.json'
    path.write_text('{broken', encoding='utf-8')
    settings, warning = load_preferences(path)
    assert warning and settings['tray_enabled']
    assert path.read_text() == '{broken'


def test_multiple_instruments_share_sampler_and_remain_live_when_hidden(tray):
    value, window = tray
    value.apply_settings({'icons': [{'mode': mode} for mode in ('cpu', 'ram', 'disk', 'network', 'gpu', 'logo')],
                          'close_to_tray': True, 'history_seconds': 60})
    assert len(value.icons) == 6 and value.sampler.active
    assert value.request_close() and not window.isVisible()
    now = time.monotonic()
    paint = value._paint_icons
    value._paint_icons = lambda: None
    for i in range(1500):
        value.sampler.snapshotReady.emit(sample(now-1500+i))
    value._paint_icons = paint
    value._paint_icons()
    assert len(value.history) <= 61
    assert value.latest['gpu_percent'] == 14.5
    assert all(not icon.image.isNull() for icon in value.icons)
    assert '14.5%' in value.icons[4].tooltip
    assert value.sampler.active


def test_close_default_is_explicit_and_explorer_loss_restores_window(tray, monkeypatch):
    value, window = tray
    assert not value.request_close()
    value.apply_settings(dict(value.settings, close_to_tray=True))
    assert value.request_close()
    monkeypatch.setattr('foundry_monitor.tray.system_tray_available', lambda: False)
    value._health()
    assert window.isVisible() and not value.available
    assert not value.request_close()
    monkeypatch.setattr('foundry_monitor.tray.system_tray_available', lambda: True)
    value._health()
    assert value.available and value.icons[0].visible


def test_logo_only_idle_has_no_sampler_but_performance_view_can_request_it(tray):
    value, _ = tray
    value.apply_settings({'icons': [{'mode': 'logo'}]})
    assert not value.sampler.active
    value.set_performance_visible(True)
    assert value.sampler.active
    value.set_paused(True)
    assert not value.sampler.active and 'PAUSED' in value.icons[0].tooltip
    value.set_paused(False)
    assert value.sampler.active
    value.set_performance_visible(False)
    assert not value.sampler.active


def test_alerts_can_sample_with_logo_only_and_pause_signal_is_not_recursive(tray):
    value, _ = tray
    value.apply_settings({'icons': [{'mode': 'logo'}], 'alerts': {'enabled': True}})
    assert value.sampler.active
    changes = []
    value.pauseChanged.connect(changes.append)
    value.pauseChanged.connect(value.set_paused)
    value.actions['pause'].trigger()
    assert value.paused and not value.sampler.active and changes == [True]
    value.actions['pause'].trigger()
    assert not value.paused and value.sampler.active and changes == [True, False]


def test_stop_ignores_late_frames_and_hides_every_icon(tray):
    value, _ = tray
    value._sample(sample(cpu=20))
    value.stop()
    value._sample(sample(cpu=90))
    assert value.latest['cpu_percent'] == 20
    assert not value.sampler.active and not any(icon.visible for icon in value.icons)


def test_sustained_alerts_are_opt_in_bounded_and_reset_after_missing_data(tray):
    value, _ = tray
    now = time.monotonic()
    for i in range(12):
        value._sample(sample(now+i, cpu=99))
    assert not value.icons[0].messages
    value.apply_settings(dict(value.settings, alerts={'enabled': True, 'cpu_threshold': 90,
        'duration_seconds': 5, 'cooldown_seconds': 60}))
    for i in range(12, 19):
        value._sample(sample(now+i, cpu=99))
    assert len(value.icons[0].messages) == 1
    for i in range(19, 30):
        value._sample(sample(now+i, cpu=99))
    assert len(value.icons[0].messages) == 1
    value._sample(sample(now+100, cpu=99))
    assert len(value.icons[0].messages) == 1, 'A sampling gap must reset the sustained window.'
    value._sample(sample(now+101, cpu=None))
    for i in range(102, 108):
        value._sample(sample(now+i, cpu=99))
    assert len(value.icons[0].messages) == 2


def test_history_renderer_respects_configured_elapsed_window():
    settings = {'mode': 'gpu', 'style': 'graph', 'interval_ms': 300_000}
    render, history = icon_history(settings, [sample(100), sample(400), sample(700)], 600)
    assert render['mode'] == 'cpu'
    assert history[0]['sampled_at'] == 0 and history[-1]['sampled_at'] == 59
    assert history[1]['sampled_at'] == 29.5
    assert all(row['cpu_percent'] == 14.5 for row in history)


def test_tray_history_keeps_pause_gaps_after_long_window_downsampling():
    settings = {'mode': 'cpu', 'style': 'graph', 'interval_ms': 500}
    values = [sample(i/2) for i in range(500)] + [sample(260+i/2) for i in range(500)]
    _, history = icon_history(settings, values, 600)
    assert len(history) <= 60
    assert any('cpu_percent' not in row for row in history)
    assert history[-1]['cpu_percent'] == 37


@pytest.mark.parametrize('interval', [500, 1000, 2000, 5000])
@pytest.mark.parametrize('duration', [30, 60, 120, 300, 600])
def test_normalized_tray_timeline_marks_only_actual_missing_intervals(interval, duration):
    step = interval / 1000
    values = [sample(index * step) for index in range(int(duration / step) + 1)]
    render, continuous = icon_history({'mode': 'gpu', 'style': 'graph', 'interval_ms': interval}, values, duration)
    assert render['timeline_normalized'] is True and render['instrument_mode'] == 'gpu'
    assert render['mode'] == 'cpu'
    assert len(continuous) <= 60 and all(row['cpu_percent'] == 14.5 for row in continuous)
    # Normalizing a 30-second graph makes even a legal two/five-second interval
    # exceed 2.5 renderer units. The renderer must honor the explicit contract.
    before, after = values[:len(values)//2], values[len(values)//2:]
    shifted = before + [dict(row, sampled_at=row['sampled_at'] + step * 4) for row in after]
    _, interrupted = icon_history({'mode': 'gpu', 'style': 'graph', 'interval_ms': interval}, shifted, duration)
    assert any(row.get('cpu_percent') is None for row in interrupted)


def test_each_instrument_tooltip_has_its_own_metric_and_direction(tray):
    value, _ = tray
    modes = ('cpu', 'ram', 'disk', 'network', 'gpu', 'gpu_memory')
    value.apply_settings({'icons': [{'mode': mode} for mode in modes]})
    value._sample(dict(sample(), sensor_devices=[{'id': 'nvml:fixture', 'memory_percent': 81.5}]))
    tooltips = {mode: icon.tooltip for mode, icon in zip(modes, value.icons)}
    assert len(set(tooltips.values())) == 6
    assert 'Shadow State · CPU\n' in tooltips['cpu'] and '37.0%' in tooltips['cpu']
    assert 'RAM' not in tooltips['cpu']
    assert 'Shadow State · RAM\n' in tooltips['ram'] and '62.0%' in tooltips['ram']
    assert 'CPU' not in tooltips['ram']
    assert 'Read 1.0 KiB/s · Write 2.0 KiB/s' in tooltips['disk']
    assert 'Receive 4.0 KiB/s · Send 8.0 KiB/s' in tooltips['network']
    assert '14.5%' in tooltips['gpu'] and '81.5%' in tooltips['gpu_memory']


def test_selected_tooltips_preserve_identity_and_real_values_while_paused_or_stale():
    frame = dict(sample(), cpu_cores=(10, 22), disk_history={'Disk B': {'read_bps': 2048, 'write_bps': 0}},
                 network_history={'NIC B': {'recv_bps': 1024, 'sent_bps': 4096}},
                 gpu_history={'luid:fixture': {'percent': 61}}, sensor_history={'nvml:fixture': {'memory_percent': 72}})
    for settings, source, reading in (
        ({'mode': 'cpu', 'target': '1'}, 'CPU 1', '22.0%'),
        ({'mode': 'disk', 'target': 'Disk B'}, 'Disk B', 'Read 2.0 KiB/s · Write 0.0 B/s'),
        ({'mode': 'network', 'target': 'NIC B'}, 'NIC B', 'Receive 1.0 KiB/s · Send 4.0 KiB/s'),
        ({'mode': 'gpu', 'target': 'luid:fixture'}, 'luid:fixture', '61.0%'),
        ({'mode': 'gpu_memory', 'target': 'nvml:fixture'}, 'nvml:fixture', '72.0%')):
        for state in ('paused', 'stale'):
            text = instrument_tooltip(settings, frame, **{state: True})
            assert source in text and reading in text and state.upper() + ' · retained' in text
    missing = instrument_tooltip({'mode': 'network', 'target': 'Missing NIC'}, frame, paused=True)
    assert 'Missing NIC' in missing and 'Receive Unavailable · Send Unavailable' in missing
    assert '4.0 KiB/s' not in missing


def test_long_unicode_device_tooltips_fit_windows_without_losing_the_reading():
    target = 'Device 😀 ' * 28
    settings = {'mode': 'network', 'target': target}
    frame = {'network_history': {target: {'recv_bps': None, 'sent_bps': None}}}
    text = instrument_tooltip(settings, frame, paused=True)
    assert len(text.encode('utf-16-le')) // 2 <= 127
    assert '…' in text and 'PAUSED · retained' in text
    assert text.endswith('Receive Unavailable · Send Unavailable')


@pytest.mark.parametrize('invalid', [None, True, -1, float('inf'), float('nan')])
def test_invalid_tooltip_readings_match_unavailable_renderer_state(invalid):
    assert instrument_tooltip({'mode': 'cpu'}, {'cpu_percent': invalid}).endswith('Unavailable')
    assert instrument_tooltip({'mode': 'network'}, {'net_recv_bps': invalid, 'net_sent_bps': invalid}).endswith(
        'Receive Unavailable · Send Unavailable')


def test_pause_and_stale_render_states_retain_history_instead_of_appending_fake_gaps(tray, monkeypatch):
    from PySide6.QtGui import QIcon
    rendered = []
    monkeypatch.setattr('foundry_monitor.tray.metric_icon', lambda settings, history, *, state='live':
                        rendered.append((settings, list(history), state)) or QIcon())
    value, _ = tray
    value.apply_settings({'icons': [{'mode': 'gpu_memory'}]})
    value._sample(dict(sample(), sensor_devices=[{'id': 'nvml:fixture', 'memory_percent': 81.5}]))
    live = rendered[-1][1]
    value.set_paused(True)
    assert rendered[-1][2] == 'paused' and rendered[-1][1] == live
    assert rendered[-1][0]['instrument_mode'] == 'gpu_memory'
    assert 'GPU memory' in value.icons[0].tooltip and '81.5%' in value.icons[0].tooltip
    value.set_paused(False)
    monkeypatch.setattr('foundry_monitor.tray.time.monotonic', lambda: value.latest['sampled_at'] + 60)
    value._paint_icons()
    assert rendered[-1][2] == 'stale' and rendered[-1][1] == live
    assert 'STALE · retained' in value.icons[0].tooltip


def test_disabling_icons_restores_hidden_window_before_last_access_disappears(tray):
    value, window = tray
    value.apply_settings(dict(value.settings, close_to_tray=True))
    assert value.request_close() and not window.isVisible()
    value.apply_settings(dict(value.settings, tray_enabled=False))
    assert window.isVisible() and not value.icons


def test_customization_roundtrip_keeps_each_instrument(app):
    settings = normalize_preferences({'icons': [{'mode': 'gpu', 'style': 'number'},
                                               {'mode': 'network', 'primary': '#abcdef'}], 'history_seconds': 600})
    dialog = MonitorPreferencesDialog(settings, [sample()])
    try:
        dialog.list.setCurrentRow(1)
        assert dialog.mode.currentData() == 'network'
        assert dialog.values()['icons'][0]['mode'] == 'gpu'
        assert dialog.values()['history_seconds'] == 600
        dialog._add()
        assert len(dialog.values()['icons']) == 3
        dialog._remove()
        assert len(dialog.values()['icons']) == 2
        assert json.dumps(dialog.values())
    finally:
        dialog.close()
        dispose(dialog)


def test_preferences_show_exact_physical_pixels_separately_from_enlarged_inspection(app, monkeypatch):
    settings = normalize_preferences({'icons': [{'mode': 'network', 'target': 'Missing NIC'}]})
    dialog = MonitorPreferencesDialog(settings, [sample()], state='paused')
    try:
        original = dialog.values()
        for ratio in (1., 1.25, 1.5, 2.):
            for theme in ('dark', 'light'):
                assert tuple(dialog.pixel_previews[theme]) == PREVIEW_PIXEL_SIZES
                for pixels, label in dialog.pixel_previews[theme].items():
                    monkeypatch.setattr(label, 'devicePixelRatioF', lambda: ratio)
                    assert (label.native_image.width(), label.native_image.height()) == (pixels, pixels)
                    target = label.image_rect()
                    assert target.width() * ratio == pytest.approx(pixels)
                    assert target.height() * ratio == pytest.approx(pixels)
                    assert target.x() * ratio == pytest.approx(round(target.x() * ratio))
                    assert target.y() * ratio == pytest.approx(round(target.y() * ratio))
                    assert not label.hasScaledContents()
                    assert 'PAUSED · retained' in label.toolTip() and 'Missing NIC' in label.toolTip()
            assert dialog.preview.pixmap().width() == 48
            assert dialog.values() == original
        assert 'captured when these settings opened' in dialog.explanation.text()
        assert not dialog.findChildren(QTimer), 'Preview must not add a polling timer.'
    finally:
        dialog.close()
        dispose(dialog)


def test_preview_color_controls_name_the_actual_series_and_disable_unused_secondary(app):
    dialog = MonitorPreferencesDialog(normalize_preferences({'icons': [{'mode': 'network'}]}), [sample()])
    try:
        assert dialog.primary.text().startswith('Receive ·') and dialog.secondary.text().startswith('Send ·')
        assert dialog.secondary.isEnabled()
        dialog.mode.setCurrentIndex(dialog.mode.findData('cpu'))
        assert dialog.primary.text().startswith('CPU ·') and not dialog.secondary.isEnabled()
        dialog.mode.setCurrentIndex(dialog.mode.findData('disk'))
        assert dialog.primary.text().startswith('Read ·') and dialog.secondary.text().startswith('Write ·')
        assert dialog.secondary.isEnabled()
        dialog.mode.setCurrentIndex(dialog.mode.findData('logo'))
        assert not dialog.primary.isEnabled() and not dialog.secondary.isEnabled()
    finally:
        dialog.close()
        dispose(dialog)


def test_sampler_shutdown_is_bounded_and_closes_counter_resources(app):
    import threading
    entered, released, closed = threading.Event(), threading.Event(), threading.Event()
    class Collector:
        def sample(self):
            entered.set()
            released.wait(2)
            return sample()
        def close(self): closed.set()
    sampler = SystemSampler(collector_factory=Collector)
    sampler.start()
    assert entered.wait(1)
    started = time.monotonic()
    sampler.stop()
    assert time.monotonic()-started < .3
    sampler.start()
    assert len([thread for thread in threading.enumerate() if thread.name == 'Foundry system counters']) == 1
    sampler.stop()
    released.set()
    assert closed.wait(1)
    sampler.thread.join(1)
    dispose(sampler)

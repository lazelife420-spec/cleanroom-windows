"""Tray lifecycle, independent telemetry and customization routing."""
from dataclasses import replace
import time

from PySide6.QtCore import QObject, Signal

from final_zero.telemetry import MetricSnapshot
from final_zero.tray import NativeTray
from tests.test_qt_desktop import native as native_fixture, qt_app  # noqa: F401

native = native_fixture


class FakeSampler(QObject):
    snapshotReady = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.active = False
        self.interval = None

    def start(self, interval_ms=1000):
        self.active = True
        self.interval = interval_ms

    def set_interval(self, interval_ms):
        self.interval = interval_ms

    def stop(self):
        self.active = False


class FakeIcon(QObject):
    activated = Signal(object)

    def __init__(self, icon, parent=None):
        super().__init__(parent)
        self.image = icon
        self.visible = False
        self.tooltip = ''

    def setIcon(self, value):
        self.image = value

    def setContextMenu(self, value):
        self.menu = value

    def setToolTip(self, value):
        self.tooltip = value

    def show(self):
        self.visible = True

    def hide(self):
        self.visible = False


def sample():
    return MetricSnapshot(time.monotonic(), 37.5, 62.5, 10 * 1024**3, 16 * 1024**3,
                          1024.0, 2048.0, 4096.0, 8192.0)


def make_tray(window, monkeypatch):
    monkeypatch.setattr('final_zero.tray.QSystemTrayIcon.isSystemTrayAvailable', lambda: True)
    return NativeTray(window, icon_factory=FakeIcon, sampler_factory=FakeSampler)


def test_live_tray_has_bounded_history_and_updates_during_cleanup(native, monkeypatch):
    window, _, _ = native
    tray = make_tray(window, monkeypatch)
    try:
        assert tray.start()
        assert tray.sampler.active
        # The cleaner's foreground job must not gate the independent sampler.
        monkeypatch.setattr(window.runner, 'task', object())
        for i in range(80):
            tray.sampler.snapshotReady.emit(replace(sample(), cpu_percent=float(i)))
        assert len(tray.history) == 60
        assert tray.last_snapshot.cpu_percent == 79
        assert '79' in tray.icon.tooltip
        assert not tray.icon.image.isNull()
        tray.refresh()
        assert not tray.actions['scan'].isEnabled()
        assert tray.actions['customize'].isEnabled()
    finally:
        window.runner.task = None
        tray.stop()
    tray.sampler.snapshotReady.emit(sample())
    assert tray.last_snapshot.cpu_percent == 79, 'Late samples after stop must be ignored.'
    assert not tray.sampler.active and not tray.icon.visible


def test_saved_mode_changes_stop_and_restart_sampling(native, monkeypatch):
    window, _, _ = native
    tray = make_tray(window, monkeypatch)
    try:
        tray.start()
        tray.sampler.snapshotReady.emit(sample())
        tray.apply_settings({'mode': 'logo'})
        assert not tray.sampler.active
        assert not tray.history and tray.last_snapshot is None
        assert not tray.icon.image.isNull()
        tray.apply_settings({'mode': 'ram', 'style': 'number', 'interval_ms': 500})
        assert tray.sampler.active and tray.sampler.interval == 500
        assert tray.settings['style'] == 'number'
        tray.actions['customize'].trigger()
        assert window.pages.currentIndex() == 8
        assert window.settings_section.currentText() == 'Tray monitor'
    finally:
        tray.stop()


def test_tray_recovers_shell_and_marks_delayed_readings(native, monkeypatch):
    window, _, _ = native
    tray = make_tray(window, monkeypatch)
    shell = {'available': True}
    monkeypatch.setattr('final_zero.tray.QSystemTrayIcon.isSystemTrayAvailable', lambda: shell['available'])
    try:
        tray.start()
        tray._waiting_since = time.monotonic() - 20
        tray._health()
        assert 'delayed' in tray.icon.tooltip, 'A stalled first read must be reported.'
        tray.sampler.snapshotReady.emit(replace(sample(), sampled_at=time.monotonic() - 20))
        assert 'delayed' in tray.icon.tooltip, 'An expired sample must never appear live.'
        tray.sampler.snapshotReady.emit(sample())
        assert not tray._stale and 'delayed' not in tray.icon.tooltip
        window.hide()
        shell['available'] = False
        tray._health()
        assert window.isVisible()
        assert not tray.sampler.active and not tray.icon.visible
        assert not window.close_to_tray.isEnabled()
        shell['available'] = True
        tray._health()
        assert tray.sampler.active and tray.icon.visible
        assert window.close_to_tray.isEnabled()
    finally:
        tray.stop()
    tray._health()
    assert not tray.icon.visible and not tray.sampler.active

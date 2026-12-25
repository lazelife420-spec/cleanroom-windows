"""Qt-owned tray with an independent, bounded system telemetry sampler."""
from collections import deque
import time

from PySide6.QtCore import QObject, QTimer, Slot
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

import brand
from final_zero.telemetry import TelemetrySampler
from final_zero.tray_metrics import metric_icon, metric_tooltip, normalize_tray_settings


class NativeTray(QObject):
    def __init__(self, window, *, icon_factory=QSystemTrayIcon, sampler_factory=TelemetrySampler):
        super().__init__(window)
        self.window = window
        self.icon = icon_factory(QIcon(str(brand.ICON_TRAY_ICO_PATH)), self)
        desktop = window.service.config.get('desktop', {})
        self.settings = normalize_tray_settings(desktop.get('tray_monitor') if isinstance(desktop, dict) else None)
        self.history = deque(maxlen=60)
        self.last_snapshot = None
        self._started = False
        self._stale = False
        self._waiting_since = None
        self.sampler = sampler_factory(self)
        self.sampler.snapshotReady.connect(self._sample_ready)
        self.menu = QMenu(window)
        self.actions = {}
        for key, title, callback in (
            ('show', 'Open Final Zero', self.show_window),
            ('hide', 'Hide to tray', self.hide_window),
            ('customize', 'Customize tray icon…', self.customize),
            ('scan', 'Scan folders', lambda: self._run(window.start_scan)),
            ('stop', 'Stop scan', window.stop_scan),
            ('preview', 'Preview checked receipt', lambda: self._run(window.preview)),
            ('receipt', 'Latest receipt', lambda: self._run(window.open_receipt)),
            ('archive', 'Archive & restore', lambda: self._run(lambda: window.navigate(2))),
            ('registry', 'Registry repair', lambda: self._run(lambda: window.navigate(6))),
            ('schedule', 'Schedule', lambda: self._run(lambda: window.navigate(7))),
            ('rewind', 'Final Zero Rewind', lambda: self._run(window.tools.open_rewind)),
            ('proof', 'Export proof report', lambda: self._run(window.export_audit)),
            ('quit', 'Quit Final Zero', window.request_quit),
        ):
            if key in ('scan', 'archive', 'quit'):
                self.menu.addSeparator()
            action = QAction(title, self.menu)
            action.triggered.connect(callback)
            self.menu.addAction(action)
            self.actions[key] = action
        self.icon.setContextMenu(self.menu)
        self._render()
        self.icon.activated.connect(self._activate)
        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self._health)
        self.available = False

    def start(self):
        self._started = True
        self.available = QSystemTrayIcon.isSystemTrayAvailable()
        if self.available:
            self.icon.show()
        # Keep checking when the shell is absent so its return restores the tray.
        self.timer.start()
        self._sync_sampler()
        self.refresh()
        return self.available

    def apply_settings(self, settings):
        """Apply only saved preferences; unsaved previews never change the tray."""
        updated = normalize_tray_settings(settings)
        if updated['interval_ms'] != self.settings['interval_ms']:
            self.history.clear()
            self._reset_preview()
        self.settings = updated
        self._sync_sampler()
        self._render()

    def _sync_sampler(self):
        should_sample = self._started and self.available and self.settings['mode'] != 'logo'
        if should_sample:
            self.sampler.set_interval(self.settings['interval_ms'])
            if not self.sampler.active:
                self._waiting_since = time.monotonic()
                self.sampler.start(self.settings['interval_ms'])
        else:
            self.sampler.stop()
            self.history.clear()
            self.last_snapshot = None
            self._stale = False
            self._waiting_since = None
            self._reset_preview()

    def _reset_preview(self):
        preferences = getattr(self.window, 'tray_preferences', None)
        if preferences is not None:
            preferences.set_snapshot(None)

    @Slot(object)
    def _sample_ready(self, snapshot):
        if not self._started or not self.available or self.settings['mode'] == 'logo':
            return
        self.last_snapshot = snapshot
        self.history.append(snapshot)
        self._stale = self._reading_expired(snapshot.sampled_at)
        self._render()
        preferences = getattr(self.window, 'tray_preferences', None)
        if preferences is not None:
            preferences.set_snapshot(None if self._stale else snapshot)

    def _reading_expired(self, sampled_at):
        return time.monotonic() - sampled_at > max(5, self.settings['interval_ms'] / 1000 * 3)

    def _render(self):
        self.icon.setIcon(metric_icon(self.settings, [] if self._stale else list(self.history)))
        if self.settings['mode'] == 'logo':
            tooltip = 'Final Zero — right-click to customize the tray icon'
        elif self._stale:
            tooltip = 'Final Zero — system readings delayed\nWaiting for fresh CPU, memory and I/O counters.'
        else:
            tooltip = metric_tooltip(self.last_snapshot)
        self.icon.setToolTip(tooltip)

    def customize(self):
        self.show_window()
        self.window.navigate(8)
        section = self.window.settings_section
        if section.currentText() == 'Tray monitor':
            section.currentTextChanged.emit('Tray monitor')
        else:
            section.setCurrentText('Tray monitor')

    def refresh(self):
        busy = bool(self.window.runner.task)
        self.actions['scan'].setEnabled(not busy)
        self.actions['stop'].setEnabled(self.window.runner.kind == 'scan')
        self.actions['preview'].setEnabled(not busy and bool(self.window.cleaner.model.checked))
        self.actions['receipt'].setEnabled(not busy and bool(self.window.state.get('latest_receipt')))
        self.actions['proof'].setEnabled(not busy)
        self.actions['rewind'].setEnabled(not busy)
        self.actions['hide'].setEnabled(self.available)

    def _run(self, callback):
        self.show_window()
        callback()

    def show_window(self):
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def hide_window(self):
        if self.available:
            self.window.hide()
        else:
            self.window.statusBar().showMessage('The system tray is unavailable; Final Zero will stay visible.')

    def _activate(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def _health(self):
        if not self._started:
            return
        was_available = self.available
        self.available = QSystemTrayIcon.isSystemTrayAvailable()
        if not self.available and self.window.isHidden():
            self.show_window()
            self.window.statusBar().showMessage('The tray is unavailable. The main window has been restored.')
        if self.available != was_available:
            if self.available:
                self.icon.show()
            else:
                self.icon.hide()
            self._sync_sampler()
            self._render()
        sampled_at = self.last_snapshot.sampled_at if self.last_snapshot is not None else self._waiting_since
        if sampled_at is not None and self.settings['mode'] != 'logo':
            stale = self._reading_expired(sampled_at)
            if stale != self._stale:
                self._stale = stale
                self._render()
                if stale:
                    self._reset_preview()
        self.window.close_to_tray.setEnabled(self.available)
        self.refresh()

    def stop(self):
        self._started = False
        self.timer.stop()
        self.sampler.stop()
        self.icon.hide()
        self.available = False

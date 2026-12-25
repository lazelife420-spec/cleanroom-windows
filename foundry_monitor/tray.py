"""Independent notification-area instruments sharing one bounded live sampler."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
import math
import os
import queue
import threading
import time

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QFormLayout,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox,
    QScrollArea, QSpinBox, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from final_zero.materials import SurfaceFrame
from foundry_monitor.artwork import metric_icon, render_metric_image
from final_zero.widgets import button, label
from foundry_monitor.counters import SystemCollector
from foundry_monitor.preferences import (
    HISTORY_OPTIONS, MODE_NAMES, MODES, load_preferences, normalize_icon,
    normalize_preferences, preference_path, save_preferences,
)


PREVIEW_PIXEL_SIZES = (16, 20, 24, 32)


class PixelPreview(QLabel):
    """A cached image drawn at exact physical pixels, without QLabel resampling."""
    def __init__(self):
        super().__init__()
        self.native_image = QImage()

    def set_native_image(self, image):
        self.native_image = image
        self.update()

    def image_rect(self):
        ratio = self.devicePixelRatioF()
        width, height = self.native_image.width(), self.native_image.height()
        return QRectF(round((self.width() * ratio - width) / 2) / ratio,
                      round((self.height() * ratio - height) / 2) / ratio,
                      width / ratio, height / ratio)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.native_image.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(self.image_rect(), self.native_image, QRectF(self.native_image.rect()))


def _short_text(value, limit):
    """Keep both ends of long device IDs, within Windows' UTF-16 tooltip limit."""
    text = str(value)
    while len(text.encode('utf-16-le')) // 2 > limit:
        middle = len(text) // 2
        text = text[:middle-1] + '…' + text[middle+1:]
    return text


def instrument_tooltip(settings, sample=None, *, paused=False, stale=False):
    """A compact, instrument-specific reading, with identity retained when paused."""
    mode, target = settings['mode'], settings.get('target', '')
    names = {'cpu_ram': 'CPU + RAM', 'cpu': 'CPU', 'ram': 'RAM', 'disk': 'Disk',
             'network': 'Network', 'gpu': 'GPU', 'gpu_memory': 'GPU memory', 'logo': 'Artwork'}
    sources = {'cpu_ram': 'System totals', 'cpu': 'All logical processors', 'ram': 'Physical memory',
               'disk': 'All disks', 'network': 'All adapters', 'gpu': 'Busiest physical engine',
               'gpu_memory': 'Busiest device memory', 'logo': 'Shadow State emblem'}
    source = ('CPU ' + target if mode == 'cpu' else target) if target else sources[mode]
    if mode == 'logo' and settings.get('custom_icon'):
        source = Path(settings['custom_icon']).name
    row = project_icon_sample(settings, sample or {})

    def percent(field):
        value = row.get(field)
        return (f'{min(100, value):.1f}%' if isinstance(value, (int, float)) and not isinstance(value, bool)
                and math.isfinite(value) and value >= 0 else 'Unavailable')

    def rate(field):
        value = row.get(field)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0:
            return 'Unavailable'
        for unit in ('B/s', 'KiB/s', 'MiB/s', 'GiB/s', 'TiB/s'):
            if abs(value) < 1024 or unit == 'TiB/s':
                return f'{value:.1f} {unit}'
            value /= 1024

    if mode == 'cpu_ram':
        reading = f'CPU {percent("cpu_percent")} · RAM {percent("ram_percent")}'
    elif mode in ('cpu', 'ram', 'gpu', 'gpu_memory'):
        field = 'ram_percent' if mode == 'ram' else 'cpu_percent'
        reading = percent(field)
    elif mode == 'disk':
        reading = f'Read {rate("disk_read_bps")} · Write {rate("disk_write_bps")}'
    elif mode == 'network':
        reading = f'Receive {rate("net_recv_bps")} · Send {rate("net_sent_bps")}'
    else:
        reading = 'Open Shadow State'
    if paused:
        reading = 'PAUSED · retained\n' + reading
    elif stale and mode != 'logo':
        reading = 'STALE · retained\n' + reading
    title = 'Shadow State · ' + names[mode]
    # The title and current reading take precedence; only long device names are
    # abbreviated. Windows tray tooltips support 127 UTF-16 units plus the NUL.
    remaining = 127 - len((title + '\n\n' + reading).encode('utf-16-le')) // 2
    source = _short_text(source, max(8, remaining))
    return title + '\n' + source + '\n' + reading


@lru_cache(maxsize=1)
def _find_window_api():
    import ctypes
    from ctypes import wintypes
    find = ctypes.WinDLL('user32', use_last_error=True).FindWindowW
    find.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    find.restype = wintypes.HWND
    return find


def system_tray_available():
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return False
    if os.name != 'nt':
        return True
    # Qt's Windows plugin reports platform capability even when Explorer is
    # absent. Check the actual notification-area host before hiding a window.
    return bool(_find_window_api()('Shell_TrayWnd', None))


@dataclass
class SamplerState:
    interval_ms: int
    mailbox: queue.Queue = field(default_factory=lambda: queue.Queue(maxsize=1))
    stopped: threading.Event = field(default_factory=threading.Event)
    wake: threading.Event = field(default_factory=threading.Event)


def collect(state, factory):
    collector = None
    try:
        try:
            collector = factory()
        except Exception as error:
            state.mailbox.put_nowait({'sampled_at': time.monotonic(), 'error': f'Counter initialization failed: {error}'})
            return
        while not state.stopped.is_set():
            try:
                snapshot = collector.sample()
            except Exception as error:
                snapshot = {'sampled_at': time.monotonic(), 'error': f'System counters unavailable: {error}'}
            if state.stopped.is_set():
                break
            try:
                state.mailbox.get_nowait()
            except queue.Empty:
                pass
            state.mailbox.put_nowait(snapshot)
            state.wake.wait(state.interval_ms/1000)
            state.wake.clear()
    finally:
        if collector is not None:
            try:
                collector.close()
            except Exception:
                pass


class SystemSampler(QObject):
    snapshotReady = Signal(object)

    def __init__(self, parent=None, collector_factory=SystemCollector):
        super().__init__(parent)
        self.factory = collector_factory
        self.active, self.thread, self.state, self.interval = False, None, None, 1000
        self._lifetime = []
        lifetime = self._lifetime
        def destroyed():
            for state in lifetime:
                state.stopped.set()
                state.wake.set()
        self.destroyed.connect(destroyed)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._deliver)

    def start(self, interval_ms=1000):
        self.interval = interval_ms
        self.active = True
        if self.state and not self.state.stopped.is_set():
            self.state.interval_ms = interval_ms
            self.state.wake.set()
        self._launch()
        self.timer.start()

    def _launch(self):
        if self.thread and self.thread.is_alive():
            return
        self.state = SamplerState(self.interval)
        self._lifetime[:] = [self.state]
        self.thread = threading.Thread(target=collect, args=(self.state, self.factory), name='Foundry system counters', daemon=True)
        self.thread.start()

    def _deliver(self):
        if not self.active:
            return
        if not self.state or self.state.stopped.is_set():
            self._launch()
        if not self.state or self.state.stopped.is_set():
            return
        try:
            snapshot = self.state.mailbox.get_nowait()
        except queue.Empty:
            return
        self.snapshotReady.emit(snapshot)

    def stop(self):
        self.active = False
        self.timer.stop()
        if self.state:
            self.state.stopped.set()
            self.state.wake.set()
        if self.thread:
            self.thread.join(.1)


def target_choices(mode, latest):
    """Device keys are preserved even when a configured device disappears."""
    latest = latest or {}
    if mode == 'cpu':
        return [(f'CPU {index}', str(index)) for index in range(len(latest.get('cpu_cores', ())))]
    if mode in ('disk', 'network'):
        return [(name, name) for name in latest.get(mode + '_history', {})]
    if mode == 'gpu':
        return [(name, name) for name in latest.get('gpu_history', {})]
    if mode == 'gpu_memory':
        return [(name + ' · installed NVML', name) for name in latest.get('sensor_history', {}) if name]
    return []


def project_icon_sample(settings, value):
    row = dict(value)
    mode, target = settings['mode'], settings.get('target', '')
    if mode == 'cpu' and target:
        cores = value.get('cpu_cores', ())
        index = int(target) if target.isdecimal() and len(target) < 5 else -1
        row['cpu_percent'] = cores[index] if 0 <= index < len(cores) else None
    elif mode in ('disk', 'network') and target:
        current = value.get(mode + '_history', {}).get(target, {})
        for source, destination in (('read_bps', 'disk_read_bps'), ('write_bps', 'disk_write_bps')) if mode == 'disk' else (('recv_bps', 'net_recv_bps'), ('sent_bps', 'net_sent_bps')):
            row[destination] = current.get(source)
    elif mode == 'gpu':
        row['cpu_percent'] = value.get('gpu_history', {}).get(target, {}).get('percent') if target else value.get('gpu_percent')
    elif mode == 'gpu_memory':
        sensors = value.get('sensor_history', {})
        row['cpu_percent'] = sensors.get(target, {}).get('memory_percent') if target else value.get('gpu_memory_percent', max(
            (item['memory_percent'] for item in sensors.values() if item.get('memory_percent') is not None), default=None))
    return row


def icon_history(settings, history, seconds):
    """Preserve elapsed time and explicit gaps for Monitor's bounded renderer."""
    values = list(history)
    interval = settings.get('interval_ms', 1000) / 1000
    gaps = [{'sampled_at': current['sampled_at'] - interval / 2}
            for previous, current in zip(values, values[1:])
            if current['sampled_at'] - previous['sampled_at'] > interval * 2.5]
    # Missing markers survive downsampling. Compressing timestamps alone would
    # otherwise make a pause look continuous in a five/ten-minute tray graph.
    gaps = gaps[-59:]
    budget = 60-len(gaps)
    if len(values) > budget:
        values = ([values[-1]] if budget == 1 else
                  [values[round(index * (len(values)-1)/(budget-1))] for index in range(budget)])
    values = sorted(values + gaps, key=lambda value: value['sampled_at'])
    latest = values[-1]['sampled_at'] if values else 0
    result = []
    for value in values:
        row = dict(project_icon_sample(settings, value), sampled_at=59 - (latest-value['sampled_at']) / seconds * 59)
        result.append(row)
    renderer = dict(settings, mode='cpu' if settings['mode'] in ('gpu', 'gpu_memory') else settings['mode'],
                    interval_ms=1000, instrument_mode=settings['mode'], timeline_normalized=True)
    return renderer, result


class MonitorPreferencesDialog(QDialog):
    def __init__(self, settings, history=(), parent=None, *, state='live'):
        super().__init__(parent)
        self.setWindowTitle('Shadow State — graphs & tray')
        self.resize(790, 720)
        self.setMinimumSize(620, 560)
        self.settings = normalize_preferences(settings)
        self.history = list(history)
        self.preview_state = state if state in ('live', 'paused', 'stale') else 'live'
        self.icons = [dict(icon) for icon in self.settings['icons']]
        self._loading = False
        self._index = 0
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = SurfaceFrame('instrument')
        panel.setObjectName('moduleFrame')
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 15, 18, 15)
        layout.addWidget(label('SYSTEM INSTRUMENTS', kind='eyebrow'))
        layout.addWidget(label('Each tray icon is an independent instrument. All share one counter sampler.', kind='muted', wrap=True))
        self.enabled = QCheckBox('Show notification-area icons')
        self.enabled.setChecked(self.settings['tray_enabled'])
        self.close_to_tray = QCheckBox('Closing the window keeps Shadow State running in the tray')
        self.close_to_tray.setChecked(self.settings['close_to_tray'])
        layout.addWidget(self.enabled)
        layout.addWidget(self.close_to_tray)
        form = QFormLayout()
        self.interval = QComboBox()
        for value in (500, 1000, 2000, 5000):
            self.interval.addItem(f'{value/1000:g} ' + ('second' if value == 1000 else 'seconds'), value)
        self.interval.setCurrentIndex(self.interval.findData(self.settings['interval_ms']))
        self.duration = QComboBox()
        for value in HISTORY_OPTIONS:
            self.duration.addItem(f'{value} seconds', value)
        self.duration.setCurrentIndex(self.duration.findData(self.settings['history_seconds']))
        form.addRow('Sample every', self.interval)
        form.addRow('Graph history', self.duration)
        layout.addLayout(form)
        self.alerts_enabled = QCheckBox('Notify about sustained high CPU or memory use')
        self.alerts_enabled.setChecked(self.settings['alerts']['enabled'])
        self.alerts_enabled.setEnabled(self.enabled.isChecked())
        self.alerts_enabled.setToolTip('Windows notifications require a notification-area icon.')
        self.enabled.toggled.connect(self.alerts_enabled.setEnabled)
        self.enabled.toggled.connect(lambda enabled: self.alerts_enabled.setChecked(False) if not enabled else None)
        layout.addWidget(self.alerts_enabled)
        alerts_form = QFormLayout()
        self.alert_controls = {}
        for key, caption, low, high, suffix in (
                ('cpu_threshold', 'CPU threshold', 10, 100, '%'),
                ('ram_threshold', 'Memory threshold', 10, 100, '%'),
                ('duration_seconds', 'Sustained for', 5, 120, ' seconds'),
                ('cooldown_seconds', 'Repeat no more than every', 60, 3600, ' seconds')):
            widget = QSpinBox()
            widget.setRange(low, high)
            widget.setSuffix(suffix)
            widget.setValue(self.settings['alerts'][key])
            widget.setEnabled(self.alerts_enabled.isChecked())
            self.alerts_enabled.toggled.connect(widget.setEnabled)
            alerts_form.addRow(caption, widget)
            alerts_form.setRowVisible(widget, self.alerts_enabled.isChecked())
            self.alerts_enabled.toggled.connect(lambda visible, field=widget: alerts_form.setRowVisible(field, visible))
            self.alert_controls[key] = widget
        layout.addLayout(alerts_form)
        self.list = QListWidget()
        self.list.setMaximumHeight(120)
        self.list.setAccessibleName('Configured notification icons')
        layout.addWidget(self.list)
        actions = QHBoxLayout()
        self.add_button = button('Add icon', self._add)
        self.remove_button = button('Remove icon', self._remove)
        actions.addWidget(self.add_button)
        actions.addWidget(self.remove_button)
        actions.addStretch()
        layout.addLayout(actions)
        edit = QFormLayout()
        self.mode, self.style, self.target = QComboBox(), QComboBox(), QComboBox()
        for mode in MODES:
            self.mode.addItem(MODE_NAMES[mode], mode)
        for name, value in (('Elapsed-time graph', 'graph'), ('Level bars', 'bars'), ('Percentage', 'number')):
            self.style.addItem(name, value)
        edit.addRow('Instrument', self.mode)
        edit.addRow('Source / device', self.target)
        edit.addRow('Display', self.style)
        layout.addLayout(edit)
        colors = QHBoxLayout()
        self.primary = button('Primary color', lambda: self._color('primary'))
        self.secondary = button('Secondary color', lambda: self._color('secondary'))
        colors.addWidget(self.primary)
        colors.addWidget(self.secondary)
        layout.addLayout(colors)
        artwork = QHBoxLayout()
        self.artwork = QLineEdit()
        self.artwork.setReadOnly(True)
        self.artwork.setPlaceholderText('Proof Foundry family emblem')
        artwork.addWidget(self.artwork, 1)
        artwork.addWidget(button('Choose PNG / ICO…', self._choose_artwork))
        artwork.addWidget(button('Use emblem', self.artwork.clear))
        layout.addLayout(artwork)
        layout.addWidget(label('ACTUAL PIXEL SIZES · no enlargement', kind='eyebrow'))
        size_grid = QGridLayout()
        self.pixel_previews = {}
        for column, pixels in enumerate(PREVIEW_PIXEL_SIZES, start=1):
            caption = label(f'{pixels} px', kind='muted')
            caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
            size_grid.addWidget(caption, 0, column)
        for row, (theme, background, foreground) in enumerate((('dark', '#101b20', '#e6eef4'), ('light', '#edf1f4', '#25353d')), start=1):
            caption = label(theme.capitalize() + ' taskbar', kind='muted')
            size_grid.addWidget(caption, row, 0)
            self.pixel_previews[theme] = {}
            for column, pixels in enumerate(PREVIEW_PIXEL_SIZES, start=1):
                item = PixelPreview()
                item.setAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setMinimumSize(42, 38)
                item.setScaledContents(False)
                item.setProperty('nativePreviewPixels', pixels)
                item.setAccessibleName(f'{pixels} pixel tray icon on {theme} background')
                item.setStyleSheet(f'background:{background};color:{foreground};border:1px solid #658087;border-radius:3px;')
                size_grid.addWidget(item, row, column)
                self.pixel_previews[theme][pixels] = item
        pixel_panel = QWidget()
        pixel_panel.setLayout(size_grid)
        layout.addWidget(pixel_panel)
        layout.addWidget(label('ENLARGED INSPECTION', kind='eyebrow'))
        self.preview = QLabel()
        self.preview.setMinimumHeight(60)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setStyleSheet('background:#101b20;border:1px solid #658087;border-radius:5px;')
        layout.addWidget(self.preview)
        self.explanation = label('', kind='muted', wrap=True)
        layout.addWidget(self.explanation)
        layout.addWidget(label('Windows decides which icons appear on the taskbar or in its hidden-icons menu. '
                               'A missing or invalid custom image falls back to the bundled emblem.', kind='muted', wrap=True))
        scroll.setWidget(panel)
        outer.addWidget(scroll, 1)
        footer = QHBoxLayout()
        footer.addStretch()
        footer.addWidget(button('Cancel', self.reject))
        footer.addWidget(button('Save instruments', self.accept, kind='primary'))
        outer.addLayout(footer)
        self.list.currentRowChanged.connect(self._select)
        for widget in (self.mode, self.style, self.target, self.interval, self.duration):
            widget.currentIndexChanged.connect(self._changed)
        self.artwork.textChanged.connect(self._changed)
        self._relist()

    def _relist(self):
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems([MODE_NAMES[icon['mode']] for icon in self.icons])
        self._index = min(max(self._index, 0), len(self.icons)-1)
        self.list.setCurrentRow(self._index)
        self.list.blockSignals(False)
        self._select(self._index)
        self.add_button.setEnabled(len(self.icons) < 6)
        self.remove_button.setEnabled(len(self.icons) > 1)

    def _select(self, index):
        if index < 0:
            return
        self._index, self._loading = index, True
        value = self.icons[index]
        self.mode.setCurrentIndex(self.mode.findData(value['mode']))
        self.style.setCurrentIndex(self.style.findData(value['style']))
        self.artwork.setText(value.get('custom_icon', ''))
        self._targets(value['mode'], value.get('target', ''))
        self._loading = False
        self._changed()

    def _targets(self, mode, target):
        self.target.blockSignals(True)
        self.target.clear()
        self.target.addItem('All devices · busiest' if mode in ('gpu', 'gpu_memory') else 'All devices · total', '')
        for title, key in target_choices(mode, self.history[-1] if self.history else None):
            self.target.addItem(title, key)
        if target and self.target.findData(target) < 0:
            self.target.addItem(target + ' · unavailable', target)
        self.target.setCurrentIndex(max(0, self.target.findData(target)))
        self.target.setEnabled(mode in ('cpu', 'disk', 'network', 'gpu', 'gpu_memory'))
        self.target.blockSignals(False)

    def _changed(self, *_):
        if self._loading or not self.icons:
            return
        if self.mode.currentData() != self.icons[self._index]['mode']:
            self._targets(self.mode.currentData(), '')
        value = normalize_icon(dict(self.icons[self._index], mode=self.mode.currentData(), target=self.target.currentData(),
                                    style=self.style.currentData(), custom_icon=self.artwork.text()))
        self.icons[self._index] = value
        if self.style.currentData() != value['style']:
            self.style.setCurrentIndex(self.style.findData(value['style']))
        self.list.item(self._index).setText(MODE_NAMES[value['mode']] + (' · ' + value['target'] if value['target'] else ''))
        self.style.setEnabled(value['mode'] != 'logo')
        color_names = {'cpu_ram': ('CPU', 'RAM'), 'cpu': ('CPU', 'Secondary'),
                       'ram': ('RAM', 'Secondary'), 'disk': ('Read', 'Write'),
                       'network': ('Receive', 'Send'), 'gpu': ('GPU', 'Secondary'),
                       'gpu_memory': ('GPU memory', 'Secondary'), 'logo': ('Primary', 'Secondary')}
        for key, widget in (('primary', self.primary), ('secondary', self.secondary)):
            pixmap = QPixmap(16, 16)
            pixmap.fill(QColor(value[key]))
            widget.setIcon(QIcon(pixmap))
            widget.setText(color_names[value['mode']][key == 'secondary'] + ' · ' + value[key].upper())
            widget.setEnabled(value['mode'] != 'logo' and (key == 'primary' or value['mode'] in ('cpu_ram', 'disk', 'network')))
        render, history = icon_history(value, self.history, self.duration.currentData())
        self.preview.setPixmap(QPixmap.fromImage(render_metric_image(render, history, 48, state=self.preview_state)))
        for pixels in PREVIEW_PIXEL_SIZES:
            image = render_metric_image(render, history, pixels, state=self.preview_state)
            for theme in self.pixel_previews.values():
                theme[pixels].set_native_image(image)
                theme[pixels].setToolTip(instrument_tooltip(value, self.history[-1] if self.history else None,
                    paused=self.preview_state == 'paused', stale=self.preview_state == 'stale'))
        self.explanation.setText('Preview uses readings captured when these settings opened. Missing readings are unavailable. ' + (
            'GPU shows the busiest physical engine; unsupported drivers and virtual machines remain unavailable.'
            if value['mode'] == 'gpu' else 'GPU memory percentage needs an installed NVML device that reports capacity and used memory.' if value['mode'] == 'gpu_memory' else 'CPU/RAM percentages use 0–100%; disk/network directions share a recent-activity scale.'))

    def _add(self):
        if len(self.icons) < 6:
            self.icons.append(normalize_icon({'mode': 'cpu'}))
            self._index = len(self.icons)-1
            self._relist()

    def _remove(self):
        if len(self.icons) > 1:
            self.icons.pop(self._index)
            self._relist()

    def _color(self, key):
        value = QColorDialog.getColor(QColor(self.icons[self._index][key]), self, 'Instrument color')
        if value.isValid():
            self.icons[self._index][key] = value.name()
            self._changed()

    def _choose_artwork(self):
        name, _ = QFileDialog.getOpenFileName(self, 'Choose local tray artwork', '', 'Tray artwork (*.png *.ico)')
        if not name:
            return
        try:
            path = Path(name).resolve(strict=True)
            if name.startswith(('\\\\', '//')) or path.suffix.lower() not in ('.png', '.ico') or path.stat().st_size > 16*1024**2:
                raise ValueError('Choose a local PNG / ICO smaller than 16 MiB.')
            reader = QImageReader(str(path))
            dimensions = reader.size()
            if not reader.canRead() or not dimensions.isValid() or max(dimensions.width(), dimensions.height()) > 4096:
                raise ValueError('Choose readable artwork no larger than 4096 × 4096 pixels.')
            self.artwork.setText(str(path))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'Artwork unavailable', str(error))

    def values(self):
        return normalize_preferences({'tray_enabled': self.enabled.isChecked(),
            'close_to_tray': self.close_to_tray.isChecked(), 'icons': self.icons,
            'interval_ms': self.interval.currentData(), 'history_seconds': self.duration.currentData(),
            'alerts': {'enabled': self.alerts_enabled.isChecked(),
                       **{key: value.value() for key, value in self.alert_controls.items()}}})


class MonitorTray(QObject):
    snapshotReady = Signal(object)
    preferencesChanged = Signal(dict)
    stateChanged = Signal()
    pauseChanged = Signal(bool)
    performanceRequested = Signal()
    quitRequested = Signal()
    alertRaised = Signal(dict)

    def __init__(self, window, prefs_path=None, *, collector_factory=SystemCollector,
                 sampler_factory=SystemSampler, icon_factory=QSystemTrayIcon, enable_tray=True):
        super().__init__(window)
        self.window, self.path = window, Path(prefs_path or preference_path())
        self.settings, self.preference_warning = load_preferences(self.path)
        self.latest = None
        self.history = deque(maxlen=1201)
        self.icons, self._icon_factory = [], icon_factory
        self.enabled, self.paused, self.closed = enable_tray, False, False
        self.performance_visible = False
        self.replay_collection = False
        self._paint_signature = None
        self._alert_started, self._alert_last = {}, {}
        self._last_alert_sample = None
        self._available = system_tray_available()
        self.sampler = sampler_factory(self, collector_factory=collector_factory)
        self.sampler.snapshotReady.connect(self._sample)
        self.menu = QMenu(window)
        self.actions = {}
        for key, title, callback in (('show', 'Show Shadow State', self.show_window),
                ('performance', 'Open performance instruments', self._performance),
                ('customize', 'Customize graphs & tray…', self.customize),
                ('pause', 'Pause counters', lambda: self.set_paused(not self.paused)),
                ('quit', 'Quit Shadow State', self.quitRequested.emit)):
            action = self.menu.addAction(title)
            action.triggered.connect(callback)
            self.actions[key] = action
        self.health = QTimer(self)
        self.health.setInterval(1000)
        self.health.timeout.connect(self._health)
        self.health.start()
        self._rebuild_icons()
        self._sync_sampling()

    @property
    def available(self):
        return self.enabled and self.settings['tray_enabled'] and self._available and bool(self.icons)

    def _rebuild_icons(self):
        self._paint_signature = None
        for icon in self.icons:
            icon.hide()
            icon.deleteLater()
        self.icons.clear()
        if self.closed or not (self.enabled and self.settings['tray_enabled'] and self._available):
            return
        stale = self.latest is not None and time.monotonic() - self.latest['sampled_at'] > max(5, self.settings['interval_ms']/1000*3)
        state = 'paused' if self.paused else 'stale' if stale else 'live'
        for settings in self.settings['icons']:
            render, history = icon_history(settings, self.history, self.settings['history_seconds'])
            icon = self._icon_factory(metric_icon(render, history, state=state), self)
            icon.setContextMenu(self.menu)
            icon.activated.connect(self._activated)
            self.icons.append(icon)
            icon.show()
        self._paint_icons()

    def _activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def show_window(self):
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def _performance(self):
        self.show_window()
        self.performanceRequested.emit()

    def request_close(self):
        if self.settings['close_to_tray'] and self.available and not self.closed:
            self.window.hide()
            return True
        return False

    def set_performance_visible(self, visible):
        self.performance_visible = bool(visible)
        self._sync_sampling()

    def set_replay_collection(self, active):
        """Share the existing collector with explicitly enabled rolling history."""
        self.replay_collection = bool(active)
        self._sync_sampling()

    def _sync_sampling(self):
        needed = self.replay_collection or self.performance_visible or self.settings['alerts']['enabled'] or (self.enabled and self.settings['tray_enabled'] and
                                              any(icon['mode'] != 'logo' for icon in self.settings['icons']))
        if needed and not self.paused and not self.closed:
            self.sampler.start(self.settings['interval_ms'])
        else:
            self.sampler.stop()

    def set_paused(self, paused):
        if self.paused == bool(paused):
            return
        self.paused = bool(paused)
        self._alert_started.clear()
        self.actions['pause'].setText('Resume counters' if self.paused else 'Pause counters')
        self._sync_sampling()
        self._paint_icons()
        self.stateChanged.emit()
        self.pauseChanged.emit(self.paused)

    def apply_settings(self, settings, *, persist=True):
        current = save_preferences(settings, self.path) if persist else normalize_preferences(settings)
        if not current['tray_enabled'] and not self.window.isVisible():
            self.show_window()
        self.settings = current
        self._alert_started.clear()
        self.preference_warning = ''
        self._trim_history()
        self._rebuild_icons()
        self._sync_sampling()
        self.preferencesChanged.emit(self.settings)
        self.stateChanged.emit()
        return current

    def customize(self):
        self.show_window()
        stale = self.latest is not None and time.monotonic() - self.latest['sampled_at'] > max(5, self.settings['interval_ms']/1000*3)
        state = 'paused' if self.paused else 'stale' if stale else 'live'
        dialog = MonitorPreferencesDialog(self.settings, self.history, self.window, state=state)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.apply_settings(dialog.values())
            except (OSError, ValueError) as error:
                QMessageBox.warning(self.window, 'Preferences were not saved', str(error))

    def _trim_history(self):
        if self.history:
            earliest = self.history[-1]['sampled_at'] - self.settings['history_seconds']
            while self.history and self.history[0]['sampled_at'] < earliest:
                self.history.popleft()

    def _sample(self, snapshot):
        if self.closed or self.paused:
            return
        self.latest = snapshot
        keys = ('sampled_at', 'recorded_at_utc', 'cpu_percent', 'ram_percent', 'disk_read_bps', 'disk_write_bps',
                'net_recv_bps', 'net_sent_bps', 'gpu_percent')
        retained = {key: snapshot.get(key) for key in keys}
        retained['cpu_cores'] = tuple(snapshot.get('cpu_cores', [])[:1024])
        # Retain numeric histories, not device addresses/metadata or full rows.
        retained['disk_history'] = {row['name']: {key: row.get(key) for key in ('read_bps', 'write_bps', 'busy_percent')}
                                    for row in snapshot.get('disks', [])[:256]}
        retained['network_history'] = {row['name']: {key: row.get(key) for key in ('recv_bps', 'sent_bps')}
                                       for row in snapshot.get('adapters', [])[:256]}
        retained['gpu_history'] = {}
        for row in snapshot.get('gpu_engines', [])[:4096]:
            device = row['engine'].split('_eng_', 1)[0]
            previous = retained['gpu_history'].setdefault(device, {'percent': None})
            if row.get('percent') is not None:
                previous['percent'] = max(previous['percent'] or 0, row['percent'])
        retained['sensor_history'] = {row['id']: {key: row.get(key) for key in
            ('temperature_c', 'memory_used', 'memory_total', 'memory_percent', 'power_w', 'fan_percent', 'gpu_percent')}
            for row in snapshot.get('sensor_devices', [])[:32] if row.get('id')}
        retained['gpu_memory_percent'] = max((row['memory_percent'] for row in snapshot.get('sensor_devices', [])[:32]
            if row.get('memory_percent') is not None), default=None)
        self.history.append(retained)
        self._trim_history()
        self._paint_icons()
        self._check_alerts(snapshot)
        self.snapshotReady.emit(snapshot)

    def _check_alerts(self, snapshot):
        settings = self.settings['alerts']
        now = snapshot['sampled_at']
        if self._last_alert_sample is not None and now-self._last_alert_sample > self.settings['interval_ms']/1000*2.5:
            self._alert_started.clear()
        self._last_alert_sample = now
        if not settings['enabled']:
            self._alert_started.clear()
            return
        for metric, title in (('cpu', 'CPU'), ('ram', 'Memory')):
            value = snapshot.get(metric + '_percent')
            if value is None or value < settings[metric + '_threshold']:
                self._alert_started.pop(metric, None)
                continue
            since = self._alert_started.setdefault(metric, now)
            if now-since < settings['duration_seconds'] or now-self._alert_last.get(metric, -float('inf')) < settings['cooldown_seconds']:
                continue
            self._alert_last[metric] = now
            alert = {'metric': metric, 'value': value, 'sampled_at': now,
                     'message': f'{title} has remained at or above {settings[metric + "_threshold"]}% for {settings["duration_seconds"]} seconds. Current reading: {value:.1f}%.'}
            if self.available:
                self.icons[0].showMessage('Shadow State · ' + title, alert['message'], QSystemTrayIcon.MessageIcon.Information, 7000)
            self.alertRaised.emit(alert)

    def _paint_icons(self):
        stale = self.latest is not None and time.monotonic() - self.latest['sampled_at'] > max(5, self.settings['interval_ms']/1000*3)
        signature = (self.latest.get('sampled_at') if self.latest else None, self.paused, stale)
        if signature == self._paint_signature:
            return
        self._paint_signature = signature
        for icon, settings in zip(self.icons, self.settings['icons']):
            render, history = icon_history(settings, self.history, self.settings['history_seconds'])
            state = 'paused' if self.paused else 'stale' if stale else 'live'
            icon.setIcon(metric_icon(render, history, state=state))
            icon.setToolTip(instrument_tooltip(settings, self.history[-1] if self.history else None,
                                             paused=self.paused, stale=stale))

    def _health(self):
        if self.closed:
            return
        available = system_tray_available()
        if available != self._available:
            self._available = available
            self._rebuild_icons()
            if not available and not self.window.isVisible():
                self.show_window()
        self._paint_icons()
        self.stateChanged.emit()

    def stop(self):
        self.closed = True
        self.health.stop()
        self.sampler.stop()
        for icon in self.icons:
            icon.hide()

"""Native tray controls with honest live previews at notification-area sizes."""
from __future__ import annotations

import math
from collections import deque
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QLineEdit, QVBoxLayout, QWidget,
)

from final_zero.tray_metrics import HISTORY_LIMIT, normalize_tray_settings, render_metric_image
from final_zero.widgets import button, card, label


class TrayPreferences(QWidget):
    changed = Signal()

    """Edits a value object; saving and sampling remain the owner's responsibility."""

    def __init__(self, settings=None, parent=None):
        super().__init__(parent)
        self.setProperty('station', 'instrument')
        self._loading = False
        self._live = False
        self._history = deque(maxlen=HISTORY_LIMIT)
        self._examples = [SimpleNamespace(
            sampled_at=float(i), cpu_percent=34 + 22 * math.sin(i / 4),
            ram_percent=62 + 3 * math.sin(i / 11), ram_used=10 * 1024**3,
            ram_total=16 * 1024**3, disk_read_bps=(3 + math.sin(i / 4)) * 1024**2,
            disk_write_bps=(1.2 + math.sin(i / 7)) * 1024**2,
            net_recv_bps=(1.4 + math.sin(i / 5)) * 1024**2,
            net_sent_bps=(0.25 + 0.1 * math.sin(i / 3)) * 1024**2, error='',
        ) for i in range(60)]

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel, layout = card('Tray monitor')
        panel.material = 'instrument'
        outer.addWidget(panel)
        layout.addWidget(label('Choose what the taskbar notification icon shows. '
                               'Hover over it for exact readings; right-click for controls.',
                               kind='muted', wrap=True))
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.mode = QComboBox()
        for title, value in (
            ('CPU + memory', 'cpu_ram'), ('CPU load', 'cpu'), ('Memory use', 'ram'),
            ('Disk read / write', 'disk'), ('Network receive / send', 'network'),
            ('Final Zero or custom artwork', 'logo'),
        ):
            self.mode.addItem(title, value)
        self.mode.setAccessibleName('Tray metric')
        self.style = QComboBox()
        for title, value in (('History graph', 'graph'), ('Level bars', 'bars'), ('Percentage', 'number')):
            self.style.addItem(title, value)
        self.style.setAccessibleName('Tray display style')
        self.interval = QComboBox()
        for title, value in (('Every 0.5 seconds', 500), ('Every second', 1000),
                             ('Every 2 seconds', 2000), ('Every 5 seconds', 5000)):
            self.interval.addItem(title, value)
        self.interval.setAccessibleName('Tray update speed')
        form.addRow('Show', self.mode)
        form.addRow('Display', self.style)
        form.addRow('Update', self.interval)
        layout.addLayout(form)

        self.primary_color = '#70e3b2'
        self.secondary_color = '#79c6ff'
        self.color_row = QWidget()
        colors = QHBoxLayout(self.color_row)
        colors.setContentsMargins(0, 0, 0, 0)
        self.primary_button = button('Primary color', lambda: self._choose_color(False))
        self.secondary_button = button('Secondary color', lambda: self._choose_color(True))
        self.primary_button.setAccessibleName('Primary tray color')
        self.secondary_button.setAccessibleName('Secondary tray color')
        colors.addWidget(self.primary_button)
        colors.addWidget(self.secondary_button)
        colors.addStretch(1)
        layout.addWidget(self.color_row)

        self.artwork_row = QWidget()
        artwork = QHBoxLayout(self.artwork_row)
        artwork.setContentsMargins(0, 0, 0, 0)
        self.custom_icon = QLineEdit()
        self.custom_icon.setReadOnly(True)
        self.custom_icon.setPlaceholderText('Final Zero emblem')
        self.custom_icon.setAccessibleName('Custom tray artwork file')
        artwork.addWidget(self.custom_icon, 1)
        artwork.addWidget(button('Choose image…', self._choose_artwork))
        artwork.addWidget(button('Use emblem', self.custom_icon.clear))
        layout.addWidget(self.artwork_row)
        self.description = label('', kind='muted', wrap=True)
        layout.addWidget(self.description)
        self.artwork_status = label('', kind='muted', wrap=True)
        self.artwork_status.hide()
        layout.addWidget(self.artwork_status)

        self.preview_status = label('Style preview · example readings', kind='eyebrow')
        layout.addWidget(self.preview_status)
        previews = QHBoxLayout()
        previews.setSpacing(12)
        self.preview_labels = []
        for title, background, foreground in (
            ('Dark taskbar', '#10151b', '#cfdae5'),
            ('Light taskbar', '#e6e9ed', '#36424e'),
        ):
            surface = QFrame()
            surface.setObjectName('trayPreviewSurface')
            surface.setStyleSheet(
                f'QFrame#trayPreviewSurface {{ background: {background}; border: 1px solid #647180; '
                'border-radius: 6px; }'
            )
            surface_layout = QVBoxLayout(surface)
            surface_layout.setContentsMargins(12, 8, 12, 8)
            caption = label(title)
            caption.setStyleSheet(f'color: {foreground}; font-size: 11px;')
            surface_layout.addWidget(caption)
            sizes = QHBoxLayout()
            sizes.setSpacing(16)
            for size in (16, 24, 32):
                column = QVBoxLayout()
                icon = label()
                icon.setFixedSize(32, 32)
                icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
                icon.setAccessibleName(f'{title} tray preview at {size} pixels')
                column.addWidget(icon, alignment=Qt.AlignmentFlag.AlignHCenter)
                dimensions = label(f'{size} px')
                dimensions.setAlignment(Qt.AlignmentFlag.AlignCenter)
                dimensions.setStyleSheet(f'color: {foreground}; font-size: 11px;')
                column.addWidget(dimensions)
                sizes.addLayout(column)
                self.preview_labels.append((icon, size))
            sizes.addStretch(1)
            surface_layout.addLayout(sizes)
            previews.addWidget(surface, 1)
        layout.addLayout(previews)
        layout.addWidget(label('Save settings to apply. Windows controls whether an icon is visible '
                               'on the taskbar or inside the hidden-icons menu.', kind='muted', wrap=True))
        self.mode.currentIndexChanged.connect(self._changed)
        self.style.currentIndexChanged.connect(self._changed)
        self.interval.currentIndexChanged.connect(self._changed)
        self.custom_icon.textChanged.connect(self._changed)
        self.set_values(settings)

    def values(self):
        return normalize_tray_settings({
            'mode': self.mode.currentData(), 'style': self.style.currentData(),
            'interval_ms': self.interval.currentData(), 'primary': self.primary_color,
            'secondary': self.secondary_color, 'custom_icon': self.custom_icon.text(),
        })

    def set_values(self, settings):
        config = normalize_tray_settings(settings)
        self._loading = True
        try:
            self.mode.setCurrentIndex(self.mode.findData(config['mode']))
            self.style.setCurrentIndex(self.style.findData(config['style']))
            self.interval.setCurrentIndex(self.interval.findData(config['interval_ms']))
            self.primary_color, self.secondary_color = config['primary'], config['secondary']
            self.custom_icon.setText(config.get('custom_icon', ''))
            self.artwork_status.hide()
        finally:
            self._loading = False
        self._changed()

    def set_snapshot(self, snapshot):
        if snapshot is None:
            self._history.clear()
            self._live = False
        else:
            self._history.append(snapshot)
            self._live = True
        if self.isVisible():
            self._render_preview()

    def showEvent(self, event):
        super().showEvent(event)
        self._render_preview()

    def _changed(self, *_):
        if self._loading:
            return
        mode = self.mode.currentData()
        numeric = mode in ('cpu', 'ram')
        self.style.model().item(self.style.findData('number')).setEnabled(numeric)
        if self.style.currentData() == 'number' and not numeric:
            self.style.setCurrentIndex(self.style.findData('bars' if mode == 'cpu_ram' else 'graph'))
        self.style.setEnabled(mode != 'logo')
        self.color_row.setVisible(mode != 'logo')
        self.artwork_row.setVisible(mode == 'logo')
        self.secondary_button.setEnabled(mode in ('cpu_ram', 'disk', 'network'))
        first, second, description = {
            'cpu': ('CPU', '', 'CPU load across the whole system. The icon scale is 0–100%.'),
            'ram': ('Memory', '', 'Physical memory in use. The icon scale is 0–100%.'),
            'cpu_ram': ('CPU', 'Memory', 'CPU and memory share one icon. Two colors keep the readings distinct.'),
            'disk': ('Read', 'Write', 'Combined disk transfer rates. Graphs scale to recent activity; hover for bytes per second.'),
            'network': ('Receive', 'Send', 'Combined network transfer rates. Graphs scale to recent activity; hover for bytes per second.'),
            'logo': ('', '', 'Use the Final Zero emblem or a local PNG / ICO image. Artwork needs no live sampling.'),
        }[mode]
        self.description.setText(description)
        for widget, title, color in ((self.primary_button, first, self.primary_color),
                                      (self.secondary_button, second or 'Secondary', self.secondary_color)):
            swatch = QPixmap(16, 16)
            swatch.fill(QColor(color))
            widget.setIcon(QIcon(swatch))
            widget.setText(f'{title} · {color.upper()}')
        self._render_preview()

        self.changed.emit()

    def _render_preview(self):
        settings = self.values()
        history = list(self._history) if self._live else self._examples
        self.preview_status.setText(
            'Artwork preview · actual icon sizes' if settings['mode'] == 'logo' else
            ('Live preview · actual icon sizes' if self._live else 'Style preview · example readings')
        )
        dpr = self.devicePixelRatioF()
        cache = {}
        for widget, size in self.preview_labels:
            if size not in cache:
                pixmap = QPixmap.fromImage(render_metric_image(settings, history, round(size * dpr)))
                pixmap.setDevicePixelRatio(dpr)
                cache[size] = pixmap
            widget.setPixmap(cache[size])

    def _choose_color(self, secondary):
        current = self.secondary_color if secondary else self.primary_color
        chosen = QColorDialog.getColor(QColor(current), self, 'Choose tray color')
        if chosen.isValid():
            if secondary:
                self.secondary_color = chosen.name()
            else:
                self.primary_color = chosen.name()
            self._changed()

    def _choose_artwork(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Choose tray artwork', '', 'Tray artwork (*.png *.ico)')
        if not path:
            return
        try:
            if path.startswith(('\\\\', '//')):
                raise ValueError('Choose a local PNG or ICO image.')
            target = Path(path).resolve(strict=True)
            if target.suffix.lower() not in ('.png', '.ico') or target.stat().st_size > 16 * 1024**2:
                raise ValueError('Choose a PNG or ICO image smaller than 16 MB.')
            reader = QImageReader(str(target))
            size = reader.size()
            if not reader.canRead() or not size.isValid() or max(size.width(), size.height()) > 4096:
                raise ValueError('Choose a readable image no larger than 4096 × 4096 pixels.')
            self.custom_icon.setText(str(target))
            self.artwork_status.setText('Keep this image at its current location. A missing image uses the Final Zero emblem.')
        except (OSError, ValueError) as error:
            self.artwork_status.setText(str(error) if isinstance(error, ValueError) else 'This image could not be opened.')
        self.artwork_status.show()

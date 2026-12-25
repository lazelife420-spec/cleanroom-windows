"""Live instrument panels; all charts use the tray's one bounded sampler."""
from __future__ import annotations

import math
import time
import csv

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFileDialog, QGridLayout, QHeaderView, QHBoxLayout, QMessageBox, QScrollArea, QTabWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from final_zero.materials import SurfaceFrame
from final_zero.widgets import button, label
from foundry_monitor.visuals import COLORS, TelemetryBarWidget, brush, percent_tone, set_tone, style_view


UTILIZATION_LEGEND = 'Utilization: mint below 70% · amber 70–89% · coral 90% or higher. High use is not a fault.'
TRANSFER_BLUE = QColor(COLORS['info']).lighter(130).name()


def size(value, suffix='B'):
    if value is None or not math.isfinite(value):
        return 'Unavailable'
    amount = float(value)
    for prefix in ('', 'Ki', 'Mi', 'Gi', 'Ti'):
        if abs(amount) < 1024 or prefix == 'Ti':
            return f'{amount:,.1f} {prefix}{suffix}'
        amount /= 1024


def number(value, suffix=''):
    return 'Unavailable' if value is None or not math.isfinite(value) else f'{value:,.1f}{suffix}'


def utilization_status(value):
    tone = percent_tone(value)
    return tone, {'active': 'Live', 'warning': 'High use', 'danger': 'Very high use',
                  'unavailable': 'Unavailable'}.get(tone, 'Live')


def history_value(row, field):
    if isinstance(field, str):
        return row.get(field)
    if field[0] == 'core':
        cores = row.get('cpu_cores', ())
        return cores[field[1]] if len(cores) > field[1] else None
    return row.get(field[0], {}).get(field[1], {}).get(field[2])


class HistoryGraph(QWidget):
    """An elapsed-time graph with gaps for unavailable or paused samples."""
    def __init__(self, fields, colors, *, percent=False, parent=None):
        super().__init__(parent)
        self.fields, self.colors, self.percent = fields, colors, percent
        self.history, self.seconds, self.interval = [], 120, 1.0
        self.setMinimumHeight(74)
        self.setAccessibleName('Resource history graph')

    def set_history(self, history, seconds=120, interval=1):
        self.history = list(history)
        self.seconds, self.interval = seconds, interval
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        plot = QRectF(self.rect()).adjusted(6, 5, -6, -19)
        bg = QLinearGradient(plot.topLeft(), plot.bottomLeft())
        bg.setColorAt(0.0, QColor('#060f15'))
        bg.setColorAt(1.0, QColor('#0a161e'))
        painter.fillRect(plot, bg)
        painter.setPen(QPen(QColor('#12232d'), 1, Qt.PenStyle.DotLine))
        for index in range(1, 8, 2):
            y = plot.top() + plot.height() * index / 8
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
        for index in range(1, 12, 2):
            x = plot.left() + plot.width() * index / 12
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
        painter.setPen(QPen(QColor('#1c323f'), 1))
        for index in range(5):
            y = plot.top() + plot.height() * index / 4
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
        for index in range(7):
            x = plot.left() + plot.width() * index / 6
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
        painter.setPen(QPen(QColor('#2c4454'), 1))
        painter.drawRect(plot)
        samples = self.history
        latest = samples[-1]['sampled_at'] if samples else time.monotonic()
        finite_vals = [
            history_value(row, field)
            for row in samples
            for field in self.fields
            if isinstance(history_value(row, field), (int, float)) and math.isfinite(history_value(row, field))
        ]
        observed_peak = max(finite_vals) if finite_vals else None
        maximum = 100.0 if self.percent else max(1024.0, (observed_peak or 0.0) * 1.05)
        painter.save()
        painter.setClipRect(plot)
        for field, color in zip(self.fields, self.colors):
            path, area_path, drawing, previous = QPainterPath(), QPainterPath(), False, None
            seg_start_x = None
            last_pt = None
            for row in samples:
                value, timestamp = history_value(row, field), row['sampled_at']
                x = plot.right() - (latest - timestamp) / self.seconds * plot.width()
                if value is None or not math.isfinite(value) or x < plot.left():
                    if drawing and last_pt is not None and seg_start_x is not None:
                        area_path.lineTo(last_pt.x(), plot.bottom())
                        area_path.lineTo(seg_start_x, plot.bottom())
                        area_path.closeSubpath()
                    drawing = False
                    previous = timestamp
                    continue
                y = plot.bottom() - min(maximum, max(0, value)) / maximum * plot.height()
                if not drawing or (previous is not None and timestamp - previous > self.interval * 2.5):
                    if drawing and last_pt is not None and seg_start_x is not None:
                        area_path.lineTo(last_pt.x(), plot.bottom())
                        area_path.lineTo(seg_start_x, plot.bottom())
                        area_path.closeSubpath()
                    path.moveTo(x, y)
                    area_path.moveTo(x, plot.bottom())
                    area_path.lineTo(x, y)
                    seg_start_x = x
                else:
                    path.lineTo(x, y)
                    area_path.lineTo(x, y)
                last_pt = QPointF(x, y)
                drawing, previous = True, timestamp
            if drawing and last_pt is not None and seg_start_x is not None:
                area_path.lineTo(last_pt.x(), plot.bottom())
                area_path.lineTo(seg_start_x, plot.bottom())
                area_path.closeSubpath()
            base_color = QColor(color)
            fill_grad = QLinearGradient(plot.topLeft(), plot.bottomLeft())
            top_fill = QColor(base_color)
            top_fill.setAlpha(74)
            bot_fill = QColor(base_color)
            bot_fill.setAlpha(6)
            fill_grad.setColorAt(0.0, top_fill)
            fill_grad.setColorAt(1.0, bot_fill)
            painter.fillPath(area_path, fill_grad)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            glow_color = QColor(base_color)
            glow_color.setAlpha(58)
            painter.setPen(QPen(glow_color, 3.8))
            painter.drawPath(path)
            painter.setPen(QPen(base_color, 1.9))
            painter.drawPath(path)
            if last_pt is not None:
                halo = QColor(base_color)
                halo.setAlpha(65)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(last_pt, 5.5, 5.5)
                painter.setBrush(base_color.lighter(145))
                painter.drawEllipse(last_pt, 2.6, 2.6)
                painter.setBrush(Qt.BrushStyle.NoBrush)
        if observed_peak is not None:
            peak_text = f'PEAK {observed_peak:.1f}%' if self.percent else f'PEAK {size(observed_peak, "B/s")}'
            font = painter.font()
            font.setPixelSize(10)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor('#85abbd'))
            painter.drawText(plot.adjusted(6, 3, -6, -3), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight, peak_text)
        painter.restore()
        painter.setPen(QColor('#9bb4c2'))
        painter.drawText(QRectF(6, self.height()-18, self.width()-12, 16), Qt.AlignmentFlag.AlignLeft,
                         f'−{self.seconds}s')
        painter.drawText(QRectF(6, self.height()-18, self.width()-12, 16), Qt.AlignmentFlag.AlignRight,
                         'Latest · ' + ('0–100%' if self.percent else size(maximum, 'B/s') + ' full scale'))
        if not samples:
            painter.setPen(QColor('#6c8494'))
            painter.drawText(plot, Qt.AlignmentFlag.AlignCenter, 'Waiting for live samples')


class GraphCard(SurfaceFrame):
    def __init__(self, title, fields, colors, *, percent=False, legends=(), parent=None):
        super().__init__('glass', parent)
        self.setObjectName('metricWell')
        self.title = title
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 8, 12, 6)
        box.setSpacing(3)
        heading = QHBoxLayout()
        self.heading = label(title, kind='eyebrow', wrap=True)
        self.status = label('WAITING', kind='muted')
        self._tone, self._status_text, self._mode = 'unavailable', 'Unavailable', 'WAITING'
        heading.addWidget(self.heading, 1)
        heading.addWidget(self.status)
        self.reading = label('Waiting for counters…', kind='sectionTitle', wrap=True)
        box.addLayout(heading)
        box.addWidget(self.reading)
        self.graph = HistoryGraph(fields, colors, percent=percent)
        self.graph.setAccessibleName(title + ' elapsed-time graph')
        box.addWidget(self.graph)
        legend = QHBoxLayout()
        self.legends = []
        for text, color in zip(legends, colors):
            item = label('● ' + text, kind='muted')
            item.setStyleSheet(f'color: {color};')
            legend.addWidget(item)
            self.legends.append(item)
        legend.addStretch()
        box.addLayout(legend)
        if percent:
            self.reading.setToolTip(UTILIZATION_LEGEND)
        self.set_monitor_mode('WAITING')

    def update_frame(self, text, history, settings, *, tone='active', status='Live'):
        self.reading.setText(text)
        self.reading.setAccessibleName(self.title + ': ' + text)
        self._tone, self._status_text = tone, status
        self.set_monitor_mode(self._mode)
        self.graph.set_history(history, settings['history_seconds'], settings['interval_ms']/1000)

    def set_monitor_mode(self, mode):
        self._mode = mode
        retained = mode in ('PAUSED', 'STALE')
        text = f'{mode} · retained' if retained else self._status_text if mode == 'LIVE' else 'WAITING'
        tone = 'paused' if mode == 'PAUSED' else 'warning' if mode == 'STALE' else self._tone
        self.status.setText(text)
        set_tone(self.status, tone, badge=True)
        set_tone(self.reading, 'unavailable' if retained else self._tone)


def table(headers):
    view = QTableWidget(0, len(headers))
    view.setHorizontalHeaderLabels(headers)
    view.setAlternatingRowColors(True)
    view.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    view.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    view.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    style_view(view)
    view.verticalHeader().hide()
    view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    view.horizontalHeader().setStretchLastSection(True)
    view.setColumnWidth(0, 230)
    view.setProperty('numericColumns', [index for index, text in enumerate(headers)
        if index and text not in ('Link', 'Addresses', 'Source')])
    return view


def fill(view, records, *, keys=None, tones=None):
    blocked = view.blockSignals(True)
    view.setUpdatesEnabled(False)
    try:
        view.setRowCount(len(records))
        for row, values in enumerate(records):
            for column, value in enumerate(values):
                text = str(value)
                item = view.item(row, column)
                if item is None:
                    item = QTableWidgetItem()
                    view.setItem(row, column, item)
                if item.text() != text:
                    item.setText(text)
                    item.setToolTip(text)
                if column == 0 and keys is not None:
                    item.setData(Qt.ItemDataRole.UserRole, keys[row])
                tone = tones[row].get(column) if tones else None
                tone = tone or ('unavailable' if text in ('Unavailable', 'Unknown', '—') else 'idle')
                foreground = brush(tone)
                if item.foreground() != foreground:
                    item.setForeground(foreground)
                if column in view.property('numericColumns'):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    finally:
        view.setUpdatesEnabled(True)
        view.blockSignals(blocked)


class PerformancePage(SurfaceFrame):
    def __init__(self, tray, parent=None):
        super().__init__('instrument', parent)
        self.tray = tray
        self.setObjectName('moduleFrame')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        header = QHBoxLayout()
        self.state = label('SYSTEM INSTRUMENTS · waiting for live counters', kind='eyebrow', wrap=True)
        header.addWidget(self.state, 1)
        self.pause = button('Pause counters', self._toggle_pause)
        self.pause.setToolTip('Pause the shared system sampler and retain its last readings. Resume starts fresh samples.')
        header.addWidget(self.pause)
        header.addWidget(button('Export history…', self.export_history))
        header.addWidget(button('Tray settings…', tray.customize))
        layout.addLayout(header)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(4, 4, 4, 4)
        grid.setSpacing(8)
        self.cards = {}
        definitions = [
            ('cpu', 'CPU · all logical processors', ('cpu_percent',), (COLORS['active'],), True, ('Utilization',)),
            ('ram', 'MEMORY · physical RAM', ('ram_percent',), (COLORS['info'],), True, ('RAM in use',)),
            ('disk', 'DISK · transfer', ('disk_read_bps', 'disk_write_bps'), (COLORS['active'], COLORS['info']), False, ('Read', 'Write')),
            ('network', 'NETWORK · transfer', ('net_recv_bps', 'net_sent_bps'), (COLORS['info'], TRANSFER_BLUE), False, ('Receive', 'Send')),
            ('gpu', 'GPU · busiest physical engine', ('gpu_percent',), (COLORS['active'],), True, ('Utilization',)),
        ]
        for index, (key, title, fields, colors, percent, legends) in enumerate(definitions):
            card = GraphCard(title, fields, colors, percent=percent, legends=legends)
            self.cards[key] = card
            grid.addWidget(card, index//2, index % 2)
        memory_panel = SurfaceFrame('glass')
        memory_panel.setObjectName('metricWell')
        memory_box = QVBoxLayout(memory_panel)
        memory_box.setContentsMargins(12, 8, 12, 6)
        memory_box.setSpacing(4)
        mem_head = QHBoxLayout()
        mem_head.addWidget(label('MEMORY / KERNEL TELEMETRY', kind='eyebrow'), 1)
        self.memory_status = label('WAITING', kind='muted')
        set_tone(self.memory_status, 'unavailable', badge=True)
        mem_head.addWidget(self.memory_status)
        memory_box.addLayout(mem_head)
        self.commit_gauge = TelemetryBarWidget('COMMIT CHARGE', 'Waiting for counters…', 0.0, 'unavailable')
        memory_box.addWidget(self.commit_gauge)
        self.memory = label('Commit and kernel memory will appear after a live sample.', kind='muted', wrap=True)
        self.memory.setStyleSheet(
            'background: #070e13; border: 1px solid #1e303c; border-left: 3px solid #40d9c7;'
            ' border-radius: 4px; padding: 6px 10px; color: #d6e6f2; font-family: "Consolas", "Segoe UI";'
            ' font-size: 11px;'
        )
        memory_box.addWidget(self.memory, 1)
        grid.addWidget(memory_panel, 2, 1)
        scroll.setWidget(page)
        self.tabs.addTab(scroll, 'Overview')
        self.cores = table(['Logical processor', 'Utilization'])
        self.disks = table(['Device', 'Read / s', 'Write / s', 'Read IOPS', 'Write IOPS', 'Busy %'])
        self.network = table(['Adapter', 'Link', 'Receive / s', 'Send / s', 'Link Mbps', 'Errors / s', 'Drops / s', 'Addresses'])
        for column, width in enumerate((220, 75, 115, 115, 95, 90, 90, 240)):
            self.network.setColumnWidth(column, width)
        self.gpu = table(['Physical engine', 'Utilization'])
        self.cores.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.cores.horizontalHeader().setStretchLastSection(False)
        self.cores.setColumnWidth(1, 120)
        self.device_cards = {}
        self._selected_devices = {'core': None, 'disk': None, 'network': None}
        for key, view, name, fields, colors, percent, legends in (
                ('core', self.cores, 'CPU cores', (('core', 0),), (COLORS['active'],), True, ('Utilization',)),
                ('disk', self.disks, 'Disks', (('disk_history', '', 'read_bps'), ('disk_history', '', 'write_bps')), (COLORS['active'], COLORS['info']), False, ('Read', 'Write')),
                ('network', self.network, 'Network', (('network_history', '', 'recv_bps'), ('network_history', '', 'sent_bps')), (COLORS['info'], TRANSFER_BLUE), False, ('Receive', 'Send'))):
            panel = QWidget()
            box = QVBoxLayout(panel)
            card = GraphCard('Select a ' + name.lower() + ' row', fields, colors, percent=percent, legends=legends)
            card.graph.setMinimumHeight(75)
            card.setMaximumHeight(230)
            box.addWidget(card)
            box.addWidget(view, 1)
            self.device_cards[key] = card
            view.itemSelectionChanged.connect(lambda kind=key: self._device_selection(kind))
            self.tabs.addTab(panel, name)
        self.tabs.addTab(self.gpu, 'GPU engines')
        sensor_panel = SurfaceFrame('glass')
        sensor_box = QVBoxLayout(sensor_panel)
        sensor_box.addWidget(label('THERMAL / GPU MEMORY', kind='eyebrow'))
        self.sensor_status = label('Waiting for hardware sensor readings…', kind='muted', wrap=True)
        sensor_box.addWidget(self.sensor_status)
        self.sensors = table(['Device', 'Temperature', 'VRAM used', 'VRAM total', 'VRAM use', 'Power', 'Fan', 'Source'])
        self.sensors.hide()
        sensor_box.addWidget(self.sensors, 1)
        sensor_box.addWidget(label('WINDOWS GPU ADAPTER MEMORY · bytes reported by the display driver', kind='eyebrow'))
        self.gpu_memory = table(['Adapter counter', 'Dedicated used', 'Shared used'])
        self.gpu_memory.horizontalHeader().setStretchLastSection(False)
        self.gpu_memory.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2):
            self.gpu_memory.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        sensor_box.addWidget(self.gpu_memory, 1)
        self.sensor_note = label('', kind='muted', wrap=True)
        sensor_box.addWidget(self.sensor_note)
        self.tabs.addTab(sensor_panel, 'Sensors / memory')
        self.tabs.currentChanged.connect(lambda _: self.update_snapshot(self.tray.latest))
        self.legend = label(UTILIZATION_LEGEND + ' Blue traces show network traffic; paired lines are labeled below each graph.', kind='muted', wrap=True)
        layout.addWidget(self.legend)
        self.note = label('The first CPU and transfer sample establishes a baseline. Missing counters stay unavailable.', kind='muted', wrap=True)
        layout.addWidget(self.note)
        tray.snapshotReady.connect(self.update_snapshot)
        tray.preferencesChanged.connect(lambda _: self.update_snapshot(tray.latest))
        tray.stateChanged.connect(self._state)
        self._state()

    def _toggle_pause(self):
        self.tray.set_paused(not self.tray.paused)

    def export_history(self):
        path, _ = QFileDialog.getSaveFileName(self, 'Export retained system totals', 'shadow-state-performance.csv', 'CSV files (*.csv)')
        if not path:
            return
        try:
            export_history(self.tray.history, path)
        except OSError as error:
            QMessageBox.warning(self, 'History could not be exported', str(error))

    def _state(self):
        self.pause.setText('Resume counters' if self.tray.paused else 'Pause counters')
        latest = self.tray.latest
        age = time.monotonic() - latest['sampled_at'] if latest else None
        mode = ('PAUSED' if self.tray.paused else 'WAITING' if age is None else
                'LIVE' if age < max(5, self.tray.settings['interval_ms']/1000*3) else 'STALE')
        retained = ' · showing retained readings' if mode in ('PAUSED', 'STALE') else ''
        self.state.setText(f'SYSTEM INSTRUMENTS · {mode}' + retained + (f' · last sample {max(0, age):.1f}s ago' if age is not None else ''))
        set_tone(self.state, {'LIVE': 'active', 'PAUSED': 'paused', 'STALE': 'warning', 'WAITING': 'unavailable'}[mode])
        for card in (*self.cards.values(), *self.device_cards.values()):
            card.set_monitor_mode(mode)

    def _device_selection(self, kind):
        snapshot = self.tray.latest
        if not snapshot:
            return
        view = {'core': self.cores, 'disk': self.disks, 'network': self.network}[kind]
        selected = view.currentRow()
        card = self.device_cards[kind]
        if selected < 0:
            previous = self._selected_devices[kind]
            if previous is not None:
                card.heading.setText((f'CPU {previous}' if kind == 'core' else str(previous)) + ' · retained selection')
            card.update_frame('Unavailable · selected device is absent' if previous is not None else
                              'Unavailable · no current device selected', self.tray.history, self.tray.settings,
                              tone='unavailable', status='Device unavailable')
            return
        target = view.item(selected, 0).data(Qt.ItemDataRole.UserRole)
        self._selected_devices[kind] = target
        if kind == 'core':
            cores = snapshot.get('cpu_cores', [])
            if target is None or target >= len(cores):
                return
            card.graph.fields = (('core', target),)
            card.heading.setText(f'CPU {target} · logical processor history')
            text = number(cores[target], '%')
            tone, status = utilization_status(cores[target])
        else:
            rows = snapshot.get('disks' if kind == 'disk' else 'adapters', [])
            row = next((row for row in rows if row['name'] == target), None)
            if row is None:
                return
            names = ('read_bps', 'write_bps') if kind == 'disk' else ('recv_bps', 'sent_bps')
            card.graph.fields = tuple((kind + '_history', row['name'], name) for name in names)
            card.heading.setText(row['name'] + ' · ' + ('read / write' if kind == 'disk' else 'receive / send'))
            labels = ('Read', 'Write') if kind == 'disk' else ('Receive', 'Send')
            text = ' · '.join(f'{title} {size(row.get(name), "B/s")}' for title, name in zip(labels, names))
            available = all(row.get(name) is not None for name in names)
            tone, status = ('info' if kind == 'network' else 'active', 'Live') if available else ('unavailable', 'Unavailable')
        card.title = card.heading.text()
        card.graph.setAccessibleName(card.title + ' elapsed-time graph')
        card.update_frame(text, self.tray.history, self.tray.settings, tone=tone, status=status)

    def _restore_device_selection(self, kind, view):
        target = self._selected_devices[kind]
        if target is None and view.rowCount():
            target = view.item(0, 0).data(Qt.ItemDataRole.UserRole)
            self._selected_devices[kind] = target
        selected = next((row for row in range(view.rowCount())
                         if view.item(row, 0).data(Qt.ItemDataRole.UserRole) == target), -1)
        blocked = view.blockSignals(True)
        try:
            if selected >= 0:
                view.selectRow(selected)
            else:
                view.clearSelection()
                view.setCurrentCell(-1, -1)
        finally:
            view.blockSignals(blocked)
        self._device_selection(kind)

    def showEvent(self, event):
        super().showEvent(event)
        self.tray.set_performance_visible(True)
        self.update_snapshot(self.tray.latest)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.tray.set_performance_visible(False)

    def update_snapshot(self, snapshot):
        self._state()
        if not snapshot or not self.isVisible():
            return
        history, settings = self.tray.history, self.tray.settings
        tab = self.tabs.currentIndex()
        if tab == 0:
            self._update_overview(snapshot, history, settings)
        elif tab == 1:
            cores = snapshot.get('cpu_cores', [])
            fill(self.cores, [(f'CPU {index}', number(value, '%')) for index, value in enumerate(cores)],
                 keys=list(range(len(cores))), tones=[{1: percent_tone(value)} for value in cores])
        elif tab == 2:
            disks = snapshot.get('disks', [])
            fill(self.disks, [(row['name'], size(row.get('read_bps'), 'B/s'), size(row.get('write_bps'), 'B/s'), number(row.get('read_iops')), number(row.get('write_iops')), number(row.get('busy_percent'), '%')) for row in disks],
                 keys=[row['name'] for row in disks], tones=[{5: percent_tone(row.get('busy_percent'))} for row in disks])
        elif tab == 3:
            adapters = snapshot.get('adapters', [])
            fill(self.network, [(row['name'], 'Up' if row.get('up') is True else 'Down' if row.get('up') is False else 'Unknown',
                size(row.get('recv_bps'), 'B/s'), size(row.get('sent_bps'), 'B/s'), number(row.get('speed_mbps')),
                number(row.get('errors_per_sec')), number(row.get('drops_per_sec')), ', '.join(row.get('addresses', [])) or 'Unavailable')
                for row in adapters], keys=[row['name'] for row in adapters], tones=[{
                    1: 'active' if row.get('up') is True else 'idle' if row.get('up') is False else 'unavailable',
                    2: 'info' if row.get('recv_bps') is not None else 'unavailable',
                    3: 'info' if row.get('sent_bps') is not None else 'unavailable',
                    **{column: 'warning' for column, name in ((5, 'errors_per_sec'), (6, 'drops_per_sec')) if (row.get(name) or 0) > 0}}
                for row in adapters])
        elif tab == 4:
            engines = snapshot.get('gpu_engines', [])
            fill(self.gpu, [(row['engine'], number(row['percent'], '%')) for row in engines],
                 tones=[{1: percent_tone(row.get('percent'))} for row in engines])
        elif tab == 5:
            devices = snapshot.get('sensor_devices', [])
            self.sensors.setVisible(bool(devices))
            self.sensor_status.setText(f'{len(devices)} device(s) detected through installed NVIDIA sensors. Unsupported fields remain unavailable.' if devices else
                'No compatible thermal sensors are available. Windows GPU memory readings appear below.')
            set_tone(self.sensor_status, 'active' if devices else 'unavailable')
            fill(self.sensors, [(row['name'], number(row.get('temperature_c'), ' °C'),
                size(row.get('memory_used')), size(row.get('memory_total')), number(row.get('memory_percent'), '%'),
                number(row.get('power_w'), ' W'), number(row.get('fan_percent'), '%'), row['source'])
                for row in devices], tones=[{4: percent_tone(row.get('memory_percent'))} for row in devices])
            fill(self.gpu_memory, [(row['id'], size(row.get('dedicated_used')), size(row.get('shared_used')))
                for row in snapshot.get('gpu_memory', [])])
            self.sensor_note.setText('\n'.join(value for value in (
                snapshot.get('sensor_error'), snapshot.get('gpu_memory_error'), snapshot.get('npu_error'),
                'No Windows GPU adapter memory counters are available.' if not snapshot.get('gpu_memory') else '',
                'Temperature, fan and power require installed NVIDIA NVML support. CPU/AMD/Intel thermal sensors are not exposed by this provider. Unavailable values are never substituted with zero. Windows adapter memory and NVML rows use separate driver identifiers.') if value))
        if 1 <= tab <= 3:
            key, view = (('core', self.cores), ('disk', self.disks), ('network', self.network))[tab-1]
            self._restore_device_selection(key, view)
        messages = [snapshot.get('error')]
        if tab in (0, 4):
            messages.append(snapshot.get('gpu_error'))
        if tab in (0, 2):
            messages.append('Disk busy percentage is unavailable where Windows does not expose a busy-time counter.')
        if tab == 3:
            messages.append('Up / Down is the reported link state. Unknown means link metadata is unavailable. Nonzero errors or drops are highlighted.')
        if tab == 4 and not snapshot.get('gpu_engines'):
            messages.append('No GPU engine counters are currently available.')
        if not any(messages):
            messages.append('The first sample establishes a baseline. Missing readings remain unavailable.')
        self.note.setText('\n'.join(value for value in messages if value))

    def _update_overview(self, snapshot, history, settings):
        texts = {
            'cpu': number(snapshot.get('cpu_percent'), '%') + ' · ' + number(snapshot.get('cpu_frequency_mhz'), ' MHz'),
            'ram': (number(snapshot.get('ram_percent'), '%') + ' · ' + size(snapshot.get('ram_used')) + ' / ' + size(snapshot.get('ram_total'))
                    if snapshot.get('ram_percent') is not None else 'Unavailable'),
            'gpu': number(snapshot.get('gpu_percent'), '%')}
        for key, text in texts.items():
            tone, status = utilization_status(snapshot.get(key + '_percent'))
            self.cards[key].update_frame(text, history, settings, tone=tone, status=status)
        for key, fields, titles in (('disk', ('disk_read_bps', 'disk_write_bps'), ('Read', 'Write')),
                                    ('network', ('net_recv_bps', 'net_sent_bps'), ('Receive', 'Send'))):
            available = all(snapshot.get(field) is not None for field in fields)
            text = ' · '.join(f'{title} {size(snapshot.get(field), "B/s")}' for title, field in zip(titles, fields))
            tone = ('info' if key == 'network' else 'active') if available else 'unavailable'
            self.cards[key].update_frame(text, history, settings, tone=tone, status='Live' if available else 'Unavailable')
        memory = snapshot.get('memory', {})
        commit_used, commit_limit = memory.get('commit_used'), memory.get('commit_limit')
        if isinstance(commit_used, (int, float)) and isinstance(commit_limit, (int, float)) and commit_limit > 0:
            commit_pct = min(100.0, max(0.0, float(commit_used) / float(commit_limit) * 100.0))
            commit_tone, commit_state = utilization_status(commit_pct)
            self.commit_gauge.set_metric(
                f"{commit_pct:.1f}%  ({size(commit_used)} / {size(commit_limit)})",
                commit_pct / 100.0,
                commit_tone,
            )
            self.memory_status.setText(commit_state)
            set_tone(self.memory_status, commit_tone, badge=True)
        else:
            self.commit_gauge.set_metric('Unavailable', 0.0, 'unavailable')
            self.memory_status.setText('Unavailable')
            set_tone(self.memory_status, 'unavailable', badge=True)
        self.memory.setText('\n'.join([
            'Commit: ' + size(memory.get('commit_used')) + ' / ' + size(memory.get('commit_limit')),
            'Peak commit: ' + size(memory.get('commit_peak')),
            'System cache: ' + size(memory.get('system_cache')),
            'Paged / nonpaged kernel: ' + size(memory.get('kernel_paged')) + ' / ' + size(memory.get('kernel_nonpaged')),
            'Processes / threads / handles: ' + ' / '.join(str(memory.get(key, '—')) for key in ('process_count', 'thread_count', 'handle_count'))]))


def export_history(history, path):
    """Export the retained samples, with UTC time and explicit empty missing fields."""
    from foundry_monitor.recording import cell
    fields = ('recorded_at_utc', 'sampled_at', 'cpu_percent', 'ram_percent', 'disk_read_bps',
              'disk_write_bps', 'net_recv_bps', 'net_sent_bps', 'gpu_percent')
    with open(path, 'w', newline='', encoding='utf-8-sig') as stream:
        writer = csv.DictWriter(stream, fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows({k: cell(v) for k, v in row.items()} for row in history)

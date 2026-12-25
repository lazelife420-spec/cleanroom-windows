"""Read-only investigation workspace for bounded, cited historical telemetry.

This module paints recorded data only. It has no process-control or Windows API
imports; opening a recorded row can never query or act on a reused live PID.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import json
import math

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QPlainTextEdit,
    QScrollArea, QSlider, QSplitter, QTableView, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from final_zero.materials import SurfaceFrame
from final_zero.widgets import button, label
from foundry_monitor.replay_diff import ProcessGenerationKey, diff_process_frames, diff_system_frames
from foundry_monitor.visuals import COLORS, set_tone, style_view


METRICS = {
    'CPU': (('cpu_percent',), '%', COLORS['active']),
    'Memory': (('ram_percent',), '%', COLORS['info']),
    'Disk read + write': (('disk_read_bps', 'disk_write_bps'), 'B/s', COLORS['warning']),
    'Network receive + send': (('net_recv_bps', 'net_sent_bps'), 'B/s', '#63c7b2'),
    'GPU busiest engine': (('gpu_percent',), '%', COLORS['new']),
}
PROCESS_COLUMNS = (('name', 'Recorded process'), ('pid', 'PID'), ('created', 'Created'),
                   ('cpu_percent', 'CPU % total'), ('rss', 'RAM'), ('read_bps', 'Read / s'),
                   ('write_bps', 'Write / s'), ('status', 'Recorded state'))
CONTRIBUTOR_COLUMNS = (('name', 'Contributor'), ('pid', 'PID'), ('metric', 'Measured resource'),
                       ('value', 'Value'), ('unit', 'Unit'), ('frame_id', 'Sample evidence'))
EVENT_COLUMNS = (('when', 'Recorded time'), ('description', 'Observed activity'), ('frame_id', 'Sample'))
DIFF_COLUMNS = (
    ('change', 'Change'),
    ('name', 'Process'),
    ('pid', 'PID'),
    ('cpu_delta', 'CPU Δ'),
    ('rss_delta', 'RAM Δ'),
    ('io_delta', 'I/O Δ'),
    ('note', 'Lineage / quality'),
)


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def amount(value, unit='B'):
    if not finite(value):
        return 'Unavailable'
    if unit == '%':
        return f'{value:.1f}%'
    for prefix in ('', 'Ki', 'Mi', 'Gi', 'Ti'):
        if abs(value) < 1024 or prefix == 'Ti':
            return f'{value:,.1f} {prefix}{unit}'
        value /= 1024


def stamp(value):
    return str(value or 'Timestamp unavailable').replace('T', ' ').replace('+00:00', 'Z')


def sample_label(value):
    value = str(value or 'unavailable')
    if ':' in value:
        session, sequence = value.rsplit(':', 1)
        return f'#{sequence} · {session[:8]}'
    return value


@dataclass(frozen=True)
class ImportedFrame:
    raw: dict

    @cached_property
    def summary(self):
        from foundry_monitor.replay import frame_summary
        return frame_summary(self.raw)

    def __getattr__(self, key):
        return self.raw.get(key)

    def decode(self):
        return self.raw


class EvidenceTableModel(QAbstractTableModel):
    """Virtual native rows; no per-process widgets or item allocation."""
    def __init__(self, columns, parent=None):
        super().__init__(parent)
        self.columns, self.rows = columns, []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.columns[section][1]

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        row = self.rows[index.row()]
        key = self.columns[index.column()][0]
        value = row.get(key)
        if role == Qt.ItemDataRole.UserRole:
            return row
        if role == Qt.ItemDataRole.TextAlignmentRole and finite(value):
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.DisplayRole:
            if value is None:
                return 'Unavailable'
            if key == 'rss':
                return amount(value)
            if key in ('read_bps', 'write_bps'):
                return amount(value, 'B/s')
            if key == 'cpu_percent':
                return amount(value, '%')
            if key == 'metric':
                return {'cpu_percent': 'CPU', 'rss': 'Working set', 'read_bps': 'Process I/O read',
                        'write_bps': 'Process I/O write'}.get(value, str(value))
            if key == 'value' and row.get('metric') in ('rss', 'read_bps', 'write_bps'):
                return amount(value, 'B' if row['metric'] == 'rss' else 'B/s')
            if key == 'value' and row.get('metric') == 'cpu_percent' and finite(value):
                return f'{value:.2f}'
            if key == 'unit':
                return {'cpu_percent': '% of machine', 'rss': 'working set', 'read_bps': 'process I/O',
                        'write_bps': 'process I/O'}.get(row.get('metric'), str(value))
            if key == 'frame_id' and ':' in str(value):
                return sample_label(value)
            if key == 'when' and ' ' in str(value):
                return str(value).split(' ', 1)[1].replace('Z', '')[:12]
            if isinstance(value, float):
                return f'{value:,.3f}'
            return str(value)
        if role == Qt.ItemDataRole.ToolTipRole:
            return str(value) if value is not None else 'No observation was available for this field.'

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()


class ReplayTimeline(QWidget):
    """Timestamp-based, pixel-bounded graph. Missing data breaks the trace."""
    frameSelected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.points = []
        self.selected_at = None
        self.metric_name = 'CPU'
        self.setMinimumHeight(135)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName('Historical activity timeline; click a sample or use the timeline slider')

    def set_frames(self, frames, metric):
        self.metric_name = metric
        fields = METRICS[metric][0]
        points = []
        for frame in frames:
            if frame.stream != 'system':
                continue
            summary = frame.summary or {}
            values = [summary.get(field) for field in fields]
            value = sum(values) if all(finite(item) for item in values) else None
            points.append((frame.id, frame.sampled_at, value, frame.status, summary.get('interval_ms', 1000)))
        self.points = points
        self.update()

    def _plot(self):
        return QRectF(self.rect()).adjusted(8, 10, -8, -27)

    def _bounds(self):
        if not self.points:
            return 0.0, 1.0
        start, end = self.points[0][1], self.points[-1][1]
        return start, max(start + 1, end)

    def mousePressEvent(self, event):
        if self.points and event.button() == Qt.MouseButton.LeftButton:
            start, end = self._bounds()
            ratio = min(1, max(0, (event.position().x() - self._plot().left()) / max(1, self._plot().width())))
            target = start + ratio * (end - start)
            point = min(self.points, key=lambda item: abs(item[1] - target))
            self.frameSelected.emit(point[0])
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if self.points and event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Home, Qt.Key.Key_End):
            index = min(range(len(self.points)), key=lambda i: abs(self.points[i][1] - (self.selected_at or self.points[-1][1])))
            if event.key() == Qt.Key.Key_Home:
                index = 0
            elif event.key() == Qt.Key.Key_End:
                index = len(self.points) - 1
            else:
                index = min(len(self.points)-1, max(0, index + (-1 if event.key() == Qt.Key.Key_Left else 1)))
            self.frameSelected.emit(self.points[index][0])
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        plot = self._plot()
        painter.fillRect(plot, QColor('#0b1015'))
        painter.setPen(QPen(QColor('#2b3b47'), 1))
        for index in range(5):
            y = plot.top() + index * plot.height() / 4
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
        start, end = self._bounds()
        unit, ink = METRICS[self.metric_name][1:]
        maximum = 100 if unit == '%' else max(1024, max((p[2] for p in self.points if p[2] is not None), default=0))
        painter.save()
        painter.setClipRect(plot)
        painter.setPen(QPen(QColor(ink), 1.5))
        # Collapse dense observations into pixel columns, retaining local extrema.
        # Each segment is independent, so a missing sample never gets bridged.
        columns, previous = {}, None

        def draw_columns():
            nonlocal previous
            for x, values in columns.items():
                low, high, last = min(values), max(values), values[-1]
                y = plot.bottom() - min(maximum, max(0, last)) / maximum * plot.height()
                point = QPointF(x, y)
                if previous is not None:
                    painter.drawLine(previous, point)
                painter.drawLine(QPointF(x, plot.bottom()-min(maximum, low)/maximum*plot.height()),
                                 QPointF(x, plot.bottom()-min(maximum, high)/maximum*plot.height()))
                painter.drawPoint(point)
                previous = point
            columns.clear()

        last_time = None
        for _, timestamp, value, state, interval_ms in self.points:
            gap = last_time is not None and timestamp - last_time > max(.5, interval_ms / 1000) * 2.5
            if value is None or state in ('error', 'unavailable', 'gap') or gap:
                draw_columns()
                previous = None
            if value is not None and state not in ('error', 'unavailable', 'gap'):
                x = round(plot.left() + (timestamp-start)/(end-start)*plot.width())
                columns.setdefault(x, []).append(value)
            last_time = timestamp
        draw_columns()
        if self.selected_at is not None:
            x = plot.left() + (self.selected_at-start)/(end-start)*plot.width()
            painter.setPen(QPen(QColor('#e8f1f6'), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
        painter.restore()
        painter.setPen(QColor('#9ab0be'))
        painter.drawText(QRectF(8, self.height()-24, self.width()-16, 20), Qt.AlignmentFlag.AlignLeft,
                         f'{end-start:.1f}s retained · {self.metric_name}')
        painter.drawText(QRectF(8, self.height()-24, self.width()-16, 20), Qt.AlignmentFlag.AlignRight,
                         '0–100%' if unit == '%' else amount(maximum, 'B/s') + ' full scale')
        if not self.points:
            painter.drawText(plot, Qt.AlignmentFlag.AlignCenter, 'No recorded system samples yet')
        elif all(point[2] is None for point in self.points):
            painter.drawText(plot, Qt.AlignmentFlag.AlignCenter, self.metric_name + ' unavailable in retained observations')
        painter.end()


class OverviewPage(QWidget):
    pauseRequested = Signal()
    saveRequested = Signal(object)
    openRequested = Signal()
    exportRequested = Signal(object)
    recordRequested = Signal()
    retentionChanged = Signal(int)

    def __init__(self, buffer, parent=None):
        super().__init__(parent)
        self.buffer = buffer
        self.selected_frame_id = None
        self.selected_data = None
        self.imported = False
        self._incident = None
        self._imported_frames = []
        self._pinned = None
        self._frames = []
        self._collection = 'UNAVAILABLE'
        self._collection_detail = ''
        self._recording = False
        self._live = True
        self._rendered = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll)
        body = SurfaceFrame('instrument')
        scroll.setWidget(body)
        content = QVBoxLayout(body)
        content.setContentsMargins(12, 10, 12, 10)
        status = QHBoxLayout()
        self.view_state = label('LIVE VIEW', kind='eyebrow')
        self.collection_state = label('UNAVAILABLE', kind='eyebrow')
        status.addWidget(self.view_state)
        status.addWidget(self.collection_state)
        status.addStretch()
        self.pause_button = button('Pause collection', self.pauseRequested.emit)
        self.live_button = button('Return to live', self.return_live)
        status.addWidget(self.pause_button)
        status.addWidget(self.live_button)
        content.addLayout(status)
        self.collection_detail = label('Waiting for a recorded observation.', kind='muted', wrap=True)
        content.addWidget(self.collection_detail)
        settings = QHBoxLayout()
        settings.addWidget(label('Retain', kind='muted'))
        self.retention = QComboBox()
        self.retention.setAccessibleName('Rolling telemetry retention')
        capacity_mib = getattr(buffer, 'max_bytes', 32*1024*1024) / 1024 / 1024
        capacity_frames = getattr(buffer, 'max_frames', 3600)
        self.retention.setToolTip(f'Requested duration is an upper bound. The retained telemetry budget is '
                                 f'{capacity_mib:g} MiB and {capacity_frames:,} observations. High process counts '
                                 'can shorten history; the actual retained span and evictions appear beside the timeline.')
        for seconds in (60, 300, 600, 1800):
            self.retention.addItem(f'{seconds // 60} min', seconds)
        self.retention.setCurrentIndex(max(0, self.retention.findData(getattr(buffer, 'retention_seconds', 300))))
        self.retention.currentIndexChanged.connect(lambda _: self.retentionChanged.emit(self.retention.currentData()))
        settings.addWidget(self.retention)
        settings.addWidget(label('Incident window', kind='muted'))
        self.range = QComboBox()
        self.range.setAccessibleName('Incident window ending at selected sample')
        for title, seconds in (('Last 30 s', 30), ('Last 60 s', 60), ('All retained', None)):
            self.range.addItem(title, seconds)
        self.range.setCurrentIndex(1)
        settings.addWidget(self.range)
        settings.addStretch()
        self.open_button = button('Open incident…', self.openRequested.emit)
        self.save_button = button('Save incident…', lambda: self._emit_incident(self.saveRequested))
        self.export_button = button('Export report…', lambda: self._emit_incident(self.exportRequested))
        settings.addWidget(self.open_button)
        settings.addWidget(self.save_button)
        settings.addWidget(self.export_button)
        content.addLayout(settings)
        graph = SurfaceFrame('glass')
        graph_box = QVBoxLayout(graph)
        graph_box.setContentsMargins(10, 8, 10, 8)
        graph_header = QHBoxLayout()
        graph_header.addWidget(label('STATE TIMELINE', kind='eyebrow'))
        self.span = label('No retained samples', kind='muted', wrap=True)
        graph_header.addWidget(self.span, 1)
        self.metric_selector = QComboBox()
        self.metric_selector.addItems(list(METRICS))
        self.metric_selector.setAccessibleName('Timeline resource')
        self.metric_selector.currentTextChanged.connect(self._metric_changed)
        graph_header.addWidget(self.metric_selector)
        graph_box.addLayout(graph_header)
        self.metric_reading = label('No system observation selected', kind='muted', wrap=True)
        graph_box.addWidget(self.metric_reading)
        self.timeline = ReplayTimeline()
        self.timeline.frameSelected.connect(self.select_frame)
        graph_box.addWidget(self.timeline)
        self.scrubber = QSlider(Qt.Orientation.Horizontal)
        self.scrubber.setAccessibleName('Recorded sample timeline; arrows select adjacent samples')
        self.scrubber.valueChanged.connect(self._scrub)
        graph_box.addWidget(self.scrubber)
        self.timestamp = label('No sample selected', kind='muted', wrap=True)
        graph_box.addWidget(self.timestamp)
        content.addWidget(graph)
        coverage_row = QHBoxLayout()
        self.coverage = label('No historical process inventory yet.', kind='muted', wrap=True)
        coverage_row.addWidget(self.coverage, 1)
        self.limits_toggle = QToolButton()
        self.limits_toggle.setText('Evidence limits ▸')
        self.limits_toggle.setCheckable(True)
        self.limits_toggle.setAccessibleName('Show evidence limits')
        coverage_row.addWidget(self.limits_toggle)
        content.addLayout(coverage_row)
        self.evidence_limits = QPlainTextEdit()
        self.evidence_limits.setReadOnly(True)
        self.evidence_limits.setMinimumHeight(75)
        self.evidence_limits.setMaximumHeight(100)
        self.evidence_limits.setAccessibleName('Collection and contributor analysis limitations')
        _text_css = (
            "QPlainTextEdit { background: #0b1015; color: #dce8f0; border: 1px solid #2b3b47;"
            " border-radius: 5px; padding: 6px; font-family: 'Cascadia Mono', Consolas, monospace; font-size: 11px; }"
        )
        self.evidence_limits.setStyleSheet(_text_css)
        self.evidence_limits.hide()
        self.limits_toggle.toggled.connect(self._toggle_limits)
        content.addWidget(self.evidence_limits)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setMinimumHeight(180)
        tabs = QTabWidget()
        self.evidence_tabs = tabs
        self.contributor_model = EvidenceTableModel(CONTRIBUTOR_COLUMNS, self)
        self.contributors = self._table(self.contributor_model, 'Measured contributing processes')
        tabs.addTab(self.contributors, 'Contributors')
        self.process_model = EvidenceTableModel(PROCESS_COLUMNS, self)
        self.processes = self._table(self.process_model, 'Processes at recorded timestamp')
        tabs.addTab(self.processes, 'Recorded processes')
        self.diff_panel = QWidget()
        diff_layout = QVBoxLayout(self.diff_panel)
        diff_layout.setContentsMargins(6, 6, 6, 6)
        diff_layout.setSpacing(6)
        diff_controls = QHBoxLayout()
        diff_controls.addWidget(label('Baseline (Frame A)', kind='muted'))
        self.diff_baseline = QComboBox()
        self.diff_baseline.setAccessibleName('State diff baseline frame')
        self.diff_baseline.addItem('Previous comparable frame', None)
        diff_controls.addWidget(self.diff_baseline, 1)
        self.diff_compare_button = button('Compare', self.refresh_state_diff)
        diff_controls.addWidget(self.diff_compare_button)
        diff_layout.addLayout(diff_controls)
        self.diff_status = label('Select State diff to compare baseline vs selected sample.', kind='eyebrow')
        diff_layout.addWidget(self.diff_status)
        self.diff_model = EvidenceTableModel(DIFF_COLUMNS, self)
        self.diff_table = self._table(self.diff_model, 'State diff process comparison')
        diff_layout.addWidget(self.diff_table, 1)
        self.diff_summary = QPlainTextEdit()
        self.diff_summary.setReadOnly(True)
        self.diff_summary.setMaximumHeight(78)
        self.diff_summary.setMinimumHeight(56)
        self.diff_summary.setStyleSheet(_text_css)
        self.diff_summary.setAccessibleName('State diff system and lifecycle summary')
        diff_layout.addWidget(self.diff_summary)
        tabs.addTab(self.diff_panel, 'State diff')
        self.diff_baseline.currentIndexChanged.connect(lambda *_: self.refresh_state_diff())
        tabs.currentChanged.connect(lambda *_: self.refresh_state_diff() if self.evidence_tabs.currentWidget() is self.diff_panel else None)
        split.addWidget(tabs)
        events_box = QWidget()
        events_layout = QVBoxLayout(events_box)
        events_layout.setContentsMargins(4, 0, 0, 0)
        events_layout.addWidget(label('NOTABLE OBSERVATIONS', kind='eyebrow'))
        self.events_model = EvidenceTableModel(EVENT_COLUMNS, self)
        self.events = self._table(self.events_model, 'Cited notable observations')
        self.events.clicked.connect(lambda index: self.select_frame(self.events_model.rows[index.row()]['frame_id']))
        events_layout.addWidget(self.events)
        split.addWidget(events_box)
        split.setSizes([600, 360])
        content.addWidget(split, 1)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMaximumHeight(110)
        self.detail.setMinimumHeight(75)
        self.detail.setStyleSheet(_text_css)
        self.detail.setAccessibleName('Recorded process evidence and limitations')
        self.detail.setPlaceholderText('Select a recorded process to inspect its captured values. Historical rows have no live actions.')
        self.processes.clicked.connect(self._process_detail)
        self.contributors.clicked.connect(self._contributor_detail)
        content.addWidget(self.detail)
        footer = QHBoxLayout()
        self.disclosure = label('Replay snapshots exclude command lines, paths, users and network addresses. '
                                'Contributors show measured activity, not proof of causation.', kind='muted', wrap=True)
        footer.addWidget(self.disclosure, 1)
        self.record_button = button('Record process CSV…', self.recordRequested.emit)
        self.record_button.setToolTip('Separate process CSV recorder: includes usernames and full executable paths. '
                                     'Replay incident snapshots use the narrower privacy allowlist.')
        footer.addWidget(self.record_button)
        content.addLayout(footer)
        self.refresh()

    @staticmethod
    def _table(model, name):
        view = QTableView()
        view.setModel(model)
        view.setAccessibleName(name)
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        view.setAlternatingRowColors(True)
        view.verticalHeader().hide()
        view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        view.horizontalHeader().setStretchLastSection(True)
        view.setColumnWidth(0, 160)
        widths = ((160, 65, 130, 105, 110, 125) if model.columns == CONTRIBUTOR_COLUMNS else
                  (100, 200, 130) if model.columns == EVENT_COLUMNS else
                  (100, 155, 60, 82, 92, 96, 175) if model.columns == DIFF_COLUMNS else
                  (180, 65, 150, 100, 110, 110, 110, 120))
        for column, width in enumerate(widths):
            view.setColumnWidth(column, width)
        style_view(view)
        return view

    def set_collection_state(self, state, detail=''):
        self._collection = state if state in ('LIVE', 'PAUSED', 'RECORDING', 'ERROR', 'UNAVAILABLE') else 'UNAVAILABLE'
        self._collection_detail = str(detail)
        self._update_state()

    def set_recording(self, enabled):
        self._recording = bool(enabled)
        self.record_button.setText('Stop process CSV' if enabled else 'Record process CSV…')
        self._update_state()

    @property
    def is_replay(self):
        return not self._live

    def request_export(self):
        self._emit_incident(self.exportRequested)

    def _update_state(self):
        collection = 'RECORDING' if self._recording and self._collection == 'LIVE' else self._collection
        self.collection_state.setText('COLLECTION · ' + collection + (' · process CSV active' if self._recording else ''))
        following = 'WAITING' if not self._frames else 'LIVE VIEW' if collection in ('LIVE', 'RECORDING') else 'LATEST · retained'
        self.view_state.setText(following if self._live else 'REPLAY · opened incident' if self.imported else 'REPLAY · recorded sample')
        view_tone = 'info' if not self._live else 'active' if following == 'LIVE VIEW' else 'unavailable'
        set_tone(self.view_state, view_tone, badge=True)
        set_tone(self.collection_state, {'LIVE': 'active', 'RECORDING': 'active', 'PAUSED': 'paused',
                                        'ERROR': 'danger', 'UNAVAILABLE': 'unavailable'}[collection], badge=True)
        self.collection_detail.setText(self._collection_detail or 'Collection status unavailable.')
        self.pause_button.setText('Resume collection' if self._collection == 'PAUSED' else 'Pause collection')
        self.live_button.setEnabled(not self._live)

    def _toggle_limits(self, checked):
        self.evidence_limits.setVisible(checked)
        self.limits_toggle.setText('Evidence limits ▾' if checked else 'Evidence limits ▸')

    def refresh(self):
        self._frames = self._imported_frames if self.imported else list(self.buffer.frames)
        self.timeline.set_frames(self._frames, self.metric_selector.currentText())
        self.range.setEnabled(not self.imported)
        self.range.setToolTip('Opened incidents preserve their captured window; saving updates only the selected evidence focus.'
                              if self.imported else 'Save the selected observation and its preceding recorded window.')
        self.scrubber.blockSignals(True)
        self.scrubber.setRange(0, max(0, len(self._frames)-1))
        if self._live and self._frames:
            self.selected_frame_id = self._frames[-1].id
            self._pinned = self._frames[-1]
        indices = {frame.id: index for index, frame in enumerate(self._frames)}
        if self.selected_frame_id in indices:
            self.scrubber.setValue(indices[self.selected_frame_id])
        self.scrubber.setEnabled(bool(self._frames))
        self.scrubber.blockSignals(False)
        if self._frames:
            seconds = max(0, self._frames[-1].sampled_at - self._frames[0].sampled_at)
            text = f'{len(self._frames):,} observations · {seconds:.1f}s retained'
            if not self.imported:
                used, cap = getattr(self.buffer, 'bytes_used', 0), getattr(self.buffer, 'max_bytes', 32*1024*1024)
                text += f' · {used/1024/1024:.1f}/{cap/1024/1024:.0f} MiB'
                text += f' · {getattr(self.buffer, "evicted_frames", 0):,} evicted · {getattr(self.buffer, "rejected_frames", 0):,} rejected'
            self.span.setText(text)
            self.span.setToolTip('Retention is limited by both elapsed time and capacity. Evicted observations are no longer retained; '
                                 'rejected observations were not admitted. Missing intervals remain gaps.')
        else:
            self.span.setText('No retained samples')
        self._update_events()
        self._sync_diff_baselines()
        self._render_selection()
        self._update_state()

    def _scrub(self, index):
        if 0 <= index < len(self._frames):
            self.select_frame(self._frames[index].id)

    def _metric_changed(self, *_):
        self.timeline.set_frames(self._frames, self.metric_selector.currentText())
        self._update_metric_reading(self._frame(self.selected_frame_id) or self._pinned)

    def _update_metric_reading(self, frame):
        candidates = [item for item in self._frames if item.stream == 'system' and frame is not None
                      and item.sampled_at <= frame.sampled_at]
        system = frame if frame is not None and frame.stream == 'system' else candidates[-1] if candidates else None
        title = self.metric_selector.currentText()
        fields, unit, _ = METRICS[title]
        age = frame.sampled_at-system.sampled_at if system is not None else None
        summary = system.summary if system is not None else {}
        allowed = min(10, max(3, summary.get('interval_ms', 1000)/1000*3))
        values = [summary.get(field) for field in fields]
        available = system is not None and system.status not in ('gap', 'error', 'unavailable') and age <= allowed
        value = sum(values) if available and all(finite(item) for item in values) else None
        text = title + ': ' + amount(value, unit)
        if available:
            text += f' · system sample {sample_label(system.id)} · time difference {age:.3f}s'
        else:
            text += ' · no preceding usable system observation at this timestamp'
        self.metric_reading.setText(text)
        self.metric_reading.setToolTip(f'System sample: {system.id}\nRecorded at: {system.recorded_at_utc}' if available else text)

    def select_frame(self, frame_id):
        if not self.imported:
            self._frames = list(self.buffer.frames)
        frame = next((item for item in self._frames if item.id == frame_id), None)
        if frame is None:
            return
        self.selected_frame_id, self._pinned, self._live = frame_id, frame, False
        self.refresh()

    def return_live(self):
        self.imported, self._incident, self._live, self._pinned = False, None, True, None
        self._imported_frames = []
        self.selected_frame_id = None
        self._rendered = None
        self.refresh()

    def set_incident(self, payload, *, validated=False):
        from foundry_monitor.replay import validate_incident
        # The owner may pass the result of the IO worker's strict loader. Direct
        # callers still validate; a scrub never repeats whole-incident validation.
        verified = payload if validated else validate_incident(payload)
        # Strict import validation already orders equal capture times by numeric
        # sequence; lexical IDs would incorrectly put observation #10 before #9.
        frames = [ImportedFrame(row) for row in verified['frames']]
        if not frames:
            raise ValueError('This incident contains no recorded observations.')
        self._incident = verified
        self.imported, self._live = True, False
        self._frames = frames
        self._imported_frames = frames
        selected = verified.get('selected_id')
        self.selected_frame_id = selected if any(frame.id == selected for frame in self._frames) else self._frames[-1].id
        self._pinned = next(frame for frame in self._frames if frame.id == self.selected_frame_id)
        self._rendered = None
        self.refresh()

    def _frame(self, frame_id):
        return next((item for item in self._frames if item.id == frame_id), None)

    def _render_selection(self):
        frame = self._frame(self.selected_frame_id) or self._pinned
        self.save_button.setEnabled(frame is not None and self._frame(frame.id) is not None)
        self.export_button.setEnabled(self.save_button.isEnabled())
        if frame is None:
            self.selected_data = None
            self.process_model.set_rows([])
            self.contributor_model.set_rows([])
            self._rendered = None
            self._update_metric_reading(None)
            return
        self.timeline.selected_at = frame.sampled_at
        self.timeline.update()
        retained = self._frame(frame.id) is not None
        self.timestamp.setText(f'{stamp(frame.recorded_at_utc)} · {frame.stream} · {frame.status.upper()} · sample {sample_label(frame.id)}'
                               + ('' if retained else ' · outside rolling retention; pinned view only'))
        self.timestamp.setToolTip('Complete sample identity: ' + frame.id)
        self._update_metric_reading(frame)
        context = max((item for item in self._frames if item.stream == 'process' and item.sampled_at <= frame.sampled_at),
                      key=lambda item: item.sampled_at, default=None)
        signature = (frame.id, retained, self.imported, context.id if context is not None else None,
                     0 if self.imported else getattr(self.buffer, 'evicted_frames', 0))
        if signature == self._rendered:
            return
        self._rendered = signature
        self.selected_data = frame.decode()
        if self.imported:
            from foundry_monitor.replay import analyze_frames
            analysis = analyze_frames(self._incident['frames'], frame.id)
        elif retained:
            analysis = self.buffer.analyze(frame.id)
        else:
            analysis = {'contributors': [], 'limitations': ['Selected sample has expired from rolling retention. Return to live or select retained evidence.']}
        contributors = analysis.get('contributors', [])
        self.contributor_model.set_rows(contributors)
        process = frame if frame.stream == 'process' else self._frame(analysis.get('context_frame_id'))
        process_data = process.decode() if process is not None and process.stream == 'process' else None
        rows = (process_data or {}).get('data', {}).get('rows', [])
        self.process_model.set_rows(rows)
        limits = [str(value) for value in analysis.get('limitations', [])]
        text = f'{len(rows):,} recorded processes'
        if process_data:
            text += f' · process sample {sample_label(process.id)} at {stamp(process.recorded_at_utc)}'
        else:
            text += ' · no usable process context at this timestamp'
        age = analysis.get('context_age_seconds')
        if finite(age):
            text += f' · cross-stream time difference {abs(age):.3f}s'
        if process_data and not process_data.get('complete', True):
            text += ' · PARTIAL inventory'
        self.coverage.setText(text)
        self.coverage.setToolTip('Process evidence: ' + (process.id if process_data else 'unavailable'))
        self.evidence_limits.setPlainText('\n\n'.join(limits))
        self.detail.setPlainText(self._observation_detail(frame))
        if self.evidence_tabs.currentWidget() is self.diff_panel:
            self.refresh_state_diff()

    def _observation_detail(self, frame):
        lines = ['Recorded observation · ' + frame.id, stamp(frame.recorded_at_utc),
                 'Select a recorded process or contributor for captured values. Correlation is not proof of causation.']
        events = self.selected_data.get('events', [])
        for event in events[:8]:
            prior = event.get('previous_frame_id')
            if prior and self._frame(prior) is None:
                lines.append(f'Lifecycle evidence boundary: supporting sample {prior} is no longer retained; '
                             'this transition is excluded from incident export.')
                continue
            kind = str(event.get('kind', '')).replace('_', ' ')
            detail = f'{kind}: {event.get("name", "collection")} '
            if event.get('pid') is not None:
                detail += f'[PID {event["pid"]}] '
            if event.get('metric'):
                detail += str(event['metric']) + ' '
            if prior:
                detail += f'· compared with {prior}'
            lines.append(detail.strip())
        if len(events) > 8:
            lines.append(f'{len(events)-8:,} further observations in this captured frame. '
                         'Export retains lifecycle transitions only when both supporting samples remain.')
        return '\n'.join(lines)

    def _update_events(self):
        events = []
        retained_ids = {frame.id for frame in self._frames}
        for frame in self._frames:
            summary = frame.summary or {}
            description = None
            if frame.status in ('partial', 'error', 'unavailable', 'gap'):
                description = f'{frame.stream.title()} observation {frame.status}; inspect coverage'
            elif frame.stream == 'system':
                cpu, ram = summary.get('cpu_percent'), summary.get('ram_percent')
                if finite(cpu) and cpu >= 85:
                    description = f'CPU {cpu:.1f}% measured'
                elif finite(ram) and ram >= 90:
                    description = f'Memory {ram:.1f}% measured'
            if description:
                events.append({'when': stamp(frame.recorded_at_utc), 'description': description, 'frame_id': frame.id})
            counts = dict(summary.get('event_counts', {}))
            references = summary.get('lifecycle_references', {})
            unsupported = 0
            for kind in ('first_observed', 'no_longer_observed'):
                supported = sum(value.get(kind, 0) for previous_id, value in references.items()
                                if previous_id in retained_ids)
                unsupported += max(0, counts.get(kind, 0)-supported)
                counts[kind] = supported
            if unsupported:
                events.append({'when': stamp(frame.recorded_at_utc), 'description':
                               'Lifecycle evidence boundary · predecessor no longer retained', 'frame_id': frame.id})
            for kind, title in (('first_observed', 'processes first observed'),
                                ('no_longer_observed', 'processes no longer observed'),
                                ('counter_reset', 'counter resets'), ('collection_gap', 'collection gaps')):
                if counts.get(kind):
                    events.append({'when': stamp(frame.recorded_at_utc), 'description': f'{counts[kind]} {title}', 'frame_id': frame.id})
        self.events_model.set_rows(list(reversed(events[-160:])))

    def _process_detail(self, index):
        if index.isValid() and 0 <= index.row() < len(self.process_model.rows):
            row = self.process_model.rows[index.row()]
            self.detail.setPlainText('RECORDED PROCESS · read-only evidence\n' + self.coverage.text() + '\n'
                                     + self.coverage.toolTip() + '\n' + json.dumps(row, indent=2, ensure_ascii=False))

    def _contributor_detail(self, index):
        if index.isValid() and 0 <= index.row() < len(self.contributor_model.rows):
            self.detail.setPlainText('MEASURED CONTRIBUTOR · correlation is not causation\n'
                                     + json.dumps(self.contributor_model.rows[index.row()], indent=2, ensure_ascii=False))

    def incident_payload(self):
        if self.imported:
            return dict(self._incident, selected_id=self.selected_frame_id)
        frame = self._frame(self.selected_frame_id)
        if frame is None:
            raise ValueError('Select a retained observation before saving an incident.')
        seconds = self.range.currentData()
        return self.buffer.incident(start_at=frame.sampled_at-seconds if seconds is not None else None,
                                    end_at=frame.sampled_at, selected_id=frame.id)

    def _emit_incident(self, signal):
        try:
            if self.imported:
                signal.emit(dict(self._incident, selected_id=self.selected_frame_id))
                return
            frame = self._frame(self.selected_frame_id)
            if frame is None:
                raise ValueError('Select a retained observation before saving an incident.')
            seconds = self.range.currentData()
            signal.emit(self.buffer.capture(start_at=frame.sampled_at-seconds if seconds is not None else None,
                                            end_at=frame.sampled_at, selected_id=frame.id))
        except (ValueError, KeyError) as error:
            self.detail.setPlainText('Incident unavailable: ' + str(error))

    def _sync_diff_baselines(self):
        """Populate baseline selector from frame metadata without decoding payloads."""
        current = self.diff_baseline.currentData()
        items = [('Previous comparable frame', None)]
        for frame in self._frames:
            label_text = f'{stamp(frame.recorded_at_utc)} [{frame.stream}] {sample_label(frame.id)}'
            if frame.status != 'ok':
                label_text += f' ({frame.status})'
            items.append((label_text, frame.id))
        self.diff_baseline.blockSignals(True)
        self.diff_baseline.clear()
        for text, frame_id in items:
            self.diff_baseline.addItem(text, frame_id)
        idx = self.diff_baseline.findData(current)
        self.diff_baseline.setCurrentIndex(idx if idx >= 0 else 0)
        self.diff_baseline.blockSignals(False)

    @staticmethod
    def _signed_delta(value, quality, unit=''):
        if quality != 'ok' or not finite(value):
            return '— (' + str(quality or 'unavailable') + ')'
        sign = '+' if value > 0 else ''
        if unit == '%':
            return f'{sign}{value:.2f}%'
        if unit == 'B':
            prefix = '-' if value < 0 else '+' if value > 0 else ''
            return prefix + amount(abs(value), 'B')
        if unit == 'B/s':
            prefix = '-' if value < 0 else '+' if value > 0 else ''
            return prefix + amount(abs(value), 'B/s')
        return f'{sign}{value:,.2f}'

    def refresh_state_diff(self, *, baseline_id=None):
        """Compare selected observation (B) against baseline (A) without guessing across gaps."""
        if baseline_id is not None:
            idx = self.diff_baseline.findData(baseline_id)
            if idx >= 0:
                self.diff_baseline.blockSignals(True)
                self.diff_baseline.setCurrentIndex(idx)
                self.diff_baseline.blockSignals(False)

        frame_b = self._frame(self.selected_frame_id) or self._pinned
        if frame_b is None:
            self.diff_model.set_rows([])
            self.diff_status.setText('No retained observations to diff.')
            set_tone(self.diff_status, 'unavailable')
            self.diff_summary.clear()
            return None

        proc_frames = [f for f in self._frames if f.stream == 'process']
        sys_frames = [f for f in self._frames if f.stream == 'system']
        base_choice = baseline_id if baseline_id is not None else self.diff_baseline.currentData()
        chosen_base = self._frame(base_choice) if base_choice else None

        proc_b = (frame_b if frame_b.stream == 'process' else
                  max((f for f in proc_frames if f.sampled_at <= frame_b.sampled_at),
                      key=lambda f: f.sampled_at, default=None))
        proc_a = None
        if chosen_base is not None and chosen_base is not proc_b:
            if chosen_base.stream == 'process':
                proc_a = chosen_base
            elif proc_frames:
                proc_a = min(proc_frames, key=lambda f: abs(f.sampled_at - chosen_base.sampled_at))
                if proc_a is proc_b:
                    proc_a = None
        elif proc_b is not None and proc_b in proc_frames:
            pos = proc_frames.index(proc_b)
            if pos > 0:
                proc_a = proc_frames[pos - 1]

        sys_b = (frame_b if frame_b.stream == 'system' else
                 max((f for f in sys_frames if f.sampled_at <= frame_b.sampled_at),
                     key=lambda f: f.sampled_at, default=None))
        sys_a = None
        if chosen_base is not None and chosen_base is not sys_b:
            if chosen_base.stream == 'system':
                sys_a = chosen_base
            elif sys_frames:
                sys_a = min(sys_frames, key=lambda f: abs(f.sampled_at - chosen_base.sampled_at))
                if sys_a is sys_b:
                    sys_a = None
        elif sys_b is not None and sys_b in sys_frames:
            pos = sys_frames.index(sys_b)
            if pos > 0:
                sys_a = sys_frames[pos - 1]

        if proc_a is None or proc_b is None:
            self.diff_model.set_rows([])
            self.diff_status.setText('Need at least two retained process frames to diff.')
            set_tone(self.diff_status, 'unavailable')
            lines = ['State Diff requires a preceding or selected baseline process observation.']
            if sys_a is not None and sys_b is not None:
                sdiff = diff_system_frames(sys_a.decode(), sys_b.decode())
                lines.append(self._format_system_diff(sys_a, sys_b, sdiff))
            self.diff_summary.setPlainText('\n'.join(lines))
            return None

        pdiff = diff_process_frames(proc_a.decode(), proc_b.decode())
        sdiff = diff_system_frames(sys_a.decode(), sys_b.decode()) if (sys_a is not None and sys_b is not None) else None
        pdiff['system'] = sdiff

        if not pdiff['comparable']:
            self.diff_model.set_rows([])
            self.diff_status.setText(
                f"DIFF BLOCKED ({sample_label(proc_a.id)} → {sample_label(proc_b.id)}): gap or unavailable snapshot"
            )
            set_tone(self.diff_status, 'warning')
            self.diff_summary.setPlainText('\n'.join(pdiff['limitations']))
            return pdiff

        rows = []
        for item in pdiff['pid_reused']:
            rows.append({
                'change': '! PID REUSED',
                'name': f"{item['previous_name']} → {item['new_name']}",
                'pid': item['pid'],
                'cpu_delta': '— (reused)',
                'rss_delta': '— (reused)',
                'io_delta': '— (reused)',
                'note': f"{item['previous_identity']} ≠ {item['new_identity']}",
            })
        for item in pdiff['spawned']:
            rows.append({
                'change': '+ Spawned',
                'name': item['name'],
                'pid': item['pid'],
                'cpu_delta': amount(item.get('cpu_percent'), '%') if finite(item.get('cpu_percent')) else '—',
                'rss_delta': amount(item.get('rss'), 'B') if finite(item.get('rss')) else '—',
                'io_delta': '—',
                'note': f"New generation {item['identity']}",
            })
        for item in pdiff['exited']:
            rows.append({
                'change': '- Exited',
                'name': item['name'],
                'pid': item['pid'],
                'cpu_delta': '—',
                'rss_delta': '—',
                'io_delta': '—',
                'note': f"Exited (was {item['identity']})",
            })
        for item in pdiff['changed'][:120]:
            deltas, qual = item['deltas'], item['quality']
            io_ok = qual['read_bps'] == 'ok' and qual['write_bps'] == 'ok'
            io_val = ((deltas['read_bps'] or 0) + (deltas['write_bps'] or 0)) if io_ok else None
            io_q = 'ok' if io_ok else (qual['read_bps'] if qual['read_bps'] != 'ok' else qual['write_bps'])
            bad_q = [f"{k}:{v}" for k, v in qual.items() if v != 'ok']
            rows.append({
                'change': 'Δ Changed',
                'name': item['name'],
                'pid': item['pid'],
                'cpu_delta': self._signed_delta(deltas['cpu_percent'], qual['cpu_percent'], '%'),
                'rss_delta': self._signed_delta(deltas['rss'], qual['rss'], 'B'),
                'io_delta': self._signed_delta(io_val, io_q, 'B/s'),
                'note': ', '.join(bad_q) if bad_q else item['identity'],
            })

        self.diff_model.set_rows(rows)
        status_text = (
            f"DIFF {sample_label(proc_a.id)} → {sample_label(proc_b.id)} "
            f"({pdiff['elapsed_seconds']:.2f}s) · +{len(pdiff['spawned'])} / "
            f"-{len(pdiff['exited'])} / !{len(pdiff['pid_reused'])} / Δ{len(pdiff['changed'])}"
        )
        self.diff_status.setText(status_text)
        set_tone(self.diff_status, 'warning' if pdiff['limitations'] or pdiff['pid_reused'] else 'active')

        summary_lines = [status_text + f" · {pdiff['unchanged_count']:,} unchanged"]
        if sdiff is not None and sys_a is not None and sys_b is not None:
            summary_lines.append(self._format_system_diff(sys_a, sys_b, sdiff))
        summary_lines.extend(pdiff['limitations'])
        self.diff_summary.setPlainText('\n'.join(summary_lines))
        return pdiff

    def _format_system_diff(self, sys_a, sys_b, sdiff):
        if not sdiff or not sdiff.get('comparable'):
            return f"System diff unavailable ({sample_label(sys_a.id)} → {sample_label(sys_b.id)})."
        m = sdiff['metrics']
        parts = []
        for field, title, unit in (('cpu_percent', 'CPU', '%'), ('ram_percent', 'RAM', '%'),
                                   ('disk_read_bps', 'DiskR', 'B/s'), ('disk_write_bps', 'DiskW', 'B/s'),
                                   ('gpu_percent', 'GPU', '%')):
            entry = m.get(field, {})
            parts.append(f"{title} {self._signed_delta(entry.get('delta'), entry.get('quality'), unit)}")
        return f"System ({sample_label(sys_a.id)} → {sample_label(sys_b.id)}): " + ' · '.join(parts)

    def focus_target_in_replay(self, spec: dict | None) -> bool:
        """Locate the pinned Trace Lock generation in retained replay frames and highlight it."""
        if not spec:
            return False
        if not self.imported:
            self._frames = list(self.buffer.frames)
        if not self._frames:
            return False
        proc_frames = [f for f in self._frames if f.stream == 'process' and f.status in ('ok', 'partial')]
        if not proc_frames:
            return False

        preferred_id = spec.get('last_frame_id')
        candidates = []
        if preferred_id:
            pref = next((f for f in proc_frames if f.id == preferred_id), None)
            if pref is not None:
                candidates.append(pref)
        candidates.extend(f for f in reversed(proc_frames) if f.id != preferred_id)

        target_gen = spec.get('generation_key')
        quality = spec.get('identity_quality')
        target_pid = spec.get('pid')
        target_name = str(spec.get('name') or '').casefold()

        for frame in candidates:
            rows = (frame.decode().get('data') or {}).get('rows') or []
            for idx, row in enumerate(rows):
                if quality in ('native', 'created'):
                    if ProcessGenerationKey.from_row(row, frame.id).key == target_gen:
                        matched_idx = idx
                        break
                elif int(row.get('pid', -1)) == target_pid and str(row.get('name') or '').casefold() == target_name:
                    matched_idx = idx
                    break
            else:
                continue
            self.select_frame(frame.id)
            self.evidence_tabs.setCurrentWidget(self.processes)
            if 0 <= matched_idx < self.process_model.rowCount():
                model_index = self.process_model.index(matched_idx, 0)
                self.processes.selectRow(matched_idx)
                self.processes.scrollTo(model_index)
                self._process_detail(model_index)
                self.detail.setPlainText(
                    f"[TRACE LOCK REPLAY FOCUS] Pinned {spec.get('name')} [PID {target_pid}] "
                    f"({target_gen}) in sample {sample_label(frame.id)}\n"
                    + self.detail.toPlainText()
                )
            return True
        return False

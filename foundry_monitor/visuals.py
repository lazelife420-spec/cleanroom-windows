"""Shared semantic colors and native widget styling; no polling or animation."""
from __future__ import annotations

from functools import lru_cache
import math
import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QTreeView, QWidget


COLORS = {
    'active': '#40d9c7', 'info': '#80c8ff', 'idle': '#a5b4bd',
    'paused': '#f2c675', 'warning': '#f2c675', 'danger': '#ff694c',
    'unavailable': '#96a7b4', 'new': '#b9a2ff',
}
TINTS = {
    'active': '#143d38', 'info': '#20394d', 'idle': '#1d2830',
    'paused': '#453722', 'warning': '#453722', 'danger': '#48231d',
    'unavailable': '#23303a', 'new': '#352d49',
}


@lru_cache(maxsize=16)
def color(tone):
    """Treat cached colors as immutable; Qt copies them into native item roles."""
    return QColor(COLORS.get(tone, COLORS['unavailable']))


@lru_cache(maxsize=32)
def brush(tone, *, background=False):
    return QBrush(QColor((TINTS if background else COLORS).get(tone, COLORS['unavailable'])))


def percent_tone(value, warning=70, critical=90):
    if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return 'unavailable'
    return 'danger' if value >= critical else 'warning' if value >= warning else 'active'


def set_tone(widget, tone, *, badge=False):
    """Repolish only on a state transition, never for every telemetry sample."""
    tone = tone if tone in COLORS else 'unavailable'
    token = f'{tone}:{int(badge)}'
    if widget.property('monitorTone') == token:
        return
    widget.setProperty('monitorTone', token)
    style = f'color: {COLORS[tone]};'
    if badge:
        style += (f' background: {TINTS[tone]}; border: 1px solid {COLORS[tone]};'
                  ' border-bottom: 2px solid #060a0e; border-radius: 5px;'
                  ' padding: 3px 8px; font-weight: 700;')
    widget.setStyleSheet(style)


def style_filter_button(widget, tone='info'):
    """A tactile segmented filter, rendered by the native Qt style."""
    widget.setStyleSheet(f'''
        QToolButton {{ color: {COLORS[tone]};
            background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #18222c,stop:1 #0e141a);
            border: 1px solid #2e3d49; border-bottom: 2px solid #060b0f;
            border-radius: 5px; padding: 5px 12px; font-weight: 700; }}
        QToolButton:hover {{ background: {TINTS[tone]}; border-color: {COLORS[tone]}; color: #ffffff; }}
        QToolButton:checked {{ background: {TINTS[tone]}; border: 1px solid {COLORS[tone]};
            border-bottom: 2px solid {COLORS[tone]}; color: #ffffff; }}
        QToolButton:focus {{ border: 2px solid {COLORS[tone]}; }}
        QToolButton:disabled {{ color: #788997; border-color: #34424b; }}
    ''')


class ProcessTelemetryDelegate(QStyledItemDelegate):
    """Precision hardware telemetry overlays (micro-bars and capsule badges) for process rows."""

    def paint(self, painter: QPainter, option, index):
        col = index.column()
        row_data = index.siblingAtColumn(0).data(Qt.ItemDataRole.UserRole)
        if not isinstance(row_data, dict):
            super().paint(painter, option, index)
            return

        if col == 11:
            # Render machined capsule pill for Activity column
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            selected = bool(option.state & QStyle.StateFlag.State_Selected)
            if selected:
                painter.fillRect(option.rect, QColor('#1b3c46'))
            activity = row_data.get('activity', 'unavailable')
            tone = {'active': 'active', 'idle': 'idle', 'suspended': 'paused'}.get(activity, 'unavailable')
            if row_data.get('activity_new'):
                tone = 'new'
            fg = QColor(COLORS.get(tone, '#96a7b4'))
            bg = QColor(TINTS.get(tone, '#1d2830'))
            pill = QRectF(option.rect).adjusted(5, 3, -5, -3)
            painter.setPen(QPen(fg.darker(135), 1.0))
            painter.setBrush(bg)
            painter.drawRoundedRect(pill, 8.0, 8.0)

            dot_r = 3.2
            dot_center = QPointF(pill.left() + 10.0, pill.center().y())
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fg)
            painter.drawEllipse(dot_center, dot_r, dot_r)

            text = str(index.data(Qt.ItemDataRole.DisplayRole) or '')
            text_rect = pill.adjusted(18.0, 0, -4.0, 0)
            painter.setPen(fg.lighter(115) if selected else fg)
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(11)
            painter.setFont(font)
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
            painter.restore()
            return

        super().paint(painter, option, index)

        if col == 0 and option.rect.height() >= 14:
            painter.save()
            pid = row_data.get('pid')
            name_low = str(row_data.get('name') or '').lower()
            activity = row_data.get('activity', 'unavailable')
            if pid == os.getpid() or 'shadowstate' in name_low:
                pip_color = QColor('#40d9c7')
            elif row_data.get('activity_new'):
                pip_color = QColor('#b9a2ff')
            elif activity == 'active':
                pip_color = QColor('#40d9c7')
            elif activity == 'suspended':
                pip_color = QColor('#f2c675')
            elif (isinstance(pid, int) and pid <= 4) or str(row_data.get('username') or '').upper().endswith('SYSTEM'):
                pip_color = QColor('#5688a8')
            else:
                pip_color = QColor('#2b3d4a')
            pip_rect = QRectF(option.rect.left() + 1.5, option.rect.top() + 4.0, 2.5, max(4.0, option.rect.height() - 8.0))
            painter.fillRect(pip_rect, pip_color)
            painter.restore()

        # Overlay precision telemetry micro-bars and translucent fill on numeric telemetry columns
        if col in (2, 3, 4, 5) and option.rect.height() >= 16:
            pid = row_data.get('pid')
            ratio = 0.0
            bar_color = None
            if col == 2 and pid != 0:
                val = row_data.get('cpu_percent')
                if isinstance(val, (int, float)) and math.isfinite(val) and val > 0:
                    ratio = min(1.0, math.sqrt(min(100.0, val) / 100.0))
                    tone = 'danger' if val >= 25 else 'warning' if val >= 10 else 'active'
                    bar_color = QColor(COLORS[tone])
            elif col == 3:
                val = row_data.get('rss')
                if isinstance(val, (int, float)) and math.isfinite(val) and val > 0:
                    ratio = min(1.0, math.sqrt(min(float(2 * 1024**3), float(val)) / float(2 * 1024**3)))
                    bar_color = QColor('#4da6ff')
            elif col in (4, 5):
                field = 'read_bps' if col == 4 else 'write_bps'
                val = row_data.get(field)
                if isinstance(val, (int, float)) and math.isfinite(val) and val > 0:
                    ratio = min(1.0, math.log10(max(1.0, float(val))) / 8.0)
                    bar_color = QColor('#40d9c7' if col == 4 else '#f2c675')

            if bar_color is not None and ratio > 0.01:
                painter.save()
                cell_w = max(0, option.rect.width() - 10)
                fill_w = cell_w * ratio
                bg_tint = QColor(bar_color)
                bg_tint.setAlpha(24)
                painter.fillRect(
                    QRectF(option.rect.left() + 5, option.rect.top() + 2, fill_w, max(0, option.rect.height() - 6)),
                    bg_tint,
                )
                track = QRectF(
                    option.rect.left() + 5,
                    option.rect.bottom() - 3.5,
                    cell_w,
                    2.5,
                )
                painter.fillRect(track, QColor('#060a0e'))
                fill = QRectF(track.left(), track.top(), fill_w, track.height())
                painter.fillRect(fill, bar_color)
                if fill_w >= 2.0:
                    cap = QRectF(fill.right() - 1.5, track.top() - 0.5, 1.5, track.height() + 1.0)
                    painter.fillRect(cap, bar_color.lighter(145))
                painter.restore()


class TelemetryBarWidget(QWidget):
    """Machined hardware bar gauge with reticle ticks for forensic and memory telemetry."""

    def __init__(self, title: str, value_text: str = '—', ratio: float = 0.0, tone: str = 'active', parent=None):
        super().__init__(parent)
        self.title = title
        self.value_text = value_text
        self.ratio = max(0.0, min(1.0, float(ratio)))
        self.tone = tone if tone in COLORS else 'unavailable'
        self.setMinimumHeight(26)
        self.setMaximumHeight(34)

    def set_metric(self, value_text: str, ratio: float = 0.0, tone: str = 'active'):
        self.value_text = value_text
        self.ratio = max(0.0, min(1.0, float(ratio))) if isinstance(ratio, (int, float)) and math.isfinite(ratio) else 0.0
        self.tone = tone if tone in COLORS else 'unavailable'
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2, 1, -2, -1)
        fg = QColor(COLORS.get(self.tone, '#96a7b4'))
        top_row = QRectF(rect.left(), rect.top(), rect.width(), 14)

        font = painter.font()
        font.setPixelSize(10)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor('#8fa4b3'))
        painter.drawText(top_row, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.title)

        val_font = painter.font()
        val_font.setPixelSize(10)
        val_font.setBold(True)
        painter.setFont(val_font)
        painter.setPen(fg if self.tone in ('warning', 'danger', 'active') else QColor('#dce8f0'))
        painter.drawText(top_row, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self.value_text)

        track = QRectF(rect.left(), rect.bottom() - 7.5, rect.width(), 6.5)
        painter.setPen(QPen(QColor('#1f2f3b'), 1.0))
        painter.setBrush(QColor('#060a0e'))
        painter.drawRoundedRect(track, 3.0, 3.0)

        painter.setPen(QPen(QColor('#16242e'), 1.0))
        for step in (0.25, 0.5, 0.75):
            tx = track.left() + track.width() * step
            painter.drawLine(QPointF(tx, track.top() + 1), QPointF(tx, track.bottom() - 1))

        if self.ratio > 0.005:
            fill_w = max(3.0, track.width() * self.ratio)
            fill_rect = QRectF(track.left() + 0.5, track.top() + 0.5, min(track.width() - 1.0, fill_w), track.height() - 1.0)
            grad = QLinearGradient(fill_rect.topLeft(), fill_rect.topRight())
            grad.setColorAt(0.0, fg.darker(135))
            grad.setColorAt(1.0, fg)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawRoundedRect(fill_rect, 2.5, 2.5)
            if fill_rect.width() >= 4.0:
                cap = QRectF(fill_rect.right() - 2.0, fill_rect.top(), 2.0, fill_rect.height())
                painter.fillRect(cap, fg.lighter(145))


def style_view(view):
    """Dense, legible native cells with hardware telemetry micro-bars and crisp column headers."""
    if isinstance(view, QTreeView) and not isinstance(view.itemDelegate(), ProcessTelemetryDelegate):
        view.setItemDelegate(ProcessTelemetryDelegate(view))
    view.setStyleSheet('''
        QTreeView, QTableView, QTableWidget { background: #0b1015; alternate-background-color: #0f161d;
            color: #e6eef4; border: 1px solid #2b3b47; border-radius: 5px;
            gridline-color: #1a252e; selection-background-color: #1b3c46;
            selection-color: #ffffff; outline: 0; }
        QTreeView::item, QTableView::item, QTableWidget::item { padding: 5px 8px; border: none; border-bottom: 1px solid #131c23; }
        QTreeView::item:hover, QTableView::item:hover, QTableWidget::item:hover { background: #14242c; }
        QTreeView::item:selected, QTableView::item:selected, QTableWidget::item:selected {
            background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #1d4449,stop:1 #16333c);
            color: #ffffff; }
        QHeaderView::section {
            background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #202c36,stop:1 #141d24);
            color: #b5c6d1; padding: 7px 9px; border: none;
            border-right: 1px solid #2b3a46; border-bottom: 2px solid #40d9c7;
            font-weight: 700; font-size: 11px; }
        QHeaderView::section:hover { background: #263642; color: #ffffff; }
    ''')

"""Pixel-sized Monitor instruments with distinct identities and truthful gaps."""
from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap

import brand
from final_zero.tray_metrics import ICON_SIZES, _read_logo
from final_zero.tray_metrics import render_metric_image as _logo_render
from foundry_monitor.preferences import normalize_icon

HISTORY_LIMIT = 60
IDENTITIES = {
    'cpu': ('C', '#79e4b4'), 'ram': ('M', '#80c8ff'), 'cpu_ram': ('C', '#79e4b4'),
    'disk': ('D', '#f2c675'), 'network': ('N', '#80dfff'),
    'gpu': ('G', '#c3a7ff'), 'gpu_memory': ('V', '#f3a9df'),
}
GLYPHS = {
    'C': ('111', '100', '100', '100', '111'),
    'M': ('101', '111', '111', '101', '101'),
    'D': ('110', '101', '101', '101', '110'),
    'N': ('101', '111', '111', '111', '101'),
    'G': ('111', '100', '101', '101', '111'),
    'V': ('101', '101', '101', '101', '010'),
}


def _value(sample, field):
    value = sample.get(field) if isinstance(sample, Mapping) else getattr(sample, field, None)
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return min(100.0, value) if field.endswith('_percent') else value


def _timestamp(sample):
    raw = sample.get('sampled_at') if isinstance(sample, Mapping) else getattr(sample, 'sampled_at', None)
    if isinstance(raw, bool):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    # Normalization deliberately puts readings older than the window below 0.
    return value if math.isfinite(value) else None


def graph_segments(history, field, *, interval_ms=1000, normalized=False):
    """Elapsed-time points; normalized histories already contain gap markers."""
    history = list(history or ())[-HISTORY_LIMIT:]
    times = [_timestamp(sample) for sample in history]
    latest = times[-1] if times and times[-1] is not None else 0.0
    interval = max(.001, interval_ms / 1000)
    span = 59.0 if normalized else 59 * interval
    segments, segment = [], []
    previous_time = None
    for index, sample in enumerate(history):
        timestamp = times[index]
        if timestamp is None:
            timestamp = latest - (len(history) - index - 1) * interval
        value = _value(sample, field)
        ratio = 1 - (latest - timestamp) / span
        gap = not normalized and previous_time is not None and timestamp - previous_time > interval * 2.5
        if value is None or gap or ratio < 0:
            if segment:
                segments.append(segment)
                segment = []
        if value is not None and 0 <= ratio <= 1:
            segment.append((ratio, value))
        previous_time = timestamp
    if segment:
        segments.append(segment)
    return segments


def _glyph(painter, text, x, y, unit, color):
    for row, pixels in enumerate(GLYPHS[text]):
        for column, pixel in enumerate(pixels):
            if pixel == '1':
                painter.fillRect(QRectF(x + column*unit, y + row*unit, unit, unit), color)


def _missing(painter, rect):
    width = max(2, round(rect.width() * .55))
    painter.fillRect(QRectF(round(rect.center().x() - width/2), round(rect.center().y()), width,
                           max(1, round(rect.height()/8))), QColor('#b9c6cf'))


def _level(painter, rect, value, color, maximum, *, full=False):
    if value is None:
        _missing(painter, rect)
        return
    width = rect.width() if full else max(1, round(rect.width()/5))
    # One visible baseline means a real zero, never a missing reading.
    height = max(1, round(rect.height() * min(1, value/maximum)))
    painter.fillRect(QRectF(rect.right()-width, rect.bottom()-height, width, height), color)


@lru_cache(maxsize=128)
def _number_font(size, text, height):
    font = QFont('Segoe UI')
    font.setWeight(QFont.Weight.Bold)
    font.setPixelSize(max(7, round(min(size*.66, height))))
    while QFontMetricsF(font).horizontalAdvance(text) > size-2 and font.pixelSize() > 7:
        font.setPixelSize(font.pixelSize()-1)
    return font


def _logo(settings, history, size):
    custom = settings.get('custom_icon')
    usable = False
    if custom:
        try:
            path = Path(custom)
            details = path.stat()
            usable = not _read_logo(str(path), details.st_mtime_ns, details.st_size).isNull()
        except (OSError, ValueError):
            pass
    if not usable:
        icon_path = brand.BRAND_DIR / 'shadow-state-tray.ico'
        if not icon_path.is_file():
            icon_path = brand.BRAND_DIR / 'foundry-monitor-tray.ico'
        settings['custom_icon'] = str(icon_path)
    return _logo_render(settings, history, size)


def render_metric_image(settings, history, size, *, state='live'):
    """Render at the actual shell pixel size, retaining both paired directions."""
    identity = settings.get('instrument_mode', settings.get('mode', 'cpu_ram'))
    normalized = settings.get('timeline_normalized', False) is True
    settings = normalize_icon(settings)
    size = max(16, min(256, int(size)))
    history = list(history or ())[-HISTORY_LIMIT:]
    if settings['mode'] == 'logo':
        return _logo(settings, history, size)
    fields = {
        'cpu': ('cpu_percent',), 'ram': ('ram_percent',), 'cpu_ram': ('cpu_percent', 'ram_percent'),
        'disk': ('disk_read_bps', 'disk_write_bps'), 'network': ('net_recv_bps', 'net_sent_bps'),
        'gpu': ('gpu_percent',), 'gpu_memory': ('gpu_memory_percent',),
    }[settings['mode']]
    segments_by_field = [graph_segments(history, field, interval_ms=settings['interval_ms'], normalized=normalized)
                         for field in fields]
    latest = [_value(history[-1], field) if history else None for field in fields]
    percent = all(field.endswith('_percent') for field in fields)
    # Scaling and traces must use the same visible window, including in the
    # preferences preview before its shorter history duration has been saved.
    peak = max((value for segments in segments_by_field for segment in segments for _, value in segment), default=0)
    exponent = math.ceil(math.log2(max(1, peak)))
    maximum = 100 if percent else max(1024.0, peak if exponent > 1023 else 2.0**exponent)
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor('#101c25'))
    painter = QPainter(image)
    try:
        unit = max(1, round(size/16))
        border = max(1, round(size/32))
        painter.setPen(QPen(QColor('#718997'), border))
        painter.drawRect(border//2, border//2, size-border, size-border)
        colors = [QColor(settings['primary']), QColor(settings['secondary'])]
        glyph, glyph_color = IDENTITIES.get(identity, IDENTITIES['cpu'])
        glyph_color = QColor(glyph_color)
        label_width = 4*unit
        plot = QRectF(label_width+border, border, size-label_width-2*border, size-2*border)
        if settings['style'] == 'number':
            _glyph(painter, glyph, border, border, unit, glyph_color)
            number_rect = QRectF(border, max(6*unit, size*.32), size-2*border, size-max(6*unit, size*.32)-border)
            if latest[0] is None:
                _missing(painter, number_rect)
            else:
                text = str(round(latest[0]))
                painter.setFont(_number_font(size, text, round(number_rect.height())))
                painter.setPen(colors[0])
                painter.drawText(number_rect.adjusted(0, -unit, 0, unit), Qt.AlignmentFlag.AlignCenter, text)
        else:
            for index, segments in enumerate(segments_by_field):
                usable = plot.height() - (len(fields)-1)*unit
                offset = round(index*usable/len(fields))
                lane_height = round((index+1)*usable/len(fields))-offset
                lane = QRectF(plot.left(), plot.top() + offset + index*unit, plot.width(), lane_height)
                painter.fillRect(lane, QColor('#172c38'))
                if settings['style'] == 'bars':
                    _level(painter, lane, latest[index], colors[index], maximum, full=True)
                else:
                    painter.save()
                    painter.setClipRect(lane)
                    for segment in segments:
                        points = [QPointF(lane.left()+ratio*(lane.width()-1),
                                          lane.bottom()-1-min(1, value/maximum)*(lane.height()-1)) for ratio, value in segment]
                        path = QPainterPath(points[0])
                        for point in points[1:]:
                            path.lineTo(point)
                        fill = QPainterPath(path)
                        fill.lineTo(points[-1].x(), lane.bottom())
                        fill.lineTo(points[0].x(), lane.bottom())
                        fill.closeSubpath()
                        shaded = QColor(colors[index])
                        shaded.setAlpha(130)
                        painter.fillPath(fill, shaded)
                        painter.setPen(QPen(colors[index], max(1, size/20), Qt.PenStyle.SolidLine,
                                            Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin))
                        if len(points) == 1:
                            painter.drawPoint(points[0])
                        else:
                            painter.drawPath(path)
                    painter.restore()
                    _level(painter, lane, latest[index], colors[index], maximum)
            if identity == 'cpu_ram':
                for index, letter in enumerate(('C', 'M')):
                    y = border + index*(plot.height()+unit)/2
                    _glyph(painter, letter, border, round(y), unit, colors[index])
            else:
                _glyph(painter, glyph, border, (size-5*unit)//2, unit, glyph_color)
        if state in ('paused', 'stale'):
            # Centered opaque state plate makes retained data unambiguously old.
            width, height = 7*unit, 7*unit
            left, top = (size-width)//2, (size-height)//2
            painter.fillRect(QRectF(left, top, width, height), QColor('#101c25'))
            ink = QColor('#f2c675' if state == 'paused' else '#ffad91')
            if state == 'paused':
                for x in (left+unit, left+4*unit):
                    painter.fillRect(QRectF(x, top+unit, 2*unit, 5*unit), ink)
            else:
                painter.fillRect(QRectF(left+3*unit, top, unit, 4*unit), ink)
                painter.fillRect(QRectF(left+3*unit, top+5*unit, unit, unit), ink)
    finally:
        painter.end()
    return image


def metric_icon(settings, history, *, state='live'):
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(QPixmap.fromImage(render_metric_image(settings, history, size, state=state)))
    return icon

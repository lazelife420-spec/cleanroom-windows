"""Native, small-size system meters for the Windows notification area.

Only paint work happens here. Sampling belongs to ``telemetry`` and the caller
owns a bounded history. Graphs use sample timestamps, not repaint frequency.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QIcon, QImage, QImageReader, QPainter,
    QPainterPath, QPen, QPixmap,
)

import brand

HISTORY_LIMIT = 60
ICON_SIZES = (16, 20, 24, 32, 48, 64)
DEFAULT_TRAY_SETTINGS = {
    'mode': 'cpu_ram', 'style': 'graph', 'interval_ms': 1000,
    'primary': '#70e3b2', 'secondary': '#79c6ff',
}
_MODES = frozenset(('logo', 'cpu', 'ram', 'cpu_ram', 'disk', 'network'))
_STYLES = frozenset(('graph', 'bars', 'number'))
_IMAGE_TYPES = frozenset(('.png', '.ico', '.jpg', '.jpeg', '.bmp', '.webp'))


def normalize_tray_settings(raw=None):
    """Validate persisted preferences without opening files or trusting YAML types."""
    raw = raw if isinstance(raw, Mapping) else {}
    settings = dict(DEFAULT_TRAY_SETTINGS)
    for key, allowed in (('mode', _MODES), ('style', _STYLES)):
        value = raw.get(key)
        if isinstance(value, str) and value in allowed:
            settings[key] = value
    try:
        interval = raw.get('interval_ms', settings['interval_ms'])
        if isinstance(interval, bool):
            raise ValueError('Not an interval')
        bounded = max(500, min(5000, int(interval)))
        settings['interval_ms'] = min((500, 1000, 2000, 5000), key=lambda value: abs(value - bounded))
    except (ValueError, TypeError, OverflowError):
        pass
    for key in ('primary', 'secondary'):
        value = raw.get(key)
        # Persist opaque RGB, never a named/global/transparent Qt color.
        if isinstance(value, str) and len(value) == 7 and value.startswith('#'):
            color = QColor(value)
            if color.isValid():
                settings[key] = color.name()
    custom = raw.get('custom_icon')
    if (isinstance(custom, str) and 0 < len(custom) <= 4096 and '\x00' not in custom
            and not custom.startswith(('\\\\', '//')) and Path(custom).is_absolute()
            and Path(custom).suffix.lower() in _IMAGE_TYPES):
        settings['custom_icon'] = custom
    if settings['style'] == 'number':
        if settings['mode'] == 'cpu_ram':
            settings['style'] = 'bars'
        elif settings['mode'] in ('disk', 'network'):
            settings['style'] = 'graph'
    return settings


def _attribute(sample, name):
    return sample.get(name) if isinstance(sample, Mapping) else getattr(sample, name, None)


def _number(value, *, percent=False):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(result) or result < 0:
        return None
    return min(100.0, result) if percent else result


def _series(mode):
    return {
        'cpu': ('cpu_percent',), 'ram': ('ram_percent',),
        'cpu_ram': ('cpu_percent', 'ram_percent'),
        'disk': ('disk_read_bps', 'disk_write_bps'),
        'network': ('net_recv_bps', 'net_sent_bps'),
    }.get(mode, ())


def _values(history, field):
    return [_number(_attribute(s, field), percent=field.endswith('_percent')) for s in history]


def _scale(mode, series):
    if mode in ('cpu', 'ram', 'cpu_ram'):
        return 100.0
    peak = max((v for values in series for v in values if v is not None), default=0.0)
    # Both directions share one scale. A quiet interval remains a real zero.
    return max(1024.0, 2.0 ** math.ceil(math.log2(max(1.0, peak))))


@lru_cache(maxsize=8)
def _read_logo(path, stamp, byte_size):
    """Cache only bounded, local raster artwork; no SVG or external resources."""
    if byte_size > 16 * 1024 * 1024:
        return QImage()
    reader = QImageReader(path)
    if Path(path).suffix.lower() == '.ico':
        # ICO containers may place a 16 px frame first. Select the largest
        # bounded source frame so high-DPI icons do not magnify that first one.
        frames = min(64, max(1, reader.imageCount()))
        best, area = 0, 0
        for index in range(frames):
            reader.jumpToImage(index)
            dimensions = reader.size()
            if not dimensions.isValid() or dimensions.width() > 4096 or dimensions.height() > 4096:
                return QImage()
            if dimensions.width() * dimensions.height() > area:
                best, area = index, dimensions.width() * dimensions.height()
        reader = QImageReader(path)
        reader.jumpToImage(best)
    dimensions = reader.size()
    if (not dimensions.isValid() or dimensions.width() > 4096
            or dimensions.height() > 4096):
        return QImage()
    reader.setAutoTransform(True)
    if dimensions.width() > 256 or dimensions.height() > 256:
        reader.setScaledSize(dimensions.scaled(QSize(256, 256), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    # Some raster plugins ignore scaled decoding. Bound the cached output as
    # well, so repeated artwork changes cannot retain full-resolution photos.
    if image.width() > 256 or image.height() > 256:
        image = image.scaled(256, 256, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    return image


def _logo(settings):
    for candidate in (settings.get('custom_icon'), str(brand.ICON_TRAY_ICO_PATH)):
        if not candidate:
            continue
        try:
            path = Path(candidate)
            stat = path.stat()
            result = _read_logo(str(path), stat.st_mtime_ns, stat.st_size)
            if not result.isNull():
                return result
        except (OSError, ValueError):
            continue
    return QImage()


def _dash(painter, rect, color, *, width=None):
    painter.setPen(QPen(color, max(1.0, rect.height() / 9.0), Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap))
    half = (width or rect.width() * .25) / 2
    center = rect.center()
    painter.drawLine(QPointF(center.x() - half, center.y()),
                     QPointF(center.x() + half, center.y()))


def _bars(painter, plot, values, colors, maximum):
    gap = max(1.0, plot.width() / 8)
    width = (plot.width() - (len(values) - 1) * gap) / len(values)
    for i, value in enumerate(values):
        well = QRectF(plot.left() + i * (width + gap), plot.top(), width, plot.height())
        painter.fillRect(well, QColor('#263743'))
        if value is None:
            _dash(painter, well, QColor('#a5b3bd'), width=well.width() * .55)
            continue
        height = well.height() * min(1.0, value / maximum)
        if height > 0:
            fill = QRectF(well.left(), well.bottom() - height, width, height)
            painter.fillRect(fill, colors[i])
            painter.fillRect(QRectF(fill.left(), fill.top(), width, min(1.0, height)),
                             colors[i].lighter(130))
        # A thin colored baseline distinguishes a valid 0% from a missing reading.
        painter.fillRect(QRectF(well.left(), well.bottom() - .65, width, .65), colors[i])


def _graph(painter, plot, history, series, colors, maximum, interval_ms):
    painter.setPen(QPen(QColor(189, 213, 224, 30), max(.5, plot.width() / 40)))
    painter.drawLine(QPointF(plot.left(), plot.center().y()),
                     QPointF(plot.right(), plot.center().y()))
    painter.drawLine(QPointF(plot.left(), plot.bottom()), plot.bottomRight())
    times = [_number(_attribute(sample, 'sampled_at')) for sample in history]
    latest = times[-1] if times and times[-1] is not None else 0.0
    span = (HISTORY_LIMIT - 1) * interval_ms / 1000
    for index, values in enumerate(series):
        segments = []
        segment = []
        previous_time = None
        for position, value in enumerate(values):
            timestamp = times[position]
            if timestamp is None:
                timestamp = latest - (len(values) - position - 1) * interval_ms / 1000
            ratio = 1.0 - (latest - timestamp) / span
            gap = previous_time is not None and timestamp - previous_time > interval_ms * .0025
            if value is None or gap or ratio < 0:
                if segment:
                    segments.append(segment)
                    segment = []
            if value is not None and 0 <= ratio <= 1:
                segment.append(QPointF(plot.left() + ratio * plot.width(),
                                       plot.bottom() - min(1.0, value / maximum) * plot.height()))
            previous_time = timestamp
        if segment:
            segments.append(segment)
        color = colors[index]
        painter.setPen(QPen(color, max(1.0, plot.width() / 18), Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for points in segments:
            if len(points) == 1:
                painter.drawPoint(points[0])
                continue
            path = QPainterPath(points[0])
            for point in points[1:]:
                path.lineTo(point)
            fill = QPainterPath(path)
            fill.lineTo(points[-1].x(), plot.bottom())
            fill.lineTo(points[0].x(), plot.bottom())
            fill.closeSubpath()
            shaded = QColor(color)
            shaded.setAlpha(42)
            painter.fillPath(fill, shaded)
            painter.drawPath(path)
        if not values or values[-1] is None:
            missing = QRectF(plot.left() + index * plot.width() / len(series), plot.top(),
                             plot.width() / len(series), plot.height())
            _dash(painter, missing, QColor('#a5b3bd'))


def _numeric(painter, plot, value, color):
    if value is None:
        _dash(painter, plot, QColor('#a5b3bd'))
        return
    text = str(round(value))
    font = QFont('Segoe UI')
    font.setWeight(QFont.Weight.Bold)
    # Explicit pixel sizes remain readable at the actual notification-area size.
    font.setPixelSize(max(8, round(plot.height() + 2)))
    while QFontMetricsF(font).horizontalAdvance(text) > plot.width() and font.pixelSize() > 7:
        font.setPixelSize(font.pixelSize() - 1)
    painter.setFont(font)
    painter.setPen(color)
    painter.drawText(plot.adjusted(-.5, -2, .5, 1), Qt.AlignmentFlag.AlignCenter, text)


def render_metric_image(settings, history, size):
    """Render a crisp native-size RGBA icon; missing readings are explicit dashes."""
    settings = normalize_tray_settings(settings)
    size = max(16, min(256, int(size)))
    history = list(history or ())[-HISTORY_LIMIT:]
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if settings['mode'] == 'logo':
        logo = _logo(settings)
        if not logo.isNull():
            fitted = logo.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            painter.drawImage((size - fitted.width()) // 2, (size - fitted.height()) // 2, fitted)
        painter.end()
        return image
    unit = size / 16.0
    panel = QRectF(.5 * unit, .5 * unit, size - unit, size - unit)
    painter.setBrush(QColor(14, 24, 32, 246))
    painter.setPen(QPen(QColor('#71818d'), max(.75, .65 * unit)))
    painter.drawRoundedRect(panel, 2 * unit, 2 * unit)
    colors = [QColor(settings['primary']), QColor(settings['secondary'])]
    series = [_values(history, field) for field in _series(settings['mode'])]
    maximum = _scale(settings['mode'], series)
    plot = QRectF(2 * unit, 4 * unit, size - 4 * unit, size - 6 * unit)
    # Small color tabs are a consistent legend: first metric left, second right.
    for index, values in enumerate(series):
        color = colors[index] if values and values[-1] is not None else QColor('#82919d')
        x = 2 * unit if index == 0 else size - 6 * unit
        painter.fillRect(QRectF(x, 2 * unit, 4 * unit, unit), color)
    latest_values = [values[-1] if values else None for values in series]
    painter.save()
    painter.setClipRect(plot.adjusted(-.5 * unit, -.5 * unit, .5 * unit, .5 * unit))
    if settings['style'] == 'bars':
        _bars(painter, plot, latest_values, colors, maximum)
    elif settings['style'] == 'number':
        _numeric(painter, plot, latest_values[0], colors[0])
    else:
        _graph(painter, plot, history, series, colors, maximum, settings['interval_ms'])
    painter.restore()
    painter.end()
    return image


def metric_icon(settings, history):
    """Supply actual native frames so Windows can choose the appropriate DPI."""
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(QPixmap.fromImage(render_metric_image(settings, history, size)))
    return icon


def _rate(value):
    value = _number(value)
    if value is None:
        return '—'
    for suffix in ('B/s', 'KiB/s', 'MiB/s', 'GiB/s', 'TiB/s'):
        if value < 1024 or suffix == 'TiB/s':
            return f'{value:.0f}{suffix}' if value >= 10 or suffix == 'B/s' else f'{value:.1f}{suffix}'
        value /= 1024


def metric_tooltip(snapshot):
    """Compact enough for the Windows notification area's 127-character tip."""
    if snapshot is None:
        return 'Final Zero\nReading CPU, RAM, disk and network…'
    cpu = _number(_attribute(snapshot, 'cpu_percent'), percent=True)
    ram = _number(_attribute(snapshot, 'ram_percent'), percent=True)
    cpu_text = '—' if cpu is None else f'{cpu:.0f}%'
    ram_text = '—' if ram is None else f'{ram:.0f}%'
    used = _number(_attribute(snapshot, 'ram_used'))
    total = _number(_attribute(snapshot, 'ram_total'))
    memory = f' ({used / 2**30:.1f}/{total / 2**30:.1f}GiB)' if used is not None and total else ''
    lines = ['Final Zero', f'CPU {cpu_text} · RAM {ram_text}{memory}',
             f'Disk R {_rate(_attribute(snapshot, "disk_read_bps"))} W {_rate(_attribute(snapshot, "disk_write_bps"))}',
             f'Net ↓ {_rate(_attribute(snapshot, "net_recv_bps"))} ↑ {_rate(_attribute(snapshot, "net_sent_bps"))}']
    if _attribute(snapshot, 'error'):
        lines.append('Some readings unavailable')
    text = '\n'.join(lines)
    if len(text) > 127:
        lines[1] = f'CPU {cpu_text} · RAM {ram_text}'
        text = '\n'.join(lines)
    return text[:127]

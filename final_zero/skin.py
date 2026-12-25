"""Cached Blender-rendered parts, composed at native Qt logical sizes."""
from collections import OrderedDict
from functools import lru_cache
import threading

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap

import brand


MATERIAL_DIR = brand.BRAND_DIR.parent / 'materials'
TEXTURES = {'alloy': 'titanium', 'coated': 'graphite', 'instrument': 'glass'}
_NINE_SLICE_CACHE: OrderedDict[tuple, QPixmap] = OrderedDict()
_NINE_SLICE_CACHE_LIMIT = 256


@lru_cache(maxsize=32)
def part(name):
    return QPixmap(str(MATERIAL_DIR / f'{name}.png'))


@lru_cache(maxsize=12)
def texture(name):
    image = QPixmap(part(TEXTURES.get(name, name)))
    if not image.isNull():
        image.setDevicePixelRatio(2.0)
    return image


def _draw_nine_slice(painter, rect, image, source_inset, inset):
    border = min(float(inset), rect.width() / 2, rect.height() / 2)
    sx = (0, source_inset, image.width() - source_inset, image.width())
    sy = (0, source_inset, image.height() - source_inset, image.height())
    dx = (rect.left(), rect.left() + border, rect.right() - border, rect.right())
    dy = (rect.top(), rect.top() + border, rect.bottom() - border, rect.bottom())
    for y in range(3):
        for x in range(3):
            target = QRectF(dx[x], dy[y], dx[x + 1] - dx[x], dy[y + 1] - dy[y])
            source = QRectF(sx[x], sy[y], sx[x + 1] - sx[x], sy[y + 1] - sy[y])
            if target.width() > 0 and target.height() > 0:
                painter.drawPixmap(target, image, source)


def clear_nine_slice_cache():
    """Drop cached scaled nine-slice surfaces (useful in memory/test resets)."""
    _NINE_SLICE_CACHE.clear()


def nine_slice(painter, rect, image, source_inset=16, inset=10):
    """Preserve edge width and corners instead of stretching a rendered frame."""
    if image.isNull() or rect.width() <= 0 or rect.height() <= 0:
        return False
    rect = QRectF(rect)
    width, height = rect.width(), rect.height()
    transform = painter.transform()
    device = painter.device()
    dpr = float(device.devicePixelRatioF()) if device is not None else 1.0
    if (
        threading.current_thread() is threading.main_thread()
        and not transform.isScaling()
        and not transform.isRotating()
        and width.is_integer()
        and height.is_integer()
        and 1 <= width <= 2048
        and 1 <= height <= 2048
        and abs(dpr * width - round(dpr * width)) < 1e-6
        and abs(dpr * height - round(dpr * height)) < 1e-6
    ):
        key = (
            int(image.cacheKey()),
            int(width),
            int(height),
            round(dpr, 4),
            round(float(image.devicePixelRatio()), 4),
            float(source_inset),
            float(inset),
        )
        cached = _NINE_SLICE_CACHE.get(key)
        if cached is not None:
            _NINE_SLICE_CACHE.move_to_end(key)
        else:
            pw, ph = max(1, round(width * dpr)), max(1, round(height * dpr))
            cached = QPixmap(pw, ph)
            cached.fill(Qt.GlobalColor.transparent)
            cached.setDevicePixelRatio(dpr)
            surface = QPainter(cached)
            try:
                _draw_nine_slice(surface, QRectF(0, 0, width, height), image, source_inset, inset)
            finally:
                surface.end()
            _NINE_SLICE_CACHE[key] = cached
            if len(_NINE_SLICE_CACHE) > _NINE_SLICE_CACHE_LIMIT:
                _NINE_SLICE_CACHE.popitem(last=False)
        painter.drawPixmap(rect, cached, QRectF(0, 0, cached.width(), cached.height()))
        return True
    _draw_nine_slice(painter, rect, image, source_inset, inset)
    return True


def tiled_material(painter, rect, material):
    image = texture(material)
    if image.isNull():
        return False
    painter.drawTiledPixmap(QRectF(rect), image)
    return True

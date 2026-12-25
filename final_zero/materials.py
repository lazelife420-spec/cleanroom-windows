"""Native mounted surfaces composed from offline Blender material renders."""
from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout
import brand
from final_zero.skin import nine_slice, part, tiled_material


class SurfaceFrame(QFrame):
    SURFACES = {
        'graphite': ('#24282c', '#12171c', '#4d555b', '#a1acb3'),
        'glass': ('#152324', '#081517', '#3c575a', '#8bd5c1'),
        'alloy': ('#2a3540', '#18232d', '#617481', '#8d9caa'),
        'cast': ('#39342e', '#221f1b', '#7e6d58', '#b8a17e'),
        'switchboard': ('#233e4a', '#14272f', '#507b8c', '#7fbdb7'),
        'vault': ('#23343a', '#101f26', '#516b70', '#a4bba9'),
        'precision': ('#30383f', '#1c252d', '#687c89', '#d3bc7f'),
        'instrument': ('#293c40', '#14282d', '#5c7977', '#b7d4c9'),
        'paper': ('#e8e1d1', '#d3cbb8', '#b4a78b', '#817258'),
    }
    def __init__(self, material='alloy', parent=None):
        super().__init__(parent)
        self.material = material

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 9, 9)
        painter.setClipPath(clip)
        top, bottom, border, accent = self.SURFACES.get(self.material, self.SURFACES['graphite'])
        if not tiled_material(painter, self.rect(), self.material):
            gradient = QLinearGradient(0, 0, 0, self.height())
            gradient.setColorAt(0, QColor(top))
            gradient.setColorAt(.18, QColor(top).darker(107))
            gradient.setColorAt(1, QColor(bottom))
            painter.fillPath(clip, QBrush(gradient))
        name = self.objectName()
        glaze = {'alloy': 110, 'titanium': 110, 'precision': 60, 'cast': 35,
                 'switchboard': 25, 'graphite': 20}.get(self.material, 0)
        if glaze:
            painter.fillPath(clip, QColor(3, 8, 11, glaze))
        # Data wells have a recessed gasket; plates and controls sit above it.
        recessed = name in ('displayWell', 'metricWell', 'detail')
        rim = part('well-rim' if recessed else 'panel-rim')
        if name not in ('chassis', 'sidebar', 'toolDeck', 'actionDeck'):
            if not nine_slice(painter, QRectF(self.rect()), rim, source_inset=18, inset=8 if recessed else 6):
                painter.setPen(QColor(border))
                painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -2, -2), 7, 7)
        if name in ('toolDeck', 'actionDeck'):
            painter.setPen(QColor(0, 0, 0, 110))
            painter.drawLine(4, self.height()-1, self.width()-4, self.height()-1)
            painter.setPen(QColor(230, 240, 245, 25))
            painter.drawLine(4, 0, self.width()-4, 0)
        if name == 'panelHeader':
            painter.fillRect(9, 20, 2, max(18, self.height()-40), QColor(accent))
        if name in ('moduleFrame', 'nameplate', 'productNameplate'):
            fastener = part('fastener')
            if not fastener.isNull():
                for x in (5, self.width()-17):
                    for y in (5, self.height()-17):
                        painter.drawPixmap(QRectF(x, y, 12, 12), fastener, QRectF(fastener.rect()))


class MakerPlaque(SurfaceFrame):
    def __init__(self, parent=None):
        super().__init__('alloy', parent)
        self.setObjectName('makerPlaque')
        self.setAccessibleName('Built by The Proof Foundry — official PF Mark G')
        self.setToolTip('The Proof Foundry · PF Mark G\nBuild it. Prove it. Ship it.')
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 3, 12, 3)
        row.setSpacing(8)
        self._mark_source = QPixmap(str(brand.BRAND_DIR / 'pf-mark-g-header.webp'))
        self._mark_ratio = None
        self._mark_icon = QLabel()
        self._mark_icon.setFixedSize(34, 34)
        self._refresh_mark()
        row.addWidget(self._mark_icon)
        text = QVBoxLayout()
        text.setSpacing(2)
        title = QLabel('THE PROOF FOUNDRY')
        title.setStyleSheet('color: #ddd3b0; font-size: 10px; font-weight: 700; letter-spacing: 1px;')
        text.addWidget(title)
        byline = QLabel('Build it. Prove it. Ship it.')
        byline.setStyleSheet('color: #9babb8; font-size: 10px;')
        text.addWidget(byline)
        row.addLayout(text)

    def _refresh_mark(self):
        ratio = self.devicePixelRatioF()
        if ratio == self._mark_ratio:
            return
        emblem = self._mark_source.scaled(
            round(34*ratio), round(34*ratio), Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        emblem.setDevicePixelRatio(ratio)
        self._mark_icon.setPixmap(emblem)
        self._mark_ratio = ratio

    def event(self, event):
        if (event.type() in (QEvent.Type.Show, QEvent.Type.DevicePixelRatioChange)
                and hasattr(self, '_mark_icon')):
            self._refresh_mark()
        return super().event(event)

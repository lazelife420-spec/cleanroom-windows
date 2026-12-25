"""Native controls whose physical surfaces follow their real interaction state."""
from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QPushButton, QSplitter, QSplitterHandle, QStyle, QStyleOptionButton, QWidget
from final_zero.skin import nine_slice, part


_GRAIN = None


def _grain():
    """One shared, deterministic texture; no per-control image generation."""
    global _GRAIN
    if _GRAIN is None:
        _GRAIN = QPixmap(96, 64)
        _GRAIN.fill(Qt.GlobalColor.transparent)
        painter = QPainter(_GRAIN)
        for y in range(1, 64, 3):
            painter.setPen(QColor(226, 237, 243, 5 if y % 2 else 3))
            painter.drawLine((y * 7) % 11, y, 95, y)
        painter.end()
    return _GRAIN


class MaterialButton(QPushButton):
    """A spring-return button, retaining QPushButton's input and accessibility.

    The face moves into its well while the native button is down. Navigation
    selectors keep their existing flat, latched appearance instead.
    """
    def __init__(self, text='', parent=None):
        super().__init__(text, parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def event(self, event):
        if event.type() in (QEvent.Type.Enter, QEvent.Type.Leave,
                            QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.update()
        return super().event(event)

    def paintEvent(self, event):
        if self.objectName() == 'nav':
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.isChecked() or self.isDown() or self.underMouse():
                nine_slice(painter, QRectF(self.rect()), part('button-graphite-pressed' if self.isChecked() else 'button-graphite-normal'), 12, 8)
                painter.fillRect(self.rect().adjusted(7, 7, -7, -7), QColor(0, 0, 0, 45))
            painter.setPen(QColor('#88e6bd' if self.isChecked() else '#344149'))
            painter.setBrush(QColor('#88e6bd' if self.isChecked() else '#172126'))
            painter.drawRoundedRect(QRectF(5, self.height()/2-7, 3, 14), 1, 1)
            if self.hasFocus():
                painter.setPen(QPen(QColor('#c2f6dd'), 1.2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-2,-2), 4, 4)
            option = QStyleOptionButton()
            self.initStyleOption(option)
            option.rect.adjust(7, 0, -3, 0)
            self.style().drawControl(QStyle.ControlElement.CE_PushButtonLabel, option, painter, self)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        enabled = self.isEnabled()
        down = enabled and (self.isDown() or self.isChecked())
        hover = enabled and self.underMouse()
        kind = self.objectName()
        if not enabled:
            top, bottom, edge, ink = '#27303a', '#1d242d', '#39434d', '#788591'
        elif kind == 'primary':
            top, bottom, edge, ink = ('#9de7c9', '#4cba98', '#a5f3d1', '#0d2b23')
        elif kind == 'danger':
            top, bottom, edge, ink = ('#593c45', '#33262f', '#81606b', '#281316')
        else:
            top, bottom, edge, ink = ('#4a5866', '#293643', '#687786', '#edf4fa')
            parent = self.parentWidget()
            while parent is not None and not parent.property('station'):
                parent = parent.parentWidget()
            station = parent.property('station') if parent is not None else ''
            if station == 'cast':
                top, bottom, edge = '#605548', '#393127', '#92806a'
            elif station == 'switchboard':
                top, bottom, edge = '#47616d', '#253e4a', '#7897a4'
            elif station == 'vault':
                top, bottom, edge = '#465b60', '#22373e', '#7c9696'

        # Fixed chassis/well remains in place as the face travels downward.
        well = QRectF(self.rect()).adjusted(0.6, 1, -0.6, -0.8)
        painter.setPen(QPen(QColor('#0a1017'), 1.2))
        painter.setBrush(QColor('#080e14'))
        painter.drawRoundedRect(well, 6, 6)
        face = well.adjusted(0.8, 0, -0.8, -2.5)
        if down:
            face.translate(0, 2)
        gradient = QLinearGradient(face.topLeft(), face.bottomLeft())
        top_color, bottom_color = QColor(top), QColor(bottom)
        if down:
            top_color, bottom_color = bottom_color.darker(115), top_color.darker(116)
        elif hover:
            top_color, bottom_color = top_color.lighter(112), bottom_color.lighter(108)
        gradient.setColorAt(0, top_color)
        gradient.setColorAt(0.16, top_color.darker(106))
        gradient.setColorAt(1, bottom_color)
        cap = part(f'button-{"mint" if kind == "primary" else "oxide" if kind == "danger" else "graphite"}-{"pressed" if down else "normal"}')
        if not cap.isNull():
            painter.save()
            painter.setOpacity(1.0 if enabled else .38)
            nine_slice(painter, QRectF(self.rect()), cap, 12, 8)
            painter.restore()
            if kind not in ('primary', 'danger'):
                painter.fillRect(face.adjusted(6, 6, -6, -4), QColor(0, 0, 0, 35))
            if hover and not down:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 14))
                painter.drawRoundedRect(face.adjusted(3, 3, -3, -3), 3, 3)
        else:
            painter.setPen(QPen(QColor(edge), 0.8))
            painter.setBrush(gradient)
            painter.drawRoundedRect(face, 5, 5)

        clip = QPainterPath()
        clip.addRoundedRect(face.adjusted(1, 1, -1, -1), 4, 4)
        painter.save()
        painter.setClipPath(clip)
        if cap.isNull():
            painter.drawTiledPixmap(face, _grain())
        # Thin upper bevel and bottom cut make the face read as a separate part.
        painter.setPen(QPen(QColor(242, 251, 255, 18 if down else 62), 0.8))
        if cap.isNull():
            painter.drawLine(face.topLeft() + QPoint(5, 1), face.topRight() + QPoint(-5, 1))
        painter.setPen(QPen(QColor(0, 0, 0, 88), 1))
        if cap.isNull():
            painter.drawLine(face.bottomLeft() + QPoint(5, -1), face.bottomRight() + QPoint(-5, -1))
        painter.restore()
        if self.hasFocus() and enabled:
            painter.setPen(QPen(QColor('#b1f2d8'), 1.3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(well.adjusted(1.5, 1.5, -1.5, -1.5), 4, 4)

        # Let Qt lay out the label, mnemonic, RTL text and icon. Geometry and
        # hit testing stay native; only the face/label translate visually.
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.rect = face.adjusted(8, 0, -8, 0).toRect()
        option.state &= ~QStyle.StateFlag.State_Sunken
        option.palette.setColor(option.palette.ColorRole.ButtonText, QColor(ink))
        self.style().drawControl(QStyle.ControlElement.CE_PushButtonLabel, option, painter, self)


class MechanicalSplitterHandle(QSplitterHandle):
    """A real draggable grip, with arrow-key resizing when it has focus."""
    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName('Resize the list and details panes')
        self.setToolTip('Drag to resize panes. Use arrow keys when focused.')
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def event(self, event):
        if event.type() in (QEvent.Type.Enter, QEvent.Type.Leave,
                            QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.update()
        return super().event(event)

    def keyPressEvent(self, event):
        horizontal = self.orientation() == Qt.Orientation.Horizontal
        keys = (Qt.Key.Key_Left, Qt.Key.Key_Right) if horizontal else (Qt.Key.Key_Up, Qt.Key.Key_Down)
        if event.key() in keys:
            delta = (24 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 8)
            if event.key() == keys[0]:
                delta = -delta
            if horizontal and self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
                delta = -delta
            splitter = self.splitter()
            index = next(i for i in range(1, splitter.count()) if splitter.handle(i) is self)
            position = self.pos().x() if horizontal else self.pos().y()
            splitter.moveSplitter(position + delta, index)
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor('#0b121a'))
        active = self.underMouse() or self.hasFocus()
        horizontal = self.orientation() == Qt.Orientation.Horizontal
        if horizontal:
            grip = QRectF(1, self.height() / 2 - 24, self.width() - 2, 48)
            gradient = QLinearGradient(grip.topLeft(), grip.topRight())
        else:
            grip = QRectF(self.width() / 2 - 24, 1, 48, self.height() - 2)
            gradient = QLinearGradient(grip.topLeft(), grip.bottomLeft())
        hardware = part('grip')
        if not hardware.isNull():
            painter.save()
            painter.translate(grip.center())
            if horizontal:
                painter.rotate(90)
            painter.drawPixmap(QRectF(-24, -3.5, 48, 7), hardware, QRectF(hardware.rect()))
            painter.restore()
            if active:
                painter.setPen(QPen(QColor('#8bd7b8'), 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(grip, 2, 2)
            return
        gradient.setColorAt(0, QColor('#263745'))
        gradient.setColorAt(0.5, QColor('#4b606a' if active else '#354650'))
        gradient.setColorAt(1, QColor('#16212b'))
        painter.setPen(QPen(QColor('#698879' if active else '#45525c'), 0.7))
        painter.setBrush(gradient)
        painter.drawRoundedRect(grip, 3, 3)
        for offset in (-2, 0, 2):
            painter.setPen(QPen(QColor('#a1c4bb' if active else '#72838d'), 0.6))
            if horizontal:
                x = grip.center().x() + offset
                painter.drawLine(int(x), int(grip.center().y() - 11), int(x), int(grip.center().y() + 11))
            else:
                y = grip.center().y() + offset
                painter.drawLine(int(grip.center().x() - 11), int(y), int(grip.center().x() + 11), int(y))


class MechanicalSplitter(QSplitter):
    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setHandleWidth(9)

    def createHandle(self):
        return MechanicalSplitterHandle(self.orientation(), self)


class StatusLamp(QWidget):
    """A static status indicator whose state is supplied by real job signals."""
    COLORS = {'ready': '#76d9b0', 'busy': '#e5b864', 'error': '#ed8288'}
    LABELS = {'ready': 'Ready', 'busy': 'Operation in progress', 'error': 'Operation needs attention'}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self._state = 'ready'
        self.set_state('ready')

    @property
    def state(self):
        return self._state

    def set_state(self, state):
        if state not in self.COLORS:
            raise ValueError('Status lamp state must be ready, busy, or error.')
        self._state = state
        self.setAccessibleName(self.LABELS[state])
        self.setToolTip(self.LABELS[state])
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ring = QLinearGradient(2, 2, 15, 15)
        ring.setColorAt(0, QColor('#7d8a91'))
        ring.setColorAt(0.45, QColor('#2c3741'))
        ring.setColorAt(1, QColor('#090f17'))
        painter.setPen(QPen(QColor('#0a0e14'), 0.8))
        painter.setBrush(ring)
        painter.drawEllipse(QRectF(2, 2, 14, 14))
        color = QColor(self.COLORS[self._state])
        lens = QRadialGradient(8, 7, 7)
        lens.setColorAt(0, color.lighter(135))
        lens.setColorAt(0.5, color)
        lens.setColorAt(1, color.darker(170))
        painter.setPen(QPen(color.darker(190), 0.8))
        painter.setBrush(lens)
        painter.drawEllipse(QRectF(5, 5, 8, 8))


class PritDial(QWidget):
    """Precision Rotary Interaction Technology — a compact functional dial.

    One ring of weighty detents: rotation steps through named positions and a
    centre press activates the current one. Deliberately small and honest —
    no composite readout, no animation loop, no sound.
    """

    positionChanged = Signal(int)
    activated = Signal(int)
    actionRequested = Signal(str)

    _ARC_SWEEP = 270.0          # detents span this arc
    _ARC_START = 225.0          # degrees, Qt convention (0 = 3 o'clock, CCW)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(112, 112)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self._positions: list[tuple[str, str]] = []
        self._index = 0
        self._drag_angle = None
        self.setAccessibleName('PRIT dial')
        self.setToolTip('PRIT Dial — Precision Rotary Interaction Technology.\n'
                        'Rotate to step through positions, press the centre to act, '
                        'right-click for actions. Arrow keys and the wheel rotate when focused.')

    def set_positions(self, positions):
        self._positions = [(key, label) for key, label in positions]
        self._index = min(self._index, max(0, len(self._positions) - 1))
        self._announce()
        self.update()

    def positions(self):
        return [key for key, _ in self._positions]

    def position(self):
        return self._index

    def set_position(self, index, *, emit=True):
        if not self._positions:
            return
        index = max(0, min(index, len(self._positions) - 1))
        if index == self._index:
            return
        self._index = index
        self._announce()
        self.update()
        if emit:
            self.positionChanged.emit(index)

    def step(self, delta):
        self.set_position(self._index + delta)

    def _announce(self):
        if self._positions:
            key, label = self._positions[self._index]
            self.setAccessibleName(
                f'PRIT dial: {label} (position {self._index + 1} of {len(self._positions)})')
            self.setAccessibleDescription(
                'Rotate with arrow keys or the wheel, press Enter to act, '
                'open the context menu for actions.')

    # --- interaction -------------------------------------------------

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Down):
            self.step(-1)
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Up):
            self.step(1)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit(self._index)
        else:
            return super().keyPressEvent(event)
        event.accept()

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.angleDelta().x()
        if delta:
            self.step(-1 if delta > 0 else 1)
            event.accept()

    def _angle(self, pos):
        return math.degrees(math.atan2(self.rect().center().y() - pos.y(),
                                       pos.x() - self.rect().center().x()))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.actionRequested.emit('menu')
            return
        centre = self.rect().center()
        radius = min(self.width(), self.height()) / 2
        dist = math.hypot(event.position().x() - centre.x(), event.position().y() - centre.y())
        if event.button() == Qt.MouseButton.LeftButton:
            if dist <= radius * 0.42:
                self.activated.emit(self._index)
            elif dist <= radius:
                self._drag_angle = self._angle(event.position())
                self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_angle is None or not self._positions:
            return
        angle = self._angle(event.position())
        moved = angle - self._drag_angle
        if moved > 180:
            moved -= 360
        elif moved < -180:
            moved += 360
        detent = self._ARC_SWEEP / max(1, len(self._positions) - 1) if len(self._positions) > 1 else 90
        if abs(moved) >= detent * 0.45:
            self.step(-1 if moved > 0 else 1)
            self._drag_angle = angle
        self.update()

    def mouseReleaseEvent(self, event):
        if self._drag_angle is not None:
            self._drag_angle = None
            self.update()
        super().mouseReleaseEvent(event)

    # --- paint --------------------------------------------------------

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height())
        outer = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        centre = outer.center()

        # Machined bezel
        bezel = QRadialGradient(centre, side / 2)
        bezel.setColorAt(0, QColor('#1b242d'))
        bezel.setColorAt(0.78, QColor('#222d38'))
        bezel.setColorAt(0.92, QColor('#3a4854'))
        bezel.setColorAt(1, QColor('#10161d'))
        painter.setPen(QPen(QColor('#070c12'), 1.4))
        painter.setBrush(bezel)
        painter.drawEllipse(outer)

        # Tick ring: one detent per position, lit up to the current one
        n = len(self._positions)
        ring_r = side / 2 - 13
        for i in range(n):
            frac = i / (n - 1) if n > 1 else 0.5
            angle = math.radians(self._ARC_START - frac * self._ARC_SWEEP)
            outer_pt = QPointF(centre.x() + ring_r * math.cos(angle),
                               centre.y() - ring_r * math.sin(angle))
            inner_pt = QPointF(centre.x() + (ring_r - 9) * math.cos(angle),
                               centre.y() - (ring_r - 9) * math.sin(angle))
            lit = i == self._index
            painter.setPen(QPen(QColor('#7cecca' if lit else '#4a5d6b'),
                                2.6 if lit else 1.4))
            painter.drawLine(inner_pt, outer_pt)

        # Pointer: a machined mark aimed at the current detent
        if n:
            frac = self._index / (n - 1) if n > 1 else 0.5
            angle = math.radians(self._ARC_START - frac * self._ARC_SWEEP)
            tip = QPointF(centre.x() + (ring_r - 14) * math.cos(angle),
                          centre.y() - (ring_r - 14) * math.sin(angle))
            painter.setPen(QPen(QColor('#e9fbf4'), 3.2, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(centre.x() + (ring_r * 0.52) * math.cos(angle),
                                     centre.y() - (ring_r * 0.52) * math.sin(angle)), tip)

        # Centre hub
        hub_r = side * 0.42 / 2
        hub = QRectF(0, 0, hub_r * 2, hub_r * 2)
        hub.moveCenter(centre)
        hub_grad = QRadialGradient(centre, hub_r)
        hub_grad.setColorAt(0, QColor('#2f3d49'))
        hub_grad.setColorAt(1, QColor('#151e26'))
        painter.setPen(QPen(QColor('#070c12'), 1.2))
        painter.setBrush(hub_grad)
        painter.drawEllipse(hub)
        if n:
            painter.setPen(QColor('#cfe6db'))
            font = painter.font()
            font.setPixelSize(max(10, int(side * 0.13)))
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(hub, Qt.AlignmentFlag.AlignCenter, str(self._index + 1))

        # Focus ring
        if self.hasFocus():
            painter.setPen(QPen(QColor('#c2f6dd'), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(outer.adjusted(2, 2, -2, -2))


class Sparkline(QWidget):
    """A bounded bar trace of recent per-day counts; no animation loop."""

    def __init__(self, parent=None, bars=30):
        super().__init__(parent)
        self._bars = bars
        self._values: list[int] = []
        self.setMinimumHeight(36)
        self.setAccessibleName('Recent activity history')
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def set_values(self, values):
        self._values = list(values)[-self._bars:]
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(2, 2, -2, -2)
        painter.setPen(QPen(QColor('#1d2c36'), 1))
        painter.setBrush(QColor('#0a141a'))
        painter.drawRoundedRect(rect, 4, 4)
        if self.hasFocus() or self.underMouse():
            painter.setPen(QPen(QColor('#3d5b54'), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 3, 3)
        if not self._values:
            painter.setPen(QColor('#5e7280'))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, 'No activity yet')
            return
        peak = max(1, max(self._values))
        gap = 2.0
        bar_w = max(1.5, (rect.width() - gap * (len(self._values) - 1)) / len(self._values))
        x = rect.left()
        base = rect.bottom() - 3
        for value in self._values:
            h = max(3.0, (rect.height() - 8) * value / peak) if value else 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor('#40d9c7' if value else '#233440'))
            painter.drawRoundedRect(QRectF(x, base - h, bar_w, h), 1.2, 1.2)
            x += bar_w + gap

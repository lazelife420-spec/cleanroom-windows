"""PRIT dial v1: detent navigation, activation, menu request and Review wiring."""
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from final_zero.controls import PritDial  # noqa: E402


@pytest.fixture(scope='module')
def qt_app():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def dial(qt_app):
    widget = PritDial()
    widget.set_positions([('a', 'All'), ('t', 'Temp'), ('i', 'Installers')])
    yield widget


def _key(key):
    return QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)


def test_rotation_steps_with_weighty_end_stops(dial):
    seen = []
    dial.positionChanged.connect(seen.append)
    dial.keyPressEvent(_key(Qt.Key.Key_Right))
    assert dial.position() == 1
    dial.keyPressEvent(_key(Qt.Key.Key_Right))
    dial.keyPressEvent(_key(Qt.Key.Key_Right))  # clamped at last detent, no wrap
    assert dial.position() == 2
    assert seen == [1, 2]
    dial.keyPressEvent(_key(Qt.Key.Key_Left))
    assert dial.position() == 1


def test_centre_activation_emits_current_position(dial):
    fired = []
    dial.activated.connect(fired.append)
    dial.set_position(2)
    dial.keyPressEvent(_key(Qt.Key.Key_Return))
    assert fired == [2]


def test_accessibility_name_reflects_position(dial):
    dial.set_position(1)
    assert 'Temp' in dial.accessibleName()
    assert '2 of 3' in dial.accessibleName()


def test_empty_positions_are_safe(dial, qt_app):
    empty = PritDial()
    empty.step(1)
    empty.keyPressEvent(_key(Qt.Key.Key_Return))
    assert empty.position() == 0

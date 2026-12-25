"""Material controls retain native input, disabled state, and pane mechanics."""
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QLabel, QPushButton, QWidget

from final_zero.controls import MaterialButton, MechanicalSplitter, StatusLamp
from final_zero.widgets import button
from tests.test_qt_desktop import qt_app as qt_fixture

qt_app = qt_fixture


def test_material_button_keeps_press_release_and_keyboard_activation(qt_app):
    control = button('Archive checked', lambda: None, kind='primary')
    assert isinstance(control, QPushButton)
    assert isinstance(control, MaterialButton)
    control.resize(180, 42)
    control.show()
    qt_app.processEvents()
    clicked = QSignalSpy(control.clicked)
    pressed = QSignalSpy(control.pressed)
    released = QSignalSpy(control.released)
    QTest.mousePress(control, Qt.MouseButton.LeftButton)
    assert control.isDown() and pressed.count() == 1 and clicked.count() == 0
    # A native grab invokes the material paint path while the face is depressed.
    assert not control.grab().isNull()
    QTest.mouseRelease(control, Qt.MouseButton.LeftButton)
    assert not control.isDown() and clicked.count() == 1 and released.count() == 1
    control.setFocus()
    QTest.keyClick(control, Qt.Key.Key_Space)
    assert clicked.count() == 2
    control.close()


def test_disabled_material_button_cannot_activate_and_native_nav_latches(qt_app):
    control = MaterialButton('Delete checked')
    control.setObjectName('danger')
    control.resize(180, 42)
    control.show()
    control.setEnabled(False)
    clicked = QSignalSpy(control.clicked)
    QTest.mouseClick(control, Qt.MouseButton.LeftButton)
    QTest.keyClick(control, Qt.Key.Key_Space)
    assert clicked.count() == 0 and not control.isDown()
    assert not control.grab().isNull()
    nav = MaterialButton('Archive / restore')
    nav.setObjectName('nav')
    nav.setCheckable(True)
    nav.show()
    QTest.mouseClick(nav, Qt.MouseButton.LeftButton)
    assert nav.isChecked()
    assert not nav.grab().isNull()
    control.close()
    nav.close()


def test_splitter_grip_resizes_real_panes_with_keyboard_and_mouse(qt_app):
    splitter = MechanicalSplitter()
    splitter.addWidget(QLabel('File list'))
    splitter.addWidget(QWidget())
    splitter.resize(700, 260)
    splitter.setSizes([450, 250])
    splitter.show()
    qt_app.processEvents()
    handle = splitter.handle(1)
    assert handle.width() == 9
    assert 'Resize' in handle.accessibleName()
    assert handle.focusPolicy() == Qt.FocusPolicy.StrongFocus
    original = splitter.sizes()[0]
    handle.setFocus()
    QTest.keyClick(handle, Qt.Key.Key_Right)
    assert splitter.sizes()[0] > original
    before_drag = splitter.sizes()[0]
    middle = handle.rect().center()
    QTest.mousePress(handle, Qt.MouseButton.LeftButton, pos=middle)
    QTest.mouseMove(handle, middle + QPoint(24, 0), delay=5)
    QTest.mouseRelease(handle, Qt.MouseButton.LeftButton, pos=middle)
    assert splitter.sizes()[0] > before_drag
    splitter.close()


def test_status_lamp_exposes_real_state_for_accessibility(qt_app):
    lamp = StatusLamp()
    assert lamp.state == 'ready' and lamp.accessibleName() == 'Ready'
    lamp.set_state('busy')
    assert lamp.state == 'busy' and lamp.toolTip() == 'Operation in progress'
    lamp.set_state('error')
    assert lamp.accessibleName() == 'Operation needs attention'
    assert not lamp.grab().isNull()

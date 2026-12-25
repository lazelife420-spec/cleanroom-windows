"""Real pane resizing persists across windows without replacing compact state."""
import json

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from final_zero.layout_state import LayoutMemory
from final_zero.service import FinalZeroService
from final_zero.window import FinalZeroWindow
from tests.test_qt_desktop import native as native_fixture, qt_app, wait_for  # noqa: F401

native = native_fixture


def memory_for(window):
    if not hasattr(window, 'layout_memory'):
        window.layout_memory = LayoutMemory(window)
    return window.layout_memory


def show_inspector(window, app):
    window.resize(1500, 850)
    page = window.programs
    window.pages.setCurrentWidget(page)
    page.model.replace([{'name': 'Example application', 'publisher': 'Example', 'version': '1.0'}])
    page.table.selectRow(0)
    app.processEvents()
    assert page.detail_scroll.isVisible()
    assert all(page.splitter.sizes())
    return page


def drag_splitter(page, app):
    handle = page.splitter.handle(1)
    before = page.splitter.sizes()
    center = handle.rect().center()
    QTest.mousePress(handle, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(handle, center + QPoint(-90, 0), delay=20)
    QTest.mouseRelease(handle, Qt.MouseButton.LeftButton, pos=center + QPoint(-90, 0))
    app.processEvents()
    sizes = page.splitter.sizes()
    assert sizes != before
    return sizes


def test_user_drag_saves_and_restores_proportions_in_new_window(native):
    window, app, _ = native
    original_config = window.service.config_path.read_bytes()
    memory = memory_for(window)
    page = show_inspector(window, app)
    saved_sizes = drag_splitter(page, app)
    wait_for(app, memory.path.exists)
    data = json.loads(memory.path.read_text(encoding='utf-8'))
    assert data['splitters']['Programs'] == saved_sizes
    assert window.service.config_path.read_bytes() == original_config
    other = FinalZeroWindow(FinalZeroService(window.service.config_path), auto_load=False, enable_tray=False)
    try:
        other_memory = memory_for(other)
        other.show()
        restored_page = show_inspector(other, app)
        other_memory.restore()
        restored = restored_page.splitter.sizes()
        assert restored[0] / sum(restored) == pytest.approx(saved_sizes[0] / sum(saved_sizes), abs=.015)
    finally:
        other.request_quit()
        other.deleteLater()
        app.processEvents()


def test_hidden_inspector_never_overwrites_saved_proportions_and_close_flushes(native):
    window, app, _ = native
    memory = memory_for(window)
    page = show_inspector(window, app)
    saved_sizes = drag_splitter(page, app)
    # Close before the debounce fires: finished must still commit the real edit.
    window.request_quit()
    app.processEvents()
    saved = memory.path.read_bytes()
    assert json.loads(saved)['splitters']['Programs'] == saved_sizes
    window.show()
    window.resize(920, 600)
    app.processEvents()
    assert not page.detail_scroll.isVisible()
    assert 0 in page.splitter.sizes()
    page.splitter.splitterMoved.emit(0, 1)
    memory.flush()
    assert memory.path.read_bytes() == saved
    window.resize(1500, 850)
    app.processEvents()
    restored = page.splitter.sizes()
    assert restored[0] / sum(restored) == pytest.approx(saved_sizes[0] / sum(saved_sizes), abs=.015)


@pytest.mark.parametrize('raw', [
    '{bad json', '[]', '{"version":true,"splitters":{"Programs":[600,300]}}',
    '{"version":1,"splitters":{"Programs":[0,300],"Startup":[true,500],"Activity":[1e99,2]}}',
])
def test_bad_layout_state_is_ignored_without_touching_settings(native, raw):
    window, app, _ = native
    path = window.service.config_path.parent / 'desktop-layout.json'
    path.write_text(raw, encoding='utf-8')
    original_config = window.service.config_path.read_bytes()
    memory = LayoutMemory(window)
    assert memory._values == {}
    show_inspector(window, app)
    memory.restore()
    assert not memory.flush()
    assert path.read_text(encoding='utf-8') == raw
    assert window.service.config_path.read_bytes() == original_config

"""Filtering retains loaded data and offers a coherent way back to it."""
import pytest

from tests.test_qt_desktop import native as native_fixture, qt_app as qt_fixture, wait_for

native = native_fixture
qt_app = qt_fixture


@pytest.mark.parametrize(('page_name', 'combo_name', 'filter_index', 'reset_data', 'row'), [
    ('programs', 'program_filter', 1, 'all', {'name': 'Small app', 'size_kb': 1, 'size': 1024}),
    ('startup', 'startup_filter', 1, '', {'name': 'Shortcut', 'kind': 'folders', 'state': 'Enabled'}),
    ('activity', 'activity_filter', 2, '', {'src': 'example.zip', 'action': 'archived'}),
    ('cleaner', 'reason_filter', 1, '', {'name': 'example.zip', 'path': 'example.zip', 'reason': 'installer/archive'}),
    ('archive', 'archive_filter', 0, 'all', {'name': 'example.zip', 'src': 'example.zip', 'dest': 'archive/example.zip',
                                          'state': 'Restored', 'restorable': False}),
])
def test_no_matches_clear_resets_text_and_category_without_reloading(native, page_name, combo_name, filter_index, reset_data, row):
    window, app, _ = native
    page, combo = getattr(window, page_name), getattr(window, combo_name)
    page.model.replace([row])
    if page.model.checkable:
        page.model.check_rows([0])
    combo.setCurrentIndex(filter_index)
    page.search.setText('does-not-match')
    wait_for(app, lambda: page.proxy.query == 'does-not-match')
    assert page.proxy.rowCount() == 0
    assert page.stack.currentWidget() is page.filtered_empty
    assert '1 item(s) are loaded' in page.filtered_message.text()
    page.clear_filter_btn.click()
    app.processEvents()
    assert combo.currentData() == reset_data
    assert page.search.text() == '' and page.proxy.query == ''
    assert page.proxy.rowCount() == 1
    assert page.stack.currentWidget() is page.table
    assert page.model.rows == [row]
    if page.model.checkable:
        assert page.model.checked == {0}


def test_true_empty_and_loaded_empty_remain_distinct_from_filter_empty(native):
    window, _, _ = native
    original = window.cleaner.empty.text()
    window.cleaner.search.setText('nothing')
    window.cleaner._empty_state()
    assert window.cleaner.stack.currentWidget() is window.cleaner.empty
    assert window.cleaner.empty.text() == original
    window._apply_result('programs', [])
    window._apply_result('startup', [])
    assert 'No installed programs were returned' in window.programs.empty.text()
    assert 'No startup entries were returned' in window.startup.empty.text()


def test_text_search_alone_switches_to_no_matches_and_back(native):
    window, app, _ = native
    window._apply_result('programs', [{'name': 'Example program'}])
    page = window.programs
    page.search.setText('nothing-matches-this')
    wait_for(app, lambda: page.proxy.query == 'nothing-matches-this')
    assert page.proxy.rowCount() == 0
    assert page.stack.currentWidget() is page.filtered_empty
    page.clear_filter_btn.click()
    app.processEvents()
    assert page.proxy.rowCount() == 1
    assert page.stack.currentWidget() is page.table

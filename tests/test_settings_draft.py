"""A scan must use the scope the person reviewed, with explicit draft handling."""
import os
import threading

import pytest
from PySide6.QtGui import QCloseEvent

from final_zero.advanced import SETTINGS_PAGE
from tests.test_qt_desktop import native as native_fixture, qt_app as qt_fixture, wait_for

native = native_fixture
qt_app = qt_fixture


def test_scan_routes_unsaved_scope_to_settings_without_using_old_folders(native):
    window, app, old_folder = native
    window.path_list.clear()
    window.path_list.addItem(str(old_folder.parent / 'new-folder'))
    assert window.settings_draft.dirty
    window.start_scan()
    app.processEvents()
    assert window.runner.task is None
    assert window.pages.currentIndex() == SETTINGS_PAGE
    assert 'unsaved' in window.settings_status.text().lower()
    assert window.last_scan is None
    assert window.service.config['paths'] == [str(old_folder)]


def test_save_and_scan_uses_new_folder_and_rules(native):
    window, app, old_folder = native
    fresh = old_folder.parent / 'chosen-folder'
    fresh.mkdir()
    selected_file = fresh / 'chosen.zip'
    selected_file.write_text('new scope')
    os.utime(selected_file, (1, 1))
    window.path_list.clear()
    window.path_list.addItem(str(fresh))
    window.navigate(SETTINGS_PAGE)
    window.save_scan_btn.click()
    wait_for(app, lambda: window.last_scan is not None and window.runner.task is None)
    assert {r['path'] for r in window.last_scan['items']} == {str(selected_file)}
    assert window.service.config['paths'] == [str(fresh)]
    assert not window.settings_draft.dirty
    assert (old_folder / 'a.zip').is_file() and selected_file.is_file()


def test_failed_save_keeps_draft_and_does_not_start_scan(native, monkeypatch):
    window, app, _ = native
    monkeypatch.setattr(window, 'show_text', lambda *args: None)
    window.path_list.clear()
    window.save_settings(scan_after=True)
    wait_for(app, lambda: window.runner.task is None)
    app.processEvents()
    assert window.last_scan is None
    assert window.settings_draft.dirty
    assert not window._scan_after_settings
    assert 'not saved' in window.settings_status.text()


def test_discard_and_tray_color_edits_have_honest_draft_state(native):
    window, _, _ = native
    assert not window.settings_draft.dirty
    window.tray_preferences.primary_color = '#abcdef'
    window.tray_preferences._changed()
    assert window.settings_draft.dirty
    assert 'Unsaved' in window.settings_status.text()
    window.discard_settings()
    assert not window.settings_draft.dirty
    assert window.save_scan_btn.text() == 'Scan these folders'


def test_busy_navigation_loads_requested_inventory_after_job(native, monkeypatch):
    window, app, _ = native
    release = threading.Event()
    loaded = []
    monkeypatch.setattr(window.service, 'programs', lambda: loaded.append(True) or [])
    window.runner.start('history', lambda cancel, progress: (release.wait(5), window.service.snapshot())[1])
    try:
        window.navigate(5)
        assert not loaded
        release.set()
        wait_for(app, lambda: loaded and window.runner.task is None)
        assert window.pages.currentIndex() == 5
        assert window._programs_loaded
    finally:
        release.set()


def test_busy_navigation_drops_inventory_if_user_leaves(native, monkeypatch):
    window, app, _ = native
    release = threading.Event()
    loaded = []
    monkeypatch.setattr(window.service, 'programs', lambda: loaded.append(True) or [])
    window.runner.start('history', lambda cancel, progress: (release.wait(5), window.service.snapshot())[1])
    try:
        window.navigate(5)
        window.navigate(0)
        release.set()
        wait_for(app, lambda: window.runner.task is None)
        app.processEvents()
        assert not loaded
    finally:
        release.set()


def test_exclude_selected_preserves_unsaved_exclusion_edits(native):
    window, app, _ = native
    window.start_scan()
    wait_for(app, lambda: window.runner.task is None)
    window.service.save_settings({'exclude_patterns': ['*saved-pattern*']})
    window.discard_settings()
    window.exclusions.setPlainText('*unsaved-pattern*')
    window.cleaner.table.selectRow(0)
    selected = window.cleaner.selected()[0]['path']
    window.exclude_selected()
    wait_for(app, lambda: window.runner.task is None)
    assert window.service.config['exclude_patterns'] == ['*saved-pattern*', selected]
    assert window.exclusions.toPlainText().splitlines() == ['*unsaved-pattern*', selected]
    assert window.settings_draft.dirty
    window.discard_settings()
    assert window.exclusions.toPlainText().splitlines() == ['*saved-pattern*', selected]


@pytest.mark.parametrize('saved', [False, True])
def test_close_behavior_uses_saved_preference_not_draft(native, monkeypatch, saved):
    window, _, _ = native
    window.service.config['desktop'] = {'close_to_tray': saved}
    window.close_to_tray.setChecked(not saved)
    window.tray.available = True
    hidden = []
    monkeypatch.setattr(window.tray, 'hide_window', lambda: hidden.append(True))
    event = QCloseEvent()
    try:
        window.closeEvent(event)
        assert bool(hidden) == saved
        assert event.isAccepted() == (not saved)
    finally:
        window.tray.available = False

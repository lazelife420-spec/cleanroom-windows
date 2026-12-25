"""Native controls exercise their actual service paths in isolated workspaces."""
from pathlib import Path
import hashlib
import json

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QTimer
from PySide6.QtWidgets import QMenu, QPushButton

import cleanup_log_io
from final_zero.advanced_service import safe_force_directory
from final_zero.widgets import DataPage
from receipt_desktop.viewer import ReceiptViewerApp
from tests.test_native_tools import setup_force, system_tools as tools_fixture
from tests.test_qt_desktop import native as native_fixture, qt_app, wait_for  # noqa: F401

native = native_fixture
system_tools = tools_fixture


def test_archive_defaults_to_live_copies_so_select_all_remains_restorable(native):
    w, app, folder = native
    rows = []
    for name in ('a.zip', 'b.zip'):
        p = folder / name
        rows.append({'path': str(p), 'size': p.stat().st_size, 'reason': 'manual-review'})
    result = w.service.archive(rows)
    first = result['snapshot']['records'][0]
    w._apply_snapshot(w.service.restore([first])['snapshot'])
    assert w.archive.model.rowCount() == 2
    assert w.archive.proxy.rowCount() == 1
    w.archive.table.selectAll()
    assert w.restore_btn.isEnabled()
    assert all(r['restorable'] for r in w.archive.selected())
    w.restore_selected()
    wait_for(app, lambda: not w.runner.task)
    assert w.archive.proxy.rowCount() == 0
    assert all((folder / name).is_file() for name in ('a.zip', 'b.zip'))
    w.archive_filter.setCurrentIndex(w.archive_filter.findData('restored'))
    assert w.archive.proxy.rowCount() == 2
    w.archive.table.selectAll()
    assert not w.restore_btn.isEnabled()
    w.archive_filter.setCurrentIndex(w.archive_filter.findData('all'))
    assert w.archive.proxy.rowCount() == 2


def test_archive_attention_filter_keeps_missing_copy_visible(native):
    w, _, folder = native
    p = folder / 'a.zip'
    result = w.service.archive([{'path': str(p), 'size': p.stat().st_size}])
    Path(result['moved'][0]['dest']).unlink()
    w._apply_snapshot(w.service.snapshot())
    assert w.archive.proxy.rowCount() == 0
    w.archive_filter.setCurrentIndex(w.archive_filter.findData('attention'))
    assert w.archive.proxy.rowCount() == 1
    assert w.archive.proxy.index(0, 2).data() == 'Archive copy missing'


def test_startup_source_and_activity_action_filters_combine_with_search(native):
    w, app, _ = native
    w._apply_result('startup', [
        {'name': 'Example Run', 'kind': 'registry', 'state': 'Enabled'},
        {'name': 'Example Task', 'kind': 'tasks', 'state': 'Disabled'},
        {'name': 'Other Task', 'kind': 'tasks', 'state': 'Ready'},
    ])
    w.startup_filter.setCurrentIndex(w.startup_filter.findData('tasks'))
    assert w.startup.proxy.rowCount() == 2
    w.startup.search.setText('Example')
    wait_for(app, lambda: w.startup.proxy.rowCount() == 1)
    assert w.startup.proxy.index(0, 0).data() == 'Example Task'
    w.activity.model.replace([{'action': 'archived', 'src': 'a'}, {'action': 'deleted', 'src': 'b'},
                              {'action': 'restore', 'src': 'a'}])
    w.activity_filter.setCurrentIndex(w.activity_filter.findData('deleted'))
    assert w.activity.proxy.rowCount() == 1
    assert w.activity.proxy.index(0, 1).data() == 'deleted'


def test_category_filter_and_check_visible_bind_to_same_candidate_set(native):
    w, app, folder = native
    added = folder / 'manual.tmp'
    added.write_text('review this manual file')
    stat = added.stat()
    w._apply_result('manual', [{'path': str(added), 'size': stat.st_size,
                               'mtime_ns': stat.st_mtime_ns, 'reason': 'manual-review'}])
    w.reason_filter.setCurrentIndex(w.reason_filter.findData('manual-review'))
    assert w.cleaner.proxy.rowCount() == 1
    w.check_visible.click()
    assert [r['path'] for r in w.cleaner.model.checked_records()] == [str(added)]
    w.reason_filter.setCurrentIndex(w.reason_filter.findData('installer/archive'))
    assert w.cleaner.proxy.rowCount() == 0
    # A filter does not silently change the checked batch shown in the summary.
    assert len(w.cleaner.model.checked_records()) == 1
    w.clear_checks.click()
    assert not w.cleaner.model.checked


def test_exclude_selected_file_updates_saved_rules_without_moving_it(native):
    w, app, folder = native
    w.start_scan()
    wait_for(app, lambda: not w.runner.task)
    w.cleaner.table.selectRow(0)
    selected = w.cleaner.selected()[0]['path']
    w.exclude_selected()
    wait_for(app, lambda: not w.runner.task)
    assert selected in w.service.config['exclude_patterns']
    assert Path(selected).is_file()
    assert not w.service.log_path.exists()
    assert all(r['path'] != selected for r in w.cleaner.model.rows)
    w.start_scan()
    wait_for(app, lambda: not w.runner.task)
    assert all(r['path'] != selected for r in w.cleaner.model.rows)


def test_program_smart_filter_is_combined_with_text_search(native):
    w, app, _ = native
    w._apply_result('programs', [
        {'name': 'Large Example', 'publisher': 'Vendor', 'size_kb': 2 * 1024 * 1024},
        {'name': 'Small Example', 'publisher': 'Vendor', 'size_kb': 20},
        {'name': 'Other Large', 'publisher': 'Other', 'size_kb': 2 * 1024 * 1024},
    ])
    w.program_filter.setCurrentIndex(w.program_filter.findData('large'))
    assert w.programs.proxy.rowCount() == 2
    w.programs.search.setText('Example')
    wait_for(app, lambda: w.programs.proxy.rowCount() == 1)
    assert w.programs.proxy.index(0, 0).data() == 'Large Example'


def test_table_context_actions_share_live_button_enabled_state(native):
    w, app, _ = native
    w.cleaner.model.replace([{'name': 'sample.zip', 'path': 'review/sample.zip', 'size': 10}])
    seen = []
    def inspect_menu():
        from PySide6.QtWidgets import QApplication
        menu = QApplication.activePopupWidget()
        assert isinstance(menu, QMenu)
        seen.extend((a.text(), a.isEnabled()) for a in menu.actions())
        menu.close()
    QTimer.singleShot(20, inspect_menu)
    w.cleaner.open_context_menu(QPoint(4, 4))
    assert ('Archive checked…', False) in seen
    assert ('Delete checked…', False) in seen
    w.cleaner.model.check_rows([0])
    seen.clear()
    QTimer.singleShot(20, inspect_menu)
    w.cleaner.open_context_menu(QPoint(4, 4))
    assert ('Archive checked…', True) in seen
    assert ('Delete checked…', True) in seen


def test_receipt_library_opens_full_qt_viewer_and_cleans_up(native):
    w, app, folder = native
    source = folder / 'a.zip'
    result = w.service.archive([{'path': str(source), 'size': source.stat().st_size, 'reason': 'manual-review'}])
    w._apply_snapshot(result['snapshot'])
    w.open_receipt_library()
    wait_for(app, lambda: not w.runner.task)
    library = w._dialogs[-1]
    page = library.findChild(DataPage)
    assert page.model.rowCount() == 1
    page.table.selectRow(0)
    action = next(b for b in library.findChildren(QPushButton) if b.text() == 'Open selected receipt')
    action.click()
    viewer = w._dialogs[-1]
    assert isinstance(viewer, ReceiptViewerApp)
    wait_for(app, lambda: viewer._state.loaded and not viewer.runner.task)
    assert viewer.items.model.rowCount() == 1
    assert viewer._state.result.verified_count == 1
    assert viewer._state.receipt.artifacts[0].source_path == str(source)
    viewer.close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    assert viewer not in w._dialogs
    library.close()


def test_tools_menu_and_tray_schedule_route_to_native_page(system_tools):
    w, app, _, scheduler = system_tools
    tools = next(a.menu() for a in w.menuBar().actions() if a.text() == 'Tools')
    next(a for a in tools.actions() if a.text() == 'Registry repair').trigger()
    assert w.pages.currentIndex() == 6
    assert w.tools.registry.model.rowCount() == 0  # entering a page never modifies registry
    w.tray.actions['schedule'].trigger()
    wait_for(app, lambda: not w.runner.task)
    assert w.pages.currentIndex() == 7
    assert not scheduler.state['exists']
    assert w.tools.schedule_save.isEnabled()


def test_force_permanent_option_deletes_reviewed_folder_and_keeps_registry_export(system_tools, monkeypatch, tmp_path):
    w, _, registry, _ = system_tools
    program, folder = setup_force(w, registry, monkeypatch, tmp_path)
    plan = w.service.force_preview(program)
    result = w.service.force_apply(plan['token'], [str(folder)], True, folder_action='delete')
    assert not folder.exists()
    assert not result['failed']
    assert result['folder_action'] == 'delete'
    assert all(Path(row['dest']).is_file() for row in result['entries'])
    actions = cleanup_log_io.read_entries(w.service.log_path)
    assert any(r['src'] == str(folder) and r['action'] == 'deleted' for r in actions)
    assert all(r['src'] != str(folder) for r in result['snapshot']['records'])


def test_force_directory_rejects_ancestor_containing_owner_profile():
    assert not safe_force_directory(Path.home().parent)


def test_pf_maker_plaque_is_visible_and_anchored_to_status_bar(native):
    w, app, _ = native
    assert w.maker_plaque.isVisible()
    assert w.maker_plaque.parent() is w.statusBar()
    assert 'official PF Mark G' in w.maker_plaque.accessibleName()


def test_discard_settings_restores_saved_values_and_leaves_config_unchanged(native):
    w, app, folder = native
    original = w.service.config_path.read_bytes()
    w.temp_age.setValue(99)
    w.installer_age.setValue(111)
    w.archive_edit.setText(str(folder / 'different archive'))
    w.exclusions.setPlainText('*.zip')
    w.path_list.clear()
    w.fast_scan.setChecked(True)
    discard = next(b for b in w.settings_page.findChildren(QPushButton) if b.text() == 'Discard changes')
    discard.click()
    assert w.temp_age.value() == 7
    assert w.installer_age.value() == 30
    assert w.archive_edit.text() == str(w.service.archive_dir)
    assert w.path_list.count() == 1
    assert w.path_list.item(0).text() == str(folder)
    assert not w.exclusions.toPlainText()
    assert not w.fast_scan.isChecked()
    assert w.service.config_path.read_bytes() == original


def test_benchmark_button_reads_real_saved_scope_without_modifying_files(native):
    w, app, folder = native
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
    action = next(b for b in w.settings_page.findChildren(QPushButton) if b.text() == 'Benchmark scanner…')
    action.click()
    wait_for(app, lambda: not w.runner.task)
    report = json.loads(w._dialogs[-1].body.toPlainText())
    assert report['First pass']['files'] == 3
    assert report['Incremental pass']['files'] == 3
    assert not report['stopped']
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()} == before


def test_local_program_guidance_action_opens_native_report(native):
    w, app, _ = native
    w._apply_result('programs', [{'name': 'Example App', 'publisher': 'Example Publisher', 'size_kb': 10}])
    w.programs.table.selectRow(0)
    action = next(b for b in w.programs.findChildren(QPushButton) if b.text() == 'Local program guidance')
    action.click()
    wait_for(app, lambda: not w.runner.task)
    report = w._dialogs[-1]
    assert report.windowTitle() == 'Program guidance — local heuristics'
    assert report.body.toPlainText()

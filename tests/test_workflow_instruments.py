"""Native workflow indications follow operations, selections and saved receipts."""
from final_zero.workflow import WorkflowInstrument
from tests.test_native_tools import setup_force, system_tools as tools_fixture
from tests.test_qt_desktop import native as native_fixture, qt_app as qt_fixture, wait_for

native = native_fixture
qt_app = qt_fixture
system_tools = tools_fixture


def test_real_scan_review_preview_and_archive_drive_workflow(native):
    window, app, _ = native
    instrument = window.cleaner_workflow
    assert instrument.stage == 'idle'
    window.start_scan()
    assert instrument.stage == 'scanning'
    assert 'nothing moved' in instrument.readout.text()
    wait_for(app, lambda: window.runner.task is None)
    assert instrument.stage == 'review'
    assert '2 candidates' in instrument.readout.text()
    assert '0 checked' in instrument.readout.text()
    window.check_visible.click()
    assert '2 checked' in instrument.readout.text()
    window.preview_btn.click()
    assert instrument.stage == 'working'
    assert 'nothing moved' in instrument.readout.text()
    wait_for(app, lambda: window.runner.task is None)
    assert instrument.stage == 'review', 'A draft must never indicate a recorded action.'
    for dialog in list(window._dialogs):
        dialog.close()
    window.archive_btn.click()
    assert instrument.stage == 'working'
    wait_for(app, lambda: window.runner.task is None)
    assert instrument.stage == 'receipt'
    assert '2 archived' in instrument.readout.text()
    assert 'receipt saved' in instrument.readout.text()
    assert window.state['latest_receipt'].is_file()
    window.start_scan()
    assert instrument.stage == 'scanning'
    wait_for(app, lambda: window.runner.task is None)
    assert instrument.stage == 'idle'
    assert 'no candidates' in instrument.readout.text()


def test_failure_and_retry_do_not_leave_success_indicators(native, monkeypatch):
    window, app, _ = native
    original_scan = window.service.scan

    def fail_scan(cancel, progress):
        raise RuntimeError('Simulated inaccessible scan root')

    monkeypatch.setattr(window.service, 'scan', fail_scan)
    window.start_scan()
    wait_for(app, lambda: window.runner.task is None)
    assert window.cleaner_workflow.stage == 'attention'
    assert 'needs attention' in window.cleaner_workflow.accessibleName()
    for dialog in list(window._dialogs):
        dialog.close()
    monkeypatch.setattr(window.service, 'scan', original_scan)
    window.start_scan()
    assert window.cleaner_workflow.stage == 'scanning'
    wait_for(app, lambda: window.runner.task is None)
    assert window.cleaner_workflow.stage == 'review'


def test_incomplete_scan_and_program_action_hierarchy(native):
    window, _, _ = native
    window._apply_result('scan', {'items': [], 'stopped': False,
        'progress': {'skipped_folders': 1, 'files_checked': 0, 'elapsed_s': 0}})
    assert window.cleaner_workflow.stage == 'attention'
    assert 'incomplete' in window.cleaner_workflow.readout.text()
    assert window.program_uninstall.objectName() == 'primary'
    assert not window.force_btn.isVisible()
    assert window.force_btn in window.programs.context_actions
    assert window.programs.footer.indexOf(window.force_btn) == -1
    assert window.programs.footer.indexOf(window.program_more_btn) >= 0


def test_programs_more_menu_opens_guarded_force_review_at_compact_size(system_tools, monkeypatch, tmp_path):
    window, app, registry, _ = system_tools
    program, folder = setup_force(window, registry, monkeypatch, tmp_path)
    window._apply_result('programs', [program])
    window.resize(920, 600)
    window.navigate(5)
    window.programs.table.selectRow(0)
    app.processEvents()
    assert window.program_more_btn.isVisible() and window.program_more_btn.isEnabled()
    window.program_more_btn.click()
    app.processEvents()
    assert window.program_more_menu.isVisible()
    action = window.program_more_actions['force']
    assert action.isEnabled()
    action.trigger()
    window.program_more_menu.hide()
    wait_for(app, lambda: window.runner.task is None)
    assert window.tools.force_page.model.rowCount() == 1
    assert not window.tools.force_page.model.checked
    assert folder.is_dir(), 'Opening advanced review must not mutate the program.'


def test_partial_archive_is_attention_even_when_a_receipt_was_saved(native):
    window, app, scan = native
    window.start_scan()
    wait_for(app, lambda: window.runner.task is None)
    window.check_visible.click()
    (scan / 'a.zip').write_text('Changed after review; this item must be skipped.', encoding='utf-8')
    window.archive_btn.click()
    wait_for(app, lambda: window.runner.task is None)
    assert window.state['latest_receipt'].is_file()
    assert window.state['available_count'] == 1
    assert window.cleaner_workflow.stage == 'attention'
    assert '1 archived' in window.cleaner_workflow.readout.text()
    assert '1 failed' in window.cleaner_workflow.readout.text()


def test_workflow_exposes_actual_state_to_accessibility(qt_app):
    instrument = WorkflowInstrument()
    instrument.set_state('review', '4 candidates · 1 checked · 8 MB selected')
    assert len(instrument.positions) == 4
    assert '1 checked' in instrument.accessibleName()
    instrument.set_state('working', 'Preparing a preview · nothing moved', step=1)
    assert 'nothing moved' in instrument.toolTip()
    instrument.close()

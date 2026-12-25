"""The native review surface must not launch or repeat a vendor action implicitly."""
from copy import deepcopy

from final_zero.programs import ProgramQueueDialog
from tests.test_qt_desktop import native as native_fixture, qt_app as app_fixture, wait_for

native = native_fixture
qt_app = app_fixture


def queue_fixture(status='queued'):
    return {'id': 'reviewed-queue', 'state': 'ready', 'message': 'Review these two programs.',
            'items': [{'id': str(i), 'entry': {'name': name, 'publisher': 'Example Vendor',
                'uninstall_string': f'"C:\\Programs\\{name}\\uninstall.exe"'},
                'status': status, 'message': '', 'registration_present': None}
                for i, name in enumerate(('Example One', 'Example Two'))]}


def test_multiple_programs_are_reviewed_before_any_uninstaller_runs(native, monkeypatch):
    window, app, _ = native
    queue = queue_fixture()
    events = []
    monkeypatch.setattr(window.service, 'prepare_program_queue', lambda rows: (
        events.append(('review', [row['name'] for row in rows])) or deepcopy(queue)))
    def run(cancel, progress):
        events.append(('run',))
        final = deepcopy(queue)
        for item in final['items']:
            item.update(status='success', registration_present=False)
        progress({'program_queue': final})
        return {'queue': final, 'rows': [], 'message': 'Both registrations removed; review leftover folders.'}
    monkeypatch.setattr(window.service, 'run_program_queue', run)
    window._apply_result('programs', [item['entry'] for item in queue['items']])
    window.programs.table.selectAll()
    assert window.program_uninstall.isEnabled()
    window.program_uninstall.click()
    wait_for(app, lambda: not window.runner.task)
    assert events == [('review', ['Example One', 'Example Two'])]
    dialog = window.program_queue_dialog
    assert isinstance(dialog, ProgramQueueDialog)
    dialog.page.table.selectRow(0)
    assert 'uninstall.exe' in dialog.page.detail_body.text()
    dialog.start_btn.click()
    wait_for(app, lambda: not window.runner.task)
    assert events[-1] == ('run',)
    assert window.programs.model.rowCount() == 0
    dialog.page.table.selectRow(0)
    assert dialog.leftovers_btn.isEnabled()
    assert not dialog.start_btn.isEnabled()
    assert not dialog.retry_btn.isEnabled()


def test_closing_queue_view_does_not_stop_or_restart_job(native, monkeypatch):
    window, app, _ = native
    queue = queue_fixture('awaiting_completion')
    window._show_program_queue(queue)
    dialog = window.program_queue_dialog
    dialog.close()
    assert window.program_queue_dialog is None
    assert window._program_queue_state == queue
    monkeypatch.setattr(window.service, 'saved_program_queue', lambda: deepcopy(queue))
    window.open_program_queue()
    wait_for(app, lambda: not window.runner.task)
    assert window.program_queue_dialog.start_btn.text() == 'Check active uninstaller'
    assert not window.program_queue_dialog.retry_btn.isEnabled()


def test_stop_queue_leaves_active_program_for_explicit_completion_check(native, monkeypatch):
    window, app, _ = native
    queue = queue_fixture()
    window._show_program_queue(queue)
    def run(cancel, progress):
        active = deepcopy(queue)
        active['items'][0]['status'] = 'running'
        progress({'program_queue': active})
        if not cancel.wait(3):
            raise RuntimeError('The stop control did not reach the worker.')
        active['items'][0]['status'] = 'awaiting_completion'
        active['items'][1]['status'] = 'cancelled'
        return {'queue': active, 'rows': [], 'message': 'Vendor still running. Check completion later.'}
    monkeypatch.setattr(window.service, 'run_program_queue', run)
    window.program_queue_dialog.start_btn.click()
    assert window.program_queue_dialog.stop_btn.isEnabled()
    window.program_queue_dialog.stop_btn.click()
    wait_for(app, lambda: not window.runner.task)
    assert window._program_queue_state['items'][0]['status'] == 'awaiting_completion'
    assert window._program_queue_state['items'][1]['status'] == 'cancelled'
    assert window.program_queue_dialog.start_btn.text() == 'Check active uninstaller'


def test_restart_and_uncertain_results_are_not_auto_retried(native):
    window, _, _ = native
    queue = queue_fixture('restart_required')
    window._show_program_queue(queue)
    dialog = window.program_queue_dialog
    dialog.page.table.selectAll()
    assert not dialog.start_btn.isEnabled()
    assert not dialog.retry_btn.isEnabled()
    assert not dialog.leftovers_btn.isEnabled()
    queue['items'][0]['status'] = 'needs_review'
    queue['items'][1]['status'] = 'cancelled'
    dialog.set_queue(queue)
    assert dialog.instrument.stage == 'attention'


def test_recovery_center_wires_existing_restore_worker(native, monkeypatch):
    window, app, folder = native
    source = folder / 'a.zip'
    result = window.service.archive([{'path': str(source), 'size': source.stat().st_size}])
    monkeypatch.setattr(window.service, 'startup', lambda: [])
    window._apply_snapshot(result['snapshot'])
    window.open_recovery()
    wait_for(app, lambda: not window.runner.task)
    dialog = window.recovery_dialog
    assert dialog is not None
    assert len([row for row in dialog.page.model.rows if row['restorable']]) == 1
    rows = [row for row in dialog.page.model.rows if row['restorable']]
    dialog.restoreRequested.emit(rows)
    wait_for(app, lambda: not window.runner.task)
    assert source.is_file()
    assert window.state['available_count'] == 0


def test_queue_stop_cannot_cancel_an_unrelated_worker(native, monkeypatch):
    import threading
    window, app, _ = native
    queue = queue_fixture()
    window._show_program_queue(queue)
    release = threading.Event()
    cancelled = []
    def load(cancel, progress):
        release.wait(3)
        cancelled.append(cancel.is_set())
        return queue
    window.runner.start('program-queue-load', load)
    dialog = window.program_queue_dialog
    assert not dialog.stop_btn.isEnabled()
    dialog.stopRequested.emit()
    release.set()
    wait_for(app, lambda: not window.runner.task)
    assert cancelled == [False]


def test_interrupted_queue_requires_refresh_not_another_launch(native):
    window, _, _ = native
    window._show_program_queue(queue_fixture('interrupted'))
    dialog = window.program_queue_dialog
    dialog.page.table.selectAll()
    assert not dialog.start_btn.isEnabled()
    assert not dialog.retry_btn.isEnabled()
    assert dialog.refresh_btn.isEnabled()


def test_failed_queue_reloads_durable_state_before_review(native, monkeypatch):
    window, app, _ = native
    window._show_program_queue(queue_fixture())
    recovered = queue_fixture('awaiting_completion')
    monkeypatch.setattr(window.service, 'saved_program_queue', lambda: recovered)
    messages = []
    monkeypatch.setattr(window, 'show_text', lambda title, body: messages.append(body))
    def fail(cancel, progress):
        raise OSError('Queue record could not be committed.')
    monkeypatch.setattr(window.service, 'run_program_queue', fail)
    window.program_queue_dialog.start_btn.click()
    wait_for(app, lambda: not window.runner.task and window._program_queue_state == recovered)
    assert 'Programs' in messages[0]
    assert window.program_queue_dialog.start_btn.text() == 'Check active uninstaller'

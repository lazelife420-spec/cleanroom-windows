"""Semantic system states, native table/filter behavior and action availability."""
import threading

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
from PySide6.QtGui import QStandardItemModel
from PySide6.QtTest import QAbstractItemModelTester
from PySide6.QtWidgets import QApplication

from foundry_monitor import system_tools
from foundry_monitor.system_panel import SystemWorkspace, SystemRecordModel, VIEWS, state_tone
from foundry_monitor.visuals import COLORS


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def workspace(app):
    panel = SystemWorkspace(queries={key: lambda cancel: system_tools.result([]) for key in VIEWS},
                            include_extras=False)
    panel.timer.stop()
    panel.age_timer.stop()
    yield panel
    panel.worker.active = ''
    panel.pending_service_action = None
    panel.shutdown()
    if panel.worker.thread is not None:
        panel.worker.thread.join(timeout=1)
    panel.close()
    panel.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def load(panel, key, rows):
    panel._completed(key, system_tools.result(rows), '')
    return panel.pages[key]


def test_transient_show_does_not_query_or_change_busy_buttons(workspace, app):
    calls, transitions = [], []
    workspace.queries['services'] = lambda cancel: calls.append(True) or system_tools.result([])
    class EnabledChanges(QObject):
        def eventFilter(self, watched, event):
            if event.type() == QEvent.Type.EnabledChange:
                transitions.append(watched.isEnabled())
            return False
    observer = EnabledChanges(workspace)
    for page in workspace.pages.values():
        page.refresh_btn.installEventFilter(observer)
        page.cancel_btn.installEventFilter(observer)
    workspace.show()
    assert workspace._show_timer.isActive()
    workspace.hide()
    app.processEvents()
    assert not calls and not workspace.worker.active and not workspace.cache
    assert not workspace._show_timer.isActive() and not transitions


def test_first_show_requests_coalesce_and_later_visible_show_loads_once(workspace, app):
    calls = []
    workspace.queries['services'] = lambda cancel: calls.append('services') or system_tools.result([])
    workspace.show()
    workspace.hide()
    app.processEvents()
    assert not calls
    # Repeated navigation before delivery leaves one genuine visible request.
    for _ in range(3):
        workspace.show()
        workspace.hide()
    workspace.show()
    app.processEvents()
    assert workspace.worker.job_done.wait(1)
    workspace.worker._deliver()
    assert calls == ['services'] and 'services' in workspace.cache
    assert workspace.pending is None
    workspace.hide()
    workspace.show()
    app.processEvents()
    assert calls == ['services'] and not workspace.worker.active


def test_explicit_refresh_remains_available_while_hidden(workspace):
    calls = []
    workspace.queries['services'] = lambda cancel: calls.append(True) or system_tools.result([])
    assert not workspace.isVisible()
    workspace.refresh('services')
    assert workspace.worker.job_done.wait(1)
    workspace.worker._deliver()
    assert calls == [True] and 'services' in workspace.cache


def test_hiding_workspace_preserves_admitted_query_and_its_result(workspace, app):
    entered, release = threading.Event(), threading.Event()
    rows = [{'name': 'Owned fixture service', 'state': 'stopped'}]
    def query(cancel):
        entered.set()
        assert release.wait(2)
        assert not cancel.is_set()
        return system_tools.result(rows)
    workspace.queries['services'] = query
    try:
        workspace.show()
        app.processEvents()
        assert entered.wait(1)
        workspace.hide()
        assert workspace.worker.active == 'services' and not workspace.worker.cancel.is_set()
        release.set()
        assert workspace.worker.job_done.wait(1)
        workspace.worker._deliver()
        assert workspace.cache['services']['rows'] == rows
        assert workspace.pages['services'].model.rows == rows
        assert not workspace.worker.active and not workspace.closed
    finally:
        release.set()


def test_hiding_workspace_preserves_reviewed_action_outcome_and_close_custody(workspace):
    entered, release = threading.Event(), threading.Event()
    def action(cancel):
        entered.set()
        assert release.wait(2)
        assert not cancel.is_set()
        return {'message': 'Owned fixture action completed', 'state': 'Succeeded'}
    try:
        workspace.show()
        assert workspace.worker.submit('service-action', action)
        assert entered.wait(1)
        workspace.hide()
        assert not workspace.shutdown()
        assert workspace.has_pending_action() and not workspace.closed
        assert not workspace.worker.cancel.is_set()
        release.set()
        assert workspace.worker.job_done.wait(1)
        workspace.worker._deliver()
        assert workspace.last_service_outcome == 'Owned fixture action completed'
        assert not workspace.has_pending_action()
        assert workspace.shutdown()
    finally:
        release.set()


def test_shutdown_stops_queued_first_show_request(workspace, app):
    calls = []
    workspace.queries['services'] = lambda cancel: calls.append(True) or system_tools.result([])
    workspace.show()
    assert workspace._show_timer.isActive()
    assert workspace.shutdown()
    assert not workspace._show_timer.isActive()
    app.processEvents()
    assert not calls and not workspace.worker.active


@pytest.mark.parametrize('value,tone', [
    ('Running', 'active'), ('Active', 'active'), ('ESTABLISHED', 'active'), ('Up', 'active'),
    ('stopped', 'idle'), ('Disconnected', 'idle'), ('Disabled', 'idle'),
    ('Unavailable', 'unavailable'), ('Down / unavailable', 'unavailable'),
    ('start_pending', 'warning'), ('paused', 'warning'), ('TIME_WAIT', 'warning'),
    ('Warning', 'warning'), ('Failed', 'danger'), ('Error', 'danger'),
    ('Succeeded with errors', 'danger'), ('Succeeded', 'active'),
    ('Enabled', 'info'), ('Registered', 'info'), ('LISTEN', 'info'), ('Information', 'info')])
def test_reported_states_have_literal_meanings(value, tone):
    assert state_tone(value) == tone


def test_system_table_uses_native_cells_and_preserves_zero_and_status_accessibility(workspace):
    page = load(workspace, 'services', [{'name': 'Fixture', 'state': 'stopped', 'pid': 0}])
    assert isinstance(page.model, QStandardItemModel)
    for method in ('data', 'index', 'parent', 'rowCount', 'columnCount'):
        assert method not in SystemRecordModel.__dict__
    assert page.model.index(0, 4).data() == '0'
    index = page.model.index(0, 2)
    assert index.data(Qt.ItemDataRole.AccessibleTextRole) == 'stopped'
    assert index.data(Qt.ItemDataRole.ForegroundRole).color().name() == COLORS['idle']
    assert not page.model.flags(index) & Qt.ItemFlag.ItemIsEditable


def test_state_filter_combines_with_search_and_clear_restores_every_record(workspace):
    page = load(workspace, 'services', [
        {'name': 'Alpha', 'state': 'running', 'pid': 1},
        {'name': 'Beta', 'state': 'stopped', 'pid': 0},
        {'name': 'Gamma', 'state': 'running', 'pid': 3}])
    page.state_filter.setCurrentIndex(page.state_filter.findData('running'))
    assert page.proxy.rowCount() == 2 and page.result_count.text() == '2 / 3 shown'
    page.search.setText('Alpha')
    page.filter_timer.stop()
    page.proxy.set_query(page.search.text())
    assert page.proxy.rowCount() == 1 and page.proxy.index(0, 0).data() == 'Alpha'
    page.search.setText('Beta')
    page.filter_timer.stop()
    page.proxy.set_query(page.search.text())
    assert page.stack.currentWidget() is page.filtered_empty
    assert 'state filter' in page.filtered_message.text()
    page.clear_filter_btn.click()
    assert page.search.text() == '' and page.state_filter.currentData() == ''
    assert page.proxy.rowCount() == 3


def test_refresh_keeps_filter_even_when_matching_state_disappears(workspace):
    page = load(workspace, 'services', [{'name': 'Fixture', 'state': 'running', 'pid': 1}])
    page.state_filter.setCurrentIndex(page.state_filter.findData('running'))
    load(workspace, 'services', [{'name': 'Fixture', 'state': 'stopped', 'pid': 0}])
    assert page.state_filter.currentData() == 'running'
    assert page.state_filter.currentText().endswith('· 0')
    assert page.proxy.rowCount() == 0 and page.stack.currentWidget() is page.filtered_empty


def test_native_refresh_preserves_column_layout_and_exact_selection(workspace):
    page = load(workspace, 'services', [{'name': 'Fixture', 'state': 'running', 'pid': 42}])
    tester = QAbstractItemModelTester(page.model, QAbstractItemModelTester.FailureReportingMode.Fatal)
    page.table.setColumnWidth(0, 333)
    page.table.setColumnHidden(5, True)
    page.table.selectRow(0)
    load(workspace, 'services', [{'name': 'Other', 'state': 'stopped', 'pid': 0},
                                {'name': 'Fixture', 'state': 'running', 'pid': 42}])
    assert page.table.columnWidth(0) == 333 and page.table.isColumnHidden(5)
    assert page.selected()[0]['name'] == 'Fixture'
    tester.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_unchanged_snapshot_keeps_native_cells_and_selection_without_reset(workspace):
    rows = [{'name': 'Fixture', 'state': 'running', 'pid': 42}]
    page = load(workspace, 'services', rows)
    page.table.selectRow(0)
    resets = []
    page.model.modelReset.connect(lambda: resets.append(True))
    original_item = page.model.item(0, 0)
    load(workspace, 'services', [dict(rows[0])])
    assert resets == [] and page.model.item(0, 0) is original_item
    assert page.selected()[0]['pid'] == 42


def test_session_and_update_history_keep_state_text_alongside_color(workspace):
    sessions = load(workspace, 'sessions', [{'session_id': 1, 'name': 'Console', 'state': 'Active'},
                                           {'session_id': 2, 'name': 'Other', 'state': 'Disconnected'}])
    sessions.table.selectRow(0)
    assert sessions.detail_status.text() == 'Active'
    assert sessions.detail_status.property('monitorTone') == 'active:1'
    updates = load(workspace, 'updates', [{'name': 'Fixture update', 'state': 'Failed', 'result': '0x80000001'}])
    assert updates.model.index(0, 3).data(Qt.ItemDataRole.ForegroundRole).color().name() == COLORS['danger']
    assert updates.model.index(0, 4).data() == '0x80000001'


def test_service_action_reasons_follow_state_disabled_startup_and_stale_snapshot(workspace, monkeypatch):
    page = load(workspace, 'services', [{'name': 'Fixture', 'state': 'stopped', 'startup': 'Disabled', 'pid': 0}])
    page.table.selectRow(0)
    assert not page.service_buttons['start'].isEnabled()
    assert 'Disabled' in page.service_buttons['start'].toolTip()
    load(workspace, 'services', [{'name': 'Fixture', 'state': 'running', 'startup': 'Automatic', 'pid': 42}])
    page.table.selectRow(0)
    assert page.service_buttons['stop'].isEnabled() and page.service_buttons['restart'].isEnabled()
    workspace._completed('services', None, 'Fixture refresh unavailable')
    assert all(not control.isEnabled() for control in page.service_buttons.values())
    assert 'stale' in page.service_buttons['stop'].toolTip()
    monkeypatch.setattr(workspace.worker, 'submit', lambda *args: pytest.fail('Stale row must not request a service action'))
    workspace._review_service('stop')


def test_transition_disables_service_actions_and_process_focus_uses_known_pid(workspace):
    page = load(workspace, 'services', [{'name': 'Fixture', 'state': 'start_pending', 'pid': 42}])
    page.table.selectRow(0)
    assert all(not control.isEnabled() for control in page.service_buttons.values())
    assert 'finish changing' in page.service_buttons['start'].toolTip()
    assert page.focus_btn.isEnabled()
    received = []
    workspace.focusPidRequested.connect(received.append)
    page.focus_btn.click()
    assert received == [42]
    page.table.clearSelection()
    assert not page.focus_btn.isEnabled()
    assert page.detail_status.text() == 'No selection'


def test_actual_service_failure_remains_visible_after_successful_inventory_refresh(workspace):
    workspace._completed('service-action', None, 'Fixture access denied')
    page = load(workspace, 'services', [{'name': 'Fixture', 'state': 'running', 'pid': 42}])
    assert page.outcome.property('monitorTone') == 'danger:1'
    assert 'Failed: Fixture access denied' in page.outcome.text()
    assert not page.outcome.isHidden()


def test_unavailable_empty_and_paused_states_are_distinct(workspace):
    page = load(workspace, 'services', [])
    assert 'Windows returned no records' in page.empty.text()
    workspace._completed('services', system_tools.result([], ['Access unavailable']), '')
    assert 'could not return records' in page.empty.text()
    assert page.status.property('monitorTone') == 'unavailable:0'
    load(workspace, 'services', [{'name': 'Fixture', 'state': 'running'}])
    workspace.set_paused(True)
    assert page.status.property('monitorTone') == 'warning:0' and 'PAUSED' in page.status.text()

"""System inspection must retain useful data and service actions must honor review."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
import json
import socket
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from foundry_monitor import system_tools as system
from foundry_monitor.service_control import recorded_service_action, review_service


class Controller:
    def __init__(self):
        self.row = {'name': 'FixtureService', 'fingerprint': 'configuration-one', 'display_name': 'Fixture service',
                    'service_type': 16, 'start_type': 3, 'binary': r'"C:\Example\fixture.exe" --token hidden-value',
                    'dependencies': [], 'account': 'LocalService', 'state': 1, 'pid': 0, 'created': None,
                    'controls': 1, 'active_dependents': []}
        self.calls = []
        self.before_action = None
        self.on_stop = None
        self.transition = True

    @contextmanager
    def open(self, name, action=None):
        assert name == self.row['name']
        yield self

    def snapshot(self):
        return deepcopy(self.row)

    def status(self):
        return {'CurrentState': self.row['state']}

    def start(self):
        if self.before_action:
            self.before_action()
        self.calls.append('start')
        if self.transition:
            self.row.update(state=4, pid=1234, created=1000.0)

    def stop(self):
        if self.before_action:
            self.before_action()
        self.calls.append('stop')
        if self.transition:
            self.row.update(state=1, pid=0, created=None)
        if self.on_stop:
            self.on_stop()


@pytest.mark.parametrize('command,expected', [
    (r'"C:\Program Files\Tool\tool.exe" --token secret', r'C:\Program Files\Tool\tool.exe'),
    (r'C:\Program Files\Tool\tool.exe /password:secret', r'C:\Program Files\Tool\tool.exe'),
    ('powershell.exe -EncodedCommand private', 'powershell.exe'),
    ('https://example.invalid/secret', '[URL target omitted]'),
])
def test_executable_targets_never_export_arguments(command, expected):
    assert system.executable_target(command) == expected


def test_service_review_excludes_raw_arguments():
    controller = Controller()
    row = review_service('FixtureService', controller=controller)
    assert row['target'] == r'C:\Example\fixture.exe'
    assert 'hidden-value' not in json.dumps(row)
    assert row['allowed'] == ['start']


@pytest.mark.parametrize('field,value', [('fingerprint', 'changed'), ('state', 4), ('pid', 2000), ('created', 999.0)])
def test_changed_service_review_cannot_mutate(tmp_path, field, value):
    controller = Controller()
    reviewed = review_service('FixtureService', controller=controller)
    controller.row[field] = value
    journal = tmp_path / 'actions.jsonl'
    with pytest.raises(ValueError, match='changed'):
        recorded_service_action(reviewed, 'start', controller=controller, journal=journal)
    assert not controller.calls and not journal.exists()


def test_durable_service_intent_precedes_action_and_omits_arguments(tmp_path):
    controller = Controller()
    reviewed = review_service('FixtureService', controller=controller)
    journal = tmp_path / 'actions.jsonl'
    controller.before_action = lambda: (json.loads(journal.read_text().splitlines()[0])['state'] == 'requested') or pytest.fail('No durable intent')
    outcome = recorded_service_action(reviewed, 'start', controller=controller, journal=journal)
    assert outcome['state'] == 'running' and controller.calls == ['start']
    assert [json.loads(row)['state'] for row in journal.read_text().splitlines()] == ['requested', 'running']
    assert 'hidden-value' not in journal.read_text()


def test_service_journal_failure_prevents_action(tmp_path):
    controller = Controller()
    reviewed = review_service('FixtureService', controller=controller)
    with pytest.raises(OSError):
        recorded_service_action(reviewed, 'start', controller=controller, journal=tmp_path)
    assert not controller.calls


def running_controller():
    controller = Controller()
    controller.row.update(state=4, pid=1234, created=1000.0)
    return controller


@pytest.mark.parametrize('critical', [True, None])
def test_critical_or_unknown_service_process_is_protected(tmp_path, critical):
    controller = running_controller()
    reviewed = review_service('FixtureService', controller=controller)
    with pytest.raises(ValueError, match='critical'):
        recorded_service_action(reviewed, 'stop', controller=controller, journal=tmp_path / 'actions.jsonl',
                                critical_check=lambda pid: critical)
    assert not controller.calls


def test_new_active_dependent_blocks_stop_without_stopping_dependents(tmp_path):
    controller = running_controller()
    reviewed = review_service('FixtureService', controller=controller)
    controller.row['active_dependents'] = ['DependentService']
    with pytest.raises(ValueError, match='dependent'):
        recorded_service_action(reviewed, 'stop', controller=controller, journal=tmp_path / 'actions.jsonl',
                                critical_check=lambda pid: False)
    assert not controller.calls


def test_cancelled_restart_does_not_restart_stopped_service(tmp_path):
    controller = running_controller()
    reviewed = review_service('FixtureService', controller=controller)
    cancel = threading.Event()
    controller.on_stop = cancel.set
    outcome = recorded_service_action(reviewed, 'restart', controller=controller, cancel=cancel,
        journal=tmp_path / 'actions.jsonl', critical_check=lambda pid: False)
    assert outcome['state'] == 'stopped' and controller.calls == ['stop']


def test_timeout_reports_requested_without_claiming_running(tmp_path):
    controller = Controller()
    controller.transition = False
    reviewed = review_service('FixtureService', controller=controller)
    ticks = iter([0.0, 2.0])
    outcome = recorded_service_action(reviewed, 'start', controller=controller,
        journal=tmp_path / 'actions.jsonl', timeout=1, clock=lambda: next(ticks), sleep=lambda _: None)
    assert outcome['state'] == 'requested' and controller.calls == ['start']


def test_post_action_journal_failure_keeps_real_outcome(tmp_path, monkeypatch):
    import foundry_monitor.service_control as service
    controller = Controller()
    reviewed = review_service('FixtureService', controller=controller)
    real_sync = service.os.fsync
    writes = []
    def sync(handle):
        writes.append(handle)
        if len(writes) == 2:
            raise OSError('Disk became read-only')
        real_sync(handle)
    monkeypatch.setattr(service.os, 'fsync', sync)
    outcome = recorded_service_action(reviewed, 'start', controller=controller, journal=tmp_path / 'actions.jsonl')
    assert outcome['state'] == 'running' and outcome['record_warning']


def test_restart_failure_explicitly_preserves_the_completed_stop(tmp_path):
    controller = running_controller()
    reviewed = review_service('FixtureService', controller=controller)
    def fail_start():
        raise OSError('Service could not start')
    controller.start = fail_start
    journal = tmp_path / 'actions.jsonl'
    with pytest.raises(RuntimeError, match='after requesting stop.*not rolled back'):
        recorded_service_action(reviewed, 'restart', controller=controller,
            journal=journal, critical_check=lambda pid: False)
    assert controller.calls == ['stop'] and controller.row['state'] == 1
    records = [json.loads(line) for line in journal.read_text().splitlines()]
    assert records[-1]['state'] == 'failed' and records[-1]['requests_sent'] == ['stop']
    assert records[0]['reviewed_pid'] == 1234 and records[0]['reviewed_process_created'] == 1000.0


def test_network_ipv6_and_cancellation_are_explicit():
    def address(ip, port):
        return SimpleNamespace(ip=ip, port=port)
    item = SimpleNamespace(laddr=address('::1', 8080), raddr=(), type=socket.SOCK_STREAM,
                           family=socket.AF_INET6, status='LISTEN', pid=44)
    provider = SimpleNamespace(net_connections=lambda **_: [item, item])
    data = system.network_connections(provider=provider, limit=1)
    assert data['rows'][0]['local'] == '[::1]:8080' and data['rows'][0]['pid'] == 44
    assert data['partial'] and len(data['rows']) == 1


def test_machine_journal_never_reads_message_inserts_or_security_log(monkeypatch):
    class Event:
        EventID = 7045
        TimeGenerated = datetime(2026, 11, 3)
        SourceName = 'Service Control Manager'
        EventType = 4
        RecordNumber = 3
        @property
        def StringInserts(self):
            raise AssertionError('Arbitrary event message contents must not be read.')
    opened = []
    api = SimpleNamespace(OpenEventLog=lambda server, name: opened.append(name) or 1,
        ReadEventLog=lambda *args: [Event()], CloseEventLog=lambda handle: None,
        EVENTLOG_BACKWARDS_READ=1, EVENTLOG_SEQUENTIAL_READ=2)
    monkeypatch.setitem(sys.modules, 'win32evtlog', api)
    data = system.machine_journal(limit=1)
    assert opened == ['System'] and data['rows'][0]['name'] == 'Service installed'


def test_service_fixture_refuses_owner_host_before_writes(tmp_path, monkeypatch):
    from foundry_monitor import acceptance_guard
    from foundry_monitor.system_acceptance import run_system_acceptance
    def refuse(report):
        raise PermissionError('Not a prepared Sandbox')
    monkeypatch.setattr(acceptance_guard, 'sandbox_manifest', refuse)
    with pytest.raises(PermissionError):
        run_system_acceptance(tmp_path / 'never.json')
    assert list(tmp_path.iterdir()) == []


@pytest.fixture
def workspace():
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    from final_zero.widgets import apply_theme
    from foundry_monitor.system_panel import SystemWorkspace, VIEWS
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    queries = {key: lambda cancel: system.result([]) for key in VIEWS}
    panel = SystemWorkspace(queries=queries, include_extras=False)
    yield panel, app
    panel.worker.active = ''
    panel.shutdown()
    if panel.worker.thread is not None:
        panel.worker.thread.join(timeout=1)
    panel.close()
    # QObject signal cycles can retain closed fixtures until interpreter exit.
    # Destroy native children while QApplication and its platform still exist.
    panel.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def wait(app, condition):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        app.processEvents()
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError('UI worker did not complete.')


def test_partial_and_unavailable_service_inventory_are_visible(workspace):
    panel, _ = workspace
    row = {'name': 'Example', 'state': 'running', 'pid': None, 'target': 'Unavailable'}
    panel._completed('services', system.result([row], ['One configuration unavailable.']), '')
    assert 'PARTIAL' in panel.pages['services'].status.text()
    assert panel.pages['services'].model.rows[0]['pid'] == 'Unavailable'
    panel._completed('services', system.result([], ['Access denied']), '')
    assert 'UNAVAILABLE' in panel.pages['services'].status.text()


def test_refresh_failure_marks_previous_records_stale(workspace):
    panel, _ = workspace
    panel._completed('services', system.result([{'name': 'Example', 'state': 'running'}]), '')
    panel._completed('services', None, 'Access denied')
    assert len(panel.pages['services'].model.rows) == 1
    assert 'STALE' in panel.pages['services'].status.text()


def test_service_ui_reviews_then_runs_once_and_refreshes(workspace, monkeypatch):
    panel, app = workspace
    controller = Controller()
    panel.reviewer = lambda name: review_service(name, controller=controller)
    calls = []
    panel.action = lambda reviewed, action, cancel: calls.append(action) or {'message': 'Started', 'state': 'running'}
    monkeypatch.setattr(panel, '_confirm_service', lambda review, action: True)
    panel._completed('services', system.result([{'name': 'FixtureService', 'state': 'stopped', 'pid': 0}]), '')
    page = panel.pages['services']
    page.table.selectRow(0)
    assert page.service_buttons['start'].isEnabled()
    page.service_buttons['start'].click()
    wait(app, lambda: calls and not panel.worker.active)
    assert calls == ['start'] and panel.last_service_outcome == 'Started'


def test_shutdown_cannot_discard_an_active_service_action(workspace):
    panel, _ = workspace
    panel.worker.active = 'service-action'
    assert panel.has_pending_action() and not panel.shutdown()
    assert not panel.closed and not panel.worker.cancel.is_set()
    panel.worker.active = ''
    assert panel.shutdown()


def test_service_confirmation_reserves_worker_during_nested_event_loop(workspace, monkeypatch):
    from PySide6.QtCore import QEventLoop, QTimer
    panel, app = workspace
    controller = Controller()
    panel.reviewer = lambda name: review_service(name, controller=controller)
    calls, inside = [], {}
    panel.action = lambda reviewed, action, cancel: calls.append(action) or {'message': 'Started', 'state': 'running'}
    monkeypatch.setattr(panel, 'isVisible', lambda: True)
    def confirm(reviewed, action):
        loop = QEventLoop()
        def nested_refresh():
            panel._auto_refresh()
            panel.refresh('adapters')
            panel._review_service('start')
            panel._update_age()
            inside.update(active=panel.worker.active, reserved=panel.pending_service_action,
                refresh_enabled=panel.pages['services'].refresh_btn.isEnabled(),
                action_enabled=panel.pages['services'].service_buttons['start'].isEnabled())
            loop.quit()
        QTimer.singleShot(0, nested_refresh)
        loop.exec()
        return True
    monkeypatch.setattr(panel, '_confirm_service', confirm)
    panel._completed('services', system.result([{'name': 'FixtureService', 'state': 'stopped', 'pid': 0}]), '')
    panel.pages['services'].table.selectRow(0)
    panel._review_service('start')
    wait(app, lambda: calls and not panel.worker.active)
    assert inside == {'active': '', 'reserved': 'start', 'refresh_enabled': False, 'action_enabled': False}
    assert calls == ['start'] and panel.pending_service_action is None
    assert panel.last_service_outcome == 'Started'


def test_rejected_service_submission_never_claims_working(workspace, monkeypatch):
    panel, _ = workspace
    reviewed = review_service('FixtureService', controller=Controller())
    panel.pending_service_action = 'start'
    monkeypatch.setattr(panel, '_confirm_service', lambda *args: True)
    monkeypatch.setattr(panel.worker, 'submit', lambda *args: False)
    panel._completed('service-review', reviewed, '')
    assert panel.pending_service_action is None
    assert panel.pages['services'].status.text().startswith('NOT STARTED')
    assert not panel.has_pending_action()


def test_shutdown_during_review_prevents_later_confirmed_action(workspace, monkeypatch):
    panel, _ = workspace
    reviewed = review_service('FixtureService', controller=Controller())
    panel.pending_service_action = 'start'
    calls = []
    panel.action = lambda *args, **kwargs: calls.append('unexpected')
    def confirm(*args):
        assert not panel.has_pending_action()
        assert panel.shutdown()
        return True
    monkeypatch.setattr(panel, '_confirm_service', confirm)
    panel._completed('service-review', reviewed, '')
    assert panel.closed and not calls and not panel.worker.active
    assert panel.pending_service_action is None


def test_system_pid_columns_sort_numerically_and_keep_unavailable_explicit(workspace):
    from PySide6.QtCore import Qt
    panel, app = workspace
    panel._completed('services', system.result([
        {'name': 'Ten', 'state': 'running', 'pid': 10},
        {'name': 'Two', 'state': 'running', 'pid': 2},
        {'name': 'Unknown', 'state': 'running', 'pid': None},
    ]), '')
    page = panel.pages['services']
    page.table.sortByColumn(4, Qt.SortOrder.AscendingOrder)
    app.processEvents()
    assert [page.proxy.index(i, 4).data() for i in range(3)] == ['2', '10', 'Unavailable']


@pytest.mark.parametrize('failure_stage', ['initialize', 'dispatch', 'searcher', 'count', 'history'])
def test_disabled_windows_update_service_is_explicitly_unavailable(monkeypatch, failure_stage):
    pythoncom = pytest.importorskip('pythoncom')
    client = pytest.importorskip('win32com.client')
    lifecycle = []
    error = pythoncom.com_error(-2147352567, 'Exception occurred.',
        (0, None, 'The service cannot be started because it is disabled.', None, 0, -2147023838), None)
    def stage(name, value=None):
        if failure_stage == name:
            raise error
        return value
    def initialize():
        stage('initialize')
        lifecycle.append('initialized')
    searcher = SimpleNamespace(GetTotalHistoryCount=lambda: stage('count', 1),
                               QueryHistory=lambda *args: stage('history', []))
    session = SimpleNamespace(CreateUpdateSearcher=lambda: stage('searcher', searcher))
    monkeypatch.setattr(pythoncom, 'CoInitialize', initialize)
    monkeypatch.setattr(pythoncom, 'CoUninitialize', lambda: lifecycle.append('closed'))
    monkeypatch.setattr(client, 'Dispatch', lambda name: stage('dispatch', session))
    data = system.update_history()
    assert data['rows'] == [] and data['partial'] and data['unavailable'] == 1
    assert 'disabled' in data['warnings'][0] and '0x80070422' in data['warnings'][0]
    assert lifecycle == ([] if failure_stage == 'initialize' else ['initialized', 'closed'])


def test_update_history_distinguishes_empty_success_from_partial_failure(monkeypatch):
    pythoncom = pytest.importorskip('pythoncom')
    client = pytest.importorskip('win32com.client')
    lifecycle = []
    searcher = SimpleNamespace(GetTotalHistoryCount=lambda: 0)
    session = SimpleNamespace(CreateUpdateSearcher=lambda: searcher)
    monkeypatch.setattr(pythoncom, 'CoInitialize', lambda: lifecycle.append('initialized'))
    monkeypatch.setattr(pythoncom, 'CoUninitialize', lambda: lifecycle.append('closed'))
    monkeypatch.setattr(client, 'Dispatch', lambda name: session)
    empty = system.update_history()
    assert empty['rows'] == [] and not empty['partial'] and empty['warnings'] == [] and empty['unavailable'] == 0
    searcher.GetTotalHistoryCount = lambda: 2
    def history(*args):
        yield SimpleNamespace(Title='Fixture update', Date='2026-01-01', Operation=1, ResultCode=2, HResult=0)
        raise pythoncom.com_error(-2147024891, 'Access denied', None, None)
    searcher.QueryHistory = history
    partial = system.update_history()
    assert len(partial['rows']) == 1 and partial['partial'] and partial['unavailable'] == 1
    assert partial['rows'][0]['name'] == 'Fixture update'
    assert '0x80070005' in partial['warnings'][0]
    assert lifecycle == ['initialized', 'closed', 'initialized', 'closed']

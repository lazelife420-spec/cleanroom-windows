"""Late cleanup intervals must affect the actual native acceptance result."""
import hashlib
import gc
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import weakref
from enum import IntEnum
from types import SimpleNamespace

import pytest

from foundry_monitor.replay_qualification import (
    EventDispatchProbe, ResponsivenessTrace, finalize_responsiveness, source_binding,
)


def fixture_trace():
    clock = [10.0]
    trace = ResponsivenessTrace(clock=lambda: clock[0], utc_clock=lambda: '2026-11-04T00:00:00Z')
    return trace, clock


def test_pending_late_cleanup_gap_replaces_an_earlier_success():
    trace, clock = fixture_trace()
    report = {'ok': True, 'native_exit': 0, 'checks': [{'name': 'native_gui_responsive', 'passed': True}]}
    trace.tick()
    trace.phase('shutdown_wait_for_owned_work')
    clock[0] += 9.49  # No heartbeat callback runs before the event loop exits.
    trace.phase('qt_event_loop_returned')
    assert finalize_responsiveness(report, trace, steady_gap_seconds=.03) == 1
    assert report['ok'] is False and report['native_exit'] == 1
    assert report['measurements']['gui_max_gap_ms'] == pytest.approx(9490)
    assert [row for row in report['checks'] if row['name'] == 'native_gui_responsive'] == [
        {'name': 'native_gui_responsive', 'passed': False}]
    assert report['timing']['gui_gap_events'][-1]['source'] == 'final_decision_pending_interval'
    assert report['timing']['events'][-2]['name'] == 'qt_event_loop_returned'


def test_late_heartbeat_remains_failed_even_after_subsequent_fast_ticks():
    trace, clock = fixture_trace()
    clock[0] += .7
    trace.tick()
    clock[0] += .016
    trace.tick()
    result = {'checks': [{'name': 'functional_fixture', 'passed': True}]}
    assert finalize_responsiveness(result, trace) == 1
    assert result['measurements']['gui_max_gap_ms'] == pytest.approx(700)


def test_final_pending_and_decision_share_one_clock_observation():
    values = iter((10.0, 10.1, 10.2, 99.0))
    trace = ResponsivenessTrace(clock=lambda: next(values), utc_clock=lambda: '2026-11-04T00:00:00Z')
    report = {'checks': []}
    assert finalize_responsiveness(report, trace) == 0
    assert report['timing']['pending_interval_ms'] == pytest.approx(200)
    assert report['timing']['pending_interval_ms'] == pytest.approx(report['measurements']['gui_max_gap_ms'])
    # No later reporting-only clock reading was mislabeled as the final sample.
    assert next(values) == 99.0


@pytest.mark.parametrize('gap,steady,expected', [(.499, .249, 0), (.5, .249, 1), (.499, .250, 1)])
def test_existing_full_and_steady_thresholds_stay_strict(gap, steady, expected):
    trace, clock = fixture_trace()
    clock[0] += gap
    report = {'checks': []}
    assert finalize_responsiveness(report, trace, steady_gap_seconds=steady) == expected
    assert report['responsiveness_limits']['full_ms'] == 500
    assert report['responsiveness_limits']['steady_ms'] == 250


def test_phase_and_operation_events_have_names_timestamps_and_bounded_storage():
    trace, clock = fixture_trace()
    trace.phase('deferred_window_cleanup')
    with trace.span('shutdown.fixture', force=True):
        clock[0] += .025
    snapshot = trace.snapshot()
    assert snapshot['events'][-1]['name'] == 'shutdown.fixture'
    assert snapshot['events'][-1]['cost_ms'] == pytest.approx(25)
    assert snapshot['events'][-1]['at_utc'].endswith('Z')
    for index in range(300):
        trace.phase(f'fixture-{index}')
    assert len(trace.snapshot()['events']) == 256
    assert trace.snapshot()['events_dropped'] > 0


def test_source_binding_hashes_executable_bytes_and_loaded_project_code(tmp_path, monkeypatch):
    fixture = tmp_path / 'identity-fixture.bin'
    fixture.write_bytes(b'Owned identity fixture; never executed')
    monkeypatch.setattr(sys, 'executable', str(fixture))
    binding = source_binding()
    assert binding['executable_sha256'] == hashlib.sha256(fixture.read_bytes()).hexdigest()
    assert binding['loaded_code_sha256']['foundry_monitor.replay_qualification']['function_count'] > 0
    assert 'foundry_monitor/replay_qualification.py' in binding['source_sha256']


class _EventKind(IntEnum):
    Timer = 1


class _Event:
    def type(self):
        return _EventKind.Timer


class _PrivateReceiver:
    def objectName(self):
        pytest.fail('Probe inspected Qt text')

    def __repr__(self):
        pytest.fail('Probe inspected a receiver representation')


def event_fixture():
    trace, clock = fixture_trace()
    probe = EventDispatchProbe(trace)
    probe.attached = probe.enabled = True  # Plain collector tests use no Qt app.
    return trace, clock, probe


def test_notify_envelope_preserves_once_return_nested_inclusive_cost_and_plain_active_data():
    trace, clock, probe = event_fixture()
    trace.phase('resume_and_navigation')
    result, calls, active = object(), [], []
    def inner():
        calls.append('inner')
        active.append(probe.watchdog_snapshot(clock[0]))
        clock[0] += .030
        return False
    def outer():
        calls.append('outer')
        clock[0] += .010
        assert probe.dispatch(_PrivateReceiver(), _Event(), inner) is False
        clock[0] += .020
        return result
    assert probe.dispatch(_PrivateReceiver(), _Event(), outer) is result
    assert calls == ['outer', 'inner']
    assert probe.active_event is None
    child, parent = probe.snapshot()['slow_events']
    assert child['cost_ms'] == pytest.approx(30) and parent['cost_ms'] == pytest.approx(60)
    assert child['parent_id'] == parent['event_id'] and (child['depth'], parent['depth']) == (1, 0)
    assert child['duration_semantics'] == parent['duration_semantics'] == 'inclusive'
    assert active[0]['active_event']['event_id'] == child['event_id']
    json.dumps(active)  # No QObject/event references or arbitrary representations.


def test_notify_envelope_preserves_original_exception_and_restores_active_event():
    _trace, clock, probe = event_fixture()
    failure = ValueError('OWNED_PRIVATE_SENTINEL')
    calls = []
    def operation():
        calls.append(True)
        clock[0] += .060
        raise failure
    with pytest.raises(ValueError) as caught:
        probe.dispatch(_PrivateReceiver(), _Event(), operation)
    assert caught.value is failure and calls == [True]
    assert probe.active_event is None and not probe.error_kind
    assert 'OWNED_PRIVATE_SENTINEL' not in json.dumps(probe.snapshot())


def test_notify_bookkeeping_failure_does_not_replace_base_result_or_leak_exception_value():
    _trace, _clock, probe = event_fixture()
    class BrokenEvent:
        def type(self):
            raise ValueError('OWNED_PRIVATE_SENTINEL')
    calls = []
    assert probe.dispatch(_PrivateReceiver(), BrokenEvent(), lambda: calls.append(True) or 17) == 17
    assert calls == [True] and probe.error_kind == 'ValueError' and not probe.enabled
    assert 'OWNED_PRIVATE_SENTINEL' not in json.dumps(probe.snapshot())


def test_notify_and_dispatcher_storage_caps_and_drop_counts(monkeypatch):
    for name, value in [('EVENT_LIMIT', 3), ('AGGREGATE_LIMIT', 2), ('EDGE_LIMIT', 3), ('INTERVAL_LIMIT', 2)]:
        monkeypatch.setattr(EventDispatchProbe, name, value)
    _trace, clock, probe = event_fixture()
    for number in range(8):
        receiver = type('OwnedReceiver' + str(number), (), {})()
        probe._about_to_block()
        probe.dispatch(receiver, _Event(), lambda: clock.__setitem__(0, clock[0]+.060))
        probe._awake()
    data = probe.snapshot()
    assert len(data['slow_events']) == 3 and data['slow_events_dropped'] == 5
    assert len(data['aggregates']) == 2 and data['aggregate_overflow_notifications'] == 6
    assert len(data['dispatcher_edges']) == 3 and data['dispatcher_edges_dropped'] == 13
    assert len(data['slow_intervals']) == 2 and data['slow_intervals_dropped'] == 6
    assert data['max_inclusive_event_ms'] == pytest.approx(60)


def test_notify_recording_threshold_is_phase_specific_without_heartbeat_reset():
    trace, clock, probe = event_fixture()
    probe.dispatch(_PrivateReceiver(), _Event(), lambda: clock.__setitem__(0, clock[0]+.030))
    assert not probe.slow_events
    trace.phase('resume_and_navigation')
    probe.dispatch(_PrivateReceiver(), _Event(), lambda: clock.__setitem__(0, clock[0]+.030))
    assert len(probe.slow_events) == 1 and probe.slow_events[0]['threshold_ms'] == 20
    assert trace.last_tick == 10.0 and trace.ticks == 0


def test_receiver_role_registry_is_weak_bounded_and_reclaims_dead_wrappers(monkeypatch):
    from PySide6.QtCore import QObject
    from shiboken6 import delete
    _trace, _clock, probe = event_fixture()
    monkeypatch.setattr(probe, 'ROLE_LIMIT', 2)
    first, second, third = QObject(), QObject(), QObject()
    first.setObjectName('OWNED_PRIVATE_SENTINEL')
    assert probe.register_role(first, 'system.services.refresh')
    assert probe.register_role(second, 'system.services.cancel')
    assert not probe.register_role(third, 'system.drivers.refresh')
    reference = weakref.ref(first)
    del first
    gc.collect()
    assert reference() is None  # The registry cannot extend QObject lifetime.
    assert probe.register_role(third, 'system.drivers.refresh')
    delete(second)  # The Python wrapper survives while its native object does not.
    assert probe.receiver_role(second) == ''
    assert probe.receiver_role(third) == 'system.drivers.refresh'
    registry = probe.snapshot()['role_registry']
    assert registry['entries'] == 1 and registry['registrations'] == 3
    assert registry['invalidated'] == 2 and registry['dropped'] == 1
    assert 'OWNED_PRIVATE_SENTINEL' not in json.dumps(probe.snapshot())


def test_receiver_roles_reject_nonstatic_values_and_validate_reference_identity():
    from PySide6.QtCore import QObject
    _trace, clock, probe = event_fixture()
    original, replacement = QObject(), QObject()
    with pytest.raises(ValueError, match='approved static'):
        probe.register_role(original, 'OWNED_PRIVATE_SENTINEL')
    probe.register_role(original, 'system.services.refresh')
    # Simulate a stale internal lookup key without depending on CPython ID reuse.
    probe._roles[id(replacement)] = (weakref.ref(original), 'system.services.refresh')
    assert probe.receiver_role(replacement) == ''
    probe.dispatch(replacement, _Event(), lambda: clock.__setitem__(0, clock[0]+.060))
    assert probe.snapshot()['slow_events'][-1]['receiver_role'] == ''
    assert 'OWNED_PRIVATE_SENTINEL' not in json.dumps(probe.snapshot())


def test_role_mapping_visits_only_explicit_controls_and_preserves_role_after_disposal():
    from PySide6.QtCore import QObject
    from shiboken6 import delete
    _trace, clock, probe = event_fixture()
    class NoPrivateReads(QObject):
        def objectName(self):
            pytest.fail('Role registration inspected private Qt text')
    class OwnedTable(NoPrivateReads):
        def __init__(self):
            super().__init__()
            self.owned_viewport = NoPrivateReads()
        def viewport(self):
            return self.owned_viewport
    window, system = NoPrivateReads(), NoPrivateReads()
    refresh, table = NoPrivateReads(), OwnedTable()
    system.pages = {'services': SimpleNamespace(refresh_btn=refresh, table=table),
                    'OWNED_PRIVATE_SENTINEL': object()}
    window.system_workspace = system
    probe.register_window_roles(window)
    assert not probe.error_kind
    assert probe.receiver_role(table) == 'system.services.table'
    assert probe.receiver_role(table.viewport()) == 'system.services.viewport'
    def operation():
        delete(refresh)
        clock[0] += .060
    probe.dispatch(refresh, _Event(), operation)
    data = probe.snapshot()
    assert data['slow_events'][-1]['receiver_role'] == 'system.services.refresh'
    assert data['aggregates'][-1]['receiver_role'] == 'system.services.refresh'
    assert 'OWNED_PRIVATE_SENTINEL' not in json.dumps(data)


def test_foreign_thread_dispatch_bypasses_probe_and_cannot_register_roles():
    from PySide6.QtCore import QObject
    _trace, _clock, probe = event_fixture()
    receiver, results = QObject(), []
    def work():
        try:
            probe.register_role(receiver, 'system.services.refresh')
        except RuntimeError:
            results.append('registration refused')
        results.append(probe.dispatch(receiver, _Event(), lambda: 'base result'))
    child = threading.Thread(target=work)
    child.start()
    child.join(3)
    assert not child.is_alive() and results == ['registration refused', 'base result']
    assert probe.event_count == 0 and not probe._roles


def test_importing_qa_helpers_does_not_instrument_an_ordinary_qapplication(tmp_path):
    program = r'''
from PySide6.QtCore import QObject,QEvent
from PySide6.QtWidgets import QApplication
original=QApplication.notify
from foundry_monitor import replay_qualification
app=QApplication([])
assert QApplication.notify is original
assert type(app) is QApplication
assert not hasattr(app,'_replay_notify_supported')
assert not hasattr(app,'_replay_event_probe')
receiver=QObject()
assert isinstance(app.notify(receiver,QEvent(QEvent.Type.User)),bool)
print('Ordinary QApplication remains uninstrumented.')
'''
    child = subprocess.run([sys.executable, '-B', '-c', program], cwd=Path(__file__).resolve().parents[1],
                           env=dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONDONTWRITEBYTECODE='1'),
                           capture_output=True, text=True, timeout=10)
    assert child.returncode == 0, child.stderr
    assert 'Ordinary QApplication remains uninstrumented.' in child.stdout


def test_native_exit_cannot_pass_a_gap_in_actual_deferred_qt_destruction(tmp_path):
    """Only an inert offscreen QWidget is created; no MonitorWindow or collector."""
    report = tmp_path / 'late-deferred-gap.json'
    program = r'''
import json,sys,time
from PySide6.QtCore import QObject,QTimer
from PySide6.QtWidgets import QWidget
from foundry_monitor.replay_qualification import EventDispatchProbe,ResponsivenessTrace,finalize_responsiveness,qualified_application
app=qualified_application([])
app.setQuitOnLastWindowClosed(False)
trace=ResponsivenessTrace()
probe=EventDispatchProbe(trace)
probe.attach(app)
beat=QTimer()
beat.setInterval(16)
beat.timeout.connect(trace.tick)
beat.start()
window=QWidget()
owned_child=QObject(window)
probe.register_role(window,'main.window')
probe.register_role(owned_child,'main.inspect')
window.show()
result={'checks':[{'name':'functional_fixture','passed':True},{'name':'native_gui_responsive','passed':True}]}
def destroyed():
    trace.phase('fixture_parent_destroyed_signal')
    QTimer.singleShot(0,app.quit)
def child_destroyed():
    trace.phase('fixture_deferred_child_destruction')
    time.sleep(.6)
window.destroyed.connect(destroyed)
owned_child.destroyed.connect(child_destroyed)
QTimer.singleShot(40,window.deleteLater)
app.exec()
trace.phase('qt_event_loop_returned')
beat.stop()
probe.detach()
result['qt_event_diagnostics']=probe.snapshot()
code=finalize_responsiveness(result,trace,steady_gap_seconds=.016)
with open(sys.argv[1],'x',encoding='utf-8') as stream:
    json.dump(result,stream)
raise SystemExit(code)
'''
    root = Path(__file__).resolve().parents[1]
    child = subprocess.run([sys.executable, '-B', '-c', program, str(report)], cwd=root,
                           env=dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONDONTWRITEBYTECODE='1'),
                           capture_output=True, text=True, timeout=10)
    assert child.returncode == 1, child.stderr
    result = json.loads(report.read_text())
    assert result['ok'] is False and result['native_exit'] == 1
    assert result['measurements']['gui_max_gap_ms'] >= 600
    names = [row['name'] for row in result['timing']['events']]
    assert names.index('fixture_parent_destroyed_signal') < names.index('fixture_deferred_child_destruction')
    assert names.index('fixture_deferred_child_destruction') < names.index('qt_event_loop_returned')
    diagnostics = result['qt_event_diagnostics']
    assert diagnostics['attached'] and not diagnostics['error_kind']
    assert any(row['event_name'] == 'DeferredDelete' and row['cost_ms'] >= 600 and row['receiver_role'] == 'main.window'
               for row in diagnostics['slow_events'])
    assert any(row['event_name'] == 'Show' and row['receiver_role'] == 'main.window' for row in diagnostics['aggregates'])



@pytest.mark.parametrize('arguments', [[], ['--state-replay-test', 'unused.json'], ['--smoke-test', 'unused.json']])
def test_plain_qt_option_is_rejected_outside_recovery_qa(arguments):
    from foundry_monitor.app import _main
    with pytest.raises(SystemExit) as error:
        _main(['--state-replay-plain-qt', *arguments])
    assert error.value.code == 2


@pytest.mark.parametrize('plain', [False, True])
def test_recovery_cli_routes_the_explicit_qt_control_without_changing_workload(monkeypatch, tmp_path, plain):
    from foundry_monitor.app import _main
    calls = []
    def run(mode, path, **options):
        calls.append((mode, path, options))
        return 73
    monkeypatch.setitem(sys.modules, 'foundry_monitor.replay_recovery_qa', SimpleNamespace(run=run))
    report = tmp_path/'unexecuted.json'
    arguments = (['--state-replay-plain-qt'] if plain else []) + ['--state-replay-recovery-test', 'maximum', str(report)]
    assert _main(arguments) == 73
    assert calls == [('maximum', report, {'plain_qt': plain})]
    assert not report.exists()


@pytest.mark.parametrize('existing_plain,requested_plain', [(False, False), (True, True), (False, True), (True, False)])
def test_recovery_qapplication_control_is_real_and_conflicting_reuse_is_refused(existing_plain, requested_plain):
    program = r'''
import sys
from PySide6.QtWidgets import QApplication
from foundry_monitor.replay_qualification import qualified_application
from foundry_monitor.replay_recovery_qa import recovery_application
existing_plain,requested_plain=(value=='1' for value in sys.argv[1:])
app=QApplication([]) if existing_plain else qualified_application([])
try:
    result=recovery_application([],plain_qt=requested_plain)
except RuntimeError:
    assert existing_plain != requested_plain
else:
    assert existing_plain == requested_plain and result is app
    if requested_plain:
        assert type(app) is QApplication and not hasattr(app,'_replay_notify_supported')
    else:
        assert type(app) is not QApplication and type(app).__dict__['_replay_notify_supported'] is True
'''
    child = subprocess.run([sys.executable, '-B', '-c', program, str(int(existing_plain)), str(int(requested_plain))],
        cwd=Path(__file__).resolve().parents[1],
        env=dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONDONTWRITEBYTECODE='1'),
        capture_output=True, text=True, timeout=10)
    assert child.returncode == 0, child.stderr


def test_maximum_worker_stages_are_bounded_plain_metadata_with_no_heartbeat_reset():
    from foundry_monitor.replay_recovery_qa import MaximumWorkerStages, MAXIMUM_WORKER_STAGE_NAMES
    trace, clock = fixture_trace()
    stages = MaximumWorkerStages(trace)
    for name in MAXIMUM_WORKER_STAGE_NAMES:
        with stages.span(name):
            clock[0] += .025
            active = trace.worker_stage_snapshot(clock[0])
            assert active['name'] == name and active['elapsed_ms'] == pytest.approx(25)
    snapshot = stages.snapshot()
    assert [row['name'] for row in snapshot['records']] == list(MAXIMUM_WORKER_STAGE_NAMES)
    assert snapshot['complete'] is True and snapshot['completed'] == 4
    assert all(row['cost_ms'] == pytest.approx(25) for row in snapshot['records'])
    assert trace.worker_stage is None and trace.last_tick == 10.0 and trace.ticks == 0
    for _ in range(12):
        with stages.span(MAXIMUM_WORKER_STAGE_NAMES[0]):
            pass
    assert stages.snapshot()['capacity'] == len(stages.snapshot()['records']) == 8
    assert stages.snapshot()['dropped'] == 8
    assert stages.snapshot()['complete'] is False
    json.dumps(snapshot)


def test_maximum_worker_stage_failure_preserves_exception_without_private_values():
    from foundry_monitor.replay_recovery_qa import MaximumWorkerStages
    trace, _clock = fixture_trace()
    stages = MaximumWorkerStages(trace)
    failure = ValueError('OWNED_PRIVATE_SENTINEL')
    with pytest.raises(ValueError) as caught:
        with stages.span('capture_materialize'):
            raise failure
    assert caught.value is failure and trace.worker_stage is None
    snapshot = stages.snapshot()
    assert snapshot['records'][0]['status'] == 'error'
    assert snapshot['complete'] is False and snapshot['completed'] == 1
    assert snapshot['records'][0]['error_kind'] == 'ValueError'
    assert 'OWNED_PRIVATE_SENTINEL' not in json.dumps(snapshot)

import json
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from foundry_monitor import runtime_gate


@pytest.mark.skipif(os.name != 'nt', reason='Windows native HWND visibility')
def test_native_visibility_keeps_pointer_width_and_checks_actual_window_state():
    api = runtime_gate._is_window_visible_api()
    assert api.argtypes == [wintypes.HWND] and api.restype is wintypes.BOOL
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    desktop = user32.GetDesktopWindow
    desktop.argtypes, desktop.restype = [], wintypes.HWND
    class Window:
        def __init__(self, identifier): self.identifier = identifier
        def winId(self): return self.identifier
    assert runtime_gate.native_window_visible(Window(desktop()))
    assert not runtime_gate.native_window_visible(Window(0))


@pytest.mark.skipif(os.name != 'nt', reason='Windows native HWND visibility')
def test_native_visibility_does_not_substitute_qt_logical_state(monkeypatch):
    handles = []
    monkeypatch.setattr(runtime_gate, '_is_window_visible_api', lambda: lambda handle: handles.append(handle) or 0)
    class Window:
        def winId(self): return 0x123456789ABC
        def isVisible(self): return True
    assert not runtime_gate.native_window_visible(Window())
    assert handles == [0x123456789ABC]


def test_guest_runtime_guard_precedes_all_output_and_workload(monkeypatch, tmp_path):
    def refuse(report):
        raise PermissionError('Not the prepared guest')
    monkeypatch.setattr('foundry_monitor.acceptance_guard.sandbox_manifest', refuse)
    monkeypatch.setattr(runtime_gate, 'main', lambda *args: pytest.fail('Workload must not start'))
    with pytest.raises(PermissionError):
        runtime_gate.run_runtime_acceptance(tmp_path / 'report.json')
    assert not list(tmp_path.iterdir())


def test_guest_runtime_refuses_source_before_output(monkeypatch, tmp_path):
    report = tmp_path / 'report.json'
    monkeypatch.setattr('foundry_monitor.acceptance_guard.sandbox_manifest', lambda path: (tmp_path, report))
    monkeypatch.setattr(runtime_gate.sys, 'frozen', False, raising=False)
    with pytest.raises(PermissionError):
        runtime_gate.run_runtime_acceptance(report)
    assert not list(tmp_path.iterdir())


def test_guest_runtime_copies_result_and_only_capture_metadata(monkeypatch, tmp_path):
    report = tmp_path / 'report.json'
    monkeypatch.setattr('foundry_monitor.acceptance_guard.sandbox_manifest', lambda path: (tmp_path, report))
    monkeypatch.setattr(runtime_gate.sys, 'frozen', True, raising=False)
    def workload(argv):
        assert '--device-channels' in argv and argv[argv.index('--seconds') + 1] == '120'
        output = Path(argv[argv.index('--output') + 1])
        output.mkdir()
        (output / 'runtime-performance.json').write_text(json.dumps({'ok': True, 'checks': [{'name': 'native', 'passed': True}]}))
        (output / 'performance.png').write_bytes(b'owned-capture-fixture')
        return 0
    monkeypatch.setattr(runtime_gate, 'main', workload)
    assert runtime_gate.run_runtime_acceptance(report) == 0
    result = json.loads(report.read_text())
    assert result['packaged'] and result['ok'] and result['capture_metadata']['bytes'] == 21
    assert len(result['capture_metadata']['sha256']) == 64
    assert report.with_suffix('.png').read_bytes() == b'owned-capture-fixture'
    assert 'bare-metal' in result['scope']
    assert 'owned-capture-fixture' not in report.read_text()


def test_guest_runtime_preserves_failed_workload(monkeypatch, tmp_path):
    report = tmp_path / 'report.json'
    monkeypatch.setattr('foundry_monitor.acceptance_guard.sandbox_manifest', lambda path: (tmp_path, report))
    monkeypatch.setattr(runtime_gate.sys, 'frozen', True, raising=False)
    def workload(argv):
        output = Path(argv[argv.index('--output') + 1])
        output.mkdir()
        (output / 'runtime-performance.json').write_text(json.dumps({'ok': False, 'checks': [{'name': 'cpu', 'passed': False}]}))
        return 1
    monkeypatch.setattr(runtime_gate, 'main', workload)
    assert runtime_gate.run_runtime_acceptance(report) == 1
    assert not json.loads(report.read_text())['ok']


def test_diagnostic_dispatch_records_only_bounded_type_metadata(monkeypatch):
    times = iter((10.0, 10.05, 20.0, 20.001, 30.0, 30.1))
    monkeypatch.setattr(runtime_gate.time, 'monotonic', lambda: next(times))
    class Base:
        def notify(self, receiver, event): return 'delivered'
    class Receiver:
        def objectName(self): pytest.fail('Do not read receiver content')
    class Event:
        def type(self): return 12
    events = []
    application = runtime_gate._diagnostic_application_class(Base, events, {'name': 'fixture'})()
    assert application.notify(Receiver(), Event()) == 'delivered'
    assert events == [{'event_type': 12, 'receiver_class': 'Receiver', 'milliseconds': 50.0,
                       'monotonic': 10.0, 'phase': 'fixture', 'thread': 'MainThread'}]
    application.notify(Receiver(), Event())
    assert len(events) == 1
    events.extend([{}] * 499)
    application.notify(Receiver(), Event())
    assert len(events) == 500


def test_phase_end_counts_stall_before_overdue_heartbeat_is_delivered():
    delivered = [15.0, 16.0, 17.0]
    gaps = runtime_gate._phase_heartbeat_gaps(delivered, last_beat=100.0, finished_at=100.951)
    assert max(gaps) == pytest.approx(951.0)
    assert max(gaps) >= 250  # The existing GUI responsiveness gate must fail.
    assert delivered == [15.0, 16.0, 17.0]


def test_phase_end_keeps_previously_delivered_stall_and_handles_first_beat_pending():
    assert max(runtime_gate._phase_heartbeat_gaps([951.0], 100.0, 100.016)) == 951.0
    assert runtime_gate._phase_heartbeat_gaps([], 100.0, 100.3) == pytest.approx([300.0])


@pytest.mark.parametrize('now', [102.0, 102.5])
def test_fresh_resource_boundary_rejects_ready_sample_after_deadline(now):
    sample = SimpleNamespace(generation=5)
    assert runtime_gate._resource_boundary_status(sample, 5, 102.0, now) == 'expired'


def test_fresh_resource_boundary_requires_ready_generation_before_deadline():
    assert runtime_gate._resource_boundary_status(None, 5, 102.0, 101.9) == 'waiting'
    assert runtime_gate._resource_boundary_status(SimpleNamespace(generation=4), 5, 102.0, 101.9) == 'waiting'
    assert runtime_gate._resource_boundary_status(SimpleNamespace(generation=5), 5, 102.0, 101.9) == 'ready'

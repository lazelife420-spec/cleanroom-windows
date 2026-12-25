"""Real Qt wiring with explicit, isolated synthetic collection fixtures."""
import os
import threading
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QFileDialog

from foundry_monitor.window import MonitorWindow
from foundry_monitor.replay_storage import load_incident, save_incident
from foundry_monitor.worker import QueryWorker


@pytest.fixture
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    view = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    view.timer.stop()
    view.worker.stop()
    view.tray.sampler.stop()
    yield view
    view.request_quit()
    until = time.monotonic()+4
    while not view._shutdown_complete and time.monotonic() < until:
        app.processEvents()
        time.sleep(.005)
    assert view._shutdown_complete
    view.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def observe(view):
    now = time.monotonic()
    result = {'sampled_at': now, 'logical_cpus': 4, 'rows': [{
        'pid': 12345, 'created': 100.0, 'native_created': 116444737000000000,
        'name': 'fixture.exe', 'ppid': 0, 'cpu_percent': 12., 'rss': 123456,
        'read_bps': 4096., 'write_bps': 0., 'status': 'running',
        'executable': 'C:/private/fixture.exe', 'username': 'excluded', 'identity_available': True}]}
    view._completed('processes', result, '')
    return view.replay.frames[-1]


def wait_io(view):
    until = time.monotonic()+3
    while view.replay_worker.active and time.monotonic() < until:
        QApplication.processEvents()
        time.sleep(.005)
    assert not view.replay_worker.active


def test_primary_overview_and_lazy_live_table(window):
    assert window.tabs.currentWidget() is window.process_page
    window.tabs.setCurrentWidget(window.overview)
    observe(window)
    assert window.rows and not window.model.nodes
    window.tabs.setCurrentWidget(window.process_page)
    assert window.model.nodes
    assert window.select_pid(12345)
    assert window.inspect_button.isEnabled()
    window.cpu_reading.click()
    assert window.tabs.currentWidget() is window.performance_page
    window.focus_pid(12345)
    assert window.tabs.currentWidget() is window.process_page


def test_replay_disables_global_hidden_process_actions(window, monkeypatch):
    observe(window)
    window.focus_pid(12345)
    assert window.dump_action.isEnabled()
    window.tabs.setCurrentWidget(window.overview)
    window.overview.select_frame(window.replay.frames[-1].id)
    called = []
    monkeypatch.setattr(window, 'capture_identity_dump', lambda identity: called.append(identity))
    window.capture_dump()
    window.terminate_selected()
    window.inspect_selected()
    assert not window.dump_action.isEnabled()
    assert not window.terminate_button.isEnabled()
    assert not called and not window._dialogs


def test_telemetry_cannot_overwrite_replay_state(window):
    window.tabs.setCurrentWidget(window.overview)
    chosen = observe(window)
    window.overview.select_frame(chosen.id)
    now = time.monotonic()
    sample = {'sampled_at': now, 'cpu_percent': 20., 'ram_percent': 40.}
    window.tray.latest = sample
    window._telemetry(sample)
    assert window.header_readings.text().startswith('REPLAY')
    assert window.overview.selected_frame_id == chosen.id


def test_pause_discards_inflight_delivery_and_explicit_refresh_stays_paused(window):
    observe(window)
    window.set_paused(True)
    count = len(window.replay.frames)
    observe(window)
    assert len(window.replay.frames) == count
    window._manual_process_refresh = True
    observe(window)
    assert len(window.replay.frames) == count and window.paused
    assert 'LIVE' not in window.overview.view_state.text()


def test_incident_menu_background_roundtrip_and_error_preserve_view(window, tmp_path, monkeypatch):
    chosen = observe(window)
    capture = window.replay.capture(selected_id=chosen.id)
    destination = tmp_path/'evidence.ssincident'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a, **k: (str(destination), ''))
    window.save_incident(capture)
    wait_io(window)
    assert destination.exists() and not window.replay_io_error
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *a, **k: (str(destination), ''))
    window.open_incident()
    wait_io(window)
    assert window.overview.imported
    assert window.overview.selected_data == chosen.decode()
    before = window.overview.selected_data
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *a, **k: (str(tmp_path/'missing.ssincident'), ''))
    window.open_incident()
    wait_io(window)
    assert window.replay_io_error and window.overview.selected_data == before


def test_materialization_and_storage_stay_off_gui_thread(window, tmp_path):
    chosen = observe(window)
    capture = window.replay.capture(selected_id=chosen.id)
    threads = []
    destination = tmp_path/'background.ssincident'
    def operation():
        threads.append(threading.get_ident())
        return save_incident(destination, capture.materialize())
    assert window._replay_io('incident-save', operation)
    assert not window._replay_io('incident-save', operation)
    wait_io(window)
    assert threads == [window.replay_worker.thread.ident]
    assert threads[0] != threading.get_ident()
    assert load_incident(destination)['selected_id'] == chosen.id


def test_retention_is_persisted_in_isolated_profile(window):
    window.overview.retention.setCurrentIndex(window.overview.retention.findData(600))
    assert window.replay.retention_seconds == 600
    window._save_view()
    window.replay.set_retention(60)
    window._restore_view()
    assert window.replay.retention_seconds == 600
    assert window.overview.retention.currentData() == 600


def test_normalization_uses_existing_collection_worker(window, monkeypatch):
    import foundry_monitor.window as module
    original = module.prepare_process
    threads = []
    def prepare(result):
        threads.append(threading.get_ident())
        return original(result)
    monkeypatch.setattr(module, 'prepare_process', prepare)
    monkeypatch.setattr(window.sampler, 'sample', lambda cancel: {
        'sampled_at': time.monotonic(), 'rows': [], 'logical_cpus': 4})
    window.show()
    window.worker = QueryWorker(window)
    window.worker.finished.connect(window._completed)
    window.refresh()
    until = time.monotonic()+3
    while window.worker.active and time.monotonic() < until:
        QApplication.processEvents()
        time.sleep(.005)
    assert not window.worker.active
    assert threads and all(identity != threading.get_ident() for identity in threads)
    assert window.replay.frames and window.replay.frames[-1].stream == 'process'


@pytest.mark.parametrize('action,operation', [('save_incident', 'save_incident'), ('export_incident', 'export_report')])
def test_incident_materialization_and_storage_receive_the_worker_cancel_token(window, tmp_path, monkeypatch, action, operation):
    import foundry_monitor.replay_storage as storage
    calls = []
    destination = tmp_path / 'cancel-token-fixture.json'
    class Capture:
        def materialize(self, *, cancel):
            calls.append(('capture', cancel, threading.get_ident()))
            return {'owned': True}
    def save(path, payload, *, cancel):
        calls.append(('storage', cancel, threading.get_ident()))
        assert payload == {'owned': True}
        return {'path': str(path), 'sha256': 'fixture'}
    monkeypatch.setattr(storage, operation, save)
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a, **k: (str(destination), ''))
    getattr(window, action)(Capture())
    wait_io(window)
    assert [row[0] for row in calls] == ['capture', 'storage']
    assert all(row[1] is window.replay_worker.cancel and row[2] != threading.get_ident() for row in calls)


def test_incident_loader_receives_worker_cancel_token_and_preserves_failed_view(window, tmp_path, monkeypatch):
    import foundry_monitor.replay_storage as storage
    window.tabs.setCurrentWidget(window.overview)
    chosen = observe(window)
    calls = []
    def load(path, *, cancel):
        calls.append((cancel, threading.get_ident()))
        raise InterruptedError('Owned cancellation fixture')
    monkeypatch.setattr(storage, 'load_incident', load)
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *a, **k: (str(tmp_path / 'fixture.json'), ''))
    window.open_incident()
    wait_io(window)
    assert calls[0][0] is window.replay_worker.cancel and calls[0][1] != threading.get_ident()
    assert window.replay_io_error and window.overview.selected_data == chosen.decode()


def test_fresh_system_failure_never_claims_live_and_process_success_cannot_clear_it(window):
    observe(window)
    failed = {'sampled_at': time.monotonic(), 'error': 'Fixture counter failure'}
    window.tray.latest = failed
    window._telemetry(failed)
    assert window.replay.frames[-1].status == 'unavailable'
    assert 'ERROR' in window.overview.collection_state.text()
    assert 'LIVE' not in window.overview.view_state.text()
    observe(window)
    assert 'ERROR' in window.header_readings.text()
    assert 'System collection reported an error' in window.overview.collection_detail.text()
    recovered = {'sampled_at': time.monotonic(), 'cpu_percent': 10., 'ram_percent': 30.}
    window.tray.latest = recovered
    window._telemetry(recovered)
    assert 'LIVE' in window.overview.collection_state.text()


def test_fresh_empty_system_sample_is_explicitly_unavailable(window):
    observe(window)
    missing = {'sampled_at': time.monotonic()}
    window.tray.latest = missing
    window._telemetry(missing)
    assert 'UNAVAILABLE' in window.overview.collection_state.text()
    assert 'LIVE' not in window.header_readings.text()


def test_retention_errors_belong_to_their_stream(window, monkeypatch):
    observe(window)
    original = window.replay.add_system
    def rejected(*args, **kwargs):
        raise ValueError('Fixture rejection')
    monkeypatch.setattr(window.replay, 'add_system', rejected)
    sample = {'sampled_at': time.monotonic(), 'cpu_percent': 10., 'ram_percent': 30.}
    window.tray.latest = sample
    window._telemetry(sample)
    observe(window)
    assert window.replay_errors['system']
    assert 'ERROR' in window.overview.collection_state.text()
    monkeypatch.setattr(window.replay, 'add_system', original)
    window._telemetry(sample)
    assert not window.replay_errors['system']


def test_trace_lock_inspect_in_replay_jumps_and_highlights_generation(window):
    f1 = observe(window)
    assert window.select_pid(12345)
    window.toggle_trace_lock()
    assert window.inspect_replay_button.isEnabled()
    window.inspect_locked_in_replay()
    assert window.tabs.currentWidget() is window.overview
    assert window.overview.selected_frame_id == f1.id
    assert 'TRACE LOCK REPLAY FOCUS' in window.overview.detail.toPlainText()


def test_enable_replay_false_restores_minimal_three_tab_shell(tmp_path):
    app = QApplication.instance() or QApplication([])
    view = MonitorWindow(enable_tray=False, profile_dir=tmp_path, enable_replay=False)
    view.timer.stop()
    view.worker.stop()
    view.tray.sampler.stop()
    try:
        assert view.replay is None
        assert view.replay_worker is None
        assert view.overview is None
        assert view.tabs.count() == 3
        assert view.tabs.currentWidget() is view.process_page
        assert not view.inspect_replay_button.isVisible()
    finally:
        view.request_quit()
        until = time.monotonic() + 4
        while not view._shutdown_complete and time.monotonic() < until:
            app.processEvents()
            time.sleep(.005)
        assert view._shutdown_complete
        view.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

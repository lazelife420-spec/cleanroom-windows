import os
import threading
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QApplication, QLabel

from final_zero.materials import MakerPlaque
from foundry_monitor.window import MonitorWindow
from foundry_monitor.worker import QueryWorker


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def dispose(window):
    """Finish test-owned work, then release native widgets while Qt is alive."""
    window.request_quit()
    deadline = time.monotonic() + 3
    while not window._shutdown_complete and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(.005)
    assert window._shutdown_complete, 'A test left a reviewed action or recording active.'
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def row(pid, created=100):
    return {'pid': pid, 'ppid': 0, 'created': created, 'name': f'Program{pid}',
            'executable': f'C:/Example{pid}/app.exe', 'cpu_percent': 2.0, 'rss': 1024,
            'read_bps': None, 'write_bps': None, 'status': 'running', 'identity_available': True}


def test_selection_survives_refresh_but_not_pid_reuse(app, tmp_path):
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.timer.stop()
    window.worker.stop()
    window.tray.sampler.stop()
    try:
        window._completed('processes', {'rows': [row(100), row(101)], 'sampled_at': time.monotonic(), 'truncated': False}, '')
        window.select_pid(101)
        assert window.selected_row()['pid'] == 101
        window._completed('processes', {'rows': [row(100), row(101)], 'sampled_at': time.monotonic(), 'truncated': False}, '')
        assert window.selected_row()['pid'] == 101
        window._completed('processes', {'rows': [row(100), row(101, 200)], 'sampled_at': time.monotonic(), 'truncated': False}, '')
        assert window.selected_row() is None
        assert not window.terminate_button.isEnabled()
    finally:
        dispose(window)


def test_exact_pid_filter_numeric_sort_and_pause_state(app, tmp_path):
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.timer.stop()
    window.worker.stop()
    window.tray.sampler.stop()
    try:
        records = [dict(row(100), cpu_percent=2.0), dict(row(1100), cpu_percent=20.0)]
        window._completed('processes', {'rows': records, 'sampled_at': time.monotonic(), 'truncated': False}, '')
        window.processes.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        assert window.proxy.index(0, 0).data(Qt.ItemDataRole.UserRole)['pid'] == 1100
        window.search.setText('pid:100')
        assert window.proxy.rowCount() == 1
        assert window.proxy.index(0, 0).data(Qt.ItemDataRole.UserRole)['pid'] == 100
        window.paused = True
        window._health()
        assert 'PAUSED' in window.instrument_status.text()
    finally:
        dispose(window)


def test_background_query_is_bounded_and_can_cancel_without_gui_wait(app):
    worker = QueryWorker()
    entered = threading.Event()
    finished = threading.Event()

    def operation(cancel):
        entered.set()
        cancel.wait(2)
        finished.set()
        return {'cancelled': cancel.is_set()}

    assert worker.submit('lookup', operation)
    assert entered.wait(1)
    assert not worker.submit('another', operation)
    started = time.perf_counter()
    worker.stop()
    assert time.perf_counter() - started < .1
    assert finished.wait(1)
    assert not worker.timer.isActive()


def test_system_pid_focus_and_layout_preferences_are_wired(app, tmp_path):
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.timer.stop()
    window.worker.stop()
    try:
        window._completed('processes', {'rows': [row(123)], 'sampled_at': time.monotonic()}, '')
        window.system_workspace.focusPidRequested.emit(123)
        assert window.tabs.currentIndex() == 0
        assert window.search.text() == 'pid:123'
        assert window.selected_row()['pid'] == 123
        window.layout_mode.setCurrentIndex(1)
        window.interval.setCurrentIndex(2)
        window.column_actions[8].setChecked(True)
    finally:
        dispose(window)
    restored = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    try:
        assert restored.layout_mode.currentIndex() == 1
        assert restored.interval.currentData() == 2000
        assert not restored.processes.isColumnHidden(8)
    finally:
        dispose(restored)


def test_file_lookup_results_survive_background_process_refresh(app, tmp_path):
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.timer.stop()
    window.worker.stop()
    try:
        window._completed('file-search', {'scope': 'Accessible regular files only',
            'inspected': 20, 'unavailable': 2, 'cancelled': False, 'rows': []}, '')
        text = window.detail.toPlainText()
        window._completed('processes', {'rows': [row(10)], 'sampled_at': time.monotonic()}, '')
        assert window.detail.toPlainText() == text
        window.select_pid(10)
        assert 'PID 10' in window.detail.toPlainText()
    finally:
        dispose(window)


def test_tray_pause_and_main_resume_update_every_workspace(app, tmp_path):
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.worker.stop()
    try:
        window.tray.set_paused(True)
        assert window.paused and window.system_workspace.paused
        assert window.pause_button.text() == 'Resume'
        window.pause_button.click()
        assert not window.paused and not window.tray.paused and not window.system_workspace.paused
        assert window.pause_button.text() == 'Pause'
    finally:
        dispose(window)


def test_record_export_buttons_and_shutdown_flush(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from PySide6.QtGui import QCloseEvent
    import csv
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.worker.stop()
    window.timer.stop()
    record_path, export_path = tmp_path / 'record.csv', tmp_path / 'export.csv'
    paths = iter([str(record_path), str(export_path)])
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a, **kw: (next(paths), 'CSV (*.csv)'))
    try:
        window.record_button.click()
        assert window._recording()
        window._completed('processes', {'rows': [row(100)], 'sampled_at': time.monotonic()}, '')
        window.export_button.click()
        window.io_worker.thread.join(2)
        window.io_worker._deliver()
        assert export_path.is_file()
        event = QCloseEvent()
        window.closeEvent(event)
        assert not event.isAccepted()
        assert window.recorder.finished.wait(2)
        assert not window.recorder.error
        assert list(csv.DictReader(record_path.open(encoding='utf-8-sig')))[0]['pid'] == '100'
    finally:
        dispose(window)


def test_close_waits_for_reviewed_action_completion(app, tmp_path):
    from PySide6.QtGui import QCloseEvent
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.worker.stop()
    release = threading.Event()
    try:
        assert window.io_worker.submit('terminate', lambda cancel: (release.wait(2), {'message': 'Fixture completed'})[1])
        event = QCloseEvent()
        window.closeEvent(event)
        assert not event.isAccepted()
        assert not window.io_worker.closed
        release.set()
        window.io_worker.thread.join(2)
        window.io_worker._deliver()
        assert window.system_workspace.extra_pages['session_journal'].writer.finished.wait(2)
        event = QCloseEvent()
        window.closeEvent(event)
        assert event.isAccepted()
        assert window.io_worker.closed
    finally:
        release.set()
        dispose(window)


def test_native_activity_handles_partial_record(app, tmp_path):
    from foundry_monitor.activity import read_activity
    path = tmp_path / 'actions.jsonl'
    path.write_text('{"at":"now","target":{"pid":42},"action":"resume","state":"completed"}\n{"unfinished":', encoding='utf-8')
    rows, status = read_activity(path)
    assert len(rows) == 1 and rows[0]['action'] == 'resume'
    assert '1 incomplete' in status


def test_cached_fallback_is_not_recorded_as_a_fresh_sample(app, tmp_path):
    from foundry_monitor.recording import SessionRecorder
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.worker.stop()
    window.recorder = SessionRecorder(tmp_path / 'samples.csv')
    try:
        window._completed('processes', {'rows': [row(100)], 'sampled_at': time.monotonic(), 'cached': True}, '')
        window.recorder.stop()
        assert window.recorder.finished.wait(2)
        assert window.recorder.rows_written == 0
    finally:
        dispose(window)


def test_hidden_main_window_does_not_poll_processes(app, tmp_path, monkeypatch):
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    calls = []
    monkeypatch.setattr(window.worker, 'submit', lambda *args: calls.append(args[0]))
    try:
        window.refresh()
        assert calls == []
        window.refresh(force=True)
        assert calls == ['processes']
    finally:
        dispose(window)


def test_activity_filters_combine_search_and_do_not_retarget_controls(app, tmp_path):
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.timer.stop()
    window.worker.stop()
    window.tray.sampler.stop()
    try:
        rows = [dict(row(100), cpu_percent=0, read_bps=0, write_bps=0),
                dict(row(101), cpu_percent=15, read_bps=0, write_bps=0),
                dict(row(102), status='stopped')]
        window._completed('processes', {'rows': rows, 'sampled_at': time.monotonic()}, '')
        window.select_pid(100)
        window.activity_buttons['busy'].click()
        assert window.proxy.rowCount() == 1
        assert window.selected_row() is None and not window.terminate_button.isEnabled()
        assert '1 matches / 3 sampled' in window.process_count.text()
        window.search.setText('Program100')
        assert window.proxy.rowCount() == 0 and not window.process_empty.isHidden()
        window.focus_pid(102)
        assert window.proxy.activity == 'all'
        assert window.activity_buttons['all'].isChecked()
        assert window.selected_row()['pid'] == 102
        assert window.process_empty.isHidden()
    finally:
        dispose(window)


def test_header_instruments_navigate_and_paused_stale_colors_are_explicit(app, tmp_path):
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.paused = True
    try:
        now = time.monotonic()
        snapshot = {'sampled_at': now, 'cpu_percent': 75, 'ram_percent': 91}
        window.tray.latest = snapshot
        window._telemetry(snapshot)
        assert window.cpu_reading.property('monitorTone') == 'paused:1'
        window.paused = False
        window._health()
        assert window.cpu_reading.property('monitorTone') == 'warning:1'
        assert window.ram_reading.property('monitorTone') == 'danger:1'
        window.cpu_reading.click()
        assert window.tabs.currentIndex() == 1 and window.performance_page.tabs.currentIndex() == 1
        window.ram_reading.click()
        assert window.performance_page.tabs.currentIndex() == 0
        window.tray.latest = dict(snapshot, sampled_at=now-60)
        window._health()
        assert window.cpu_reading.property('monitorTone') == 'unavailable:1'
        assert window.ram_reading.property('monitorTone') == 'unavailable:1'
    finally:
        dispose(window)


def test_previous_eleven_column_layout_introduces_activity_without_losing_preferences(app, tmp_path):
    import base64
    import json
    from PySide6.QtGui import QStandardItemModel
    from PySide6.QtWidgets import QTreeView
    old = QTreeView()
    old_model = QStandardItemModel(0, 11, old)
    old.setModel(old_model)
    old.setColumnWidth(0, 243)
    old.setColumnHidden(8, True)
    header = base64.b64encode(bytes(old.header().saveState())).decode('ascii')
    (tmp_path/'view-layout.json').write_text(json.dumps({'header': header, 'schema': 1}), encoding='utf-8')
    old.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    try:
        assert window.processes.columnWidth(0) == 243 and window.processes.isColumnHidden(8)
        assert not window.processes.isColumnHidden(11)
        assert window.processes.header().visualIndex(11) == 1
        window.column_actions[11].setChecked(False)
    finally:
        dispose(window)
    restored = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    try:
        assert restored.processes.isColumnHidden(11), 'New-version choice must remain authoritative.'
        assert restored.processes.columnWidth(0) == 243
    finally:
        dispose(restored)


def test_live_activity_change_does_not_retarget_selected_process(app, tmp_path):
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.timer.stop()
    window.worker.stop()
    window.tray.sampler.stop()
    try:
        records = [dict(row(100), cpu_percent=15, read_bps=0, write_bps=0),
                   dict(row(101), cpu_percent=20, read_bps=0, write_bps=0)]
        window._completed('processes', {'rows': records, 'sampled_at': time.monotonic()}, '')
        window.activity_buttons['busy'].click()
        assert window.select_pid(100)
        window._completed('processes', {'rows': [dict(records[0], cpu_percent=0), records[1]],
                                      'sampled_at': time.monotonic()}, '')
        assert window.proxy.rowCount() == 1
        assert window.selected_row() is None
        assert not window.processes.currentIndex().isValid()
        assert not window.terminate_button.isEnabled() and not window.dump_action.isEnabled()
    finally:
        dispose(window)


def test_brand_governance_window_title_and_maker_plaque(app, tmp_path):
    window = MonitorWindow(enable_tray=False, profile_dir=tmp_path)
    window.timer.stop()
    window.worker.stop()
    try:
        assert window.windowTitle() == "Shadow State — The Proof Foundry"
        plaque = window.statusBar().findChild(MakerPlaque)
        assert plaque is not None, "MakerPlaque widget not found in statusBar"
        labels = [lbl.text() for lbl in plaque.findChildren(QLabel)]
        assert "THE PROOF FOUNDRY" in labels, "MakerPlaque must contain 'THE PROOF FOUNDRY' text"
    finally:
        dispose(window)

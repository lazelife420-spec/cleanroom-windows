"""Bounded handle parsing, helper custody and metadata from owned inert children."""
from dataclasses import asdict
import ctypes
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
import time
from uuid import uuid4

import psutil
import pytest

from foundry_monitor import handles
from foundry_monitor.backend import ProcessIdentity, normalized_executable


def entry(pid=100, value=0x40, *, kind=7, obj=0x12345678):
    return handles.ENTRY.pack(obj, pid, value, 0x120196, 0, kind, 3, 0)


def public_row(pid=100, name=''):
    row = handles._public(handles.parse_table(handles.HEADER.pack(1, 0) + entry(pid))[0][0],
                          ProcessIdentity(pid, 100, 'C:/Fixture/owned.exe'))
    row['name'] = name
    return row


def report(path, *messages, tail=b''):
    path.write_bytes(b''.join(json.dumps(message).encode() + b'\n' for message in messages) + tail)
    return path


def test_table_validates_and_filters_without_exposing_native_pointers():
    rows, total = handles.parse_table(handles.HEADER.pack(2, 0) + entry(100) + entry(200), pids={200})
    assert total == 2 and len(rows) == 1 and rows[0]['pid'] == 200
    published = handles._public(rows[0])
    assert '_object' not in published and '305419896' not in json.dumps(published)
    assert published['access'] == '0x00120196'
    assert 'Inherit' in published['attributes'] and 'Protect from close' in published['attributes']


@pytest.mark.parametrize('data', [b'', b'x' * 15, handles.HEADER.pack(2, 0) + entry(),
    handles.HEADER.pack(handles.MAX_TABLE_ROWS + 1, 0), handles.HEADER.pack(1, 0) + entry(2**32),
    handles.HEADER.pack(1, 0) + entry(kind=0)])
def test_table_rejects_truncated_and_unsupported_layouts(data):
    with pytest.raises(ValueError):
        handles.parse_table(data)


def test_unicode_metadata_pointer_is_validated_before_dereference():
    buffer = ctypes.create_string_buffer(64)
    value = 'Owned Event'.encode('utf-16-le')
    struct.pack_into('<HH4xQ', buffer, 0, len(value), len(value), ctypes.addressof(buffer) + 16)
    buffer[16:16 + len(value)] = value
    assert handles._string_from_buffer(buffer, 16 + len(value)) == 'Owned Event'
    for pointer, length in [(1, 4), (ctypes.addressof(buffer) + 63, 4), (ctypes.addressof(buffer) + 16, 3)]:
        struct.pack_into('<HH4xQ', buffer, 0, length, length, pointer)
        with pytest.raises(ValueError):
            handles._string_from_buffer(buffer, 64)


def test_report_keeps_complete_rows_after_timeout_and_skips_trailing_fragment(tmp_path):
    path = report(tmp_path / 'report.jsonl', {'kind': 'inventory', 'rows': [public_row()], 'unavailable': 2},
                  {'kind': 'name', 'index': 0, 'name': 'C:\\Fixture\\owned.txt', 'type': 'File', 'state': 'Named'},
                  tail=b'{"kind":"name","index":')
    result = handles.decode_report(path, query='OWNED', timed_out=True)
    assert len(result['rows']) == 1 and result['named'] == 1
    assert result['timed_out'] and result['partial'] and len(result['warnings']) == 2
    assert handles.decode_report(path, query='different')['rows'] == []


@pytest.mark.parametrize('messages', [
    [{'kind': 'inventory', 'rows': []}, {'kind': 'inventory', 'rows': []}],
    [{'kind': 'name', 'index': -1}], [{'kind': 'complete'}], [{'kind': 'unknown'}], [[]],
    [{'kind': 'inventory', 'rows': [None]}],
    [{'kind': 'inventory', 'rows': [public_row() | {'_object': 123}]}],
])
def test_report_rejects_invalid_structure(tmp_path, messages):
    with pytest.raises(ValueError):
        handles.decode_report(report(tmp_path / 'report.jsonl', *messages))


def test_report_size_is_bounded_before_read(tmp_path, monkeypatch):
    monkeypatch.setattr(handles, 'MAX_REPORT_BYTES', 20)
    path = tmp_path / 'report.jsonl'
    path.write_bytes(b'x' * 21)
    with pytest.raises(ValueError, match='size limit'):
        handles.decode_report(path)


def request_path(tmp_path, monkeypatch, **updates):
    monkeypatch.setattr(handles.tempfile, 'gettempdir', lambda: str(tmp_path))
    directory = tmp_path / ('foundry-handles-' + uuid4().hex)
    directory.mkdir()
    request = {'kind': 'foundry-monitor-handle-query', 'mode': 'process', 'limit': 8000,
               'identity': asdict(ProcessIdentity(100, 10.5, 'C:/Fixture/owned.exe'))}
    request.update(updates)
    path = directory / 'request.json'
    path.write_text(json.dumps(request), encoding='utf-8')
    return path


def test_request_accepts_only_private_bounded_schema(tmp_path, monkeypatch):
    path = request_path(tmp_path, monkeypatch)
    assert handles._request_file(path)['identity']['pid'] == 100
    wrong = tmp_path / 'request.json'
    wrong.write_text('{}')
    with pytest.raises(PermissionError):
        handles._request_file(wrong)


@pytest.mark.parametrize('updates', [{'limit': True}, {'limit': 0}, {'limit': handles.MAX_ROWS + 1},
    {'mode': 'close'}, {'identity': asdict(ProcessIdentity(100, float('nan'), 'C:/Fixture/owned.exe'))},
    {'identity': asdict(ProcessIdentity(100, 10, 'relative.exe'))}, {'mode': 'search'}])
def test_request_rejects_invalid_bounds_and_identity(tmp_path, monkeypatch, updates):
    with pytest.raises(ValueError):
        handles._request_file(request_path(tmp_path, monkeypatch, **updates))


@pytest.mark.parametrize('cancelled', [False, True])
def test_broker_timeout_or_cancel_kills_only_owned_helper_and_cleans_private_directory(tmp_path, monkeypatch, cancelled):
    monkeypatch.setattr(handles.tempfile, 'gettempdir', lambda: str(tmp_path))
    cancel = threading.Event()
    events = []
    class Child:
        def __init__(self, command, **options):
            assert options['creationflags'] & 4  # Starts suspended until job custody.
            self.request = Path(command[-1])
            self.dead = False
            events.append('created-suspended')
            report(self.request.with_name('response.jsonl'), {'kind': 'inventory', 'rows': [public_row()]})
        def poll(self):
            return 1 if self.dead else None
        def kill(self):
            self.dead = True
            events.append('kill-owned')
        def wait(self, **_):
            assert self.dead
            events.append('wait-owned')
    class Job:
        def start(self, child):
            assert events == ['created-suspended']
            events.append('custody-before-resume')
            if cancelled:
                cancel.set()
        def close(self):
            events.append('close-job')
    result = handles._run(query='owned', cancel=cancel, timeout=.1, popen=Child, job_factory=Job)
    assert result['cancelled'] == cancelled and result['timed_out'] != cancelled
    assert result['partial'] and events.count('kill-owned') == 1
    assert events[-1] == 'close-job' and not list(tmp_path.iterdir())


def test_cancelled_or_stale_identity_never_launches_helper(monkeypatch):
    def forbidden(*_, **__):
        raise AssertionError('No helper may launch')
    cancel = threading.Event()
    cancel.set()
    assert handles._run(cancel=cancel, popen=forbidden)['cancelled']
    def stale(identity):
        raise ValueError('Process generation changed')
    monkeypatch.setattr(handles, 'check_identity', stale)
    with pytest.raises(ValueError, match='generation changed'):
        handles._run(ProcessIdentity(100, 20, 'C:/Fixture/owned.exe'), popen=forbidden)
    with pytest.raises(ValueError):
        handles.find_handles('a')
    with pytest.raises(ValueError):
        handles._run(limit=True, popen=forbidden)
    with pytest.raises(ValueError):
        handles._run(timeout=float('nan'), popen=forbidden)


@pytest.mark.skipif(os.name != 'nt', reason='Native Windows handle test on an owned inert fixture only')
def test_owned_child_file_event_and_pipe_handles_without_source_mutation(tmp_path):
    owned_file, ready = tmp_path / 'owned-handle-fixture.txt', tmp_path / 'ready.json'
    event_name = 'Local\\FoundryMonitorOwnedFixture-' + uuid4().hex
    script = '''import ctypes,json,sys,time
from ctypes import wintypes
from pathlib import Path
kernel=ctypes.WinDLL('kernel32',use_last_error=True)
kernel.CreateEventW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.BOOL,wintypes.LPCWSTR]
kernel.CreateEventW.restype=wintypes.HANDLE
held=open(sys.argv[1],'w')
event=kernel.CreateEventW(None,False,False,sys.argv[3])
assert event
Path(sys.argv[2]).write_text(json.dumps({'event':event}))
time.sleep(30)
'''
    child = subprocess.Popen([sys.executable, '-c', script, str(owned_file), str(ready), event_name],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        deadline = time.monotonic() + 8
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(.02)
        assert ready.exists() and child.poll() is None
        process = psutil.Process(child.pid)
        identity = ProcessIdentity(child.pid, process.create_time(), normalized_executable(process.exe()))
        before = process.num_handles()
        result = handles.inspect_handles(identity, timeout=8)
        files = [row for row in result['rows'] if row['type'] == 'File' and row['name'].casefold() == str(owned_file).casefold()]
        assert len(files) == 1 and files[0]['state'] == 'Named'
        assert any(row['type'] == 'Event' and event_name.split('\\')[-1] in row['name'] for row in result['rows'])
        assert any(row['state'] == 'Pipe name omitted' for row in result['rows'])
        assert all(row['pid'] == child.pid and '_object' not in row for row in result['rows'])
        assert all(row['created'] == identity.created and row['executable'] == identity.executable for row in result['rows'])
        assert child.poll() is None and process.num_handles() == before
        with pytest.raises(ValueError):
            handles.inspect_handles(ProcessIdentity(child.pid, identity.created - 1, identity.executable))
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=5)
        child.stdout.close()


@pytest.mark.skipif(os.name != 'nt', reason='Native Windows job custody test on an owned inert child')
def test_native_owned_job_is_installed_before_resume_and_kills_helper_on_close(tmp_path):
    marker = tmp_path / 'ran.txt'
    child = subprocess.Popen([sys.executable, '-c',
        'from pathlib import Path; import sys,time; Path(sys.argv[1]).touch(); time.sleep(30)', str(marker)],
        creationflags=subprocess.CREATE_NO_WINDOW | 4, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    job = handles._OwnedJob()
    try:
        time.sleep(.03)
        assert not marker.exists() and child.poll() is None
        job.start(child)
        deadline = time.monotonic() + 5
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        assert marker.exists()
        assert child.poll() is None
        started = time.monotonic()
        job.close()
        child.wait(timeout=5)
        assert child.poll() is not None and time.monotonic() - started < 2
    finally:
        job.close()
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)


@pytest.mark.skipif(os.name != 'nt', reason='Owned helper timeout and child reaping on Windows')
def test_real_unresponsive_owned_helper_is_reaped_within_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(handles.tempfile, 'gettempdir', lambda: str(tmp_path))
    children = []
    def unresponsive(command, **kwargs):
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], **kwargs)
        children.append(child)
        return child
    start = time.monotonic()
    result = handles._run(timeout=.1, popen=unresponsive)
    assert result['timed_out'] and result['partial'] and result['helper_reaped']
    assert len(children) == 1 and children[0].poll() is not None
    assert time.monotonic() - start < 3 and not list(tmp_path.iterdir())


@pytest.mark.skipif(os.name != 'nt', reason='Source and packaged acceptance share this owned-object contract')
def test_packaged_acceptance_contract_on_owned_objects_only(tmp_path):
    result = handles.owned_handle_acceptance(tmp_path)
    assert len(result['checks']) == 11 and all(check['passed'] for check in result['checks'])
    assert result['rows'] > 0 and result['named'] >= 2 and result['elapsed_ms'] < 9000
    assert not list(tmp_path.iterdir())


def test_global_acceptance_guard_precedes_every_fixture_or_query(tmp_path, monkeypatch):
    from foundry_monitor import acceptance_guard
    def deny(_):
        raise PermissionError('Prepared guest required')
    def forbidden(*_, **__):
        raise AssertionError('No query may run before the guard')
    monkeypatch.setattr(acceptance_guard, 'sandbox_manifest', deny)
    monkeypatch.setattr(handles, 'owned_handle_acceptance', forbidden)
    with pytest.raises(PermissionError):
        handles.run_handle_acceptance(tmp_path / 'report.json')
    assert not list(tmp_path.iterdir())


def test_guest_acceptance_enables_global_query_only_after_guard(tmp_path, monkeypatch):
    from foundry_monitor import acceptance_guard
    path = tmp_path / 'report.json'
    events = []
    def guard(report):
        assert Path(report) == path
        events.append('guard')
        return tmp_path, path
    def owned(isolated, *, system_search):
        assert events == ['guard'] and system_search and Path(isolated).is_dir()
        events.append('owned')
        return {'checks': [{'name': 'guest_system_file_handle_finder', 'passed': True}], 'elapsed_ms': 10}
    monkeypatch.setattr(acceptance_guard, 'sandbox_manifest', guard)
    monkeypatch.setattr(handles, 'owned_handle_acceptance', owned)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    assert handles.run_handle_acceptance(path) == 0
    assert json.loads(path.read_text())['ok'] and events == ['guard', 'owned']


def spin(app, condition, seconds=3):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.005)
    assert condition()


def dispose(*widgets):
    from PySide6.QtCore import QCoreApplication, QEvent
    for widget in widgets:
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_handle_ui_queries_filters_locates_and_exports_real_model(tmp_path, monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication, QFileDialog
    from foundry_monitor.handle_panel import HandleFinder
    app = QApplication.instance() or QApplication([])
    requested, located = [], []
    def query(value, cancel):
        requested.append(value)
        return {'rows': [public_row(200, 'owned.txt'), public_row(100, 'other-owned.txt')], 'named': 2}
    dialog = HandleFinder(query=query)
    dialog.show()
    dialog.refresh()
    assert not requested and 'at least 3' in dialog.status.text()
    dialog.query_text.setText('owned')
    dialog.refresh_button.click()
    spin(app, lambda: not dialog.worker.active)
    assert requested == ['owned'] and dialog.table.proxy.rowCount() == 2
    dialog.table.search.setText('other-owned')
    assert dialog.table.proxy.rowCount() == 1
    dialog.focusPidRequested.connect(located.append)
    dialog.table.table.selectRow(0)
    dialog.locate_button.click()
    assert located == [100]
    target = tmp_path / 'handles.json'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *_: (str(target), ''))
    dialog.export_button.click()
    spin(app, lambda: not dialog.worker.active)
    assert len(json.loads(target.read_text())['rows']) == 2 and 'Exported 2' in dialog.status.text()
    dispose(dialog)


@pytest.mark.parametrize('method', ['close', 'reject'])
def test_handle_close_cancels_query_and_waits_for_its_cleanup(method):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    from foundry_monitor.handle_panel import HandleInspector
    app = QApplication.instance() or QApplication([])
    cleanup = threading.Event()
    def query(identity, cancel):
        assert cancel.wait(2)
        cleanup.set()
        return {'rows': [], 'partial': True, 'warnings': ['Cancelled']}
    dialog = HandleInspector(ProcessIdentity(100, 20, 'C:/Fixture/owned.exe'), query=query, auto_start=False)
    dialog.show()
    finished = []
    dialog.finished.connect(finished.append)
    dialog.refresh()
    assert dialog.has_pending_action()
    getattr(dialog, method)()
    spin(app, lambda: not dialog.isVisible())
    assert cleanup.is_set() and not dialog.has_pending_action() and dialog.worker.closed
    assert len(finished) == 1
    dispose(dialog)


def test_handle_export_finishes_before_close_without_cancellation(tmp_path, monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication, QFileDialog
    from foundry_monitor import handle_panel
    app = QApplication.instance() or QApplication([])
    release = threading.Event()
    dialog = handle_panel.HandleFinder(query=lambda *_: {'rows': [public_row()]})
    dialog.rows = [public_row()]
    dialog.show()
    path = tmp_path / 'handles.csv'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *_: (str(path), ''))
    original_export = handle_panel.export_records
    def delayed_export(*args):
        release.wait(2)
        return original_export(*args)
    monkeypatch.setattr(handle_panel, 'export_records', delayed_export)
    dialog.export_snapshot()
    dialog.close()
    assert dialog.isVisible() and dialog.has_pending_action() and not dialog.worker.cancel.is_set()
    release.set()
    spin(app, lambda: not dialog.isVisible())
    assert path.exists() and not dialog.has_pending_action()
    dispose(dialog)

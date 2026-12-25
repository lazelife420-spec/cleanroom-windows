import json
import os
import threading
import time

import pytest
from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtWidgets import QWidget

from foundry_monitor.session_journal import (
    JournalWriter, SessionEventSink, SessionJournalPage, WM_WTSSESSION_CHANGE, read_journal,
)
from tests.test_monitor_tray import app as app_fixture, dispose

app = app_fixture


class Sink(QObject):
    observed = Signal(int, object)
    registered = False
    error = ''
    def start(self):
        self.registered = True
        return True
    def stop(self):
        self.registered = False


def pump(app, predicate, timeout=3):
    until = time.monotonic() + timeout
    while not predicate() and time.monotonic() < until:
        app.processEvents()
        time.sleep(.005)
    assert predicate()


def test_native_envelopes_are_scoped_to_owned_registered_window(app):
    sink = SessionEventSink()
    received = []
    sink.observed.connect(lambda code, session: received.append((code, session)))
    try:
        sink.handle, sink.registered = 1234, True
        for code in (1, 2, 3, 4, 5, 6, 7, 8, 9, 15):
            assert sink.accept_message(1234, WM_WTSSESSION_CHANGE, code, 2)
        assert len(received) == 10 and received[6] == (7, 2)
        assert not sink.accept_message(4321, WM_WTSSESSION_CHANGE, 7, 2)
        assert not sink.accept_message(1234, 0, 7, 2)
        assert not sink.accept_message(1234, WM_WTSSESSION_CHANGE, 10, 2)
        assert not sink.accept_message(1234, WM_WTSSESSION_CHANGE, 7, -1)
        assert sink.accept_message(1234, WM_WTSSESSION_CHANGE, 7, 0xFFFFFFFF)
        sink.registered = False
        assert not sink.accept_message(1234, WM_WTSSESSION_CHANGE, 7, 2)
    finally:
        sink.registered = False
        dispose(sink)


@pytest.mark.skipif(os.name != 'nt', reason='Windows notification registration')
def test_real_native_session_subscription_without_changing_host_session(app):
    parent = QWidget()
    owner = QWidget(parent)
    sink = SessionEventSink(owner)
    try:
        if not sink.start():
            pytest.skip(sink.error)
        assert sink.handle and sink.registered
        assert not owner.testAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        # Deliver only to our test HWND. This is a synthetic Windows envelope;
        # it does not lock, unlock, log off or otherwise change any host session.
        import ctypes
        from ctypes import wintypes
        observed = []
        sink.observed.connect(lambda code, session: observed.append((code, session)))
        send = ctypes.WinDLL('user32').SendMessageW
        send.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        send.restype = wintypes.LPARAM
        send(sink.handle, WM_WTSSESSION_CHANGE, 7, 424242)
        assert observed == [(7, 424242)]
        sink.stop()
        assert not sink.registered
        sink.stop()
    finally:
        sink.stop()
        dispose(parent)


def test_baseline_is_not_login_and_notifications_survive_restart(app, tmp_path):
    path = tmp_path / 'sessions.jsonl'
    page = SessionJournalPage(path=path, sink_factory=Sink, inventory=lambda cancel:
        {'rows': [{'session_id': 4, 'state': 'Active', 'user': 'Example', 'domain': 'LOCAL'}]})
    try:
        pump(app, lambda: any(row['kind'] == 'baseline' for row in page.rows))
        assert not any(row['kind'] == 'notification' for row in page.rows)
        page.sink.observed.emit(7, 4)
        page.sink.observed.emit(8, 4)
        page.sink.observed.emit(2, 4)
        records = [row for row in page.rows if row['kind'] == 'notification']
        assert [row['event'] for row in records] == ['Locked', 'Unlocked', 'Console disconnected']
        assert records[0]['user'] == 'Example'
        assert all(row['at'].endswith('+00:00') and row['session_id'] == 4 for row in records)
        pump(app, page.shutdown)
        loaded, warnings = read_journal(path)
        assert not warnings and len(loaded) == len(page.rows)
        assert loaded[-1]['event'] == 'Observer stopped'
        before = len(page.rows)
        page.observe(7, 4)
        assert len(page.rows) == before
        assert page.export_rows()[0] == 'Session journal'
    finally:
        pump(app, page.shutdown)
        if page.worker.thread:
            page.worker.thread.join(1)
        dispose(page)


def test_journal_rotation_malformed_records_and_bounded_backlog(tmp_path):
    path = tmp_path / 'sessions.jsonl'
    writer = JournalWriter(path, max_bytes=600)
    for number in range(30):
        assert writer.submit({'kind': 'notification', 'session_id': 4, 'event': f'Locked {number}',
                             'at': '2026-11-03T12:00:00+00:00'})
    writer.stop()
    assert writer.finished.wait(4)
    assert writer.dropped == 0 and not writer.error
    assert path.stat().st_size <= 600
    assert path.with_suffix('.jsonl.previous').stat().st_size <= 600
    with path.open('a') as stream:
        stream.write('{broken\n' + json.dumps({'kind': 'notification', 'session_id': 'bad'}) + '\n')
    rows, warnings = read_journal(path)
    assert rows[-1]['event'] == 'Locked 29' and len(warnings) == 1
    assert not writer.submit({})


def test_writer_failure_is_visible_and_finishes(tmp_path):
    parent = tmp_path / 'not-a-directory'
    parent.write_text('fixture')
    writer = JournalWriter(parent / 'journal.jsonl')
    assert writer.submit({'kind': 'notification'})
    writer.stop()
    assert writer.finished.wait(3)
    assert writer.dropped == 1 and 'could not be saved' in writer.error


def test_delayed_inventory_cannot_reinstall_owner_after_session_id_reuse(app, tmp_path):
    entered, release = threading.Event(), threading.Event()
    calls = []
    def inventory(cancel):
        calls.append(len(calls))
        if len(calls) == 1:
            entered.set()
            release.wait(2)
            user = 'Previous user'
        else:
            user = 'Current user'
        return {'rows': [{'session_id': 4, 'state': 'Active', 'user': user}]}
    page = SessionJournalPage(path=tmp_path/'journal.jsonl', sink_factory=Sink, inventory=inventory)
    try:
        assert entered.wait(1)
        page.observe(6, 4)
        page.observe(5, 4)
        release.set()
        pump(app, lambda: page.users.get(4, {}).get('user') == 'Current user')
        assert len(calls) >= 2
        page.observe(7, 4)
        assert page.rows[-1]['user'] == 'Current user'
        assert not any(row['user'] == 'Previous user' for row in page.rows)
    finally:
        release.set()
        pump(app, page.shutdown)
        if page.worker.thread:
            page.worker.thread.join(1)
        dispose(page)

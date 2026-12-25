"""Observed WTS session notifications, bounded local persistence and a native view."""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import queue
import threading
from uuid import uuid4

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtWidgets import QVBoxLayout, QWidget

from final_zero.materials import SurfaceFrame
from final_zero.widgets import label
from foundry_monitor.process_panel import DetailTable
from foundry_monitor.profile import session_journal_path
from foundry_monitor.worker import QueryWorker

EVENTS = {1: 'Console connected', 2: 'Console disconnected', 3: 'Remote connected',
          4: 'Remote disconnected', 5: 'Logon', 6: 'Logoff', 7: 'Locked', 8: 'Unlocked',
          9: 'Remote-control state changed', 15: 'Desktop ready'}
WM_WTSSESSION_CHANGE = 0x02B1
MAX_BYTES = 1024 * 1024
MAX_ROWS = 2000


def clean(value):
    return ''.join(character for character in str(value or '') if character.isprintable())[:256]


@lru_cache(maxsize=1)
def _wts_api():
    import ctypes
    from ctypes import wintypes
    dll = ctypes.WinDLL('wtsapi32', use_last_error=True)
    dll.WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]
    dll.WTSRegisterSessionNotification.restype = wintypes.BOOL
    dll.WTSUnRegisterSessionNotification.argtypes = [wintypes.HWND]
    dll.WTSUnRegisterSessionNotification.restype = wintypes.BOOL
    return dll


class SessionEventSink(QWidget):
    """An invisible native HWND receives WTS messages without polling lock state."""
    observed = Signal(int, object)

    def __init__(self, parent=None):
        # An owned, permanently hidden tool window keeps WTS delivery separate
        # from the visible tab backing store while preserving Qt destruction.
        super().__init__(parent, Qt.WindowType.Tool)
        self.registered = False
        self.error = ''
        # The hidden notification HWND must not turn the journal/tab hierarchy
        # into native child windows: that defeats Qt's efficient backing store.
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.hide()
        self.handle = 0
        registration = self._registration = [0]
        def release_registration():
            if registration[0]:
                _wts_api().WTSUnRegisterSessionNotification(registration[0])
                registration[0] = 0
        self.destroyed.connect(release_registration)

    def start(self):
        if self.registered:
            return True
        if os.name != 'nt':
            self.error = 'Session notifications require Windows.'
            return False
        import ctypes
        self.handle = int(self.winId())
        self.registered = bool(_wts_api().WTSRegisterSessionNotification(self.handle, 1))
        self._registration[0] = self.handle if self.registered else 0
        self.error = '' if self.registered else f'Windows session notifications unavailable (WinError {ctypes.get_last_error()}).'
        return self.registered

    def accept_message(self, window, message, code, session):
        if (self.registered and int(window or 0) == self.handle and message == WM_WTSSESSION_CHANGE
                and code in EVENTS and 0 <= session <= 0xFFFFFFFF):
            self.observed.emit(code, session)
            return True
        return False

    def nativeEvent(self, event_type, message):
        if os.name == 'nt' and bytes(event_type) == b'windows_generic_MSG':
            from ctypes import wintypes
            value = wintypes.MSG.from_address(int(message))
            self.accept_message(value.hWnd, value.message, int(value.wParam), int(value.lParam))
        return False, 0

    def stop(self):
        if self.registered:
            _wts_api().WTSUnRegisterSessionNotification(self.handle)
            self.registered = False
            self._registration[0] = 0

    def closeEvent(self, event):
        self.stop()
        event.accept()


class JournalWriter:
    """One bounded writer; a visible gap counter replaces silent loss on overload."""
    def __init__(self, path, *, max_bytes=MAX_BYTES):
        self.path = Path(path)
        self.max_bytes = max_bytes
        self.mailbox = queue.Queue(maxsize=256)
        self.stopped = threading.Event()
        self.finished = threading.Event()
        self.error = ''
        self.dropped = 0
        self.thread = threading.Thread(target=self._run, name='Foundry session journal', daemon=True)
        self.thread.start()

    def submit(self, row):
        if self.stopped.is_set() or self.finished.is_set():
            return False
        try:
            self.mailbox.put_nowait(dict(row))
            return True
        except queue.Full:
            self.dropped += 1
            return False

    def _append(self, row):
        from filelock import FileLock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = (json.dumps(row, ensure_ascii=False) + '\n').encode('utf-8')
        with FileLock(str(self.path) + '.lock', timeout=3):
            if self.path.exists() and self.path.stat().st_size + len(data) > self.max_bytes:
                os.replace(self.path, self.path.with_suffix(self.path.suffix + '.previous'))
            with self.path.open('ab') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())

    def _run(self):
        try:
            while not self.stopped.is_set() or not self.mailbox.empty():
                try:
                    row = self.mailbox.get(timeout=.05)
                except queue.Empty:
                    continue
                try:
                    self._append(row)
                except Exception as error:
                    self.error = f'{type(error).__name__}: session events could not be saved.'
                    self.dropped += 1
                    # A held lock/full disk must not impose one timeout for
                    # every queued event during close. Record the whole gap.
                    while True:
                        try:
                            self.mailbox.get_nowait()
                            self.mailbox.task_done()
                            self.dropped += 1
                        except queue.Empty:
                            break
                finally:
                    self.mailbox.task_done()
        finally:
            self.finished.set()

    def stop(self):
        self.stopped.set()


def read_journal(path):
    path = Path(path)
    rows = deque(maxlen=MAX_ROWS)
    warnings = []
    for source in (path.with_suffix(path.suffix + '.previous'), path):
        try:
            if source.stat().st_size > MAX_BYTES + 8192:
                warnings.append('An oversized session journal was not loaded.')
                continue
            with source.open('r', encoding='utf-8') as stream:
                for line in stream:
                    try:
                        row = json.loads(line)
                        if not isinstance(row, dict) or row.get('kind') not in ('notification', 'baseline', 'lifecycle'):
                            raise ValueError()
                        if not isinstance(row.get('session_id'), (int, type(None))):
                            raise ValueError()
                        rows.append({key: clean(row.get(key)) for key in ('at', 'event', 'user', 'domain', 'source')}
                                    | {'session_id': row.get('session_id'), 'kind': row['kind']})
                    except (ValueError, TypeError):
                        if 'Incomplete session records were skipped.' not in warnings:
                            warnings.append('Incomplete session records were skipped.')
        except FileNotFoundError:
            pass
        except (OSError, UnicodeError):
            warnings.append('Saved session records could not be read.')
    return list(rows), warnings


class SessionJournalPage(SurfaceFrame):
    """Continuous notifications while the app is open; not a Security event log."""
    def __init__(self, parent=None, *, path=None, sink_factory=SessionEventSink, inventory=None):
        super().__init__('vault', parent)
        self.path = Path(path or session_journal_path())
        self.rows, warnings = read_journal(self.path)
        self.users = {}
        self.metadata_generation = 0
        self.baseline_recorded = False
        self.closed = False
        self.epoch = uuid4().hex
        self.warnings = warnings
        self.writer = JournalWriter(self.path)
        self.sink = sink_factory(self)
        self.sink.observed.connect(self.observe)
        self.worker = QueryWorker(self)
        self.worker.finished.connect(self._baseline)
        self.inventory = inventory
        layout = QVBoxLayout(self)
        layout.addWidget(label('SESSION JOURNAL', kind='title'))
        layout.addWidget(label('Observed session changes while Monitor is running. Lock/unlock comes from Windows notifications, never inferred from inactivity. This is not the Windows Security audit log.', kind='muted', wrap=True))
        self.status = label('', kind='eyebrow', wrap=True)
        layout.addWidget(self.status)
        self.table = DetailTable([('at', 'Observed time (UTC)'), ('event', 'Event'), ('session_id', 'Session'),
            ('user', 'User'), ('domain', 'Domain'), ('source', 'Observation source')])
        layout.addWidget(self.table)
        layout.addWidget(label('Local journal: ' + str(self.path) + '\nRetains two files of up to 1 MiB each and the latest 2,000 displayed records. Events continue while resource counters are paused; events while Monitor is closed are not reconstructed.', kind='muted', wrap=True))
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self._health)
        self.timer.start()
        if self.sink.start():
            self._record('Observer started · events while closed are unknown', None, 'lifecycle', 'Monitor lifecycle')
        else:
            self.warnings.append(self.sink.error)
        if inventory is None:
            from foundry_monitor.system_tools import session_inventory
            self.inventory = session_inventory
        self._request_metadata()
        self._render()

    def _record(self, event, identifier, kind, source, metadata=None):
        metadata = metadata or self.users.get(identifier, {})
        row = {'at': datetime.now(timezone.utc).isoformat(timespec='milliseconds'), 'event': clean(event),
            'session_id': identifier, 'kind': kind, 'user': clean(metadata.get('user')) or 'Unavailable',
            'domain': clean(metadata.get('domain')), 'source': source, 'epoch': self.epoch}
        self.rows.append(row)
        self.rows = self.rows[-MAX_ROWS:]
        self.writer.submit(row)
        self._render()

    def observe(self, code, identifier):
        if self.closed or code not in EVENTS or not 0 <= identifier <= 0xFFFFFFFF:
            return
        self.metadata_generation += 1
        if code == 5:
            self.users.pop(identifier, None)
        self._record(EVENTS[code], identifier, 'notification', 'WM_WTSSESSION_CHANGE')
        if code == 6:
            self.users.pop(identifier, None)
        self._request_metadata()

    def _request_metadata(self):
        if not self.closed and not self.worker.active:
            kind = 'metadata' if self.baseline_recorded else 'baseline'
            self.worker.submit(f'{kind}:{self.metadata_generation}', self.inventory)

    def _baseline(self, name, result, error):
        if self.closed:
            return
        kind, generation = name.split(':', 1)
        if int(generation) != self.metadata_generation:
            # A session event changed the world while this query was running.
            # Never reinstall a previous user's metadata for a reused ID.
            self._request_metadata()
            return
        if error:
            if 'Current session metadata unavailable.' not in self.warnings:
                self.warnings.append('Current session metadata unavailable.')
            self._health()
            return
        self.users = {row['session_id']: row for row in result.get('rows', [])[:1000]}
        if kind == 'baseline':
            self.baseline_recorded = True
            for row in result.get('rows', [])[:1000]:
                self._record('Baseline · ' + str(row.get('state', 'Unknown')), row['session_id'],
                    'baseline', 'Initial session snapshot (not a logon event)', row)

    def _render(self):
        self.table.model.replace(list(reversed(self.rows)))
        self._health()

    def _health(self):
        state = 'STOPPED' if self.closed else 'LISTENING' if self.sink.registered else 'UNAVAILABLE'
        messages = [f'{state} · {len(self.rows):,} retained records',
            f'{self.writer.dropped} unsaved events' if self.writer.dropped else '', self.writer.error,
            '; '.join(self.warnings)]
        self.status.setText(' · '.join(value for value in messages if value))

    def export_rows(self):
        return 'Session journal', [dict(row) for row in self.rows]

    def shutdown(self):
        if not self.closed:
            self.closed = True
            self.sink.stop()
            self.worker.stop()
            self._record('Observer stopped', None, 'lifecycle', 'Monitor lifecycle')
            self.writer.stop()
            self.timer.stop()
        return self.writer.finished.is_set()

    def closeEvent(self, event):
        if not self.shutdown():
            QTimer.singleShot(50, self.close)
            event.ignore()
        else:
            event.accept()

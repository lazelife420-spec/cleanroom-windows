"""One query in flight on a durable thread, with bounded mailboxes and no worker Qt."""
from __future__ import annotations

import queue
import threading

from PySide6.QtCore import QObject, QTimer, Signal


class _QueryLifetime:
    """Plain Python state can outlive the QObject until its operation finishes."""

    def __init__(self, mailbox):
        self.mailbox = mailbox
        self.commands = queue.Queue(maxsize=1)
        self.closed = threading.Event()
        self.ready = threading.Event()
        self.stopped = threading.Event()
        self.cancel = threading.Event()

    def close(self):
        self.closed.set()
        self.cancel.set()
        try:
            self.commands.put_nowait(None)
        except queue.Full:
            pass  # The queued command also wakes the loop and observes closed.
        self.discard_result()

    def discard_result(self):
        try:
            self.mailbox.get_nowait()
        except queue.Empty:
            pass

    def execute(self, command):
        name, operation, cancel, done = command
        try:
            if self.closed.is_set():
                return
            result, error = None, ''
            try:
                result = operation(cancel)
            except Exception as failure:
                error = f'{type(failure).__name__}: {failure}'
            if not self.closed.is_set():
                self.mailbox.put_nowait((name, result, error))
        finally:
            done.set()  # The result is published, or closed admission suppressed it.

    def run(self):
        self.ready.set()
        try:
            while not self.closed.is_set():
                command = self.commands.get()
                if command is None:
                    break
                self.execute(command)
                command = None  # Do not retain an operation while idle.
        finally:
            self.closed.set()
            try:
                pending = self.commands.get_nowait()
            except queue.Empty:
                pending = None
            if pending is not None:
                pending[3].set()
            self.discard_result()
            self.stopped.set()


class QueryWorker(QObject):
    finished = Signal(str, object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mailbox = queue.Queue(maxsize=1)
        state = self._lifetime = _QueryLifetime(self.mailbox)
        self.cancel = state.cancel
        self.ready, self.stopped = state.ready, state.stopped
        self.job_done = threading.Event()
        self.job_done.set()
        self.active = ''
        self.closed = False
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._deliver)
        # This callback captures no QObject. Parent destruction must also wake an
        # idle thread when an owner did not explicitly call stop().
        self.destroyed.connect(lambda *_: state.close())
        # Thread.start waits for Python bootstrap. Pay that once in construction,
        # never on repeated GUI submission. Startup remains a measured cost.
        self.thread = threading.Thread(target=state.run, name='Shadow State query', daemon=True)
        try:
            self.thread.start()
        except Exception:
            state.close()
            raise
        self.timer.start()

    def submit(self, name, operation):
        if self.closed or self._lifetime.closed.is_set() or self.active:
            return False
        self.active = name
        self.cancel = threading.Event()
        self.job_done = threading.Event()
        self._lifetime.cancel = self.cancel
        self._lifetime.commands.put_nowait((name, operation, self.cancel, self.job_done))
        return True

    def _deliver(self):
        if self.closed:
            return
        try:
            name, result, error = self.mailbox.get_nowait()
        except queue.Empty:
            return
        self.active = ''
        self.finished.emit(name, result, error)

    def stop(self):
        self.closed = True
        self._lifetime.close()
        self.timer.stop()


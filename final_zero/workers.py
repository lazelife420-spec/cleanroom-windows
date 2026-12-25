"""One foreground job, throttled progress, GUI-thread-only result delivery."""
from __future__ import annotations

import logging
import threading
import time

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

logger = logging.getLogger(__name__)


class TaskSignals(QObject):
    finished = Signal(object, object)
    progress = Signal(object)


class Task(QRunnable):
    def __init__(self, work):
        super().__init__()
        self.signals = TaskSignals()
        self.work = work
        self.cancel = threading.Event()
        self.last_emit = 0.0

    def report(self, value):
        now = time.monotonic()
        if now - self.last_emit >= 0.1 or value.get('completed'):
            self.last_emit = now
            self.signals.progress.emit(dict(value))

    @Slot()
    def run(self):
        try:
            result = self.work(self.cancel, self.report)
        except Exception as error:
            logger.exception('Final Zero operation failed')
            self.signals.finished.emit(None, error)
        else:
            self.signals.finished.emit(result, None)


class TaskRunner(QObject):
    busyChanged = Signal(bool, str)
    completed = Signal(str, object)
    failed = Signal(str, str)
    progress = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.task = None
        self.kind = ''

    def start(self, kind, work):
        if self.task is not None:
            return False
        self.kind = kind
        self.task = Task(work)
        self.task.signals.progress.connect(self._progress)
        self.task.signals.finished.connect(self._finished)
        self.busyChanged.emit(True, kind)
        self.pool.start(self.task)
        return True

    @Slot(object)
    def _progress(self, value):
        if self.task is not None and self.sender() == self.task.signals:
            self.progress.emit(value)

    @Slot(object, object)
    def _finished(self, result, error):
        kind = self.kind
        self.task = None
        self.kind = ''
        self.busyChanged.emit(False, kind)
        if error is None:
            self.completed.emit(kind, result)
        else:
            self.failed.emit(kind, str(error))

    def stop(self):
        if self.task:
            self.task.cancel.set()

"""Durable query admission, cancellation and owned-thread lifetime regressions."""
import os
import threading
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject
from PySide6.QtWidgets import QApplication

from foundry_monitor import worker as workers


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def worker(app):
    query = workers.QueryWorker()
    assert query.ready.wait(1)
    yield query
    query.stop()
    query.thread.join(2)
    assert query.stopped.is_set() and not query.thread.is_alive()
    query.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def deliver(query):
    assert query.job_done.wait(1)
    query._deliver()


def test_submission_reuses_thread_without_start_or_join(worker, monkeypatch):
    ident, calls, results = worker.thread.ident, [], []
    worker.finished.connect(lambda *result: results.append(result))
    monkeypatch.setattr(threading.Thread, 'start', lambda *_: pytest.fail('submit started a thread'))
    monkeypatch.setattr(worker.thread, 'join', lambda *_: pytest.fail('submit waited on a thread'))
    for number in range(20):
        assert worker.submit(str(number), lambda cancel: calls.append(threading.get_ident()) or number)
        deliver(worker)
    assert calls == [ident] * 20
    assert [result[1] for result in results] == list(range(20))
    # Fixture teardown owns the only blocking join.
    monkeypatch.undo()


def test_busy_slot_includes_queued_result_and_finished_can_resubmit(worker):
    entered, release = threading.Event(), threading.Event()
    results = []
    def operation(cancel):
        entered.set()
        assert release.wait(1)
        return 'first'
    def completed(name, value, error):
        results.append((name, value, error))
        if name == 'first':
            assert worker.submit('next', lambda cancel: 'second')
    worker.finished.connect(completed)
    try:
        assert worker.submit('first', operation)
        assert entered.wait(1)
        assert not worker.submit('busy', operation)
        release.set()
        assert worker.job_done.wait(1)
        assert worker.mailbox.qsize() == 1
        assert not worker.submit('undelivered', operation)
        worker._deliver()
        deliver(worker)
        assert results == [('first', 'first', ''), ('next', 'second', '')]
    finally:
        release.set()


def test_exception_recovers_and_each_job_gets_a_fresh_cancel_token(worker):
    results = []
    worker.finished.connect(lambda *result: results.append(result))
    def failure(cancel):
        cancel.set()
        raise ValueError('owned fixture failure')
    assert worker.submit('failure', failure)
    first_token = worker.cancel
    deliver(worker)
    assert worker.submit('recovered', lambda cancel: cancel.is_set())
    assert worker.cancel is not first_token
    deliver(worker)
    assert results == [('failure', None, 'ValueError: owned fixture failure'), ('recovered', False, '')]


def test_stop_cancels_active_work_without_waiting_or_late_delivery(worker):
    entered, released = threading.Event(), threading.Event()
    cancelled, results = threading.Event(), []
    def operation(cancel):
        entered.set()
        assert cancel.wait(1)
        cancelled.set()
        assert released.wait(1)
        return 'late'
    worker.finished.connect(lambda *result: results.append(result))
    try:
        assert worker.submit('active', operation)
        assert entered.wait(1)
        began = time.monotonic()
        worker.stop()
        assert time.monotonic() - began < .1
        assert cancelled.wait(1)
        assert worker.thread.is_alive() and not worker.job_done.is_set()
        assert not worker.submit('closed', operation)
        released.set()
        assert worker.job_done.wait(1) and worker.stopped.wait(1)
        worker._deliver()
        assert not results and worker.mailbox.empty()
    finally:
        released.set()


def test_stop_before_queued_execution_does_not_run_the_operation(app, monkeypatch):
    original = workers._QueryLifetime.run
    gate, invoked = threading.Event(), threading.Event()
    def delayed(state):
        assert gate.wait(1)
        original(state)
    monkeypatch.setattr(workers._QueryLifetime, 'run', delayed)
    query = workers.QueryWorker()
    try:
        assert query.submit('queued', lambda cancel: invoked.set())
        query.stop()
        gate.set()
        assert query.job_done.wait(1) and query.stopped.wait(1)
        assert not invoked.is_set() and query.mailbox.empty()
    finally:
        gate.set()
        query.stop()
        query.thread.join(1)
        query.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize('active', [False, True])
def test_parent_destruction_stops_owned_thread_without_worker_qt(app, active):
    owner = QObject()
    query = workers.QueryWorker(owner)
    thread, stopped, entered = query.thread, query.stopped, threading.Event()
    results = []
    query.finished.connect(lambda *result: results.append(result))
    if active:
        def operation(cancel):
            entered.set()
            assert cancel.wait(1)
            return 'closed parent'
        assert query.submit('active', operation)
        assert entered.wait(1)
    owner.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert stopped.wait(1)
    thread.join(1)
    assert not thread.is_alive() and not results


def test_idle_stop_is_idempotent_and_has_no_pending_result(worker):
    worker.stop()
    worker.stop()
    assert worker.stopped.wait(1)
    assert worker.job_done.is_set() and worker.mailbox.empty()
    assert not worker.timer.isActive()
    assert not worker.submit('after-stop', lambda cancel: None)

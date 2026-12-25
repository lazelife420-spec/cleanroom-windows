from pathlib import Path
from types import SimpleNamespace
import json
import os
import tempfile
import threading

import pytest

from foundry_monitor.updates import search_catalog, validate_request


class Job:
    def __init__(self, completed=True):
        self.IsCompleted = completed
        self.aborted = self.cleaned = 0
    def RequestAbort(self): self.aborted += 1
    def CleanUp(self): self.cleaned += 1


class Searcher:
    def __init__(self, rows=(), completed=True, result=2):
        self.job = Job(completed)
        self.result = SimpleNamespace(ResultCode=result, Updates=SimpleNamespace(Count=len(rows), Item=lambda index: rows[index]))
        self.criteria = None
    def BeginSearch(self, criteria, callback, state):
        self.criteria = criteria
        return self.job
    def EndSearch(self, job):
        assert job is self.job
        return self.result


def test_catalog_queries_only_uninstalled_nonhidden_metadata_and_cleans_up():
    update = SimpleNamespace(Title='Example update', KBArticleIDs=['123'], Type=1, MsrcSeverity='Important',
        MaxDownloadSize=123456, IsDownloaded=False, Identity=SimpleNamespace(UpdateID='fixture', RevisionNumber=2))
    searcher = Searcher([update])
    result = search_catalog(searcher, None, threading.Event(), online=False)
    assert searcher.Online is False and searcher.criteria == 'IsInstalled=0 and IsHidden=0'
    assert result['rows'][0]['update_id'] == 'fixture' and not result['unavailable']
    assert searcher.job.cleaned == 1 and searcher.job.aborted == 0


@pytest.mark.parametrize('cancelled', [True, False])
def test_async_query_abort_on_cancel_or_deadline(cancelled):
    event = threading.Event()
    if cancelled:
        event.set()
    searcher = Searcher(completed=False)
    moments = iter([0, 10])
    result = search_catalog(searcher, None, event, timeout=5, clock=lambda: next(moments))
    assert result['unavailable'] and result['cancelled'] is cancelled
    assert searcher.job.aborted == 1 and searcher.job.cleaned == 1


def test_unsuccessful_catalog_is_not_reported_as_no_updates_available():
    result = search_catalog(Searcher(result=4), None, threading.Event())
    assert result['unavailable'] and result['warnings'] and result['rows'] == []


def test_query_failure_still_cleans_up():
    searcher = Searcher()
    def failure(job): raise OSError('Provider failed')
    searcher.EndSearch = failure
    with pytest.raises(OSError):
        search_catalog(searcher, None, threading.Event())
    assert searcher.job.cleaned == 1


def test_private_request_is_bound_to_temp_directory_and_actual_parent(tmp_path):
    other = tmp_path / 'request.json'
    other.write_text('{}', encoding='utf-8')
    with pytest.raises(PermissionError):
        validate_request(other)
    with tempfile.TemporaryDirectory(prefix='foundry-updates-') as name:
        path = Path(name) / 'request.json'
        request = {'schema': 1, 'parent': os.getppid(), 'online': False, 'timeout': 10}
        path.write_text(json.dumps(request), encoding='utf-8')
        assert validate_request(path)[1] == request
        path.write_text(json.dumps(dict(request, parent=-1)), encoding='utf-8')
        with pytest.raises(PermissionError):
            validate_request(path)


def test_online_ui_requires_explicit_confirmation_and_close_cancels(monkeypatch):
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication, QMessageBox
    from foundry_monitor.update_panel import UpdateDiscoveryPage
    app = QApplication.instance() or QApplication([])
    entered, release = threading.Event(), threading.Event()
    def query(cancel, *, online):
        entered.set()
        cancel.wait(2)
        release.set()
        return {'rows': [], 'warnings': ['Cancelled'], 'unavailable': True, 'scope': 'Fixture', 'cancelled': True}
    page = UpdateDiscoveryPage(query=query)
    try:
        monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.StandardButton.Cancel)
        page.online.click()
        assert not entered.is_set()
        monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.StandardButton.Yes)
        page.online.click()
        assert entered.wait(1)
        assert not page.shutdown()
        assert release.wait(1)
        page.worker.thread.join(1)
        page.worker._deliver()
        assert page.shutdown()
        assert 'CANCELLED' in page.status.text()
    finally:
        page.shutdown()
        page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()

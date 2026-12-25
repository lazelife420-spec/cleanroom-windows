"""Inspector routing and close custody without real actions or external requests."""
import os
import threading
import time
from types import MethodType, SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from foundry_monitor.backend import ProcessIdentity, normalized_executable
from foundry_monitor.process_panel import ProcessInspector


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def inspector(app, tmp_path):
    widget = ProcessInspector(None, ProcessIdentity(120, 100, normalized_executable('C:/Fixture/test.exe')),
                              journal=tmp_path / 'actions.jsonl', auto_start=False)
    widget.show()
    yield widget
    widget.worker.cancel.set()
    if widget.worker.thread is not None:
        assert widget.worker.job_done.wait(2)
        widget.worker._deliver()
        widget.worker.stop()
        widget.worker.thread.join(timeout=2)
        assert not widget.worker.thread.is_alive()
    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def test_inspector_diagnostics_are_main_window_owned_peers(app, tmp_path, monkeypatch):
    from foundry_monitor import process_panel, diagnostics_panel
    from foundry_monitor.window import MonitorWindow
    dump_type = diagnostics_panel.DumpDialog
    monkeypatch.setattr(process_panel, 'ProcessInspector',
        lambda parent, identity, **kwargs: ProcessInspector(parent, identity, auto_start=False, **kwargs))
    monkeypatch.setattr(diagnostics_panel, 'DumpDialog',
        lambda parent, identity, **kwargs: dump_type(parent, identity, auto_start=False, **kwargs))
    owner = QWidget()
    owner.profile, owner._dialogs = tmp_path, []
    owner.process_page = object()
    owner.tabs = SimpleNamespace(currentWidget=lambda: owner.process_page)
    owner.selected_row = lambda: {'pid': 120, 'created': 100, 'executable': 'C:/Fixture/test.exe'}
    owner._track_dialog = MethodType(MonitorWindow._track_dialog, owner)
    owner.capture_identity_dump = MethodType(MonitorWindow.capture_identity_dump, owner)
    try:
        MonitorWindow.inspect_selected(owner)
        inspector = owner._dialogs[0]
        inspector.dump_button.click()
        assert len(owner._dialogs) == 2
        dump = owner._dialogs[1]
        assert dump.identity == inspector.identity and dump.parentWidget() is owner
        inspector.close()
        assert owner._dialogs == [dump] and dump.isVisible()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        dump.close()
        assert not owner._dialogs
    finally:
        for widget in list(owner._dialogs):
            widget.close()
        owner.close()
        owner.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def test_reputation_never_contacts_external_service_before_user_review(inspector, monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', lambda url: opened.append(url.toString()) or True)
    assert not inspector.reputation_button.isEnabled()
    evidence = {'path': inspector.identity.executable, 'bytes': 1234, 'sha256': 'A' * 64,
                'signature': {'state': 'Unsigned fixture'}, 'version': {}}
    inspector._completed('evidence', evidence, '')
    assert inspector.reputation_button.isEnabled() and not opened
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.StandardButton.Cancel)
    inspector.reputation_button.click()
    assert not opened
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.StandardButton.Yes)
    inspector.reputation_button.click()
    assert opened == ['https://www.virustotal.com/gui/file/' + 'a' * 64]


@pytest.mark.parametrize('digest', ['bad', 'x' * 64, '../' + 'a' * 61])
def test_reputation_rejects_invalid_hash_without_prompt_or_browser(inspector, monkeypatch, digest):
    inspector._last_evidence = {'sha256': digest}
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: pytest.fail('invalid hashes must not prompt'))
    monkeypatch.setattr(QDesktopServices, 'openUrl', lambda url: pytest.fail('invalid hashes must not open'))
    inspector.open_reputation_report()


@pytest.mark.parametrize('method', ['close', 'reject'])
def test_close_and_escape_preserve_action_until_outcome_then_finish_once(inspector, method):
    released = threading.Event()
    def action(cancel):
        assert released.wait(2)
        return {'state': 'completed', 'action': 'fixture', 'message': 'Synthetic action recorded'}
    outcomes, finished = [], []
    inspector.actionFinished.connect(outcomes.append)
    inspector.finished.connect(finished.append)
    assert inspector.worker.submit('action', action)
    started = time.monotonic()
    getattr(inspector, method)()
    assert time.monotonic() - started < .1
    assert inspector.isVisible() and inspector.has_pending_action() and not inspector.can_close()
    assert not outcomes and not finished
    released.set()
    assert inspector.worker.job_done.wait(1)
    inspector.worker._deliver()
    assert not inspector.isVisible() and not inspector.has_pending_action()
    assert len(outcomes) == len(finished) == 1
    assert outcomes[0]['message'] == 'Synthetic action recorded'


def test_main_close_cancels_dump_but_waits_for_cleanup_and_outcome(app, tmp_path, monkeypatch):
    from PySide6.QtGui import QCloseEvent
    from foundry_monitor.diagnostics_panel import DumpDialog
    from foundry_monitor.window import MonitorWindow
    cancelled, release = threading.Event(), threading.Event()
    def capture(identity, destination, journal, cancel):
        assert cancel.wait(2)
        cancelled.set()
        assert release.wait(2)
        return {'state': 'cancelled', 'message': 'Synthetic helper cleanup and final record complete'}
    widget = DumpDialog(None, ProcessIdentity(120, 100, normalized_executable('C:/Fixture/test.exe')),
        journal=tmp_path / 'actions.jsonl', auto_start=False, operation=capture)
    widget.destination.setText(str(tmp_path / 'unused.dmp'))
    monkeypatch.setattr(widget, '_confirm', lambda _: True)
    outcomes = []
    widget.actionFinished.connect(outcomes.append)
    stop = SimpleNamespace(stop=lambda: None)
    owner = SimpleNamespace(_closing=False, _explicit_quit=True, _shutdown_complete=False, _dialogs=[widget],
        io_worker=SimpleNamespace(active='', stop=lambda: None),
        replay_worker=SimpleNamespace(active='', cancel=threading.Event(), stop=lambda: None),
        system_workspace=SimpleNamespace(has_pending_action=lambda: False, shutdown=lambda: True),
        _recording=lambda: False, _save_view=lambda: None, timer=stop, health=stop, worker=stop, tray=stop,
        statusBar=lambda: SimpleNamespace(showMessage=lambda text: None), close=lambda: None)
    try:
        widget.show()
        widget.review_capture()
        event = QCloseEvent()
        MonitorWindow.closeEvent(owner, event)
        assert not event.isAccepted() and not owner._shutdown_complete and not outcomes
        assert cancelled.wait(1) and widget.has_pending_action()
        release.set()
        assert widget.worker.job_done.wait(1)
        widget.worker._deliver()
        assert outcomes and not widget.has_pending_action()
        MonitorWindow.closeEvent(owner, event)
        assert event.isAccepted() and owner._shutdown_complete and not widget.isVisible()
    finally:
        release.set()
        widget.worker.cancel.set()
        if widget.worker.thread is not None:
            assert widget.worker.job_done.wait(2)
            widget.worker._deliver()
            widget.worker.stop()
            widget.worker.thread.join(timeout=2)
        widget.close()
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def test_native_padded_table_headers_have_readable_initial_widths(app):
    from final_zero.widgets import apply_theme
    from foundry_monitor.process_panel import DetailTable
    apply_theme(app)
    widget = DetailTable([('pid', 'PID'), ('access', 'Granted access'), ('state', 'Query state')])
    try:
        header = widget.table.horizontalHeader()
        for index in range(3):
            assert widget.table.columnWidth(index) >= header.sectionSizeHint(index)
    finally:
        widget.close()
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

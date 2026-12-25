"""Host tests use fake captures only. Real minidumps are Sandbox-owned fixtures."""
import json
import os
from pathlib import Path
import struct
import threading
import time
from types import SimpleNamespace

import pytest

from foundry_monitor import dumps
from foundry_monitor.backend import ProcessIdentity, normalized_executable


@pytest.fixture
def identity():
    return ProcessIdentity(120, 100, normalized_executable('C:/Example/fixture.exe'))


class Capture:
    def __init__(self, tmp_path, identity):
        self.identity = identity
        self.path = tmp_path / 'capture.dmp'
        self.journal = tmp_path / 'actions.jsonl'
        self.events = []
        self.published = False
        self.length = 128
        self.exit_code = 0
        self.cancel = threading.Event()
        self.helper_created = lambda: None
        self.publish_failure = self.cleanup_failure = False

    def target_factory(self, identity):
        assert identity == self.identity
        self.events.append('target')
        return SimpleNamespace(close=lambda: self.events.append('target_closed'))

    def output_factory(self, destination, staging):
        assert destination == self.path
        assert staging.parent == self.path.parent and staging.suffix == '.partial'
        self.events.append('output')
        return self

    def helper_factory(self, *args):
        self.events.append('helper')
        self.helper_created()
        return SimpleNamespace(poll=lambda: self.exit_code,
            stop=lambda: self.events.append('helper_stopped'), close=lambda: self.events.append('helper_closed'))

    def size(self):
        return self.length

    def publish(self):
        if self.publish_failure:
            raise OSError('Destination already exists')
        self.published = True
        self.events.append('published')

    def discard(self):
        self.events.append('discarded')
        if self.cleanup_failure:
            raise OSError('Fixture denied cleanup')

    def close(self):
        self.events.append('output_closed')

    def record(self, path, event, state, **details):
        self.events.append(state)
        dumps._append_record(path, event, state, **details)

    def run(self, **kwargs):
        return dumps.recorded_dump(self.identity, self.path, self.journal, self.cancel,
            target_factory=self.target_factory, output_factory=self.output_factory,
            helper_factory=self.helper_factory, record=kwargs.pop('record', self.record), **kwargs)


@pytest.fixture
def capture(tmp_path, identity):
    return Capture(tmp_path, identity)


def test_success_journals_before_capture_and_releases_custody(capture):
    result = capture.run()
    assert result['state'] == 'completed' and result['bytes'] == 128
    assert capture.events == ['target', 'requested', 'output', 'helper', 'published',
        'helper_stopped', 'helper_closed', 'output_closed', 'completed', 'target_closed']
    records = [json.loads(line) for line in capture.journal.read_text().splitlines()]
    assert [row['state'] for row in records] == ['requested', 'completed']
    assert all(row['destination'] == str(capture.path) and row['mode'] == 'MiniDumpNormal' for row in records)
    assert records[-1]['bytes'] == result['bytes']


@pytest.mark.parametrize('size', [0, 31, dumps.MAX_DUMP_BYTES + 1])
def test_empty_or_oversized_dump_cannot_publish(capture, size):
    capture.length = size
    assert capture.run()['state'] == 'failed'
    assert not capture.published and 'discarded' in capture.events
    assert capture.events[-1] == 'target_closed'


def test_helper_error_reaps_before_discard_and_records_failure(capture):
    capture.exit_code = 5
    result = capture.run()
    assert result['state'] == 'failed' and '0x00000005' in result['message']
    assert capture.events.index('helper_stopped') < capture.events.index('discarded')
    assert capture.events.index('discarded') < capture.events.index('failed')


def test_cancel_active_capture_reaps_discards_and_records(capture):
    capture.helper_created = capture.cancel.set
    assert capture.run()['state'] == 'cancelled'
    assert not capture.published and 'helper_stopped' in capture.events and 'discarded' in capture.events


def test_precancelled_capture_never_opens_target_or_output(capture):
    capture.cancel.set()
    assert capture.run()['state'] == 'cancelled'
    assert capture.events == [] and not capture.journal.exists()


def test_timeout_reaps_discards_and_records(capture, monkeypatch):
    ticks = iter([100, 102])
    monkeypatch.setattr(dumps.time, 'monotonic', lambda: next(ticks))
    capture.exit_code = None
    result = capture.run(timeout=1)
    assert result['state'] == 'timed_out' and 'discarded' in capture.events
    assert capture.events.index('helper_stopped') < capture.events.index('discarded')


def test_existing_output_is_never_opened_or_overwritten(capture):
    capture.path.write_bytes(b'fixture sentinel')
    with pytest.raises(FileExistsError):
        capture.run()
    assert capture.events == [] and capture.path.read_bytes() == b'fixture sentinel'


@pytest.mark.parametrize('name', ['relative.dmp', 'C:/fixture.txt'])
def test_nonabsolute_or_wrong_suffix_refused_before_capture(capture, name):
    capture.path = Path(name)
    with pytest.raises((ValueError, FileNotFoundError)):
        capture.run()
    assert capture.events == []


@pytest.mark.skipif(os.name != 'nt', reason='Windows stream and device namespace rules')
@pytest.mark.parametrize('name', ['C:/fixture.exe:private.dmp', 'C:/NUL.dmp', r'\\?\C:\private.dmp', r'\\server\share\private.dmp'])
def test_alternate_streams_devices_and_network_paths_refused(capture, name):
    capture.path = Path(name)
    with pytest.raises(ValueError):
        capture.run()
    assert capture.events == []


def test_destination_race_cannot_publish(capture):
    capture.publish_failure = True
    result = capture.run()
    assert result['state'] == 'failed' and 'discarded' in capture.events and not capture.published


def test_intent_journal_failure_prevents_capture_and_closes_target(capture):
    def fail(*args, **kwargs):
        raise OSError('journal fixture unavailable')
    with pytest.raises(OSError, match='journal fixture'):
        capture.run(record=fail)
    assert capture.events == ['target', 'target_closed']


def test_final_journal_failure_preserves_completed_file_and_reports_warning(capture):
    def fail_final(path, event, state, **details):
        if state == 'completed':
            raise OSError('journal fixture unavailable')
        capture.record(path, event, state, **details)
    result = capture.run(record=fail_final)
    assert result['state'] == 'completed' and result['record_warning'] and capture.published
    assert 'discarded' not in capture.events and 'final activity record' in result['message']


def test_cleanup_failure_is_explicit_and_all_handles_still_close(capture):
    capture.exit_code, capture.cleanup_failure = 5, True
    result = capture.run()
    assert result['state'] == 'failed' and 'Incomplete file could not be removed' in result['cleanup_warning']
    assert 'output_closed' in capture.events and capture.events[-1] == 'target_closed'


def test_native_target_refuses_self_without_opening_handles(monkeypatch):
    monkeypatch.setattr(dumps, '_native_handle', lambda *args: pytest.fail('must not open host handles'))
    with pytest.raises(ValueError, match='ancestors'):
        dumps.NativeTarget(ProcessIdentity(os.getpid(), 1, normalized_executable(__file__)))


def test_native_target_stale_identity_fails_before_native_open(identity, monkeypatch):
    monkeypatch.setattr(dumps, 'protected_processes', lambda: {0, 4})
    monkeypatch.setattr(dumps, 'check_identity', lambda _: (_ for _ in ()).throw(ValueError('stale')))
    monkeypatch.setattr(dumps, '_native_handle', lambda *args: pytest.fail('must not open native handle'))
    with pytest.raises(ValueError, match='stale'):
        dumps.NativeTarget(identity)


def test_native_target_held_identity_mismatch_closes_handle(identity, monkeypatch):
    closed = []
    monkeypatch.setattr(dumps, 'protected_processes', lambda: {0, 4})
    monkeypatch.setattr(dumps, 'check_identity', lambda _: None)
    monkeypatch.setattr(dumps, '_native_handle', lambda *args: (SimpleNamespace(CloseHandle=closed.append), 999))
    monkeypatch.setattr(dumps, '_handle_facts', lambda _: (identity.pid + 1, 123, identity.executable))
    with pytest.raises(ValueError, match='changed'):
        dumps.NativeTarget(identity)
    assert closed == [999]


@pytest.mark.parametrize('arguments', [[], ['1', '2', '3', '4', '5'],
    ['0', '100', '200', 'C:/fixture.exe', '9'], ['5', '100', '200', 'relative.exe', '9']])
def test_helper_invalid_capabilities_never_load_native_api(arguments, monkeypatch):
    monkeypatch.setattr(dumps, '_native', lambda: pytest.fail('invalid arguments must precede native code'))
    assert dumps.dump_helper_main(arguments) != 0


def test_helper_exact_native_creation_ticks_required(identity, monkeypatch):
    monkeypatch.setattr(dumps, '_native', lambda: (object(), object(), object()))
    monkeypatch.setattr(dumps, '_handle_facts', lambda _: (identity.pid, 201, identity.executable))
    assert dumps.dump_helper_main(['9', str(identity.pid), '200', identity.executable, '10']) == 1168


def pe_fixture(path, *, optional_length=72, offset=64):
    dos = bytearray(64)
    dos[:2] = b'MZ'
    struct.pack_into('<I', dos, 60, offset)
    coff = b'PE\0\0' + struct.pack('<HHIIIHH', 0x8664, 3, 123, 0, 0, optional_length, 0x20)
    optional = bytearray(max(72, optional_length))
    struct.pack_into('<H', optional, 0, 0x20B)
    struct.pack_into('<HH', optional, 68, 2, 0x4140)
    path.write_bytes(dos + coff + optional)
    return path


def test_pe_facts_are_file_declarations(tmp_path):
    facts = dumps.pe_metadata(pe_fixture(tmp_path / 'fixture.exe'))
    assert facts['architecture'] == 'x64' and facts['format'] == 'PE32+'
    assert facts['ASLR_declared'] and facts['DEP_declared'] and facts['CFG_declared']
    assert facts['large_address_aware'] and facts['subsystem'] == 'Windows GUI'
    assert 'not proof' in facts['scope']


@pytest.mark.parametrize('length,offset', [(70, 64), (5000, 64), (72, 1), (72, 16777217)])
def test_malformed_pe_is_bounded_and_rejected(tmp_path, length, offset):
    with pytest.raises(ValueError):
        dumps.pe_metadata(pe_fixture(tmp_path / 'fixture.exe', optional_length=length, offset=offset))


def test_truncated_pe_is_rejected(tmp_path):
    fixture = pe_fixture(tmp_path / 'fixture.exe')
    fixture.write_bytes(fixture.read_bytes()[:-1])
    with pytest.raises(ValueError, match='truncated'):
        dumps.pe_metadata(fixture)


def test_acceptance_guard_precedes_writes_or_processes(tmp_path, monkeypatch):
    from foundry_monitor import acceptance_guard
    def refuse(path):
        raise PermissionError('fixture requires prepared Sandbox')
    monkeypatch.setattr(acceptance_guard, 'sandbox_manifest', refuse)
    monkeypatch.setattr(dumps.subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('no host capture child'))
    with pytest.raises(PermissionError):
        dumps.run_dump_acceptance(tmp_path / 'report.json')
    assert not list(tmp_path.iterdir())


@pytest.fixture
def dialog(tmp_path, identity):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    from foundry_monitor.diagnostics_panel import DumpDialog
    app = QApplication.instance() or QApplication([])
    widget = DumpDialog(None, identity, journal=tmp_path / 'actions.jsonl', auto_start=False)
    widget.destination.setText(str(tmp_path / 'fixture.dmp'))
    widget.show()
    yield app, widget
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


def test_dialog_review_reserves_worker_against_nested_queries(dialog, monkeypatch):
    app, widget = dialog
    def review(path):
        widget.refresh_facts()
        assert not widget.worker.active and not widget.choose_button.isEnabled()
        return True
    monkeypatch.setattr(widget, '_confirm', review)
    widget.operation = lambda *args: {'state': 'completed', 'message': 'Synthetic fixture complete'}
    widget.review_capture()
    assert widget.worker.active == 'dump'
    assert widget.worker.job_done.wait(1)
    widget.worker._deliver()
    assert widget.status.text() == 'Synthetic fixture complete' and not widget._reviewing


@pytest.mark.parametrize('method', ['close', 'reject'])
def test_dialog_close_and_escape_wait_for_cleanup_without_blocking(dialog, monkeypatch, method):
    app, widget = dialog
    released, cancelled = threading.Event(), threading.Event()
    def operation(identity, path, journal, cancel):
        assert cancel.wait(2)
        cancelled.set()
        assert released.wait(2)
        return {'state': 'cancelled', 'message': 'Synthetic cleanup recorded'}
    widget.operation = operation
    monkeypatch.setattr(widget, '_confirm', lambda _: True)
    outcomes = []
    finished = []
    widget.actionFinished.connect(outcomes.append)
    widget.finished.connect(finished.append)
    widget.review_capture()
    started = time.monotonic()
    getattr(widget, method)()
    assert time.monotonic() - started < .1
    assert widget.isVisible() and widget.has_pending_action() and not widget.can_close()
    assert cancelled.wait(1)
    released.set()
    assert widget.worker.job_done.wait(1)
    widget.worker._deliver()
    assert not widget.isVisible() and not widget.has_pending_action()
    assert outcomes == [{'state': 'cancelled', 'message': 'Synthetic cleanup recorded'}]
    assert len(finished) == 1

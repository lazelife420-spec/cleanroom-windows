"""Receipt storage failures cannot conceal completed, journaled actions."""
from pathlib import Path

import pytest

import cleanup_log_io
import receipts
import uninstaller
from tests.test_native_tools import setup_force, system_tools as system_fixture
from tests.test_qt_desktop import native as native_fixture, qt_app as qt_fixture, wait_for

native = native_fixture
qt_app = qt_fixture
system_tools = system_fixture


def receipt_disk_full(*args, **kwargs):
    raise OSError('Receipt destination is full')


@pytest.mark.parametrize('operation,kind', [
    ('archive_leftovers', 'leftovers-archive'), ('delete_leftovers', 'leftovers-delete'),
])
def test_leftover_receipt_failure_updates_completed_rows_and_history(native, monkeypatch, operation, kind):
    window, app, scan = native
    target = scan / 'ExampleCache'
    target.mkdir()
    (target / 'data.txt').write_text('reviewed payload', encoding='utf-8')
    monkeypatch.setattr(uninstaller, 'find_leftovers', lambda *a, **kw: [str(target)])
    review = window.service.find_leftovers({'name': 'Example'})
    window._show_leftovers(review)
    reports, worker_failures = [], []
    monkeypatch.setattr(window, 'show_text', lambda title, text: reports.append((title, text)))
    monkeypatch.setattr(receipts, 'write_receipt', receipt_disk_full)
    window.runner.failed.connect(lambda *args: worker_failures.append(args))
    window.runner.start(kind, lambda cancel, progress: getattr(window.service, operation)(review['rows']))
    wait_for(app, lambda: window.runner.task is None)
    assert not target.exists()
    assert not worker_failures
    assert window._leftovers_page.model.rowCount() == 0
    assert len(window.state['actions']) == 1
    assert window.state['available_count'] == (1 if operation == 'archive_leftovers' else 0)
    assert 'receipt could not be saved' in window.statusBar().currentMessage()
    assert reports and 'Receipt destination is full' in reports[-1][1]
    assert not window.state['latest_receipt']
    if operation == 'archive_leftovers':
        restored = window.service.restore(window.state['records'])
        assert restored['results'][0]['ok']
        assert (target / 'data.txt').read_text(encoding='utf-8') == 'reviewed payload'


def test_registry_receipt_failure_keeps_real_repair_and_recovery_visible(system_tools, monkeypatch):
    window, app, registry, _ = system_tools
    rows = window.service.scan_registry({})['rows']
    reports = []
    monkeypatch.setattr(window, 'show_text', lambda title, text: reports.append((title, text)))
    monkeypatch.setattr(receipts, 'write_receipt', receipt_disk_full)
    window.runner.start('registry-repair', lambda cancel, progress: window.service.repair_registry([rows[0]['identity']]))
    wait_for(app, lambda: window.runner.task is None)
    assert not registry.rows
    assert window.tools.registry.model.rowCount() == 0
    assert window.state['available_count'] == 1
    assert '1 registry reference(s) repaired' in window.statusBar().currentMessage()
    assert reports and 'receipt could not be saved' in reports[-1][1]
    restored = window.service.restore(window.state['records'])
    assert restored['results'][0]['ok'] and 'dead' in registry.rows


def test_force_receipt_failure_returns_completed_actions_and_refreshes_programs(system_tools, monkeypatch, tmp_path):
    window, app, registry, _ = system_tools
    program, folder = setup_force(window, registry, monkeypatch, tmp_path)
    window.programs.model.replace([program])
    review = window.service.force_preview(program)
    reports = []
    monkeypatch.setattr(window, 'show_text', lambda title, text: reports.append((title, text)))
    monkeypatch.setattr(receipts, 'write_receipt', receipt_disk_full)
    window.runner.start('force-apply', lambda cancel, progress: window.service.force_apply(
        review['token'], [str(folder)], True))
    wait_for(app, lambda: window.runner.task is None)
    assert not folder.exists() and 'ExampleApp' not in registry.rows
    assert window.programs.model.rowCount() == 0
    assert window.state['available_count'] == 2
    assert len(cleanup_log_io.read_entries(window.service.log_path)) == 2
    assert reports and 'Receipt destination is full' in reports[-1][1]
    restored = window.service.restore(window.state['records'])
    assert all(row['ok'] for row in restored['results'])
    assert (folder / 'data.txt').read_text() == 'preserved program data'
    assert 'ExampleApp' in registry.rows


def test_prune_receipt_warning_is_visible_after_copy_is_deleted(native, monkeypatch):
    window, app, scan = native
    source = scan / 'a.zip'
    info = source.stat()
    rows = window.service.archive([{'path': str(source), 'size': info.st_size,
        'mtime_ns': info.st_mtime_ns, 'reason': 'manual-review'}])['snapshot']['records']
    report = window.service.preview_prune(rows)
    reports = []
    monkeypatch.setattr(window, 'show_text', lambda title, text: reports.append((title, text)))
    monkeypatch.setattr(receipts, 'write_prune_receipt', receipt_disk_full)
    window.runner.start('prune', lambda cancel, progress: window.service.prune(report['eligible']))
    wait_for(app, lambda: window.runner.task is None)
    assert not Path(rows[0]['dest']).exists()
    assert window.state['available_count'] == 0
    assert window.state['records'][0]['state'] == 'Deleted from archive'
    assert '1 archive copy/copies deleted' in window.statusBar().currentMessage()
    assert reports and 'receipt could not be saved' in reports[-1][1]

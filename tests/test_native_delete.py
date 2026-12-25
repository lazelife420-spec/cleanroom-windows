"""Real deletion in disposable folders; registry/tasks use isolated adapters."""
# ruff: noqa: F811
from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog

import cleanup_log_io
import main as engine
import receipts
from final_zero.delete_dialog import DeleteDialog
from tests.test_qt_desktop import native, qt_app, wait_for  # noqa: F401, F811


def scan_rows(w, app):
    w.start_scan()
    wait_for(app, lambda: not w.runner.task)
    return w.cleaner.model.rows


def test_permanent_delete_button_removes_only_reviewed_files(native, monkeypatch):
    w, app, folder = native
    rows = scan_rows(w, app)
    w.cleaner.model.check_rows([0])
    def accept(dialog):
        assert dialog.page.model.rowCount() == 1
        dialog.method.setCurrentIndex(1)
        assert not dialog.accept_button.isEnabled()
        dialog.confirmation.setText('DELETE')
        assert dialog.accept_button.isEnabled()
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(DeleteDialog, 'exec', accept)
    w.delete_btn.click()
    wait_for(app, lambda: not w.runner.task)
    assert not Path(rows[0]['path']).exists()
    assert Path(rows[1]['path']).exists()
    assert (folder / 'keep.txt').exists()
    assert w.state['available_count'] == 0
    assert w.cleaner.model.rowCount() == 1
    actions = cleanup_log_io.read_entries(w.service.log_path)
    assert len(actions) == 1 and actions[0]['action'] == 'deleted'
    body = receipts.read_receipt(w.state['latest_receipt'])
    assert 'Permanently deleted items cannot be restored' in body
    assert 'Nothing was deleted' not in body


def test_cancel_delete_makes_no_changes(native, monkeypatch):
    w, app, _ = native
    rows = scan_rows(w, app)
    w.cleaner.model.check_rows([0, 1])
    monkeypatch.setattr(DeleteDialog, 'exec', lambda dialog: QDialog.DialogCode.Rejected)
    w.delete_btn.click()
    assert all(Path(r['path']).is_file() for r in rows)
    assert not w.service.log_path.exists()


def test_changed_file_is_not_deleted(native):
    w, app, _ = native
    rows = scan_rows(w, app)
    path = Path(rows[0]['path'])
    path.write_text('new content written since scan')
    result = w.service.delete([rows[0]], permanent=True)
    assert path.is_file() and not result['moved'] and len(result['failed']) == 1
    assert not result['receipt']


def test_recycle_never_falls_back_to_permanent_delete(native, monkeypatch):
    w, app, _ = native
    rows = scan_rows(w, app)
    monkeypatch.setattr(engine, 'send2trash', None)
    with pytest.raises(RuntimeError, match='No files were deleted'):
        w.service.delete(rows)
    assert all(Path(r['path']).exists() for r in rows)


def test_recycle_adapter_failure_is_recorded_as_failure(native, monkeypatch):
    w, app, _ = native
    rows = scan_rows(w, app)
    def denied(path):
        raise OSError('Recycle Bin denied this file')
    monkeypatch.setattr(engine, 'send2trash', denied)
    result = w.service.delete([rows[0]])
    assert not result['moved'] and result['failed']
    assert Path(rows[0]['path']).exists()


def test_delete_folders_removes_contents_and_preserves_sibling(native):
    w, _, folder = native
    target = folder / 'Sample App leftovers'
    (target / 'nested').mkdir(parents=True)
    (target / 'nested/cache.dat').write_bytes(b'cache')
    result = w.service.delete_leftovers([{'path': str(target)}])
    assert not target.exists()
    assert (folder / 'keep.txt').is_file()
    assert len(result['moved']) == 1 and not result['failed']
    assert result['snapshot']['available_count'] == 0


def test_protected_folder_rejects_entire_batch(native):
    w, _, folder = native
    target = folder / 'leftovers'
    target.mkdir()
    with pytest.raises(ValueError, match='protected'):
        w.service.delete_leftovers([{'path': str(target)}, {'path': str(Path.home())}])
    assert target.is_dir()


def test_system_file_protection_skips_only_protected_selection(native, monkeypatch):
    import delete_safety
    w, app, _ = native
    rows = scan_rows(w, app)
    protected = Path(rows[0]['path'])
    monkeypatch.setattr(delete_safety, '_PROTECTED_PREFIXES', [str(protected).replace('\\', '/').lower()])
    result = w.service.delete(rows, permanent=True)
    assert protected.is_file()
    assert not Path(rows[1]['path']).exists()
    assert len(result['moved']) == 1 and len(result['failed']) == 1

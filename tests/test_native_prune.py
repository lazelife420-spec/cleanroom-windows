"""Archive-only deletion review, revalidation, failures and crash recovery."""
# Pytest fixture imports intentionally share names with fixture parameters.
# ruff: noqa: F811
from pathlib import Path

import pytest

import archive_custody
import cleanup_log_io
from final_zero.prune_dialog import PruneDialog
from tests.test_qt_desktop import native, qt_app  # noqa: F401


def test_archive_delete_button_reviews_then_deletes_real_copies(native):
    from PySide6.QtCore import QTimer
    from tests.test_qt_desktop import wait_for
    window, app, folder = native
    rows = archived(window, folder)
    window._apply_snapshot(window.service.snapshot())
    window.navigate(2)
    window.archive.table.selectAll()
    reviewed = []
    timer = QTimer()
    timer.setInterval(10)
    def confirm_review():
        dialogs = [d for d in window.findChildren(PruneDialog) if d.isVisible()]
        if dialogs:
            dialog = dialogs[0]
            reviewed.append(dialog.review['eligible_count'])
            assert all(Path(r['dest']).is_file() for r in rows)
            assert not dialog.accept_button.isEnabled()
            dialog.confirmation.setText('DELETE')
            timer.stop()
            dialog.accept_button.click()
    timer.timeout.connect(confirm_review)
    timer.start()
    window.prune_btn.click()
    wait_for(app, lambda: bool(reviewed) and window.runner.task is None and window.state['available_count'] == 0)
    timer.stop()
    assert reviewed == [2]
    assert all(not Path(r['dest']).exists() for r in rows)
    assert (folder / 'keep.txt').is_file()


def archived(window, folder):
    rows = []
    for name in ('a.zip', 'b.zip'):
        path = folder / name
        stat = path.stat()
        rows.append({'path': str(path), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns,
                     'reason': 'manual-review'})
    return window.service.archive(rows)['snapshot']['records']


def test_prune_review_counts_eligible_skipped_duplicates_and_bytes(native):
    window, _, folder = native
    rows = archived(window, folder)
    missing = {'src': str(folder / 'old.zip'), 'dest': str(window.service.archive_dir / 'missing.zip')}
    review = window.service.preview_prune(rows + [rows[0], missing])
    assert review['selected_count'] == 4
    assert review['eligible_count'] == 2
    assert review['skipped_count'] == 2
    assert review['bytes'] == sum(Path(r['dest']).stat().st_size for r in rows)
    assert all(Path(r['dest']).is_file() for r in rows)
    assert any('Duplicate' in r['prune_reason'] for r in review['skipped'])


def test_prune_dialog_requires_exact_delete_and_has_actual_eligible_count(native):
    window, app, folder = native
    rows = archived(window, folder)
    review = window.service.preview_prune(rows + [rows[0]])
    dialog = PruneDialog(window, review)
    dialog.show()
    app.processEvents()
    assert dialog.page.model.rowCount() == 3
    assert dialog.accept_button.text() == 'Delete 2 eligible item(s)'
    assert not dialog.accept_button.isEnabled()
    dialog.confirmation.setText('delete')
    assert not dialog.accept_button.isEnabled()
    dialog.confirmation.setText('DELETE')
    assert dialog.accept_button.isEnabled()
    dialog.reject()
    assert all(Path(r['dest']).is_file() for r in rows)


def test_prune_deletes_only_recorded_archive_copies_and_records_receipt(native):
    window, _, folder = native
    rows = archived(window, folder)
    review = window.service.preview_prune(rows)
    result = window.service.prune(review['eligible'])
    assert len(result['pruned']) == 2 and not result['skipped']
    assert result['bytes_pruned'] == review['bytes']
    assert Path(result['receipt_path']).is_file()
    assert all(not Path(r['dest']).exists() for r in rows)
    assert (folder / 'keep.txt').read_text() == 'leave this file alone'
    assert result['snapshot']['available_count'] == 0
    assert all(r['state'] == 'Deleted from archive' for r in result['snapshot']['records'])
    assert sum(e.get('action') == 'prune' for e in cleanup_log_io.read_entries(window.service.log_path)) == 2


def test_tracked_destination_outside_archive_is_skipped(native, tmp_path):
    window, _, folder = native
    rows = archived(window, folder)
    outside = tmp_path / 'outside-copy.zip'
    outside.write_bytes(b'external archive')
    extra = {'src': str(folder / 'external.zip'), 'dest': str(outside), 'size': outside.stat().st_size,
             'action': 'archived', 'when': '2026-11-03T10:00:00'}
    cleanup_log_io.append_entries(window.service.log_path, [extra])
    result = window.service.prune([rows[0], extra])
    assert len(result['pruned']) == 1 and len(result['skipped']) == 1
    assert 'outside the configured archive' in result['skipped'][0]['reason']
    assert outside.read_bytes() == b'external archive'


def test_live_source_and_archive_root_are_never_prune_targets(native):
    window, _, folder = native
    rows = archived(window, folder)
    same = dict(rows[0], src=rows[0]['dest'], when='2026-11-03T10:00:01')
    # Keep a separate destination so this checks live-path refusal rather than collision handling.
    live = window.service.archive_dir / 'live.zip'
    live.write_bytes(b'live')
    same.update(src=str(live), dest=str(live), size=4)
    root = {'src': str(folder / 'other'), 'dest': str(window.service.archive_dir), 'size': 0,
            'action': 'archived', 'when': '2026-11-03T10:00:02'}
    cleanup_log_io.append_entries(window.service.log_path, [same, root])
    review = window.service.preview_prune([same, root])
    assert not review['eligible'] and review['skipped_count'] == 2
    assert live.read_bytes() == b'live'
    assert window.service.archive_dir.is_dir()


def test_changed_after_review_and_missing_copies_are_skipped(native):
    window, _, folder = native
    rows = archived(window, folder)
    review = window.service.preview_prune(rows)
    changed = Path(rows[0]['dest'])
    changed.write_bytes(b'x' * changed.stat().st_size)
    Path(rows[1]['dest']).unlink()
    result = window.service.prune(review['eligible'])
    assert not result['pruned'] and len(result['skipped']) == 2
    assert changed.is_file()
    assert result['receipt_path'] is None
    assert not any(r.get('action') == 'prune' for r in cleanup_log_io.read_entries(window.service.log_path))


def test_conflicting_archive_destination_and_forged_original_are_skipped(native):
    window, _, folder = native
    rows = archived(window, folder)
    conflicting = dict(rows[0], src=str(folder / 'some-other-original.zip'), event_id='another-operation')
    cleanup_log_io.append_entries(window.service.log_path, [conflicting])
    forged = dict(rows[1], src=str(folder / 'arbitrary-live.zip'))
    review = window.service.preview_prune([rows[0], forged])
    assert review['eligible_count'] == 0 and review['skipped_count'] == 2
    assert all(Path(r['dest']).is_file() for r in rows)


def test_prune_failure_preserves_copy_and_reports_successful_sibling(native, monkeypatch):
    window, _, folder = native
    rows = archived(window, folder)
    fail = rows[0]['dest']
    original = archive_custody._remove_archive_path
    def remove(path):
        if str(path) == fail:
            raise PermissionError('Archive copy is in use')
        return original(path)
    monkeypatch.setattr(archive_custody, '_remove_archive_path', remove)
    result = window.service.prune(window.service.preview_prune(rows)['eligible'])
    assert len(result['pruned']) == 1 and len(result['skipped']) == 1
    assert Path(fail).is_file()
    assert result['snapshot']['available_count'] == 1
    events = [r for r in cleanup_log_io.read_entries(window.service.log_path) if r.get('action') == 'prune']
    assert len(events) == 1 and events[0]['dest'] != fail


def test_interrupted_prune_is_recovered_from_durable_intent(native, monkeypatch):
    window, _, folder = native
    rows = archived(window, folder)
    original = cleanup_log_io.write_entries
    def fail_final_log(path, entries):
        if any(e.get('action') == 'prune' for e in entries):
            raise OSError('simulated interruption after unlink')
        return original(path, entries)
    monkeypatch.setattr(cleanup_log_io, 'write_entries', fail_final_log)
    with pytest.raises(OSError, match='simulated interruption'):
        window.service.prune(window.service.preview_prune([rows[0]])['eligible'])
    assert not Path(rows[0]['dest']).exists()
    recovered = cleanup_log_io.read_entries(window.service.log_path)
    assert sum(e.get('action') == 'prune' for e in recovered) == 1
    assert window.service.snapshot()['available_count'] == 1


def test_directory_prune_detects_changed_nested_file(native, tmp_path):
    window, _, _ = native
    source = tmp_path / 'Sample leftovers'
    (source / 'nested').mkdir(parents=True)
    (source / 'nested/cache.dat').write_bytes(b'old')
    moved = window.service.archive_leftovers([{'path': str(source)}])
    rows = [r for r in moved['snapshot']['records'] if r['restorable']]
    review = window.service.preview_prune(rows)
    copy = Path(rows[0]['dest'])
    (copy / 'nested/cache.dat').write_bytes(b'new')
    result = window.service.prune(review['eligible'])
    assert not result['pruned'] and len(result['skipped']) == 1
    assert (copy / 'nested/cache.dat').read_bytes() == b'new'


def test_directory_prune_removes_only_the_archived_directory(native, tmp_path):
    window, _, folder = native
    source = tmp_path / 'Sample leftovers'
    (source / 'nested').mkdir(parents=True)
    (source / 'nested/cache.dat').write_bytes(b'cache')
    moved = window.service.archive_leftovers([{'path': str(source)}])
    rows = [r for r in moved['snapshot']['records'] if r['restorable']]
    result = window.service.prune(window.service.preview_prune(rows)['eligible'])
    assert len(result['pruned']) == 1 and not result['skipped']
    assert not Path(rows[0]['dest']).exists()
    assert (folder / 'keep.txt').exists()


def test_link_target_is_preserved_and_link_not_eligible(native, tmp_path):
    window, _, folder = native
    rows = archived(window, folder)
    dest = Path(rows[0]['dest'])
    dest.unlink()
    outside = tmp_path / 'outside.txt'
    outside.write_bytes(b'external data')
    try:
        dest.symlink_to(outside)
    except OSError:
        pytest.skip('Creating a filesystem link requires Windows developer mode or privilege.')
    result = window.service.prune([rows[0]])
    assert not result['pruned'] and len(result['skipped']) == 1
    assert outside.read_bytes() == b'external data'
    assert dest.is_symlink()


def test_pending_prune_does_not_treat_a_broken_link_as_removed(tmp_path):
    history = tmp_path / 'history.json'
    copy = tmp_path / 'archived.zip'
    copy.write_bytes(b'archive')
    with cleanup_log_io.ActionJournal(history) as journal:
        journal.stage({'action': 'prune', 'src': str(tmp_path / 'source.zip'),
                       'dest': str(copy), 'size': 7, 'kind': 'file'})
        copy.unlink()
        try:
            copy.symlink_to(tmp_path / 'missing-target.zip')
        except OSError:
            pytest.skip('Creating a filesystem link requires Windows developer mode or privilege.')
    assert not any(e.get('action') == 'prune' for e in cleanup_log_io.read_entries(history))
    assert copy.is_symlink()

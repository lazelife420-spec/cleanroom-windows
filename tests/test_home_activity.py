"""Home follows actual recorded outcomes and current archive custody."""
from pathlib import Path

from final_zero.recent_activity import recent_action
from tests.test_qt_desktop import native as native_fixture, qt_app as qt_fixture

native = native_fixture
qt_app = qt_fixture


def candidate(path):
    info = path.stat()
    return {'path': str(path), 'size': info.st_size, 'mtime_ns': info.st_mtime_ns,
            'reason': 'manual-review'}


def test_home_tracks_real_archive_delete_restore_and_prune(native):
    window, app, folder = native
    window._apply_snapshot(window.service.snapshot())
    assert window.home_recent.text() == 'No actions recorded yet'
    assert 'read-only scan' in window.home_recovery.text()
    archive = window.service.archive([candidate(folder / 'a.zip')])
    window._apply_snapshot(archive['snapshot'])
    assert window.home_recent.text().startswith('Archived · a.zip')
    assert 'currently available' in window.home_recovery.text()
    assert window.home_recent_action.text() == 'Review recovery copy'
    window.home_recent_action.click()
    assert window.pages.currentIndex() == 2

    deleted = window.service.delete([candidate(folder / 'b.zip')], permanent=True)
    window._apply_snapshot(deleted['snapshot'])
    assert window.home_recent.text() == 'Permanently deleted · b.zip'
    assert 'cannot be undone' in window.home_recovery.text()
    window.home_recent_action.click()
    assert window.pages.currentIndex() == 3
    assert window.state['available_count'] == 1, 'Another archive copy must not imply recovery for this deletion.'

    restored = window.service.restore(window.state['records'])
    window._apply_snapshot(restored['snapshot'])
    assert window.home_recent.text() == 'Restored · a.zip'
    assert 'consumed' in window.home_recovery.text()
    assert window.home_receipt.text() == 'Latest saved receipt'
    assert 'earlier action' in window.home_receipt.toolTip()

    archive = window.service.archive([candidate(folder / 'a.zip')])
    available = [record for record in archive['snapshot']['records'] if record['restorable']]
    review = window.service.preview_prune(available)
    pruned = window.service.prune(review['eligible'])
    window._apply_snapshot(pruned['snapshot'])
    assert window.home_recent.text() == 'Archive copy deleted · a.zip'
    assert 'no longer be restored' in window.home_recovery.text()
    assert window._home_recent_page == 3


def test_home_does_not_offer_recovery_for_missing_latest_copy(native):
    window, _, folder = native
    result = window.service.archive([candidate(folder / 'a.zip')])
    Path(result['moved'][0]['dest']).unlink()
    window._apply_snapshot(window.service.snapshot())
    assert 'archive copy missing' in window.home_recovery.text()
    assert window.home_recent_action.text() == 'Inspect archive'


def test_home_reports_legacy_failure_and_recycle_without_inventing_recovery():
    for failure in (False, 0, None):
        failed = recent_action({'actions': [{'action': 'restore', 'src': 'test.txt', 'ok': failure}]})
        assert 'unsuccessful' in failed['headline']
        assert 'No successful outcome' in failed['detail']
    recycled = recent_action({'actions': [{'action': 'trashed', 'src': 'test.txt'}]})
    assert 'Windows Recycle Bin' in recycled['detail']
    assert 'no archive copy' in recycled['detail']


def test_home_does_not_treat_duplicate_legacy_records_as_recoverable():
    row = {'action': 'archived', 'src': 'test.txt', 'dest': 'archive/test.txt'}
    summary = recent_action({'actions': [row], 'records': [dict(row, restorable=True)] * 2})
    assert 'unavailable' in summary['detail']
    assert summary['next_label'] == 'Inspect archive'


def test_home_next_action_selects_exact_record_despite_previous_filters(native):
    window, app, folder = native
    archived = window.service.archive([candidate(folder / 'a.zip')])
    window._apply_snapshot(archived['snapshot'])
    window.archive.search.setText('unrelated search')
    window.archive_filter.setCurrentIndex(window.archive_filter.findData('restored'))
    window.home_recent_action.click()
    app.processEvents()
    assert window.pages.currentWidget() is window.archive
    assert window.archive.selected()[0]['event_id'] == archived['moved'][0]['event_id']
    deleted = window.service.delete([candidate(folder / 'b.zip')], permanent=True)
    window._apply_snapshot(deleted['snapshot'])
    window.activity.search.setText('unrelated search')
    window.home_recent_action.click()
    app.processEvents()
    assert window.pages.currentWidget() is window.activity
    assert window.activity.selected()[0]['action'] == 'deleted'
    assert window.activity.selected()[0]['src'] == str(folder / 'b.zip')

"""Page state helpers."""
from ui.page_state import (
    EMPTY_DONE,
    IDLE_READY,
    LIMIT_REACHED_WITH_RESULTS,
    LOADING,
    RECEIPT_READY,
    RESULTS_READY,
    STOPPED_EMPTY,
    STOPPED_WITH_RESULTS,
    cleaner_page_state,
    home_page_state,
)


def test_cleaner_idle_ready():
    state, hero, _, footer = cleaner_page_state()
    assert state == IDLE_READY
    assert hero == 'Ready to scan'
    assert footer == 'Ready to scan.'


def test_cleaner_loading():
    state, hero, _, footer = cleaner_page_state(loading=True)
    assert state == LOADING
    assert 'Scanning' in hero
    assert 'Scanning' in footer


def test_cleaner_loading_with_progress():
    state, hero, sub, footer = cleaner_page_state(
        loading=True,
        progress={
            'current_folder': r'C:\Downloads',
            'files_checked': 644,
            'candidates_found': 2,
            'reclaimable_label': '1.20MB',
            'elapsed_s': 12,
        },
    )
    assert state == LOADING
    # Hero subtitle stays generic — the raw current-folder path is shown only
    # in the scan card (middle-truncated with a tooltip), not duplicated here.
    assert 'Downloads' not in sub
    assert sub == 'Scanning your selected locations for archive candidates.'
    assert '644' in footer
    assert '2 candidate' in footer


def test_cleaner_scan_stopped_empty():
    state, hero, _, footer = cleaner_page_state(stopped=True)
    assert state == STOPPED_EMPTY
    assert hero == 'Scan stopped'
    assert 'no candidates found yet' in footer.lower()


def test_home_scan_stopped_empty():
    state, hero, _, status = home_page_state(stopped=True)
    assert state == STOPPED_EMPTY
    assert 'Scan stopped' in hero
    assert 'no candidates found yet' in status.lower()


def test_cleaner_scan_stopped_with_results():
    state, hero, _, footer = cleaner_page_state(
        stopped=True, count=13249, checked=13249, scan_done=True)
    assert state == STOPPED_WITH_RESULTS
    assert hero == 'Scan stopped'
    assert footer == 'Scan stopped — 13,249 candidate(s) kept for review.'


def test_home_scan_stopped_with_results():
    state, hero, _, status = home_page_state(
        stopped=True, count=7, checked=7, scan_done=True)
    assert state == STOPPED_WITH_RESULTS
    assert 'Scan stopped' in hero
    assert status == 'Scan stopped — 7 candidate(s) kept for review.'


def test_cleaner_limit_reached_with_results():
    state, hero, _, footer = cleaner_page_state(
        limit_reached=True, count=500, checked=500, scan_done=True)
    assert state == LIMIT_REACHED_WITH_RESULTS
    assert 'limit' in hero.lower()
    assert '500 candidate(s) kept for review' in footer


def test_cleaner_empty_after_scan():
    state, hero, _, footer = cleaner_page_state(scan_done=True, count=0)
    assert state == EMPTY_DONE
    assert hero == 'Scan complete'
    assert 'no archive candidates' in footer.lower()


def test_cleaner_receipt_ready():
    state, hero, _, footer = cleaner_page_state(count=5, checked=3, scan_done=True)
    assert state == RECEIPT_READY
    assert 'Receipt preview available' in hero


def test_cleaner_review_ready_from_cache():
    state, hero, _, footer = cleaner_page_state(cached_count=2)
    assert state == RESULTS_READY
    assert hero == 'Review ready'
    assert '2 candidate' in footer


def test_home_empty_after_scan():
    state, hero, _, _ = home_page_state(scan_done=True)
    assert state == EMPTY_DONE
    assert hero == 'Scan complete'


def test_home_review_ready_from_cache():
    state, hero, _, status = home_page_state(cached_count=2)
    assert state == RESULTS_READY
    assert hero == 'Review ready'
    assert 'Review ready' in status


def test_home_archive_complete():
    state, hero, _, status = home_page_state(phase='archived')
    assert state == EMPTY_DONE
    assert hero == 'Archive complete'
    assert 'Archive complete' in status

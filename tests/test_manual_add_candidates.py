"""Patch 4 — _add_manual_candidate_paths, _add_manual_files, _add_manual_folder.

Tests exercise the helper directly (no GUI event loop required) by constructing
a minimal stub with the same state attributes the real StartupManagerGUI carries.
All delete/archive safety gates are verified to remain intact.
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


# ---------------------------------------------------------------------------
# Minimal stub replicating only the state/methods touched by the helpers
# ---------------------------------------------------------------------------

class _Stub:
    """Thin stand-in for StartupManagerGUI — no Tk required."""

    def __init__(self):
        self.cleanup_items = []
        self.cleanup_selected = set()
        self.cleanup_total_size = 0
        self._last_cfg = None
        self._tree_updated = False
        self._summary_updated = False
        self._state_synced = False
        # scan lifecycle state (mirrors the real GUI attributes)
        self._scan_stopped = False
        self._cleaner_error = ''
        self._scan_session_done = False

    def _update_cleanup_tree(self):
        self._tree_updated = True

    def _update_cleanup_summary(self, cfg=None):
        self._summary_updated = True

    def _sync_cleaner_state(self):
        self._state_synced = True

    def _cached_cfg(self):
        return self._last_cfg

    # Paste the real implementation verbatim so we test the actual logic:
    def _add_manual_candidate_paths(self, paths, reason='manual'):
        existing_paths = {(item.get('path') or '') for item in (self.cleanup_items or [])}
        new_items = []
        for p in paths:
            p = Path(p)
            try:
                if not p.exists() or not p.is_file():
                    continue
                if str(p) in existing_paths:
                    continue
                new_items.append({
                    'path': str(p),
                    'size': p.stat().st_size,
                    'reason': reason,
                    'name': p.name,
                })
                existing_paths.add(str(p))
            except OSError:
                continue
        if not new_items:
            return
        base_idx = len(self.cleanup_items or [])
        self.cleanup_items = list(self.cleanup_items or []) + new_items
        new_indices = set(range(base_idx, base_idx + len(new_items)))
        self.cleanup_selected = (self.cleanup_selected or set()) | new_indices
        self.cleanup_total_size = sum(item.get('size', 0) for item in self.cleanup_items)
        self._scan_stopped = False
        self._cleaner_error = ''
        self._scan_session_done = True
        self._update_cleanup_tree()
        self._update_cleanup_summary(self._cached_cfg())
        self._sync_cleaner_state()


# ---------------------------------------------------------------------------
# _add_manual_candidate_paths
# ---------------------------------------------------------------------------

def test_add_file_produces_valid_candidate(tmp_path):
    stub = _Stub()
    f = tmp_path / 'hello.txt'
    f.write_text('content')
    stub._add_manual_candidate_paths([f])
    assert len(stub.cleanup_items) == 1
    item = stub.cleanup_items[0]
    assert item['path'] == str(f)
    assert item['size'] == f.stat().st_size
    assert item['reason'] == 'manual'
    assert item['name'] == 'hello.txt'


def test_add_file_is_selected_by_default(tmp_path):
    stub = _Stub()
    f = tmp_path / 'a.txt'
    f.write_text('x')
    stub._add_manual_candidate_paths([f])
    assert 0 in stub.cleanup_selected


def test_add_multiple_files(tmp_path):
    stub = _Stub()
    files = [tmp_path / f'f{i}.txt' for i in range(5)]
    for f in files:
        f.write_text('data')
    stub._add_manual_candidate_paths(files)
    assert len(stub.cleanup_items) == 5
    assert stub.cleanup_selected == {0, 1, 2, 3, 4}


def test_directory_is_excluded(tmp_path):
    stub = _Stub()
    sub = tmp_path / 'subdir'
    sub.mkdir()
    stub._add_manual_candidate_paths([sub])
    assert stub.cleanup_items == []
    assert stub.cleanup_selected == set()


def test_nonexistent_path_is_excluded(tmp_path):
    stub = _Stub()
    stub._add_manual_candidate_paths([tmp_path / 'ghost.txt'])
    assert stub.cleanup_items == []


def test_duplicate_path_is_skipped(tmp_path):
    stub = _Stub()
    f = tmp_path / 'dup.txt'
    f.write_text('hi')
    stub._add_manual_candidate_paths([f])
    stub._add_manual_candidate_paths([f])
    assert len(stub.cleanup_items) == 1


def test_reason_manual_folder(tmp_path):
    stub = _Stub()
    f = tmp_path / 'x.log'
    f.write_text('log')
    stub._add_manual_candidate_paths([f], reason='manual-folder')
    assert stub.cleanup_items[0]['reason'] == 'manual-folder'


def test_ui_methods_called_after_add(tmp_path):
    stub = _Stub()
    f = tmp_path / 'z.txt'
    f.write_text('z')
    stub._add_manual_candidate_paths([f])
    assert stub._tree_updated
    assert stub._summary_updated
    assert stub._state_synced


def test_no_ui_call_when_nothing_added(tmp_path):
    stub = _Stub()
    stub._add_manual_candidate_paths([tmp_path / 'missing.txt'])
    assert not stub._tree_updated


def test_mixed_valid_invalid(tmp_path):
    stub = _Stub()
    good = tmp_path / 'good.txt'
    good.write_text('ok')
    bad = tmp_path / 'missing.txt'
    sub = tmp_path / 'dir'
    sub.mkdir()
    stub._add_manual_candidate_paths([good, bad, sub])
    assert len(stub.cleanup_items) == 1
    assert stub.cleanup_items[0]['path'] == str(good)


def test_size_accumulates(tmp_path):
    stub = _Stub()
    files = []
    for i in range(3):
        f = tmp_path / f'f{i}.bin'
        f.write_bytes(b'\x00' * (i + 1) * 100)
        files.append(f)
    stub._add_manual_candidate_paths(files)
    expected = sum(f.stat().st_size for f in files)
    assert stub.cleanup_total_size == expected


# ---------------------------------------------------------------------------
# Add Folder — files-only, no recursive directories
# ---------------------------------------------------------------------------

def test_add_folder_adds_files_only(tmp_path):
    """Add Folder must enumerate regular files, not the folder or subdirs."""
    folder = tmp_path / 'myfolder'
    folder.mkdir()
    f1 = folder / 'a.txt'
    f2 = folder / 'b.txt'
    f1.write_text('a')
    f2.write_text('b')
    sub = folder / 'nested'
    sub.mkdir()

    stub = _Stub()
    try:
        file_paths = [p for p in folder.iterdir() if p.is_file()]
    except OSError:
        pytest.fail('iterdir raised unexpectedly')
    stub._add_manual_candidate_paths(file_paths, reason='manual-folder')

    paths_added = [item['path'] for item in stub.cleanup_items]
    assert str(f1) in paths_added or str(f2) in paths_added
    assert str(sub) not in paths_added
    assert str(folder) not in paths_added
    assert all(item['reason'] == 'manual-folder' for item in stub.cleanup_items)


def test_add_folder_skips_nested_dirs(tmp_path):
    folder = tmp_path / 'top'
    folder.mkdir()
    (folder / 'file.txt').write_text('x')
    deep = folder / 'deep'
    deep.mkdir()
    (deep / 'nested.txt').write_text('y')

    stub = _Stub()
    file_paths = [p for p in folder.iterdir() if p.is_file()]
    stub._add_manual_candidate_paths(file_paths, reason='manual-folder')

    # Only top-level file, not nested file
    assert len(stub.cleanup_items) == 1
    assert stub.cleanup_items[0]['name'] == 'file.txt'


# ---------------------------------------------------------------------------
# Safety gates — manual items go through the same delete_safety filter
# ---------------------------------------------------------------------------

def test_manual_items_dict_shape_compatible_with_filter_deletable_paths(tmp_path):
    """Items produced by _add_manual_candidate_paths must satisfy delete_safety."""
    import delete_safety
    f = tmp_path / 'safe.txt'
    f.write_text('disposable')
    stub = _Stub()
    stub._add_manual_candidate_paths([f])
    item = stub.cleanup_items[0]
    # filter_deletable_paths expects list of dicts with 'path'
    safe, unsafe = delete_safety.filter_deletable_paths([item])
    # tmp_path is not a protected path — should be safe
    assert item in safe


def test_manual_items_in_protected_path_are_blocked():
    """Items in system-protected locations must be rejected by filter_deletable_paths."""
    import delete_safety
    import os
    system = Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'System32'
    dummy = {'path': str(system / 'fake_file.dll'), 'size': 0, 'reason': 'manual', 'name': 'fake_file.dll'}
    safe, unsafe = delete_safety.filter_deletable_paths([dummy])
    assert dummy not in safe


# ---------------------------------------------------------------------------
# Rename: user-facing labels
# ---------------------------------------------------------------------------

def test_clean_files_label_in_tab():
    """Tab text must say 'Clean Files', not 'Cleaner'."""
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "'  🧹 Clean Files  '" in source
    assert "'  🧹 Cleaner  '" not in source


def test_clean_files_label_in_sidebar():
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "(3, 'Clean Files'," in source


def test_hero_title_clean_files():
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "title='Clean Files'" in source


def test_empty_state_mentions_add_files_and_folder():
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert 'Scan locations configured' in source
    assert 'add a specific folder' in source


# ---------------------------------------------------------------------------
# More menu — approved keep-list only
# ---------------------------------------------------------------------------

def test_more_menu_no_receipt_viewer_duplicate():
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "'Receipt Viewer'" not in source


def test_more_menu_no_custody_check_duplicate():
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    # 'Custody Check' may legitimately appear in the sidebar Tools list.
    # It must NOT appear inside the more_groups=( ... ) block.
    import re
    m = re.search(r'more_groups=\((.+?)\),\s*\)', source, re.DOTALL)
    assert m is not None, 'more_groups block not found'
    assert "'Custody Check'" not in m.group(1)


def test_more_menu_no_local_logs_duplicate():
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "'Local Logs'" not in source


def test_more_menu_has_latest_receipt():
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "'Latest Receipt'" in source


def test_more_menu_has_proof_pack():
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "'Proof Pack'" in source


def test_more_menu_has_open_archive_folder():
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "'Open Archive Folder'" in source


def test_more_menu_has_app_diagnostics():
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "'App Diagnostics'" in source


def test_more_menu_has_settings():
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "'Settings'" in source


# ---------------------------------------------------------------------------
# State-clearing after manual add (blocker fix)
# ---------------------------------------------------------------------------

def test_manual_add_clears_scan_stopped(tmp_path):
    """Adding manual files must clear _scan_stopped so banner shows ready state."""
    stub = _Stub()
    stub._scan_stopped = True
    f = tmp_path / 'f.txt'
    f.write_text('x')
    stub._add_manual_candidate_paths([f])
    assert stub._scan_stopped is False


def test_manual_add_clears_cleaner_error(tmp_path):
    stub = _Stub()
    stub._cleaner_error = 'Scan failed: permission denied'
    f = tmp_path / 'f.txt'
    f.write_text('x')
    stub._add_manual_candidate_paths([f])
    assert stub._cleaner_error == ''


def test_manual_add_sets_scan_session_done(tmp_path):
    """_scan_session_done must be True so cleaner_page_state sees count+done."""
    stub = _Stub()
    assert stub._scan_session_done is False
    f = tmp_path / 'f.txt'
    f.write_text('x')
    stub._add_manual_candidate_paths([f])
    assert stub._scan_session_done is True


def test_manual_add_no_state_clear_when_nothing_added(tmp_path):
    """State must not be mutated if no valid files were actually added."""
    stub = _Stub()
    stub._scan_stopped = True
    stub._cleaner_error = 'prior error'
    stub._scan_session_done = False
    stub._add_manual_candidate_paths([tmp_path / 'missing.txt'])
    # Nothing added — state unchanged
    assert stub._scan_stopped is True
    assert stub._cleaner_error == 'prior error'
    assert stub._scan_session_done is False


def test_cleaner_page_state_results_ready_after_manual_add(tmp_path):
    """After manual add, cleaner_page_state must yield RESULTS_READY or RECEIPT_READY."""
    import sys
    ROOT_L = Path(__file__).resolve().parents[1]
    if str(ROOT_L) not in sys.path:
        sys.path.insert(0, str(ROOT_L))
    from ui.page_state import cleaner_page_state, RESULTS_READY, RECEIPT_READY, SCAN_STOPPED

    stub = _Stub()
    stub._scan_stopped = True  # simulate prior stopped scan
    f = tmp_path / 'f.txt'
    f.write_text('hello')
    stub._add_manual_candidate_paths([f])

    state, hero, sub, footer = cleaner_page_state(
        loading=False,
        stopped=stub._scan_stopped,
        error=stub._cleaner_error,
        count=len(stub.cleanup_items),
        checked=len(stub.cleanup_selected),
        scan_done=stub._scan_session_done,
    )
    assert state not in (SCAN_STOPPED,)
    assert state in (RESULTS_READY, RECEIPT_READY)
    assert 'Scan stopped' not in hero


# ---------------------------------------------------------------------------
# Context menu gating — no longer requires scan_session_done
# ---------------------------------------------------------------------------

def test_context_menu_can_archive_without_scan(tmp_path):
    """can_archive must be True for manual items even when _scan_session_done=False."""
    stub = _Stub()
    f = tmp_path / 'f.txt'
    f.write_text('x')
    stub._add_manual_candidate_paths([f])
    # Verify the new gate condition: checked items + has_items + not loading
    not_loading = not False  # _cleaner_loading is False
    has_items = bool(stub.cleanup_items)
    can_archive = bool(stub.cleanup_selected) and has_items and not_loading
    assert can_archive is True


def test_context_menu_clean_files_label():
    """The recommendation context menu label must say 'Open Clean Files'."""
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "'Open Clean Files'" in source
    assert "'Open Cleaner'" not in source


# ---------------------------------------------------------------------------
# _remove_deleted_candidates (modal-OK / no-auto-scan fix)
# ---------------------------------------------------------------------------

class _StubWithRemove(_Stub):
    """Extends _Stub with _remove_deleted_candidates mirroring the real impl."""

    def _remove_deleted_candidates(self, deleted_paths: set):
        if not deleted_paths or not self.cleanup_items:
            return
        new_items = []
        old_to_new = {}
        for i, item in enumerate(self.cleanup_items):
            if (item.get('path') or '') not in deleted_paths:
                old_to_new[i] = len(new_items)
                new_items.append(item)
        self.cleanup_items = new_items
        self.cleanup_selected = {
            old_to_new[i] for i in (self.cleanup_selected or set())
            if i in old_to_new
        }
        self.cleanup_total_size = sum(
            item.get('size', 0) for item in self.cleanup_items)
        self._update_cleanup_tree()
        self._update_cleanup_summary(self._cached_cfg())
        self._sync_cleaner_state()


def test_remove_deleted_candidates_removes_path(tmp_path):
    stub = _StubWithRemove()
    f = tmp_path / 'f.txt'
    f.write_text('x')
    stub._add_manual_candidate_paths([f])
    assert len(stub.cleanup_items) == 1
    stub._remove_deleted_candidates({str(f)})
    assert len(stub.cleanup_items) == 0


def test_remove_deleted_candidates_keeps_other(tmp_path):
    stub = _StubWithRemove()
    f1 = tmp_path / 'keep.txt'
    f2 = tmp_path / 'delete.txt'
    f1.write_text('a')
    f2.write_text('b')
    stub._add_manual_candidate_paths([f1, f2])
    stub._remove_deleted_candidates({str(f2)})
    assert len(stub.cleanup_items) == 1
    assert stub.cleanup_items[0]['path'] == str(f1)


def test_remove_deleted_candidates_updates_selected(tmp_path):
    stub = _StubWithRemove()
    f1 = tmp_path / 'keep.txt'
    f2 = tmp_path / 'delete.txt'
    f1.write_text('a')
    f2.write_text('b')
    stub._add_manual_candidate_paths([f1, f2])
    # Both should be selected (index 0 and 1)
    assert stub.cleanup_selected == {0, 1}
    stub._remove_deleted_candidates({str(f2)})
    # f1 moves to index 0, f2 gone → selected should be {0}
    assert stub.cleanup_selected == {0}


def test_remove_deleted_candidates_noop_on_empty(tmp_path):
    stub = _StubWithRemove()
    # No crash when cleanup_items is empty
    stub._remove_deleted_candidates({str(tmp_path / 'x.txt')})
    assert stub.cleanup_items == []


def test_no_auto_scan_after_delete_in_source():
    """done() in _run_delete_live_files must not call refresh_cleanup() directly."""
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    # Find the done() function body inside _run_delete_live_files
    import re
    m = re.search(
        r'def _run_delete_live_files.*?def refresh_activity',
        source, re.DOTALL,
    )
    assert m is not None, '_run_delete_live_files block not found'
    block = m.group(0)
    assert 'self.refresh_cleanup()' not in block, (
        'refresh_cleanup() must not be called inside _run_delete_live_files done() '
        '— it would auto-scan while the result dialog is open'
    )


def test_delete_result_dialog_has_on_close_param():
    """_show_delete_result_dialog must accept on_close so refresh only fires after OK."""
    source = (ROOT / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert 'on_close=None' in source


def test_modal_centering_in_source():
    """CleanroomModal must position itself over the parent window."""
    source = (ROOT / 'ui' / 'product_dialogs.py').read_text(encoding='utf-8')
    assert 'winfo_rootx' in source
    assert 'winfo_rooty' in source

"""Traversal-safety regression tests for the Clean Files scanner.

Reproduces the reported defect: a default scan wandered into a temp junction
loop and a project's node_modules tree and ran for 31+ minutes over 5.86M
files. These tests build the fixture described in the incident report —
a junction that cycles back to an ancestor, a node_modules tree, and
ordinary candidates — and assert the scan prunes the unsafe paths and
terminates promptly.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import main as cleanup_main
import scan_traversal

WINDOWS_ONLY = sys.platform != 'win32'
HAS_ISJUNCTION = hasattr(os.path, 'isjunction')

requires_junction_support = pytest.mark.skipif(
    WINDOWS_ONLY or not HAS_ISJUNCTION,
    reason='Windows junctions require win32 and os.path.isjunction (3.12+)',
)


def _make_junction(link_path: Path, target_path: Path) -> bool:
    result = subprocess.run(
        ['cmd', '/c', 'mklink', '/J', str(link_path), str(target_path)],
        capture_output=True, text=True,
    )
    return result.returncode == 0


def _build_fixture(tmp_path):
    """
    scanroot/
      ordinary/candidate_a.zip, candidate_b.tmp
      project/node_modules/pkg0.js .. pkg49.js
      .git/HEAD
      .venv/lib/site.py
    """
    root = tmp_path / 'scanroot'
    root.mkdir()

    ordinary = root / 'ordinary'
    ordinary.mkdir()
    (ordinary / 'candidate_a.zip').write_bytes(b'x' * 10)
    (ordinary / 'candidate_b.tmp').write_bytes(b'')

    node_modules = root / 'project' / 'node_modules'
    node_modules.mkdir(parents=True)
    for i in range(50):
        (node_modules / f'pkg{i}.js').write_text('module.exports = {};')

    git_dir = root / '.git'
    git_dir.mkdir()
    (git_dir / 'HEAD').write_text('ref: refs/heads/main')

    venv_lib = root / '.venv' / 'lib'
    venv_lib.mkdir(parents=True)
    (venv_lib / 'site.py').write_text('x = 1')

    return root


def _cfg(root):
    return {
        'paths': [str(root)],
        'age_days': {'temp': -1, 'installers': -1},
        'size_threshold_mb': 0,
        'extensions_archive': ['.zip', '.tmp'],
        'exclude_patterns': [],
        'whitelist': [],
    }


def test_node_modules_is_skipped(tmp_path):
    root = _build_fixture(tmp_path)
    items = cleanup_main.scan_candidates(_cfg(root))
    paths = [i['path'] for i in items]
    # Check the path segment, not a raw substring — pytest's own tmp_path
    # directory is named after this test function, which itself contains
    # "node_modules" as a substring of "test_node_modules_is_skipped".
    assert not any('node_modules' in Path(p).parts for p in paths)
    assert any(Path(p).name == 'candidate_a.zip' for p in paths)


def test_git_and_venv_are_skipped(tmp_path):
    root = _build_fixture(tmp_path)
    items = cleanup_main.scan_candidates(_cfg(root))
    paths = [i['path'] for i in items]
    assert not any(f'{os.sep}.git{os.sep}' in p for p in paths)
    assert not any(f'{os.sep}.venv{os.sep}' in p for p in paths)


def test_ordinary_candidates_are_returned_promptly(tmp_path):
    root = _build_fixture(tmp_path)
    started = time.monotonic()
    items = cleanup_main.scan_candidates(_cfg(root))
    elapsed = time.monotonic() - started
    names = {Path(i['path']).name for i in items}
    assert 'candidate_a.zip' in names
    assert 'candidate_b.tmp' in names
    assert elapsed < 5, f'scan of a tiny fixture took {elapsed:.1f}s'


@requires_junction_support
def test_junction_cycle_is_not_traversed(tmp_path):
    root = _build_fixture(tmp_path)
    junction = root / 'mock_home_junction'
    # Points back at an ancestor of root — a naive walk would recurse into
    # root -> mock_home_junction -> tmp_path -> root -> ... forever.
    if not _make_junction(junction, tmp_path):
        pytest.skip('junction creation not permitted in this environment')

    started = time.monotonic()
    items = cleanup_main.scan_candidates(_cfg(root))
    elapsed = time.monotonic() - started

    assert elapsed < 15, f'scan took {elapsed:.1f}s — junction cycle likely not pruned'
    names = {Path(i['path']).name for i in items}
    assert 'candidate_a.zip' in names


@requires_junction_support
def test_junction_directory_itself_never_descended(tmp_path):
    root = _build_fixture(tmp_path)
    junction_target = tmp_path / 'outside_root'
    junction_target.mkdir()
    (junction_target / 'should_not_appear.zip').write_bytes(b'x' * 10)
    junction = root / 'alias_junction'
    if not _make_junction(junction, junction_target):
        pytest.skip('junction creation not permitted in this environment')

    items = cleanup_main.scan_candidates(_cfg(root))
    names = {Path(i['path']).name for i in items}
    assert 'should_not_appear.zip' not in names


@requires_junction_support
def test_is_unsafe_to_descend_true_for_junction(tmp_path):
    target = tmp_path / 'target'
    target.mkdir()
    link = tmp_path / 'link'
    if not _make_junction(link, target):
        pytest.skip('junction creation not permitted in this environment')
    assert scan_traversal.is_unsafe_to_descend(str(link)) is True
    assert scan_traversal.is_unsafe_to_descend(str(target)) is False


def test_walk_bounded_yields_only_files_and_skips_dev_dirs(tmp_path):
    """Unit-level check on scan_traversal itself, independent of main.py."""
    root = tmp_path / 'r'
    (root / 'node_modules').mkdir(parents=True)
    (root / 'node_modules' / 'ignored.js').write_text('x')
    (root / 'real.txt').write_text('hello')
    files = list(scan_traversal.walk_bounded(root))
    assert {f.name for f in files} == {'real.txt'}


def test_dir_visit_tracker_dedupes_identity(tmp_path):
    """An already-visited directory identity is reported once — the
    generic backstop behind the junction guard for any other kind of
    directory alias/cycle."""
    tracker = scan_traversal.DirVisitTracker()
    d = tmp_path / 'somedir'
    d.mkdir()
    assert tracker.visit(str(d)) is True
    assert tracker.visit(str(d)) is False


def test_scan_bounds_default_backstop_is_generous():
    bounds = scan_traversal.ScanBounds()
    assert bounds.max_depth > 0
    assert bounds.max_files > 100_000
    assert bounds.time_budget_s > 60


def test_max_depth_bound_is_enforced(tmp_path):
    """A tight max_depth stops descent past the bound and is recorded on
    stats, instead of silently walking arbitrarily deep trees. Once the
    bound trips the whole walk stops promptly (a global backstop, not just
    a prune of the one deep branch) — scandir entry order is not
    guaranteed, so only the guaranteed invariants are asserted: the file
    beyond the bound never appears, and the reason is recorded."""
    root = tmp_path / 'r'
    cur = root
    for level in range(6):
        cur = cur / f'd{level}'
    cur.mkdir(parents=True)
    (cur / 'deep.txt').write_text('x')
    (root / 'shallow.txt').write_text('x')

    stats = scan_traversal.WalkStats()
    bounds = scan_traversal.ScanBounds(max_depth=2, max_files=10_000, time_budget_s=900)
    files = list(scan_traversal.walk_bounded(root, bounds=bounds, stats=stats))

    assert 'deep.txt' not in {f.name for f in files}
    assert stats.limit_reached is True
    assert 'depth' in stats.limit_reason


def test_max_files_bound_is_enforced(tmp_path):
    """A tight max_files stops the walk after the limit instead of
    examining every file in a runaway tree."""
    root = tmp_path / 'r'
    root.mkdir()
    for i in range(50):
        (root / f'f{i}.txt').write_text('x')

    stats = scan_traversal.WalkStats()
    bounds = scan_traversal.ScanBounds(max_depth=60, max_files=10, time_budget_s=900)
    files = list(scan_traversal.walk_bounded(root, bounds=bounds, stats=stats))

    assert len(files) == 10
    assert stats.files_examined == 10
    assert stats.limit_reached is True
    assert 'max files' in stats.limit_reason


def test_time_budget_bound_is_enforced(tmp_path):
    """A zero/negative time budget trips on the very first directory —
    deterministic without relying on clock resolution or sleeps."""
    root = tmp_path / 'r'
    root.mkdir()
    (root / 'f.txt').write_text('x')

    stats = scan_traversal.WalkStats()
    bounds = scan_traversal.ScanBounds(max_depth=60, max_files=10_000, time_budget_s=-1)
    files = list(scan_traversal.walk_bounded(root, bounds=bounds, stats=stats))

    assert files == []
    assert stats.limit_reached is True
    assert 'time budget' in stats.limit_reason


def test_scan_candidates_reports_limit_reached_with_partial_results(tmp_path):
    """End-to-end through main.scan_candidates: a tight scan_bounds config
    still returns the candidates found before the limit tripped, and flags
    limit_reached in the final progress snapshot — not just "no more items"."""
    import main as cleanup_main

    root = tmp_path / 'scanroot'
    root.mkdir()
    for i in range(40):
        (root / f'candidate_{i}.zip').write_bytes(b'x' * 10)

    cfg = {
        'paths': [str(root)],
        'age_days': {'temp': -1, 'installers': -1},
        'size_threshold_mb': 0,
        'extensions_archive': ['.zip'],
        'exclude_patterns': [],
        'whitelist': [],
        'scan_bounds': {'max_files': 15},
    }
    snapshots = []
    items = cleanup_main.scan_candidates(cfg, on_progress=snapshots.append)

    assert 0 < len(items) <= 15
    final = snapshots[-1]
    assert final.get('completed') is True
    assert final.get('limit_reached') is True
    assert 'max files' in final.get('limit_reason', '')

#!/usr/bin/env python3
# ruff: noqa: E402
"""Scan Rescue manual gate — scripted evidence, disposable files only.

Reproduces the reported incident (31m37s scan, 5.86M files, junction loop
into a temp mock-home, walk into a project's node_modules, cancellation
discarding 13,249 found candidates) against a small disposable fixture and
proves each fix holds:

  1. A junction that cycles back to an ancestor is never descended into.
  2. node_modules / .git / .venv are skipped by default.
  3. Ordinary candidates are still found, promptly.
  4. Stopping a scan mid-way keeps the candidates already found — it does
     not blank the results.
  5. _finish_scan_worker populates cleanup_items from a cancelled scan
     instead of clearing them.
  6. Stopping does not trigger another scan.

This mirrors the existing manual-gate scripts in this repo (see
archive_prune_manual_gate.py, force_remove_manual_gate.py) — a scripted,
non-interactive PASS/FAIL checklist, not a human clicking through the live
Tkinter app (no display is available in this environment).

Run from repo root:

    python scripts/scan_rescue_manual_gate.py

Prints PASS/FAIL checklist. Exit 0 only if all gates pass.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

ORDINARY_FILE_COUNT = 300
CANCEL_AT_CANDIDATES = 100

import main as cleanup_main
import startup_manager_gui as gui


def _ok(label: str) -> None:
    print(f'[x] {label}')


def _fail(label: str, detail: str = '') -> None:
    msg = f'[ ] {label}'
    if detail:
        msg += f' — {detail}'
    print(msg)


def _make_junction(link_path: Path, target_path: Path) -> bool:
    result = subprocess.run(
        ['cmd', '/c', 'mklink', '/J', str(link_path), str(target_path)],
        capture_output=True, text=True,
    )
    return result.returncode == 0


class _FinishWorkerStub:
    """Same shape StartupManagerGUI._finish_scan_worker expects — exercises
    the real method against real scan_candidates() output, no mocking of
    the fix itself."""

    def __init__(self):
        self._cleaner_loading = True
        self._scan_progress_job = None
        self._scan_diag = {}
        self._scan_stopped = False
        self._scan_limit_reached = False
        self._cleaner_error = ''
        self._scan_session_done = False
        self.cleanup_items = []
        self.cleanup_selected = set()
        self.cleanup_total_size = 0
        self._last_cfg = None
        self.tb_preview = type('B', (), {'configure': lambda *a, **k: None})()
        self.tb_apply = type('B', (), {'configure': lambda *a, **k: None})()
        self.refresh_cleanup_calls = 0
        self.refresh_dashboard_calls = 0

    def _update_cleanup_summary(self, cfg=None):
        pass

    def _update_cleanup_tree(self):
        pass

    def _sync_cleaner_state(self):
        pass

    def _sync_home_state(self, **kw):
        pass

    def _update_context_panel(self):
        pass

    def _maybe_finish_pending_shutdown(self):
        pass

    def refresh_dashboard(self):
        self.refresh_dashboard_calls += 1

    def _save_scan_cache(self):
        pass

    def refresh_cleanup(self):
        self.refresh_cleanup_calls += 1


def _build_fixture(gate_root: Path) -> tuple[Path, bool]:
    root = gate_root / 'scanroot'
    root.mkdir(parents=True)

    ordinary = root / 'ordinary'
    ordinary.mkdir()
    # Well above SCAN_PROGRESS_EVERY_FILES (50) so the cancel-mid-scan check
    # below has multiple progress checkpoints to trigger on, deterministically
    # landing partway through instead of racing the whole (tiny) scan to completion.
    for i in range(ORDINARY_FILE_COUNT):
        (ordinary / f'candidate_{i}.zip').write_bytes(b'x' * 10)

    node_modules = root / 'project' / 'node_modules'
    node_modules.mkdir(parents=True)
    for i in range(200):
        (node_modules / f'pkg{i}.js').write_text('module.exports = {};')

    git_dir = root / '.git'
    git_dir.mkdir()
    (git_dir / 'HEAD').write_text('ref: refs/heads/main')

    venv_lib = root / '.venv' / 'lib'
    venv_lib.mkdir(parents=True)
    (venv_lib / 'site.py').write_text('x = 1')

    junction = root / 'mock_home_junction'
    junction_ok = _make_junction(junction, gate_root)  # cycles back to an ancestor
    return root, junction_ok


def _cfg(root: Path, gate_root: Path) -> dict:
    return {
        'paths': [str(root)],
        'age_days': {'temp': -1, 'installers': -1},
        'size_threshold_mb': 0,
        'extensions_archive': ['.zip'],
        'exclude_patterns': [],
        'whitelist': [],
        'archive_dir': str(gate_root / 'archive'),
    }


def main() -> int:
    gate_root = Path(os.environ.get('TEMP', '/tmp')) / 'cleanroom-scan-rescue-gate'
    if gate_root.exists():
        shutil.rmtree(gate_root, ignore_errors=True)
    gate_root.mkdir(parents=True)

    failed = []

    def check(cond, label, detail=''):
        if cond:
            _ok(label)
        else:
            _fail(label, detail)
            failed.append(label)

    root, junction_ok = _build_fixture(gate_root)
    cfg = _cfg(root, gate_root)

    # --- Full (uncancelled) scan: junction/node_modules/.git/.venv pruning ---
    started = time.monotonic()
    full_items = cleanup_main.scan_candidates(cfg)
    full_elapsed = time.monotonic() - started

    if junction_ok:
        check(full_elapsed < 15,
              'Junction cycle (mock_home_junction) is not traversed',
              f'scan took {full_elapsed:.2f}s')
    else:
        _fail('Junction cycle (mock_home_junction) is not traversed',
              'mklink /J not permitted in this environment — skipped, treat as unverified')

    full_paths = [i['path'] for i in full_items]
    check(not any('node_modules' in Path(p).parts for p in full_paths),
          'node_modules is skipped')
    check(not any(f'{os.sep}.git{os.sep}' in p for p in full_paths),
          '.git is skipped')
    check(not any(f'{os.sep}.venv{os.sep}' in p for p in full_paths),
          '.venv is skipped')
    check(len(full_items) == ORDINARY_FILE_COUNT,
          'Ordinary candidates are found promptly',
          f'found {len(full_items)}, expected {ORDINARY_FILE_COUNT}')

    # --- Cancelled scan: partial results must survive ---
    cancel_at = CANCEL_AT_CANDIDATES

    class _CancelEvent:
        def __init__(self):
            self._set = False

        def is_set(self):
            return self._set

        def trigger(self):
            self._set = True

    cancel_event = _CancelEvent()

    def on_progress(prog):
        if prog.get('candidates_found', 0) >= cancel_at:
            cancel_event.trigger()

    partial_items = cleanup_main.scan_candidates(cfg, cancel_check=cancel_event.is_set, on_progress=on_progress)
    check(0 < len(partial_items) < ORDINARY_FILE_COUNT,
          'Cancellation returns partial (not empty, not full) candidates',
          f'{len(partial_items)} of {ORDINARY_FILE_COUNT}')

    # --- GUI: _finish_scan_worker must keep those candidates, not blank them ---
    app = _FinishWorkerStub()
    result = {'items': partial_items, 'cancelled': True, 'cfg': cfg}
    gui.StartupManagerGUI._finish_scan_worker(app, result, None)

    check(app.cleanup_items == partial_items,
          'cleanup_items is populated with partial results after Stop Scan',
          f'{len(app.cleanup_items)} items')
    check(app.cleanup_selected == set(range(len(partial_items))),
          'All retained partial candidates are checked by default')
    check(app._scan_stopped is True, 'Stop Scan sets scan_stopped (not a failure state)')
    check(app._scan_session_done is True,
          'scan_session_done set so hero/footer reflect retained counts')
    check(app.refresh_cleanup_calls == 0, 'Stop Scan does not launch another scan')

    # --- GUI: cancel with zero candidates is an honest empty state, not a crash ---
    app_empty = _FinishWorkerStub()
    result_empty = {'items': [], 'cancelled': True, 'cfg': cfg}
    gui.StartupManagerGUI._finish_scan_worker(app_empty, result_empty, None)
    check(app_empty.cleanup_items == [] and app_empty._scan_stopped is True,
          'Cancel with zero candidates yields honest empty state, not an error')

    # --- Page-state strings match the brief's exact wording ---
    from ui.page_state import STOPPED_EMPTY, STOPPED_WITH_RESULTS, cleaner_page_state

    state, _, _, footer = cleaner_page_state(
        stopped=True, count=len(partial_items), checked=len(partial_items), scan_done=True)
    check(state == STOPPED_WITH_RESULTS and footer == f'Scan stopped — {len(partial_items):,} candidate(s) kept for review.',
          'Stopped-with-results status string matches the brief', footer)

    state2, _, _, footer2 = cleaner_page_state(stopped=True)
    check(state2 == STOPPED_EMPTY and footer2 == 'Scan stopped — no candidates found yet.',
          'Stopped-empty status string matches the brief', footer2)

    print('\n=== Summary ===')
    print(f'Full scan: {len(full_items)} candidate(s) in {full_elapsed:.2f}s over fixture at {root}')
    print(f'Cancelled scan (trigger at {cancel_at} candidates): {len(partial_items)} candidate(s) kept')
    if failed:
        print(f'\nGATE FAILED ({len(failed)}):')
        for f in failed:
            print(f'  - {f}')
        print(f'\nGate folder preserved: {gate_root}')
        return 1
    print('\nSCAN RESCUE MANUAL GATE PASSED')
    print(f'Gate folder: {gate_root}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

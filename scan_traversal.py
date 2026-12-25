"""Bounded, cycle-safe directory traversal for the cleanup scanner.

A naive recursive walk (``Path.rglob``, or a hand-rolled ``os.scandir``
recursion) will happily follow a Windows directory junction or reparse point
back into an ancestor and loop forever, and will walk into dependency trees
like ``node_modules`` at full cost. Windows junctions are *not* symlinks —
``os.path.islink()`` / ``DirEntry.is_symlink()`` return ``False`` for
``IO_REPARSE_TAG_MOUNT_POINT`` — so a symlink-only guard is not enough.
``os.path.isjunction()`` (Python 3.12+) is the correct additional check.

This module centralizes the traversal-safety primitives used by both the
standard scanner (``main.py::scan_candidates``) and the opt-in performance
scanner (``performance_engine.py``).
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_SKIP_DIR_NAMES = frozenset({
    'node_modules', '.git', '.hg', '.svn', '.venv', 'venv', 'env',
    '__pycache__', 'build', 'dist', '.tox', '.mypy_cache', '.pytest_cache',
})


def is_unsafe_to_descend(entry_path) -> bool:
    """True if descending into this directory could revisit an ancestor.

    Covers both POSIX symlinks and Windows junctions/mount-point reparse
    points, which report ``is_symlink() == False`` but still alias another
    location on disk.
    """
    path_str = os.fspath(entry_path)
    try:
        if os.path.islink(path_str):
            return True
    except OSError:
        return True
    isjunction = getattr(os.path, 'isjunction', None)
    if isjunction is not None:
        try:
            if isjunction(path_str):
                return True
        except OSError:
            return True
    return False


class DirVisitTracker:
    """Tracks directory identity (device, inode) so any alias or cycle —
    junction, hardlink, or otherwise — is only ever descended into once.

    Thread-safe: the performance scanner walks multiple directory chunks
    concurrently across a thread pool and shares one tracker per scan."""

    def __init__(self):
        self._seen: set[tuple[int, int]] = set()
        self._lock = threading.Lock()

    def visit(self, path) -> bool:
        """Record ``path`` as visited. Returns False if it was already seen."""
        try:
            st = os.stat(path, follow_symlinks=False)
        except OSError:
            return True
        key = (st.st_dev, st.st_ino)
        with self._lock:
            if key in self._seen:
                return False
            self._seen.add(key)
        return True


@dataclass
class ScanBounds:
    """Backstop limits. The skip-list and junction guard are the real fix
    for runaway scans; these bounds exist so an unanticipated pathological
    tree still terminates with an honest partial result."""

    max_depth: int = 60
    max_files: int = 3_000_000
    time_budget_s: float = 900.0


@dataclass
class WalkStats:
    """Mutable, caller-owned record of what happened during a walk."""

    limit_reached: bool = False
    limit_reason: str = ''
    files_examined: int = 0
    skipped_dirs: list[str] = field(default_factory=list)


def _under_any_prefix(path, prefixes) -> bool:
    try:
        resolved = Path(path).resolve()
    except OSError:
        return False
    for prefix in prefixes:
        try:
            prefix_resolved = Path(prefix).resolve()
        except OSError:
            continue
        if resolved == prefix_resolved or prefix_resolved in resolved.parents:
            return True
    return False


def walk_bounded(
    root,
    *,
    skip_dir_names=DEFAULT_SKIP_DIR_NAMES,
    skip_path_prefixes=(),
    bounds=None,
    stats=None,
    cancel_check=None,
):
    """Yield file ``Path`` objects under ``root``.

    Prunes symlinked/junctioned directories, names in ``skip_dir_names``,
    paths under ``skip_path_prefixes`` (e.g. the Final Zero archive dir), and
    directory identities already visited. Stops quietly (without raising)
    once a ``ScanBounds`` limit trips, recording why on ``stats``.
    """
    bounds = bounds or ScanBounds()
    stats = stats if stats is not None else WalkStats()
    tracker = DirVisitTracker()
    started = time.monotonic()
    skip_prefixes = list(skip_path_prefixes)
    skip_names = {n.lower() for n in skip_dir_names}

    def _hit_limit(reason: str) -> None:
        stats.limit_reached = True
        stats.limit_reason = reason

    def _walk(dir_path, depth):
        if stats.limit_reached or (cancel_check and cancel_check()):
            return
        if depth > bounds.max_depth:
            _hit_limit(f'max depth ({bounds.max_depth}) reached at {dir_path}')
            return
        if time.monotonic() - started > bounds.time_budget_s:
            _hit_limit(f'time budget ({bounds.time_budget_s:.0f}s) reached')
            return
        try:
            it = os.scandir(dir_path)
        except OSError:
            return
        try:
            for entry in it:
                if stats.limit_reached or (cancel_check and cancel_check()):
                    return
                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if is_dir:
                    if entry.name.lower() in skip_names:
                        stats.skipped_dirs.append(entry.path)
                        continue
                    if is_unsafe_to_descend(entry.path):
                        stats.skipped_dirs.append(entry.path)
                        continue
                    if skip_prefixes and _under_any_prefix(entry.path, skip_prefixes):
                        continue
                    if not tracker.visit(entry.path):
                        continue
                    yield from _walk(entry.path, depth + 1)
                    continue
                try:
                    is_file = entry.is_file(follow_symlinks=False)
                except OSError:
                    continue
                if not is_file:
                    continue
                if stats.files_examined >= bounds.max_files:
                    _hit_limit(f'max files ({bounds.max_files}) reached')
                    return
                stats.files_examined += 1
                yield Path(entry.path)
        finally:
            it.close()

    yield from _walk(os.fspath(root), 0)

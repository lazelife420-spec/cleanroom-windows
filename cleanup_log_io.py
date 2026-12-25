"""Shared, safe read/write for Final Zero's cleanup log (cleanup_log.json).

Every entry point that reads or appends to this log should go through here so
encoding tolerance (a leading UTF-8 BOM, trailing human-readable text after
the JSON payload) and data-loss protection (never silently discard
unparseable history) stay consistent in one place, instead of being
re-implemented slightly differently -- and slightly wrong -- in each module
that touches the log.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from uuid import uuid4

_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


@contextmanager
def _locked(path):
    """Serialize a log transaction across threads and app processes."""
    path = Path(path).resolve()
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(str(path).casefold(), threading.RLock())
    with lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.with_name(path.name + '.lock').open('a+b') as handle:
            handle.seek(0, os.SEEK_END)
            if not handle.tell():
                handle.write(b'0')
                handle.flush()
            deadline = time.monotonic() + 10
            while True:
                try:
                    handle.seek(0)
                    if os.name == 'nt':
                        import msvcrt
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Another Final Zero process is updating this log.')
                    time.sleep(0.02)
            try:
                yield
            finally:
                handle.seek(0)
                if os.name == 'nt':
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle, fcntl.LOCK_UN)


def _read_base(path) -> list:
    """Return the list of log entries at `path`, or [] if it doesn't exist.

    Tolerates a leading UTF-8 BOM and text appended after the JSON payload
    (some historical writers did this). Accepts a bare list, or a legacy
    {"actions": [...]} / {"candidates": [...]} wrapper.

    Raises if the file exists but can't be parsed at all -- callers that
    want the "never silently discard" backup behavior should use
    `append_entries()` instead of catching this themselves.
    """
    p = Path(path)
    if not p.is_file():
        return []
    with open(p, 'r', encoding='utf-8-sig') as f:
        content = f.read()
    data, _ = json.JSONDecoder().raw_decode(content)
    if isinstance(data, dict):
        data = data.get('actions', data.get('candidates'))
    if not isinstance(data, list) or any(not isinstance(e, dict) for e in data):
        raise ValueError('Expected a list of action records in the cleanup log.')
    return data


def read_entries(path) -> list:
    """Read history plus completed moves from an interrupted operation journal."""
    p = Path(path)
    entries = _read_base(p)
    ids = {e.get('event_id') for e in entries if e.get('event_id')}
    for journal in p.parent.glob(p.name + '.pending-*.jsonl'):
        try:
            lines = journal.read_text(encoding='utf-8').splitlines()
        except FileNotFoundError:
            continue
        for line in lines:
            try:
                entry = json.loads(line)
                event_id = entry['event_id']
                src, dest = Path(entry['src']), Path(entry['dest'])
                removed = entry.get('action') in ('trashed', 'deleted')
                if entry.get('action') == 'restore':
                    completed = not dest.exists() and (str(entry['src']).startswith('REGISTRY::') or src.exists())
                elif entry.get('action') == 'prune':
                    # A durable prune intent is staged only for an existing
                    # archive target; removal of that destination completes it.
                    completed = not os.path.lexists(dest)
                elif entry.get('kind') == 'registry':
                    completed = dest.is_file() and dest.stat().st_size == entry['size']
                else:
                    completed = not src.exists() and (removed or (
                        dest.is_file() and dest.stat().st_size == entry['size']) or (
                        entry.get('kind') == 'directory' and dest.is_dir()))
                if completed and event_id not in ids:
                    entries.append(entry)
                    ids.add(event_id)
            except (ValueError, KeyError, OSError, TypeError):
                # A crash can leave the final journal line incomplete. Earlier
                # durable records remain readable; retain the file for recovery.
                continue
    return entries


def write_entries(path, entries: list) -> None:
    """Write `entries` as the log at `path`, plain utf-8 (no BOM)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=p.name + '.', suffix='.tmp', dir=p.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(entries, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, p)
    finally:
        Path(temp_path).unlink(missing_ok=True)


def append_entries(path, new_entries: list) -> tuple[list, str | None]:
    """Read-modify-write: append `new_entries` to the log at `path`.

    If the existing log exists but can't be parsed, it is backed up next to
    itself (never silently discarded) before starting a fresh log, and a
    human-readable warning is returned for the caller to surface however
    fits its context (print to stderr, show a dialog, etc).

    Returns (all_entries_after_append, warning_or_None).
    """
    with _locked(path):
        return _append_entries_locked(path, new_entries)


def _append_entries_locked(path, new_entries, replace_ids=()):
    p = Path(path)
    existing: list = []
    warning = None
    if p.is_file():
        try:
            existing = read_entries(p)
        except Exception as e:
            stamp = datetime.now().strftime('%Y%m%d%H%M%S%f')
            backup = p.with_name(f'{p.name}.corrupt-{stamp}')
            try:
                shutil.copy2(p, backup)
                warning = (f'existing log file could not be parsed ({e}); '
                           f'backed up to {backup} before starting a fresh log.')
            except Exception as backup_error:
                raise OSError('Cannot preserve the unreadable cleanup log; no history was replaced.') from backup_error
    existing = list(existing)
    positions = {e['event_id']: i for i, e in enumerate(existing) if e.get('event_id')}
    for entry in new_entries:
        identity = entry.get('event_id')
        if identity in positions:
            if identity in replace_ids:
                existing[positions[identity]] = entry
        else:
            if identity:
                positions[identity] = len(existing)
            existing.append(entry)
    write_entries(p, existing)
    return existing, warning


class ActionJournal:
    """Durable intents before moving, one atomic history commit per batch.

    This avoids rewriting the complete history for every file. After a crash,
    read_entries recovers staged operations whose source has moved into the
    reserved archive destination. A pending journal is removed only on commit.
    """

    def __init__(self, path):
        self.path = Path(path)
        self.journal = self.path.with_name(self.path.name + f'.pending-{uuid4().hex}.jsonl')
        self.staged_ids = set()

    def __enter__(self):
        self.lock = _locked(self.path)
        self.lock.__enter__()
        try:
            _append_entries_locked(self.path, [])
            self.handle = self.journal.open('x', encoding='utf-8')
        except BaseException:
            self.lock.__exit__(*__import__('sys').exc_info())
            raise
        return self

    def stage(self, entry):
        entry['event_id'] = uuid4().hex
        self.staged_ids.add(entry['event_id'])
        self.handle.write(json.dumps(entry) + '\n')
        self.handle.flush()
        os.fsync(self.handle.fileno())

    def commit(self, entries):
        _append_entries_locked(self.path, entries, replace_ids=self.staged_ids)
        self.handle.close()
        self.journal.unlink()

    def __exit__(self, *exc):
        self.handle.close()
        self.lock.__exit__(*exc)

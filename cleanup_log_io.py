"""Shared, safe read/write for Cleanroom's cleanup log (cleanup_log.json).

Every entry point that reads or appends to this log should go through here so
encoding tolerance (a leading UTF-8 BOM, trailing human-readable text after
the JSON payload) and data-loss protection (never silently discard
unparseable history) stay consistent in one place, instead of being
re-implemented slightly differently -- and slightly wrong -- in each module
that touches the log.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path


def read_entries(path) -> list:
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
        data = data.get('actions') or data.get('candidates') or []
    return data if isinstance(data, list) else []


def write_entries(path, entries: list) -> None:
    """Write `entries` as the log at `path`, plain utf-8 (no BOM)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(entries, indent=2), encoding='utf-8')


def append_entries(path, new_entries: list) -> tuple[list, str | None]:
    """Read-modify-write: append `new_entries` to the log at `path`.

    If the existing log exists but can't be parsed, it is backed up next to
    itself (never silently discarded) before starting a fresh log, and a
    human-readable warning is returned for the caller to surface however
    fits its context (print to stderr, show a dialog, etc).

    Returns (all_entries_after_append, warning_or_None).
    """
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
            except Exception:
                warning = f'existing log file could not be parsed ({e}); starting a fresh log.'
    existing = list(existing)
    existing.extend(new_entries)
    write_entries(p, existing)
    return existing, warning

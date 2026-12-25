"""Custody verification and OS-measured disk proof (RECEIPT Core)."""
import os
import shutil
from pathlib import Path

from receipt_core._human import human_bytes


def disk_free(path='C:\\'):
    """OS-measured free bytes on the volume containing path (0 on failure)."""
    try:
        return shutil.disk_usage(str(path)).free
    except Exception:
        return 0


def volume_of(path):
    """Drive anchor of a path ('C:\\'); safe fallback for relative paths."""
    try:
        anchor = Path(path).resolve().anchor
        return anchor or 'C:\\'
    except Exception:
        return 'C:\\'


# Entries whose `dest` is a descriptive outcome marker ("permanently deleted",
# "Recycle Bin") rather than a filesystem path. Written by main.py::apply_actions
# for permanent-delete/trash operations. Checking Path.exists() on these would
# always be False and would misreport a successful deletion as a custody gap.
_DESCRIPTIVE_DEST_ACTIONS = {'deleted', 'trashed'}

# Entries that mark a *previously archived* destination as intentionally
# removed from custody (archive_custody.py::apply_prune). The dest is a real
# path, but it is expected to be gone now — that is the point of a prune, not
# a gap. Cross-referenced below so the original 'archived' entry for the same
# destination doesn't independently register as missing.
_CUSTODY_REMOVING_ACTIONS = {'prune', 'restore'}

# Legacy/unknown-action entries (including entries with no 'action' key at
# all, which predate this field) are treated exactly as before: their dest is
# checked as a real path. This is a deny-list, not an allow-list, on purpose —
# an unrecognized action must never silently stop being checked.


def _normalize_action(action):
    """Case/whitespace-insensitive action comparison. Non-string or missing
    actions normalize to '' (never matches a real action name)."""
    if not isinstance(action, str):
        return ''
    return action.strip().lower()


def _normalize_dest(dest):
    """Normalize a dest for identity comparison (case-fold + path separators)
    so a later prune record excuses the earlier archive entry only when it's
    genuinely the same destination -- never a filename-only match, which
    could wrongly suppress a real gap for a different file that happens to
    share a name. Non-path-like values fall back to a plain string form."""
    text = str(dest)
    try:
        return os.path.normcase(os.path.normpath(text))
    except Exception:
        return text


def verify_entries(entries):
    """Custody check over cleanup-log entries: does each archived artifact
    (file, folder, or .reg export) still exist where the log says it is?

    Entries recording an intentional, successful removal from custody —
    permanent delete, trash, or archive prune — are not path-checked: their
    destination is either not a real path, or is a real path that is
    *supposed* to be gone. Only entries claiming custody of something that
    should still be retrievable are verified against the filesystem.

    Malformed entries (non-dict list items, non-string dest values) are
    skipped defensively rather than raising -- a corrupt log row must not
    crash the whole custody pass.

    Returns {'total', 'verified', 'missing', 'missing_items', 'bytes_in_custody'}.
    """
    retired_after = {}
    for position, e in enumerate(entries):
        if not isinstance(e, dict):
            continue
        if _normalize_action(e.get('action')) not in _CUSTODY_REMOVING_ACTIONS:
            continue
        if not e.get('ok', True):
            continue
        dest = e.get('dest')
        if dest:
            retired_after[_normalize_dest(dest)] = position

    sources_by_dest = {}
    for position, e in enumerate(entries):
        if not isinstance(e, dict) or not e.get('dest'):
            continue
        if _normalize_action(e.get('action')) in _DESCRIPTIVE_DEST_ACTIONS | _CUSTODY_REMOVING_ACTIONS:
            continue
        key = _normalize_dest(e['dest'])
        if position < retired_after.get(key, -1):
            continue
        sources_by_dest.setdefault(key, set()).add(_normalize_dest(e.get('src', '')))
    total = verified = 0
    missing_items = []
    bytes_in_custody = 0
    counted_dests = set()
    for position, e in enumerate(entries):
        if not isinstance(e, dict):
            continue
        dest = e.get('dest')
        if not dest:
            continue
        action = _normalize_action(e.get('action'))
        if action in _DESCRIPTIVE_DEST_ACTIONS or action in _CUSTODY_REMOVING_ACTIONS:
            continue
        if position < retired_after.get(_normalize_dest(dest), -1):
            continue
        total += 1
        dest_key = _normalize_dest(dest)
        if len(sources_by_dest.get(dest_key, ())) > 1:
            missing_items.append(f"Ambiguous archive destination: {e.get('src') or dest}")
            continue
        try:
            p = Path(dest)
        except Exception:
            missing_items.append(str(e.get('src') or dest))
            continue
        present = p.exists()
        if present and p.is_file() and e.get('event_id'):
            try:
                present = p.stat().st_size == int(e['size'])
            except (OSError, ValueError, TypeError, KeyError):
                present = False
        if present:
            verified += 1
            try:
                if dest_key in counted_dests:
                    continue
                counted_dests.add(dest_key)
                if p.is_file():
                    bytes_in_custody += p.stat().st_size
                else:
                    bytes_in_custody += sum(f.stat().st_size
                                            for f in p.rglob('*') if f.is_file())
            except Exception:
                pass
        else:
            missing_items.append(str(e.get('src') or dest))
    return {
        'total': total,
        'verified': verified,
        'missing': total - verified,
        'missing_items': missing_items,
        'bytes_in_custody': bytes_in_custody,
    }


def build_proof(before_free, after_free, entries):
    """Assemble the proof record for a completed operation."""
    claimed = 0
    for e in entries:
        try:
            claimed += int(e.get('size') or 0)
        except (TypeError, ValueError):
            pass
    return {
        'before_free': before_free,
        'after_free': after_free,
        'measured_delta': after_free - before_free,
        'claimed_bytes': claimed,
        'custody': verify_entries(entries),
    }


def format_proof(proof):
    """Receipt section: measured numbers with an honest reading of them."""
    custody = proof['custody']
    lines = [
        '  PROOF (measured by the OS, not estimated):',
        f'    Free space before:  {human_bytes(proof["before_free"])}',
        f'    Free space after:   {human_bytes(proof["after_free"])}',
        f'    Measured change:    {human_bytes(proof["measured_delta"])}',
    ]
    moved = proof['claimed_bytes']
    if proof['measured_delta'] < moved // 2:
        lines.append(f'    ({human_bytes(moved)} was MOVED to the archive, not deleted —')
        lines.append('     free space changes when you prune the archive.)')
    lines.append(f'    Custody check:      {custody["verified"]}/{custody["total"]} '
                 'archived item(s) verified present')
    if custody['missing']:
        lines.append(f'    WARNING: {custody["missing"]} item(s) NOT found in the archive!')
    return lines

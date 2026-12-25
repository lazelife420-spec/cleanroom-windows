"""Safety helpers for live-file delete actions in Final Zero.

Permanent deletion from the PC is destructive. These helpers enforce the
minimum guards the UI must pass before calling any backend delete.
"""
from __future__ import annotations

import os
from pathlib import Path


def _normalize(path: str | Path) -> str:
    """Return a lower-case forward-slash path for prefix comparisons."""
    try:
        return str(Path(path).resolve()).replace('\\', '/').lower()
    except (OSError, ValueError):
        return str(path).replace('\\', '/').lower()


def protected_prefixes() -> list[str]:
    """Return the list of protected path prefixes for this system."""
    raw = []
    for var in ('SystemRoot', 'windir',
                'ProgramFiles', 'ProgramFiles(x86)', 'ProgramData',
                'ALLUSERSPROFILE', 'APPDATA'):
        val = os.environ.get(var)
        if val:
            raw.append(val)
    # Add well-known relative paths even when env vars are missing.
    for drive in ('c:', 'C:'):
        for tail in ('windows', 'windows/system32', 'windows/syswow64',
                     'program files', 'program files (x86)', 'programdata'):
            raw.append(f'{drive}/{tail}')
    prefixes = []
    seen = set()
    for p in raw:
        norm = _normalize(p)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        prefixes.append(norm)
    return prefixes


_PROTECTED_PREFIXES = protected_prefixes()


def is_protected_path(path: str | Path) -> bool:
    """Return True if `path` must not be deleted by Final Zero.

    Protected paths include Windows system directories, program files,
    drive roots, and the current user's profile root. The check resolves
    symlinks to avoid bypasses.
    """
    if not path:
        return True
    try:
        p = Path(path)
    except (TypeError, ValueError):
        return True
    if p.drive and str(p).rstrip('\\/') == p.drive:
        return True

    # Refuse drive roots and anything without a parent.
    try:
        resolved = p.resolve()
        parts = resolved.parts
        if len(parts) <= 1:
            return True
        if len(parts) == 2 and parts[0] == parts[1].rstrip('\\/'):
            return True
    except (OSError, ValueError):
        pass

    norm = _normalize(p)
    norm_resolved = _normalize(resolved) if 'resolved' in locals() else norm
    # Credential and agent state is never a live-file cleanup target.
    for name in ('.proof-foundry', '.factory', '.codex', '.agents', '.wrangler', '.claude'):
        root = _normalize(Path.home() / name)
        if norm == root or norm.startswith(root + '/'):
            return True

    for prefix in _PROTECTED_PREFIXES:
        if norm.startswith(prefix + '/') or norm == prefix:
            return True
        if norm_resolved.startswith(prefix + '/') or norm_resolved == prefix:
            return True

    # Also refuse direct children of the user profile root (Desktop,
    # Documents, etc. are too broad as whole-folder targets).
    try:
        user_profile = Path.home().resolve()
        if resolved == user_profile or resolved.parent == user_profile and parts[-1].lower() in (
            'desktop', 'documents', 'downloads', 'pictures', 'videos', 'music',
        ):
            return True
    except (OSError, ValueError):
        pass

    return False


def filter_deletable_paths(items: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split candidate items into (safe, unsafe) based on path protection.

    Each item must contain a 'path' key pointing at the live file.
    """
    safe = []
    unsafe = []
    for item in items:
        path = item.get('path') or ''
        if is_protected_path(path):
            unsafe.append(item)
        else:
            safe.append(item)
    return safe, unsafe

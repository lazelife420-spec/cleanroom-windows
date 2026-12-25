"""Bridge from Final Zero to the optional standalone RECEIPT proof viewer.

Final Zero never depends on RECEIPT existing. This module discovers an
installed ``Receipt.exe`` through Windows App Paths (HKCU, then HKLM) and
launches it out-of-process. If no executable is registered, or if the
registered path is missing, callers fall back to Final Zero's own in-app
receipt viewer.

Local-only: this shells out to a local viewer process and nothing else. No
network, no account, no telemetry.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

try:
    import winreg
except ImportError:  # pragma: no cover
    winreg = None

APP_PATHS_KEY = r'Software\Microsoft\Windows\CurrentVersion\App Paths\Receipt.exe'


def _app_paths_exe() -> Path | None:
    """Discover Receipt.exe through Windows App Paths, preferring HKCU over HKLM.

    Returns the path only when the registry default value points to an
    existing file. Stale/missing registrations are treated as "not installed"
    so Final Zero falls back to the internal viewer.
    """
    if winreg is None:
        return None
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, APP_PATHS_KEY, 0, winreg.KEY_READ) as key:
                value, _ = winreg.QueryValueEx(key, '')
        except (OSError, FileNotFoundError):
            continue
        if not value:
            continue
        try:
            candidate = Path(value.strip('"')).expanduser().resolve()
        except Exception:
            continue
        if candidate.is_file():
            return candidate
    return None


def is_available() -> bool:
    """True when a registered Receipt.exe exists on this machine."""
    return _app_paths_exe() is not None


def open_receipt(path) -> tuple[bool, str]:
    """Launch the installed RECEIPT viewer on *path* out-of-process.

    Returns ``(ok, error)``. Never raises: Final Zero must stay alive whatever
    happens here, and the caller falls back to the in-app viewer on failure.

    The launched command is always ``Receipt.exe --open-receipt
    <absolute-receipt-path>``.
    """
    p = Path(path)
    if not p.is_file():
        return False, 'Receipt file not found.'
    exe = _app_paths_exe()
    if exe is None:
        return False, 'RECEIPT is not installed on this PC.'
    if not exe.is_file():
        return False, f'The registered RECEIPT executable is missing: {exe}'
    cmd = [str(exe), '--open-receipt', str(p.resolve())]
    try:
        subprocess.Popen(cmd, close_fds=True)
    except Exception as exc:
        return False, f'Could not start RECEIPT: {exc}'
    return True, ''

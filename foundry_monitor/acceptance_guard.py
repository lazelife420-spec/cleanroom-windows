"""Prepared disposable-guest guard, independent of Final Zero's application engine."""
from __future__ import annotations

import ctypes
import json
from pathlib import Path
import sys


def sandbox_manifest(report):
    if sys.platform != 'win32':
        raise PermissionError('Windows Sandbox is required.')
    user = ctypes.create_unicode_buffer(257)
    size = ctypes.c_ulong(len(user))
    if not ctypes.windll.advapi32.GetUserNameW(user, ctypes.byref(size)) or user.value != 'WDAGUtilityAccount':
        raise PermissionError('System acceptance is restricted to WDAGUtilityAccount in Windows Sandbox.')
    root = Path('C:/FinalZeroAcceptance').resolve(strict=True)
    report = Path(report).resolve()
    if not report.is_relative_to(root) or report.exists() or not Path('C:/FinalZeroOutput').is_dir():
        raise PermissionError('A new report inside the prepared guest workspace is required.')
    manifest = json.loads(Path('C:/FinalZeroInput/acceptance-manifest.json').read_text(encoding='utf-8-sig'))
    if manifest.get('kind') != 'cleanroom-windows-sandbox-acceptance':
        raise PermissionError('The prepared acceptance manifest is required.')
    return root, report

# -*- mode: python ; coding: utf-8 -*-
"""Canonical portable Qt build. No browser, Tk, or Python tray runtime."""
from pathlib import Path
import sys

root = Path(SPECPATH)
version_file = root / 'build' / 'native' / 'version.txt'
datas = [(str(root / 'assets' / 'brand'), 'assets/brand'),
         (str(root / 'assets' / 'materials'), 'assets/materials')]

a = Analysis(
    [str(root / 'finalzero.py')], pathex=[str(root)], binaries=[], datas=datas,
    # pywin32 loads timezone support dynamically when Task Scheduler returns
    # COM date values. Source runs can find it; frozen installs must bundle it.
    hiddenimports=['PySide6.QtSvg', 'win32timezone'], hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['tkinter', 'customtkinter', 'pystray', 'PyQt5', 'PyQt6', 'PySide2',
              'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtQml', 'PySide6.QtQuick'],
    noarchive=False, optimize=0,
)
# Qt's Windows build imports the unversioned ICU API supplied by Windows.
# A different ICU on the build machine's PATH can be collected instead;
# its version-suffixed exports then prevent QtCore from loading. Resolve
# the Windows ICU API from the OS, just as the unfrozen Qt runtime does.
if sys.platform == 'win32':
    a.binaries = [entry for entry in a.binaries
                  if Path(entry[0]).name.lower() not in {'icuuc.dll', 'icudt78.dll'}]
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name='FinalZero',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=False, disable_windowed_traceback=False,
    icon=str(root / 'assets' / 'brand' / 'final-zero-icon.ico'),
    version=str(version_file) if version_file.exists() else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='FinalZero')

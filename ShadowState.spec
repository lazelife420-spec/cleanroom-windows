"""Shadow State native workstation distribution (The Proof Foundry)."""
from pathlib import Path
import sys

root = Path(SPECPATH)
icon_path = str(root / 'assets/brand/shadow-state-icon.ico')
if not Path(icon_path).is_file():
    icon_path = str(root / 'assets/brand/foundry-monitor-icon.ico')

a = Analysis(
    [str(root / 'foundry_monitor.py')], pathex=[str(root)], binaries=[],
    datas=[(str(root / 'assets/brand'), 'assets/brand'), (str(root / 'assets/materials'), 'assets/materials')],
    hiddenimports=['PySide6.QtSvg', 'win32timezone'],
    excludes=['tkinter', 'customtkinter', 'pystray', 'PyQt5', 'PyQt6', 'PySide2',
              'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtQml', 'PySide6.QtQuick'],
    noarchive=False, optimize=0,
)
if sys.platform == 'win32':
    a.binaries = [entry for entry in a.binaries if Path(entry[0]).name.lower() not in {'icuuc.dll', 'icudt78.dll'}]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='ShadowState',
          debug=False, strip=False, upx=False, console=False,
          version=str(root / 'build/monitor/version.txt'),
          icon=icon_path)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='ShadowState')

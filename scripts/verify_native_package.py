"""Compare the canonical local Qt package with its current source and artwork."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from PyInstaller.archive.readers import CArchiveReader


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=root / 'build/native/package-integrity.json')
    args = parser.parse_args()
    executable = root / 'dist/FinalZero/FinalZero.exe'
    # Inspect the shipped executable itself, not a potentially newer build cache.
    archive = CArchiveReader(str(executable)).open_embedded_archive('PYZ.pyz')
    required_runtime_modules = ['win32timezone']
    for name in required_runtime_modules:
        if name not in archive.toc:
            raise RuntimeError(f'Required Windows runtime module is missing: {name}')
    modules = sorted('final_zero.' + path.stem for path in (root / 'final_zero').glob('*.py')
                     if path.stem != '__init__') + ['brand', 'receipt_desktop.viewer', 'startup_manager_admin']
    for name in modules:
        bundled = archive.extract(name)
        source = root.joinpath(*name.split('.')).with_suffix('.py')
        if bundled != compile(source.read_text(encoding='utf-8'), bundled.co_filename, 'exec', dont_inherit=True):
            raise RuntimeError(f'Packaged module does not match current source: {name}')
    asset_counts = {}
    for group in ('brand', 'materials'):
        asset_counts[group] = 0
        for source in (root / 'assets' / group).iterdir():
            if source.is_file():
                bundled = root / 'dist/FinalZero/_internal/assets' / group / source.name
                if hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(bundled.read_bytes()).digest():
                    raise RuntimeError(f'Packaged artwork differs: {group}/{source.name}')
                asset_counts[group] += 1
    retired = ('tkinter', 'customtkinter', 'pystray', 'PySide6.QtWebEngine', 'legacy.tk_desktop')
    if any(name.startswith(retired) for name in archive.toc):
        raise RuntimeError('A retired or browser UI module is bundled.')
    result = {'source_modules_matched': modules, 'bundled_artwork_matched': True,
              'asset_counts': asset_counts, 'legacy_ui_bundled': False,
              'required_runtime_modules': required_runtime_modules}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(f'{len(modules)} source modules and {asset_counts} assets matched; no legacy UI bundled.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

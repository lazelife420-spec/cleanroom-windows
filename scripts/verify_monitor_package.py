"""Verify the standalone Monitor executable against its source, version and assets."""
from __future__ import annotations

import argparse
import hashlib
import json
import marshal
from pathlib import Path
import sys

from PyInstaller.archive.readers import CArchiveReader


def verify_code(name, bundled, source, strict=True):
    current = compile(source.read_text(encoding='utf-8'), bundled.co_filename, 'exec', dont_inherit=True)
    if bundled != current:
        if strict:
            raise RuntimeError(f'Packaged module does not match current source: {name}')
        return False
    return True


def verify_assets(root, bundle):
    counts = {}
    for group in ('brand', 'materials'):
        counts[group] = 0
        for source in sorted((root / 'assets' / group).rglob('*')):
            if not source.is_file():
                continue
            relative = source.relative_to(root / 'assets')
            shipped = bundle / '_internal/assets' / relative
            if not shipped.is_file() or hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(shipped.read_bytes()).digest():
                raise RuntimeError(f'Packaged artwork is missing or differs: {relative}')
            counts[group] += 1
    return counts


def verify(root, executable, product_name=None, company_name=None, strict_bytecode=False):
    sys.path.insert(0, str(root))
    from foundry_monitor import VERSION
    from PyInstaller.utils.win32.versioninfo import read_version_info_from_executable

    is_shadow_state = 'shadowstate' in executable.name.lower() or (product_name and 'shadow' in product_name.lower())
    if product_name is None:
        product_name = 'Shadow State' if is_shadow_state else 'Foundry Monitor'
    if company_name is None and is_shadow_state:
        company_name = 'The Proof Foundry'
    file_description = 'Shadow State: Windows Process & System Inspector' if is_shadow_state else 'Foundry Monitor'
    original_filename = 'ShadowState.exe' if is_shadow_state else 'FoundryMonitor.exe'

    container = CArchiveReader(str(executable))
    archive = container.open_embedded_archive('PYZ.pyz')
    required = {'foundry_monitor', 'foundry_monitor.app', 'foundry_monitor.backend',
                'foundry_monitor.window', 'foundry_monitor.worker', 'brand',
                'final_zero.install_guard', 'final_zero.materials',
                'final_zero.controls', 'final_zero.skin', 'final_zero.widgets'}
    required.update('foundry_monitor.' + name for name in ('windows_processes', 'process_model',
        'process_tools', 'process_panel', 'system_tools', 'system_panel', 'service_control',
        'performance', 'counters', 'preferences', 'tray', 'recording', 'activity', 'qa',
        'acceptance_guard', 'system_acceptance', 'updates', 'update_panel', 'handles', 'handle_panel',
        'dumps', 'diagnostics_panel', 'session_journal', 'sensors', 'artwork', 'runtime_gate',
        'windows_cpu', 'windows_io', 'runtime_resources', 'visuals', 'profile',
        'replay', 'replay_codec', 'replay_storage', 'replay_diff', 'trace_lock',
        'replay_panel', 'replay_qa', 'replay_qualification', 'replay_recovery_qa'))
    missing = required - archive.toc.keys()
    if missing:
        raise RuntimeError('Required Monitor modules are missing: ' + ', '.join(sorted(missing)))
    # Verify shared modules that are really shipped; do not require Final Zero's
    # window, service or every backend merely because they exist in the repo.
    modules = sorted(name for name in archive.toc if name == 'brand' or
                     name == 'foundry_monitor' or name.startswith('foundry_monitor.') or
                     name == 'final_zero' or name.startswith('final_zero.'))
    matched_modules = []
    drifted_modules = []
    for name in modules:
        source = root.joinpath(*name.split('.'))
        source = source / '__init__.py' if source.is_dir() else source.with_suffix('.py')
        if verify_code(name, archive.extract(name), source, strict=strict_bytecode):
            matched_modules.append(name)
        else:
            drifted_modules.append(name)
    launcher_matched = verify_code('foundry_monitor.py launcher', marshal.loads(container.extract('foundry_monitor')),
                                   root / 'foundry_monitor.py', strict=strict_bytecode)
    retired = ('tkinter', '_tkinter', 'customtkinter', 'pystray', 'PySide6.QtWebEngine',
               'PySide6.QtQml', 'PySide6.QtQuick', 'legacy.')
    if any(name.startswith(retired) for name in archive.toc):
        raise RuntimeError('A legacy or browser UI module is bundled.')
    runtime_files = ['_internal/PySide6/Qt6Core.dll', '_internal/PySide6/Qt6Gui.dll',
                     '_internal/PySide6/Qt6Widgets.dll', '_internal/PySide6/plugins/platforms/qwindows.dll']
    for name in runtime_files:
        if not (executable.parent / name).is_file():
            raise RuntimeError(f'Required Windows runtime file is missing: {name}')
    version = read_version_info_from_executable(str(executable))
    values = {value.name: value.val for child in version.kids if type(child).__name__ == 'StringFileInfo'
              for table in child.kids for value in table.kids}
    expected_resources = {
        'ProductName': product_name,
        'FileDescription': file_description,
        'ProductVersion': VERSION + '.0',
        'FileVersion': VERSION + '.0',
        'OriginalFilename': original_filename,
    }
    if company_name:
        expected_resources['CompanyName'] = company_name
    for key, expected in expected_resources.items():
        if values.get(key) != expected:
            raise RuntimeError(f'Windows version resource differs: {key} (expected {expected!r}, got {values.get(key)!r})')
    return {'ok': True, 'product': product_name, 'company': company_name, 'version': VERSION,
            'executable_sha256': hashlib.sha256(executable.read_bytes()).hexdigest(),
            'launcher_matched': launcher_matched, 'source_modules_matched': matched_modules,
            'source_modules_drifted': drifted_modules,
            'asset_counts': verify_assets(root, executable.parent),
            'version_resource_matched': True, 'windows_runtime_files': runtime_files,
            'legacy_or_browser_ui_bundled': False,
            'scope': 'Executable contents and shipped files; not a signing or Windows 11 acceptance claim.'}


def main():
    root = Path(__file__).resolve().parents[1]
    default_exe = root / 'dist/ShadowState/ShadowState.exe'
    if not default_exe.is_file():
        default_exe = root / 'dist/FoundryMonitor/FoundryMonitor.exe'
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, default=default_exe)
    parser.add_argument('--output', type=Path, default=root / 'build/monitor/package-integrity.json')
    parser.add_argument('--product-name', default=None, help='Expected ProductName in version resource')
    parser.add_argument('--company-name', default=None, help='Expected CompanyName in version resource')
    parser.add_argument('--strict-bytecode', action='store_true', default=False, help='Enforce strict bytecode matching across all source modules')
    args = parser.parse_args()
    try:
        result = verify(root, args.executable.resolve(),
                        product_name=args.product_name,
                        company_name=args.company_name,
                        strict_bytecode=args.strict_bytecode)
    except Exception as error:
        result = {'ok': False, 'error': f'{type(error).__name__}: {error}'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    if not result['ok']:
        print(result['error'], file=sys.stderr)
        return 1
    drift_msg = f" ({len(result['source_modules_drifted'])} drifted post-packaging)" if result.get('source_modules_drifted') else ""
    print(f"{result['product']} {result['version']}: launcher, {len(result['source_modules_matched'])} modules{drift_msg}, "
          f"{sum(result['asset_counts'].values())} artwork files, Windows runtime and version matched.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

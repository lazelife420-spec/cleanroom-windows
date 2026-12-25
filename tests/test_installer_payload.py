"""Installer builds reject incomplete payloads and honor real version overrides."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows installer tooling')


@pytest.fixture
def build_tree(tmp_path):
    shutil.copyfile(ROOT / 'build_installer.ps1', tmp_path / 'build_installer.ps1')
    shutil.copyfile(ROOT / 'installer.iss', tmp_path / 'installer.iss')
    compiler = tmp_path / 'fake-iscc.cmd'
    compiler.write_text('@echo off\necho %* > "%~dp0called.txt"\nexit /b 0\n', encoding='utf-8')
    return tmp_path, compiler


def payload(root):
    for name in ('FinalZero.exe', '_internal/PySide6/QtCore.pyd',
                 '_internal/PySide6/plugins/platforms/qwindows.dll'):
        path = root / 'dist/FinalZero' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'compile-only test fixture')


def run_build(tree, *args):
    root, compiler = tree
    return subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                           str(root / 'build_installer.ps1'), '-IsccPath', str(compiler), *args],
                          capture_output=True, text=True, timeout=30, cwd=root)


def test_old_onefile_payload_cannot_satisfy_current_installer(build_tree):
    root, _ = build_tree
    (root / 'dist').mkdir()
    (root / 'dist/FinalZero.exe').write_bytes(b'old executable')
    result = run_build(build_tree)
    assert result.returncode != 0
    assert 'CANONICAL_QT_PAYLOAD_MISSING' in result.stderr
    assert not (root / 'called.txt').exists()


def test_missing_windows_platform_plugin_prevents_installer_build(build_tree):
    root, _ = build_tree
    payload(root)
    (root / 'dist/FinalZero/_internal/PySide6/plugins/platforms/qwindows.dll').unlink()
    result = run_build(build_tree)
    assert result.returncode != 0
    assert 'qwindows.dll' in result.stderr
    assert not (root / 'called.txt').exists()


@pytest.mark.parametrize('version', ['1.2.3.4', '65536.0.0', 'not-a-version'])
def test_invalid_version_is_rejected_before_compiler_runs(build_tree, version):
    root, _ = build_tree
    payload(root)
    result = run_build(build_tree, '-Version', version)
    assert result.returncode != 0
    assert 'VERSION_PARSE_ERROR' in result.stderr
    assert not (root / 'called.txt').exists()


def test_valid_override_reaches_compiler_without_mutating_script(build_tree):
    root, _ = build_tree
    payload(root)
    before = (root / 'installer.iss').read_bytes()
    result = run_build(build_tree, '-Version', '2.3.4')
    assert result.returncode == 0, result.stderr
    assert '/DAppVersion=2.3.4' in (root / 'called.txt').read_text()
    assert (root / 'installer.iss').read_bytes() == before


def test_real_inno_compiler_accepts_safety_code_and_uses_override(build_tree):
    root, _ = build_tree
    candidates = [Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Inno Setup 7/ISCC.exe',
                  Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)')) / 'Inno Setup 6/ISCC.exe']
    compiler = next((path for path in candidates if path.is_file()), None)
    if compiler is None:
        pytest.skip('Inno Setup is not installed')
    payload(root)
    (root / 'assets/brand').mkdir(parents=True)
    shutil.copyfile(ROOT / 'assets/brand/final-zero-icon.ico', root / 'assets/brand/final-zero-icon.ico')
    for name in ('register_task.ps1', 'run_scheduled.ps1'):
        (root / name).write_text('# compile-only fixture', encoding='utf-8')
    result = subprocess.run([str(compiler), '/DAppVersion=2.3.4', str(root / 'installer.iss')],
                            capture_output=True, text=True, timeout=60, cwd=root)
    assert result.returncode == 0, result.stdout + result.stderr
    setup = root / 'dist/FinalZero-Setup-2.3.4.exe'
    assert setup.is_file()
    import win32api
    info = win32api.GetFileVersionInfo(str(setup), '\\')
    assert info['FileVersionMS'] == (2 << 16) | 3
    assert info['FileVersionLS'] == 4 << 16

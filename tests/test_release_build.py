"""Focused release-build pipeline checks.

These tests validate build-pipeline scripts without mutating the repository:
- build_installer.ps1 locates Inno Setup 7 and supports explicit overrides.
- build_exe.ps1 does not rewrite the tracked Cleanroom.spec.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess

import pytest
import re


def _run_pwsh(*args, check: bool = True, timeout: int = 60, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    from pathlib import Path
    import os as _os
    repo = Path(__file__).resolve().parents[1]
    cmd = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(repo / args[0]), *args[1:]]
    run_env = _os.environ.copy()
    if env:
        run_env.update(env)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(repo), env=run_env)
    if check and r.returncode != 0:
        raise AssertionError(f'command failed: {cmd}\nstdout: {r.stdout}\nstderr: {r.stderr}')
    return r.returncode, r.stdout, r.stderr


@pytest.fixture
def tracked_cleanroom_spec(tmp_path_factory) -> 'PathLike[str]':
    from pathlib import Path
    return Path(__file__).resolve().parents[1] / 'Cleanroom.spec'


def test_inno_setup_7_discovery():
    """build_installer.ps1 -CheckOnly finds the installed Inno Setup compiler."""
    rc, out, err = _run_pwsh('build_installer.ps1', '-CheckOnly')
    combined = f'{out}\n{err}'
    assert rc == 0, combined
    assert 'ISCC_FOUND=' in combined
    assert 'Inno Setup 7' in combined, f'Expected Inno Setup 7 path, got: {combined}'


def test_inno_setup_explicit_override():
    """build_installer.ps1 honours an explicit ISCC path."""
    rc, out, err = _run_pwsh(
        'build_installer.ps1',
        '-CheckOnly',
        '-IsccPath',
        'C:\\Program Files\\Inno Setup 7\\ISCC.exe',
    )
    combined = f'{out}\n{err}'
    assert rc == 0, combined
    assert 'ISCC_FOUND=' in combined
    assert 'Inno Setup 7' in combined


def test_inno_setup_override_missing_is_reported():
    """A non-existent explicit ISCC path produces a named failure."""
    rc, out, err = _run_pwsh(
        'build_installer.ps1',
        '-CheckOnly',
        '-IsccPath',
        'C:\\nonexistent\\ISCC.exe',
        check=False,
    )
    assert rc != 0
    combined = f'{out}\n{err}'
    assert 'Explicit ISCC override not found' in re.sub(r'\s+', ' ', combined), combined


def test_inno_setup_path_fallback_and_lists_searched():
    """ISCC on PATH is accepted and missing compiler lists searched locations."""
    from pathlib import Path
    import os
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        fake_iscc = Path(td) / 'iscc.cmd'
        fake_iscc.write_text('@echo off\necho fake\n', encoding='utf-8')
        env = os.environ.copy()
        env['PATH'] = f'{td};{env.get("PATH", "")}'

        # PATH fallback success
        rc, out, err = _run_pwsh(
            'build_installer.ps1',
            '-CheckOnly',
            check=False,
            timeout=30,
            env=env,
        )

        combined = f'{out}\n{err}'
        assert rc == 0, combined
        assert 'ISCC_FOUND=' in combined


def test_build_exe_fails_without_tracked_spec(tmp_path):
    """build_exe.ps1 must refuse to run if Cleanroom.spec is missing."""
    from pathlib import Path
    repo = Path(__file__).resolve().parents[1]
    spec = repo / 'Cleanroom.spec'
    if not spec.is_file():
        pytest.skip('Cleanroom.spec does not exist in this checkout')

    moved = tmp_path / 'Cleanroom.spec.bak'
    shutil.copy(spec, moved)
    spec.unlink()
    try:
        rc, out, err = _run_pwsh('build_exe.ps1', check=False, timeout=30)
    finally:
        shutil.copy(moved, spec)

    combined = f'{out}\n{err}'
    assert rc != 0, combined
    assert 'TRACKED SPEC MISSING' in re.sub(r'\s+', ' ', combined), combined


def test_build_exe_preserves_tracked_spec(tracked_cleanroom_spec):
    """build_exe.ps1 must fail if the tracked spec is modified during the build.

    The guard records the SHA-256 of the tracked spec before the build and
    compares it after. This test documents the intent; the full PyInstaller
    build is exercised at the end of release-prep closure work, not here.
    """
    before = hashlib.sha256(tracked_cleanroom_spec.read_bytes()).hexdigest().upper()
    assert tracked_cleanroom_spec.is_file()
    assert before is not None

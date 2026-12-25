"""Windows version-resource metadata checks for the build pipeline.

These tests inspect actual build artifacts and the scripts that generate them.
They are intentionally separate from the lighter build-script tests.

Builds now run in an isolated, temporary Git repository so that the live
worktree's release finalization state cannot affect the results.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
pytestmark = pytest.mark.build
import win32api

# Add repo root to path so we can import brand and the generator
REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import brand
import scripts.generate_version_file as gv


PYTHON_EXE = r'C:\Python313\python.exe'


IGNORED_COPY_PATTERNS = shutil.ignore_patterns(
    '.git',
    'dist',
    'build',
    '__pycache__',
    '.pytest_cache',
    'release',
    '*.pyc',
    '*.pyo',
)


def _run_pwsh(
    *args,
    check: bool = True,
    timeout: int = 240,
    env: dict[str, str] | None = None,
    cwd: str | None = None,
) -> tuple[int, str, str]:
    base = Path(cwd) if cwd else REPO
    cmd = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(base / args[0]), *args[1:]]
    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(base), env=run_env)
    if check and r.returncode != 0:
        raise AssertionError(f'command failed: {cmd}\nstdout: {r.stdout}\nstderr: {r.stderr}')
    return r.returncode, r.stdout, r.stderr


def _make_isolated_repo(target: Path) -> Path:
    """Copy the repository to *target*, initialize a git repo, and commit a base.

    The working tree is clean after this, so any tracked changes observed after a
    build are exclusively from the build process under test.
    """
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(REPO, target, ignore=IGNORED_COPY_PATTERNS)

    # Ensure .gitignore is present; it is part of the source tree and must be copied.
    gitignore = target / '.gitignore'
    assert gitignore.is_file(), '.gitignore was not copied into the isolated repo'

    subprocess.run(['git', 'init'], cwd=str(target), check=True, capture_output=True)
    subprocess.run(['git', 'config', 'user.email', 'test@example.com'], cwd=str(target), check=True, capture_output=True)
    subprocess.run(['git', 'config', 'user.name', 'Test User'], cwd=str(target), check=True, capture_output=True)
    subprocess.run(['git', 'add', '.'], cwd=str(target), check=True, capture_output=True)
    subprocess.run(['git', 'commit', '-m', 'base'], cwd=str(target), check=True, capture_output=True)
    return target


def _pe_machine_int(p: Path) -> int:
    with open(p, 'rb') as f:
        f.seek(0x3c)
        pe = struct.unpack('<I', f.read(4))[0]
        f.seek(pe + 4)
        return struct.unpack('<H', f.read(2))[0]


def _version_dict(p: Path) -> dict[str, str]:
    try:
        info = win32api.GetFileVersionInfo(str(p), '\\')
    except Exception as exc:
        raise AssertionError(f'GetFileVersionInfo failed for {p}: {exc}')

    lang, codepage = win32api.GetFileVersionInfo(str(p), '\\VarFileInfo\\Translation')[0]
    block = f'\\StringFileInfo\\{lang:04x}{codepage:04x}\\'
    result: dict[str, str] = {}
    for key in (
        'CompanyName',
        'FileDescription',
        'FileVersion',
        'InternalName',
        'OriginalFilename',
        'ProductName',
        'ProductVersion',
    ):
        try:
            result[key] = (win32api.GetFileVersionInfo(str(p), block + key) or '').strip()
        except Exception:
            result[key] = ''
    return result


@pytest.fixture(scope='session')
def build_artifacts(tmp_path_factory):
    """Build the portable executable and installer once in an isolated repo."""
    repo = _make_isolated_repo(tmp_path_factory.mktemp('build_metadata_repo'))

    dist = repo / 'dist'
    build = repo / 'build'
    if dist.exists():
        shutil.rmtree(dist)
    if build.exists():
        shutil.rmtree(build)

    spec_before = hashlib.sha256((repo / 'FinalZero.spec').read_bytes()).hexdigest()
    sha256sums_before = hashlib.sha256((repo / 'SHA256SUMS.txt').read_bytes()).hexdigest()

    _run_pwsh('build_exe.ps1', '-PythonExe', PYTHON_EXE, timeout=240, cwd=str(repo))
    _run_pwsh('build_installer.ps1', timeout=240, cwd=str(repo))

    portable = repo / 'dist' / 'FinalZero' / 'FinalZero.exe'
    installer = repo / 'dist' / 'FinalZero-Setup-1.0.10.exe'
    assert portable.is_file(), f'portable not found: {portable}'
    assert installer.is_file(), f'installer not found: {installer}'

    yield {
        'portable': portable,
        'installer': installer,
        'repo_root': repo,
        'spec_before': spec_before,
        'sha256sums_before': sha256sums_before,
    }

    shutil.rmtree(repo, ignore_errors=True)


class TestVersionFileGenerator:
    def test_generator_uses_brand_app_version(self, tmp_path):
        """The generator uses brand.APP_VERSION as the canonical source."""
        out = tmp_path / 'version.txt'
        rc = gv.main([str(out)])
        assert rc == 0
        text = out.read_text(encoding='utf-8')
        assert brand.APP_VERSION in text
        assert 'FileVersion' in text
        assert 'ProductVersion' in text

    def test_three_part_version_becomes_four_part(self, tmp_path):
        """A three-part version is normalized to four parts for Windows metadata."""
        out = tmp_path / 'version.txt'
        rc = gv.main([str(out), '--version', '1.0.10'])
        assert rc == 0
        text = out.read_text(encoding='utf-8')
        assert '(1, 0, 10, 0)' in text
        assert "'FileVersion', '1.0.10.0'" in text
        assert "'ProductVersion', '1.0.10.0'" in text

    def test_generated_metadata_contains_identity_fields(self, tmp_path):
        """The generated version file contains the expected product identity fields."""
        out = tmp_path / 'version.txt'
        rc = gv.main([str(out), '--version', '1.0.10'])
        assert rc == 0
        text = out.read_text(encoding='utf-8')
        assert "'CompanyName', 'The Proof Foundry'" in text
        assert "'FileDescription', 'Final Zero'" in text
        assert "'InternalName', 'Final Zero'" in text
        assert "'OriginalFilename', 'FinalZero.exe'" in text
        assert "'ProductName', 'Final Zero'" in text

    def test_malformed_version_fails_with_named_error(self, tmp_path, capsys):
        """A malformed version causes a named generation failure."""
        out = tmp_path / 'version.txt'
        rc = gv.main([str(out), '--version', 'not-a-version'])
        assert rc != 0
        captured = capsys.readouterr()
        assert 'VERSION_PARSE_ERROR' in captured.err


class TestBuildExeMetadata:
    def test_portable_version_resource_exists(self, build_artifacts):
        """The portable EXE has an RT_VERSION resource."""
        portable = build_artifacts['portable']
        info = _version_dict(portable)
        assert info['ProductVersion'] == '1.0.10.0'
        assert info['FileVersion'] == '1.0.10.0'

    def test_portable_metadata_identity_fields(self, build_artifacts):
        """The portable EXE version metadata contains the expected product identity."""
        portable = build_artifacts['portable']
        info = _version_dict(portable)
        assert info['ProductName'] == 'Final Zero'
        assert info['FileDescription'] == 'Final Zero'
        assert info['InternalName'] == 'Final Zero'
        assert info['OriginalFilename'] == 'FinalZero.exe'
        assert info['CompanyName'] == 'The Proof Foundry'

    def test_portable_icon_resource_remains_present(self, build_artifacts):
        """The portable EXE still exposes an icon after version metadata is added."""
        import win32gui
        portable = build_artifacts['portable']
        handles = win32gui.ExtractIconEx(str(portable), 0)
        assert handles and handles[0]

    def test_version_file_removed_after_successful_build(self, build_artifacts):
        """The temporary version file is removed after build_exe.ps1 succeeds."""
        version_file = build_artifacts['repo_root'] / 'build' / 'version.txt'
        assert not version_file.exists(), 'version file was not cleaned after build'

    def test_version_file_removed_after_failed_build(self, tmp_path):
        """The temporary version file is removed even if the build fails."""
        repo = _make_isolated_repo(tmp_path / 'failed_build_repo')
        version_file = repo / 'build' / 'version.txt'
        if version_file.exists():
            version_file.unlink()

        rc, out, err = _run_pwsh(
            'build_exe.ps1',
            '-PythonExe', PYTHON_EXE,
            '-Script', 'this_file_does_not_exist.py',
            check=False,
            timeout=120,
            cwd=str(repo),
        )
        assert rc != 0, 'expected build to fail with missing script'
        assert not version_file.exists(), 'version file leaked after failed build'

    def test_finalzero_spec_unchanged_after_build(self, build_artifacts):
        """The tracked FinalZero.spec is not modified by the build."""
        spec_after = hashlib.sha256((build_artifacts['repo_root'] / 'FinalZero.spec').read_bytes()).hexdigest()
        assert spec_after == build_artifacts['spec_before']


class TestInstallerMetadata:
    def test_installer_product_and_file_version(self, build_artifacts):
        """The installer EXE exposes ProductVersion and FileVersion 1.0.10.0."""
        installer = build_artifacts['installer']
        info = win32api.GetFileVersionInfo(str(installer), '\\')
        file_ms, file_ls = info['FileVersionMS'], info['FileVersionLS']
        prod_ms, prod_ls = info['ProductVersionMS'], info['ProductVersionLS']
        assert (file_ms >> 16, file_ms & 0xFFFF, file_ls >> 16, file_ls & 0xFFFF) == (1, 0, 10, 0)
        assert (prod_ms >> 16, prod_ms & 0xFFFF, prod_ls >> 16, prod_ls & 0xFFFF) == (1, 0, 10, 0)

    def test_installer_metadata_identity(self, build_artifacts):
        """The installer version metadata contains the expected product identity."""
        installer = build_artifacts['installer']
        info = _version_dict(installer)
        assert info['ProductName'] == 'Final Zero'
        assert info['ProductVersion'] == '1.0.10.0'
        assert info['FileVersion'] == '1.0.10.0'

    def test_installer_output_filename(self, build_artifacts):
        """The installer output filename remains FinalZero-Setup-1.0.10.exe."""
        installer = build_artifacts['installer']
        assert installer.name == 'FinalZero-Setup-1.0.10.exe'

    def test_installer_iss_derives_versions_from_appversion(self, build_artifacts):
        """installer.iss derives the four-part Windows version from AppVersion."""
        iss = (build_artifacts['repo_root'] / 'installer.iss').read_text(encoding='utf-8')
        assert '#define AppVersionFull AppVersion + ".0"' in iss
        assert 'VersionInfoProductVersion={#AppVersionFull}' in iss
        assert 'VersionInfoVersion={#AppVersionFull}' in iss


class TestSourceSafety:
    def test_no_checksum_or_release_doc_changes(self, build_artifacts):
        """The build does not modify release finalization files."""
        sha256sums_after = hashlib.sha256((build_artifacts['repo_root'] / 'SHA256SUMS.txt').read_bytes()).hexdigest()
        assert sha256sums_after == build_artifacts['sha256sums_before']

    def test_finalzero_spec_unchanged_after_build(self, build_artifacts):
        """The tracked FinalZero.spec is not modified by the build."""
        spec_after = hashlib.sha256((build_artifacts['repo_root'] / 'FinalZero.spec').read_bytes()).hexdigest()
        assert spec_after == build_artifacts['spec_before']

    def test_git_worktree_changes_limited_to_scope(self, build_artifacts):
        """Only approved build-metadata files changed; no forbidden files touched.

        This test runs in an isolated repository so the live worktree's
        release finalization state cannot create false positives.
        """
        repo = build_artifacts['repo_root']
        r = subprocess.run(['git', 'status', '--short', '--untracked-files=all'], capture_output=True, text=True, cwd=str(repo))
        assert r.returncode == 0
        lines = [ln for ln in r.stdout.splitlines() if ln.strip()]
        allowed_patterns = (
            'build_exe.ps1',
            'installer.iss',
            'scripts/generate_version_file.py',
            'tests/test_build_metadata.py',
        )
        forbidden_globs = ('SHA256SUMS.txt', 'README.md', 'docs/', 'proof/', '.github/', 'FinalZero.spec')
        for line in lines:
            status = line[:2].strip()
            if not status:
                continue
            path = line[3:].strip().replace('\\', '/')
            assert any(pat in path for pat in allowed_patterns), f'Unexpected worktree change: {line}'
            assert not any(path.startswith(fg) or path == fg for fg in forbidden_globs), f'Forbidden file modified: {line}'

        # The safety contract is about the build's interaction with source state.
        spec_after = hashlib.sha256((repo / 'Cleanroom.spec').read_bytes()).hexdigest()
        sha256sums_after = hashlib.sha256((repo / 'SHA256SUMS.txt').read_bytes()).hexdigest()
        assert spec_after == build_artifacts['spec_before'], 'Cleanroom.spec changed during build'
        assert sha256sums_after == build_artifacts['sha256sums_before'], 'SHA256SUMS.txt changed during build'
        assert not (repo / 'build' / 'version.txt').exists(), 'generated version file leaked after build'

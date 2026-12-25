"""Focused fail-closed tests for scripts/verify_release_surface.py.

These invoke the release surface verifier as a subprocess against an isolated
copy of the repository. The live worktree is never mutated or relied on for the
conditions under test.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PYTHON = sys.executable

# Release-surface files the verifier reads and/or writes.
RELEASE_NOTES = 'docs/RELEASE-v1.2.0.md'
README = 'README.md'
SUMS = 'SHA256SUMS.txt'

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


def _run(repo: Path, *args: str) -> tuple[int, str, str]:
    """Run the verifier from inside the isolated repository *repo*."""
    proc = subprocess.run(
        [PYTHON, '-B', str(repo / 'scripts' / 'verify_release_surface.py'), *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
    )
    return proc.returncode, proc.stdout, proc.stderr


@pytest.fixture(scope='session')
def _source_repo(tmp_path_factory):
    """Create a single clean copy of the source tree for all test repositories."""
    src = tmp_path_factory.mktemp('vrf_source')
    # mktemp already creates the directory; copytree needs it not to exist or
    # be copied into. Remove the empty directory and let copytree create it.
    if src.exists():
        shutil.rmtree(src)
    shutil.copytree(REPO, src, ignore=IGNORED_COPY_PATTERNS)
    return src


@pytest.fixture
def temp_repo(_source_repo, tmp_path):
    """Return a clean, isolated git repository for one test.

    The repository has all tracked source files committed so that any accidental
    mutation of tracked files during a test will stand out if a test forgets to
    restore state. Tests are expected to clean up their own mutations.
    """
    repo = tmp_path / 'repo'
    shutil.copytree(_source_repo, repo)

    # Initialize a git repository and commit the source state. This makes
    # git status a useful safeguard, even though the verifier itself does not
    # require git.
    subprocess.run(['git', 'init'], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(['git', 'config', 'user.email', 'test@example.com'], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(['git', 'config', 'user.name', 'Test User'], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(['git', 'add', '.'], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(['git', 'commit', '-m', 'base'], cwd=str(repo), check=True, capture_output=True)
    return repo


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def _make_artifact(repo: Path, rel: str, data: bytes) -> Path:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _final_sha256sums_text(portable_hash: str, installer_hash: str) -> str:
    return (
        '# Final Zero v1.2.0 release checksums (SHA256)\n'
        f'{installer_hash}  FinalZero-Setup-1.2.0.exe\n'
        f'{portable_hash}  FinalZero/FinalZero.exe\n'
    )


def _add_final_artifacts(repo: Path, *, mismatch: bool = False, missing_installer: bool = False) -> tuple[str, str, str]:
    """Create fake v1.2.0 artifacts in the isolated repo and return the checksum text.

    If *mismatch* is True, the recorded installer hash is wrong.
    If *missing_installer* is True, the installer entry is omitted from the text.
    """
    portable_data = b'portable-exe-payload-for-testing'
    installer_data = b'installer-exe-payload-for-testing'
    _make_artifact(repo, 'dist/FinalZero/FinalZero.exe', portable_data)
    _make_artifact(repo, 'dist/FinalZero-Setup-1.2.0.exe', installer_data)
    portable_hash = _sha256(portable_data)
    installer_hash = _sha256(installer_data)

    recorded_installer_hash = '0' * 64 if mismatch else installer_hash
    if missing_installer:
        text = (
            '# Final Zero v1.2.0 release checksums (SHA256)\n'
            f'{portable_hash}  FinalZero/FinalZero.exe\n'
        )
    else:
        text = _final_sha256sums_text(portable_hash, recorded_installer_hash)
    (repo / SUMS).write_text(text, encoding='utf-8', newline='\n')
    return portable_hash, installer_hash, text


def _prep_release_notes() -> str:
    return (
        '# Final Zero v1.2.0\n\n'
        'Final Zero is a Proof Foundry product.\n\n'
        'This release uses archive-first cleanup with receipts and proof-loop custody.\n\n'
        '## Screenshots\n\n'
        '![Review]'
        '(https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.2.0/final-zero-review.png)\n\n'
        '## Downloads\n\n'
        '- `FinalZero-Setup-1.2.0.exe`\n'
        '- `SHA256SUMS.txt` (PENDING_FINAL_BUILD placeholder)\n\n'
        '## Publication blockers\n\n'
        '- PENDING_FINAL_BUILD\n'
    )


def _prep_sha256sums() -> str:
    return '# Cleanroom v1.0.9 release checksums (PENDING_FINAL_BUILD placeholder)\n'


def _configure_release_prep(repo: Path) -> None:
    """Set the repository to a consistent v1.2.0 release-preparation state."""
    (repo / RELEASE_NOTES).write_text(_prep_release_notes(), encoding='utf-8', newline='\n')
    (repo / SUMS).write_text(_prep_sha256sums(), encoding='utf-8', newline='\n')


# ---------------------------------------------------------------------------
# Release-prep state fixtures
# ---------------------------------------------------------------------------


def test_release_prep_state_passes(temp_repo):
    """A valid preparation state passes release-prep verification."""
    _configure_release_prep(temp_repo)
    rc, out, err = _run(temp_repo, '--tag', 'v1.2.0', '--release-prep')
    text = out + err
    assert rc == 0, text
    assert 'Release surface verification PASSED' in text
    assert 'OK: Tag v1.2.0 alignment verified' in text


def test_release_prep_ignores_pending_sha256sums(temp_repo):
    """Release-prep mode must not treat a placeholder SHA256SUMS as a failure."""
    _configure_release_prep(temp_repo)
    rc, out, err = _run(temp_repo, '--tag', 'v1.2.0', '--release-prep')
    text = out + err
    assert rc == 0, text
    assert 'Release surface verification PASSED' in text
    assert 'OK: SHA256SUMS.txt contains no claimed v1.2.0 checksums' in text


def test_release_prep_rejects_invented_sha256sums(temp_repo):
    """Release-prep mode must reject invented final v1.2.0 checksums."""
    _configure_release_prep(temp_repo)
    (temp_repo / SUMS).write_text(
        '# Final Zero v1.2.0 checksums\n'
        '0000000000000000000000000000000000000000000000000000000000000000  FinalZero-Setup-1.2.0.exe\n'
        '0000000000000000000000000000000000000000000000000000000000000000  FinalZero/FinalZero.exe\n',
        encoding='utf-8',
        newline='\n',
    )
    rc, out, err = _run(temp_repo, '--tag', 'v1.2.0', '--release-prep')
    text = out + err
    assert rc == 1, text
    assert 'must not claim v1.2.0' in text


def test_release_prep_rejects_unreleased_download_link(temp_repo):
    """README must not link to a v1.2.0 download before it is published."""
    _configure_release_prep(temp_repo)
    readme = (temp_repo / README).read_text(encoding='utf-8')
    readme += '\nDownload the [v1.2.0 installer](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.2.0/FinalZero-Setup-1.2.0.exe).\n'
    (temp_repo / README).write_text(readme, encoding='utf-8', newline='\n')

    rc, out, err = _run(temp_repo, '--tag', 'v1.2.0', '--release-prep')
    text = out + err
    assert rc == 1, text
    assert 'must not link to unreleased' in text


def test_release_prep_missing_doc_fails(temp_repo):
    """Release-prep fails when the notes for the requested tag are missing."""
    _configure_release_prep(temp_repo)
    notes = temp_repo / RELEASE_NOTES
    notes.rename(notes.with_suffix('.md.bak'))
    try:
        rc, out, err = _run(temp_repo, '--tag', 'v1.2.0', '--release-prep')
        text = out + err
        assert rc == 1, text
        assert 'Missing release notes for tag: RELEASE-v1.2.0.md' in text
    finally:
        bak = notes.with_suffix('.md.bak')
        if bak.is_file():
            bak.rename(notes)


def test_release_prep_stale_installer_name_fails(temp_repo):
    """README must reference the installer matching the target version."""
    _configure_release_prep(temp_repo)
    readme = (temp_repo / README).read_text(encoding='utf-8')
    readme = readme.replace('FinalZero-Setup-1.2.0.exe', 'FinalZero-Setup-1.0.9.exe')
    (temp_repo / README).write_text(readme, encoding='utf-8', newline='\n')

    rc, out, err = _run(temp_repo, '--tag', 'v1.2.0', '--release-prep')
    text = out + err
    assert rc == 1, text
    assert 'README.md must reference FinalZero-Setup-1.2.0.exe' in text


def test_release_prep_missing_pending_placeholder_fails(temp_repo):
    """Release notes must contain PENDING_FINAL_BUILD placeholder in prep mode."""
    _configure_release_prep(temp_repo)
    text = (temp_repo / RELEASE_NOTES).read_text(encoding='utf-8')
    text = text.replace('PENDING_FINAL_BUILD', 'FINAL_BUILD_READY')
    (temp_repo / RELEASE_NOTES).write_text(text, encoding='utf-8', newline='\n')

    rc, out, err = _run(temp_repo, '--tag', 'v1.2.0', '--release-prep')
    text = out + err
    assert rc == 1, text
    assert 'PENDING_FINAL_BUILD' in text


def test_version_mismatch_fails(temp_repo):
    """A tag that does not match brand.APP_VERSION fails alignment."""
    rc, out, err = _run(temp_repo, '--tag', 'v1.0.11', '--release-prep')
    text = out + err
    assert rc == 1, text
    assert "does not match brand.APP_VERSION='1.2.0'" in text
    assert 'Missing release notes for tag: RELEASE-v1.0.11.md' in text


# ---------------------------------------------------------------------------
# Finalized state fixtures
# ---------------------------------------------------------------------------


def _final_release_notes() -> str:
    return (
        '# Final Zero v1.2.0\n\n'
        'Final Zero is a Proof Foundry product.\n\n'
        'This release uses archive-first cleanup with receipts and proof-loop custody.\n\n'
        '## Screenshots\n\n'
        '![Review]'
        '(https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.2.0/final-zero-review.png)\n\n'
        '## Downloads\n\n'
        '- `FinalZero-Setup-1.2.0.exe`\n'
        '- `SHA256SUMS.txt` (final custody hashes)\n'
    )


def test_finalized_state_passes(temp_repo):
    """A fully finalized repository passes final-mode verification."""
    _add_final_artifacts(temp_repo)
    (temp_repo / RELEASE_NOTES).write_text(_final_release_notes(), encoding='utf-8', newline='\n')
    rc, out, err = _run(temp_repo, '--tag', 'v1.2.0', '--verify-checksums')
    text = out + err
    assert rc == 0, text
    assert 'Release surface verification PASSED' in text
    assert 'OK: SHA256SUMS.txt matches built artifacts' in text


def test_finalized_state_with_missing_checksums(temp_repo):
    """Final checksum verification fails when an artifact is missing from SHA256SUMS.txt."""
    _add_final_artifacts(temp_repo, missing_installer=True)
    rc, out, err = _run(temp_repo, '--tag', 'v1.2.0', '--verify-checksums')
    text = out + err
    assert rc == 1, text
    assert 'SHA256SUMS.txt missing entry for FinalZero-Setup-1.2.0.exe' in text


def test_finalized_state_with_missing_artifact_entry(temp_repo):
    """Artifact verification fails when SHA256SUMS.txt does not list the installer."""
    _add_final_artifacts(temp_repo, missing_installer=True)
    rc, out, err = _run(temp_repo, '--tag', 'v1.2.0', '--verify-artifacts')
    text = out + err
    assert rc == 1, text
    assert 'SHA256SUMS.txt must list FinalZero-Setup-1.2.0.exe' in text


def test_final_mode_rejects_fake_checksum_custody(temp_repo):
    """Even with an artifact and a SHA256SUMS entry, a fake checksum must fail."""
    _add_final_artifacts(temp_repo, mismatch=True)
    rc, out, err = _run(temp_repo, '--tag', 'v1.2.0', '--verify-checksums')
    text = out + err
    assert rc == 1, text
    assert 'Checksum mismatch' in text


def test_final_mode_fails_pending_checksums(temp_repo):
    """Final mode must fail when SHA256SUMS.txt has not been finalized."""
    _add_final_artifacts(temp_repo)
    (temp_repo / SUMS).write_text(_prep_sha256sums(), encoding='utf-8', newline='\n')

    rc, out, err = _run(temp_repo, '--tag', 'v1.2.0')
    text = out + err
    assert rc == 1, text
    assert 'SHA256SUMS.txt header must reference v1.2.0' in text

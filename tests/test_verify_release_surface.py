"""Focused fail-closed tests for scripts/verify_release_surface.py.

These invoke the release surface verifier as a subprocess so the tests do not
import or monkeypatch its internals. All mutations are temporary and restored.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'verify_release_surface.py'
PYTHON = sys.executable


def _run(*args: str) -> tuple[int, str, str]:
    proc = subprocess.run(
        [PYTHON, str(SCRIPT), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    return proc.returncode, proc.stdout, proc.stderr


@pytest.fixture
def rename_release_doc(request):
    """Temporarily rename the v1.0.10 release doc to simulate a missing doc."""
    notes = ROOT / 'docs' / 'RELEASE-v1.0.10.md'
    moved = notes.with_suffix('.md.bak')
    if notes.is_file():
        notes.rename(moved)
    else:
        moved = None

    def restore():
        if moved and moved.is_file():
            moved.rename(notes)

    request.addfinalizer(restore)
    return notes


@pytest.fixture
def stale_readme_installer(request):
    """Temporarily point README to a stale installer filename."""
    readme = ROOT / 'README.md'
    original = readme.read_text(encoding='utf-8', newline='')
    stale = original.replace('Cleanroom-Setup-1.0.10.exe', 'Cleanroom-Setup-1.0.9.exe')
    readme.write_text(stale, encoding='utf-8', newline='')

    def restore():
        readme.write_text(original, encoding='utf-8', newline='')

    request.addfinalizer(restore)
    return readme


@pytest.fixture
def fake_sha256sums(request):
    """Temporarily write a SHA256SUMS.txt with invented v1.0.10 checksums."""
    sums = ROOT / 'SHA256SUMS.txt'
    original = sums.read_text(encoding='utf-8', newline='') if sums.is_file() else ''
    fake = (
        '# Cleanroom v1.0.10 checksums\n'
        '0000000000000000000000000000000000000000000000000000000000000000  Cleanroom-Setup-1.0.10.exe\n'
        '0000000000000000000000000000000000000000000000000000000000000000  Cleanroom/Cleanroom.exe\n'
    )
    sums.write_text(fake, encoding='utf-8', newline='')

    def restore():
        if original:
            sums.write_text(original, encoding='utf-8', newline='')
        else:
            sums.unlink(missing_ok=True)

    request.addfinalizer(restore)
    return sums


@pytest.fixture
def pending_sha256sums(request):
    """Temporarily keep a placeholder/pending SHA256SUMS state."""
    sums = ROOT / 'SHA256SUMS.txt'
    original = sums.read_text(encoding='utf-8', newline='') if sums.is_file() else ''
    # A pending file does not claim final v1.0.10 values.
    placeholder = (
        '# Cleanroom v1.0.9 release checksums (PENDING_FINAL_BUILD placeholder)\n'
    )
    sums.write_text(placeholder, encoding='utf-8', newline='')

    def restore():
        if original:
            sums.write_text(original, encoding='utf-8', newline='')
        else:
            sums.unlink(missing_ok=True)

    request.addfinalizer(restore)
    return sums


@pytest.fixture
def fake_unreleased_links(request):
    """Temporarily add an unreleased v1.0.10 release URL to README."""
    readme = ROOT / 'README.md'
    original = readme.read_text(encoding='utf-8', newline='')
    modified = original.replace(
        'v1.0.10 release assets do not exist yet.',
        'Download [v1.0.10 release](https://github.com/lazelife420-spec/cleanroom-windows/releases/tag/v1.0.10).',
    )
    readme.write_text(modified, encoding='utf-8', newline='')

    def restore():
        readme.write_text(original, encoding='utf-8', newline='')

    request.addfinalizer(restore)
    return readme


def test_release_prep_consistent_v1_0_10_passes():
    rc, out, err = _run('--tag', 'v1.0.10', '--release-prep')
    text = out + err
    assert rc == 0, text
    assert 'Release surface verification PASSED' in text
    assert 'OK: Tag v1.0.10 alignment verified' in text


def test_version_mismatch_fails():
    rc, out, err = _run('--tag', 'v1.0.11', '--release-prep')
    text = out + err
    assert rc == 1, text
    assert "does not match brand.APP_VERSION='1.0.10'" in text
    assert 'Missing release notes for tag: RELEASE-v1.0.11.md' in text


def test_release_prep_missing_doc_fails(rename_release_doc):
    rc, out, err = _run('--tag', 'v1.0.10', '--release-prep')
    text = out + err
    assert rc == 1, text
    assert 'Missing release notes for tag: RELEASE-v1.0.10.md' in text


def test_release_prep_stale_installer_name_fails(stale_readme_installer):
    rc, out, err = _run('--tag', 'v1.0.10', '--release-prep')
    text = out + err
    assert rc == 1, text
    assert 'README.md must reference Cleanroom-Setup-1.0.10.exe' in text


def test_release_prep_missing_pending_placeholder_fails():
    """Release notes must contain PENDING_FINAL_BUILD placeholder in prep mode."""
    notes = ROOT / 'docs' / 'RELEASE-v1.0.10.md'
    original = notes.read_text(encoding='utf-8', newline='')
    modified = original.replace('PENDING_FINAL_BUILD', 'FINAL_BUILD_READY')
    notes.write_text(modified, encoding='utf-8', newline='')
    try:
        rc, out, err = _run('--tag', 'v1.0.10', '--release-prep')
        text = out + err
        assert rc == 1, text
        assert 'PENDING_FINAL_BUILD' in text
    finally:
        notes.write_text(original, encoding='utf-8', newline='')


def test_release_prep_ignores_pending_sha256sums(pending_sha256sums):
    """Release-prep mode must not treat a placeholder SHA256SUMS as a failure."""
    rc, out, err = _run('--tag', 'v1.0.10', '--release-prep')
    text = out + err
    assert rc == 0, text
    assert 'Release surface verification PASSED' in text


def test_release_prep_rejects_invented_sha256sums(fake_sha256sums):
    """Release-prep mode must reject invented final v1.0.10 checksums."""
    rc, out, err = _run('--tag', 'v1.0.10', '--release-prep')
    text = out + err
    assert rc == 1, text
    assert 'must not claim v1.0.10' in text


def test_release_prep_rejects_unreleased_links(fake_unreleased_links):
    """README must not link to a v1.0.10 release that has not been published."""
    rc, out, err = _run('--tag', 'v1.0.10', '--release-prep')
    text = out + err
    assert rc == 1, text
    assert 'must not link to unreleased' in text


def test_final_mode_fails_pending_checksums():
    rc, out, err = _run('--tag', 'v1.0.10')
    text = out + err
    assert rc == 1, text
    assert 'SHA256SUMS.txt header must reference v1.0.10' in text


def test_final_mode_artifact_check_fails_without_checksums():
    rc, out, err = _run('--tag', 'v1.0.10', '--verify-artifacts')
    text = out + err
    assert rc == 1, text
    assert 'SHA256SUMS.txt must list Cleanroom-Setup-1.0.10.exe' in text or 'SHA256SUMS.txt header must reference v1.0.10' in text


@pytest.mark.build
def test_final_mode_rejects_fake_checksum_custody(fake_sha256sums):
    """Even with an artifact and a SHA256SUMS entry, a fake checksum must fail."""
    rc, out, err = _run('--tag', 'v1.0.10', '--verify-checksums')
    text = out + err
    assert rc == 1, text
    assert 'Checksum mismatch' in text


def test_historical_v1_0_9_references_not_drift():
    """Existing v1.0.9 release notes and changelog history must not break prep."""
    rc, out, err = _run('--release-prep')
    text = out + err
    assert rc == 0, text
    assert 'Release surface verification PASSED' in text


def test_default_surface_scan_passes():
    rc, out, err = _run()
    text = out + err
    assert rc == 0, text
    assert 'Release surface verification PASSED' in text

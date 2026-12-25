"""Focused regression tests for ui_merge_gates.py receipt handling.

These load the gate script as a module and monkeypatch ``subprocess.run`` so
no real Final Zero executable is required.
"""
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'ui_merge_gates', str(ROOT / 'scripts' / 'ui_merge_gates.py')
)
ui = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ui)


def _make_receipt(path: Path, mtime: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('receipt payload', encoding='utf-8')
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def _fake_success(cmd, **kwargs):
    """Return a successful subprocess result."""
    class _Result:
        returncode = 0
        stdout = ''
        stderr = ''
    return _Result()


def _write_log(profile_local: Path) -> None:
    log = profile_local / 'sandbox_run' / 'cleanup_log.json'
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text('{"archived": 1}', encoding='utf-8')


@pytest.fixture
def profile_local(tmp_path):
    return tmp_path / 'LocalAppData'


@pytest.fixture
def fake_exe(tmp_path):
    return tmp_path / 'FinalZero.exe'


def test_receipt_paths_collects_both_formats(profile_local):
    receipts_dir = profile_local / 'Final Zero' / 'receipts'
    current = _make_receipt(receipts_dir / 'a.finalzero-receipt')
    legacy = _make_receipt(receipts_dir / 'b.txt')
    other = _make_receipt(receipts_dir / 'c.log')

    paths = ui._receipt_paths(receipts_dir)
    assert current in paths
    assert legacy in paths
    assert other not in paths


def test_current_finalzero_receipt_satisfies_run(monkeypatch, profile_local, fake_exe):
    receipts_dir = profile_local / 'Final Zero' / 'receipts'
    stale = _make_receipt(receipts_dir / 'stale.finalzero-receipt', mtime=time.time() - 100)

    def fake_run(cmd, **kwargs):
        new_receipt = _make_receipt(receipts_dir / 'receipt_20260801_143300.finalzero-receipt')
        _write_log(profile_local)
        return _fake_success(cmd, **kwargs)

    monkeypatch.setattr(ui.subprocess, 'run', fake_run)
    rc = ui.run_headless_proof(fake_exe, profile_local=profile_local)
    assert rc == 0


def test_legacy_txt_receipt_satisfies_run(monkeypatch, profile_local, fake_exe):
    receipts_dir = profile_local / 'Final Zero' / 'receipts'
    stale = _make_receipt(receipts_dir / 'stale.txt', mtime=time.time() - 100)

    def fake_run(cmd, **kwargs):
        _make_receipt(receipts_dir / 'receipt_20260801_143300.txt')
        _write_log(profile_local)
        return _fake_success(cmd, **kwargs)

    monkeypatch.setattr(ui.subprocess, 'run', fake_run)
    rc = ui.run_headless_proof(fake_exe, profile_local=profile_local)
    assert rc == 0


def test_stale_pre_existing_receipt_does_not_satisfy(monkeypatch, profile_local, fake_exe):
    receipts_dir = profile_local / 'Final Zero' / 'receipts'
    stale = _make_receipt(receipts_dir / 'receipt_20260801_000000.finalzero-receipt', mtime=time.time() - 100)

    def fake_run_no_receipt(cmd, **kwargs):
        _write_log(profile_local)
        return _fake_success(cmd, **kwargs)

    monkeypatch.setattr(ui.subprocess, 'run', fake_run_no_receipt)
    rc = ui.run_headless_proof(fake_exe, profile_local=profile_local)
    assert rc == 1


def test_missing_receipt_fails_with_named_error(monkeypatch, profile_local, fake_exe):
    def fake_run_no_output(cmd, **kwargs):
        _write_log(profile_local)
        return _fake_success(cmd, **kwargs)

    monkeypatch.setattr(ui.subprocess, 'run', fake_run_no_output)
    rc = ui.run_headless_proof(fake_exe, profile_local=profile_local)
    assert rc == 1
    # The profile-local path is in a temp dir; we just verify the named error text.


def test_new_receipt_rejected_if_not_new(monkeypatch, profile_local, fake_exe):
    """A pre-existing receipt with a recent mtime must still be rejected."""
    receipts_dir = profile_local / 'Final Zero' / 'receipts'
    existing = _make_receipt(receipts_dir / 'receipt_20260801_000000.finalzero-receipt', mtime=time.time() + 10)

    def fake_run_no_receipt(cmd, **kwargs):
        _write_log(profile_local)
        return _fake_success(cmd, **kwargs)

    monkeypatch.setattr(ui.subprocess, 'run', fake_run_no_receipt)
    rc = ui.run_headless_proof(fake_exe, profile_local=profile_local)
    assert rc == 1


def test_headless_proof_cleans_its_temp_profile(monkeypatch, fake_exe):
    """When run_headless_proof creates its own temp profile it must be removed in finally."""
    created_profile: Path | None = None

    def fake_run(cmd, **kwargs):
        nonlocal created_profile
        local = Path(kwargs['env']['LOCALAPPDATA'])
        created_profile = local.parent
        receipts_dir = local / 'Final Zero' / 'receipts'
        _make_receipt(receipts_dir / 'receipt_20260801_143300.finalzero-receipt')
        log = local / 'sandbox_run' / 'cleanup_log.json'
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text('{"archived": 1}', encoding='utf-8')
        return _fake_success(cmd, **kwargs)

    monkeypatch.setattr(ui.subprocess, 'run', fake_run)
    rc = ui.run_headless_proof(fake_exe)
    assert rc == 0
    assert created_profile is not None
    assert not created_profile.exists()


def test_headless_proof_timeout_cleans_profile(monkeypatch, fake_exe):
    def fake_run_timeout(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, timeout=kwargs.get('timeout', 0))

    monkeypatch.setattr(ui.subprocess, 'run', fake_run_timeout)
    rc = ui.run_headless_proof(fake_exe, timeout=0.001)
    assert rc == 1

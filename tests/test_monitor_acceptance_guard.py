"""Acceptance-only service mutation must remain unreachable on an ordinary host."""
import ctypes
import json
from pathlib import Path
import sys

import pytest

from foundry_monitor import acceptance_guard as guard


def test_real_host_refuses_before_report_or_workspace_mutations(tmp_path):
    if sys.platform == 'win32':
        user = ctypes.create_unicode_buffer(257)
        size = ctypes.c_ulong(len(user))
        ctypes.windll.advapi32.GetUserNameW(user, ctypes.byref(size))
        if user.value == 'WDAGUtilityAccount':
            pytest.skip('This regression checks ordinary-host refusal, not the real guest.')
    report = tmp_path / 'never-created.json'
    with pytest.raises(PermissionError):
        guard.sandbox_manifest(report)
    assert not report.exists()
    assert list(tmp_path.iterdir()) == []


@pytest.fixture
def prepared_guard(tmp_path, monkeypatch):
    if sys.platform != 'win32':
        pytest.skip('Windows identity API contract.')
    root, output, manifest = tmp_path / 'workspace', tmp_path / 'output', tmp_path / 'manifest.json'
    root.mkdir()
    output.mkdir()
    manifest.write_text(json.dumps({'kind': 'cleanroom-windows-sandbox-acceptance'}), encoding='utf-8')
    mapping = {'C:/FinalZeroAcceptance': root, 'C:/FinalZeroOutput': output,
               'C:/FinalZeroInput/acceptance-manifest.json': manifest}
    monkeypatch.setattr(guard, 'Path', lambda value: mapping.get(str(value), Path(value)))
    def guest_identity(user, size):
        user.value = 'WDAGUtilityAccount'
        return 1
    monkeypatch.setattr(ctypes.windll.advapi32, 'GetUserNameW', guest_identity)
    return root, output, manifest


def test_only_new_report_inside_prepared_workspace_is_accepted(prepared_guard):
    root, output, _ = prepared_guard
    report = root / 'report.json'
    assert guard.sandbox_manifest(report) == (root.resolve(), report.resolve())
    assert not report.exists()
    with pytest.raises(PermissionError):
        guard.sandbox_manifest(output / 'outside.json')
    report.write_text('existing', encoding='utf-8')
    with pytest.raises(PermissionError):
        guard.sandbox_manifest(report)
    assert report.read_text(encoding='utf-8') == 'existing'


def test_missing_output_and_wrong_manifest_are_refused(prepared_guard):
    root, output, manifest = prepared_guard
    output.rmdir()
    with pytest.raises(PermissionError):
        guard.sandbox_manifest(root / 'report.json')
    output.mkdir()
    manifest.write_text('{"kind":"ordinary-workspace"}', encoding='utf-8')
    with pytest.raises(PermissionError):
        guard.sandbox_manifest(root / 'report.json')
    assert not (root / 'report.json').exists()


def test_service_entry_guards_precede_imports_or_mutations(tmp_path):
    from foundry_monitor.system_acceptance import service_fixture_main, run_system_acceptance
    with pytest.raises(PermissionError):
        service_fixture_main('UnrelatedService')
    if sys.platform == 'win32':
        user = ctypes.create_unicode_buffer(257)
        size = ctypes.c_ulong(len(user))
        ctypes.windll.advapi32.GetUserNameW(user, ctypes.byref(size))
        if user.value == 'WDAGUtilityAccount':
            pytest.skip('This regression must run outside the authorized guest identity.')
    with pytest.raises(PermissionError):
        run_system_acceptance(tmp_path / 'never-created.json')
    assert list(tmp_path.iterdir()) == []

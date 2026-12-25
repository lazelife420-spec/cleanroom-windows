"""System acceptance cannot accidentally mutate the development host."""
import pytest

from final_zero.windows_acceptance import sandbox_manifest


def test_system_acceptance_refuses_host_before_creating_report(tmp_path):
    report = tmp_path / 'system-report.json'
    with pytest.raises((PermissionError, FileNotFoundError)):
        sandbox_manifest(report)
    assert not report.exists()


def test_program_acceptance_refuses_host_before_creating_report_or_fixtures(tmp_path):
    from final_zero.windows_program_acceptance import run_program_acceptance
    report = tmp_path / 'program-queue-report.json'
    with pytest.raises((PermissionError, FileNotFoundError)):
        run_program_acceptance(report)
    assert not report.exists()
    assert not list(tmp_path.iterdir())

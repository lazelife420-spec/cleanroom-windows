"""Startup admin API checks inject registry access, including elevated CI."""
import pytest

import startup_manager_admin as sma
from tests.test_startup_recovery_integrity import registry_environment as registry_fixture

registry_environment = registry_fixture


@pytest.fixture(autouse=True)
def isolated_registry(registry_environment):
    return registry_environment


def test_is_admin():
    # is_admin should return a bool (True or False, not crash)
    result = sma.is_admin()
    assert isinstance(result, bool)


def test_enable_registry_run_non_admin(monkeypatch):
    monkeypatch.setattr(sma, 'is_admin', lambda: False)
    assert sma.enable_registry_run('TestApp', 'C:\\test.exe', 'HKEY_LOCAL_MACHINE')[0] is False


def test_disable_registry_run_non_admin(monkeypatch):
    monkeypatch.setattr(sma, 'is_admin', lambda: False)
    assert sma.disable_registry_run('TestApp', 'HKEY_LOCAL_MACHINE')[0] is False


def test_enable_returns_tuple():
    result = sma.enable_registry_run('TestApp', 'C:\\test.exe')
    assert isinstance(result, tuple)
    assert len(result) == 2
    success, msg = result
    assert isinstance(success, bool)
    assert isinstance(msg, str)


def test_disable_returns_tuple():
    result = sma.disable_registry_run('TestApp')
    assert isinstance(result, tuple)
    assert len(result) == 2
    success, msg = result
    assert isinstance(success, bool)
    assert isinstance(msg, str)

"""Uninstall cleanup never removes another installation's integrations or data."""
from types import SimpleNamespace
import sys

import pytest

from final_zero.installation_cleanup import (
    RegistryIntegrations, ScheduledIntegration, remove_installation_integrations,
)
from tests.test_task_scheduler_native import ComFixture, Task, definition


class Registry:
    def __init__(self, commands=()):
        self.commands = dict(commands)
        self.removed = []
        self.change = None
        self.failure = None

    def candidates(self):
        return list(self.commands.items())

    def remove_if_unchanged(self, key, expected):
        if self.failure:
            raise self.failure
        if self.change:
            self.commands[key] = self.change
        if self.commands[key] != expected:
            return False
        self.removed.append(key)
        del self.commands[key]
        return True

    def remove_receipt_for(self, executable):
        return False


class Scheduler:
    def __init__(self, state='absent'):
        self.state = state
        self.target = None

    def remove_for(self, executable):
        self.target = executable
        return self.state


def test_cleanup_requires_packaged_runtime_or_both_test_adapters(monkeypatch, tmp_path):
    monkeypatch.delattr(sys, 'frozen', raising=False)
    with pytest.raises(ValueError, match='packaged'):
        remove_installation_integrations()
    with pytest.raises(ValueError, match='injected'):
        remove_installation_integrations(tmp_path / 'FinalZero.exe')


def test_exact_installation_commands_removed_other_installations_and_data_preserved(tmp_path):
    own = tmp_path / 'My Install/FinalZero.exe'
    other = tmp_path / 'My Install other/FinalZero.exe'
    data = tmp_path / 'Archive/user-data.txt'
    data.parent.mkdir()
    data.write_text('preserve every byte')
    registry = Registry([
        ('ours', f'"{own}" --open-tab archive'),
        ('other', f'"{other}" --shell-archive "%1"'),
        ('relative', 'FinalZero.exe --open-tab archive'),
        ('ambiguous', f'{own} --open-tab archive'),
    ])
    scheduler = Scheduler('other')
    result = remove_installation_integrations(own, registry=registry, scheduler=scheduler)
    assert result['ok']
    assert registry.removed == ['ours']
    assert set(registry.commands) == {'other', 'relative', 'ambiguous'}
    assert not result['removed_schedule']
    assert data.read_text() == 'preserve every byte'


def test_changed_command_is_preserved_and_permission_failure_is_reported(tmp_path):
    own = tmp_path / 'FinalZero.exe'
    registry = Registry([('key', f'"{own}" --open-tab archive')])
    registry.change = '"C:\\Another\\FinalZero.exe" --open-tab archive'
    result = remove_installation_integrations(own, registry=registry, scheduler=Scheduler())
    assert result['ok'] and not registry.removed
    assert result['skipped'] == ['key']
    registry.change = None
    registry.commands['key'] = f'"{own}" --open-tab archive'
    registry.failure = PermissionError('denied')
    result = remove_installation_integrations(own, registry=registry, scheduler=Scheduler())
    assert not result['ok']
    assert 'denied' in result['errors'][0]


def test_default_target_is_the_frozen_executable(monkeypatch, tmp_path):
    own = tmp_path / 'FinalZero.exe'
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(own))
    scheduler = Scheduler('removed')
    result = remove_installation_integrations(registry=Registry(), scheduler=scheduler)
    assert result['ok'] and result['removed_schedule']
    assert scheduler.target == own


def task(path, arguments, *, running=False):
    value = definition()
    value.Settings.Enabled = True
    action = value.Actions.Create(0)
    action.Path, action.Arguments = str(path), arguments
    result = Task(value)
    result.State = 4 if running else 3
    return result


@pytest.mark.parametrize('kind', ['native', 'legacy-wrapper'])
def test_scheduler_removes_only_the_exact_installation_action(tmp_path, kind):
    own = tmp_path / 'Install/FinalZero.exe'
    com = ComFixture()
    integration = ScheduledIntegration()
    integration.scheduler._execute = lambda operation: operation(com, com)
    com.task = (task(own, '--headless-clean --config "C:\\user.yaml"') if kind == 'native' else
                task('C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe',
                     f'-NoProfile -File "{own.parent / "run_scheduled.ps1"}" -ExePath "{own}"'))
    assert integration.remove_for(own) == 'removed'
    assert com.deleted == [('FinalZeroDaily', 0)]


@pytest.mark.parametrize('kind', ['other-install', 'wrapper-other-exe', 'running', 'multiple-actions'])
def test_scheduler_preserves_unrelated_or_running_tasks(tmp_path, kind):
    own = tmp_path / 'Install/FinalZero.exe'
    other = tmp_path / 'Other/FinalZero.exe'
    com = ComFixture()
    integration = ScheduledIntegration()
    integration.scheduler._execute = lambda operation: operation(com, com)
    com.task = task(other if kind == 'other-install' else own, '--headless-clean', running=kind == 'running')
    if kind == 'wrapper-other-exe':
        com.task = task('C:\\Windows\\powershell.exe',
                        f'-File "{own.parent / "run_scheduled.ps1"}" -ExePath "{other}"')
    elif kind == 'multiple-actions':
        com.task.Definition.Actions.Create(0)
    if kind == 'running':
        with pytest.raises(RuntimeError, match='running'):
            integration.remove_for(own)
    else:
        assert integration.remove_for(own) == 'other'
    assert com.deleted == []


def test_registry_adapter_rechecks_live_command_before_deleting(tmp_path):
    own = tmp_path / 'FinalZero.exe'
    key_path = r'Software\Classes\*\shell\Final Zero.archive_file'
    deletes = []
    class Key:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
    gateway = RegistryIntegrations()
    gateway.registry = SimpleNamespace(HKEY_CURRENT_USER=1,
        OpenKey=lambda *args: Key(),
        QueryValueEx=lambda *args: ('"C:\\Other\\FinalZero.exe" --open-tab archive', 1),
        DeleteKey=lambda *args: deletes.append(args))
    assert not gateway.remove_if_unchanged(key_path, f'"{own}" --open-tab archive')
    assert deletes == []
    with pytest.raises(ValueError, match='outside'):
        gateway.remove_if_unchanged(r'Software\Unrelated\Final Zero.archive', 'anything')


@pytest.mark.parametrize('case', ['owned', 'other-install', 'extension-reassigned'])
def test_historical_per_user_receipt_association_uses_exact_owner(tmp_path, case):
    own = tmp_path / 'Install/FinalZero.exe'
    target = tmp_path / 'Other/FinalZero.exe' if case == 'other-install' else own
    base = r'Software\Classes\FinalZeroReceipt'
    extension = r'Software\Classes\.finalzero-receipt'
    values = {base: {'': 'Final Zero Receipt'}, base + r'\shell': {}, base + r'\shell\open': {},
              base + r'\shell\open\command': {'': f'"{target}" --open-receipt "%1"'},
              base + r'\DefaultIcon': {'': f'{target},0'},
              extension: {'': 'AnotherReceipt' if case == 'extension-reassigned' else 'FinalZeroReceipt',
                          'Content Type': 'application/x-finalzero-receipt'}}
    class Key:
        def __init__(self, path):
            self.path = path
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
    def open_key(hive, path, **kwargs):
        if hive == 2 or path not in values:
            raise FileNotFoundError(path)
        return Key(path)
    def query(key, name):
        if name not in values[key.path]:
            raise FileNotFoundError(name)
        return values[key.path][name], 1
    def delete(hive, path):
        if path not in values:
            raise FileNotFoundError(path)
        if any(name.startswith(path + '\\') for name in values):
            raise OSError('contains subkeys')
        del values[path]
    gateway = RegistryIntegrations()
    gateway.registry = SimpleNamespace(HKEY_CURRENT_USER=1, HKEY_LOCAL_MACHINE=2, KEY_QUERY_VALUE=1, KEY_SET_VALUE=2,
        OpenKey=open_key, QueryValueEx=query, DeleteKey=delete,
        DeleteValue=lambda key, name: values[key.path].pop(name),
        QueryInfoKey=lambda key: (sum(name.startswith(key.path + '\\') for name in values), len(values[key.path]), 0))
    assert gateway.remove_receipt_for(own) == (case != 'other-install')
    if case == 'other-install':
        assert base + r'\shell\open\command' in values
        assert values[extension][''] == 'FinalZeroReceipt'
    elif case == 'extension-reassigned':
        assert values[extension][''] == 'AnotherReceipt'
        assert base not in values
    else:
        assert not values

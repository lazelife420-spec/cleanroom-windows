"""Registry mutation tests use an injected fake, never the host registry."""
import json
import sys
from contextlib import contextmanager

import pytest

import startup_manager_admin as admin


class FakeRegistry:
    HKEY_CURRENT_USER = 2147483649
    HKEY_LOCAL_MACHINE = 2147483650
    KEY_READ = 1
    KEY_WRITE = 2
    REG_SZ = 1
    REG_EXPAND_SZ = 2

    def __init__(self):
        self.values = {}
        self.deleted = []
        self.written = []
        self.fail_delete = False
        self.before_delete = lambda *args: None

    @contextmanager
    def OpenKey(self, hive, key, access=0):
        yield (hive, key)

    def QueryValueEx(self, key, name):
        try:
            return self.values[(*key, name)]
        except KeyError:
            raise FileNotFoundError(name) from None

    def DeleteValue(self, key, name):
        self.before_delete(key, name)
        if self.fail_delete:
            raise PermissionError('simulated registry denial')
        self.deleted.append((*key, name))
        del self.values[(*key, name)]

    def SetValueEx(self, key, name, reserved, value_type, command):
        self.written.append((*key, name, command, value_type))
        self.values[(*key, name)] = (command, value_type)


@pytest.fixture
def registry_environment(tmp_path, monkeypatch):
    registry = FakeRegistry()
    monkeypatch.setitem(sys.modules, 'winreg', registry)
    monkeypatch.setattr(admin, 'DISABLED_STORE', tmp_path / 'startup-recovery.json')
    monkeypatch.setattr(admin, 'is_admin', lambda: True)
    return registry


def value_id(registry, key=None):
    return (registry.HKEY_CURRENT_USER, key or admin.RUN_KEY, 'Example')


def test_durable_backup_precedes_delete_and_expandable_type_round_trips(registry_environment):
    registry = registry_environment
    identity = value_id(registry)
    command = r'%LOCALAPPDATA%\Example\example.exe --startup'
    registry.values[identity] = (command, registry.REG_EXPAND_SZ)
    observed = []

    def backup_exists_before_delete(key, name):
        rows = json.loads(admin.DISABLED_STORE.read_text(encoding='utf-8'))
        assert rows[0]['command'] == command and rows[0]['value_type'] == registry.REG_EXPAND_SZ
        observed.append(True)

    registry.before_delete = backup_exists_before_delete
    assert admin.disable_registry_run('Example')[0]
    assert observed and identity not in registry.values
    assert admin.restore_disabled('Example')[0]
    assert registry.values[identity] == (command, registry.REG_EXPAND_SZ)
    assert admin.list_disabled() == []


def test_reviewed_backup_is_checked_under_lock_before_registry_restore(registry_environment):
    registry = registry_environment
    admin.backup_disabled_entry('Example', 'reviewed.exe', 'HKEY_CURRENT_USER', admin.RUN_KEY, registry.REG_SZ)
    reviewed = dict(admin.list_disabled()[0], kind='disabled', state='Disabled', detail='reviewed.exe')
    admin.backup_disabled_entry('Example', 'replacement.exe', 'HKEY_CURRENT_USER', admin.RUN_KEY, registry.REG_EXPAND_SZ)
    changed_store = admin.DISABLED_STORE.read_bytes()
    ok, message = admin.restore_disabled('Example', 'HKEY_CURRENT_USER', key_path=admin.RUN_KEY,
                                         expected_record=reviewed)
    assert not ok and 'changed since review' in message
    assert not registry.written
    assert admin.DISABLED_STORE.read_bytes() == changed_store


def test_unchanged_reviewed_startup_record_restores_with_inventory_fields(registry_environment):
    registry = registry_environment
    command = r'%LOCALAPPDATA%\\Example\\example.exe'
    admin.backup_disabled_entry('Example', command, 'HKEY_CURRENT_USER', admin.RUN_KEY, registry.REG_EXPAND_SZ)
    reviewed = dict(admin.list_disabled()[0], kind='disabled', state='Disabled', detail=command)
    assert admin.restore_disabled('Example', 'HKEY_CURRENT_USER', key_path=admin.RUN_KEY,
                                  expected_record=reviewed)[0]
    assert registry.values[value_id(registry)] == (command, registry.REG_EXPAND_SZ)
    assert admin.list_disabled() == []


def test_standard_user_can_disable_and_restore_own_entry_but_not_computer_entry(registry_environment, monkeypatch):
    registry = registry_environment
    monkeypatch.setattr(admin, 'is_admin', lambda: False)
    own = value_id(registry)
    machine = (registry.HKEY_LOCAL_MACHINE, admin.RUN_KEY, 'Example')
    registry.values[own] = ('own.exe', registry.REG_SZ)
    registry.values[machine] = ('machine.exe', registry.REG_SZ)
    assert admin.disable_registry_run('Example')[0]
    assert own not in registry.values
    assert admin.restore_disabled('Example')[0]
    assert registry.values[own] == ('own.exe', registry.REG_SZ)
    ok, message = admin.disable_registry_run('Example', 'HKEY_LOCAL_MACHINE')
    assert not ok and 'Administrator' in message
    assert not admin.enable_registry_run('Example', 'replacement.exe', 'HKEY_LOCAL_MACHINE')[0]
    assert registry.values[machine] == ('machine.exe', registry.REG_SZ)


def test_atomic_backup_failure_preserves_prior_store_and_live_value(registry_environment, monkeypatch):
    registry = registry_environment
    registry.values[value_id(registry)] = ('new.exe', registry.REG_SZ)
    admin.backup_disabled_entry('Prior', 'prior.exe', 'HKEY_CURRENT_USER', admin.RUN_KEY)
    previous = admin.DISABLED_STORE.read_bytes()
    monkeypatch.setattr(admin.os, 'replace', lambda *args: (_ for _ in ()).throw(OSError('disk full')))
    ok, message = admin.disable_registry_run('Example')
    assert not ok and 'disk full' in message
    assert not registry.deleted
    assert registry.values[value_id(registry)] == ('new.exe', registry.REG_SZ)
    assert admin.DISABLED_STORE.read_bytes() == previous
    assert not list(admin.DISABLED_STORE.parent.glob('startup-recovery-*.tmp'))


@pytest.mark.parametrize('content', ['broken JSON', '{}', '[null]', '[{"name":"broken"}]'])
def test_corrupt_recovery_store_is_preserved_and_blocks_mutation(registry_environment, content):
    registry = registry_environment
    registry.values[value_id(registry)] = ('example.exe', registry.REG_SZ)
    admin.DISABLED_STORE.write_text(content, encoding='utf-8')
    assert not admin.disable_registry_run('Example')[0]
    assert not admin.restore_disabled('Example')[0]
    assert not registry.deleted and not registry.written
    assert admin.DISABLED_STORE.read_text(encoding='utf-8') == content


def test_failed_registry_removal_retains_backup_without_changing_live_value(registry_environment):
    registry = registry_environment
    registry.values[value_id(registry)] = ('example.exe', registry.REG_SZ)
    registry.fail_delete = True
    assert not admin.disable_registry_run('Example')[0]
    assert admin.list_disabled()[0]['command'] == 'example.exe'
    assert registry.values[value_id(registry)] == ('example.exe', registry.REG_SZ)
    assert admin.restore_disabled('Example')[0]
    assert not registry.written, 'An already-identical live value needs no write.'


def test_failed_removal_inventory_marks_backup_as_active_recovery_only(registry_environment, monkeypatch, tmp_path):
    import startup_manager
    registry = registry_environment
    registry.values[value_id(registry)] = ('example.exe', registry.REG_SZ)
    registry.fail_delete = True
    assert not admin.disable_registry_run('Example')[0]
    monkeypatch.setattr(startup_manager, 'list_startup_entries', lambda: {'registry': [
        {'hive': str(registry.HKEY_CURRENT_USER), 'key': admin.RUN_KEY.upper(),
         'name': 'EXAMPLE', 'command': 'example.exe'}]})
    rows = make_service(tmp_path).startup()
    assert [row['kind'] for row in rows] == ['registry', 'recovery']
    assert rows[1]['state'] == 'Backup retained · entry still active'
    assert len(admin.list_disabled()) == 1


def test_restore_keeps_backup_and_reports_success_if_record_cleanup_fails(registry_environment, monkeypatch):
    registry = registry_environment
    registry.values[value_id(registry)] = ('example.exe', registry.REG_SZ)
    assert admin.disable_registry_run('Example')[0]
    save = admin._save_disabled

    def fail_cleanup(rows):
        if not rows:
            raise OSError('recovery store read-only')
        save(rows)

    monkeypatch.setattr(admin, '_save_disabled', fail_cleanup)
    ok, message = admin.restore_disabled('Example')
    assert ok and 'recovery record was retained' in message
    assert registry.values[value_id(registry)] == ('example.exe', registry.REG_SZ)
    assert len(admin.list_disabled()) == 1


def test_value_changed_during_backup_is_not_removed_or_overwritten(registry_environment, monkeypatch):
    registry = registry_environment
    identity = value_id(registry)
    registry.values[identity] = ('reviewed.exe', registry.REG_SZ)
    save = admin._save_disabled

    def save_then_external_change(rows):
        save(rows)
        registry.values[identity] = ('replacement.exe', registry.REG_EXPAND_SZ)

    monkeypatch.setattr(admin, '_save_disabled', save_then_external_change)
    ok, message = admin.disable_registry_run('Example')
    assert not ok and 'changed during backup' in message
    assert not registry.deleted
    assert not admin.restore_disabled('Example')[0]
    assert registry.values[identity] == ('replacement.exe', registry.REG_EXPAND_SZ)
    assert admin.list_disabled()[0]['command'] == 'reviewed.exe'


def test_stale_reviewed_command_cannot_disable_replacement(registry_environment):
    registry = registry_environment
    registry.values[value_id(registry)] = ('replacement.exe', registry.REG_SZ)
    ok, message = admin.disable_registry_run('Example', expected_command='reviewed.exe')
    assert not ok and 'changed since review' in message
    assert not registry.deleted and not admin.DISABLED_STORE.exists()


def test_registry_views_with_same_name_have_distinct_backups_and_restore_targets(registry_environment):
    registry = registry_environment
    native, wow = admin.RUN_KEYS
    registry.values[value_id(registry, native)] = ('native.exe', registry.REG_SZ)
    registry.values[value_id(registry, wow)] = ('%APPDATA%\\wow.exe', registry.REG_EXPAND_SZ)
    assert admin.disable_registry_run('Example', key_path=wow)[0]
    assert registry.values[value_id(registry, native)] == ('native.exe', registry.REG_SZ)
    assert admin.disable_registry_run('Example', key_path=native)[0]
    assert len(admin.list_disabled()) == 2
    assert not admin.restore_disabled('Example')[0], 'Ambiguous legacy command must not guess a registry view.'
    assert admin.restore_disabled('Example', key_path=wow)[0]
    assert registry.values[value_id(registry, wow)] == ('%APPDATA%\\wow.exe', registry.REG_EXPAND_SZ)
    assert value_id(registry, native) not in registry.values
    assert admin.list_disabled()[0]['key'] == native


def make_service(tmp_path):
    import yaml
    from final_zero.service import FinalZeroService
    config = tmp_path / 'config.yaml'
    config.write_text(yaml.safe_dump({'paths': [str(tmp_path)], 'archive_dir': str(tmp_path / 'archive'),
        'log_file': str(tmp_path / 'history.json')}), encoding='utf-8')
    return FinalZeroService(config)


def test_native_service_passes_exact_reviewed_registry_key_and_command(registry_environment, monkeypatch, tmp_path):
    registry = registry_environment
    native, wow = admin.RUN_KEYS
    registry.values[value_id(registry, native)] = ('native.exe', registry.REG_SZ)
    registry.values[value_id(registry, wow)] = ('wow.exe', registry.REG_SZ)
    service = make_service(tmp_path)
    monkeypatch.setattr(service, 'startup', lambda: [])
    row = {'name': 'Example', 'kind': 'registry', 'hive': str(registry.HKEY_CURRENT_USER),
           'key': wow, 'command': 'wow.exe'}
    service.set_startup_enabled(row, False)
    assert registry.values[value_id(registry, native)] == ('native.exe', registry.REG_SZ)
    assert value_id(registry, wow) not in registry.values
    service.set_startup_enabled(dict(row, kind='disabled'), True)
    assert registry.values[value_id(registry, wow)] == ('wow.exe', registry.REG_SZ)

"""Synthetic fixtures matching published v1.0.10 (commit 9ec700fcc2be).

That release already used the Final Zero profile. Its main.apply_actions wrote
six-field archive rows, and startup_manager_admin.backup_disabled_entry did not
record a registry value type. These fixtures deliberately do not call today's
writers to construct either historical format.
"""
import json
from pathlib import Path

import pytest
import yaml

import cleanup_log_io
import receipts
import startup_manager
import startup_manager_admin as admin
from final_zero.service import FinalZeroService
from tests.test_startup_recovery_integrity import registry_environment as registry_fixture

registry_environment = registry_fixture


@pytest.fixture
def service(tmp_path, monkeypatch):
    profile = tmp_path / 'Final Zero'
    profile.mkdir()
    downloads = tmp_path / 'Downloads'
    downloads.mkdir()
    config = profile / 'cleanup_config.yaml'
    config.write_text(yaml.safe_dump({
        'paths': [str(downloads)],
        'archive_dir': str(downloads / 'cleanup_archive'),
        'log_file': str(profile / 'cleanup_log.json'),
        'plan_file': str(profile / 'cleanup_plan.json'),
    }), encoding='utf-8')
    monkeypatch.setattr(receipts, 'RECEIPT_DIR', profile / 'receipts')
    return FinalZeroService(config)


@pytest.mark.parametrize('newer_source_exists', [False, True])
def test_published_archive_row_restores_without_losing_modern_data(service, newer_source_exists):
    downloads = Path(service.config['paths'][0])
    modern_source = downloads / 'modern.zip'
    modern_source.write_bytes(b'a separate modern archive')
    info = modern_source.stat()
    modern = service.archive([{
        'path': str(modern_source), 'size': info.st_size,
        'mtime_ns': info.st_mtime_ns, 'reason': 'manual-review',
    }])['moved'][0]
    assert modern['event_id']
    modern_archive = Path(modern['dest'])
    modern_bytes = modern_archive.read_bytes()
    config_bytes = service.config_path.read_bytes()

    source = downloads / 'old-download.zip'
    archived = service.archive_dir / source.name
    archived.write_bytes(b'archived with Final Zero 1.0.10')
    legacy = {
        'src': str(source), 'dest': str(archived), 'reason': 'old-download',
        'size': archived.stat().st_size, 'when': '2026-08-03T09:10:11.123456',
        'action': 'archived',
    }
    service.log_path.write_text(json.dumps([legacy, modern], indent=2), encoding='utf-8')
    history_bytes = service.log_path.read_bytes()
    if newer_source_exists:
        source.write_bytes(b'newer user file that must survive')

    snapshot = service.snapshot(verify=True)
    row = next(record for record in snapshot['records'] if record['src'] == str(source))
    assert row['state'] == 'Available' and row['restorable']
    assert row['when'] == legacy['when'] and row['reason'] == legacy['reason']
    assert 'event_id' not in row and 'kind' not in row
    assert snapshot['available_count'] == snapshot['custody']['verified'] == 2
    assert service.log_path.read_bytes() == history_bytes, 'Reading old history must not rewrite it.'

    result = service.restore([row])
    assert result['results'][0]['ok']
    assert source.read_bytes() == b'archived with Final Zero 1.0.10'
    assert not archived.exists()
    conflicts = list(downloads.glob('old-download.restoreconflict.*.zip'))
    if newer_source_exists:
        assert len(conflicts) == 1
        assert conflicts[0].read_bytes() == b'newer user file that must survive'
    else:
        assert conflicts == []
    assert modern_archive.read_bytes() == modern_bytes
    assert not modern_source.exists()
    assert service.config_path.read_bytes() == config_bytes

    history = cleanup_log_io.read_entries(service.log_path)
    assert history[:2] == [legacy, modern]
    assert len(history) == 3 and history[-1]['action'] == 'restore' and history[-1]['ok']
    assert result['snapshot']['available_count'] == 1
    assert {record['src']: record['state'] for record in result['snapshot']['records']} == {
        str(source): 'Restored', str(modern_source): 'Available',
    }


@pytest.mark.parametrize('conflicting_live_value', [False, True])
def test_published_startup_backup_without_value_type_remains_recoverable(
        service, registry_environment, monkeypatch, conflicting_live_value):
    registry = registry_environment
    monkeypatch.setattr(startup_manager, 'list_startup_entries', lambda: {'registry': []})
    legacy = {
        'name': 'Example', 'command': r'"C:\Program Files\Example\example.exe" --startup',
        'hive': 'HKEY_CURRENT_USER', 'key': admin.RUN_KEY,
        'disabled_at': '2026-08-03T09:10:11.123456',
    }
    # A modern recovery entry with the same name in the other registry view
    # must survive consuming, or failing to consume, the historical record.
    admin.backup_disabled_entry('Example', r'%LOCALAPPDATA%\Modern\app.exe',
        'HKEY_CURRENT_USER', admin.RUN_KEYS[1], registry.REG_EXPAND_SZ)
    modern = admin.list_disabled()[0]
    admin.DISABLED_STORE.write_text(json.dumps([legacy, modern], indent=2), encoding='utf-8')
    original_store = admin.DISABLED_STORE.read_bytes()
    row = next(entry for entry in service.startup() if entry['key'] == admin.RUN_KEY)
    assert row['kind'] == 'disabled' and 'value_type' not in row
    assert admin.DISABLED_STORE.read_bytes() == original_store

    identity = (registry.HKEY_CURRENT_USER, admin.RUN_KEY, legacy['name'])
    if conflicting_live_value:
        # A live startup value can appear after the user reviews a backup.
        registry.values[identity] = ('newer-user-command.exe', registry.REG_EXPAND_SZ)
        with pytest.raises(RuntimeError, match='not overwritten'):
            service.set_startup_enabled(row, True)
        assert registry.values[identity] == ('newer-user-command.exe', registry.REG_EXPAND_SZ)
        assert not registry.written
        assert admin.DISABLED_STORE.read_bytes() == original_store
    else:
        result = service.set_startup_enabled(row, True)
        assert 'Restored Example' in result['message']
        assert registry.values[identity] == (legacy['command'], registry.REG_SZ)
        assert admin.list_disabled() == [modern]
    assert not registry.deleted

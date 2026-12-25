"""Upgrade retries never publish partial user data or replace an existing profile."""
import json
import os
from pathlib import Path

import pytest

import brand


@pytest.fixture
def profile(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setattr(brand, '_migrated', False)
    legacy = tmp_path / 'SmartClean'
    legacy.mkdir()
    return tmp_path, legacy, tmp_path / 'Final Zero'


def test_interrupted_migration_copy_is_not_accepted_on_retry(profile, monkeypatch):
    base, legacy, modern = profile
    source = legacy / 'cleanup_log.json'
    original = b'[{"action":"archived","src":"original.txt","dest":"archive.txt"}]'
    source.write_bytes(original)
    copy = brand.shutil.copyfile

    def interrupted(src, dest):
        Path(dest).write_bytes(b'[{"partial":')
        raise OSError('simulated disk full')

    monkeypatch.setattr(brand.shutil, 'copyfile', interrupted)
    with pytest.raises(OSError, match='disk full'):
        brand.migrate_legacy_data(base)
    assert not (modern / source.name).exists()
    assert not (modern / brand.MIGRATION_RECEIPT_NAME).exists()
    assert not list(modern.glob('migration-copy-*.tmp'))
    assert source.read_bytes() == original
    monkeypatch.setattr(brand.shutil, 'copyfile', copy)
    assert brand.migrate_legacy_data(base)[0]
    assert (modern / source.name).read_bytes() == original


def test_migration_receipt_failure_is_retryable_without_partial_receipt(profile, monkeypatch):
    base, legacy, modern = profile
    (legacy / 'ui_prefs.json').write_text('{"theme":"dark"}', encoding='utf-8')
    replace = brand.os.replace

    def fail_receipt(src, dest):
        if Path(dest).name == brand.MIGRATION_RECEIPT_NAME:
            raise OSError('receipt unavailable')
        return replace(src, dest)

    monkeypatch.setattr(brand.os, 'replace', fail_receipt)
    with pytest.raises(OSError, match='receipt unavailable'):
        brand.migrate_legacy_data(base)
    assert json.loads((modern / 'ui_prefs.json').read_text()) == {'theme': 'dark'}
    assert not (modern / brand.MIGRATION_RECEIPT_NAME).exists()
    assert not list(modern.glob('migration-receipt-*.tmp'))
    monkeypatch.setattr(brand.os, 'replace', replace)
    assert brand.migrate_legacy_data(base)[0]
    assert (legacy / 'ui_prefs.json').read_bytes() == (modern / 'ui_prefs.json').read_bytes()


def test_migration_rejects_a_copy_that_changed_while_reading(profile, monkeypatch):
    base, legacy, modern = profile
    source = legacy / 'settings.json'
    source.write_text('{"old":true}', encoding='utf-8')
    copy = brand.shutil.copyfile

    def concurrent_writer(src, dest):
        copy(src, dest)
        Path(src).write_text('{"new":true}', encoding='utf-8')

    monkeypatch.setattr(brand.shutil, 'copyfile', concurrent_writer)
    with pytest.raises(OSError, match='changed during migration'):
        brand.migrate_legacy_data(base)
    assert not (modern / 'settings.json').exists()
    assert not (modern / brand.MIGRATION_RECEIPT_NAME).exists()


def test_a_profile_file_created_during_copy_is_not_overwritten(profile, monkeypatch):
    base, legacy, modern = profile
    source = legacy / 'settings.json'
    source.write_text('legacy', encoding='utf-8')
    copy = brand.shutil.copyfile

    def existing_app_write(src, dest):
        copy(src, dest)
        (modern / source.name).write_text('current user settings', encoding='utf-8')

    monkeypatch.setattr(brand.shutil, 'copyfile', existing_app_write)
    brand.migrate_legacy_data(base)
    assert (modern / source.name).read_text() == 'current user settings'
    assert source.read_text() == 'legacy'


@pytest.mark.parametrize('migrate', [False, True])
def test_frozen_relative_profile_paths_survive_an_install_directory_change(profile, monkeypatch, migrate):
    base, legacy, modern = profile
    import main as engine

    original = legacy if migrate else modern
    original.mkdir(exist_ok=True)
    config = original / 'cleanup_config.yaml'
    payload = ('paths: [scan]\narchive_dir: archive\nlog_file: cleanup_log.json\n'
               'plan_file: cleanup_plan.json\ntelemetry: {enabled: false, usage_log: usage.json}\n')
    config.write_text(payload, encoding='utf-8')
    history = b'[]'
    (original / 'cleanup_log.json').write_bytes(history)
    (original / 'archive').mkdir()
    (original / 'archive' / 'keep.txt').write_text('recovery data', encoding='utf-8')
    install = base / 'Program Files' / 'Final Zero'
    install.mkdir(parents=True)
    monkeypatch.chdir(install)
    monkeypatch.setattr(engine.sys, 'frozen', True, raising=False)
    monkeypatch.setattr(engine, 'user_config_dir', brand.user_data_dir)
    monkeypatch.setattr(engine, '_app_dir', lambda: install)
    chosen = engine.default_config_path()
    assert chosen == modern / 'cleanup_config.yaml'
    loaded = engine.load_config(chosen)
    assert loaded['log_file'] == str(modern / 'cleanup_log.json')
    assert loaded['archive_dir'] == str(modern / 'archive')
    assert loaded['paths'] == [str(modern / 'scan')]
    assert loaded['telemetry']['usage_log'] == str(modern / 'usage.json')
    assert chosen.read_text(encoding='utf-8') == payload
    assert (modern / 'cleanup_log.json').read_bytes() == history
    assert (modern / 'archive' / 'keep.txt').read_text() == 'recovery data'
    assert not (install / 'cleanup_config.yaml').exists()
    assert not (install / 'cleanup_log.json').exists()
    if migrate:
        assert config.read_text(encoding='utf-8') == payload
        assert (legacy / 'archive' / 'keep.txt').read_text() == 'recovery data'


def test_migration_preserves_file_timestamp(profile):
    base, legacy, modern = profile
    source = legacy / 'old.txt'
    source.write_text('unchanged', encoding='utf-8')
    os.utime(source, ns=(1_000_000_000, 2_000_000_000))
    brand.migrate_legacy_data(base)
    assert (modern / 'old.txt').stat().st_mtime_ns == source.stat().st_mtime_ns

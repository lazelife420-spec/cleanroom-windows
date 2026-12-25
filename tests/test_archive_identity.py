"""Restore eligibility must agree with archive metadata and current history."""
from pathlib import Path

import pytest
import yaml

import cleanup_log_io
import receipts
import restore
from final_zero.service import FinalZeroService


@pytest.fixture
def service(tmp_path, monkeypatch):
    scan = tmp_path / 'scan'
    scan.mkdir()
    config = tmp_path / 'config.yaml'
    config.write_text(yaml.safe_dump({'paths': [str(scan)],
        'archive_dir': str(tmp_path / 'archive'), 'log_file': str(tmp_path / 'history.json')}), encoding='utf-8')
    monkeypatch.setattr(receipts, 'RECEIPT_DIR', tmp_path / 'receipts')
    return FinalZeroService(config)


def archive_file(service, name='sample.zip', payload=b'original payload'):
    source = Path(service.config['paths'][0]) / name
    source.write_bytes(payload)
    info = source.stat()
    result = service.archive([{'path': str(source), 'size': info.st_size,
                              'mtime_ns': info.st_mtime_ns, 'reason': 'manual-review'}])
    return result['moved'][0]


def test_changed_file_size_is_not_available_verified_or_restorable(service):
    row = archive_file(service)
    destination = Path(row['dest'])
    destination.write_bytes(b'changed payload with a different size')
    snapshot = service.snapshot(verify=True)
    assert snapshot['records'][0]['state'] == 'Archive copy changed'
    assert snapshot['available_count'] == 0
    assert snapshot['archived_bytes'] == 0
    assert snapshot['custody']['verified'] == 0
    assert snapshot['custody']['missing'] == 1
    with pytest.raises(ValueError, match='changed'):
        service.restore([row])
    assert not Path(row['src']).exists()
    assert destination.read_bytes() == b'changed payload with a different size'


def test_file_replaced_by_directory_is_an_integrity_gap(service):
    row = archive_file(service)
    destination = Path(row['dest'])
    destination.unlink()
    destination.mkdir()
    (destination / 'unrelated.txt').write_text('do not restore this as a ZIP', encoding='utf-8')
    snapshot = service.snapshot(verify=True)
    assert snapshot['records'][0]['state'] == 'Archive copy changed'
    assert snapshot['custody'] == {'total': 1, 'verified': 0, 'missing': 1,
                                   'missing_items': [row['src']], 'bytes_in_custody': 0}
    with pytest.raises(ValueError, match='changed'):
        service.restore([row])
    assert destination.is_dir() and not Path(row['src']).exists()


def test_typed_directory_replaced_by_file_is_not_restorable(service):
    source = Path(service.config['paths'][0]) / 'program-data'
    source.mkdir()
    (source / 'settings.txt').write_text('settings', encoding='utf-8')
    result = service.archive_leftovers([{'path': str(source)}])
    row = result['moved'][0]
    destination = Path(row['dest'])
    (destination / 'settings.txt').unlink()
    destination.rmdir()
    destination.write_bytes(b'settings')
    snapshot = service.snapshot()
    assert snapshot['records'][0]['state'] == 'Archive copy changed'
    assert not snapshot['records'][0]['restorable']
    with pytest.raises(ValueError, match='changed'):
        service.restore([row])
    assert destination.is_file() and not source.exists()


def test_zero_byte_new_file_stays_restorable(service):
    row = archive_file(service, payload=b'')
    snapshot = service.snapshot(verify=True)
    assert snapshot['available_count'] == 1
    assert snapshot['custody']['verified'] == 1
    result = service.restore([snapshot['records'][0]])
    assert result['results'][0]['ok']
    assert Path(row['src']).read_bytes() == b''


def test_legacy_untyped_directory_keeps_restore_compatibility(service):
    destination = service.archive_dir / 'legacy-folder'
    destination.mkdir(parents=True)
    (destination / 'data.txt').write_text('legacy data', encoding='utf-8')
    source = Path(service.config['paths'][0]) / 'legacy-folder'
    row = {'action': 'archived', 'src': str(source), 'dest': str(destination), 'size': 999}
    cleanup_log_io.write_entries(service.log_path, [row])
    snapshot = service.snapshot()
    assert snapshot['available_count'] == 1
    assert service.restore(snapshot['records'])['results'][0]['ok']
    assert (source / 'data.txt').read_text(encoding='utf-8') == 'legacy data'


def test_duplicate_rows_do_not_offer_two_restores_for_one_copy(service):
    row = archive_file(service)
    duplicate = dict(row, event_id='another-operation')
    cleanup_log_io.append_entries(service.log_path, [duplicate])
    snapshot = service.snapshot(verify=True)
    assert snapshot['available_count'] == 0
    assert {r['state'] for r in snapshot['records']} == {'Destination conflict'}
    assert snapshot['custody']['missing'] == 2
    with pytest.raises(ValueError, match='ambiguous'):
        service.restore([row])
    assert Path(row['dest']).is_file()


def test_duplicate_restore_selection_is_rejected_before_any_move(service):
    row = archive_file(service)
    with pytest.raises(ValueError, match='ambiguous'):
        service.restore([row, row])
    assert Path(row['dest']).is_file() and not Path(row['src']).exists()


def test_reused_destination_is_rejected_after_waiting_for_history_lock(service, monkeypatch):
    row = archive_file(service)
    real_journal = cleanup_log_io.ActionJournal

    class CompetingOperation(real_journal):
        def __enter__(self):
            replacement = dict(row, event_id='replacement-event', when='2026-11-03T23:59:59')
            cleanup_log_io.write_entries(service.log_path, [replacement])
            return super().__enter__()

    monkeypatch.setattr(cleanup_log_io, 'ActionJournal', CompetingOperation)
    with pytest.raises(ValueError, match='stale'):
        service.restore([row])
    assert Path(row['dest']).read_bytes() == b'original payload'
    assert not Path(row['src']).exists()
    assert all(e['action'] != 'restore' for e in cleanup_log_io.read_entries(service.log_path))


def test_outside_change_during_batch_skips_changed_copy_and_restores_valid_sibling(service, monkeypatch):
    first = archive_file(service, 'first.zip')
    second = archive_file(service, 'second.zip')
    real_restore = restore.restore_one

    def change_next(src, dest, apply=False):
        if dest == first['dest']:
            Path(second['dest']).write_bytes(b'a changed second archive copy')
        return real_restore(src, dest, apply=apply)

    monkeypatch.setattr(restore, 'restore_one', change_next)
    result = service.restore([first, second])
    assert [r['ok'] for r in result['results']] == [True, False]
    assert Path(first['src']).read_bytes() == b'original payload'
    assert not Path(second['src']).exists()
    assert Path(second['dest']).read_bytes() == b'a changed second archive copy'
    assert any(r['state'] == 'Archive copy changed' for r in result['snapshot']['records'])
    assert sum(e['action'] == 'restore' for e in cleanup_log_io.read_entries(service.log_path)) == 1


def test_changed_registry_export_is_not_imported(service):
    class Gateway:
        calls = []

        def restore(self, path):
            self.calls.append(path)
            return True, 'must not run'

    service.registry_gateway = Gateway()
    destination = service.archive_dir / 'sample.reg'
    destination.parent.mkdir()
    destination.write_bytes(b'original export')
    row = {'action': 'archived', 'src': r'REGISTRY::HKEY_CURRENT_USER\Software\Sample',
           'dest': str(destination), 'kind': 'registry', 'event_id': 'registry-backup',
           'size': destination.stat().st_size}
    cleanup_log_io.write_entries(service.log_path, [row])
    destination.write_bytes(b'this export has changed')
    with pytest.raises(ValueError, match='changed'):
        service.restore([row])
    assert not service.registry_gateway.calls


def test_history_cannot_restore_a_live_path_into_itself(service):
    live = Path(service.config['paths'][0]) / 'keep.zip'
    live.write_bytes(b'live payload')
    row = {'action': 'archived', 'src': str(live), 'dest': str(live), 'size': live.stat().st_size}
    cleanup_log_io.write_entries(service.log_path, [row])
    assert service.snapshot()['records'][0]['state'] == 'Archive copy changed'
    with pytest.raises(ValueError, match='changed'):
        service.restore([row])
    assert live.read_bytes() == b'live payload'

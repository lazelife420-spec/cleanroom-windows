"""Regression coverage for archive loss, recovery, and durable history."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest

import cleanup_log_io
import file_transactions
import main
import proof
import restore


def candidates(tmp_path, count=3):
    result = []
    for i in range(count):
        source = tmp_path / f'source-{i}' / 'same.zip'
        source.parent.mkdir()
        source.write_text(f'unique payload {i}', encoding='utf-8')
        result.append({'path': str(source), 'size': source.stat().st_size,
                       'reason': 'installer/archive'})
    return result


def test_same_name_batch_preserves_every_payload_and_restore_record(tmp_path, monkeypatch):
    class Clock:
        @staticmethod
        def now():
            return datetime(2026, 11, 3, 12, 0, 0)

    monkeypatch.setattr(main, 'datetime', Clock)
    items = candidates(tmp_path)
    archive = tmp_path / 'archive'
    log_path = tmp_path / 'log.json'
    entries = main.apply_actions(items, {'log_file': str(log_path)}, archive)
    assert len({e['dest'] for e in entries}) == 3
    assert {p.read_text() for p in archive.iterdir()} == {f'unique payload {i}' for i in range(3)}
    assert cleanup_log_io.read_entries(log_path) == entries
    for entry in entries:
        assert restore.restore_one(entry['src'], entry['dest'], apply=True)[0]
    assert all(Path(c['path']).read_text() == f'unique payload {i}' for i, c in enumerate(items))


def test_concurrent_moves_do_not_overwrite(tmp_path):
    items = candidates(tmp_path, 20)
    with ThreadPoolExecutor(max_workers=4) as pool:
        targets = list(pool.map(lambda c: file_transactions.move_file(c['path'], tmp_path / 'archive'), items))
    assert len(set(targets)) == 20
    assert {p.read_text() for p in targets} == {f'unique payload {i}' for i in range(20)}


def test_interrupted_commit_is_recoverable_from_durable_journal(tmp_path, monkeypatch):
    items = candidates(tmp_path, 1)
    path = tmp_path / 'log.json'
    original_write = cleanup_log_io.write_entries
    calls = []

    def fail_commit(path, rows):
        calls.append(rows)
        if len(calls) == 2:
            raise OSError('simulated disk write failure')
        original_write(path, rows)

    monkeypatch.setattr(cleanup_log_io, 'write_entries', fail_commit)
    with pytest.raises(OSError, match='simulated'):
        main.apply_actions(items, {'log_file': str(path)}, tmp_path / 'archive')
    recovered = restore.load_log(path)
    assert len(recovered) == 1
    assert Path(recovered[0]['dest']).read_text() == 'unique payload 0'
    assert not Path(items[0]['path']).exists()
    monkeypatch.setattr(cleanup_log_io, 'write_entries', original_write)
    cleanup_log_io.append_entries(path, recovered)
    assert len(cleanup_log_io.read_entries(path)) == 1


def test_unreadable_history_is_preserved_when_backup_fails(tmp_path, monkeypatch):
    path = tmp_path / 'log.json'
    path.write_text('damaged original history', encoding='utf-8')
    items = candidates(tmp_path, 1)

    def fail(*args, **kwargs):
        raise OSError('cannot create backup')

    monkeypatch.setattr(cleanup_log_io.shutil, 'copy2', fail)
    with pytest.raises(OSError, match='Cannot preserve'):
        main.apply_actions(items, {'log_file': str(path)}, tmp_path / 'archive')
    assert path.read_text() == 'damaged original history'
    assert Path(items[0]['path']).exists()


def test_atomic_history_write_preserves_previous_version_on_failure(tmp_path, monkeypatch):
    path = tmp_path / 'log.json'
    path.write_text('[{"action": "existing"}]', encoding='utf-8')

    def fail(*args):
        raise OSError('simulated replace failure')

    monkeypatch.setattr(cleanup_log_io.os, 'replace', fail)
    with pytest.raises(OSError):
        cleanup_log_io.append_entries(path, [{'action': 'new'}])
    assert json.loads(path.read_text()) == [{'action': 'existing'}]


def test_concurrent_history_appends_keep_every_record(tmp_path):
    path = tmp_path / 'log.json'
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda i: cleanup_log_io.append_entries(path, [{'index': i}]), range(20)))
    assert {e['index'] for e in cleanup_log_io.read_entries(path)} == set(range(20))


def test_deduplicated_files_are_logged_and_restorable(tmp_path):
    items = candidates(tmp_path, 2)
    entries, failed = main.move_duplicates(items, tmp_path / 'archive',
        {'log_file': str(tmp_path / 'log.json')}, return_failures=True)
    assert not failed
    assert len(entries) == 2
    assert all(e['reason'] == 'duplicate' for e in entries)
    assert len(cleanup_log_io.read_entries(tmp_path / 'log.json')) == 2


def test_legacy_destination_collision_is_not_verified(tmp_path):
    dest = tmp_path / 'archive.zip'
    dest.write_bytes(b'last payload')
    entries = [{'src': f'source-{i}.zip', 'dest': str(dest), 'size': dest.stat().st_size} for i in range(2)]
    result = proof.verify_entries(entries)
    assert result['total'] == 2
    assert result['verified'] == 0
    assert result['missing'] == 2


def test_restore_dry_run_creates_no_directories(tmp_path):
    archived = tmp_path / 'file.zip'
    archived.write_text('payload')
    original = tmp_path / 'absent' / 'file.zip'
    assert restore.restore_one(str(original), str(archived), apply=False)[0]
    assert not original.parent.exists()


def test_same_name_directory_batches_keep_every_payload_and_restore(tmp_path):
    import uninstaller
    folders = []
    for i in range(3):
        src = tmp_path / str(i) / 'ExampleApp'
        src.mkdir(parents=True)
        (src / 'settings.txt').write_text(f'configuration {i}')
        folders.append(str(src))
    entries = uninstaller.archive_leftovers(folders, tmp_path / 'archive', tmp_path / 'log.json')
    assert len({e['dest'] for e in entries}) == 3
    assert {Path(e['dest'], 'settings.txt').read_text() for e in entries} == {f'configuration {i}' for i in range(3)}
    for entry in entries:
        assert restore.restore_one(entry['src'], entry['dest'], apply=True)[0]
    assert all(Path(src, 'settings.txt').exists() for src in folders)


def test_directory_cannot_be_archived_inside_itself(tmp_path):
    src = tmp_path / 'source'
    src.mkdir()
    (src / 'data.txt').write_text('preserve')
    with pytest.raises(ValueError, match='inside'):
        file_transactions.move_directory(src, src / 'archive')
    assert (src / 'data.txt').read_text() == 'preserve'


def test_two_receipts_in_one_second_do_not_overwrite(tmp_path):
    import receipts
    when = datetime(2026, 11, 3, 12)
    first = receipts.write_receipt([{'src': 'first.zip', 'dest': 'archive/first.zip', 'size': 1}], receipt_dir=tmp_path, now=when)
    second = receipts.write_receipt([{'src': 'second.zip', 'dest': 'archive/second.zip', 'size': 2}], receipt_dir=tmp_path, now=when)
    assert first != second
    assert 'first.zip' in first.read_text(encoding='utf-8')
    assert 'second.zip' in second.read_text(encoding='utf-8')


def test_scan_overlapping_roots_does_not_duplicate_candidates(tmp_path):
    src = tmp_path / 'sub'
    src.mkdir()
    (src / 'old.zip').write_text('payload')
    import os
    os.utime(src / 'old.zip', (1, 1))
    found = main.scan_candidates({'paths': [str(src), str(tmp_path), str(src)], 'extensions_archive': ['.zip']})
    assert len(found) == 1


def test_nonempty_temp_files_are_candidates_in_both_scanners(tmp_path, monkeypatch):
    import os
    path = tmp_path / 'old.tmp'
    path.write_text('temporary data')
    os.utime(path, (1, 1))
    cfg = {'paths': [str(tmp_path)], 'age_days': {'temp': 3}}
    assert main.scan_candidates(cfg)[0]['reason'] == 'temp'
    monkeypatch.setattr(main, 'user_config_dir', lambda: tmp_path / 'profile')
    assert main.scan_candidates_fast(cfg)[0]['reason'] == 'temp'


def test_incremental_cleaner_keeps_unchanged_candidates_on_repeat_scans(tmp_path, monkeypatch):
    import os
    folder = tmp_path / 'scan'
    nested = folder / 'nested'
    nested.mkdir(parents=True)
    for directory in (folder, nested):
        path = directory / 'old.zip'
        path.write_text('payload')
        os.utime(path, (1, 1))
    monkeypatch.setattr(main, 'user_config_dir', lambda: tmp_path / 'profile')
    cfg = {'paths': [str(folder)], 'extensions_archive': ['.zip'],
           'performance': {'incremental': True, 'max_workers': 2}}
    first = main.scan_candidates_fast(cfg)
    second = main.scan_candidates_fast(cfg)
    assert len(first) == len(second) == 2
    assert {c['path'] for c in first} == {c['path'] for c in second}


def test_parallel_scan_excludes_nested_archive_and_preserves_limit_results(tmp_path, monkeypatch):
    import os
    folder = tmp_path / 'scan'
    archive = folder / 'archive'
    archive.mkdir(parents=True)
    for directory in (folder, archive):
        for i in range(10):
            path = directory / f'old-{i}.zip'
            path.write_text('payload')
            os.utime(path, (1, 1))
    monkeypatch.setattr(main, 'user_config_dir', lambda: tmp_path / 'profile')
    cfg = {'paths': [str(folder)], 'extensions_archive': ['.zip'],
           'archive_dir': str(archive), 'performance': {'incremental': False, 'max_workers': 2},
           'scan_bounds': {'max_files': 5}}
    progress = []
    results = main.scan_candidates_fast(cfg, on_progress=progress.append)
    assert len(results) == 5
    assert all(not Path(c['path']).is_relative_to(archive) for c in results)
    assert progress[-1]['limit_reached']


def test_parallel_stop_interrupts_discovery_and_keeps_processed_candidates(tmp_path, monkeypatch):
    import os
    import threading
    for i in range(200):
        path = tmp_path / f'old-{i}.zip'
        path.write_text('payload')
        os.utime(path, (1, 1))
    monkeypatch.setattr(main, 'user_config_dir', lambda: tmp_path / 'profile')
    event = threading.Event()
    progress = []
    def report(value):
        progress.append(value)
        if value.get('files_checked', 0) >= 50:
            event.set()
    result = main.scan_candidates_fast({'paths': [str(tmp_path)], 'extensions_archive': ['.zip'],
        'performance': {'incremental': False}}, cancel_check=event.is_set, on_progress=report)
    assert event.is_set()
    assert 0 < len(result) < 200
    assert progress[-1]['cancelled']

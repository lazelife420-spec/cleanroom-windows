"""Empirical Adversarial Challenge Suite for Milestone 1: Profile Migration.

Adversarially stress-tests foundry_monitor.profile against:
1. Deeply nested legacy directory trees (5+ levels deep).
2. Non-ASCII, unicode, and special characters in filenames.
3. Zero-byte files and large files (multi-megabyte logs).
4. Read-only legacy files (stat.S_IREAD / Windows permission handling).
5. Incomplete, partial, or malformed legacy files and consumer resilience.
6. Absolute non-destructive guarantee (100% identical hashes, mtimes, modes).
7. High-concurrency stress test (multi-threaded race conditions).
8. Boundary file counts (250+ files to stress receipt truncation logic).
9. Pre-existing read-only destination files (non-destructive merge safety).
10. Empty legacy directory edge case.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import stat
import time
from typing import Dict, Tuple

import pytest

from foundry_monitor import preferences, profile, session_journal


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def _snapshot_directory(directory: Path) -> Dict[str, Tuple[int, str, float, int]]:
    """Capture (size, sha256, mtime, mode) for all files in directory tree."""
    snapshot: Dict[str, Tuple[int, str, float, int]] = {}
    if not directory.exists():
        return snapshot
    for root, _, files in os.walk(directory):
        root_path = Path(root)
        for f in files:
            p = root_path / f
            rel = str(p.relative_to(directory)).replace('\\', '/')
            st = p.stat()
            snapshot[rel] = (st.st_size, _hash_file(p), st.st_mtime, st.st_mode)
    return snapshot


@pytest.fixture(autouse=True)
def reset_module_state(monkeypatch):
    """Ensure every challenge begins with clean in-memory state."""
    monkeypatch.setattr(profile, '_migrated', False, raising=False)


# ==============================================================================
# Challenge 1: Deeply Nested Legacy Directory Trees (5+ Levels Deep)
# ==============================================================================

def test_challenge_deeply_nested_trees(tmp_path, monkeypatch):
    """Verify deep directory hierarchies (up to 8 levels) are replicated accurately."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    # Create deep structures: level 1 to 8
    nested_paths = [
        'level1/a.txt',
        'level1/level2/b.txt',
        'level1/level2/level3/c.json',
        'level1/level2/level3/level4/d.jsonl',
        'level1/level2/level3/level4/level5/e.dmp',
        'level1/level2/level3/level4/level5/level6/f.bin',
        'level1/level2/level3/level4/level5/level6/level7/g.log',
        'level1/level2/level3/level4/level5/level6/level7/level8/deepest.txt',
        'sibling_branch/sub1/sub2/sub3/sub4/sub5/sibling.dat',
    ]

    for rel_path in nested_paths:
        target = legacy / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f'content for {rel_path}', encoding='utf-8')

    baseline = _snapshot_directory(legacy)
    assert len(baseline) == len(nested_paths)

    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt is not None and receipt.exists()

    modern = tmp_path / 'ShadowState'
    modern_snapshot = _snapshot_directory(modern)
    # Exclude migration_receipt.txt from comparison
    assert 'migration_receipt.txt' in modern_snapshot
    del modern_snapshot['migration_receipt.txt']

    # All files must match exactly in relative paths, size, and SHA-256
    assert len(modern_snapshot) == len(baseline)
    for rel, (b_size, b_hash, b_mtime, _) in baseline.items():
        assert rel in modern_snapshot, f"Missing nested path in destination: {rel}"
        m_size, m_hash, m_mtime, _ = modern_snapshot[rel]
        assert m_size == b_size
        assert m_hash == b_hash
        assert abs(m_mtime - b_mtime) < 0.05


# ==============================================================================
# Challenge 2: Non-ASCII, Unicode, and Special Characters in Filenames
# ==============================================================================

def test_challenge_non_ascii_unicode_special_chars(tmp_path, monkeypatch):
    """Verify filenames with CJK, emojis, accents, and special symbols migrate cleanly."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    special_files = {
        '日本語_設定.json': '{"language": "japanese"}',
        '中文_监控_日志.jsonl': '{"event": "chinese_log"}\n',
        '한국어_데이터.txt': '한국어 내용',
        '🚀_rocket_telemetry_⚡.json': '{"status": "boost"}',
        'café_déjà_vu_über_groß.json': '{"locale": "intl"}',
        'space and - & .json': '{"spaced": true}',
        'symbols_#$@()[]{}^~+!=.jsonl': '{"symbols": true}\n',
        'nested_unicode/русский/документ.txt': 'русский текст',
    }

    for filename, content in special_files.items():
        p = legacy / filename
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding='utf-8')

    baseline = _snapshot_directory(legacy)

    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()

    # Verify receipt is clean UTF-8 and contains the unicode filenames
    receipt_text = receipt.read_text(encoding='utf-8')
    assert '日本語_設定.json' in receipt_text
    assert '中文_监控_日志.jsonl' in receipt_text
    assert '🚀_rocket_telemetry_⚡.json' in receipt_text
    assert 'space and - & .json' in receipt_text

    modern = tmp_path / 'ShadowState'
    for filename in special_files:
        normalized_rel = filename.replace('\\', '/')
        dest_file = modern / filename
        assert dest_file.exists(), f"Unicode file missing: {filename}"
        assert _hash_file(dest_file) == baseline[normalized_rel][1]


# ==============================================================================
# Challenge 3: Zero-Byte Files and Large Multi-Megabyte Files
# ==============================================================================

def test_challenge_zero_byte_and_large_files(tmp_path, monkeypatch):
    """Verify zero-byte files and large (10+ MB) files migrate correctly."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    # Zero-byte files
    (legacy / 'empty_marker.txt').write_bytes(b'')
    (legacy / 'empty_actions.jsonl').write_bytes(b'')

    # Large 10 MiB action log with repeating pattern
    large_size = 10 * 1024 * 1024  # 10 MiB
    pattern = b'{"event":"heartbeat","timestamp":1700000000,"seq":12345,"status":"healthy"}\n'
    repeats = large_size // len(pattern)
    large_data = pattern * repeats + pattern[:(large_size % len(pattern))]
    assert len(large_data) == large_size

    large_file = legacy / 'large_actions.jsonl'
    large_file.write_bytes(large_data)

    expected_empty_hash = hashlib.sha256(b'').hexdigest()
    expected_large_hash = hashlib.sha256(large_data).hexdigest()

    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()

    receipt_text = receipt.read_text(encoding='utf-8')
    assert 'Files copied:  3' in receipt_text
    assert '10.0MB' in receipt_text or '10MB' in receipt_text

    modern = tmp_path / 'ShadowState'

    # Check zero-byte files
    assert (modern / 'empty_marker.txt').exists()
    assert (modern / 'empty_marker.txt').stat().st_size == 0
    assert _hash_file(modern / 'empty_marker.txt') == expected_empty_hash

    assert (modern / 'empty_actions.jsonl').exists()
    assert (modern / 'empty_actions.jsonl').stat().st_size == 0
    assert _hash_file(modern / 'empty_actions.jsonl') == expected_empty_hash

    # Check large file
    assert (modern / 'large_actions.jsonl').exists()
    assert (modern / 'large_actions.jsonl').stat().st_size == large_size
    assert _hash_file(modern / 'large_actions.jsonl') == expected_large_hash


# ==============================================================================
# Challenge 4: Read-Only Legacy Files (stat.S_IREAD / Windows ACLs)
# ==============================================================================

def test_challenge_read_only_legacy_files(tmp_path, monkeypatch):
    """Verify files with read-only attributes migrate without permission errors."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    ro_file1 = legacy / 'readonly_prefs.json'
    ro_file1.write_text('{"read_only": true}', encoding='utf-8')

    ro_dir = legacy / 'readonly_dir'
    ro_dir.mkdir()
    ro_file2 = ro_dir / 'readonly_log.txt'
    ro_file2.write_text('read only log content', encoding='utf-8')

    # Apply read-only mode
    os.chmod(ro_file1, stat.S_IREAD)
    os.chmod(ro_file2, stat.S_IREAD)

    baseline = _snapshot_directory(legacy)

    try:
        migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
        assert migrated is True
        assert receipt.exists()

        modern = tmp_path / 'ShadowState'
        assert (modern / 'readonly_prefs.json').exists()
        assert (modern / 'readonly_dir' / 'readonly_log.txt').exists()

        assert _hash_file(modern / 'readonly_prefs.json') == baseline['readonly_prefs.json'][1]
        assert _hash_file(modern / 'readonly_dir' / 'readonly_log.txt') == baseline['readonly_dir/readonly_log.txt'][1]

        # Verify legacy files remained read-only and were not stripped of permissions
        assert not (ro_file1.stat().st_mode & stat.S_IWRITE)
        assert not (ro_file2.stat().st_mode & stat.S_IWRITE)
    finally:
        # Restore write permissions so cleanup teardown does not fail
        os.chmod(ro_file1, stat.S_IWRITE | stat.S_IREAD)
        os.chmod(ro_file2, stat.S_IWRITE | stat.S_IREAD)
        if (tmp_path / 'ShadowState' / 'readonly_prefs.json').exists():
            os.chmod(tmp_path / 'ShadowState' / 'readonly_prefs.json', stat.S_IWRITE | stat.S_IREAD)
        if (tmp_path / 'ShadowState' / 'readonly_dir' / 'readonly_log.txt').exists():
            os.chmod(tmp_path / 'ShadowState' / 'readonly_dir' / 'readonly_log.txt', stat.S_IWRITE | stat.S_IREAD)


# ==============================================================================
# Challenge 5: Incomplete, Partial, or Malformed Legacy Files
# ==============================================================================

def test_challenge_incomplete_partial_malformed_legacy_files(tmp_path, monkeypatch):
    """Verify corrupted/malformed files migrate as raw bytes and consumers handle them gracefully."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    # Truncated JSON
    (legacy / 'preferences.json').write_text('{"schema": 1, "history_seconds": 300, "tr', encoding='utf-8')

    # Mixed valid and malformed JSONL
    (legacy / 'actions.jsonl').write_text(
        '{"event": "start", "pid": 10}\n'
        'CORRUPTED_LINE_NOT_JSON\n'
        '{"event": "stop", "pid": 10}\n'
        '{"truncated": "no closing brace\n',
        encoding='utf-8',
    )

    # Session journal with incomplete records and binary garbage
    (legacy / 'session-events.jsonl').write_text(
        '{"kind": "lifecycle", "event": "start", "session_id": 1}\n'
        'CORRUPTED_LINE_NOT_JSON\n'
        '{"kind": "notification", "event": "lock", "session_id": 1}\n',
        encoding='utf-8',
    )
    (legacy / 'corrupted-binary.dmp').write_bytes(
        b'\xff\xfe\x00\x00_INVALID_UTF8_BINARY_GARBAGE\x80\x81\x82'
    )

    baseline = _snapshot_directory(legacy)

    # ensure_migrated must succeed without attempting invalid decodings
    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()

    modern = tmp_path / 'ShadowState'
    for rel, (_, b_hash, _, _) in baseline.items():
        assert (modern / rel).exists()
        assert _hash_file(modern / rel) == b_hash

    # Verify consumer resilience on migrated malformed preferences:
    # Must fallback to default preferences with non-empty error message, not crash.
    loaded_prefs, err = preferences.load_preferences()
    assert err != ''
    assert 'Preferences could not be loaded' in err
    assert loaded_prefs['schema'] == 1
    assert loaded_prefs['history_seconds'] == 120  # default fallback

    # Verify consumer resilience on migrated malformed session journal:
    # Must skip invalid rows with warning, recovering the 2 valid records, not crash.
    rows, warnings = session_journal.read_journal(modern / 'session-events.jsonl')
    assert len(rows) == 2
    assert any('Incomplete' in w for w in warnings)

    # Verify consumer resilience on completely unreadable/binary file passed to read_journal:
    # Must return empty rows and error warning, not crash with unhandled exception.
    bad_rows, bad_warnings = session_journal.read_journal(modern / 'corrupted-binary.dmp')
    assert bad_rows == []
    assert any('could not be read' in w for w in bad_warnings)


# ==============================================================================
# Challenge 6: Absolute Non-Destructive Guarantee (100% Intact Legacy)
# ==============================================================================

def test_challenge_legacy_files_100_percent_intact(tmp_path, monkeypatch):
    """Exhaustive check that legacy directory is bit-for-bit and metadata-identical after migration."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    # Create realistic legacy profile state
    (legacy / 'preferences.json').write_text(json.dumps({'schema': 1, 'tray_enabled': True}), encoding='utf-8')
    (legacy / 'actions.jsonl').write_text('{"event": "action_1"}\n{"event": "action_2"}\n', encoding='utf-8')
    (legacy / 'session-events.jsonl').write_text('{"event": "session_1"}\n', encoding='utf-8')

    extra_dir = legacy / 'cache' / 'reports'
    extra_dir.mkdir(parents=True)
    (extra_dir / 'report_20261114.csv').write_text('pid,name,cpu\n1,test,0.5\n', encoding='utf-8')

    # Capture exhaustive pre-migration baseline
    pre_snapshot = _snapshot_directory(legacy)
    assert len(pre_snapshot) == 4

    # Run migration
    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()

    # Capture post-migration snapshot of legacy
    post_snapshot = _snapshot_directory(legacy)

    # Bit-for-bit, mtime-for-mtime, mode-for-mode comparison
    assert len(post_snapshot) == len(pre_snapshot), "Legacy file count changed!"
    for rel, (pre_size, pre_hash, pre_mtime, pre_mode) in pre_snapshot.items():
        assert rel in post_snapshot, f"Legacy file disappeared: {rel}"
        post_size, post_hash, post_mtime, post_mode = post_snapshot[rel]

        assert post_size == pre_size, f"Size altered on {rel}: {pre_size} != {post_size}"
        assert post_hash == pre_hash, f"Hash altered on {rel}: {pre_hash} != {post_hash}"
        assert post_mtime == pre_mtime, f"mtime altered on {rel}: {pre_mtime} != {post_mtime}"
        assert post_mode == pre_mode, f"mode altered on {rel}: {pre_mode} != {post_mode}"


# ==============================================================================
# Challenge 7: High-Concurrency Stress Test
# ==============================================================================

def test_challenge_concurrency_stress(tmp_path, monkeypatch):
    """Stress-test concurrent migrations across 10 simultaneous threads."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    for i in range(20):
        (legacy / f'file_{i}.txt').write_text(f'data_{i}', encoding='utf-8')

    results = []

    def run_migration(worker_id: int):
        # Force disk check in each thread
        return profile.ensure_migrated(base_dir=tmp_path)

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(run_migration, i) for i in range(10)]
        results = [f.result() for f in futures]

    # Exactly one thread performed migration, others fast-pathed or waited
    migrated_flags = [r[0] for r in results]
    receipts = [r[1] for r in results]

    assert True in migrated_flags  # At least one migrated
    assert all(r is not None and r.exists() for r in receipts)

    # Destination files must all exist and match
    modern = tmp_path / 'ShadowState'
    for i in range(20):
        assert (modern / f'file_{i}.txt').exists()
        assert (modern / f'file_{i}.txt').read_text(encoding='utf-8') == f'data_{i}'

    # Lock file must not leave any locked state
    lock_file = tmp_path / '.shadow-state-migration.lock'
    if lock_file.exists():
        # Confirm we can acquire it without waiting
        from filelock import FileLock
        with FileLock(str(lock_file), timeout=0.1):
            pass


# ==============================================================================
# Challenge 8: Boundary File Counts (250+ Files / Receipt Truncation)
# ==============================================================================

def test_challenge_large_file_count_receipt_truncation(tmp_path, monkeypatch):
    """Verify that >200 files triggers receipt summary lines without overflow/crash."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    total_files = 250
    for i in range(total_files):
        subdir = legacy / f'dir_{i % 10}'
        subdir.mkdir(exist_ok=True)
        (subdir / f'record_{i:04d}.json').write_text(f'{{"id": {i}}}', encoding='utf-8')

    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()

    receipt_text = receipt.read_text(encoding='utf-8')
    assert f'Files copied:  {total_files}' in receipt_text
    assert '… and 50 more files' in receipt_text

    # Verify all 250 files migrated
    modern = tmp_path / 'ShadowState'
    for i in range(total_files):
        f = modern / f'dir_{i % 10}' / f'record_{i:04d}.json'
        assert f.exists()


# ==============================================================================
# Challenge 9: Pre-Existing Destination With Read-Only Files
# ==============================================================================

def test_challenge_preexisting_destination_with_read_only(tmp_path, monkeypatch):
    """Verify non-destructive merge when destination contains a pre-existing read-only file."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    modern = tmp_path / 'ShadowState'
    modern.mkdir()

    # Pre-existing read-only file in destination
    modern_ro = modern / 'preferences.json'
    modern_ro.write_text('{"modern": true}', encoding='utf-8')
    os.chmod(modern_ro, stat.S_IREAD)

    # Legacy has different preferences.json and a new actions.jsonl
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    (legacy / 'preferences.json').write_text('{"legacy": true}', encoding='utf-8')
    (legacy / 'actions.jsonl').write_text('{"action": 1}\n', encoding='utf-8')

    try:
        migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
        assert migrated is True
        assert receipt.exists()

        # Modern read-only file must NOT be overwritten or cause a crash
        assert modern_ro.read_text(encoding='utf-8') == '{"modern": true}'

        # Missing actions.jsonl was copied
        assert (modern / 'actions.jsonl').exists()
        assert (modern / 'actions.jsonl').read_text(encoding='utf-8') == '{"action": 1}\n'

        receipt_text = receipt.read_text(encoding='utf-8')
        assert 'Files copied:  1' in receipt_text
    finally:
        os.chmod(modern_ro, stat.S_IWRITE | stat.S_IREAD)


# ==============================================================================
# Challenge 10: Empty Legacy Directory Edge Case
# ==============================================================================

def test_challenge_empty_legacy_directory(tmp_path, monkeypatch):
    """Verify clean behavior when legacy directory exists but has 0 files."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()

    receipt_text = receipt.read_text(encoding='utf-8')
    assert 'Files copied:  0' in receipt_text
    assert 'Total bytes:   0.0B' in receipt_text

    modern = tmp_path / 'ShadowState'
    assert modern.is_dir()


# ==============================================================================
# Challenge 11: Exclusive File Lock Mid-Migration & Retry Resilience
# ==============================================================================

def test_challenge_exclusive_file_lock_recovery(tmp_path, monkeypatch):
    """Verify that exclusive lock raises cleanly, leaves no .tmp files, and recovers on unlock."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    (legacy / 'file1.txt').write_text('content 1', encoding='utf-8')
    locked_file = legacy / 'locked.txt'
    locked_file.write_text('locked content', encoding='utf-8')
    (legacy / 'file3.txt').write_text('content 3', encoding='utf-8')

    # Open with exclusive access (no sharing) on Windows
    import msvcrt
    with open(locked_file, 'r+b') as locked_stream:
        # Lock entire file exclusively
        msvcrt.locking(locked_stream.fileno(), msvcrt.LK_NBLCK, os.path.getsize(locked_file))

        # Migration should encounter locking failure on locked_file
        with pytest.raises(OSError):
            profile.ensure_migrated(base_dir=tmp_path)

        # Confirm no .tmp files were leaked in destination
        modern = tmp_path / 'ShadowState'
        assert list(modern.glob('*.tmp')) == []
        assert not (modern / 'migration_receipt.txt').exists()

        # Unlock the stream
        locked_stream.seek(0)
        msvcrt.locking(locked_stream.fileno(), msvcrt.LK_UNLCK, os.path.getsize(locked_file))

    # Reset internal module state and retry migration
    monkeypatch.setattr(profile, '_migrated', False, raising=False)
    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()

    # All files now exist in modern profile
    assert (modern / 'file1.txt').read_text(encoding='utf-8') == 'content 1'
    assert (modern / 'locked.txt').read_text(encoding='utf-8') == 'locked content'
    assert (modern / 'file3.txt').read_text(encoding='utf-8') == 'content 3'


# ==============================================================================
# Challenge 12: Hidden Legacy Files
# ==============================================================================

def test_challenge_hidden_legacy_files(tmp_path, monkeypatch):
    """Verify hidden files in legacy profile migrate properly with data intact."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()

    hidden_file = legacy / '.hidden_config.json'
    hidden_file.write_text('{"hidden": true}', encoding='utf-8')

    # On Windows, set hidden attribute
    import ctypes
    FILE_ATTRIBUTE_HIDDEN = 0x02
    ctypes.windll.kernel32.SetFileAttributesW(str(hidden_file), FILE_ATTRIBUTE_HIDDEN)

    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()

    modern = tmp_path / 'ShadowState'
    dest_hidden = modern / '.hidden_config.json'
    assert dest_hidden.exists()
    assert dest_hidden.read_text(encoding='utf-8') == '{"hidden": true}'
    assert _hash_file(dest_hidden) == _hash_file(hidden_file)


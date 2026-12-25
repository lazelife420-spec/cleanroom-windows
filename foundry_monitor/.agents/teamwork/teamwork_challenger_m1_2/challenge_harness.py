"""Empirical Challenger 2 Concurrency & Stress Harness for foundry_monitor.profile.

Tests multithreaded races, multiprocess races, mid-migration interruption,
stale lock recovery, and concurrent non-destructive merge.
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Dict, List, Tuple

# Ensure workspace is on sys.path
WORKSPACE = Path(__file__).resolve().parents[3]
if str(WORKSPACE) not in sys.path:
    sys.path.insert(0, str(WORKSPACE))

from foundry_monitor import profile
from filelock import FileLock, Timeout


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


# ==============================================================================
# Challenge 1: Multithreaded Race (20 concurrent threads)
# ==============================================================================

def test_multithreaded_race_20_threads_ensure_migrated():
    print("[CHALLENGE 1A] Starting 20-thread race all calling ensure_migrated()...")
    with tempfile.TemporaryDirectory(prefix='ss-chal-mthread-em-') as tmp_dir:
        base = Path(tmp_dir)
        legacy = base / 'FoundryMonitor'
        legacy.mkdir()

        (legacy / 'preferences.json').write_text(json.dumps({'schema': 1, 'setting': 'legacy_val', 'threads': 20}), encoding='utf-8')
        (legacy / 'actions.jsonl').write_text('{"action": "test"}\n' * 100, encoding='utf-8')
        (legacy / 'session-events.jsonl').write_text('{"event": "start"}\n' * 50, encoding='utf-8')
        dump_dir = legacy / 'dumps'
        dump_dir.mkdir()
        (dump_dir / 'minidump.dmp').write_bytes(os.urandom(128 * 1024))
        deep_dir = legacy / 'sub' / 'deep'
        deep_dir.mkdir(parents=True)
        (deep_dir / 'nested.bin').write_bytes(os.urandom(64 * 1024))

        expected_hashes = {
            p.relative_to(legacy): compute_sha256(p)
            for p in legacy.rglob('*') if p.is_file()
        }

        num_threads = 20
        barrier = threading.Barrier(num_threads)
        results = [None] * num_threads
        exceptions = [None] * num_threads

        def worker(thread_idx: int):
            try:
                barrier.wait(timeout=10)
                res = profile.ensure_migrated(base_dir=base)
                results[thread_idx] = res
            except Exception as ex:
                exceptions[thread_idx] = ex

        threads = [
            threading.Thread(target=worker, args=(i,), name=f"ChalThread-EM-{i}")
            for i in range(num_threads)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        # 1. Zero exceptions
        for idx, ex in enumerate(exceptions):
            assert ex is None, f"Thread {idx} raised exception: {ex}"

        # 2. Check ensure_migrated outcomes: exactly 1 True, 19 False
        migrated_true_count = sum(1 for r in results if r[0] is True)
        migrated_false_count = sum(1 for r in results if r[0] is False)
        receipt_paths = {r[1] for r in results}

        print(f"    ensure_migrated: migrated=True: {migrated_true_count}, migrated=False: {migrated_false_count}")
        assert migrated_true_count == 1, f"Expected exactly 1 thread migrated=True, got {migrated_true_count}"
        assert migrated_false_count == num_threads - 1

        dest = base / 'ShadowState'
        receipt_file = dest / 'migration_receipt.txt'
        assert receipt_file.exists()
        assert len(receipt_paths) == 1
        assert list(receipt_paths)[0] == receipt_file

        # Zero corrupted files, all SHA-256 match
        for rel, expected_digest in expected_hashes.items():
            migrated_file = dest / rel
            assert migrated_file.exists(), f"File {rel} missing in destination"
            assert compute_sha256(migrated_file) == expected_digest

        # Zero temporary files
        assert list(dest.rglob('*.tmp')) == []
        print("    [PASS] Challenge 1A: 20-thread ensure_migrated race passed.")


def test_multithreaded_race_20_threads_mixed():
    print("[CHALLENGE 1B] Starting 20-thread mixed race (ensure_migrated + profile_dir)...")
    with tempfile.TemporaryDirectory(prefix='ss-chal-mthread-mixed-') as tmp_dir:
        base = Path(tmp_dir)
        legacy = base / 'FoundryMonitor'
        legacy.mkdir()

        (legacy / 'preferences.json').write_text(json.dumps({'schema': 1, 'setting': 'legacy_val', 'threads': 20}), encoding='utf-8')
        (legacy / 'actions.jsonl').write_text('{"action": "test"}\n' * 50, encoding='utf-8')
        (legacy / 'session-events.jsonl').write_text('{"event": "start"}\n' * 25, encoding='utf-8')

        expected_hashes = {
            p.relative_to(legacy): compute_sha256(p)
            for p in legacy.rglob('*') if p.is_file()
        }

        num_threads = 20
        barrier = threading.Barrier(num_threads)
        results = [None] * num_threads
        exceptions = [None] * num_threads

        def worker(thread_idx: int):
            try:
                barrier.wait(timeout=10)
                # Thread alternately calls ensure_migrated and profile_dir
                pdir = profile.profile_dir(base_dir=base)
                migrated, receipt = profile.ensure_migrated(base_dir=base)
                results[thread_idx] = (pdir, migrated, receipt)
            except Exception as ex:
                exceptions[thread_idx] = ex

        threads = [
            threading.Thread(target=worker, args=(i,), name=f"ChalThread-Mix-{i}")
            for i in range(num_threads)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        # 1. Zero exceptions
        for idx, ex in enumerate(exceptions):
            assert ex is None, f"Thread {idx} raised exception: {ex}"

        dest = base / 'ShadowState'
        receipt_file = dest / 'migration_receipt.txt'
        assert receipt_file.exists()

        # All threads received the exact same profile directory
        for idx, (pdir, migrated, receipt) in enumerate(results):
            assert pdir == dest, f"Thread {idx} received mismatching profile dir: {pdir}"
            assert receipt == receipt_file

        # Zero corrupted files
        for rel, expected_digest in expected_hashes.items():
            migrated_file = dest / rel
            assert migrated_file.exists()
            assert compute_sha256(migrated_file) == expected_digest

        assert list(dest.rglob('*.tmp')) == []
        print("    [PASS] Challenge 1B: 20-thread mixed race passed.")


def test_multithreaded_race_50_threads_stress():
    print("[CHALLENGE 1C] Starting 50-thread high-contention stress race...")
    with tempfile.TemporaryDirectory(prefix='ss-chal-mthread50-') as tmp_dir:
        base = Path(tmp_dir)
        legacy = base / 'FoundryMonitor'
        legacy.mkdir()

        (legacy / 'preferences.json').write_text(json.dumps({'schema': 1, 'setting': 'stress_val'}), encoding='utf-8')
        (legacy / 'actions.jsonl').write_text('{"action": "stress"}\n' * 200, encoding='utf-8')
        (legacy / 'session-events.jsonl').write_text('{"event": "stress"}\n' * 100, encoding='utf-8')

        expected_hashes = {
            p.relative_to(legacy): compute_sha256(p)
            for p in legacy.rglob('*') if p.is_file()
        }

        num_threads = 50
        barrier = threading.Barrier(num_threads)
        results = [None] * num_threads
        exceptions = [None] * num_threads

        def worker(thread_idx: int):
            try:
                barrier.wait(timeout=10)
                # Random micro jitter to introduce thread scheduling noise
                time.sleep((thread_idx % 7) * 0.001)
                res = profile.ensure_migrated(base_dir=base)
                pdir = profile.profile_dir(base_dir=base)
                results[thread_idx] = (res, pdir)
            except Exception as ex:
                exceptions[thread_idx] = ex

        threads = [
            threading.Thread(target=worker, args=(i,), name=f"ChalThread-50-{i}")
            for i in range(num_threads)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=20)

        for idx, ex in enumerate(exceptions):
            assert ex is None, f"Thread {idx} raised exception: {ex}"

        dest = base / 'ShadowState'
        receipt_file = dest / 'migration_receipt.txt'
        assert receipt_file.exists()

        migrated_true_count = sum(1 for r in results if r[0][0] is True)
        migrated_false_count = sum(1 for r in results if r[0][0] is False)
        print(f"    50 threads: migrated=True: {migrated_true_count}, migrated=False: {migrated_false_count}")
        assert migrated_true_count == 1, f"Expected exactly 1 thread to report True, got {migrated_true_count}"
        assert migrated_false_count == 49

        for r, pdir in results:
            assert pdir == dest

        for rel, expected_digest in expected_hashes.items():
            assert compute_sha256(dest / rel) == expected_digest

        assert list(dest.rglob('*.tmp')) == []
        print("    [PASS] Challenge 1C: 50-thread high-contention stress race passed.")


# ==============================================================================
# Challenge 2: Multiprocess Race (Concurrent Subprocesses)
# ==============================================================================

def _subproc_worker(base_str: str, worker_id: int, return_dict: dict):
    try:
        base = Path(base_str)
        # Random micro-jitter to maximize interleaving of subprocess startup
        time.sleep((worker_id % 5) * 0.005)
        from foundry_monitor import profile as p_mod
        migrated, receipt = p_mod.ensure_migrated(base_dir=base)
        return_dict[worker_id] = {
            'success': True,
            'migrated': migrated,
            'receipt': str(receipt) if receipt else None,
            'error': None,
        }
    except Exception as e:
        import traceback
        return_dict[worker_id] = {
            'success': False,
            'migrated': None,
            'receipt': None,
            'error': f"{type(e).__name__}: {e}\n{traceback.format_exc()}",
        }


def test_multiprocess_race_20_subprocesses():
    print("[CHALLENGE 2] Starting multiprocess concurrency race (20 processes)...")
    with tempfile.TemporaryDirectory(prefix='ss-chal-mproc20-') as tmp_dir:
        base = Path(tmp_dir)
        legacy = base / 'FoundryMonitor'
        legacy.mkdir()

        (legacy / 'preferences.json').write_text('{"mode": "multiprocess_test"}', encoding='utf-8')
        (legacy / 'actions.jsonl').write_text('{"pid": 1234, "action": "spawn"}\n', encoding='utf-8')
        (legacy / 'data.bin').write_bytes(os.urandom(256 * 1024))

        expected_hashes = {
            p.relative_to(legacy): compute_sha256(p)
            for p in legacy.rglob('*') if p.is_file()
        }

        num_procs = 20
        manager = mp.Manager()
        return_dict = manager.dict()

        procs = []
        for i in range(num_procs):
            p = mp.Process(target=_subproc_worker, args=(str(base), i, return_dict))
            procs.append(p)

        # Start all processes simultaneously
        for p in procs:
            p.start()

        for p in procs:
            p.join(timeout=25)
            assert not p.is_alive(), f"Subprocess {p.pid} hung!"

        # Evaluate outcomes
        migrated_true = 0
        migrated_false = 0
        for i in range(num_procs):
            res = return_dict.get(i)
            assert res is not None, f"Worker {i} produced no output"
            assert res['success'] is True, f"Worker {i} failed: {res['error']}"
            if res['migrated']:
                migrated_true += 1
            else:
                migrated_false += 1
            assert res['receipt'] == str(base / 'ShadowState' / 'migration_receipt.txt')

        print(f"    Subprocess results: migrated=True: {migrated_true}, migrated=False: {migrated_false}")
        assert migrated_true == 1, f"Expected exactly 1 process with migrated=True, got {migrated_true}"
        assert migrated_false == num_procs - 1

        dest = base / 'ShadowState'
        for rel, expected_digest in expected_hashes.items():
            migrated_file = dest / rel
            assert migrated_file.exists()
            assert compute_sha256(migrated_file) == expected_digest

        temp_files = list(dest.rglob('*.tmp'))
        assert temp_files == []

        print("    [PASS] Challenge 2: Multiprocess race (20 processes) passed cleanly.")


# ==============================================================================
# Challenge 3: Mid-Migration Interruption and Stale Lock Recovery
# ==============================================================================

def test_stale_lock_recovery():
    print("[CHALLENGE 3A] Testing pre-existing stale lock file on disk...")
    with tempfile.TemporaryDirectory(prefix='ss-chal-stale-lock-') as tmp_dir:
        base = Path(tmp_dir)
        legacy = base / 'FoundryMonitor'
        legacy.mkdir()
        (legacy / 'data.txt').write_text('hello world', encoding='utf-8')

        # Simulate a stale lock file left behind by a killed process
        lock_file = base / '.shadow-state-migration.lock'
        lock_file.write_text('stale-pid-99999\n', encoding='utf-8')

        # Calling ensure_migrated should acquire lock cleanly despite pre-existing file
        migrated, receipt = profile.ensure_migrated(base_dir=base)
        assert migrated is True
        assert receipt.exists()
        assert (base / 'ShadowState' / 'data.txt').read_text(encoding='utf-8') == 'hello world'
        print("    [PASS] Challenge 3A: Pre-existing lock file did not prevent migration.")


def _abrupt_kill_worker(base_str: str):
    """Worker that gets killed abruptly during file copy while holding the lock."""
    import os
    from pathlib import Path
    import shutil
    base = Path(base_str)
    from foundry_monitor import profile as p_mod

    real_copy = shutil.copyfile
    def suicide_copy(src, dst, **kwargs):
        real_copy(src, dst, **kwargs)
        # Suicide exit immediately after 1st file copy while lock is held!
        os._exit(42)

    shutil.copyfile = suicide_copy
    p_mod.ensure_migrated(base_dir=base)


def test_abrupt_process_kill_and_subsequent_recovery():
    print("[CHALLENGE 3B] Testing abrupt process kill (os._exit) mid-copy and subsequent recovery...")
    with tempfile.TemporaryDirectory(prefix='ss-chal-abrupt-') as tmp_dir:
        base = Path(tmp_dir)
        legacy = base / 'FoundryMonitor'
        legacy.mkdir()
        (legacy / 'file1.txt').write_text('content-1', encoding='utf-8')
        (legacy / 'file2.txt').write_text('content-2', encoding='utf-8')
        (legacy / 'file3.txt').write_text('content-3', encoding='utf-8')

        # Spawn child process that will abruptly die mid-migration
        p = mp.Process(target=_abrupt_kill_worker, args=(str(base),))
        p.start()
        p.join(timeout=10)
        assert p.exitcode == 42, f"Expected process exitcode 42, got {p.exitcode}"

        # Now verify that a subsequent process/call recovers immediately
        dest = base / 'ShadowState'
        assert not (dest / 'migration_receipt.txt').exists(), "Receipt should NOT exist after aborted run"

        # Subsequent migration call
        migrated, receipt = profile.ensure_migrated(base_dir=base)
        assert migrated is True, "Second migration attempt should succeed"
        assert receipt.exists()

        # All files must be present and correct
        assert (dest / 'file1.txt').read_text(encoding='utf-8') == 'content-1'
        assert (dest / 'file2.txt').read_text(encoding='utf-8') == 'content-2'
        assert (dest / 'file3.txt').read_text(encoding='utf-8') == 'content-3'

        # Check if stray temp files remain
        remaining_tmp = list(dest.glob('*.tmp'))
        print(f"    Orphan temp files remaining after kill: {remaining_tmp}")
        # Note: We observe whether orphan staging files are swept or left behind.

        print("    [PASS] Challenge 3B: Abrupt kill mid-copy recovered seamlessly on next attempt.")


# ==============================================================================
# Challenge 4: Concurrent Non-Destructive Merge
# ==============================================================================

def test_concurrent_non_destructive_merge():
    print("[CHALLENGE 4] Testing concurrent non-destructive merge (20 threads)...")
    with tempfile.TemporaryDirectory(prefix='ss-chal-merge-') as tmp_dir:
        base = Path(tmp_dir)
        modern = base / 'ShadowState'
        modern.mkdir(parents=True)

        # Pre-seed modern destination with customized preferences and modern-only file
        modern_prefs = {'schema': 1, 'theme': 'dark', 'history_seconds': 9999}
        modern_prefs_file = modern / 'preferences.json'
        modern_prefs_file.write_text(json.dumps(modern_prefs), encoding='utf-8')
        modern_prefs_hash = compute_sha256(modern_prefs_file)
        modern_prefs_mtime = modern_prefs_file.stat().st_mtime

        modern_only = modern / 'modern_report.txt'
        modern_only.write_text('Modern only report', encoding='utf-8')
        modern_only_hash = compute_sha256(modern_only)

        # Seed legacy directory with older preferences and additional files to merge
        legacy = base / 'FoundryMonitor'
        legacy.mkdir()
        legacy_prefs = {'schema': 1, 'theme': 'light', 'history_seconds': 60}
        (legacy / 'preferences.json').write_text(json.dumps(legacy_prefs), encoding='utf-8')
        (legacy / 'actions.jsonl').write_text('{"legacy_action": 1}\n', encoding='utf-8')
        (legacy / 'session-events.jsonl').write_text('{"legacy_session": 1}\n', encoding='utf-8')

        # 20 concurrent threads calling ensure_migrated simultaneously
        num_threads = 20
        barrier = threading.Barrier(num_threads)
        results = [None] * num_threads
        exceptions = [None] * num_threads

        def worker(thread_idx: int):
            try:
                barrier.wait(timeout=10)
                res = profile.ensure_migrated(base_dir=base)
                results[thread_idx] = res
            except Exception as e:
                exceptions[thread_idx] = e

        threads = [
            threading.Thread(target=worker, args=(i,))
            for i in range(num_threads)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        for idx, ex in enumerate(exceptions):
            assert ex is None, f"Thread {idx} raised exception: {ex}"

        # Invariant 1: Pre-existing modern preferences were NOT overwritten
        assert modern_prefs_file.exists()
        assert compute_sha256(modern_prefs_file) == modern_prefs_hash
        assert modern_prefs_file.stat().st_mtime == modern_prefs_mtime
        loaded_prefs = json.loads(modern_prefs_file.read_text(encoding='utf-8'))
        assert loaded_prefs['history_seconds'] == 9999
        assert loaded_prefs['theme'] == 'dark'

        # Invariant 2: Pre-existing modern only file preserved
        assert modern_only.exists()
        assert compute_sha256(modern_only) == modern_only_hash

        # Invariant 3: Missing legacy files merged into destination
        assert (modern / 'actions.jsonl').exists()
        assert (modern / 'actions.jsonl').read_text(encoding='utf-8') == '{"legacy_action": 1}\n'
        assert (modern / 'session-events.jsonl').exists()
        assert (modern / 'session-events.jsonl').read_text(encoding='utf-8') == '{"legacy_session": 1}\n'

        # Invariant 4: Exactly 1 receipt created
        receipt = modern / 'migration_receipt.txt'
        assert receipt.exists()
        receipt_text = receipt.read_text(encoding='utf-8')
        assert 'Files copied:  2' in receipt_text  # only actions.jsonl and session-events.jsonl

        print("    [PASS] Challenge 4: Concurrent non-destructive merge succeeded without overwriting.")


# ==============================================================================
# Challenge 5: Clean Install Concurrency Race (20 threads)
# ==============================================================================

def test_clean_install_concurrent_race():
    print("[CHALLENGE 5] Testing clean install concurrency race (20 threads)...")
    with tempfile.TemporaryDirectory(prefix='ss-chal-clean-') as tmp_dir:
        base = Path(tmp_dir)
        # Note: No legacy directory created!

        num_threads = 20
        barrier = threading.Barrier(num_threads)
        results = [None] * num_threads
        exceptions = [None] * num_threads

        def worker(thread_idx: int):
            try:
                barrier.wait(timeout=10)
                if thread_idx % 2 == 0:
                    res = profile.ensure_migrated(base_dir=base)
                    results[thread_idx] = ('ensure_migrated', res)
                else:
                    res = profile.profile_dir(base_dir=base)
                    results[thread_idx] = ('profile_dir', res)
            except Exception as e:
                exceptions[thread_idx] = e

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(num_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        for idx, ex in enumerate(exceptions):
            assert ex is None, f"Thread {idx} raised: {ex}"

        dest = base / 'ShadowState'
        assert dest.is_dir()
        assert not (dest / 'migration_receipt.txt').exists()

        for idx, res in enumerate(results):
            kind, val = res
            if kind == 'ensure_migrated':
                migrated, receipt = val
                assert migrated is False
                assert receipt is None
            elif kind == 'profile_dir':
                assert val == dest

        print("    [PASS] Challenge 5: Clean install concurrency race passed cleanly.")


# ==============================================================================
# Challenge 6: FileLock Timeout Protection
# ==============================================================================

def test_filelock_timeout_handling():
    print("[CHALLENGE 6] Testing FileLock timeout behavior when lock is held externally...")
    with tempfile.TemporaryDirectory(prefix='ss-chal-flock-timeout-') as tmp_dir:
        base = Path(tmp_dir)
        legacy = base / 'FoundryMonitor'
        legacy.mkdir()
        (legacy / 'data.txt').write_text('data', encoding='utf-8')

        lock_path = base / '.shadow-state-migration.lock'
        lock = FileLock(str(lock_path))

        # Acquire lock externally
        lock.acquire()
        try:
            # Monkeypatch timeout in profile.ensure_migrated to 0.5s for fast test
            import unittest.mock as mock
            with mock.patch('foundry_monitor.profile.FileLock', lambda p, timeout=10: FileLock(p, timeout=0.5)):
                try:
                    profile.ensure_migrated(base_dir=base)
                    assert False, "Should have raised Timeout error"
                except Timeout:
                    print("    Caught expected filelock.Timeout!")
        finally:
            lock.release()

        # After lock release, migration should succeed immediately
        migrated, receipt = profile.ensure_migrated(base_dir=base)
        assert migrated is True
        assert receipt.exists()
        print("    [PASS] Challenge 6: FileLock timeout handling verified.")


# ==============================================================================
# Main Runner
# ==============================================================================

if __name__ == '__main__':
    mp.freeze_support()
    print("=" * 60)
    print("RUNNING SHADOW STATE PROFILE MIGRATION CHALLENGE HARNESS")
    print("=" * 60)
    t_start = time.perf_counter()

    test_multithreaded_race_20_threads_ensure_migrated()
    test_multithreaded_race_20_threads_mixed()
    test_multithreaded_race_50_threads_stress()
    test_multiprocess_race_20_subprocesses()
    test_stale_lock_recovery()
    test_abrupt_process_kill_and_subsequent_recovery()
    test_concurrent_non_destructive_merge()
    test_clean_install_concurrent_race()
    test_filelock_timeout_handling()

    elapsed = time.perf_counter() - t_start
    print("=" * 60)
    print(f"ALL 6 CHALLENGE SUITES PASSED in {elapsed:.2f}s!")
    print("=" * 60)

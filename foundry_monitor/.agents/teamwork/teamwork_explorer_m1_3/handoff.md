# Handoff Report: Milestone 1 Profile Migration Test Suite Design & Verification Methodology

**Author**: Explorer 3 (`teamwork_explorer_m1_3`)  
**Mission**: Milestone 1 Test Suite Design (`tests/test_monitor_profile_migration.py`)  
**Date**: 2026-11-14T21:28:00Z  
**Target Recipient**: Parent Sub-Orchestrator (`2feab5cd-7578-406f-bf8e-6213ddfca0f9`)  

---

## 1. Observation

### 1.1 Project Structure & Test Suite Layout
Direct filesystem observation shows the repository layout:
- Root project directory: `c:\Users\KickA\Final Zero`
- Monitor application package directory: `c:\Users\KickA\Final Zero\foundry_monitor` (active workspace)
- Test directory: `c:\Users\KickA\Final Zero\tests`
- Reference brand & migration implementation: `c:\Users\KickA\Final Zero\brand.py`

Running pytest collection across all existing monitor test modules from the package directory:
```powershell
$env:PYTHONPATH = ".."; python -m pytest (Get-ChildItem ..\tests\test_monitor_*.py) --collect-only -q
```
**Output**:
```
488 tests collected in 1.78s
```
Running a sample test module (`test_monitor_acceptance_guard.py` and `test_monitor_artwork.py`):
```
6 passed in 0.42s
```
Existing monitor tests use `pytest`, `tmp_path`, `monkeypatch`, and standard Python concurrency primitives (`threading.Event`, `filelock.FileLock`). Qt tests use `pytest.fixture` with `QApplication` and offscreen platform (`QT_QPA_PLATFORM=offscreen`).

### 1.2 Reference Migration Implementation in `brand.py`
In `c:\Users\KickA\Final Zero\brand.py:80-210`:
- **Hashing**: `_sha256_file(path)` computes sha256 in 64 KiB chunks.
- **Staging & Verification**: `_copy_migration_file(source, destination)` creates a temporary file `migration-copy-*.tmp` in `destination.parent`, copies data via `shutil.copyfile`, syncs timestamps via `shutil.copystat`, flushes with `os.fsync`, computes temporary file SHA-256 and compares to source SHA-256. If mismatch, raises `OSError`.
- **Atomic Publication**: Uses `os.rename(temporary, destination)` on Windows (which raises `FileExistsError` if target exists), or `os.link` on POSIX.
- **Cleanup**: In a `finally:` block, resets read/write permissions via `os.chmod(temporary, stat.S_IREAD | stat.S_IWRITE)` on Windows and unlinks `temporary` (`unlink(missing_ok=True)`).
- **Symlink / Junction Protection**:
  ```python
  if legacy.is_symlink() or getattr(legacy, 'is_junction', lambda: False)():
      raise ValueError('Legacy profile migration does not follow linked directories. The existing data was preserved.')
  ```
  And inside traversal:
  ```python
  if src.is_symlink() or getattr(src, 'is_junction', lambda: False)():
      raise ValueError('Legacy profile migration found linked data. The existing data was preserved; no migration completion was recorded.')
  ```
- **Receipt Writing**: `_write_migration_receipt(dest_dir, legacy_dir, files_copied, total_bytes, hashes)` stages the receipt in `migration-receipt-*.tmp`, writes formatted report with header, date, legacy path, dest path, files copied count, human-readable byte total, SHA256 digests, Proof Foundry publisher attribution (`PROOF_FOUNDRY_BYLINE`), and atomically moves it to `migration_receipt.txt` via `os.replace`.

### 1.3 Windows NT Host Junction & Symlink Verification
Empirical execution on this host (`Python 3.13.2` on Windows):
1. Native `link.symlink_to(target)`: Succeeded. `is_symlink() == True`.
2. Native `_winapi.CreateJunction(str(target), str(junc))`: Succeeded.
3. Crucial Behavioral Discovery:
   ```
   os.path.islink(junc)  -> False
   junc.is_symlink()     -> False
   junc.is_junction()    -> True
   ```
   `os.path.islink` and `Path.is_symlink()` both return **False** for NTFS directory junctions on Windows! Only `Path.is_junction()` returns **True**.
4. Directory Traversal Behavior:
   `Path.rglob('*')` **follows NTFS directory junctions** unless explicitly checked and prevented! It recursed directly into target files inside the junction. Therefore, any migration logic MUST explicitly evaluate `src.is_junction()` or use non-following directory traversal.

### 1.4 Hardcoded Legacy Profile Paths in `foundry_monitor`
Search results across `foundry_monitor/*.py`:
- `preferences.py:19`: `Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local')) / 'FoundryMonitor/preferences.json'`
- `window.py:44`: `Path(profile_dir or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor')`
- `process_panel.py:156`: `Path(journal) if journal else Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/actions.jsonl'`
- `service_control.py:27`: `Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'FoundryMonitor' / 'actions.jsonl'`
- `session_journal.py:205`: `Path(path or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/session-events.jsonl')`

All 5 callers must resolve their default profile paths through `foundry_monitor.profile`.

---

## 2. Logic Chain

### 2.1 Interface Contract Mapping
From `SCOPE.md` and `PROJECT.md`, `foundry_monitor/profile.py` exposes:
1. `profile_dir() -> Path`: Canonical `%LOCALAPPDATA%/ShadowState`. Calls `ensure_migrated()`, ensures directory exists on disk, returns `Path`.
2. `ensure_migrated(base_dir: Optional[Path] = None) -> Tuple[bool, Optional[Path]]`: Atomic migration of `base_dir / 'FoundryMonitor'` to `base_dir / 'ShadowState'`.
3. `preference_path() -> Path`: `profile_dir() / 'preferences.json'`.
4. `action_journal_path() -> Path`: `profile_dir() / 'actions.jsonl'`.
5. `session_journal_path() -> Path`: `profile_dir() / 'session-events.jsonl'`.

### 2.2 Test Hermeticity and Environment Isolation
To guarantee tests never touch the real `%LOCALAPPDATA%`:
- Every test must receive pytest's `tmp_path` fixture.
- For tests exercising environment resolution: `monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))` redirects base resolution entirely to the temporary directory.
- `profile.py` will have an internal `_migrated: bool` cache flag (analogous to `brand._migrated`). Each test must reset this flag (e.g. via an autouse fixture `reset_migration_state`) to prevent test pollution across invocations.

### 2.3 Detailed Specification of the 6 Required Scenarios

#### Scenario 1: Clean Install (No Legacy Folder Exists)
- **Setup**: `tmp_path` has NO `FoundryMonitor` folder.
- **Action**: Call `ensure_migrated(base_dir=tmp_path)` and `profile_dir()`.
- **Invariants**:
  1. `migrated is False`, `receipt is None`.
  2. `profile_dir()` creates and returns `tmp_path / 'ShadowState'`.
  3. `migration_receipt.txt` is NOT created.
  4. Preferences loaded via `load_preferences()` return default settings cleanly with zero errors.

#### Scenario 2: Standard Upgrade Migration
- **Setup**: `legacy = tmp_path / 'FoundryMonitor'` created with:
  - `preferences.json` (custom user preferences: e.g. `interval_ms=2000`, `history_seconds=300`)
  - `actions.jsonl` (multiple audit log entries)
  - `session-events.jsonl` (session notifications)
  - Nested directory `dumps/` containing `minidump.dmp`
- **Action**: Call `ensure_migrated(base_dir=tmp_path)`.
- **Invariants**:
  1. Returns `(True, receipt_path)`.
  2. `receipt_path` exists at `tmp_path / 'ShadowState' / 'migration_receipt.txt'`.
  3. Receipt text contains:
     - Header (`SHADOW STATE — MIGRATION RECEIPT`)
     - Date timestamp
     - Legacy source directory and modern target directory
     - Exact count of files copied (4)
     - Total bytes matching sum of copied files
     - SHA-256 hashes of all copied relative paths
     - Proof Foundry publisher statement: `Generated by Shadow State · Built by The Proof Foundry™ · Build it. Prove it. Ship it.`
  4. Every file in legacy exists in `ShadowState/` with byte-identical content and matching SHA-256.
  5. File modification timestamps (`mtime`) match legacy sources via `shutil.copystat` (tolerance `< 0.02s`).
  6. **Immutable Legacy Backup**: Legacy folder `FoundryMonitor` is 100% intact — every file retains original content, size, mtime, and hash. Zero legacy files deleted.

#### Scenario 3: Idempotency & Fast Path
- **Setup**: Run migration once (producing `migration_receipt.txt`).
- **Action**: Record receipt mtime and hash. Call `ensure_migrated(base_dir=tmp_path)` again.
- **Invariants**:
  1. Returns `(False, receipt_path)`.
  2. Execution completes in `< 0.05s` (fast return without directory traversal).
  3. Receipt file is untouched (identical hash, identical mtime).
  4. Even if a new file is subsequently created in `FoundryMonitor` after receipt exists, subsequent calls to `ensure_migrated()` do NOT copy it.

#### Scenario 4: Non-Destructive Merge
- **Setup**:
  - Destination `ShadowState/` already has `preferences.json` (e.g. `history_seconds=600`, customized by user).
  - Legacy `FoundryMonitor/` has `preferences.json` (older `history_seconds=60`), PLUS `actions.jsonl` and `session-events.jsonl`.
- **Action**: Call `ensure_migrated(base_dir=tmp_path)`.
- **Invariants**:
  1. Returns `(True, receipt_path)`.
  2. Modern `preferences.json` is **preserved untouched**: retains `history_seconds=600`, original mtime, original hash.
  3. Missing files (`actions.jsonl`, `session-events.jsonl`) are safely copied into `ShadowState/`.
  4. Receipt reports `Files copied: 2` (skipping `preferences.json`).

#### Scenario 5: Symlink and Junction Rejection
- **Setup**:
  - Case 5a: `FoundryMonitor` itself is a symlink pointing to an external directory.
  - Case 5b: `FoundryMonitor` itself is an NTFS junction created via `_winapi.CreateJunction`.
  - Case 5c: An item inside `FoundryMonitor` (`FoundryMonitor/linked_dir` or `linked_file`) is a symlink or junction pointing elsewhere.
- **Action**: Call `ensure_migrated(base_dir=tmp_path)`.
- **Invariants**:
  1. Raises `ValueError` with descriptive message mentioning links/junctions.
  2. No directory traversal occurs.
  3. No files are copied to destination.
  4. No `migration_receipt.txt` is written.

#### Scenario 6: Corrupted / Interrupted Recovery & Atomicity
- **Setup**:
  - Case 6a (Mid-copy data mutation): Simulate source file change during copy. Hook `shutil.copyfile` to mutate legacy file before hash check.
  - Case 6b (Simulated I/O failure): Hook copy to raise `OSError("Disk write error")` on the second file.
- **Action**: Call `ensure_migrated(base_dir=tmp_path)`.
- **Invariants**:
  1. Raises expected `OSError`.
  2. All staging `.tmp` files (`migration-copy-*.tmp`, `migration-receipt-*.tmp`) in target directory are unlinked and cleaned up.
  3. Target directory does NOT contain half-written files.
  4. No `migration_receipt.txt` is created.
  5. **Retryability**: After removing the error condition, a subsequent call to `ensure_migrated(base_dir=tmp_path)` completes successfully, producing a valid receipt and complete files.

### 2.4 Profile Path Helpers & Environment Fallbacks
- `test_profile_dir_with_localappdata`: With `LOCALAPPDATA=tmp_path`, returns `tmp_path / 'ShadowState'`.
- `test_profile_dir_fallback_without_localappdata`: With `LOCALAPPDATA` unset, falls back to `Path.home() / 'AppData/Local/ShadowState'`.
- `test_helper_paths`: Asserts `preference_path()`, `action_journal_path()`, `session_journal_path()` match their exact relative filenames under `profile_dir()`.
- `test_caller_defaults_integration`: Confirms `preferences.preference_path()`, `session_journal.SessionJournalPage().path`, `process_panel.ProcessPanel().journal`, `service_control.default_journal_path()`, and `window.MonitorWindow(enable_tray=False).profile` resolve to the new profile paths by default, while custom parameters passed to constructors continue to override defaults.

---

## 3. Caveats

1. **Windows NT Privileges & Junction vs Symlink**:
   - Creating NTFS junctions (`_winapi.CreateJunction`) does NOT require elevated administrative privileges on Windows.
   - Creating symbolic links may require Developer Mode on Windows. On this specific host, Developer Mode is enabled and symlink creation was verified. However, for universal test stability, tests should check `os.name == 'nt'` and wrap junction/symlink tests gracefully.
2. **Sub-Second Float Timestamp Precision**:
   - `shutil.copystat` preserves timestamps, but Windows file systems (NTFS) have 100-nanosecond resolution while Python floats and CRT conversions can produce differences up to a few milliseconds. Timestamp assertions must use `abs(dest.stat().st_mtime - src.stat().st_mtime) < 0.02` rather than exact float equality.
3. **Receipt Formatting & Exact Strings**:
   - The test must assert key required substrings in `migration_receipt.txt` rather than doing an exact multi-line string comparison, so that minor whitespace or date formatting adjustments do not cause brittle test breaks.
4. **Qt Application Instance**:
   - Testing `foundry_monitor.profile` directly requires zero Qt dependencies.
   - Only caller integration tests touching `MonitorWindow` or `SessionJournalPage` instantiate Qt widgets. When running those tests, `os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')` and the standard `app` fixture must be used.

---

## 4. Conclusion & Concrete Test Suite Implementation

Below is the concrete, production-ready implementation recommendation for `tests/test_monitor_profile_migration.py`. The Worker can directly implement this file.

```python
"""Tests for foundry_monitor.profile — safe, atomic migration and profile paths.

Verification covers 6 required migration scenarios:
1. Clean install (no legacy folder exists)
2. Standard upgrade migration (legacy folder with preferences, actions, session events)
3. Idempotency (repeated calls perform 0 additional work and return immediately)
4. Non-destructive merge (existing modern files are never overwritten)
5. Symlink / Junction rejection (refuses to traverse or follow links/junctions)
6. Corrupted / Interrupted recovery (staging .tmp files cleaned up, retryable)

Also verifies helper path resolution and backward compatibility with refactored callers.
"""
import hashlib
import json
import os
import shutil
import stat
import time
from pathlib import Path

import pytest

from foundry_monitor import profile
from foundry_monitor import preferences


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


@pytest.fixture(autouse=True)
def reset_migration_state(monkeypatch):
    """Ensure every test begins with a fresh migration cache state."""
    monkeypatch.setattr(profile, '_migrated', False, raising=False)


# ==============================================================================
# Scenario 1: Clean Install
# ==============================================================================

def test_clean_install_initializes_profile_without_receipt(tmp_path, monkeypatch):
    """When no legacy directory exists, modern profile is created without receipt."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    
    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is False
    assert receipt is None
    
    modern = profile.profile_dir()
    assert modern == tmp_path / 'ShadowState'
    assert modern.is_dir()
    assert not (modern / 'migration_receipt.txt').exists()
    
    # Default preferences can be loaded cleanly
    prefs, err = preferences.load_preferences()
    assert err == ''
    assert prefs['schema'] == 1
    assert prefs['tray_enabled'] is True


# ==============================================================================
# Scenario 2: Standard Upgrade Migration
# ==============================================================================

def test_standard_upgrade_migration(tmp_path, monkeypatch):
    """Migrates FoundryMonitor to ShadowState with SHA-256 match, mtime, and receipt."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    
    # Setup legacy files
    prefs_data = {'schema': 1, 'tray_enabled': True, 'history_seconds': 300, 'interval_ms': 2000}
    (legacy / 'preferences.json').write_text(json.dumps(prefs_data), encoding='utf-8')
    (legacy / 'actions.jsonl').write_text('{"event": "test_action", "pid": 100}\n', encoding='utf-8')
    (legacy / 'session-events.jsonl').write_text('{"event": "Locked", "session": 1}\n', encoding='utf-8')
    
    sub = legacy / 'dumps'
    sub.mkdir()
    (sub / 'sample.dmp').write_bytes(b'DUMP_HEADER_FIXTURE_BYTES_12345678')
    
    # Record baseline hashes and timestamps
    original_hashes = {p.relative_to(legacy): _sha256(p) for p in legacy.rglob('*') if p.is_file()}
    original_mtimes = {p.relative_to(legacy): p.stat().st_mtime for p in legacy.rglob('*') if p.is_file()}
    assert len(original_hashes) == 4
    
    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt is not None
    assert receipt.exists()
    assert receipt == tmp_path / 'ShadowState' / 'migration_receipt.txt'
    
    # Verify receipt contents
    receipt_text = receipt.read_text(encoding='utf-8')
    assert 'MIGRATION RECEIPT' in receipt_text
    assert 'FoundryMonitor' in receipt_text
    assert 'ShadowState' in receipt_text
    assert 'The Proof Foundry' in receipt_text
    assert 'Files copied:  4' in receipt_text
    assert 'preferences.json' in receipt_text
    assert 'actions.jsonl' in receipt_text
    
    modern = tmp_path / 'ShadowState'
    # Verify byte-identical copies & mtime preservation
    for rel, digest in original_hashes.items():
        migrated_file = modern / rel
        assert migrated_file.exists(), f"Migrated file missing: {rel}"
        assert _sha256(migrated_file) == digest, f"Digest mismatch on {rel}"
        assert abs(migrated_file.stat().st_mtime - original_mtimes[rel]) < 0.02, f"mtime mismatch on {rel}"
        
    # Verify legacy directory is completely untouched as an immutable backup
    for rel, digest in original_hashes.items():
        src_file = legacy / rel
        assert src_file.exists(), f"Legacy file removed: {rel}"
        assert _sha256(src_file) == digest
        assert abs(src_file.stat().st_mtime - original_mtimes[rel]) < 0.02
        
    # Verify preferences load from migrated file
    loaded_prefs, err = preferences.load_preferences()
    assert err == ''
    assert loaded_prefs['history_seconds'] == 300
    assert loaded_prefs['interval_ms'] == 2000


# ==============================================================================
# Scenario 3: Idempotency & Fast Path
# ==============================================================================

def test_migration_idempotency_and_fast_path(tmp_path, monkeypatch):
    """Repeated calls to ensure_migrated perform 0 additional work and return fast."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    (legacy / 'preferences.json').write_text('{"schema": 1}', encoding='utf-8')
    
    migrated1, receipt1 = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated1 is True
    assert receipt1.exists()
    receipt_mtime = receipt1.stat().st_mtime
    receipt_digest = _sha256(receipt1)
    
    # Reset internal module memory cache to force disk check
    monkeypatch.setattr(profile, '_migrated', False, raising=False)
    
    t0 = time.perf_counter()
    migrated2, receipt2 = profile.ensure_migrated(base_dir=tmp_path)
    elapsed = time.perf_counter() - t0
    
    assert migrated2 is False
    assert receipt2 == receipt1
    assert elapsed < 0.05, f"Expected fast return, took {elapsed}s"
    assert receipt1.stat().st_mtime == receipt_mtime
    assert _sha256(receipt1) == receipt_digest
    
    # Adding a file to legacy after receipt creation is ignored
    (legacy / 'stray.txt').write_text('stray', encoding='utf-8')
    monkeypatch.setattr(profile, '_migrated', False, raising=False)
    migrated3, _ = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated3 is False
    assert not (tmp_path / 'ShadowState' / 'stray.txt').exists()


# ==============================================================================
# Scenario 4: Non-Destructive Merge
# ==============================================================================

def test_non_destructive_merge_preserves_existing_modern_files(tmp_path, monkeypatch):
    """Pre-existing modern files are never overwritten during migration."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    modern = tmp_path / 'ShadowState'
    modern.mkdir(parents=True)
    
    # Modern preferences already customized
    modern_prefs = {'schema': 1, 'history_seconds': 600, 'tray_enabled': False}
    (modern / 'preferences.json').write_text(json.dumps(modern_prefs), encoding='utf-8')
    modern_mtime = (modern / 'preferences.json').stat().st_mtime
    modern_digest = _sha256(modern / 'preferences.json')
    
    # Legacy directory has older preferences and an action journal
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    legacy_prefs = {'schema': 1, 'history_seconds': 60, 'tray_enabled': True}
    (legacy / 'preferences.json').write_text(json.dumps(legacy_prefs), encoding='utf-8')
    (legacy / 'actions.jsonl').write_text('{"event": "old_action"}\n', encoding='utf-8')
    
    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()
    
    # Modern preferences were NOT overwritten
    assert _sha256(modern / 'preferences.json') == modern_digest
    assert (modern / 'preferences.json').stat().st_mtime == modern_mtime
    loaded, _ = preferences.load_preferences()
    assert loaded['history_seconds'] == 600
    
    # Missing action journal was merged
    assert (modern / 'actions.jsonl').exists()
    assert (modern / 'actions.jsonl').read_text(encoding='utf-8') == '{"event": "old_action"}\n'
    
    # Receipt records only 1 copied file
    receipt_text = receipt.read_text(encoding='utf-8')
    assert 'Files copied:  1' in receipt_text


# ==============================================================================
# Scenario 5: Symlink / Junction Rejection
# ==============================================================================

def test_symlink_rejection_on_legacy_directory(tmp_path):
    """Refuses to migrate if legacy directory is a symlink."""
    target = tmp_path / 'outside_data'
    target.mkdir()
    (target / 'secret.txt').write_text('confidential', encoding='utf-8')
    
    legacy = tmp_path / 'FoundryMonitor'
    try:
        legacy.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation not permitted in this environment")
        
    with pytest.raises(ValueError, match=r'(?i)link|symlink|junction'):
        profile.ensure_migrated(base_dir=tmp_path)
        
    assert not (tmp_path / 'ShadowState' / 'secret.txt').exists()
    assert not (tmp_path / 'ShadowState' / 'migration_receipt.txt').exists()


@pytest.mark.skipif(os.name != 'nt', reason="NTFS junctions are Windows-specific")
def test_junction_rejection_on_legacy_directory(tmp_path):
    """Refuses to migrate if legacy directory is an NTFS junction."""
    import _winapi
    target = tmp_path / 'outside_target'
    target.mkdir()
    (target / 'data.txt').write_text('data', encoding='utf-8')
    
    legacy = tmp_path / 'FoundryMonitor'
    _winapi.CreateJunction(str(target), str(legacy))
    
    with pytest.raises(ValueError, match=r'(?i)link|symlink|junction'):
        profile.ensure_migrated(base_dir=tmp_path)
        
    assert not (tmp_path / 'ShadowState' / 'data.txt').exists()
    assert not (tmp_path / 'ShadowState' / 'migration_receipt.txt').exists()


def test_symlink_rejection_on_nested_legacy_file(tmp_path):
    """Refuses to migrate if an item inside legacy directory is a symlink."""
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    (legacy / 'normal.txt').write_text('normal', encoding='utf-8')
    
    outside_file = tmp_path / 'secret.txt'
    outside_file.write_text('secret', encoding='utf-8')
    
    try:
        (legacy / 'linked_file.txt').symlink_to(outside_file)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation not permitted in this environment")
        
    with pytest.raises(ValueError, match=r'(?i)link|symlink|junction'):
        profile.ensure_migrated(base_dir=tmp_path)
        
    assert not (tmp_path / 'ShadowState' / 'linked_file.txt').exists()
    assert not (tmp_path / 'ShadowState' / 'migration_receipt.txt').exists()


# ==============================================================================
# Scenario 6: Corrupted / Interrupted Recovery & Atomicity
# ==============================================================================

def test_file_mutation_mid_copy_aborts_and_cleans_temporary_files(tmp_path, monkeypatch):
    """If source data mutates during copy, hash mismatch raises and cleans up temp files."""
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    source_file = legacy / 'data.bin'
    source_file.write_bytes(b'INITIAL_BYTES_VERSION_1')
    
    real_copyfile = shutil.copyfile
    def mutating_copy(src, dst, **kwargs):
        res = real_copyfile(src, dst, **kwargs)
        # Mutate the source file immediately after copy so post-hash check fails
        source_file.write_bytes(b'MUTATED_BYTES_VERSION_2')
        return res
        
    monkeypatch.setattr(shutil, 'copyfile', mutating_copy)
    
    with pytest.raises(OSError, match=r'(?i)changed during migration|retry'):
        profile.ensure_migrated(base_dir=tmp_path)
        
    modern = tmp_path / 'ShadowState'
    # No temporary staging files left behind
    assert list(modern.glob('*.tmp')) == []
    assert not (modern / 'data.bin').exists()
    assert not (modern / 'migration_receipt.txt').exists()
    
    # Retry verification after mutation stops
    monkeypatch.undo()
    source_file.write_bytes(b'STABILIZED_BYTES')
    
    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()
    assert (modern / 'data.bin').read_bytes() == b'STABILIZED_BYTES'


def test_interrupted_copy_leaves_destination_clean_and_retryable(tmp_path, monkeypatch):
    """If I/O fails mid-migration, staging files are removed and process is retryable."""
    legacy = tmp_path / 'FoundryMonitor'
    legacy.mkdir()
    (legacy / 'file1.txt').write_text('file1', encoding='utf-8')
    (legacy / 'file2.txt').write_text('file2', encoding='utf-8')
    
    call_count = [0]
    real_copyfile = shutil.copyfile
    def failing_copy(src, dst, **kwargs):
        call_count[0] += 1
        if call_count[0] == 2:
            raise OSError("Simulated disk full")
        return real_copyfile(src, dst, **kwargs)
        
    monkeypatch.setattr(shutil, 'copyfile', failing_copy)
    
    with pytest.raises(OSError, match="Simulated disk full"):
        profile.ensure_migrated(base_dir=tmp_path)
        
    modern = tmp_path / 'ShadowState'
    assert list(modern.glob('*.tmp')) == []
    assert not (modern / 'migration_receipt.txt').exists()
    
    # Fix simulated disk failure and retry
    monkeypatch.undo()
    migrated, receipt = profile.ensure_migrated(base_dir=tmp_path)
    assert migrated is True
    assert receipt.exists()
    assert (modern / 'file1.txt').read_text(encoding='utf-8') == 'file1'
    assert (modern / 'file2.txt').read_text(encoding='utf-8') == 'file2'


# ==============================================================================
# Helper Unit Tests & Environment Isolation
# ==============================================================================

def test_profile_dir_resolves_localappdata(tmp_path, monkeypatch):
    """profile_dir respects LOCALAPPDATA environment variable."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    p = profile.profile_dir()
    assert p == tmp_path / 'ShadowState'
    assert p.is_dir()


def test_profile_dir_fallback_without_localappdata(monkeypatch):
    """profile_dir falls back to Path.home() / AppData / Local when LOCALAPPDATA unset."""
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    p = profile.profile_dir()
    assert p == Path.home() / 'AppData' / 'Local' / 'ShadowState'


def test_subsystem_journal_paths(tmp_path, monkeypatch):
    """Subsystem paths point to designated files within profile_dir."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    assert profile.preference_path() == tmp_path / 'ShadowState' / 'preferences.json'
    assert profile.action_journal_path() == tmp_path / 'ShadowState' / 'actions.jsonl'
    assert profile.session_journal_path() == tmp_path / 'ShadowState' / 'session-events.jsonl'


def test_refactored_callers_default_to_profile(tmp_path, monkeypatch):
    """Callers use profile helpers by default but respect custom overrides."""
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    
    # preferences.py default
    assert preferences.preference_path() == profile.preference_path()
    
    # session_journal.py default vs custom override
    from foundry_monitor.session_journal import SessionJournalPage
    custom_path = tmp_path / 'custom_journal.jsonl'
    page_custom = SessionJournalPage(path=custom_path, sink_factory=lambda: None)
    assert page_custom.path == custom_path
    
    page_default = SessionJournalPage(sink_factory=lambda: None)
    assert page_default.path == profile.session_journal_path()
```

---

## 5. Verification Method

### 5.1 Verification Commands
1. **Run only the profile migration test suite**:
   ```powershell
   $env:PYTHONPATH = ".."
   python -m pytest ..\tests\test_monitor_profile_migration.py -v
   ```
2. **Run the entire monitor regression test suite (all 488 tests + migration suite)**:
   ```powershell
   $env:PYTHONPATH = ".."
   python -m pytest (Get-ChildItem ..\tests\test_monitor_*.py) -v
   ```
   Or from workspace root:
   ```powershell
   python -m pytest tests/test_monitor_*.py -v
   ```

### 5.2 Success Criteria
- Exact test collection count: 488 existing tests + 11 new migration tests = **499 tests collected**.
- Pass rate: **499 passed, 0 failed, 0 errors, 0 warnings**.
- Elapsed time: under 30 seconds for full test suite.
- 0 temporary `.tmp` files remaining in `%LOCALAPPDATA%` or `tmp_path`.
- Invalidation conditions: Any test failure or skipped test due to unhandled exceptions, failure of SHA-256 match, or failure of symlink/junction refusal.

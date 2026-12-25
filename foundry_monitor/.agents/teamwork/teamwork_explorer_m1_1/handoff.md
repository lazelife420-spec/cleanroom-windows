# Handoff Report: Milestone 1 Profile Migration Architectural Analysis

**Agent**: Explorer 1 (`teamwork_explorer_m1_1`)  
**Mission**: Milestone 1 (Profile Migration & Backward Compatibility)  
**Target Subsystem**: `foundry_monitor/profile.py`  
**Date**: 2026-11-14T21:30:00Z  

---

## 1. Observation

### 1.1 Reference Implementation in `brand.py`
In `c:\Users\KickA\Final Zero\brand.py` (lines 80–225), the reference implementation of safe, atomic, non-destructive migration exists for Final Zero:

- **Hashing Utility** (`brand.py:81–86`):
  ```python
  def _sha256_file(path):
      h = hashlib.sha256()
      with open(path, 'rb') as f:
          for chunk in iter(lambda: f.read(65536), b''):
              h.update(chunk)
      return h.hexdigest()
  ```

- **Receipt Generation** (`brand.py:89–123`):
  ```python
  def _write_migration_receipt(dest_dir, legacy_dir, files_copied, total_bytes, hashes):
      """Final Zero Migration Receipt — proof the upgrade happened."""
      now = datetime.now()
      lines = [
          '=' * 46,
          '      FINALZERO — MIGRATION RECEIPT',
          '=' * 46,
          f'  Date:          {now.strftime("%Y-%m-%d %H:%M:%S")}',
          f'  From (legacy): {legacy_dir}',
          f'  To:            {dest_dir}',
          f'  Files copied:  {files_copied}',
          f'  Total bytes:   {_human(total_bytes)}',
          '-' * 46,
          '  SmartClean was left untouched as a backup.',
          '  All future Final Zero data lives in the new path.',
          '-' * 46,
      ]
      ...
      receipt = dest_dir / MIGRATION_RECEIPT_NAME
      fd, temporary = tempfile.mkstemp(dir=dest_dir, prefix='migration-receipt-', suffix='.tmp')
      try:
          with os.fdopen(fd, 'w', encoding='utf-8') as stream:
              stream.write('\n'.join(lines))
              stream.flush()
              os.fsync(stream.fileno())
          os.replace(temporary, receipt)
      finally:
          Path(temporary).unlink(missing_ok=True)
      return receipt
  ```

- **Atomic Staging and Safe Copy** (`brand.py:126–153`):
  ```python
  def _copy_migration_file(source, destination):
      """Publish only a complete, verified copy; never overwrite another profile."""
      fd, temporary = tempfile.mkstemp(dir=destination.parent, prefix='migration-copy-', suffix='.tmp')
      os.close(fd)
      temporary = Path(temporary)
      try:
          shutil.copyfile(source, temporary)
          with temporary.open('r+b') as stream:
              shutil.copystat(source, temporary)
              os.fsync(stream.fileno())
          digest = _sha256_file(temporary)
          if digest != _sha256_file(source):
              raise OSError('Legacy data changed during migration. Its original files were preserved; retry after closing the older app.')
          try:
              if os.name == 'nt':
                  os.rename(temporary, destination)
              else:
                  os.link(temporary, destination)
          except FileExistsError:
              return None
          return digest
      finally:
          if os.name == 'nt' and temporary.exists():
              os.chmod(temporary, stat.S_IREAD | stat.S_IWRITE)
          temporary.unlink(missing_ok=True)
  ```

- **Directory Traversal, Symlink/Junction Refusal, and Idempotency** (`brand.py:171–210`):
  ```python
  def _migrate_legacy_data(dest, legacy, receipt):
      if receipt.exists():
          return False, receipt
      if not legacy.is_dir():
          dest.mkdir(parents=True, exist_ok=True)
          return False, None
      if legacy.is_symlink() or getattr(legacy, 'is_junction', lambda: False)():
          raise ValueError('Legacy profile migration does not follow linked directories. The existing data was preserved.')

      dest.mkdir(parents=True, exist_ok=True)
      files_copied = 0
      total_bytes = 0
      hashes = []

      for src in legacy.rglob('*'):
          if src.is_symlink() or getattr(src, 'is_junction', lambda: False)():
              raise ValueError('Legacy profile migration found linked data. The existing data was preserved; no migration completion was recorded.')
          if not src.is_file():
              continue
          rel = src.relative_to(legacy)
          out = dest / rel
          if out.exists():
              continue  # already present — do not overwrite
          out.parent.mkdir(parents=True, exist_ok=True)
          digest = _copy_migration_file(src, out)
          if digest is None:
              continue
          files_copied += 1
          try:
              size = out.stat().st_size
              total_bytes += size
              if files_copied <= 500:
                  hashes.append((str(rel).replace('\\', '/'), digest))
          except Exception:
              pass

      path = _write_migration_receipt(dest, legacy, files_copied, total_bytes, hashes)
      return True, path
  ```

### 1.2 Current Callers in `foundry_monitor`
Direct inspection of the codebase revealed 5 callers hardcoding legacy paths or having inconsistent fallbacks:

1. **`foundry_monitor/preferences.py:18–20`**:
   ```python
   def preference_path():
       return Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local')) / 'FoundryMonitor/preferences.json'
   ```
   Note: Uses `os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local')` directly without `Path.home() / 'AppData' / 'Local'` path segments.

2. **`foundry_monitor/window.py:44`**:
   ```python
   self.profile = Path(profile_dir or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor')
   ```
   Note: Custom `profile_dir` parameter is supported. Used downstream for `preferences.json` (line 230) and `actions.jsonl` (lines 540, 573, 590, 663).

3. **`foundry_monitor/process_panel.py:156`**:
   ```python
   self.journal = Path(journal) if journal else Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/actions.jsonl'
   ```
   Note: Custom `journal` parameter is supported; defaults to hardcoded FoundryMonitor path.

4. **`foundry_monitor/service_control.py:26–27`**:
   ```python
   def default_journal():
       return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'FoundryMonitor' / 'actions.jsonl'
   ```
   Note: Discrepancy: misses `AppData/Local` when falling back to `Path.home()`.

5. **`foundry_monitor/session_journal.py:205`**:
   ```python
   self.path = Path(path or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/session-events.jsonl')
   ```
   Note: Custom `path` parameter is supported; defaults to hardcoded FoundryMonitor path.

### 1.3 Baseline Test Suite
Running the test suite via `$env:PYTHONPATH=".."; python -m pytest ((Get-ChildItem ../tests/test_monitor_*.py).FullName) -q`:
```
487 passed, 1 skipped in 31.12s
```
All 487 existing monitor unit tests currently pass cleanly.

---

## 2. Logic Chain

### 2.1 Centralization via `foundry_monitor/profile.py`
1. From Observation 1.2, profile path resolution is duplicated across at least 5 modules with subtle variations (e.g. `service_control.py` falls back to `Path.home() / 'FoundryMonitor'` instead of `Path.home() / 'AppData/Local' / 'FoundryMonitor'`).
2. Creating a single centralized subsystem `foundry_monitor/profile.py` standardizes path resolution across all application modules to `%LOCALAPPDATA%/ShadowState`.
3. Making `profile_dir()` automatically trigger `ensure_migrated()` ensures that any first access to user configuration, action journals, or session records transparently performs legacy migration without requiring explicit setup by callers.

### 2.2 Non-Destructive and Atomic Migration Invariants
1. To guarantee zero data loss and compliance with R3, the migration must be strictly **non-destructive**:
   - The legacy directory `%LOCALAPPDATA%/FoundryMonitor` must remain an immutable backup. No files in legacy are deleted, moved, or altered.
   - Any file that already exists in `%LOCALAPPDATA%/ShadowState` takes precedence and is NEVER overwritten.
2. Staging each copied file to a temporary file (`tempfile.mkstemp(dir=destination.parent, prefix='migration-copy-', suffix='.tmp')`) ensures that incomplete transfers are never visible to the application.
3. Flushing buffers via `os.fsync` and copying metadata via `shutil.copystat` guarantees integrity and timestamp fidelity across system reboots.
4. Comparing pre-copy and post-copy SHA-256 digests detects mid-flight modifications (e.g. if legacy Foundry Monitor was running concurrently during migration) and immediately aborts before making any permanent state changes.
5. On Windows (`os.name == 'nt'`), `os.rename(temp, destination)` is atomic and strictly refuses an existing target by raising `FileExistsError`, guaranteeing that concurrent migrations or existing files cannot be overwritten.

### 2.3 Symlink and Junction Defense
1. Windows directory junctions and symlinks present traversal, infinite cycle, and directory-escape hazards (as demonstrated in `tests/test_scan_traversal_safety.py`).
2. Python 3.13 provides `Path.is_symlink()`, `Path.is_junction()`, and `os.path.isjunction()`.
3. To defend against race conditions and partial copying, migration must perform a **pre-flight scan**:
   - Verify `legacy` itself is neither a symlink nor a junction.
   - Walk `legacy` with `followlinks=False`.
   - Inspect every directory and file encountered: if any entry is a symlink or junction, immediately raise `ValueError` before copying any file.
   - This ensures the operation is atomic: either the entire legacy tree is verified and clean, or migration immediately aborts leaving zero partial files in destination.

### 2.4 Idempotency and Fast-Path Check
1. The presence of `migration_receipt.txt` in `%LOCALAPPDATA%/ShadowState` serves as the cryptographic commit token that migration has successfully executed.
2. Checking `receipt.exists()` allows `ensure_migrated()` to return `(False, receipt_path)` in O(1) time on every startup after the initial upgrade.
3. When neither legacy data nor receipt exists (clean install), `ensure_migrated()` creates the destination directory and returns `(False, None)` in O(1) time.

### 2.5 Concurrency and Inter-Process Protection
1. Multiple instances of Shadow State or concurrent threads may initialize at the same time.
2. `foundry_monitor` standardly uses `from filelock import FileLock` across `backend.py`, `process_tools.py`, `service_control.py`, and `session_journal.py`.
3. Using `FileLock(str(base / '.shadow-state-migration.lock'), timeout=10)` alongside an in-process `threading.RLock()` ensures migration is executed exactly once across threads and processes.

---

## 3. Architectural Design of `foundry_monitor/profile.py`

### 3.1 Module Constants & Identity
```python
"""Centralized profile resolution and safe legacy migration for Shadow State."""
from __future__ import annotations

from datetime import datetime
import hashlib
import os
from pathlib import Path
import shutil
import stat
import tempfile
import threading
from typing import Optional, Tuple, List

from filelock import FileLock

APP_NAME = 'Shadow State'
PUBLISHER_NAME = 'The Proof Foundry'
PUBLISHER_BYLINE = 'Built by The Proof Foundry™'
BRAND_VOICE = 'Nothing runs unseen.'

PROFILE_DIR_NAME = 'ShadowState'
LEGACY_PROFILE_DIR_NAME = 'FoundryMonitor'
MIGRATION_RECEIPT_NAME = 'migration_receipt.txt'
MIGRATION_LOCK_NAME = '.shadow-state-migration.lock'

PREFERENCES_FILE_NAME = 'preferences.json'
ACTION_JOURNAL_FILE_NAME = 'actions.jsonl'
SESSION_JOURNAL_FILE_NAME = 'session-events.jsonl'
```

### 3.2 Path Resolution
```python
def _local_appdata() -> Path:
    """Return the Windows LocalAppData directory or its standard fallback."""
    env = os.environ.get('LOCALAPPDATA')
    if env:
        return Path(env)
    return Path.home() / 'AppData' / 'Local'
```

### 3.3 Link/Junction Detection
```python
def _is_linked(path: Path) -> bool:
    """Return True if path is a symlink or Windows junction point."""
    try:
        if path.is_symlink():
            return True
        if hasattr(path, 'is_junction') and path.is_junction():
            return True
        if hasattr(os.path, 'isjunction') and os.path.isjunction(path):
            return True
    except OSError:
        # Reparse point errors or broken links are treated as linked/unsafe
        return True
    return False
```

### 3.4 Cryptographic Verification & File Copy
```python
def _sha256_file(path: Path) -> str:
    """Compute hex-encoded SHA-256 digest of a file in 64 KiB blocks."""
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def _human(n: int) -> str:
    """Format byte count into human-readable metric string."""
    val = float(n)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if abs(val) < 1024:
            return f'{val:.1f}{unit}'
        val /= 1024
    return f'{val:.1f}PB'


def _copy_migration_file(source: Path, destination: Path) -> Optional[str]:
    """Publish only a complete, verified copy; never overwrite existing destination files."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        dir=destination.parent, prefix='migration-copy-', suffix='.tmp'
    )
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        shutil.copyfile(source, temporary)
        shutil.copystat(source, temporary)
        with temporary.open('r+b') as stream:
            os.fsync(stream.fileno())

        digest = _sha256_file(temporary)
        if digest != _sha256_file(source):
            raise OSError(
                'Legacy data changed during migration. Its original files were preserved; '
                'retry after closing the older app.'
            )

        try:
            if os.name == 'nt':
                os.rename(temporary, destination)
            else:
                os.link(temporary, destination)
        except FileExistsError:
            return None
        return digest
    finally:
        if os.name == 'nt' and temporary.exists():
            os.chmod(temporary, stat.S_IREAD | stat.S_IWRITE)
        temporary.unlink(missing_ok=True)
```

### 3.5 Receipt Generation
```python
def _write_migration_receipt(
    dest_dir: Path,
    legacy_dir: Path,
    files_copied: int,
    total_bytes: int,
    hashes: List[Tuple[str, str]],
) -> Path:
    """Write an immutable migration receipt recording proof of upgrade."""
    now = datetime.now()
    lines = [
        '=' * 46,
        '     SHADOW STATE — MIGRATION RECEIPT',
        '=' * 46,
        f'  Date:          {now.strftime("%Y-%m-%d %H:%M:%S")}',
        f'  From (legacy): {legacy_dir}',
        f'  To:            {dest_dir}',
        f'  Files copied:  {files_copied}',
        f'  Total bytes:   {_human(total_bytes)}',
        '-' * 46,
        '  FoundryMonitor was left untouched as a backup.',
        '  All future Shadow State data lives in the new path.',
        '-' * 46,
    ]
    if hashes:
        lines.append('  File hashes (SHA256):')
        for rel, digest in hashes[:200]:
            lines.append(f'    {digest[:16]}…  {rel}')
        if len(hashes) > 200:
            lines.append(f'    … and {len(hashes) - 200} more files')
        lines.append('-' * 46)
    lines.extend([
        f'  Generated by {APP_NAME} · {PUBLISHER_BYLINE}',
        f'  {BRAND_VOICE}',
        '=' * 46,
        '',
    ])
    receipt = dest_dir / MIGRATION_RECEIPT_NAME
    fd, temporary_name = tempfile.mkstemp(
        dir=dest_dir, prefix='migration-receipt-', suffix='.tmp'
    )
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write('\n'.join(lines))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, receipt)
    finally:
        Path(temporary_name).unlink(missing_ok=True)
    return receipt
```

### 3.6 Core Migration and Profile Functions
```python
_IN_PROCESS_LOCK = threading.RLock()


def ensure_migrated(base_dir: Optional[Path] = None) -> Tuple[bool, Optional[Path]]:
    """Non-destructively migrate legacy FoundryMonitor profile to ShadowState.

    Returns:
        (migrated, receipt_path):
            (True, path) if migration ran and receipt was created.
            (False, path) if receipt already exists (idempotent fast-path).
            (False, None) if legacy directory does not exist.
    """
    base = Path(base_dir) if base_dir is not None else _local_appdata()
    dest = base / PROFILE_DIR_NAME
    legacy = base / LEGACY_PROFILE_DIR_NAME
    receipt = dest / MIGRATION_RECEIPT_NAME

    # Fast-path check without acquiring cross-process lock if receipt already exists
    if receipt.exists():
        return False, receipt

    # Security check on legacy directory itself
    if _is_linked(legacy):
        raise ValueError(
            'Legacy profile migration does not follow linked directories. '
            'The existing data was preserved.'
        )

    if not legacy.is_dir():
        dest.mkdir(parents=True, exist_ok=True)
        return False, None

    base.mkdir(parents=True, exist_ok=True)
    lock_path = base / MIGRATION_LOCK_NAME

    with _IN_PROCESS_LOCK:
        with FileLock(str(lock_path), timeout=10):
            # Double-check inside lock
            if receipt.exists():
                return False, receipt
            if not legacy.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                return False, None

            # Pre-flight security scan across entire legacy tree before copying any file
            source_files: List[Path] = []
            for root, dirs, files in os.walk(legacy, followlinks=False):
                root_path = Path(root)
                if _is_linked(root_path):
                    raise ValueError(
                        'Legacy profile migration does not follow linked directories. '
                        'The existing data was preserved.'
                    )
                for d in dirs:
                    dir_path = root_path / d
                    if _is_linked(dir_path):
                        raise ValueError(
                            'Legacy profile migration found linked data. '
                            'The existing data was preserved; no migration completion was recorded.'
                        )
                for f in files:
                    file_path = root_path / f
                    if _is_linked(file_path):
                        raise ValueError(
                            'Legacy profile migration found linked data. '
                            'The existing data was preserved; no migration completion was recorded.'
                        )
                    source_files.append(file_path)

            dest.mkdir(parents=True, exist_ok=True)
            files_copied = 0
            total_bytes = 0
            hashes: List[Tuple[str, str]] = []

            for src in source_files:
                rel = src.relative_to(legacy)
                out = dest / rel
                if out.exists():
                    continue  # Non-destructive: never overwrite existing destination files

                digest = _copy_migration_file(src, out)
                if digest is None:
                    continue

                files_copied += 1
                try:
                    size = out.stat().st_size
                    total_bytes += size
                    if files_copied <= 500:
                        hashes.append((str(rel).replace('\\', '/'), digest))
                except Exception:
                    pass

            receipt_file = _write_migration_receipt(dest, legacy, files_copied, total_bytes, hashes)
            return True, receipt_file


def profile_dir(base_dir: Optional[Path] = None) -> Path:
    """Return the canonical Shadow State profile directory (%LOCALAPPDATA%/ShadowState).

    Ensures legacy migration check has run and the directory exists.
    """
    ensure_migrated(base_dir=base_dir)
    base = Path(base_dir) if base_dir is not None else _local_appdata()
    dest = base / PROFILE_DIR_NAME
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def preference_path(base_dir: Optional[Path] = None) -> Path:
    """Return the path to Shadow State preferences.json."""
    return profile_dir(base_dir=base_dir) / PREFERENCES_FILE_NAME


def action_journal_path(base_dir: Optional[Path] = None) -> Path:
    """Return the path to Shadow State actions.jsonl."""
    return profile_dir(base_dir=base_dir) / ACTION_JOURNAL_FILE_NAME


def session_journal_path(base_dir: Optional[Path] = None) -> Path:
    """Return the path to Shadow State session-events.jsonl."""
    return profile_dir(base_dir=base_dir) / SESSION_JOURNAL_FILE_NAME
```

---

## 4. Proposed Refactoring for Callers

### 4.1 `foundry_monitor/preferences.py`
In `foundry_monitor/preferences.py:18–20`:
```python
# Before:
def preference_path():
    return Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local')) / 'FoundryMonitor/preferences.json'

# After:
def preference_path():
    from foundry_monitor.profile import preference_path as _pref_path
    return _pref_path()
```

### 4.2 `foundry_monitor/window.py`
In `foundry_monitor/window.py:44`:
```python
# Before:
self.profile = Path(profile_dir or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor')

# After:
from foundry_monitor.profile import profile_dir as _profile_dir
self.profile = Path(profile_dir) if profile_dir else _profile_dir()
```

### 4.3 `foundry_monitor/process_panel.py`
In `foundry_monitor/process_panel.py:156`:
```python
# Before:
self.journal = Path(journal) if journal else Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/actions.jsonl'

# After:
from foundry_monitor.profile import action_journal_path as _action_journal_path
self.journal = Path(journal) if journal else _action_journal_path()
```

### 4.4 `foundry_monitor/service_control.py`
In `foundry_monitor/service_control.py:26–27`:
```python
# Before:
def default_journal():
    return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'FoundryMonitor' / 'actions.jsonl'

# After:
def default_journal():
    from foundry_monitor.profile import action_journal_path as _action_journal_path
    return _action_journal_path()
```

### 4.5 `foundry_monitor/session_journal.py`
In `foundry_monitor/session_journal.py:205`:
```python
# Before:
self.path = Path(path or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor/session-events.jsonl')

# After:
from foundry_monitor.profile import session_journal_path as _session_journal_path
self.path = Path(path or _session_journal_path())
```

---

## 5. Test Suite Specification (`tests/test_monitor_profile_migration.py`)

The test suite must cover exactly 6 scenarios:

1. **Scenario 1: Clean Install**
   - Given: `%LOCALAPPDATA%/FoundryMonitor` does not exist.
   - When: `ensure_migrated()` and `profile_dir()` are called.
   - Then: `ensure_migrated()` returns `(False, None)`. `profile_dir()` creates `%LOCALAPPDATA%/ShadowState` and returns it. No `migration_receipt.txt` is written.

2. **Scenario 2: Standard Upgrade**
   - Given: `%LOCALAPPDATA%/FoundryMonitor` contains `preferences.json`, `actions.jsonl`, and nested subdirectories.
   - When: `ensure_migrated()` runs.
   - Then: Returns `(True, receipt_path)`. `migration_receipt.txt` exists and contains correct headers, file counts, and SHA-256 prefixes. Destination files have identical bytes and preserved `copystat` timestamps. Legacy directory and files remain completely intact and untouched.

3. **Scenario 3: Idempotent Fast Path**
   - Given: Successful migration already completed and `migration_receipt.txt` exists in `%LOCALAPPDATA%/ShadowState`.
   - When: `ensure_migrated()` is called again.
   - Then: Returns `(False, receipt_path)` immediately. Files in `%LOCALAPPDATA%/ShadowState` are not re-copied or touched. Execution time is under 5 ms.

4. **Scenario 4: Non-Destructive Merge**
   - Given: Both `%LOCALAPPDATA%/FoundryMonitor` and `%LOCALAPPDATA%/ShadowState` exist. `preferences.json` exists in both with different contents. A unique file `legacy_only.txt` exists only in FoundryMonitor.
   - When: `ensure_migrated()` runs.
   - Then: Existing `preferences.json` in ShadowState is NOT overwritten (destination wins). `legacy_only.txt` is copied. Legacy files remain untouched. `migration_receipt.txt` is created.

5. **Scenario 5: Symlink and Junction Rejection**
   - Given: Either `%LOCALAPPDATA%/FoundryMonitor` itself is a symlink/junction, or contains a subfolder/file that is a symlink or junction.
   - When: `ensure_migrated()` runs.
   - Then: Raises `ValueError` with clear message (`Legacy profile migration does not follow linked directories...` or `Legacy profile migration found linked data...`). No files are copied, no receipt is written, legacy data remains untouched.

6. **Scenario 6: Corrupted Recovery / Mid-Flight Mutation**
   - Given: A legacy file changes hash mid-copy (simulated via monkeypatch or file mutation during copy).
   - When: `_copy_migration_file()` runs.
   - Then: Raises `OSError`. Staged `.tmp` file is unlinked. Target destination file is not created/published. No `migration_receipt.txt` is written. Subsequent retry after corruption resolves successfully migrates.

---

## 6. Caveats

1. **Junction testing on non-Windows/CI**:
   `Path.is_junction()` is available in Python 3.12+ across Windows. For platforms or environments without junction support, mocking `is_junction` via monkeypatching `pathlib.Path.is_junction` or `os.path.isjunction` allows robust automated verification.
2. **Read-Only Investigation Constraint**:
   Per mission rules, no codebase files were modified. The proposed implementations and diffs are ready for the Implementer subagent.

---

## 7. Conclusion

The architectural design for `foundry_monitor/profile.py` cleanly addresses all requirements of Milestone 1 (R3):
- Centralizes profile resolution to `%LOCALAPPDATA%/ShadowState`.
- Provides atomic, transactional, non-destructive migration with SHA-256 pre/post verification.
- Rejects symlinks and junctions cleanly via pre-flight scan.
- Guarantees fast-path idempotency via `migration_receipt.txt` and cross-process locking.
- Unifies path resolution across all 5 existing callers without breaking existing signatures.
- Prepares 6 comprehensive test scenarios that integrate seamlessly into the 487-test suite.

---

## 8. Verification Method

To verify these findings and design independently:

1. **Inspect Reference Code**:
   `Get-Content c:\Users\KickA\Final Zero\brand.py | Select-String -Pattern "migrate_legacy_data" -Context 0,50`
2. **Inspect Caller Implementations**:
   - `foundry_monitor/preferences.py:18`
   - `foundry_monitor/window.py:44`
   - `foundry_monitor/process_panel.py:156`
   - `foundry_monitor/service_control.py:26`
   - `foundry_monitor/session_journal.py:205`
3. **Verify Baseline Test Suite**:
   ```powershell
   $env:PYTHONPATH=".."
   python -m pytest ((Get-ChildItem ../tests/test_monitor_*.py).FullName) -q
   ```
   Expected: `487 passed, 1 skipped`.
4. **Invalidation Conditions**:
   - If `brand.py` reference implementation is removed or modified.
   - If any caller requires non-standard profile paths outside `%LOCALAPPDATA%`.

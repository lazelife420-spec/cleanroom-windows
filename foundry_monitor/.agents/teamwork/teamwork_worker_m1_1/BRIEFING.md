# BRIEFING — 2026-11-14T21:42:00Z

## Mission
Implement Milestone 1 (Profile Migration & Backward Compatibility) of Shadow State qualification for Foundry Monitor: create `foundry_monitor/profile.py`, refactor caller modules to use centralized profile resolution, and create comprehensive test suite `tests/test_monitor_profile_migration.py`.

## 🔒 My Identity
- Archetype: worker
- Roles: implementer, qa, specialist
- Working directory: c:\Users\KickA\Final Zero\foundry_monitor
- State folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_worker_m1_1
- Original parent: 2feab5cd-7578-406f-bf8e-6213ddfca0f9
- Milestone: Milestone 1 - Profile Migration & Backward Compatibility

## 🔒 Key Constraints
- DO NOT CHEAT: genuine implementations only, no hardcoded test values, no dummy facades.
- Exclusively owned files for modification/creation:
  - `foundry_monitor/profile.py` (New module)
  - `foundry_monitor/preferences.py`
  - `foundry_monitor/window.py`
  - `foundry_monitor/process_panel.py`
  - `foundry_monitor/service_control.py`
  - `foundry_monitor/session_journal.py`
  - `foundry_monitor/system_panel.py`
  - `tests/test_monitor_profile_migration.py` (New test file)
- DO NOT MODIFY ANY OTHER CODEBASE FILES.
- Symlink / NTFS junction safety: abort with ValueError on traversal, do not follow symlinks/junctions.
- Atomic copy staging with tempfile, shutil.copyfile, copystat, fsync, SHA-256 pre/post check.
- Non-destructive migration: never overwrite existing destination files, never delete/mutate legacy files.
- Structured migration_receipt.txt with file count, byte size, SHA-256 digests, Proof Foundry publisher metadata.
- Idempotency via receipt check + cross-process FileLock + threading lock.
- Clean backward compatibility for all callers with default delegation.

## Current Parent
- Conversation ID: 2feab5cd-7578-406f-bf8e-6213ddfca0f9
- Updated: not yet

## Task Summary
- **What to build**: Centralized profile manager `foundry_monitor/profile.py` that migrates legacy `%LOCALAPPDATA%/FoundryMonitor` to `%LOCALAPPDATA%/ShadowState` safely, atomic file copying, receipt logging, and update callers to delegate while maintaining overrides. Comprehensive pytest test suite.
- **Success criteria**: All 6 migration scenarios tested and passing (14 unit tests), full monitor unit test suite passing with 0 regressions (501 passed, 1 skipped).
- **Interface contracts**: `sub_orch_m1/SCOPE.md`, Explorer handoffs (1, 2, 3).
- **Code layout**: `PROJECT.md`

## Key Decisions Made
- Implemented `foundry_monitor/profile.py` with `_is_linked()` covering `Path.is_symlink()`, `Path.is_junction()`, and `os.path.isjunction()` with pre-flight traversal check to guarantee atomic refusal.
- Implemented `_copy_migration_file()` with atomic staging via `mkstemp`, `fsync`, `copystat`, SHA-256 pre/post integrity check, and OS-native non-overwriting atomic publication (`os.rename` on Windows).
- Refactored `preferences.py`, `window.py`, `process_panel.py`, `service_control.py`, `session_journal.py`, and `system_panel.py` to delegate to `profile.py` functions by default while fully honoring constructor argument overrides.
- Created `tests/test_monitor_profile_migration.py` with 14 comprehensive test cases covering clean install, standard upgrade, idempotency, non-destructive merge, symlink and NTFS junction refusal (both top-level and nested), corrupted mid-copy abort with temp file cleanup and retryability, and caller integration.

## Artifact Index
- `.agents/teamwork/teamwork_worker_m1_1/DISPATCH.md` — Worker assignment and instructions
- `.agents/teamwork/teamwork_worker_m1_1/progress.md` — Execution progress log
- `.agents/teamwork/teamwork_worker_m1_1/handoff.md` — Final handoff report
- `foundry_monitor/profile.py` — New centralized profile manager module
- `tests/test_monitor_profile_migration.py` — New test suite (14 tests)

## Change Tracker
- **Files modified**:
  - `foundry_monitor/profile.py`: Created new module for profile path resolution and atomic migration.
  - `foundry_monitor/preferences.py`: Delegated `preference_path()` to `profile.preference_path()`.
  - `foundry_monitor/window.py`: Delegated default `self.profile` to `profile.profile_dir()`.
  - `foundry_monitor/process_panel.py`: Delegated default `self.journal` to `profile.action_journal_path()`.
  - `foundry_monitor/service_control.py`: Delegated `default_journal()` to `profile.action_journal_path()`.
  - `foundry_monitor/session_journal.py`: Delegated default `self.path` to `profile.session_journal_path()`.
  - `foundry_monitor/system_panel.py`: Aligned default session journal path with `profile.session_journal_path()`.
  - `tests/test_monitor_profile_migration.py`: Created 14 unit tests covering 6 migration scenarios and caller defaults.
- **Build status**: All py_compile passed. Pytest: 501 passed, 1 skipped in 33.09s.
- **Pending issues**: None

## Quality Status
- **Build/test result**: 501 passed, 1 skipped, 0 failures, 0 regressions.
- **Lint status**: Clean (all files byte-compiled and executed without syntax or type errors).
- **Tests added/modified**: `tests/test_monitor_profile_migration.py` (14 new tests added).

## Loaded Skills
- None requested in dispatch

# Scope: Milestone 1 - Profile Migration & Backward Compatibility

## Architecture
Milestone 1 establishes a centralized profile and state management subsystem for Shadow State (`foundry_monitor/profile.py`).
It migrates legacy user profiles from `%LOCALAPPDATA%/FoundryMonitor` to `%LOCALAPPDATA%/ShadowState` safely, atomically, non-destructively, and idempotently.

Existing callers in the codebase that currently construct hardcoded `%LOCALAPPDATA%/FoundryMonitor` paths will be refactored to use `foundry_monitor/profile.py`:
- `foundry_monitor/preferences.py`
- `foundry_monitor/window.py`
- `foundry_monitor/process_panel.py`
- `foundry_monitor/service_control.py`
- `foundry_monitor/session_journal.py`

## Feature Inventory
| # | Feature | Description | Milestone | Source |
|---|---------|-------------|-----------|--------|
| 46 | Seamless Profile Migration | Recognition and safe migration of `%LOCALAPPDATA%/FoundryMonitor` to `%LOCALAPPDATA%/ShadowState` | M1 | survey |

## Sub-Tasks
| # | Task | Scope | Status |
|---|------|-------|--------|
| 1 | Implementation of `foundry_monitor/profile.py` | Centralized profile directory resolution, atomic non-destructive migration, SHA-256 pre/post verification, symlink/junction rejection, copystat timestamp preservation, migration receipt logging, idempotent fast path | PLANNED |
| 2 | Refactoring of Callers | Update `preferences.py`, `window.py`, `process_panel.py`, `service_control.py`, and `session_journal.py` to import and use `profile.py` helpers | PLANNED |
| 3 | Test Suite `test_monitor_profile_migration.py` | 6 comprehensive test scenarios (Clean install, standard upgrade, idempotency, non-destructive merge, symlink rejection, corrupted recovery) | PLANNED |
| 4 | Verification & Zero Regressions | Full unit test suite (488+ tests) passes with 0 regressions, clean smoke check | PLANNED |

## Interface Contracts
### Profile Manager Subsystem (`foundry_monitor/profile.py`)
- `profile_dir() -> Path`:
  - Returns canonical path `%LOCALAPPDATA%/ShadowState`.
  - Ensures migration check has executed.
  - Ensures directory exists.
- `ensure_migrated(base_dir: Optional[Path] = None) -> Tuple[bool, Optional[Path]]`:
  - Non-destructively migrates legacy data from `base_dir / 'FoundryMonitor'` to `base_dir / 'ShadowState'`.
  - If `migration_receipt.txt` exists in target directory, returns `(False, receipt_path)` immediately (idempotent).
  - If legacy directory does not exist, returns `(False, None)`.
  - If legacy directory or any item within is a symlink or junction, aborts without traversal.
  - Copies files using atomic temporary files (`.tmp`), computes and verifies pre- and post-copy SHA-256 digests.
  - Preserves modification timestamps (`copystat`).
  - Does NOT overwrite files that already exist in destination.
  - Writes structured `migration_receipt.txt` on successful migration.
  - Legacy directory is retained as an immutable backup (never deleted or mutated).
- `preference_path() -> Path`:
  - Returns `profile_dir() / 'preferences.json'`.
- `action_journal_path() -> Path`:
  - Returns `profile_dir() / 'actions.jsonl'`.
- `session_journal_path() -> Path`:
  - Returns `profile_dir() / 'session-events.jsonl'`.

## Acceptance Criteria
1. `foundry_monitor/profile.py` implemented matching all contract specifications.
2. Callers cleanly refactored without breaking existing parameter signatures (e.g. custom paths or profiles passed to constructors remain supported).
3. `tests/test_monitor_profile_migration.py` passes all 6 scenarios.
4. All existing 488 unit tests pass with 0 regressions.
5. All reviews, adversarial challenges, and forensic integrity audit pass CLEAN.

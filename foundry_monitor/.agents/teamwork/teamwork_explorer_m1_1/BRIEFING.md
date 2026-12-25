# BRIEFING — 2026-11-14T21:28:00Z

## Mission
Analyze profile migration implementation requirements for `foundry_monitor/profile.py` and formulate the precise architectural design.

## 🔒 My Identity
- Archetype: explorer
- Roles: investigation, synthesis
- Working directory: c:\Users\KickA\Final Zero\foundry_monitor
- State folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_1
- Original parent: 2feab5cd-7578-406f-bf8e-6213ddfca0f9
- Milestone: Milestone 1 (Profile Migration & Backward Compatibility)

## 🔒 Key Constraints
- Read-only investigation — do NOT implement
- Analyze profile migration implementation requirements for `foundry_monitor/profile.py`
- Do not write source code or modify codebase files
- Output handoff report to `handoff.md` in state folder

## Current Parent
- Conversation ID: 2feab5cd-7578-406f-bf8e-6213ddfca0f9
- Updated: not yet

## Investigation State
- **Explored paths**:
  - `ORIGINAL_REQUEST.md`, `sub_orch_m1/SCOPE.md`, `PROJECT.md`
  - `brand.py` (lines 80-210) reference migration implementation in Final Zero
  - `foundry_monitor/preferences.py` (lines 1-88) path resolution, load, save
  - `foundry_monitor/window.py` (lines 35-60) profile dir initialization
  - `foundry_monitor/process_panel.py` (lines 150-168) journal path default
  - `foundry_monitor/service_control.py` (lines 20-45) `default_journal()`
  - `foundry_monitor/session_journal.py` (lines 195-220) session journal path default
  - `foundry_monitor/dumps.py`, `activity.py`, `app.py`
  - `tests/test_brand.py`, `tests/test_scan_traversal_safety.py`
  - Pytest baseline: 487 passed, 1 skipped in 31.12s
- **Key findings**:
  - Reference implementation in `brand.py` uses temp file staging in target parent dir, `shutil.copyfile`, `shutil.copystat`, `os.fsync`, SHA-256 pre/post comparison, and atomic `os.rename` (NT) / `os.link` (POSIX) to prevent overwriting.
  - Multi-tier symlink/junction detection via `path.is_symlink()`, `getattr(path, 'is_junction')`, `os.path.isjunction` prevents traversal attacks.
  - Pre-flight scanning prevents partial copying when symlink/junction is discovered nested in the tree.
  - All 5 callers identified in SCOPE.md currently hardcode `%LOCALAPPDATA%/FoundryMonitor` or have divergent fallback paths. Refactoring them to delegate to `profile.py` guarantees unified profile resolution.
  - Concurrency safety can be achieved via `filelock.FileLock` matching existing patterns in `foundry_monitor`.
- **Unexplored areas**: None for M1 profile migration scope.

## Key Decisions Made
- Fully specified `foundry_monitor/profile.py` architecture, signatures, and contracts.
- Designed receipt format strictly adhering to The Proof Foundry publisher anchor and Shadow State product identity.
- Formulated 6 comprehensive test scenarios for `tests/test_monitor_profile_migration.py`.

## Artifact Index
- DISPATCH.md — incoming dispatch message
- BRIEFING.md — persistent working memory
- progress.md — liveness heartbeat
- handoff.md — comprehensive analysis and architectural design report

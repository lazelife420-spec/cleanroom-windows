# BRIEFING — 2026-11-14T21:29:00Z

## Mission
Analyze all existing caller sites and modules in `foundry_monitor` referencing profile paths, `FoundryMonitor`, or local appdata for Milestone 1 (Profile Migration & Backward Compatibility).

## 🔒 My Identity
- Archetype: Teamwork explorer
- Roles: Read-only investigator, synthesizer
- Working directory: c:\Users\KickA\Final Zero\foundry_monitor
- State folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_m1_2
- Original parent: 2feab5cd-7578-406f-bf8e-6213ddfca0f9
- Milestone: Milestone 1 (Profile Migration & Backward Compatibility)

## 🔒 Key Constraints
- Read-only investigation — do NOT implement or modify codebase files
- Write reports and state files only to `.agents/teamwork/teamwork_explorer_m1_2/`
- Credential stores: never read, print, copy, search or upload
- Deliver findings via handoff.md and notify parent via send_message

## Current Parent
- Conversation ID: 2feab5cd-7578-406f-bf8e-6213ddfca0f9
- Updated: 2026-11-14T21:29:00Z

## Investigation State
- **Explored paths**:
  - `foundry_monitor/preferences.py`
  - `foundry_monitor/window.py`
  - `foundry_monitor/process_panel.py`
  - `foundry_monitor/service_control.py`
  - `foundry_monitor/session_journal.py`
  - Additional modules: `system_panel.py`, `diagnostics_panel.py`, `activity.py`, `app.py`, `qa.py`, `tray.py`, `process_tools.py`, `runtime_gate.py`
  - Tests: `tests/test_monitor_*.py` (487 passing, 1 skipped)
- **Key findings**:
  - Hardcoded `%LOCALAPPDATA%/FoundryMonitor` paths exist in 5 primary files: `preferences.py:19`, `window.py:44`, `process_panel.py:156`, `service_control.py:27`, `session_journal.py:205`.
  - Secondary callers: `system_panel.py:300` passes `profile / 'sessions.jsonl'` if profile exists; should use `profile / 'session-events.jsonl'` or `session_journal_path()`.
  - Tests across `test_monitor_window.py` rely heavily on `MonitorWindow(profile_dir=tmp_path)`. Retaining custom parameter overrides is strictly necessary for zero test regressions.
  - Full refactoring plan designed with backward compatibility guarantees.
- **Unexplored areas**: None; all callers and tests analyzed.

## Key Decisions Made
- All callers refactored to delegate to `foundry_monitor.profile` while preserving existing public function signatures and parameter defaults.
- Retain existing custom parameter acceptance (`profile_dir`, `journal`, `path`, `prefs_path`) across all classes and functions.

## Artifact Index
- `.agents/teamwork/teamwork_explorer_m1_2/DISPATCH.md` — Incoming dispatch log
- `.agents/teamwork/teamwork_explorer_m1_2/BRIEFING.md` — Working memory
- `.agents/teamwork/teamwork_explorer_m1_2/progress.md` — Liveness heartbeat
- `.agents/teamwork/teamwork_explorer_m1_2/handoff.md` — Complete 5-component handoff report

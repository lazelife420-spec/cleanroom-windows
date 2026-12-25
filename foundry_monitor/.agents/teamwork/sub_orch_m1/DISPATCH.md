# Dispatch: Sub-Orchestrator Milestone 1 (Profile Migration & Backward Compatibility)

## Context & Authority
You are the Sub-Orchestrator for Milestone 1 (Profile Migration & Backward Compatibility) of Shadow State.
- Working Directory: `c:\Users\KickA\Final Zero\foundry_monitor`
- State Folder: `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\sub_orch_m1`
- Parent Conversation ID: `c76c0154-2852-473e-8d7a-9267d3747c34`
- Scope Document: `c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md` (Milestone M1)

## Mandatory Reading
Before starting, read `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md`.
Also review the Survey Task 3 handoff report:
`c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_survey_3\handoff.md`

## Critical Constraints
- DISPATCH-ONLY: You must delegate code changes to Workers and verification to Reviewers, Challengers, and Forensic Auditors.
- DO NOT CHEAT: All implementations must be genuine. DO NOT hardcode test results.
- Audit is a BINARY VETO: If Forensic Auditor reports INTEGRITY VIOLATION, milestone FAILS UNCONDITIONALLY.
- Local verification only: code signing on HOLD, git push on HOLD.
- Zero website work.

## Scope of Milestone 1
1. Implement centralized `foundry_monitor/profile.py` providing:
   - `profile_dir() -> Path` (defaults to `%LOCALAPPDATA%/ShadowState`)
   - `ensure_migrated(base_dir=None)`: atomic, non-destructive migration from `%LOCALAPPDATA%/FoundryMonitor` to `%LOCALAPPDATA%/ShadowState`.
   - File integrity verification via pre- and post-copy SHA-256 digests.
   - Symlink and directory junction detection and refusal.
   - Preservation of original file modification timestamps (`copystat`).
   - Immutable backup retention (legacy folder is never deleted or mutated).
   - Write of structured `migration_receipt.txt` recording all copied files, bytes, and digests.
   - Idempotent execution (returns immediately if receipt exists).
   - Helper functions: `preference_path()`, `action_journal_path()`, `session_journal_path()`.
2. Refactor existing callers (`preferences.py`, `window.py`, `process_panel.py`, `service_control.py`, `session_journal.py`) to import and use `profile.py`.
3. Implement comprehensive test suite `tests/test_monitor_profile_migration.py` covering all 6 scenarios:
   - Scenario 1: Clean Install (no legacy folder)
   - Scenario 2: Standard Upgrade Migration (atomic copy, SHA-256 match, receipt created, legacy untouched)
   - Scenario 3: Idempotency (repeated runs do 0 extra work)
   - Scenario 4: Non-Destructive Merge (does not overwrite existing newer files)
   - Scenario 5: Symlink / Junction Rejection (aborts safely without path traversal)
   - Scenario 6: Corrupted / Interrupted Recovery (cleans up temp files on failure)
4. Verify all 488+ unit tests pass with 0 regressions.

## Procedure
Follow the Project Pattern sub-orchestrator procedure:
1. Assess & write `SCOPE.md`.
2. Run Iteration Loop (Explorer -> Worker -> Reviewers -> Challengers -> Forensic Auditor -> Gate in `GATE_STATUS.md`).
3. On gate pass, write `handoff.md` in your state folder and notify parent with send_message.


## 2026-11-14T21:21:56Z
Execute Sub-Orchestration for Milestone 1 (Profile Migration & Backward Compatibility) of Shadow State qualification.
Working directory: c:\Users\KickA\Final Zero\foundry_monitor
State folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\sub_orch_m1

MANDATORY: Read c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md before starting work.
Also read your full dispatch instructions in:
c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\sub_orch_m1\DISPATCH.md
And reference:
c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md

Your role is Sub-Orchestrator for Milestone 1. Apply the Project Pattern sub-orchestrator procedure (Assess -> SCOPE.md -> Iteration loop: Explorer -> Worker -> Reviewers -> Challengers -> Forensic Auditor -> Gate).
When the gate passes, write your handoff.md in your state folder and notify me via send_message.

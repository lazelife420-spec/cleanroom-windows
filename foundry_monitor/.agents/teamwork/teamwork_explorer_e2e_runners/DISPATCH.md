# Dispatch: E2E Test Runners Explorer

## Context
You are an Explorer investigating the test runners and execution environment for Shadow State.
- Working Directory: `c:\Users\KickA\Final Zero\foundry_monitor`
- State Folder: `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_e2e_runners`

## Mandatory Reading
- Read `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md`
- Read `c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md`

## Mission
Investigate and document all test runners and verification scripts:
1. Unit test runner: Examine `tests/` directory (28+ modules). How is pytest invoked in this environment (virtualenv, python path, command line)? What test fixtures and dependencies are used?
2. Packaged smoke check runner: Examine `scripts/` (e.g. `scripts/run_smoke_checks.py`, `scripts/test_packaging.py`, or similar). How are the 61/61 smoke assertions executed against `dist\ShadowState\ShadowState.exe`?
3. Profile migration test runner: Examine `tests/test_monitor_profile_migration.py` and profile migration scenarios (M1-M6).
4. Any other validation scripts (lint, typing, asset verification, receipt verification).

## Deliverable
Write your findings to `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_e2e_runners\handoff.md`.
Include:
- Verified test runner commands with exact syntax and flags
- Expected pass/fail semantics and exit codes
- Prerequisites/environment variables
- Summary of test targets
Notify parent upon completion via `send_message`.

# Dispatch: E2E Remediation Worker (Iteration 2)

## 2026-11-14T21:45:20Z

## Context & Authority
You are the Remediation Worker for the Shadow State E2E Testing Track (Iteration 2).
- Working Directory: `c:\Users\KickA\Final Zero\foundry_monitor`
- Repository Root: `c:\Users\KickA\Final Zero`
- State Folder: `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_worker_e2e_remediation`

## Mandatory Reading
- Read `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md`
- Read `c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md`
- Read Reviewer 2 Handoff: `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_reviewer_e2e_2\handoff.md`
- Read Challenger 2 Handoff: `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_challenger_e2e_2\handoff.md`

## MANDATORY INTEGRITY WARNING
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A teamwork_auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

## Remediation Tasks
1. **Protected Process Immunity (`foundry_monitor/backend.py`)**:
   - In `terminate_process()`, add explicit name-based immunity for core Windows system processes:
     `IMMUNE_PROCESS_NAMES = {'csrss.exe', 'smss.exe', 'lsass.exe', 'services.exe', 'wininit.exe'}`.
     If the target process executable name matches (case-insensitive) or PID <= 4, refuse termination with ValueError.
   - Add unit tests in `tests/test_monitor_backend.py` verifying that `terminate_process` refuses `csrss.exe`, `smss.exe`, `lsass.exe`, and `services.exe` even if `critical_check` returns `False`.

2. **Performance History CSV Formula Neutralization (`foundry_monitor/performance.py`)**:
   - In `export_history(history, path)`, sanitize dict values with `cell()` from `foundry_monitor.recording` (or `foundry_monitor.process_model`) before writing rows to CSV, neutralizing `=+-@` formula injection.
   - Add/update unit test in `tests/test_monitor_performance.py` verifying that formula injection characters in performance history fields are escaped with `'`.

3. **Profile Migration Destination Junction Refusal (`foundry_monitor/profile.py`)**:
   - In `ensure_migrated()`, add check: `if _is_linked(dest): raise ValueError(f"Refusing to migrate to linked destination directory: {dest}")`.
   - Add test in `tests/test_monitor_profile_migration.py` verifying that an existing junction/symlink at `dest` is rejected.

4. **Brand Governance Automated Test (`tests/test_monitor_window.py`)**:
   - Add test case asserting:
     - `window.windowTitle() == "Shadow State — The Proof Foundry"`
     - `MakerPlaque` widget exists in `window.statusBar()` with `"THE PROOF FOUNDRY"` text.

5. **Packaging Script Parity (`scripts/verify_monitor_package.py`)**:
   - Update `scripts/verify_monitor_package.py` to accept `--product-name "Shadow State"` and `--company-name "The Proof Foundry"` (or make them default when `--executable dist/ShadowState/ShadowState.exe` is provided).

6. **Update `TEST_INFRA.md` & `TEST_READY.md`**:
   - Update `TEST_INFRA.md` and `TEST_READY.md` (and their root mirrors) to reflect:
     - 502+ tests across 29 modules + 43 challenger assertions in `test_challenger_e2e.py` = 545+ tests.
     - Feature 46 (Profile Migration) marked QUALIFIED / COMPLETE with 14/14 tests passing.
     - Gate 4 packaging verifier status clearly documented.

7. **Execute Verification**:
   - Run unit test runner: `& "C:\Python313\python.exe" -m pytest (Get-ChildItem tests\test_monitor_*.py) tests/test_challenger_e2e.py -q`
   - Run packaged smoke runner: `powershell -File scripts\verify_monitor_smoke.ps1 -Executable dist\ShadowState\ShadowState.exe`
   - Confirm 0 failures, 0 regressions.

8. **Deliver Handoff**:
   - Write report to `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_worker_e2e_remediation\handoff.md` and notify parent via `send_message`.


## 2026-11-14T21:55:31Z
**Context**: E2E Remediation Worker progress check
**Content**: Safety timer fired. Checking on current status of tasks (backend.py, performance.py, profile.py, test_monitor_window.py, scripts/verify_monitor_package.py, and doc updates).
**Action**: Please provide a brief status update on your progress.

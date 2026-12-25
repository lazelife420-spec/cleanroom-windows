# Dispatch: Test Infrastructure & Test Ready Publisher

## Context & Authority
You are the Test Writer / Worker responsible for publishing the E2E Test Infrastructure (`TEST_INFRA.md`) and Test Ready declaration (`TEST_READY.md`) for Shadow State (Windows Process & System Inspector).
- Working Directory: `c:\Users\KickA\Final Zero\foundry_monitor`
- Repository Root: `c:\Users\KickA\Final Zero`
- State Folder: `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_worker_test_infra`

## Mandatory Reading
- Read `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md`
- Read `c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md`
- Read Explorer Handoff: `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_e2e_runners\handoff.md`
- Read Explorer Handoff: `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_e2e_coverage\handoff.md`

## MANDATORY INTEGRITY WARNING
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A teamwork_auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

## Mission
1. Create `TEST_INFRA.md` at `c:\Users\KickA\Final Zero\foundry_monitor\TEST_INFRA.md` (and copy/mirror to `c:\Users\KickA\Final Zero\TEST_INFRA.md`).
   Include:
   - Test Philosophy: Opaque-box, requirement-driven, 4-tier methodology (Category-Partition, Boundary Value Analysis, Pairwise Combinatorial Testing, Real-World Workload Testing).
   - Complete Feature Inventory table mapping all 46 features from `PROJECT.md` across Tier 1, Tier 2, Tier 3, and Tier 4.
   - Test Architecture: Python environment (`C:\Python313\python.exe`, Python 3.13.2, pytest 9.2.0), PySide6 headless configuration (`$env:QT_QPA_PLATFORM="offscreen"`), and directory layout.
   - Verified Test Runners:
     - Unit Test Runner: `& "C:\Python313\python.exe" -m pytest (Get-ChildItem tests\test_monitor_*.py) -q` (488 tests, 487 passed, 1 skipped, 0 failures).
     - Packaged Smoke Check Runner: `powershell -File scripts\verify_monitor_smoke.ps1 -Executable dist\ShadowState\ShadowState.exe` (61/61 assertions, exit code 0).
     - Profile Migration Test Runner: `& "C:\Python313\python.exe" -m pytest tests/test_monitor_profile_migration.py -v` (6 scenarios M1-M6).
     - Brand Assets Generator: `& "C:\Python313\python.exe" scripts/generate_shadow_state_icons.py`.
     - Packaging Verification: `& "C:\Python313\python.exe" scripts/verify_monitor_package.py`.
   - Real-World Application Scenarios (Tier 4): Detail at least 5 realistic application-level scenarios (e.g. Rogue Process Triage & Termination, Heavy I/O & CPU Bottleneck Analysis, Sockets & Handle Leak Investigation, Multi-Slot Tray Monitoring & Alerting, Seamless Profile Migration).
   - Coverage Thresholds and minimum counts per tier.

2. Create `TEST_READY.md` at `c:\Users\KickA\Final Zero\foundry_monitor\TEST_READY.md` (and copy/mirror to `c:\Users\KickA\Final Zero\TEST_READY.md`).
   Include:
   - Test Runner Commands with exact syntax and pass/fail semantics.
   - Coverage Summary table (Tiers 1-4 with test counts and descriptions).
   - Feature Checklist for all 46 features with checks across Tier 1, Tier 2, Tier 3, Tier 4.
   - Pass/Fail Qualification Gates:
     - Gate 1: Zero-Regression Unit Pass (488 collected, 0 failures).
     - Gate 2: Packaged Smoke Pass (61/61 assertions against `ShadowState.exe`).
     - Gate 3: Profile Migration Pass (6/6 scenarios M1-M6 with digest verification).
     - Gate 4: Packaging and Surface Verification.

3. Verify Live Execution:
   - Execute the test runners to confirm live results match documentation.

4. Deliver Handoff:
   - Write comprehensive report to `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_worker_test_infra\handoff.md` and notify parent via `send_message`.

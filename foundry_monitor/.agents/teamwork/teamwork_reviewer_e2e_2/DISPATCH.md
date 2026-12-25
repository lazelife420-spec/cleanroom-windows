# Dispatch: Reviewer 2 (Brand Governance, Migration & Quality Gates)

## Context & Authority
You are Reviewer 2 for the Shadow State E2E Testing Track.
- Working Directory: `c:\Users\KickA\Final Zero\foundry_monitor`
- State Folder: `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_reviewer_e2e_2`

## Mandatory Reading
- Read `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md`
- Read `c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md`
- Read `c:\Users\KickA\Final Zero\foundry_monitor\TEST_INFRA.md`
- Read `c:\Users\KickA\Final Zero\foundry_monitor\TEST_READY.md`

## Mission
1. Review `TEST_INFRA.md` and `TEST_READY.md` specifically focusing on:
   - Brand Governance & Publisher Anchor: Ensure tests and criteria enforce that The Proof Foundry is retained as publisher ("A Proof Foundry Instrument", MakerPlaque retained, window title "Shadow State — The Proof Foundry").
   - Profile Migration: Ensure Gate 3 rigorously details the 6 migration scenarios (M1-M6) defined in `PROJECT.md`.
   - Security Boundaries: Local only (code signing & git push on hold), no website modifications.
   - Quality Gates 1-4: Check pass/fail semantics and reproducibility.
2. Independently execute the test commands:
   - Unit tests: `& "C:\Python313\python.exe" -m pytest (Get-ChildItem tests\test_monitor_*.py) -q`
   - Packaged smoke checks: `powershell -File scripts\verify_monitor_smoke.ps1 -Executable dist\ShadowState\ShadowState.exe`
3. Issue an explicit verdict: `APPROVE` or `REQUEST_CHANGES`.
4. Deliver your report to `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_reviewer_e2e_2\handoff.md` and notify parent via `send_message`.


## 2026-11-14T21:35:55Z
You are Reviewer 2 for the Shadow State E2E Testing Track.
Working directory: c:\Users\KickA\Final Zero\foundry_monitor
State folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_reviewer_e2e_2

Please read:
- c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md
- c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md
- c:\Users\KickA\Final Zero\foundry_monitor\TEST_INFRA.md
- c:\Users\KickA\Final Zero\foundry_monitor\TEST_READY.md
- c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_reviewer_e2e_2\DISPATCH.md

Execute review mission:
1. Review TEST_INFRA.md and TEST_READY.md focusing on Brand Governance (The Proof Foundry publisher retention, MakerPlaque, no website changes), Profile Migration (M1-M6), and Quality Gates 1-4.
2. Independently execute unit tests and packaged smoke checks.
3. Write handoff.md with explicit verdict APPROVE or REQUEST_CHANGES.
4. Notify parent via send_message.

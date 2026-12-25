# Dispatch: Test & Migration Explorer (Survey 3)

## Context & Objectives
You are dispatched as part of Phase 0 (Survey) for the full multi-agent teamwork verification, refinement, and qualification of Shadow State (Windows Process & System Inspector) to production readiness standards.

## Mandatory Reading
Before starting any work, you MUST read the original request file:
`c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md`

## Scope & Target Resources
1. Backward Compatibility and Safe Profile Migration (R3):
   - Investigate how settings and profile directories are located and loaded (e.g. `%LOCALAPPDATA%/FoundryMonitor` vs `%LOCALAPPDATA%/ShadowState`).
   - Identify existing migration logic, fallback mechanisms, and potential data corruption or configuration loss risks.
   - Propose clear verification scenarios for migration safety.
2. Automated Test Infrastructure & Verification Resources:
   - Investigate the 486 unit tests across 28 monitor modules (test locations, runners, commands, dependencies).
   - Investigate the 61/61 packaged smoke checks on compiled executable (`dist\ShadowState\ShadowState.exe` and `dist\ShadowState-Setup-0.3.2.exe`).
   - Examine `build/monitor/verified-artifacts-shadow-state-0.3.2.json` and verification scripts.
3. Build & Packaging Pipeline:
   - Identify build scripts, packaging configurations, and smoke test harnesses.

## Deliverables
Write your findings to:
`c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_survey_3\handoff.md`

Include:
- Profile migration architecture, current state, and verification plan
- Test runner map: exact commands to run unit tests and smoke checks
- Baseline health check assessment
- Recommended remediation/validation items


## 2026-11-14T21:12:23Z
Execute Survey Task 3: Test and Migration Exploration for Shadow State qualification.
Working directory: c:\Users\KickA\Final Zero\foundry_monitor
State folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_survey_3

MANDATORY: Read c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md before starting work.
Also read your full dispatch instructions in:
c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_survey_3\DISPATCH.md

Write your final findings to:
c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_survey_3\handoff.md
When finished, notify me via send_message with a brief summary and the path to your handoff report.


## 2026-11-14T21:17:10Z
CRITICAL OWNER DIRECTIVE RECEIVED:
The owner clarified: "i meant dont work on the website, proof foudnry has to be part of it".
1. Scope: Absolutely do NOT work on the website (proof-foundry-site). Focus 100% exclusively on the Shadow State Windows Process & System Inspector desktop application in foundry_monitor.
2. Brand Identity: The Proof Foundry MUST remain an integral part of Shadow State as its publisher and identity anchor! As specified in the governing dossier SHADOW_STATE_SPACE_PAGE.html:
   - Shadow State is "A Proof Foundry Instrument".
   - The canonical Proof Foundry MakerPlaque is retained in the status bar footer.
   - The window title is "Shadow State — The Proof Foundry".
   - Publisher / Company across application metadata, version resources, installer, and receipts is "The Proof Foundry".
ORIGINAL_REQUEST.md has been updated accordingly. Keep this in mind when checking tests, metadata, and packaging assertions.
Action: Incorporate this directive into your analysis and handoff report.

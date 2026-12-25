# Dispatch: Workspaces & UI Explorer (Survey 2)

## Context & Objectives
You are dispatched as part of Phase 0 (Survey) for the full multi-agent teamwork verification, refinement, and qualification of Shadow State (Windows Process & System Inspector) to production readiness standards.

## Mandatory Reading
Before starting any work, you MUST read the original request file:
`c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md`

## Scope & Target Resources
1. Investigate codebase structure and all 5 primary workspaces (R1):
   - Processes Workspace
   - Performance Workspace
   - System Tools Workspace
   - Diagnostics Workspace
   - Tray Workspace
2. UI Components & Assets:
   - Window titles, tooltips, status bar badge
   - Multi-res icon rendering from `assets/brand/` matching `shadow-state-provenance.json`
   - Maker plaque widget presence/removal
   - Any visual glitches, styling inconsistencies, hardcoded strings, brand leaks, or runtime exceptions
3. Read-only code exploration:
   - Map module locations, UI implementation files, entry points, and workspace view controllers/panels.
   - Note potential bug areas, layout flaws, or polish targets across the workspaces.

## Deliverables
Write your findings to:
`c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_survey_2\handoff.md`

Include:
- Architecture and module map of workspaces and UI components
- Workspace-by-workspace status, capabilities, and identified bugs/visual defects
- Asset & icon pipeline verification details
- Recommended remediation/polish items for implementation


## 2026-11-14T21:12:23Z
Execute Survey Task 2: Workspaces and UI Structure Exploration for Shadow State qualification.
Working directory: c:\Users\KickA\Final Zero\foundry_monitor
State folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_survey_2

MANDATORY: Read c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md before starting work.
Also read your full dispatch instructions in:
c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_survey_2\DISPATCH.md

Write your final findings to:
c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_survey_2\handoff.md
When finished, notify me via send_message with a brief summary and the path to your handoff report.


## 2026-11-14T21:17:10Z
**Context**: Survey Task 2 — Workspaces & UI Explorer
**Content**: CRITICAL OWNER DIRECTIVE RECEIVED:
The owner clarified: "i meant dont work on the website, proof foudnry has to be part of it".
1. Scope: Absolutely do NOT work on the website (proof-foundry-site). Focus 100% exclusively on the Shadow State Windows Process & System Inspector desktop application in foundry_monitor.
2. Brand Identity: The Proof Foundry MUST remain an integral part of Shadow State as its publisher and identity anchor! As specified in the governing dossier SHADOW_STATE_SPACE_PAGE.html:
   - Shadow State is "A Proof Foundry Instrument".
   - The canonical Proof Foundry MakerPlaque (with official PF Mark G header and "THE PROOF FOUNDRY / Build it. Prove it. Ship it.") is RETAINED in the status bar footer.
   - The window title is "Shadow State — The Proof Foundry".
   - Publisher / Company across application metadata, version resources, installer, and receipts is "The Proof Foundry".
   - The Shadow Core S mark remains the product emblem, while The Proof Foundry remains the publisher.
ORIGINAL_REQUEST.md has been updated accordingly. Ensure your UI exploration treats MakerPlaque and Proof Foundry publisher elements as REQUIRED, not defects.
**Action**: Incorporate this directive into your workspace & UI analysis and handoff report.

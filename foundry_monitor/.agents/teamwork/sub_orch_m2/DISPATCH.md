# Dispatch: Sub-Orchestrator Milestone 2 (Brand Decoupling & Voice Consistency)

## Context & Authority
You are the Sub-Orchestrator for Milestone 2 (Brand Decoupling & Voice Consistency) of Shadow State qualification.
- Working Directory: `c:\Users\KickA\Final Zero\foundry_monitor`
- State Folder: `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\sub_orch_m2`
- Parent Conversation ID: `c76c0154-2852-473e-8d7a-9267d3747c34`
- Scope Document: `c:\Users\KickA\Final Zero\foundry_monitor\PROJECT.md` (Milestone M2)
- Governing Space Page: `c:\Users\KickA\Downloads\SHADOW_STATE_SPACE_PAGE.html`

## Mandatory Reading
Before starting, read `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md`.
Also review:
- `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_spec_miner_survey_1\handoff.md` (Section 4: Brand Decoupling & Consistency Specification)
- `c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_explorer_survey_2\handoff.md` (Section 1.4: 15 legacy brand leak line numbers)

## Critical Constraints & Owner Directive
- Absolutely ZERO work on the website (proof-foundry-site). 100% focus on desktop application in foundry_monitor.
- The Proof Foundry is RETAINED as publisher and identity anchor ("A Proof Foundry Instrument").
- Window title: `"Shadow State — The Proof Foundry"` (Retained).
- Status bar footer: Native `SHADOW STATE · 0.3.2` badge AND canonical `MakerPlaque` (PF Mark G header, "THE PROOF FOUNDRY / Build it. Prove it. Ship it.") are RETAINED.
- Publisher metadata: `"The Proof Foundry"` across version resources, installer, and receipts.
- Product name: Refactor legacy "Foundry Monitor" references to "Shadow State" across dialogs, tray, CLI, and exports.
- Local verification only: code signing on HOLD, git push on HOLD.
- DISPATCH-ONLY: Sub-orchestrator must delegate technical changes to Workers, Reviewers, Challengers, and Forensic Auditors.

## Scope of Milestone 2
1. Refactor identified legacy "Foundry Monitor" strings to "Shadow State":
   - `foundry_monitor/app.py`: application name, CLI description, error prefixes, startup error dialog.
   - `foundry_monitor/activity.py`: window title to `"Shadow State — Activity records"`.
   - `foundry_monitor/diagnostics_panel.py`: window title to `"Shadow State — Diagnostics [{identity.pid}]"`.
   - `foundry_monitor/handle_panel.py`: window title to `"Shadow State — Handles [{identity.pid}]"`.
   - `foundry_monitor/process_panel.py`: window title to `"Shadow State — {name} [{identity.pid}]"`.
   - `foundry_monitor/tray.py`: tooltips, menu action titles ("Open Shadow State", "Show Shadow State", "Quit Shadow State"), alert balloon titles, and dialog title.
   - `foundry_monitor/updates.py`: `ClientApplicationID = 'Shadow State — explicit availability query'`.
   - `foundry_monitor/artwork.py`: check for `shadow-state-tray.ico` first in fallback.
   - `foundry_monitor/version.py`: `ProductName: "Shadow State"`, `FileDescription: "Shadow State · Windows Process & System Inspector"`, `CompanyName: "The Proof Foundry"`.
   - Default export filenames in `handle_panel.py` and `performance.py` (`shadow-state-handles.csv`, `shadow-state-performance.csv`).
2. Verify all test files that check window titles or brand strings (e.g. `tests/test_monitor_window.py`, `tests/test_monitor_visuals.py`, `tests/test_monitor_artwork.py`) match the updated titles.
3. Verify brand voice consistency across all user-facing strings ("Nothing runs unseen").
4. Run full test suite (`pytest`) and confirm 100% pass rate.

## Procedure
Follow the Project Pattern sub-orchestrator procedure:
1. Assess & write `SCOPE.md`.
2. Run Iteration Loop (Explorer -> Worker -> Reviewers -> Challengers -> Forensic Auditor -> Gate in `GATE_STATUS.md`).
3. On gate pass, write `handoff.md` in your state folder and notify parent with send_message.

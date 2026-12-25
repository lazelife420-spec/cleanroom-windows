# Dispatch: Brand & Specification Miner (Survey 1)

## Context & Objectives
You are dispatched as part of Phase 0 (Survey) for the full multi-agent teamwork verification, refinement, and qualification of Shadow State (Windows Process & System Inspector) to production readiness standards.

## Mandatory Reading
Before starting any work, you MUST read the original request file:
`c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md`

## Scope & Target Resources
1. Governing Authority Document:
   `c:\Users\KickA\Downloads\SHADOW_STATE_SPACE_PAGE.html`
2. Qualification Records & Metadata:
   `docs/SHADOW_STATE_QUALIFICATION.md`
   `build/monitor/verified-artifacts-shadow-state-0.3.2.json`
   `shadow-state-provenance.json`
   `assets/brand/`
3. Decoupling & Brand Requirements (R2):
   - Standalone product independence: zero references to "The Proof Foundry", publisher references, or maker plaque widgets anywhere in Shadow State runtime UI, window titles, or tooltips.
   - Maintain native Shadow State status bar badge.
   - User-facing documentation, UI strings, tooltips, help text consistent with brand voice: "Nothing runs unseen".
4. Governance Boundaries (R4):
   - Local verification only: code signing on HOLD, git push on HOLD, no remote publishing.

## Deliverables
Write your comprehensive findings and specification report to:
`c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_spec_miner_survey_1\handoff.md`

Include:
- Comprehensive Feature Inventory extracted from the governing document and qualification docs
- Complete brand decoupling checklist (forbidden strings/assets, expected strings/assets)
- Authority constraints and voice requirements
- Clear pass/fail acceptance criteria for brand and governance verification


## 2026-11-14T21:12:23Z
Execute Survey Task 1: Brand & Specification Mining for Shadow State qualification.
Working directory: c:\Users\KickA\Final Zero\foundry_monitor
State folder: c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_spec_miner_survey_1

MANDATORY: Read c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\ORIGINAL_REQUEST.md before starting work.
Also read your full dispatch instructions in:
c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_spec_miner_survey_1\DISPATCH.md

Write your final findings to:
c:\Users\KickA\Final Zero\foundry_monitor\.agents\teamwork\teamwork_spec_miner_survey_1\handoff.md
When finished, notify me via send_message with a brief summary and the path to your handoff report.


## 2026-11-14T21:17:10Z
CRITICAL OWNER DIRECTIVE RECEIVED:
The owner clarified: "i meant dont work on the website, proof foudnry has to be part of it".
1. Scope: Absolutely do NOT work on the website (proof-foundry-site). Focus 100% exclusively on the Shadow State Windows Process & System Inspector desktop application in foundry_monitor.
2. Brand Identity: The Proof Foundry MUST remain an integral part of Shadow State as its publisher and identity anchor! As specified in the governing dossier SHADOW_STATE_SPACE_PAGE.html:
   - Shadow State is "A Proof Foundry Instrument".
   - The canonical Proof Foundry MakerPlaque (with official PF Mark G header and "THE PROOF FOUNDRY / Build it. Prove it. Ship it.") is RETAINED in the status bar footer.
   - The window title is "Shadow State — The Proof Foundry".
   - Publisher / Company across application metadata, version resources, installer, and receipts is "The Proof Foundry".
   - The Shadow Core S mark remains the product emblem, while The Proof Foundry remains the publisher.
ORIGINAL_REQUEST.md has been updated accordingly. Ensure your handoff reflects this authoritative policy.

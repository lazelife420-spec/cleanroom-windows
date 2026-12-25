## 2026-11-14T21:11:09Z

Execute full multi-agent teamwork verification, refinement, and qualification for Shadow State (Windows Process & System Inspector) to production readiness standards, transitioning from Foundry Monitor as an independent standalone product.

Working directory: c:\Users\KickA\Final Zero\foundry_monitor
Integrity mode: development

Governing Authority Document: c:\Users\KickA\Downloads\SHADOW_STATE_SPACE_PAGE.html
Repository Baseline: C:\Users\KickA\Final Zero (branch main)
Compiled Artifacts: dist\ShadowState\ShadowState.exe (SHA-256: 8186560fb4d91995a21ea0a1ff47e68e20a7f148f25d79fda95abb23ec7f6aad), dist\ShadowState-Setup-0.3.2.exe (SHA-256: b869fd54e414891c7df7a5b6cdcf0572f80cf304c94e32623dbbd6aa28112d7f)

## Requirements

### R1. Multi-Workspace Verification and Direct Polish
Conduct an exhaustive multi-agent verification pass across all workspaces: Processes, Performance, System Tools, Diagnostics, and Tray. If bugs, visual defects, or inconsistencies are discovered, fix and refine code, assets, and documentation directly, re-running test suites to confirm resolution.

### R2. Complete Brand Decoupling and Voice Consistency
Enforce complete standalone product independence for Shadow State: no Proof Foundry branding, publisher references, or maker plaque widgets anywhere in Shadow State; maintain native Shadow State status bar badge. Verify all user-facing documentation, UI strings, tooltips, and help text for consistent brand voice ("Nothing runs unseen").

### R3. Backward Compatibility and Safe Profile Migration
Ensure backward compatibility and safe migration for existing Foundry Monitor profile directories located at %LOCALAPPDATA%/FoundryMonitor without configuration or data loss.

### R4. Security Boundaries and Governance
Adhere strictly to local verification: code signing on HOLD, git push on HOLD, and no remote publishing or unauthorized repository mutations.

### R5. Defensible Teamwork Audit Report
Produce a final comprehensive, defensible teamwork audit report detailing verification findings across all workspaces, test passes, migration safety, standalone product independence, and qualification status.

## Verification Resources
- 486 unit tests across 28 monitor modules
- 61/61 packaged smoke checks on compiled executable
- Qualification records in docs/SHADOW_STATE_QUALIFICATION.md and build/monitor/verified-artifacts-shadow-state-0.3.2.json
- Governing Authority Document: c:\Users\KickA\Downloads\SHADOW_STATE_SPACE_PAGE.html

## Acceptance Criteria

### Workspace Qualification & Polish
- [ ] All workspaces (Processes, Performance, System Tools, Diagnostics, Tray) function without runtime errors, exceptions, or visual glitches.
- [ ] Any bugs or styling issues identified during verification are resolved and verified directly in the codebase.
- [ ] Application window and tray icons render using Shadow Core S multi-res assets from assets/brand/ (matching shadow-state-provenance.json).

### Independence & Brand Consistency
- [ ] Zero references to "The Proof Foundry" or Proof Foundry publisher plaques/widgets exist in Shadow State runtime UI, window titles, or tooltips.
- [ ] User-facing strings and documentation consistently reflect Shadow State and the brand voice "Nothing runs unseen".

### Migration Safety
- [ ] Existing configuration and state from %LOCALAPPDATA%/FoundryMonitor are cleanly recognized or safely migrated with zero data corruption or loss.

### Governance & Security
- [ ] Local verification only: 0 git push commands executed and code signing remains on HOLD.

### Automated Test & Audit Verification
- [ ] All 486 unit tests pass with 0 failures.
- [ ] All 61 packaged smoke checks pass against the compiled executable.
- [ ] A defensible teamwork audit report is documented and verified in the repository.


## 2026-11-14T21:12:51Z
Acknowledged. Phase 0 survey dispatch noted. Sentinel monitoring remains active.


## 2026-11-14T21:16:24Z
CRITICAL OWNER DIRECTIVE CORRECTION RECEIVED:
The owner clarified: "i meant dont work on the website, proof foudnry has to be part of it".

1. Scope: Absolutely do NOT work on the website (proof-foundry-site). Focus 100% exclusively on the Shadow State Windows Process & System Inspector desktop application in foundry_monitor.
2. Brand Identity: The Proof Foundry MUST remain an integral part of Shadow State as its publisher and identity anchor! As specified in the governing dossier SHADOW_STATE_SPACE_PAGE.html:
   - Shadow State is "A Proof Foundry Instrument".
   - The canonical Proof Foundry MakerPlaque (with official PF Mark G header and "THE PROOF FOUNDRY / Build it. Prove it. Ship it.") is retained in the status bar footer.
   - The window title is "Shadow State — The Proof Foundry".
   - Publisher / Company across application metadata, version resources, installer, and receipts is "The Proof Foundry".
   - The Shadow Core S mark remains the product emblem, while The Proof Foundry remains the publisher.

Update all requirements, survey specialists, and execution plans immediately to enforce this directive. ORIGINAL_REQUEST.md has been updated accordingly.

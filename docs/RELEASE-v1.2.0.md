# Final Zero v1.2.0 — local Qt candidate

Final Zero is a Proof Foundry Windows cleanup utility with an archive-first
proof-loop: review, act, keep the record, and recover where a valid saved copy
exists. Explicit permanent deletion remains available after review.

This candidate is untagged and unpublished. The published download remains
v1.0.10. Local v1.1.0 install/upgrade evidence remains a separate milestone.

## Changes

- Reviewed sequential program removal with durable queue state, exact
  registration checks, vendor process tracking and per-program outcomes.
- One Recovery center for archived files, registry backups and startup entries,
  with explicit unavailable reasons and stale-review protection.
- Native mechanical workflow controls and clearer removal/recovery stages.
- Measured runtime and tray performance, with a bounded soak harness.
- A separate Shadow State 0.3.2 companion passed its installed native
  workflows, including a non-administrator account.

## Local evidence and distribution

Verified local outputs are `dist/FinalZero/FinalZero.exe` with its `_internal` runtime
and `dist/FinalZero-Setup-1.2.0.exe`. Current acceptance records live in
[native Qt status](NATIVE_QT_STATUS.md) and local build reports.

This document does not claim a signed build, Windows 11 acceptance or a completed
24-hour soak. The source suite passed 822 tests (18 skipped), and both Windows 10
matrices passed upgrades from published 1.0.10 and local 1.1.0. Exact artifact
hashes and report counts are in [Windows qualification](WINDOWS_INSTALL_ACCEPTANCE.md).

## Artifact freeze — 2026-12-24 local build (unsigned, untagged)

- `FinalZero-Setup-1.2.0.exe`
  `B3CD19EE2E89604867F0FA30A057AB3A78406E2D19C9A535793CF8F41A4FE1FC`
- `FinalZero/FinalZero.exe`
  `D7FFEBE4D5FB8A4C64551F8F27C015394F665A960E3BC2BAC5EC4AB55037377A`
- `ShadowState/ShadowState.exe` (companion)
  `7CACF61052DD4EE73F3C8729DFC135B10636812424BE356BB8223178B4A5006B`

Post-rename verification on these artifacts: native package check passed
(36 modules + 81 assets, no legacy UI) and the packaged smoke passed with tray
and live readings. Source suite: 1,586 passed / 19 skipped.

Public release (tag, GitHub assets, screenshots): **PENDING_FINAL_BUILD**.

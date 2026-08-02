**Cleanroom is a local-only Windows cleanup utility built on an archive-first proof-loop: archive first, prove every action, and restore before anything is permanently pruned.**

Cleanroom is a Proof Foundry product.

**Product by The Proof Foundry™.** Build it. Prove it. Ship it.

**v1.0.10** hardens the v1.0.9 release surface with scanner safety, custody correctness, conservative uninstaller leftover matching, UI geometry recovery, and release build tooling.

Release preparation base: `4469cfca5f7448e5910ac63b8cc9dcb84b57a405`.

Release-prep commit: `657a9bdfc319dba97af0f6083ba68598731cef53`.

## Screenshots

![Cleanroom Review](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.10/cleanroom-review.png)

![Cleanroom Activity Ledger](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.10/cleanroom-activity-ledger.png)

## Highlights

### Safety

- **Scanner rescue and contradiction prevention** — broken reparse points and missing symlink targets no longer halt scans; candidate sets stay consistent across consecutive runs.
- **Custody correctness** — `receipt_core/custody.py` enforces archive-first semantics; custody trust score and archive/restore/delete states stay consistent.
- **Conservative boundary-aware leftover matching** — leftover discovery uses strict matching; optional directory and registry targets start unchecked by default.
- **Explicit Force Remove Programs-list-entry semantics** — Force Remove remains behind the Advanced section and shows clear intent for the selected program and its leftovers.

### UI

- **Home and suite-shell consolidation** — Home shares the proof dashboard foundation with Cleaner, Archive, and Proof Ledger for consistent geometry and scaling.
- **Settings and page readability** — page headers and body rows keep controls visible at all supported geometries and at 150% tk scaling.
- **Uninstaller master/detail redesign** — clearer master list and detail panel; optional targets are unchecked by default.
- **Activity Refresh narrow-layout fix** — trust band and Refresh button coexist at the 920×580 minimum geometry.

### Testing and proof expectations

- Zero-failure `ui_merge_gates.py` across 1080×700, 1050×680, 920×580, and 1920×1080.
- Deterministic page activation and geometry settlement.
- Isolated temporary test profiles.
- Expanded regression coverage: 589 tests, 0 failures.

## Build procedure

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File build_exe.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File build_installer.ps1
```

Expected outputs:

- `dist\Cleanroom\Cleanroom.exe`
- `dist\Cleanroom-Setup-1.0.10.exe`

## Artifact identity

Final v1.0.10 artifacts were produced from the merged source commit:

`657a9bdfc319dba97af0f6083ba68598731cef53`

| File | Bytes | SHA-256 |
|------|-------|---------|
| `Cleanroom-Setup-1.0.10.exe` | 27,334,124 | `bfeed9a31164b76dc0d18e90b6b083b0f7ea9afc3a59a789c401304373bd65e1` |
| `Cleanroom/Cleanroom.exe` | 7,251,643 | `4b00ee7db81a0e4cc66a332e22b8d316ee91f3bbfcf3d40947b8a9820f62651c` |

Windows RT_VERSION metadata: `FileVersion 1.0.10.0` and `ProductVersion 1.0.10.0`.

Validation summary:

- packaged smoke passed
- installed smoke passed
- installed executable equals the portable executable
- a fresh `.cleanroom-receipt` was generated
- no Cleanroom process, temporary profile, child process, or socket remained
- signing status: unsigned
- publication remains pending

## Downloads

- `Cleanroom-Setup-1.0.10.exe`
- `SHA256SUMS.txt` (final custody hashes)

## Verification

Check the installer hash before running:

```powershell
Get-FileHash .\Cleanroom-Setup-1.0.10.exe -Algorithm SHA256
```

Compare against `SHA256SUMS.txt` from the final artifact PR.

## Verify provenance

Release artifacts are built by GitHub Actions and include artifact attestations:

```powershell
gh attestation verify .\Cleanroom-Setup-1.0.10.exe --repo lazelife420-spec/cleanroom-windows
```

## Publication status

- Final artifacts and checksums have been produced and verified in this final-artifact custody lane.
- GitHub Actions release publication and attestation remain pending final review and authorization.

## Deferred item

- **Recursive nested-leftover discovery** remains out of scope for v1.0.10.

## What this is not

- Not a one-click cleaner
- Not automatic cleanup
- Not a tool-laundry page — only real, working actions are listed
- Not a public release until the final artifact PR and tag are authorized

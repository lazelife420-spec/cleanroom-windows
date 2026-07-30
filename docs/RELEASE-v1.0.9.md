**Cleanroom is a local-only Windows cleanup utility built on an archive-first proof-loop: archive first, prove every action, and restore before anything is permanently pruned.**

Cleanroom is a Proof Foundry product.

**Product by The Proof Foundry™.** Build it. Prove it. Ship it.

**v1.0.9** adds an All Tools catalog that surfaces every real Cleanroom action in one place, fixes the standalone receipt viewer close path, and hardens the test suite.

## Screenshots

![Cleanroom All Tools — 14 real tool cards](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.9/all-tools-maximized.png)

![Cleanroom Home — v1.0.9 dashboard](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.9/home-1280x760.png)

## Highlights

- **All Tools page** — New catalog tab with 14 real Cleanroom actions across File Management, System, Proof, and Maintenance & Support sections.
- **Honest `Limited` badges** — Registry Health and Cleanroom Rewind carry `Limited` badges.
- **No fake tools** — Disk Foresight stays excluded because it has no independent view or usable entry point.
- **Receipt viewer fix** — Fixes a crash when opening `.cleanroom-receipt` files standalone by closing the modal receipt viewer window correctly.
- **Hermetic subprocess test fix** — `test_main_json_output` no longer hangs the test suite and uses an isolated config.
- **No cleanup behavior changes** — archive-first cleanup, receipts, custody trust score, restore, tray, and `.cleanroom-receipt` file association remain unchanged.

## What this is not

- Not a one-click cleaner
- Not automatic cleanup
- Not a tool-laundry page — only real, working actions are listed

## Downloads

- `Cleanroom-Setup-1.0.9.exe`
- `SHA256SUMS.txt`

## Verification

Check the installer hash before running:

```powershell
Get-FileHash .\Cleanroom-Setup-1.0.9.exe -Algorithm SHA256
```

Compare against `SHA256SUMS.txt` from this release.

## Verify provenance

Release artifacts are built by GitHub Actions and include artifact attestations:

```powershell
gh attestation verify .\Cleanroom-Setup-1.0.9.exe --repo lazelife420-spec/cleanroom-windows
```

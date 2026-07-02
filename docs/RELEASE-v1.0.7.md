**Cleanroom is a local-only Windows cleanup utility that archives first, proves every action, and lets you restore before anything is permanently pruned.**

Cleanroom is a Proof Foundry product.

**Product by The Proof Foundry™.** Build it. Prove it. Ship it.

**v1.0.7** is a UI polish and proof-surface update. It brings the Home and Cleaner views into the v2 layout — adding a Proof Foundry byline to the Home hero, a live workflow step strip, and shared UI foundations that make the proof-loop position visible at first launch. No cleanup behavior changes.

## Screenshots

![Cleanroom Review](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.7/cleanroom-review.png)

![Cleanroom Activity Ledger](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.7/cleanroom-activity-ledger.png)

![Cleanroom Proof Pack — custody evidence](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.7/cleanroom-proof-pack-demo.png)

## Highlights

- **Home v2 layout** — Proof Foundry byline visible on the Home hero at first launch.
- **Live workflow step strip** — Home now shows the archive-first proof-loop workflow steps as a live surface.
- **Shared UI foundations** — Home and Cleaner share a common widget foundation for consistency.
- **No behavior changes** — archive-first cleanup, receipts, custody trust, restore, tray, and `.cleanroom-receipt` behavior are unchanged from v1.0.6.

## Downloads

- `Cleanroom-Setup-1.0.7.exe`
- `SHA256SUMS.txt`

## Verification

Check the installer hash before running:

```powershell
Get-FileHash .\Cleanroom-Setup-1.0.7.exe -Algorithm SHA256
```

Compare against `SHA256SUMS.txt` from this release.

## Verify provenance

Release artifacts are built by GitHub Actions and include artifact attestations:

```powershell
gh attestation verify .\Cleanroom-Setup-1.0.7.exe --repo lazelife420-spec/cleanroom-windows
```

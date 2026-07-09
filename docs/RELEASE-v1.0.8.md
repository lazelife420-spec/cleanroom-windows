**Cleanroom is a local-only Windows cleanup utility built on an archive-first proof-loop: archive first, prove every action, and restore before anything is permanently pruned.**

Cleanroom is a Proof Foundry product.

**Product by The Proof Foundry™.** Build it. Prove it. Ship it.

**v1.0.8** turns Archive Review into a real cleanup workflow: review files, archive selected files with receipts, or permanently delete selected files from the PC with typed confirmation and receipts.

## Screenshots

![Cleanroom Review](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.8/cleanroom-review.png)

![Cleanroom Activity Ledger](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.8/cleanroom-activity-ledger.png)

![Cleanroom Proof Pack — custody evidence](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.8/cleanroom-proof-pack-demo.png)

## Highlights

- **Permanently Delete Selected from PC** — Archive Review now has a red danger button that permanently removes selected files from their original locations on disk. This is not an archive action; it cannot be undone by Cleanroom.
- **Typed DELETE confirmation** — Permanent delete requires the user to type `DELETE` in a modal before any file is touched. No accidental deletes.
- **PC delete receipts** — Every permanent delete writes a `pc_delete_receipt_*.cleanroom-receipt` to the Cleanroom receipts directory, listing every deleted path and byte count.
- **Delete audit log** — Every permanent delete appends an `action: deleted` row to `cleanup_log.json` alongside existing `archived` rows.
- **Delete safety guardrails** — New `delete_safety.py` refuses to delete system directories, drive roots, program files, and resolves symlinks to block bypass attempts.
- **Context menu delete path** — Right-click on a Cleaner candidate includes "Permanently delete selected from PC…" for single-item deletes without the bulk button.
- **Broken reparse points no longer kill scan** — Symlinks and junctions pointing to missing targets are skipped gracefully instead of raising an unhandled error.
- **Honest archive/review wording** — UI copy accurately reflects that archiving moves files into custody; it does not free disk space yet. The path to freeing space (delete archived copies) is surfaced clearly.

## What this is not

- Not a one-click cleaner
- Not automatic cleanup
- Deletion is not reversible by Cleanroom once confirmed

## Downloads

- `Cleanroom-Setup-1.0.8.exe`
- `SHA256SUMS.txt`

## Verification

Check the installer hash before running:

```powershell
Get-FileHash .\Cleanroom-Setup-1.0.8.exe -Algorithm SHA256
```

Compare against `SHA256SUMS.txt` from this release.

## Verify provenance

Release artifacts are built by GitHub Actions and include artifact attestations:

```powershell
gh attestation verify .\Cleanroom-Setup-1.0.8.exe --repo lazelife420-spec/cleanroom-windows
```

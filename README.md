# Cleanroom

<p align="center">
  <img src="assets/brand/proof-foundry-logo-horizontal.png" alt="The Proof Foundry" width="360">
</p>

**Cleanroom is a local-only Windows cleanup utility that archives first, proves every action, and lets you restore before anything is permanently pruned.**

**Cleanroom by The Proof Foundry™.** Build it. Prove it. Ship it.

It is not a fake "1,247 issues fixed" optimizer. Every cleanup, uninstall leftover, registry export, and prune is logged, receipted, and reversible from the Restore tab or Cleanroom Rewind.

> **Cleanroom is the anti-CCleaner: archive-first cleanup with receipts, custody checks, and rollback — no cloud, no account, no telemetry.**

**Clean safely. Prove everything. Undo anytime.**

Cleanroom carries Proof Foundry branding across the desktop shell, proof receipts, exported audit packs, tray icon, and installer surfaces.

Repository: [`cleanroom-windows`](https://github.com/lazelife420-spec/cleanroom-windows)

**Latest published GitHub release:** [Cleanroom v1.0.10](https://github.com/lazelife420-spec/cleanroom-windows/releases/tag/v1.0.10) — `Cleanroom-Setup-1.0.10.exe` + `SHA256SUMS.txt`

- Installer SHA-256: `BFEED9A31164B76DC0D18E90B6B083B0F7EA9AFC3A59A789C401304373BD65E1`
- Installer size: 27,334,124 bytes
- Windows version metadata: `FileVersion 1.0.10.0`, `ProductVersion 1.0.10.0`
- This release is unsigned; integrity is provided by the published SHA-256 checksums.

**Latest repo milestone:** [`v1.0.10`](docs/RELEASE-v1.0.10.md) — published

![Cleanroom Review](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.7/cleanroom-review.png)

![Cleanroom Activity Ledger](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.7/cleanroom-activity-ledger.png)

![Cleanroom Proof Pack Demo](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.7/cleanroom-proof-pack-demo.png)

---

## What's new in v1.0.10

| Area | What you get |
|------|----------------|
| **Safety** | Scanner rescue and contradiction prevention; custody correctness; conservative boundary-aware leftover matching; optional directory and registry targets unchecked by default; explicit Force Remove Programs-list-entry semantics. |
| **UI** | Home and suite-shell consolidation; Settings and page readability; Uninstaller master/detail redesign; Force Remove stays behind Advanced; Activity Refresh narrow-layout fix. |
| **Testing and gates** | Zero-failure `ui_merge_gates.py` at four supported geometries; deterministic page activation and geometry settlement; isolated temporary test profiles; full Windows test suite 633 passed under canonical Tcl/Tk. |

Full release notes: [`docs/RELEASE-v1.0.10.md`](docs/RELEASE-v1.0.10.md)

---

## What's new in v1.0.6

| Area | What you get |
|------|----------------|
| **Public surface** | README and release notes identify Cleanroom as a Proof Foundry product |
| **App surface** | First-run splash and app footer show `Product by The Proof Foundry™` |
| **Receipts** | Generated receipts and receipt viewers carry Proof Foundry product attribution |
| **Installer metadata** | Publisher/version metadata updated for the v1.0.6 branding patch |

Full release notes: [`docs/RELEASE-v1.0.6.md`](docs/RELEASE-v1.0.6.md)

---

## What's new in v1.0.5

| Area | What you get |
|------|----------------|
| **Proof dashboard** | Home / Cleaner / Archive / Proof Ledger hierarchy and CTA polish |
| **R.E.C.E.I.P.T.** | Branded receipt viewer — Preview, Archive Complete, module/action identity |
| **Scan lifecycle** | Progress ring, Stop Scan, rescan reset, receipt-ready gating |
| **Archive custody** | Loading truthfulness, footer guards, action states until loaded |
| **Context menus** | Right-click on recommendations, candidates, custody rows, ledger rows |
| **Force Remove** | Guarded confirmation and eligibility checks |
| **Open in RECEIPT** | Optional hand-off from receipt viewer (PR #27) |

Full release notes: [`docs/RELEASE-v1.0.5.md`](docs/RELEASE-v1.0.5.md)

---

## What's new in v1.0.4

| Area | What you get |
|------|----------------|
| **Responsive layout** | Important controls stay visible at common window sizes and 150% scaling |
| **Tray icon** | Open, Hide to tray, Show, Latest Receipt, Proof Pack, Quit — explicit only |
| **`.cleanroom-receipt`** | Cleanroom-owned receipt file type; plain-text, human-readable |
| **Double-click receipts** | Shell association opens the in-app receipt viewer, not Notepad |
| **Legacy receipts** | Older `.txt` receipt files remain readable |
| **Installer association** | Registers and uninstalls `.cleanroom-receipt` cleanly |

Full release notes: [`docs/RELEASE-v1.0.4.md`](docs/RELEASE-v1.0.4.md)

---

## Why Cleanroom exists

| Typical optimizers | Cleanroom |
|--------------------|-----------|
| "Fixed 1,247 registry errors!" | Shows exact paths and registry keys |
| Deletes permanently | **Archives** to Cleanroom Archive |
| No undo | **Cleanroom Rewind** — roll back a whole day |
| Fake "space freed" totals | **OS-measured** free-space before/after |
| Scare tactics | **Custody Trust Score** — verify artifacts on disk |
| Closed source, bundled junk | Open source, **366+ tests**, local-only |

---

## Product line

| Feature | What it does |
|---------|----------------|
| **Cleanroom** | Main app — review, cleaner, uninstaller, startup, registry snapshot |
| **Cleanroom Receipt** | Itemized proof after every cleanup or prune |
| **Archive Browser** | In-app view of archived files and registry exports |
| **Cleanroom Archive** | Where moved files and `.reg` exports live |
| **Cleanroom Rewind** | Undo an entire day of actions |
| **Custody Trust Score** | 0–100 — % of archived artifacts verified on disk |
| **Proof Pack (HTML)** | Shareable audit report for your full history |
| **Program guidance** | Local-only advice before uninstall or Force Remove |
| **Performance scanning** | Parallel/incremental scanner for millions of files — see [`docs/PERFORMANCE_ENGINE.md`](docs/PERFORMANCE_ENGINE.md) |

For README and launch screenshots, open the bundled demo Proof Pack (100% custody verified — not a gaps-detected example):

[`docs/demo/cleanroom-proof-pack-demo.html`](docs/demo/cleanroom-proof-pack-demo.html)

Launch screenshots live in [`assets/screenshots/`](assets/screenshots/).

---

## Current repo state

- tests: `python -m pytest -p no:xonsh tests/` -> `366 passed`
- lint: `python -m ruff check .` -> clean under current repo config
- active product path: Cleanroom desktop GUI + CLI/headless support
- active runtime boundary: `main.py` / `dashboard.py` use `cleanup_profiles.py` and `archive_runtime.py`
- legacy smart-clean modules remain archived under `legacy/`, with root compatibility shims where needed

---

## Quick start

```powershell
python -m pip install -r requirements.txt
python -m ruff check .
python startup_manager_gui.py
```

Or install the latest published GitHub release: [v1.0.6](https://github.com/lazelife420-spec/cleanroom-windows/releases/tag/v1.0.6).

### Tests

```powershell
python -m pytest -p no:xonsh tests/
```

### Build

```powershell
powershell -ExecutionPolicy Bypass -File build_exe.ps1
powershell -ExecutionPolicy Bypass -File build_installer.ps1
# -> dist\Cleanroom\Cleanroom.exe
# -> dist\Cleanroom-Setup-1.0.10.exe
```

### Verify provenance

Release artifacts are built by GitHub Actions and include artifact attestations. After a release is published, download its installer from [Releases](https://github.com/lazelife420-spec/cleanroom-windows/releases):

```powershell
gh attestation verify .\Cleanroom-Setup-<version>.exe --repo lazelife420-spec/cleanroom-windows
```

Compare the SHA256 hash against `SHA256SUMS.txt` attached to the same release. v1.0.10 artifacts and attestations are not yet available.

### Headless (scheduled)

```powershell
Cleanroom.exe --headless-clean
```

---

## Data locations

All local under `%LOCALAPPDATA%\Cleanroom\`. Nothing leaves your PC.

Upgrading from Smart Clean? On first launch, Cleanroom copies `%LOCALAPPDATA%\SmartClean\` → `Cleanroom\`, leaves SmartClean as backup, and writes a **Cleanroom Migration Receipt** (`migration_receipt.txt`).

| Path | Purpose |
|------|---------|
| `cleanup_log.json` | Master action log |
| `receipts/` | Cleanroom Receipts (cleanup + prune) |
| `audits/` | Proof Pack HTML exports |
| `disk_history.json` | Disk Foresight snapshots |
| `ui_prefs.json` | Theme + power-user prefs |

---

## Architecture

```
brand.py                 # Product identity + data paths
startup_manager_gui.py   # Tkinter GUI
proof.py                 # OS measurement + custody checks
ledger.py                # Activity feed + trust score
audit.py                 # Proof Pack HTML export
receipts.py              # Cleanroom Receipts
archive_custody.py       # Archive browser + custody-only prune
program_advice.py        # Local-only uninstall guidance
foresight.py             # Disk-full prediction
timeline.py              # Cleanroom Rewind day buckets
uninstaller.py           # Programs list, leftovers, force remove
registry_health.py       # Evidence-based registry repair
```

## Legacy modules

Legacy smart-clean support modules are archived under `legacy/` for reference
and compatibility work, but they are not the primary supported Cleanroom
surface.

---

## License

MIT — see [LICENSE](LICENSE).

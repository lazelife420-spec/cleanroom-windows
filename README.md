# Final Zero

<p align="center">
  <img src="assets/brand/proof-foundry-logo-horizontal.png" alt="The Proof Foundry" width="360">
</p>

**Final Zero is a local-only Windows cleanup utility with explicit archive, restore, Recycle Bin, and permanent-delete actions.**

**Final Zero by The Proof Foundry™.** Build it. Prove it. Ship it.

Review exact files and registry references before making changes. Archive keeps a restore path; deletion records what happened. Permanently deleted files and folders cannot be restored by Final Zero.

> **Final Zero is the anti-CCleaner: archive-first cleanup with receipts, custody checks, and rollback — no cloud, no account, no telemetry.**

**Review it. Clear it. Keep the record.**

Final Zero carries Proof Foundry branding across the desktop shell, proof receipts, exported audit packs, tray icon, and installer surfaces.

Repository: [`cleanroom-windows`](https://github.com/lazelife420-spec/cleanroom-windows)

**Latest published GitHub release:** [Cleanroom v1.0.10](https://github.com/lazelife420-spec/cleanroom-windows/releases/tag/v1.0.10), published August 3, 2026 — `Cleanroom-Setup-1.0.10.exe` + `SHA256SUMS.txt`. The product is now named Final Zero; v1.0.10 is the earlier desktop release.

- Installer SHA-256: `BFEED9A31164B76DC0D18E90B6B083B0F7EA9AFC3A59A789C401304373BD65E1`
- Installer size: 27,334,124 bytes
- Windows version metadata: `FileVersion 1.0.10.0`, `ProductVersion 1.0.10.0`
- This release is unsigned; integrity is provided by the published SHA-256 checksums.

**Latest repo milestone:** [`v1.0.10`](docs/RELEASE-v1.0.10.md) — published

**Local Qt candidate:** v1.2.0 — `FinalZero-Setup-1.2.0.exe`. It is untagged and unpublished; v1.2.0 public release assets have not been published. See [candidate notes and acceptance scope](docs/RELEASE-v1.2.0.md).

**Current development:** the desktop now uses Qt/PySide6 throughout. See [native Qt status and workflow map](docs/NATIVE_QT_STATUS.md). The versioned notes and screenshots below describe earlier release work; this migration does not publish a release.

The native tray now supports customizable CPU/RAM graphs, percentage readouts,
disk/network transfer meters, colors, refresh speed and local PNG/ICO artwork.
Right-click its icon → **Customize tray icon…**, then save your preferences.

Programs now has a reviewed sequential removal queue, saved outcomes, recovery
after desktop closure and separate leftover-folder review. **Tools → Recovery
center** brings file archives, registry backups and disabled startup entries
into one restore view. Deleted items explain when no recovery copy exists.

**Foundry Monitor 0.3.2 candidate** is a separate native system workbench,
launched from Final Zero's Tools menu or its own shortcut. It adds native handle
inspection and file-handle search, reviewed diagnostic minidumps, a live session
journal, explicit update discovery and up to six tray graphs with selectable
CPU cores, disks, network adapters and supported GPUs. Its C++ Qt process model,
reviewed process/service controls, recording and thirteen system views share the
same mechanical interface. GPU memory and installed NVIDIA sensors are shown
when available. A separate Blender-made instrument icon identifies Monitor.
Version 0.3.1 adds meaningful activity colors, Working/Heavy CPU/Suspended/New
filters, clearer device graphs and system-state filters. Cached native cell
colors reuse the existing sampler. Saved process columns migrate by name, and
filter changes cannot silently select a different process for an action.
Version 0.3.2 improves tray legibility with instrument letters, stronger current
levels, separate paired graphs and distinct paused/stale marks. It fixes false
history gaps and old samples leaking into shorter windows. Instrument-specific
tooltips and exact 16/20/24/32 px previews match the small icons. Rendering tests
and 20 native tray-fixture checks passed. The 0.3.2 Windows 10 Sandbox matrix
passed **411 parent checks**, including 0.3.1 → 0.3.2 upgrades; its separate
runtime report passed **32 checks**. Exact-size previews were verified at
100%, 125% and 150% DPI.
The prior 0.3.1 Windows 10 Sandbox matrix passed **411 parent checks**, including
0.3.0 → 0.3.1 upgrade coverage; its separate runtime report passed **32 checks**.
Native Windows system-counter calls release Python's interpreter lock so slow
driver reads do not block Python UI callbacks. The prior 0.3.0 Windows 10 Sandbox matrix
passed **411 parent checks**, covering genuine 0.2.0 → 0.3.0 upgrades; the separate
runtime report passed **32 checks**. Monitor remains unsigned and unpublished;
Windows 11, long-duration soak testing and full MiTeC parity are not qualified. The preserved
Final Zero 1.2.0 binaries and earlier qualification remain unchanged. See
[scope, build and usage](docs/FOUNDRY_MONITOR.md) and
[qualification](docs/FOUNDRY_MONITOR_QUALIFICATION.md).

The native interface uses real Blender-rendered materials and mechanical parts,
with shared work frames and distinct workspace surfaces. See the
[context, design research and editable-source guide](docs/FINALZERO_MECHANICAL_DESIGN.md).
The [product direction and release work order](docs/PRODUCT_DIRECTION.md) records
the current scope, acceptance criteria and separate task-manager direction.

**Historical development notes:** [`v1.0.10`](docs/RELEASE-v1.0.10.md). These preserve that release's preparation record and earlier interface.

![Final Zero Review](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.7/cleanroom-review.png)

![Final Zero Activity Ledger](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.7/cleanroom-activity-ledger.png)

![Final Zero Proof Pack Demo](https://github.com/lazelife420-spec/cleanroom-windows/releases/download/v1.0.7/cleanroom-proof-pack-demo.png)

---

## v1.0.10 highlights (earlier desktop)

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
| **Public surface** | README and release notes identify Final Zero as a Proof Foundry product |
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
| **`.finalzero-receipt`** | Final Zero-owned receipt file type; plain-text, human-readable |
| **Double-click receipts** | Shell association opens the in-app receipt viewer, not Notepad |
| **Legacy receipts** | Older `.txt` receipt files remain readable |
| **Installer association** | Registers and uninstalls `.finalzero-receipt` cleanly |

Full release notes: [`docs/RELEASE-v1.0.4.md`](docs/RELEASE-v1.0.4.md)

---

## Why Final Zero exists

| Typical optimizers | Final Zero |
|--------------------|-----------|
| "Fixed 1,247 registry errors!" | Shows exact paths and registry keys |
| Unclear cleanup outcomes | Explicit **Archive**, **Recycle Bin**, and **permanent delete** choices |
| No recovery path | **Final Zero Rewind** — restore a day’s remaining archived items |
| Fake "space freed" totals | **OS-measured** free-space before/after |
| Scare tactics | **Custody Trust Score** — verify artifacts on disk |
| Closed source, bundled junk | Open source, regression-tested, local-only |

---

## Product line

| Feature | What it does |
|---------|----------------|
| **Final Zero** | Main app — review, cleaner, uninstaller, startup, registry snapshot |
| **Final Zero Receipt** | Itemized proof after every cleanup or prune |
| **Archive Browser** | In-app view of archived files and registry exports |
| **Final Zero Archive** | Where moved files and `.reg` exports live |
| **Final Zero Rewind** | Undo an entire day of actions |
| **Custody Trust Score** | 0–100 — % of archived artifacts verified on disk |
| **Proof Pack (HTML)** | Shareable audit report for your full history |
| **Program review** | Publisher, version, install location, official uninstall, and reviewed Force Remove targets |
| **Performance scanning** | Bounded parallel/incremental scanner — see [`docs/PERFORMANCE_ENGINE.md`](docs/PERFORMANCE_ENGINE.md) |

For README and launch screenshots, open the bundled demo Proof Pack (100% custody verified — not a gaps-detected example):

[`docs/demo/final-zero-proof-pack-demo.html`](docs/demo/final-zero-proof-pack-demo.html)

Launch screenshots live in [`assets/screenshots/`](assets/screenshots/).

---

## Current repo state

The supported desktop is a single Qt/PySide6 application. All active windows,
review dialogs, the receipt viewer, and the tray use Qt. The retired Tk desktop
and its UI-specific tests are preserved under `legacy/tk_desktop/` and excluded
from the runtime, dependencies, build, and active test collection.

`finalzero.py` is the main entry point. `startup_manager_gui.py` is a compatibility
launcher for that same Qt app. `build_exe.ps1`, `build_native.ps1`, and the
compatibility `FinalZero.spec` all target `dist\Final Zero\FinalZero.exe`.

Current 0.3.2 source validation passed **1,285 tests, 19 skipped** in 104.80 seconds;
the packaged smoke passed **61 checks**, both with native exit 0. Windows 10
Sandbox acceptance passed **411 parent checks** and a separate **32 runtime
checks**, covering both install modes, non-admin use, 0.3.1 → 0.3.2 upgrades,
busy guards and profile custody. Six installed/upgraded smokes each passed
61 checks. Its 120.103-second six-icon Performance phase used 22.728% of one CPU
core (1.4205% of the guest), peaked at 147.664 MiB RSS and had an 82.198 ms maximum
GUI heartbeat gap. Exact evidence is in `build/monitor/verified-artifacts-0.3.2.json`.
These instrumented guest results do not establish bare-metal or long-soak performance.
The historical
0.3.1 source validation passed **1,219 tests, 19 skipped** in 107.56 seconds;
the packaged smoke passed **61 checks**, both with native exit 0. The Windows 10
Sandbox matrix passed **411 parent checks**, covering both install modes,
non-admin use, genuine 0.3.0 → 0.3.1 upgrades, busy guards and profile custody.
Its separate runtime report passed **32 checks**. These are instrumented guest
results, not a long-duration soak or proof of comparative speed. The preserved
0.3.0 source baseline passed **1,149 tests, 19 skipped** with native exit 0;
its package passed **57 smoke checks** with native exit 0.
That Windows 10 Sandbox matrix passed **411 parent checks** with zero
failures, covering Monitor's fresh installs, reinstalls, genuine 0.2.0 upgrades,
non-admin use, busy guards and profile custody. The separate runtime report
passed **32 checks**. See its
[exact evidence and remaining limits](docs/FOUNDRY_MONITOR_QUALIFICATION.md). Earlier
Final Zero Windows 10 Sandbox qualification covers fresh installs, reinstalls,
old-version upgrades, running-app guards and uninstall custody in both install
modes, plus a separate standard-user account and disposable registry/task
operations. See the
[evidence, repeat command and remaining limits](docs/WINDOWS_INSTALL_ACCEPTANCE.md).

See [NATIVE_QT_STATUS.md](docs/NATIVE_QT_STATUS.md) for the workflow/backend map,
roadmap reconciliation, and verification scope. Historical test counts in older
handoffs and release notes describe their own revisions.

---

## Quick start

```powershell
python -m pip install -r requirements.txt
python finalzero.py
# Use disposable sample files for scan/archive/restore/delete:
python finalzero.py --demo
```

The native app includes Home, Clean files, Archive & restore, Activity, Startup,
Programs, Registry repair, Schedule, and Settings. Tools also exposes Rewind,
Explorer context menus, custody verification, and the local receipt library.

- **Clean files:** scan or add files, filter results, check exact targets, then
  archive or delete. Permanent deletion requires an explicit typed confirmation.
- **Programs** — review one or more programs, then run official uninstallers
  sequentially. Stop leaves the active vendor running and cancels later items.
  Restart-required outcomes pause removal until Windows restarts; refresh
  Programs and review the remaining registrations anew. Leftover folders and
  Force Remove targets are separate archive/delete choices.
- **Recovery center:** review valid file/registry/startup backups and exact restore
  effects. Changed or unavailable records cannot be restored from a stale review.
- **Registry repair:** recheck selected missing-file references, export first,
  then remove. A failed mutation keeps its valid export and reports failure.
- **Schedule:** create, inspect, run, or remove the Windows task. Scheduled cleanup
  archives eligible files using saved settings; it does not prune the archive.
- **Tray:** open/hide, scan/stop, receipt, archive, system tools, proof export, and
  explicit Quit. Close-to-tray is a saved preference.

The interface uses native model/view tables and background jobs. Its material
surfaces and lower-right maker plaque use the official PF Mark G asset from
The Proof Foundry website, bundled locally with asset provenance.

### Tests and visual checks

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:QT_QPA_PLATFORM = 'offscreen'
python -m pytest -q
python scripts/native_desktop_gate.py --output build/native-review --benchmark
```

Source system-mutation tests use isolated registry and scheduler adapters. They do not
repair the developer’s registry, uninstall real programs, or create host tasks.
Real Windows mutations are qualified separately inside disposable Windows
Sandbox guests. The optional packaged GUI smoke test uses a new temporary demo workspace:

```powershell
dist\Final Zero\FinalZero.exe --smoke-test build/native-smoke.json
```

The report path must be new. A source test result alone does not establish that a
particular packaged executable passed; run the packaged smoke after building.

### Build

```powershell
powershell -ExecutionPolicy Bypass -File build_exe.ps1
# -> dist\Final Zero\FinalZero.exe
# Optional installer build:
powershell -ExecutionPolicy Bypass -File build_installer.ps1
# -> dist\FinalZero-Setup-1.2.0.exe
```

This is local development work. Building does not publish a release, tag a
version, install Explorer commands, or register a cleanup schedule.

### Verify provenance

Release artifacts are built by GitHub Actions and include artifact attestations. After a release is published, download its installer from [Releases](https://github.com/lazelife420-spec/cleanroom-windows/releases):

```powershell
gh attestation verify .\FinalZero-Setup-<version>.exe --repo lazelife420-spec/cleanroom-windows
```

Compare the SHA256 hash against `SHA256SUMS.txt` attached to the same release.
The local v1.2.0 candidate has no published checksum or release attestation;
its tested installer hash is recorded in the [local qualification](docs/WINDOWS_INSTALL_ACCEPTANCE.md).

### Headless (scheduled)

```powershell
FinalZero.exe --headless-clean --config "C:\path\to\config.yaml"
```

---

## Data locations

All local under `%LOCALAPPDATA%\Final Zero\`. Nothing leaves your PC.

Upgrading from Smart Clean? On first launch, Final Zero copies `%LOCALAPPDATA%\SmartClean\` → `Final Zero\`, leaves SmartClean as backup, and writes a **Final Zero Migration Receipt** (`migration_receipt.txt`).

| Path | Purpose |
|------|---------|
| `cleanup_log.json` | Master action log |
| `receipts/` | Final Zero Receipts (cleanup + prune) |
| `audits/` | Proof Pack HTML exports |
| `disk_history.json` | Disk Foresight snapshots |
| `ui_prefs.json` | Historical desktop preferences retained for compatibility |
| `cleanup_config.yaml` | Packaged app scan rules, destinations, and desktop settings |
| `qt-desktop.log` | Native desktop diagnostics |

---

## Architecture

```
brand.py                 # Product identity + data paths
finalzero.py             # Native Qt desktop entry point
final_zero/       # Qt components, virtual tables, worker jobs, application service
startup_manager_gui.py   # Compatibility launcher for the same Qt app
proof.py                 # OS measurement + custody checks
ledger.py                # Activity feed + trust score
audit.py                 # Proof Pack HTML export
receipts.py              # Final Zero Receipts
archive_custody.py       # Archive browser + custody-only prune
program_advice.py        # Local-only uninstall guidance
foresight.py             # Disk-full prediction
timeline.py              # Final Zero Rewind day buckets
uninstaller.py           # Programs list, leftovers, force remove
registry_health.py       # Evidence-based missing-file reference scanners
registry_operations.py   # Export-before-mutation registry journal
task_scheduler.py        # Per-user Windows Task Scheduler adapter
receipt_desktop/         # Qt receipt viewer
```

## Legacy modules

Retired Tk desktop sources are under `legacy/tk_desktop/`; earlier smart-clean
support modules are under the other folders under `legacy/`. They remain development
history and compatibility context, outside the supported Qt desktop build.

---

## License

MIT — see [LICENSE](LICENSE).

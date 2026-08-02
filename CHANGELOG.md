# Changelog

## 2026-08-01 — v1.0.10 UI gate recovery, safety, and build hardening

- **Scanner rescue and contradiction prevention** — Broken reparse points and missing symlink targets no longer halt scans; candidate sets stay consistent across consecutive runs.
- **Custody correctness** — Archive-first semantics enforced in `receipt_core/custody.py`; custody trust score and archive/restore/delete states remain consistent.
- **Conservative boundary-aware leftover matching** — Uninstaller leftover discovery uses strict matching; optional directory and registry targets start unchecked by default.
- **Explicit Force Remove semantics** — Force Remove stays behind Advanced and exposes clear Programs-list-entry and leftover intent; no broad substring matching.
- **Home and suite-shell consolidation** — Home shares the proof dashboard foundation with Cleaner, Archive, and Proof Ledger for consistent geometry and scaling behavior.
- **Settings and page readability** — Page headers and body rows keep controls visible across supported geometries and 150% tk scaling.
- **Uninstaller master/detail redesign** — Clearer master list and detail panel; optional targets start unchecked.
- **Activity Refresh narrow-layout fix** — Trust band and Refresh button coexist at the 920×580 minimum geometry.
- **Testing and gates** — Zero-failure `ui_merge_gates.py` recovery at 1080×700, 1050×680, 920×580, and 1920×1080; isolated temporary test profiles; expanded regression coverage.
- **No behavior changes** — archive-first cleanup, receipts, custody trust score, restore, tray, and `.cleanroom-receipt` file association remain unchanged.

## 2026-07-29 — v1.0.9 All Tools catalog and receipt viewer hardening

- **All Tools page** — New catalog tab with 14 real Cleanroom actions across File Management, System, Proof, and Maintenance & Support sections.
- **Honest Limited badges** — Registry Health and Cleanroom Rewind carry `Limited` badges.
- **No fake tools** — Disk Foresight stays excluded because it has no independent view or usable entry point.
- **Receipt viewer fix** — Fixes a crash when opening `.cleanroom-receipt` files standalone by closing the modal receipt viewer window correctly.
- **Hermetic subprocess test fix** — `test_main_json_output` no longer hangs the test suite and uses an isolated config.
- **No behavior changes** — archive-first cleanup, receipts, custody trust score, restore, tray, and `.cleanroom-receipt` file association remain unchanged.

## 2026-07-09 — v1.0.8 Functionality rescue: real permanent delete flow

- **Permanently Delete Selected from PC** — Archive Review now has a red danger button that permanently removes selected files from their original locations. This is not an archive action and cannot be undone by Cleanroom.
- **Typed DELETE confirmation** — Permanent delete requires the user to type `DELETE` in a confirmation dialog before any file is touched.
- **PC delete receipts** — Every permanent delete writes a `pc_delete_receipt_*.cleanroom-receipt` to the receipts directory, naming every deleted path and byte count.
- **Delete audit log** — Every permanent delete appends an `action: deleted` row to `cleanup_log.json` alongside existing `archived` rows.
- **Delete safety module** — New `delete_safety.py` prevents deletion of system directories, drive roots, program files, and resolves symlinks to block bypass attempts.
- **Context menu delete path** — Right-click on a Cleaner candidate exposes "Permanently delete selected from PC…" for single-item deletes.
- **Broken reparse points no longer kill scan** — Symlinks/junctions pointing to missing targets are skipped gracefully instead of raising an unhandled error.
- **Honest archive/review wording** — "Archive review" copy is accurate: archiving moves files into custody; it does not free disk space yet.
- **Free-space path clarified** — Home and Cleaner direct users to the Archive tab to delete archived copies when they want to reclaim space.

## 2026-07-01 — v1.0.7 Home/Cleaner v2 UI polish

- **Home v2 layout** — Proof Foundry byline now visible on the Home hero at first launch; positions Cleanroom as a Proof Foundry product immediately.
- **Live workflow step strip** — Home page surfaces the archive-first proof-loop workflow steps as a live strip so the product doctrine is visible before the first scan.
- **Shared UI foundations** — Home and Cleaner now share a common widget foundation (`ui/proof_dashboard.py`, `startup_manager_gui.py`) for consistency and easier future polish.
- **No behavior changes** — archive-first cleanup, receipts, custody trust score, restore, tray, and `.cleanroom-receipt` file association are unchanged from v1.0.6.
- **v1.0.7-rc1 superseded** — The stale rc1 tag predated v1.0.6 and is marked superseded in docs. This release is the actual v1.0.7 payload.

## 2026-06-26 — Performance engine for large file sets

- **High-performance scanner** — Rewrote `performance_engine.py` with:
  - Parallel directory scanning via thread pool.
  - SQLite-backed incremental scan state so unchanged files are skipped on repeat runs.
  - Memory-aware governor that pauses work when RSS approaches the configured limit.
  - Memory-mapped hashing for large files and size-first duplicate detection.
  - Built-in `benchmark_scan()` that compares full vs. incremental scan speed.
- **Integration with main.py** — Added `scan_candidates_fast()` and the `--fast-scan` CLI flag; enable via `performance_scan: true` or the `performance` config block.
- **GUI integration** — `startup_manager_gui.py` uses the fast scanner when `performance_scan` is enabled; per-folder skipping is supported in the parallel path.
- **GUI performance settings** — Added an Advanced settings card with toggles/inputs for `performance_scan`, `max_workers`, `memory_limit_mb`, and `incremental`.
- **GUI benchmark button** — Added a **Run Benchmark…** button in the Performance scanner settings that compares full vs. incremental scan speed over the configured folders.
- **Cache management** — Added a **Clear Cache** button in the Performance scanner settings and a `clear_scan_cache()` helper in `performance_engine.py` to reset the incremental scan state.
- **Parallel deduplication** — `dedupe_candidates()` in `main.py` now uses `performance_engine.batch_hash_files()` for parallel hashing, falling back to the sequential `file_hash()` if the engine is unavailable.
- **Tests** — Added `tests/test_performance_engine.py`, fast-scan integration tests, and a `dedupe_candidates` test in `tests/test_main.py`.
- **Documentation** — Added `docs/PERFORMANCE_ENGINE.md` guide and `examples/performance_config.yaml` sample configuration.

## 2026-06-23 — v1.0.6 Proof Foundry branding patch

- **The Proof Foundry™ branding** — README, release notes, app footer, first-run splash, receipt surfaces, and installer metadata identify Cleanroom as a Proof Foundry product.
- **Receipt attribution** — Cleanup, prune, migration, in-app receipt viewer, standalone RECEIPT viewer, and Proof Pack exports include `Product by The Proof Foundry™`.
- **No cleanup behavior changes** — v1.0.6 is a branding patch on top of the shipped v1.0.5 cleanup/proof behavior.

## 2026-06-15 — v1.0.5 proof dashboard consolidation

- **Proof dashboard** — Home, Cleaner, Archive, and Proof Ledger hierarchy polish; scan lifecycle UX hardening.
- **R.E.C.E.I.P.T. identity** — Branded receipt viewer with module/action badges (Preview, Archive Complete, etc.).
- **Scan lifecycle** — Animated scan progress, Stop Scan, rescan reset, receipt-ready gating on Home and Cleaner.
- **Archive custody truth** — Loading card/footer agree; stats show `…` while busy; restore/delete gated until loaded.
- **Context menus** — Right-click actions on Home recommendations, Cleaner candidates, Archive custody, Proof Ledger.
- **Force Remove guardrails** — Confirmation copy, eligibility checks, proof-log intent (no silent destructive paths).
- **Cleanroom → RECEIPT bridge** — Optional “Open in RECEIPT” hand-off from receipt viewer (PR #27).
- **Proof Foundry branding** — Public release surface identifies Cleanroom as built by Proof Foundry.

## 2026-06-12 — v1.0.4 Windows shell UX (tray + receipt file type)

- Responsive layout fix so important controls stay visible at common sizes and 150% scaling.
- Windows notification-area tray icon with Open / Hide / Show / Latest Receipt / Proof Pack / Quit.
- New `.cleanroom-receipt` file type for cleanup and prune receipts; legacy `.txt` receipts remain readable.
- Double-click `.cleanroom-receipt` opens Cleanroom receipt viewer via `--open-receipt` CLI path.
- Installer registers and uninstalls `.cleanroom-receipt` file association cleanly.

## 2026-06-12 — v1.0.3 public docs polish (post-release)

- README: local-only framing, v1.0.3 highlights table, latest release link, 160+ tests.
- RELEASE-v1.0.3: tightened public messaging for archive browser, receipts, prune proof, Force Remove.

## 2026-06-12 — v1.0.3 archive browser, proof honesty, uninstaller guidance

- Archive Browser + in-app receipts (view, copy, open file/folder).
- Archive prune receipts + custody-only prune proof with tiered recommendations.
- Proof Pack trust-score honesty fix: never display `100/100` when any artifact is missing.
- Local-only uninstaller guidance (`program_advice.py`).
- Safer Force Remove: preview, confirmation, registry export before delete, install-folder archive before removal.
- Manual gates: `archive_prune_manual_gate.py`, `force_remove_manual_gate.py`.

## 2026-06-11 — v1.0.2 CustomTkinter UI polish

- CustomTkinter local-only UI shell, receipt printing animation, Proof Output panel.
- Per-user install config on first run; PyInstaller bundles CustomTkinter assets.
- Manual Sandbox proof-loop gate passed; CI release via tag `v1.0.2`.

## 2026-06-10 — Rebrand to Cleanroom
- Product renamed **Smart Clean → Cleanroom** with doctrine: *archive first, prove every action, roll back*.
- New `brand.py`: central identity, `%LOCALAPPDATA%\Cleanroom` data dir; one-time SmartClean→Cleanroom migration with **Cleanroom Migration Receipt** (legacy dir left as backup).
- Feature naming: Cleanroom Receipt, Cleanroom Rewind (was Time Machine), Custody Trust Score, Proof Pack (HTML).
- EXE/installer: `Cleanroom.exe`, `Cleanroom-Setup-1.0.0.exe`. Scheduled task default: `CleanroomDaily`.
- Brand assets: `assets/brand/` (logo, emblem icon, `.ico` for Windows app/installer).
- README rewritten for GitHub launch; MIT LICENSE updated.

## 2026-06-09 — Night, settings/prune/tasks/CI
- New Settings tab (Ctrl+5): edit scan paths (folder picker), archive dir, age thresholds, size/confirm thresholds, archive extensions, exclude patterns, and whitelist in-app; saves to the active config (falls back to the per-user copy if read-only) and re-scans.
- Prune Archive dialog on the Optimizer tab: dry-run preview (count + size) then permanent delete of archived files older than N days, off the UI thread.
- Startup coverage: Task Scheduler logon-triggered tasks now listed (read-only) via `schtasks /Query` with a new "Scheduled Tasks" category and badge.
- GitHub Actions CI (`.github/workflows/ci.yml`): windows-latest, tests, exe build + artifact upload, best-effort installer build.
- 44 tests passing (schtasks CSV parsing + Settings round-trip E2E added); exe + installer rebuilt.

## 2026-06-09 — Night, reversible startup disable
- Disabling a startup entry now backs it up to `%LOCALAPPDATA%\SmartClean\disabled_startup.json` before removing the registry value — disable is fully reversible, matching the archive-first philosophy.
- New "Disabled" category in the Startup sidebar with a header badge; selecting a disabled entry turns the action button into "Re-enable Selected" (restores from backup, with elevation fallback).
- Re-enabling (by any path) consumes the backup; failed restores keep it for retry.
- CLI: `startup_manager_admin.py --list-disabled` and `--restore NAME`.
- 40 tests passing (6 store unit tests + GUI E2E for the Disabled category); exe + installer rebuilt.

## 2026-06-09 — Night, self-contained scheduling
- `SmartClean.exe --headless-clean [--config X] [--dedupe]`: runs the cleaner with no UI and no Python required; appends summaries to `%LOCALAPPDATA%\SmartClean\headless_run.log`. Verified end-to-end against the built exe.
- Scheduling wizard now registers the exe itself when running packaged (`register_task.ps1 -ExePath`); dev runs keep the PowerShell wrapper.
- First-run config generation: packaged app generates `%LOCALAPPDATA%\SmartClean\cleanup_config.yaml` from `%USERPROFILE%` defaults; discovery order is exe-dir → per-user → generate → bundled. GUI's Restore log now follows the config's `log_file`.
- `sign_artifacts.ps1`: signs `dist\SmartClean.exe` + installer via signtool (PFX, store thumbprint, or `-SelfSigned` for local testing).
- Shared `move_duplicates` helper in `main.py`; 33 tests passing (4 new headless/config tests).

## 2026-06-09 — Night, UI polish
- Optimizer dashboard redesigned: animated-free health ring gauge (score + band color) and big stat cards (startup items, cleanup candidates, reclaimable space).
- Branded header: app logo next to the title; status bar gains a hairline separator and version stamp.
- Empty-state hints in Startup/Cleaner/Restore lists (e.g. "Click Scan Now to search…").
- Cleaner rows color-coded by reason (large-file, installer/archive, partial-download, zero-byte).
- Hardened a flaky E2E assertion (log write happens after file moves).

## 2026-06-09 — Night
- App icon (`icon.ico` / `icon.png`): embedded in the exe and shown in the window titlebar.
- Config discovery: frozen exe now prefers an editable `cleanup_config.yaml` next to the exe, falling back to the bundled copy (`main.default_config_path`).
- Restore previews upgraded with Pillow: JPEG/WebP/BMP/ICO/TIFF thumbnails (PNG/GIF still work without Pillow).
- Installer: `installer.iss` (Inno Setup) + `build_installer.ps1`; produces `dist\SmartClean-Setup-1.0.0.exe` with Start Menu/desktop shortcuts and an upgrade-safe config.
- Scheduling wizard resolves `register_task.ps1` via resource lookup so it works from the frozen exe.
- 29 tests passing (added JPEG/text preview E2E test); exe and installer builds verified.

## 2026-06-09 — Evening
- Fixed critical GUI bugs: startup crash (missing `_clear_search_placeholder`), telemetry dialog spliced into `schedule_optimization`, duplicate restore methods shadowing the working ones, missing `datetime` import in `enable_telemetry.py`.
- Replaced cross-thread `after()` calls with a thread-safe queue polled from the Tk main thread (fixes "main thread is not in main loop").
- New `recommendations.py` headless engine: severity-ranked recommendations + health score, rendered in a color-coded table on the Optimizer tab.
- Scheduling wizard: hour/minute spinboxes, Daily/Weekly recurrence with weekday picker; `register_task.ps1`/`run_scheduled.ps1` gained `-Schedule`/`-Days`/`-Dedupe`.
- Cleaner: per-item checkboxes (click, Space, Select All/None, header toggle); Apply archives only checked items; summary shows checked count/size.
- Restore: file preview pane (PNG/GIF images, text snippets) alongside the existing dry-run preview.
- Visual polish (palette, button styles, tab icons, status bar, striped rows, delayed tooltips) and keyboard shortcuts (F5, Ctrl+F, Ctrl+1..4, Escape).
- Added GUI E2E tests (scan → selective apply → restore) and recommendation engine tests: 28 tests passing.
- `build_exe.ps1` now builds the GUI (`SmartClean.exe`, windowed, one-file) and bundles config + scheduling scripts; build verified to launch.

## 2026-06-09
- Implemented Startup Manager with read-only list and registry/folder scanning.
- Added enable/disable startup entry support (requires admin): `--startup-enable name=C:\path\to\app.exe` and `--startup-disable name`.
- Added `startup_manager_gui.py` viewer and admin module `startup_manager_admin.py`.
- Integrated telemetry toggle into GUI and CLI (`--telemetry on|off|status`).
- All tests passing (11 tests).
- Rebuilt EXE with startup manager integration.

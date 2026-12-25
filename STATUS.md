# Project Status — Final Zero

> **2026-11-03 update:** This document preserves historical milestones. The supported desktop now uses Qt/PySide6 throughout; see [current native Qt status](docs/NATIVE_QT_STATUS.md) for entry points, workflow wiring, and verification scope.

Current candidates are **Final Zero 1.2.0** and separate **Shadow State 0.3.2**.
Monitor's expanded features, source/runtime evidence and independent installer
qualification are tracked in [its current record](docs/SHADOW_STATE_QUALIFICATION.md).
Version 0.3.2 improves native tray identities, current-level visibility and paired
graphs, fixes false normalized-history gaps and clipping of old window samples,
and distinguishes paused/stale readings. Tooltips identify the instrument; dark
and light previews retain exact 16/20/24/32 px dimensions. Focused rendering tests
and 20 native tray-fixture checks passed; previews retained exact physical pixels
at 100%, 125% and 150% DPI. The final 0.3.2 suite passed **1,285 tests / 19 skipped**
in 104.80 seconds; packaged smoke passed **61 checks**, both with native exit 0.
Windows 10 Sandbox acceptance passed **411 parent checks**, including both install
modes, non-admin use and 0.3.1 → 0.3.2 upgrades; the separate runtime report passed
**32 checks**. Six installed/upgraded smokes each passed 61 checks.

The current 120.103-second six-icon Performance phase used 22.728% of one CPU
core (1.4205% of the guest), peaked at 147.664 MiB RSS and had an 82.198 ms maximum
GUI heartbeat gap. Hidden six-icon monitoring used 2.966% of one core. These are
instrumented Windows 10 Sandbox measurements, not bare-metal or long-soak results.
Exact evidence was recorded in `build/monitor/verified-artifacts-0.3.2.json` on the
acceptance machine; `build/` artifacts and prior baselines are not committed to this
repository and are not present in this checkout.

The historical 0.3.1 source suite passed **1,219 tests / 19 skipped** in 107.56 seconds;
its packaged smoke passed **61 checks**, both with native exit 0. The Windows 10
Sandbox matrix passed **411 parent checks**, including 0.3.0 → 0.3.1 upgrades in
both install modes and real non-admin use. Its separate runtime report passed
**32 checks**. Activity colors and filters distinguish measured work from Windows state, keep
process identity safe when rows stop matching and preserve saved column layouts
across the new Activity column. Performance graph cards and system-state filters
share the palette and existing sampler; unavailable data remains explicit.

The historical 0.3.1 120.078-second six-icon Performance phase used 22.498% of one CPU
core (1.4062% of the guest), peaked at 148.703 MiB RSS and had a 115.348 ms maximum
GUI heartbeat gap. These are instrumented Windows 10 Sandbox measurements,
not bare-metal, long-duration soak or comparative-speed qualification.

The preserved 0.3.0 source suite passed **1,149 tests / 19 skipped** in 98.47
seconds; its package passed **57 smoke checks**, both with native exit 0.
That Windows 10 Sandbox matrix passed **411 parent checks** with zero
failures, including genuine 0.2.0 → 0.3.0 upgrades in both install modes and
non-admin use. The packaged runtime passed **32 checks**. The
0.2.0 installer is preserved as that historical upgrade baseline; 0.3.1 uses the
preserved 0.3.0 installer. Existing
Final Zero 1.2.0 binaries are retained unchanged.
The prior Final Zero 1.2.0 / Monitor 0.1.0 baseline passed 822 source tests and both
Windows 10 matrices; [historical hashes](docs/WINDOWS_INSTALL_ACCEPTANCE.md)
remain intact. Both current candidates are unsigned, untagged and unpublished.

The 1.2.0 work adds a durable sequential Programs queue with independent Windows
Job watchers, bootstrap-child custody, restart/unknown-result handling and
per-program leftover review. Stop leaves the active vendor running; reopening
recovers its monitor/outcome without relaunch. Optional leftover folders require
a separate archive/delete review. Recovery center combines current file/registry
copies and disabled-startup backups, explains unavailable actions and rechecks
selected records before restore.

Shadow State now has advanced process inspection and reviewed controls,
service start/stop/restart, thirteen system workspaces, process recording and a
native action ledger. Version 0.3.0 adds handle/type/access inspection, global
file-handle search, reviewed normal minidumps, a live session journal and explicit
cached/online update discovery. PE file declarations and a reviewed hash-only
VirusTotal browser link extend executable inspection. Handle queries have owned
helpers and time limits; remote handle closure is not offered.

Performance covers CPU cores, memory, disks, NICs, supported GPU engines and GPU
adapter memory. Installed NVIDIA NVML can add thermal, power, fan and memory
readings; unavailable providers and NPU/other thermal coverage remain explicit.
Up to six tray icons have independent styles, colors and selected devices;
NVML device selection uses stable UUIDs. A C++ Qt model serves the process tree
from batched native counters. In the prior 0.3.0 instrumented Windows 10 guest, the
120.097-second six-icon Performance phase used 21.129% of one CPU core (1.3205%
of the whole guest), peaked at 141.031 MiB RSS and had a 77.228 ms maximum GUI
heartbeat gap. This does not qualify bare-metal overhead or a long-duration soak.

Native Windows CPU/memory and I/O providers release Python's interpreter lock
during system calls. Aggregate and device counters share a frame, and cached
IP-bound membership preserves prior NIC identifiers and totals. Injected slow
native calls verify that Python UI callbacks can continue. The earlier guest
stall and all three failed matrices remain preserved; the exact slow native API
was not proved. QA now measures self-resources on a separate worker, with fresh
phase boundaries, terminal heartbeat gaps and an independent Python heartbeat.
The fourth complete 0.3.0 guest matrix passed; earlier failures remain part of the
qualification record and do not establish one universal cause for every stall.

Monitor has its own Blender-rendered machined instrument and simplified tray
icon, while retaining Final Zero's shared mechanical materials and existing PF
maker plaque. Its executable, settings and installer remain independent. Full
MiTeC parity is not claimed.

The earlier Final Zero source runtime report passed **13 checks**, including a **120-second**
tray-monitor phase: 1.12% of one CPU core, 1.445 MiB RSS growth, 40.942 ms maximum
UI heartbeat gap and 20.355 ms scan-cancellation latency. See
`build/runtime-qualification-final-20261103/runtime-performance.json`. This is
neither a packaged nor a long-duration companion measurement.

The previous **1.1.0 baseline** passed **752 tests / 18 skipped (74.80 seconds)**.
Its Windows 10 Enterprise build 19041 Sandbox matrix passed 235 parent checks,
with nested 14-check non-elevated-user and 12-check real registry/task reports.
Both install modes passed clean install, reinstall, genuine published v1.0.10
upgrade, running-app guards and uninstall custody. The packaging fix included
`win32timezone` for real scheduled execution. These counts do not qualify the
new artifacts. See [evidence and repeat command](docs/WINDOWS_INSTALL_ACCEPTANCE.md).

The owner confirmed Windows 11 access and a signing certificate are unavailable.
ARM, reboot persistence, Explorer restart, remote CI and broad third-party
uninstaller behavior remain unverified. No owner-host installation, uninstall,
registry or task mutations were performed; real mutation acceptance uses only
disposable Windows guests and owned fixtures.

## Historical milestone — 2026-06-26

The remainder preserves the earlier performance-engine integration record.

## Focus at that milestone

Performance engine integration is **complete**. The parallel, incremental scanner is now wired into the core CLI (`main.py`) and the GUI (`startup_manager_gui.py`), with user-facing controls and a benchmark/clear-cache workflow.

## Repo boundary

Final Zero desktop GUI + CLI/headless remains the active supported product path.
Active runtime boundary modules now live at the repo root:

- `cleanup_profiles.py`
- `archive_runtime.py`

Legacy smart-cleaner implementation/docs are archived under
`legacy/final_zero/`, while root `finalzero_config.py`, `archive_manager.py`,
and `smart_scheduler.py` remain compatibility shims.

## What was delivered

### 1. Performance engine (`performance_engine.py`)
- Parallel directory scanning with `ThreadPoolExecutor`
- SQLite-backed incremental scan state
- Memory-aware governor that pauses when RSS approaches the limit
- Memory-mapped hashing for large files
- Size-first duplicate detection
- `benchmark_scan()` for full-vs-incremental comparison
- `clear_scan_cache()` for resetting incremental state

### 2. Core integration (`main.py`)
- `scan_candidates_fast()` — fast path that respects the same candidate rules as the standard scanner, with per-folder skipping support
- `dedupe_candidates()` — uses `performance_engine.batch_hash_files()` for parallel hashing, with a sequential fallback
- CLI flag `--fast-scan`
- Config keys: `performance_scan`, `performance.max_workers`, `performance.memory_limit_mb`, `performance.incremental`

### 3. GUI integration (`startup_manager_gui.py`)
- Scan worker automatically uses `scan_candidates_fast()` when `performance_scan` is enabled
- New **Settings → Advanced → Performance scanner** card with:
  - Enable/disable toggle
  - `Max worker threads` spinbox (`0 = auto`)
  - `Memory limit (MB)` spinbox
  - `Incremental scan` toggle
  - Live status header showing `workers • memory • mode` and an `Enabled`/`Disabled` pill
  - **Run Benchmark…** button (background full vs. incremental benchmark)
  - **Clear Cache** button (resets `performance_cache`, `dedupe_cache`, `benchmark_cache`)
- All settings are saved to/loaded from `cleanup_config.yaml`

### 4. Tests
- `tests/test_performance_engine.py` — engine unit tests
- `tests/test_main.py` — fast scan, folder skipping, dedupe, and config round-trip tests
- **Total: 366 tests passing**

### 5. Documentation
- `docs/PERFORMANCE_ENGINE.md` — updated with GUI integration, benchmark, and cache-clear details
- `README.md` — test count updated to **366+**
- `CHANGELOG.md` — performance engine entries added
- `STATUS.md` — this file

## Files modified in this work

- `performance_engine.py`
- `main.py`
- `startup_manager_gui.py`
- `tests/test_performance_engine.py`
- `tests/test_main.py`
- `docs/PERFORMANCE_ENGINE.md`
- `README.md`
- `CHANGELOG.md`

## Audit results

| Check | Result |
|-------|--------|
| Full test suite | **366 passed** |
| `py_compile startup_manager_gui.py` | OK |
| `py_compile main.py` | OK |
| `py_compile performance_engine.py` | OK |
| `ruff check main.py startup_manager_gui.py performance_engine.py tests/test_main.py tests/test_performance_engine.py` | **All checks passed** |

No regressions detected in the existing test suite.

## Audit findings

- Fixed several pre-existing ruff warnings in `startup_manager_gui.py`:
  - Removed unused local variables (`measured`, `written_to`, `total`, `has_path`).
  - Renamed ambiguous `l` list-comprehension variable to `line`.
  - Auto-fixed whitespace and formatting issues.
- The remaining ruff warnings across the rest of the codebase are primarily pre-existing unused imports (`F401`) and do not affect the performance engine integration.

## Where the project stands

- The performance engine is fully integrated end-to-end.
- The GUI exposes all major performance controls without requiring manual YAML edits.
- Cache management is available for troubleshooting incremental state issues.
- Documentation and changelog are current.

## Potential next steps

- Add a `--benchmark` CLI command that reuses the same benchmark logic as the GUI.
- Expose benchmark results as a saved receipt or HTML proof pack.
- Add telemetry/logging for scan performance metrics (optional, respecting the existing local-only policy).
- Consider moving `STATUS.md` content into a wiki or release notes once the next version is tagged.

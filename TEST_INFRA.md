# E2E Test Infrastructure Specification: Shadow State 0.3.2

**Product**: Shadow State (Windows Process & System Inspector)  
**Publisher**: The Proof Foundry ("A Proof Foundry Instrument")  
**Specification Version**: 0.3.2-E2E  
**Target Environments**: Windows 10 / Windows 11 x64  
**Date**: 2026-11-14  

---

## 1. Test Philosophy & 4-Tier Methodology

Shadow State is a mission-critical Windows NT process and system inspection instrument. To guarantee non-destructive operation, stability, and zero data loss across hostile environments, testing is governed by an **opaque-box, requirement-driven, 4-tier methodology**:

```
+-------------------------------------------------------------------------------+
|                      Tier 4: Real-World Workload Testing                     |
|         (Multi-Step End-to-End Scenarios, Churn, Live Packaged Smoke)         |
+-------------------------------------------------------------------------------+
                                        ^
                                        |
+-------------------------------------------------------------------------------+
|                  Tier 3: Pairwise Combinatorial Testing                       |
|           (Cross-Feature Interactions, State Sync, Shared Samplers)           |
+-------------------------------------------------------------------------------+
                                        ^
                                        |
+-------------------------------------------------------------------------------+
|                    Tier 2: Boundary Value Analysis (BVA)                      |
|       (Buffer Limits, Timeouts, PID Reuse, Access Denied, Formula Defense)    |
+-------------------------------------------------------------------------------+
                                        ^
                                        |
+-------------------------------------------------------------------------------+
|                  Tier 1: Category-Partition Feature Coverage                  |
|           (Nominal Happy-Path Functional Tests for All 46 Features)           |
+-------------------------------------------------------------------------------+
```

### Tier 1: Category-Partition Feature Coverage
- **Purpose**: Validates nominal happy-path functionality for every feature specified in `PROJECT.md`.
- **Methodology**: Systematic partitioning of functional input domains into valid equivalence classes. Every button, column, view model, and inspector tab is exercised under baseline operating conditions.
- **Criteria**: 100% of the 46 features possess dedicated Tier 1 automated unit tests or smoke assertions.

### Tier 2: Boundary Value Analysis & Negative Testing
- **Purpose**: Verifies robustness at system and architectural limits, extreme values, and security boundaries.
- **Methodology**: Stressing boundaries such as:
  - Memory buffer limits (e.g., 512 MiB dump bench bound, 1024 memory region inspection cap).
  - Timeout enforcement (e.g., 60s minidump timeout, 10s handle helper reaper).
  - Race conditions (e.g., PID reuse race between target selection and termination intent).
  - Security boundaries (e.g., formula injection neutralization for spreadsheet exports, kernel object address redaction, protected PID immunity).
  - Hardware & API edge cases (e.g., CPU hot-add/removal, missing GPU sensors, disconnected network adapters).

### Tier 3: Pairwise Combinatorial Testing
- **Purpose**: Exercises interactions between orthogonal features and subsystems to prevent emergent bugs.
- **Methodology**: Testing state synchronization across components:
  - Tray workspace pause/resume lockstep with main shell and system workstations.
  - Shared performance samplers across rolling GraphCards and tray icons.
  - Process inspector modal review locks against rolling graph timers.
  - CSV export combining formula guard, privacy redaction, and cryptographic SHA-256 receipts.
  - Cross-workspace navigation (e.g., Sockets Locator PID Jump into Workspace 1 Process Detail).

### Tier 4: Real-World Workload Testing
- **Purpose**: Validates end-to-end operational workflows that mirror realistic administrator, engineer, and incident responder tasks.
- **Methodology**: Multi-step lifecycle testing on live Windows instances, including the 61-assertion packaged smoke check against compiled `dist\ShadowState\ShadowState.exe`, high-churn process trees, crash dump triage, and non-destructive profile migrations.

---

## 2. Test Architecture & Runtime Environment

### 2.1 Toolchain & Dependencies
- **Operating System**: Windows 10 (Build 19041+) / Windows 11 (Build 22000+) x64.
- **Runtime Binary**: `dist\ShadowState\ShadowState.exe` (SHA-256 verified).
- **Python Execution Engine**: `C:\Python313\python.exe` (Python 3.13.2).
- **Test Framework**: `pytest 9.2.0` (with plugins `anyio-4.10.0`, `cov-4.1.0`, `xdist-3.8.0`, `xonsh-0.22.7`).
- **GUI Engine**: `PySide6` (Qt 6.8.x) with headless execution support.
- **Native Interop**: `pywin32` (`win32api`, `win32gui`, `win32con`, `win32process`), `ctypes` (`ntdll`, `kernel32`, `user32`, `iphlpapi`, `wtsapi32`, `dbghelp`).
- **Telemetry & Media**: `psutil 7.2.2`, `Pillow 11.x`.

### 2.2 Headless Configuration
To enable deterministic, unattended test runs without UI flicker or window focus stealing:
```powershell
$env:QT_QPA_PLATFORM = "offscreen"
$env:PYTHONPATH = "c:\Users\KickA\Final Zero;c:\Users\KickA\Final Zero\foundry_monitor"
```

### 2.3 Directory Layout
```
c:\Users\KickA\Final Zero\
├── foundry_monitor/                  # Core application source
│   ├── app.py                       # Application entry point & smoke runner hook
│   ├── window.py                    # Main shell window & navigation
│   ├── profile.py                   # Profile resolution & migration manager
│   ├── preferences.py               # Settings persistence (preferences.json)
│   ├── process_model.py             # Virtual 12-column process table
│   ├── process_panel.py             # Process view & detail dock
│   ├── process_tools.py             # Process mutation & inspector tabs
│   ├── windows_processes.py         # Native NT buffer query & delta tracker
│   ├── performance.py               # Rolling GraphCards & device views
│   ├── counters.py                  # Performance sampler engines
│   ├── windows_cpu.py               # CPU core breakdown & frequency
│   ├── windows_io.py                # Disk I/O & network adapter telemetry
│   ├── sensors.py                   # NVML GPU & hardware thermal sensors
│   ├── system_panel.py              # System workstations host
│   ├── system_tools.py              # Services, drivers, connections, etc.
│   ├── service_control.py           # Service start/stop/restart controller
│   ├── diagnostics_panel.py         # Diagnostics workspace host
│   ├── dumps.py                     # Bounded minidump bench
│   ├── handles.py                   # System file handle finder broker
│   ├── handle_panel.py              # File handle search UI
│   ├── activity.py                  # Durable actions.jsonl audit logger
│   ├── tray.py                      # Multi-slot tray telemetry & alerts
│   ├── artwork.py                   # Dynamic tray icons & pixel canvas
│   └── version.py                   # Brand version strings & metadata
├── assets/brand/                    # Canonical Shadow Core S multi-res icons
├── tests/                           # Test suite (28 monitor modules + migration)
├── scripts/                         # Verification scripts & smoke runner
└── dist/ShadowState/                # Compiled production distribution
```

---

## 3. Verified Test Runners

The test infrastructure provides five verified, reproducible test runners:

### 3.1 Unit & Integration Test Runner (`pytest`)
Executes 488 automated test cases across 28 monitor modules.
```powershell
# In PowerShell (from repository root c:\Users\KickA\Final Zero):
Set-Location "c:\Users\KickA\Final Zero"
$env:QT_QPA_PLATFORM = "offscreen"
& "C:\Python313\python.exe" -m pytest (Get-ChildItem tests\test_monitor_*.py) -q
```
- **Observed Result**: `487 passed, 1 skipped in ~31s`
- **Exit Code**: `0` (Zero failures, zero errors)
- **Skip Rationalization**: `tests/test_monitor_session_journal.py:65` gracefully skips on non-interactive/headless sessions where `WTSRegisterSessionNotification` returns `WinError 87`.

### 3.2 Packaged Smoke Check Runner (`verify_monitor_smoke.ps1`)
Launches the compiled standalone binary `dist\ShadowState\ShadowState.exe` in smoke mode and validates 61 runtime invariants.
```powershell
Set-Location "c:\Users\KickA\Final Zero"
powershell -File "scripts\verify_monitor_smoke.ps1" -Executable "dist\ShadowState\ShadowState.exe"
```
- **Observed Result**: `Packaged Monitor passed all 61 checks: build\monitor\packaged-smoke-<guid>.json`
- **Execution Time**: ~10.2 seconds
- **Exit Code**: `0`
- **Artifacts Generated**:
  - `build\monitor\packaged-smoke-<guid>.json` (Pass report)
  - `build\monitor\packaged-smoke-<guid>.png` (Main window screenshot)
  - `build\monitor\packaged-smoke-<guid>-performance.png` (Performance tab screenshot)

### 3.3 Profile Migration Test Runner
Tests the centralized profile manager (`foundry_monitor/profile.py`) across all 6 migration scenarios (M1-M6).
```powershell
Set-Location "c:\Users\KickA\Final Zero"
& "C:\Python313\python.exe" -m pytest tests/test_monitor_profile_migration.py -v
```
- **Target Pass**: 6/6 scenarios (Clean install, standard upgrade, idempotency, non-destructive merge, symlink rejection, corrupted recovery).

### 3.4 Brand Icon Suite Generator & Verifier
Validates and generates the full multi-resolution icon suite for Shadow Core S.
```powershell
Set-Location "c:\Users\KickA\Final Zero"
& "C:\Python313\python.exe" scripts/generate_shadow_state_icons.py
```
- **Observed Result**: `Shadow State icon suite verified across all sizes.`
- **Exit Code**: `0`

### 3.5 Packaging & Bytecode Verification Runner
Inspects compiled `PYZ.pyz` in the standalone binary, verifying bytecode equivalence with source, bundled DLLs, and PE VersionInfo resources.
```powershell
Set-Location "c:\Users\KickA\Final Zero"
& "C:\Python313\python.exe" scripts/verify_monitor_package.py --executable dist/ShadowState/ShadowState.exe
```

---

## 4. Complete Feature Inventory & 4-Tier Coverage Matrix

Every feature identified in `PROJECT.md` is mapped across all four testing tiers:

| # | Feature Name | Tier 1: Feature Coverage | Tier 2: Boundary & Corner Cases | Tier 3: Cross-Feature Interactions | Tier 4: Real-World Scenarios | Status |
|---|--------------|--------------------------|--------------------------------|-----------------------------------|------------------------------|--------|
| **1** | Process Inventory & Virtual Model | Sortable virtual table with PID, Exe, CPU%, RSS, IO; nominal cell paint (`test_monitor_process_model.py`) | Invalid buffer offsets rejected, index out-of-bounds safety, empty filters (`test_monitor_windows_processes.py`) | One proxy refresh per frame preserves active user sort and filter state | Rapid process churn under load; exiting subtrees cleanly reaped | **COMPLETE** |
| **2** | Multi-Mode Layout | Hierarchy selector for Flat List vs Process Tree grouping | Orphan nodes, cycles, and reused parents handled without unreachable rows | Tree layout + Activity filter direct counts exclude ancestors | Hierarchy collapse/expand during multi-process lifecycle | **COMPLETE** |
| **3** | Sampling Clock & Rate Selector | Polling rate control (0.5s, 1s, 2s, 5s) with pause toggle | Pause/resume and stale retained readings; cached fallback not recorded as fresh | Tray pause and main shell resume synchronize lockstep across all workspaces | Long-running monitoring session with extended pause/resume | **COMPLETE** |
| **4** | Process Detail Dock & Empty State | Bottom dock displaying active process summary or empty placeholder | Exited process selection clears dock; Access Denied returns explicit state | Selection locked during background activity updates; PID reuse clears target | Selection, inspection, and lifecycle monitoring of live child process | **COMPLETE** |
| **5** | Process Inspector Dialog | Deep inspection dialog with live graphs and 8 detail tabs | Generation changes discard inspection result; modal escape cleanup | Modal review reserves worker against background graph timer | Full child inspection lifecycle (`qa.py`) | **COMPLETE** |
| **6** | Threads Inspector Tab | Virtual table of threads with user/kernel CPU seconds | Inaccessible threads on protected/system processes return clean error | Threads table live refresh concurrent with process CPU graph update | Live thread enumeration of multi-threaded application | **COMPLETE** |
| **7** | Modules Inspector Tab | Virtual table of loaded DLLs and memory modules | Truncated module paths, unloaded DLLs, and WoW64 module translation | Modules tab + Authenticode verification tab cross-check | Full DLL inventory audit of active application | **COMPLETE** |
| **8** | Memory Map Inspector Tab | Bounded virtual memory regions query via `VirtualQueryEx` | Query bounded to 1024 regions to prevent memory exhaustion | Memory map regions + Commit/RSS counters cross-check | Virtual memory fragmentation analysis | **COMPLETE** |
| **9** | Windows HWND Inspector Tab | Inventory of visible and child top-level window handles | Console/headless processes with 0 HWNDs; cloaked/hidden UWP windows | Inspector HWND tab ↔ System Tools Top-Level Windows Inventory | Locating hung GUI window belonging to misbehaving process | **COMPLETE** |
| **10** | File Handles Inspector Tab | Accessible regular file handles held by target process | Malformed handle tables rejected; named pipes omitted to prevent thread hangs | Inspector Handles ↔ System File Handle Finder cross-check | Detecting locked files held by process prior to file operation | **COMPLETE** |
| **11** | Network Sockets Tab | Local and remote endpoint socket connections for process | Adapter linked lists stay inside buffer; IPv6 scope preservation | Sockets tab ↔ System Tools Sockets Locator PID jump navigation | Socket leak diagnosis on server/client process | **COMPLETE** |
| **12** | Executable Verification Tab | Computes SHA-256 and verifies local cached Authenticode trust | Reputation never contacts external service; invalid hash rejected | Verification Tab + Triple-Anchor Process Verification | Unsigned binary triage in incident response workflow | **COMPLETE** |
| **13** | Instrument Beam Header | Compact status banner with mode, CPU/RAM summaries, clock | Uninitialized counters render explicit `--`; paused state switches tone | Clicking CPU/RAM reading navigates directly to Performance Workspace | Live header telemetry tracking during system benchmark | **COMPLETE** |
| **14** | Performance Overview Page | 4 continuous rolling GraphCards: CPU%, Memory, Disks, Network | Counter failure is partial without inventing zeroes or false health | Totals and device rates share single atomic timestamp | Continuous multi-device load monitoring | **COMPLETE** |
| **15** | CPU Cores Panel | Logical processor breakdown table + utilization GraphCard | Processor count bounded; handles CPU hot-add and dynamic core removal | CPU Cores Panel + Single-core affinity pinning in Process Inspector | High-concurrency core utilization and throttling analysis | **COMPLETE** |
| **16** | Disk Throughput Panel | Per-disk Read/Write Bps, IOPS, Busy % + GraphCard | Buffer growth closes open handles; error states handled gracefully | Disk Throughput Panel + Diagnostics Minidump Bench write tracing | Heavy I/O bottleneck tracing during large file operations | **COMPLETE** |
| **17** | Network Adapters Panel | Link status, Mbps, Bps, errors/drops, IP addresses | Malformed native interface tables rejected and freed safely | Network Adapters Panel ↔ Network Adapters Workstation | Tracking network adapter saturation and packet drops | **COMPLETE** |
| **18** | GPU Engines Panel | Physical GPU 3D/Compute engine utilization table | Systems without discrete GPU render explicit `UNAVAILABLE` | GPU Engines Panel + Tray GPU telemetry slot | 3D rendering / Compute engine workload profiling | **COMPLETE** |
| **19** | Sensors & GPU Memory Panel | Hardware thermal sensors, VRAM used/total, Power, Fan | Missing GPU memory does not become zero; out-of-range sensor defense | Selected tray channels render correct sensor device or gap | Thermal throttling detection under sustained compute load | **COMPLETE** |
| **20** | Performance History Export | CSV export (`shadow-state-performance.csv`) | Empty history buffers (0 samples); missing metric gaps marked as NaN | History Export + Formula Guard + Privacy Redaction Filter | Multi-minute telemetry log capture and audit export | **COMPLETE** |
| **21** | Services Management Workstation | Windows services inventory with Start/Stop/Restart | Active dependent blocks stop; cancelled restart stops cleanly | Durable service intent in `actions.jsonl` precedes execution | Triage stopped service, review dependencies, restart | **COMPLETE** |
| **22** | Driver Inventory Workstation | Read-only kernel and filesystem drivers inspection | Strict read-only enforcement: absolute refusal to mutate kernel drivers | Driver search + State filtering (Kernel vs Filesystem) | Third-party kernel driver security audit | **COMPLETE** |
| **23** | Sockets & Connection Locator | System-wide TCP/UDP connection list with PID jump | Rapid connection churn; unmapped PIDs; ephemeral socket states | Sockets Locator + Double-click PID Jump navigates to Workspace 1 | Identifying rogue listener port and tracing to executable | **COMPLETE** |
| **24** | Network Adapters Workstation | Interface link, addresses, MTU, cumulative packets/bytes | Virtual adapters, loopback interfaces, disconnected interfaces | Adapters Workstation + Network Adapters Performance Panel | System network configuration and MTU audit | **COMPLETE** |
| **25** | Terminal Sessions Workstation | Local WTS sessions and terminal state monitoring | Disconnected RDP sessions; non-interactive WTS fallback (`WinError 87`) | Terminal Sessions Workstation + Machine Event Journal | Multi-user session switch and disconnect tracking | **COMPLETE** |
| **26** | Local Users Workstation | Local account names, full name, status, SID | Disabled/locked accounts; built-in system accounts (`SYSTEM`, etc.) | Local Users Workstation + Process Inventory user mapping | Administrative privilege and rogue user audit | **COMPLETE** |
| **27** | Autorun Entries Workstation | Run, RunOnce, Startup folder, Logon scheduled tasks | Complex quoted command lines; targets never export arguments | Autoruns Workstation + Authenticode verification of binaries | Persistence triage on compromised machine | **COMPLETE** |
| **28** | Machine Event Journal | Windows System Event Log metadata inspection | Metadata-only review; never reads Security log or message inserts | Event Journal + Session Events subscription | Correlating system crash event with process timeline | **COMPLETE** |
| **29** | System Hardware & OS Summary | CPU model, RAM topology, BIOS, OS build, displays | Virtual machine environments with missing BIOS serials | Hardware Summary + CPU Cores Panel capacity alignment | Generating complete forensic system specification | **COMPLETE** |
| **30** | Windows Update History | Local Windows Update Agent cached history review | Strictly offline by default; disabled service explicitly reported | Online query requires explicit opt-in confirmation dialog | Post-patch verification of installed hotfixes | **COMPLETE** |
| **31** | Top-Level Windows Inventory | System-wide top-level window list with HWND, Class, Rect | Hidden, zero-sized, or cloaked UWP windows; non-ASCII titles | Top-Level Windows + PID Jump to Workspace 1 | Locating invisible background window holding focus | **COMPLETE** |
| **32** | Bounded Minidump Bench | Triage minidump capture to local fixed drive (max 512 MiB) | Oversized (>512 MiB) dumps rejected; 60s timeout reaps worker; no overwrite | Intent journal failure prevents capture; custody released on finish | Capturing crash minidump of hung process with SHA-256 | **COMPLETE** |
| **33** | System File Handle Finder | Search for processes holding locks on specific files/folders | Broker timeout kills only owned helper; stale PID generation rejected | Search results survive background process polling | Finding and closing locked DLL preventing application update | **COMPLETE** |
| **34** | Activity Audit Journal Dialog | Rolling audit of process/service modifications from `actions.jsonl` | Missing/corrupt journal renders clean table; write failure halts action | Activity Audit Dialog + Process mutations + Service actions | Comprehensive audit review of all destructive modifications | **COMPLETE** |
| **35** | Multi-Slot Tray Telemetry | Up to 6 simultaneous multi-res tray icons with independent metrics | Disabling icons restores hidden window; explorer crash recovery | Logo-only idle has no sampler, but performance view shares it | Running 6 simultaneous tray monitors while minimized | **COMPLETE** |
| **36** | High-DPI Pixel Previews | Interactive tray icon designer with 1:1 pixel grid previews | Fractional scaling (125%, 150%); extreme value number rendering | Color picker updates preview and live icon dynamically | Customizing tray theme across DPI transitions | **COMPLETE** |
| **37** | Threshold Alert Notifications | Configurable desktop notifications for sustained CPU/RAM spikes | Missing or stale samples reset accumulator; single spikes ignored | Alerts can sample with logo only; pause signal non-reentrant | Sustained CPU load triggers alert; clicking restores app | **COMPLETE** |
| **38** | Triple-Anchor Process Verification | Verification of (PID, create_time, executable) before mutations | PID reuse after intent prevents mutation; virtual exe rejected | Triple-anchor + Durable intent record in `actions.jsonl` | Terminating high-churn process without mis-targeting | **COMPLETE** |
| **39** | Protected Process Immunity | Absolute refusal to terminate system PIDs, self, or shell | System PID 0, PID 4, `csrss`, `smss`, `lsass`, `services`, shell immune | Tree termination containing protected ancestor halts safely | Killing critical system service refused with error dialog | **COMPLETE** |
| **40** | Tree Termination Re-validation | Atomic parent-child graph verification before terminating tree | Tree changed during review requires new review; deepest-first reap | Deepest-first tree termination + Durable audit logging | Terminating runaway build tree (compiler + child linkers) | **COMPLETE** |
| **41** | Cryptographic Export Receipts | Exporting tables with reproducible SHA-256 digest in status bar | Empty table exports compute reproducible hash; failure handled cleanly | Export + SHA-256 calculation + Status bar receipt + Journal | Forensic snapshot export with verifiable SHA-256 receipt | **COMPLETE** |
| **42** | Formula-Injection Neutralization | Automatic prepending of `'` to values beginning with `=`, `+`, `-`, `@` | Leading spaces before formula symbols; normal negative numbers safe | Formula Guard + Performance History Export + CSV Export | Exporting process list containing hostile spreadsheet formula | **COMPLETE** |
| **43** | Privacy Redaction Filter | Redacts usernames and user paths on export | Redacts `C:\Users\<user>` and `DOMAIN\user`; case-insensitive | Privacy Redaction + JSON Snapshot + CSV Export + Receipts | Sharing sanitized diagnostic bundle with external support | **COMPLETE** |
| **44** | The Shadow Core Emblem | Multi-resolution S emblem in title beam, window icon, and tray | Missing asset fallback to programmatic geometry; multi-res sizes | Emblem rendered across Title Beam, Window, Taskbar, and Tray | Brand visual consistency verification on high-DPI | **COMPLETE** |
| **45** | Canonical Proof Foundry MakerPlaque | Machined alloy plaque with PF Mark G header anchored at bottom right | Minimum window size (900x580) keeps plaque unclipped; theme contrast | MakerPlaque anchored alongside status messages and receipts | Publisher authenticity verification on every workstation | **COMPLETE** |
| **46** | Seamless Profile Migration | Safe migration of `%LOCALAPPDATA%/FoundryMonitor` to `ShadowState` | Scenarios M1-M6 + destination link refusal | Profile Migration + Preferences loading + Action journal | Seamless upgrade from Foundry Monitor to Shadow State | **COMPLETE** |

---

## 5. Real-World Application Scenarios (Tier 4)

To satisfy Tier 4 qualification, five comprehensive end-to-end operational scenarios are formalized below:

### Scenario 1: Rogue Process Triage & Safe Termination
- **Objective**: Identify a rogue CPU-intensive background process, perform deep diagnostic inspection without mutating state, attempt non-destructive thread suspension, and safely terminate with triple-anchor verification and durable audit journaling.
- **Workflow**:
  1. Process Inventory sorts processes by CPU% descending. Rogue worker process identified (`acceptance-child`).
  2. Double-click opens `ProcessInspector` dialog.
  3. Validate Threads Tab: Inspect user/kernel CPU seconds across all OS threads.
  4. Validate Modules Tab: Inspect loaded DLLs and memory modules; confirm binary path.
  5. Validate Executable Verification Tab: Compute SHA-256 digest and verify cached Authenticode signature.
  6. Action: Lower process priority (`Below Normal`). Confirm immediate kernel update.
  7. Action: Restrict CPU core affinity to Core 0. Confirm affinity mask update.
  8. Action: Suspend target threads via NT API; verify target stops accumulating CPU cycles.
  9. Action: Resume target threads.
  10. Action: Request Process Termination. Confirm triple-anchor validation check: `(PID, create_time, executable_path)` matches the running instance. Confirm process is NOT protected (PID != 0, != 4, != self, != `csrss`).
  11. Durable Record: Validate that `actions.jsonl` logs two entries: `requested` intent before API call, and `completed` result with exit code after termination.
- **Verification**: Fully exercised in `scripts/verify_monitor_smoke.ps1` (`owned_child_*` assertions).

### Scenario 2: Heavy I/O & CPU Bottleneck Analysis
- **Objective**: Monitor system under heavy concurrent disk and CPU load, track device throughput in real time, adjust sampling resolution, and export audit-ready CSV performance data.
- **Workflow**:
  1. Navigate to Workspace 2 (Performance).
  2. Rolling GraphCards display real-time CPU%, Memory Commit/Physical, Disk Read/Write Bps, and Network Bps.
  3. Switch sampling clock from 1.0s to 0.5s high-resolution mode; verify GraphCard tick frequency doubles without UI jitter.
  4. Drill into Disk Throughput sub-panel: Validate per-physical-disk Read Bps, Write Bps, IOPS, and Queue Depth.
  5. Drill into CPU Cores sub-panel: Validate logical processor utilization bar chart across all hardware threads.
  6. Pause telemetry sampling: Confirm GraphCards freeze and status bar displays explicit `PAUSED` indicator.
  7. Export Performance History: Save snapshot to `shadow-state-performance.csv`.
  8. Invariant Checks: Confirm CSV formulas are neutralized (e.g., `'` prepended to hostile fields), usernames are redacted, and status bar displays the computed SHA-256 digest of the export file.
- **Verification**: Exercised in `tests/test_monitor_performance.py` and `qa.py`.

### Scenario 3: Sockets & File Handle Leak Investigation
- **Objective**: Investigate an application holding locked files and open network sockets, correlate sockets to processes, and triage locked file handles without hanging GUI threads.
- **Workflow**:
  1. Navigate to Workspace 3 (System Tools) -> Sockets & Connection Locator.
  2. Filter active TCP connections by port 8080 or local endpoint.
  3. Locate target socket connection row; double-click PID Jump to navigate directly to owning process in Workspace 1.
  4. Switch to Workspace 4 (Diagnostics) -> System File Handle Finder.
  5. Input target locked filename (e.g., `audit.log` or `data.db`).
  6. Broker spawns isolated helper process to scan Windows object namespace (`\Device\HarddiskVolume...`).
  7. Verify named pipes are omitted to prevent thread blocking (`NtQueryObject` hang defense).
  8. Result displays exact process holding the file lock, along with process start time and handle permissions.
  9. Broker reaps helper subprocess within 10s budget and frees private temp directory.
- **Verification**: Exercised in `tests/test_monitor_handles.py` and smoke assertions 32-42.

### Scenario 4: Multi-Slot Tray Monitoring & Sustained Alerting
- **Objective**: Configure independent system telemetry monitors across Windows system notification area (tray), verify high-DPI rendering, configure threshold alerts, and test main-window minimize/restore synchronization.
- **Workflow**:
  1. Open Preferences -> Tray Workspace configuration.
  2. Configure Slot 1: Total CPU utilization (Signal Teal graph, 16x16 icon).
  3. Configure Slot 2: Physical Memory utilization (Fault Ember bar, 16x16 icon).
  4. Configure Slot 3: Primary Disk Throughput (Read/Write activity meter).
  5. Configure Slot 4: Hardware GPU Engine utilization.
  6. Configure Slot 5: Thermal sensor temperature reading.
  7. Configure Slot 6: Static Shadow Core S brand emblem.
  8. Verify 1:1 Pixel Previews in tray configuration designer match exact physical rendering.
  9. Configure Threshold Alert: Sustained CPU > 90% for >= 3 consecutive polling samples.
  10. Minimize Shadow State main window to system tray.
  11. Trigger simulated CPU load: Verify threshold notification balloon fires.
  12. Click tray icon: Main window restores instantly to foreground with all workspaces intact.
- **Verification**: Exercised in `tests/test_monitor_tray.py` and smoke assertions 10-13.

### Scenario 5: Seamless Profile Migration & Backward Compatibility
- **Objective**: Upgrade an existing Foundry Monitor installation to Shadow State 0.3.2 without losing preferences, activity journals, or session history, while maintaining non-destructive backup guarantees.
- **Workflow**:
  1. Simulate legacy environment: `%LOCALAPPDATA%/FoundryMonitor` populated with `preferences.json`, `actions.jsonl`, and `session-events.jsonl`.
  2. Launch Shadow State 0.3.2 executable.
  3. Profile Manager (`foundry_monitor/profile.py`) initializes.
  4. Detects presence of `%LOCALAPPDATA%/FoundryMonitor` and absence of `%LOCALAPPDATA%/ShadowState`.
  5. Verifies legacy path is not a symlink or directory junction (security abort on junction).
  5b. Verifies destination path (%LOCALAPPDATA%/ShadowState) is not a symlink or directory junction (security abort on destination junction).
  6. Calculates pre-migration SHA-256 checksums of all legacy files.
  7. Atomically copies files to `%LOCALAPPDATA%/ShadowState`.
  8. Verifies post-copy SHA-256 checksums match exactly.
  9. Writes `migration_receipt.txt` detailing timestamp, migrated file hashes, and status.
  10. Leaves original `%LOCALAPPDATA%/FoundryMonitor` completely intact as an immutable recovery backup.
  11. Subsequent launches detect `migration_receipt.txt` and return idempotently in 0ms without re-copying.
- **Verification**: Scoped in `tests/test_monitor_profile_migration.py` (16 tests covering Scenarios M1-M6, destination junction refusal, and helper path resolution).

---

## 6. Coverage Thresholds & Minimum Pass Metrics

To qualify Shadow State 0.3.2 for production release, the test infrastructure enforces the following quantitative gates:

| Tier | Minimum Required Cases | Current Verified Baseline | Pass Requirement |
|---|---:|---:|---|
| **Tier 1: Feature Coverage** | >= 46 tests | 240+ tests across 29 modules | 100% Pass |
| **Tier 2: Boundary & Corner Cases** | >= 90 tests | 160+ tests across 29 modules | 100% Pass |
| **Tier 3: Cross-Feature Interactions** | >= 60 tests | 88+ tests across 29 modules | 100% Pass |
| **Tier 4: Real-World Scenarios** | 5 Scenarios + 61 Smoke checks | 5 Scenarios + 61 Smoke assertions | 100% Pass (61/61) |
| **Overall Unit Suite** | >= 545 tests | 556 collected (555 passed, 1 skipped) across 29 modules + Challenger E2E | Zero Regressions (0 Failures) |
| **Profile Migration (M1)** | 6 Scenarios | 16 tests (Scenarios M1–M6 + destination link refusal) | 100% Pass (16/16) |
| **Packaging Parity** | 1 Suite | Verified runtime DLLs, brand assets & PE VersionInfo (The Proof Foundry / Shadow State) | 100% Pass |

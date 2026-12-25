# Project: Shadow State (Windows Process & System Inspector)

## Architecture
Shadow State is an independent standalone Windows Process & System Inspector published by The Proof Foundry ("A Proof Foundry Instrument").
The application is built on PySide6 (Qt 6.x) with an underlying native Windows NT API layer (ctypes / pywin32) for asynchronous inspection.

### Architectural Subsystems & Workspaces
1. **Shell & Window Host**: `foundry_monitor/app.py`, `window.py`, `version.py`. Manages main window, single-instance mutex (`InstallationGuard`), instrument beam header, status bar with native `SHADOW STATE · 0.3.2` badge and canonical `MakerPlaque`.
2. **Workspace 1: Processes**: `process_model.py`, `process_panel.py`, `process_tools.py`, `windows_processes.py`. Virtual process tree/flat list (12 columns), process detail dock, deep `ProcessInspector` dialog (threads, modules, memory map, windows, handles, sockets, Authenticode verification).
3. **Workspace 2: Performance**: `performance.py`, `counters.py`, `windows_cpu.py`, `windows_io.py`, `sensors.py`. Instrument beam, rolling GraphCards (CPU, RAM, Disks, Network), device sub-panels (cores, disks, network, GPU engines, sensors/VRAM), CSV export.
4. **Workspace 3: System Tools**: `system_panel.py`, `system_tools.py`, `service_control.py`. 11 standard workstations (Services, Drivers, Connections, Adapters, Sessions, Users, Autoruns, Journal, System, Updates, Windows) + Update discovery + Session journal.
5. **Workspace 4: Diagnostics**: `diagnostics_panel.py`, `dumps.py`, `handles.py`, `handle_panel.py`, `activity.py`. Bounded minidump bench, system file handle finder, activity audit ledger (`actions.jsonl`).
6. **Workspace 5: Tray Workspace**: `tray.py`, `artwork.py`, `preferences.py`. Up to 6 simultaneous multi-res tray icons with independent metrics, 1:1 pixel previews, threshold alerts, pause/resume.
7. **Profile & State Management**: `profile.py`, `preferences.py`. Centralized profile resolution (`%LOCALAPPDATA%/ShadowState`) with atomic non-destructive migration from `%LOCALAPPDATA%/FoundryMonitor`.

---

## Feature Inventory
Every feature identified during Phase 0 Survey is mapped below to an assigned milestone.

| # | Feature | Description | Milestone | Source |
|---|---------|-------------|-----------|--------|
| 1 | Process Inventory & Virtual Model | Sortable virtual table rendering PID, exe, CPU%, RSS, IO Bps, state | M3 | survey |
| 2 | Multi-Mode Layout | Hierarchy selector for Flat List vs Process Tree grouping | M3 | survey |
| 3 | Sampling Clock & Rate Selector | Real-time polling rate control (0.5s, 1s, 2s, 5s) with pause toggle | M3 | survey |
| 4 | Process Detail Dock & Empty State | Bottom dock displaying active process summary or empty placeholder | M3 | survey |
| 5 | Process Inspector Dialog | Standalone deep inspection dialog with live graphs and 8 detail tabs | M3 | survey |
| 6 | Threads Inspector Tab | Virtual table of process threads with user/kernel CPU seconds | M3 | survey |
| 7 | Modules Inspector Tab | Virtual table of loaded DLLs and memory modules | M3 | survey |
| 8 | Memory Map Inspector Tab | Bounded virtual memory regions query via VirtualQueryEx metadata | M3 | survey |
| 9 | Windows HWND Inspector Tab | Inventory of visible and child top-level window handles for process | M3 | survey |
| 10 | File Handles Inspector Tab | Accessible regular file handles held by target process | M3 | survey |
| 11 | Network Sockets Tab | Local and remote endpoint socket connections for process | M3 | survey |
| 12 | Executable Verification Tab | Computes SHA-256 and verifies local cached Authenticode trust | M3 | survey |
| 13 | Instrument Beam Header | Compact status banner with mode, CPU/RAM summaries, clock | M3 | survey |
| 14 | Performance Overview Page | 4 continuous rolling GraphCards: CPU%, Memory, Disks, Network | M3 | survey |
| 15 | CPU Cores Panel | Logical processor breakdown table + dedicated utilization GraphCard | M3 | survey |
| 16 | Disk Throughput Panel | Per-disk Read/Write Bps, IOPS, Busy % + GraphCard | M3 | survey |
| 17 | Network Adapters Panel | Link status, Mbps, Bps, errors/drops, IP addresses | M3 | survey |
| 18 | GPU Engines Panel | Physical GPU 3D/Compute engine utilization table | M3 | survey |
| 19 | Sensors & GPU Memory Panel | Hardware thermal sensors, VRAM used/total, Power, Fan | M3 | survey |
| 20 | Performance History Export | CSV export (`shadow-state-performance.csv`) with formula guard | M2 | survey |
| 21 | Services Management Workstation | Windows services inventory with reviewed Start/Stop/Restart | M3 | survey |
| 22 | Driver Inventory Workstation | Read-only kernel and filesystem drivers inspection | M3 | survey |
| 23 | Sockets & Connection Locator | System-wide TCP/UDP connection list with PID jump | M3 | survey |
| 24 | Network Adapters Workstation | Interface link, addresses, MTU, cumulative packets/bytes | M3 | survey |
| 25 | Terminal Sessions Workstation | Local WTS sessions and terminal state monitoring | M3 | survey |
| 26 | Local Users Workstation | Local account names, full name, status, SID | M3 | survey |
| 27 | Autorun Entries Workstation | Run, RunOnce, Startup folder, Logon scheduled tasks inspection | M3 | survey |
| 28 | Machine Event Journal | Windows System Event Log metadata inspection | M3 | survey |
| 29 | System Hardware & OS Summary | CPU model, RAM topology, BIOS, OS build, displays | M3 | survey |
| 30 | Windows Update History | Local Windows Update Agent cached history review | M3 | survey |
| 31 | Top-Level Windows Inventory | System-wide top-level window list with HWND, Class, Title, Rect | M3 | survey |
| 32 | Bounded Minidump Bench | Triage minidump capture to local fixed drive (max 512 MiB, 60s) | M3 | survey |
| 33 | System File Handle Finder | Search for processes holding locks on specific files/folders | M3 | survey |
| 34 | Activity Audit Journal Dialog | Rolling audit of process/service modifications from actions.jsonl | M2 | survey |
| 35 | Multi-Slot Tray Telemetry | Up to 6 simultaneous multi-res tray icons with independent metrics | M3 | survey |
| 36 | High-DPI Pixel Previews | Interactive tray icon designer with 1:1 pixel grid previews | M3 | survey |
| 37 | Threshold Alert Notifications | Configurable desktop notifications for sustained CPU/RAM spikes | M3 | survey |
| 38 | Triple-Anchor Process Verification | Verification of (PID, create_time, executable) before mutations | M3 | survey |
| 39 | Protected Process Immunity | Absolute refusal to terminate system PIDs, self, or shell | M3 | survey |
| 40 | Tree Termination Re-validation | Atomic parent-child graph verification before terminating tree | M3 | survey |
| 41 | Cryptographic Export Receipts | Exporting tables with reproducible SHA-256 digest in status bar | M3 | survey |
| 42 | Formula-Injection Neutralization | Automatic prepending of `'` to values beginning with `=`, `+`, `-`, `@` | M2 | survey |
| 43 | Privacy Redaction Filter | Redacts usernames and user paths on export | M3 | survey |
| 44 | The Shadow Core Emblem | Multi-resolution S emblem in title beam, window icon, and tray | M3 | survey |
| 45 | Canonical Proof Foundry MakerPlaque | Machined alloy plaque with PF Mark G header anchored at bottom right | M2 | survey |
| 46 | Seamless Profile Migration | Recognition and safe migration of `%LOCALAPPDATA%/FoundryMonitor` | M1 | survey |

---

## Milestones

| # | Name | Scope | Dependencies | Status |
|---|------|-------|-------------|--------|
| M1 | Profile Migration & Backward Compatibility | Implement centralized `foundry_monitor/profile.py` with atomic, idempotent migration from `%LOCALAPPDATA%/FoundryMonitor` to `%LOCALAPPDATA%/ShadowState`. Refactor callers. Implement 6-scenario verification test suite `tests/test_monitor_profile_migration.py`. | none | COMPLETED |
| M2 | Brand Decoupling & Voice Consistency | Refactor residual 17 "Foundry Monitor" string leaks to "Shadow State" across dialogs, tray, CLI, and version metadata. Retain The Proof Foundry publisher anchor, status bar MakerPlaque, window title "Shadow State — The Proof Foundry", and brand voice "Nothing runs unseen". | M1 | COMPLETED |
| M3 | Multi-Workspace Polish & Packaging Parity | Verify all 5 workspaces (Processes, Performance, System Tools, Diagnostics, Tray). Verify asset rendering from `assets/brand/`. Update packaging verification script for `ShadowState.exe`. Run full 512 unit tests and 61/61 smoke assertions. | M1, M2 | COMPLETED |
| M4 | Final Qualification, Forensic Audit & Defensible Report | Run E2E Test Suite validation (Tiers 1-4) + Tier 5 Adversarial Coverage Hardening. Strict bytecode package parity verified (46 modules, 86 artwork files). Compile Defensible Teamwork Audit Report and update qualification records. | M3 | COMPLETED |

---

## Interface Contracts

### Profile Manager ↔ Application Subsystems
- Module: `foundry_monitor/profile.py`
- Functions:
  - `profile_dir() -> Path`: Returns the canonical `%LOCALAPPDATA%/ShadowState` path, ensuring migration has run.
  - `ensure_migrated(base_dir: Optional[Path] = None) -> Tuple[bool, Optional[Path]]`: Non-destructively migrates `%LOCALAPPDATA%/FoundryMonitor` to `%LOCALAPPDATA%/ShadowState`. Writes `migration_receipt.txt`. Rejects symlinks/junctions. Verifies pre- and post-copy SHA-256 digests. Leaves legacy directory as immutable backup. Idempotent.
  - `preference_path() -> Path`: Returns `profile_dir() / 'preferences.json'`.
  - `action_journal_path() -> Path`: Returns `profile_dir() / 'actions.jsonl'`.
  - `session_journal_path() -> Path`: Returns `profile_dir() / 'session-events.jsonl'`.

### Brand Decoupling & Publisher Anchor Contract
- Main Window Title: `"Shadow State — The Proof Foundry"`
- Status Bar:
  - Left/Center: Status information, sampling state, cryptographic receipts
  - Permanent Right: Native badge (`SHADOW STATE · 0.3.2` with `shadow-state-tray-16.png`) + Canonical `MakerPlaque` (PF Mark G header, "THE PROOF FOUNDRY / Build it. Prove it. Ship it.")
- Dialog Windows: Prefixed with `"Shadow State — <Dialog Name>"`
- Export Defaults: `shadow-state-performance.csv`, `shadow-state-handles.csv`
- Publisher Metadata: `"The Proof Foundry"` across PE Version resources, installer, and receipts.
- Product Metadata: `"Shadow State"` across ApplicationName, ProductName, FileDescription.

---

## Code Layout
- `foundry_monitor/`: Application source code
  - `app.py`: CLI, application initialization, exception dialog, mutex
  - `window.py`: Main window, layout, menus, header beam, status bar
  - `profile.py`: Centralized profile & migration manager (M1)
  - `preferences.py`: Configuration persistence
  - `process_model.py`, `process_panel.py`, `process_tools.py`, `windows_processes.py`: Processes workspace
  - `performance.py`, `counters.py`, `windows_cpu.py`, `windows_io.py`, `sensors.py`: Performance workspace
  - `system_panel.py`, `system_tools.py`, `service_control.py`: System tools workspace
  - `diagnostics_panel.py`, `dumps.py`, `handles.py`, `handle_panel.py`, `activity.py`: Diagnostics workspace
  - `tray.py`, `artwork.py`: Tray workspace & icon generation
  - `version.py`: Version metadata & string structures
- `assets/brand/`: Canonical Shadow Core S multi-res icons & Proof Foundry publisher assets
- `tests/`: 28 test modules (`test_monitor_*.py`) + `test_monitor_profile_migration.py`
- `scripts/`: Smoke tests, build scripts, packaging verification
- `dist/ShadowState/`: Standalone compiled executable (`ShadowState.exe`)
- `dist/ShadowState-Setup-0.3.2.exe`: Standalone Inno Setup installer

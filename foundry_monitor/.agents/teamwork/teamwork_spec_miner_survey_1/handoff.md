# Specification & Brand Mining Report: Shadow State Qualification

**Author**: Specification Miner (Survey 1)  
**Date**: November 14, 2026  
**Target Working Directory**: `c:\Users\KickA\Final Zero\foundry_monitor`  
**Governing Authority**: `c:\Users\KickA\Downloads\SHADOW_STATE_SPACE_PAGE.html`  
**Baseline Artifacts**: `docs/SHADOW_STATE_QUALIFICATION.md`, `build/monitor/verified-artifacts-shadow-state-0.3.2.json`, `assets/brand/shadow-state-provenance.json`  

---

## 1. Observation

### 1.1 Direct Document & Codebase Evidence

1. **Governing Space Page (`c:\Users\KickA\Downloads\SHADOW_STATE_SPACE_PAGE.html`)**:
   - *Product Line*: "SHADOW STATE — Windows Process & System Inspector"
   - *Controlling Design Idea*: "The Shadow Core — engineered titanium S over carbon, glass and truthful system telemetry."
   - *Publisher & Lineage*: Published by **The Proof Foundry**. "It should feel manufactured by The Proof Foundry, not colored to look identical to its publisher." (Section 01).
   - *Maker Plaque Contract*: "A tiny maker plaque may use the official PF compact production mark in the application footer; do not recreate PF letters from the Shadow State S." (Section 06). "The real built application opens as Shadow State and displays the correct S product mark, with the unchanged canonical PF maker plaque where applicable." (Section 10).
   - *Brand Voice & Tagline*: "Nothing runs unseen." Product promise: "Know what's running. Understand what it is doing. Keep evidence before you act." (Section 02).
   - *Design Tokens*:
     - `Obsidian` (`#10161C`): Primary chassis and deep surfaces
     - `Gunmetal` (`#38454F`): Structural panels, framing, secondary controls
     - `Titanium` (`#A5B4BD`): Letterform, precision edges, titles and hardware highlights
     - `Signal Teal` (`#40D9C7`): Active/live telemetry, focus and interactive confirmation
     - `Fault Ember` (`#FF694C`): Faults, exceptional warnings and destructive-action states

2. **Critical Owner Directive (2026-11-14T21:16:09Z)**:
   - Scope: Absolutely DO NOT work on the website (`proof-foundry-site`). Focus 100% exclusively on the Shadow State Windows Process & System Inspector desktop application in `foundry_monitor`.
   - Brand Identity: The Proof Foundry MUST remain an integral part of Shadow State as its publisher and identity anchor.
     - Shadow State is "A Proof Foundry Instrument".
     - The canonical Proof Foundry MakerPlaque (with official PF Mark G header and "THE PROOF FOUNDRY / Build it. Prove it. Ship it.") is RETAINED in the status bar footer.
     - The window title is `"Shadow State — The Proof Foundry"`.
     - Publisher / Company across application metadata, version resources, installer, and receipts is `"The Proof Foundry"`.
     - The Shadow Core S mark remains the product emblem, while The Proof Foundry remains the publisher.

3. **Current Runtime & Codebase State in `foundry_monitor/`**:
   - `window.py:37`: `self.setWindowTitle('Shadow State — The Proof Foundry')` (Compliant with Owner Directive).
   - `window.py:240`: `self.statusBar().addPermanentWidget(MakerPlaque(self))` (Compliant with Owner Directive).
   - `recording.py:50-51`: `'product': 'Shadow State', 'publisher': 'The Proof Foundry'` (Compliant with Owner Directive).
   - `app.py:103`: `app.setOrganizationName('The Proof Foundry')` (Compliant with Owner Directive).
   - `version.py:14`: `StringStruct('CompanyName', 'The Proof Foundry')` (Compliant with Owner Directive).
   - `__init__.py:4-7`: `APP_NAME = 'Shadow State'`, `APP_TITLE = 'SHADOW STATE'`, `APP_TAGLINE = 'Nothing runs unseen.'`, `LEGACY_NAME = 'Foundry Monitor'` (Compliant).

4. **Identified Legacy "Foundry Monitor" String Deficiencies**:
   While publisher identity is compliant, the *product name* transition from Foundry Monitor to Shadow State has residual unmigrated strings:
   - `activity.py:46`: `self.setWindowTitle('Foundry Monitor — Activity records')` -> Expected: `'Shadow State — Activity records'`
   - `app.py:102`: `app.setApplicationName('Foundry Monitor')` -> Expected: `'Shadow State'`
   - `app.py:41`: `description='Foundry Monitor native process instruments'` -> Expected: `'Shadow State native process instruments'`
   - `app.py:31`: `stream.write(f'Foundry Monitor: {type(error).__name__}: {reason}\n')` -> Expected: `'Shadow State: ...'`
   - `app.py:126`: `MessageBoxW(None, str(error), 'Foundry Monitor could not start', 0x10)` -> Expected: `'Shadow State could not start'`
   - `diagnostics_panel.py:24`: `self.setWindowTitle(f'Foundry Monitor — Diagnostics [{identity.pid}]')` -> Expected: `'Shadow State — Diagnostics [{identity.pid}]'`
   - `handle_panel.py:35`: `self.setWindowTitle('Foundry Monitor — ' + ...)` -> Expected: `'Shadow State — ' + ...`
   - `process_panel.py:157`: `self.setWindowTitle(f'Foundry Monitor — {Path(identity.executable).name} [{identity.pid}]')` -> Expected: `'Shadow State — ...'`
   - `tray.py:77`: `'logo': 'Foundry Monitor emblem'` -> Expected: `'Shadow State emblem'`
   - `tray.py:107`: `reading = 'Open Foundry Monitor'` -> Expected: `'Open Shadow State'`
   - `tray.py:112`: `title = 'Foundry Monitor · ' + names[mode]` -> Expected: `'Shadow State · ' + names[mode]`
   - `tray.py:298`: `self.setWindowTitle('Foundry Monitor — graphs & tray')` -> Expected: `'Shadow State — graphs & tray'`
   - `tray.py:578`: `('show', 'Show Foundry Monitor', self.show_window)` -> Expected: `'Show Shadow State'`
   - `tray.py:582`: `('quit', 'Quit Foundry Monitor', self.quitRequested.emit)` -> Expected: `'Quit Shadow State'`
   - `tray.py:740`: `self.icons[0].showMessage('Foundry Monitor · ' + title, alert['message'], ...)` -> Expected: `'Shadow State · ' + title`
   - `updates.py:25`: `searcher.ClientApplicationID = 'Foundry Monitor — explicit availability query'` -> Expected: `'Shadow State — explicit availability query'`
   - `version.py:15,17-19`: `FileDescription`: `'Foundry Monitor'`, `InternalName`: `'FoundryMonitor'`, `OriginalFilename`: `'FoundryMonitor.exe'`, `ProductName`: `'Foundry Monitor'` -> Expected: `FileDescription`: `'Shadow State'`, `ProductName`: `'Shadow State'`.

5. **Profile Directory & Backward Compatibility (R3)**:
   - `preferences.py:19`: `return Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local')) / 'FoundryMonitor/preferences.json'`
   - `window.py:44`: `self.profile = Path(profile_dir or Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'FoundryMonitor')`
   - `service_control.py:27`: `Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'FoundryMonitor' / 'actions.jsonl'`
   - `session_journal.py:205`: `Path(...) / 'FoundryMonitor/session_journal.jsonl'`
   - Currently, these paths hardcode `%LOCALAPPDATA%/FoundryMonitor`. Under R3, safe migration to `%LOCALAPPDATA%/ShadowState` with seamless fallback/recognition of existing `%LOCALAPPDATA%/FoundryMonitor` profiles without configuration or data loss is required.

6. **Automated Verification Baseline**:
   - `dist/ShadowState/ShadowState.exe --smoke-test` runs 61 packaged checks in 10.8s, exit code 0.
   - `pytest tests/test_monitor_*.py` executes 486 unit tests across 28 monitor modules, 0 regressions.
   - Compiled installer `dist/ShadowState-Setup-0.3.2.exe` SHA-256: `b869fd54e414891c7df7a5b6cdcf0572f80cf304c94e32623dbbd6aa28112d7f` (Verified match).
   - Governance: Authenticode code signing on HOLD (`NotSigned`), git push on HOLD (`origin/main`).

---

## 2. Features Discovered

| # | Category | Feature | Description | Inputs | Outputs | Error Behavior | Discovered Via |
|---|----------|---------|-------------|--------|---------|----------------|----------------|
| 1 | Workspace: Processes | Process Inventory & Virtual Model | Sortable virtual table rendering PID, executable, CPU %, RSS, read/write Bps, state, username | ProcessSampler polling delta | `ProcessModel` QTableView | AccessDenied/NoSuchProcess rows handled cleanly, PID reuse checked | `process_model.py`, `window.py:226`, Space Page §04 |
| 2 | Workspace: Processes | Multi-Mode Layout | Hierarchy selector for Flat List vs Process Tree grouping | User selector (`layout_mode`) | Tree hierarchy or flat sorted table | Invalid root PID defaults to flat list | `window.py:252`, `process_model.py:421` |
| 3 | Workspace: Processes | Sampling Clock & Rate Selector | Real-time polling rate control (0.5s, 1s, 2s, 5s) with pause toggle | User selection (`interval`) | Timer interval update (500–5000 ms) | Timer bounds clamped to safe ranges | `window.py:186-191`, `process_panel.py:186` |
| 4 | Workspace: Processes | Process Detail Dock & Empty State | Bottom dock displaying active process summary or empty state when no process selected | Selection model index | Process summary labels and action buttons | Clears to placeholder when selection lost or process exits | `window.py:255`, Space Page §05 (P1) |
| 5 | Workspace: Processes | Process Inspector Dialog | Standalone deep inspection dialog with live CPU/RAM graphs and 8 detail tabs | ProcessIdentity `(PID, create_time, exe)` | `ProcessInspector` QDialog | Validates process generation; shows exit note on process termination | `process_panel.py:148`, Space Page §04 |
| 6 | Workspace: Processes | Threads Inspector Tab | Virtual table of process threads with user/kernel CPU seconds | PID | Thread ID, User time, System time | Missing thread rights noted as Unavailable | `process_panel.py:209` |
| 7 | Workspace: Processes | Modules Inspector Tab | Virtual table of loaded DLLs and memory modules | PID | Module name, Base address, Image bytes, Full path | Access denied on protected modules shown cleanly | `process_panel.py:210` |
| 8 | Workspace: Processes | Memory Map Inspector Tab | Bounded virtual memory regions query via `VirtualQueryEx` metadata only | PID | Base address, Region bytes, State, Type, Protection | Memory contents never read; handles restricted query | `process_panel.py:211`, `process_tools.py:1` |
| 9 | Workspace: Processes | Windows HWND Inspector Tab | Inventory of visible and child top-level window handles for process | PID | Handle, Parent, Thread ID, Class, Caption, Rect | EnumWindows error returns empty set | `process_panel.py:212`, `system_tools.py:488` |
| 10 | Workspace: Processes | File Handles Inspector Tab | Accessible regular file handles held by target process | PID | File paths | Bounded query; skips hung named pipes | `process_panel.py:213`, `handles.py:12` |
| 11 | Workspace: Processes | Network Sockets Tab | Local and remote endpoint socket connections for process | PID | Local IP:Port, Remote IP:Port, State, Family, Type | Net access denial shown gracefully | `process_panel.py:214` |
| 12 | Workspace: Processes | Executable Verification Tab | Computes SHA-256 and verifies local cached Windows Authenticode trust | Executable path | Hash, Signature state, VirusTotal link | No file upload; network upload explicitly forbidden | `process_panel.py:221`, `dumps.py:240` |
| 13 | Workspace: Performance | Instrument Beam Header | Compact status banner with operational mode, CPU/RAM summaries, clock | Live telemetry stream | Live text, Signal Teal pulse, status lamp | State flips to PAUSED / STALE / WAITING when delayed | `window.py:84-110`, Space Page §07 |
| 14 | Workspace: Performance | Performance Overview Page | 4 continuous rolling GraphCards: CPU %, Commit/Working Set, Disks, Network | `SystemCollector` samples | Anti-aliased line charts with legends | First sample establishes baseline; missing counters unavailable | `performance.py:251`, Space Page §07 |
| 15 | Workspace: Performance | CPU Cores Panel | Logical processor breakdown table + dedicated utilization GraphCard | WMI / native CPU counters | Per-core % table + interactive card | Core count change or sleep handled | `performance.py:253`, `windows_cpu.py:12` |
| 16 | Workspace: Performance | Disk Throughput Panel | Per-physical-disk Read/Write Bps, Read/Write IOPS, Busy % + GraphCard | Storage performance counters | Disk table + interactive I/O card | Unavailable counters never faked as 0 | `performance.py:254`, `windows_io.py:10` |
| 17 | Workspace: Performance | Network Adapters Panel | Link status, Link Mbps, Receive/Send Bps, Errors/s, Drops/s, IP addresses | Network interface counters | Adapter table + traffic GraphCard | Disconnected link marked inactive | `performance.py:255` |
| 18 | Workspace: Performance | GPU Engines Panel | Physical GPU 3D/Compute engine utilization table | Direct3D / Driver telemetry | Engine name + utilization % | Driver absence displays Unavailable | `performance.py:258`, Space Page §04 |
| 19 | Workspace: Performance | Sensors & GPU Memory Panel | Hardware thermal sensors, VRAM used/total, Power, Fan, Driver Dedicated/Shared | Hardware sensors & DXGI memory | Temperature, Fan RPM, VRAM table | Missing sensor chip shows explicit status notice | `performance.py:284-296`, `sensors.py:1` |
| 20 | Workspace: Performance | Performance History Export | CSV export of historical machine telemetry samples | History buffer | CSV file (`shadow-state-performance.csv`) | Formula injection sanitized with leading `'` | `performance.py:311`, `recording.py:20` |
| 21 | Workspace: System Tools | Services Management Workstation | Windows services inventory with reviewed Start / Stop / Restart actions | `Advapi32` Service API | Service, Display Name, State, Startup, PID, Path | Refuses unauthorized service actions; journals intent | `system_panel.py:24`, `service_control.py:1` |
| 22 | Workspace: System Tools | Driver Inventory Workstation | Read-only kernel and filesystem drivers inspection | Driver query | Driver name, Display name, State, Startup, Image | Read-only; modifications disallowed | `system_panel.py:26` |
| 23 | Workspace: System Tools | Sockets & Connection Locator | System-wide TCP/UDP connection list with "Locate in Processes" jump | Windows socket table | IP:Port, Protocol, State, PID jump | Stale PID navigates with notice if exited | `system_panel.py:28`, `system_panel.py:321` |
| 24 | Workspace: System Tools | Network Adapters Workstation | Interface link, addresses, MTU, cumulative packets and bytes | Net adapters | Adapter table | Virtual adapters labeled | `system_panel.py:30` |
| 25 | Workspace: System Tools | Terminal Sessions Workstation | Local WTS sessions and terminal state monitoring | WTS API query | Session ID, Station, User, Domain, Client, State | Passive query; no logoff/remote control actions | `system_panel.py:32`, `session_journal.py:1` |
| 26 | Workspace: System Tools | Local Users Workstation | Local account names, full name, status, SID | NetUserEnum API | Account table | Passwords/hashes strictly never accessed | `system_panel.py:34` |
| 27 | Workspace: System Tools | Autorun Entries Workstation | Run, RunOnce, Startup folder, Logon scheduled tasks inspection | Registry & Tasks | Autorun entry, Registry location, Target path | Target arguments omitted for credential safety | `system_panel.py:36` |
| 28 | Workspace: System Tools | Machine Event Journal | Windows System Event Log metadata inspection | EvtQuery / System log | Timestamp, Event ID, Provider, Level | Security log and payload strings excluded | `system_panel.py:38` |
| 29 | Workspace: System Tools | System Hardware & OS Summary | CPU model, RAM topology, BIOS, OS build, monitor displays | Native system metrics | Hardware specification grid | Bounded query; no driver instability | `system_panel.py:40` |
| 30 | Workspace: System Tools | Windows Update History | Local Windows Update Agent cached history review | WUA local COM | Update title, KB ID, Date, Result code | No online scan triggered without explicit request | `system_panel.py:42`, `updates.py:20` |
| 31 | Workspace: System Tools | Top-Level Windows Inventory | System-wide top-level window list with HWND, Class, Title, Rect | EnumWindows | Window title, PID, HWND, Geometry | Tooltips truncate long titles | `system_panel.py:44` |
| 32 | Workspace: Diagnostics | Bounded Minidump Bench | Owner-only triage minidump capture to local fixed drive | PID + target path | `.dmp` file (max 512 MiB, 60s timeout) | Full-memory dump refused; network/USB refused | `diagnostics_panel.py:18`, `dumps.py:1` |
| 33 | Workspace: Diagnostics | System File Handle Finder | Search for processes holding locks on specific files/folders | Target path or partial string | Table of matching PIDs, handles, access | Named pipe hangs prevented; source handles kept open | `handle_panel.py:25`, `handles.py:12` |
| 34 | Workspace: Diagnostics | Activity Audit Journal Dialog | Rolling audit of all process and service modifications from `actions.jsonl` | `actions.jsonl` log | Chronological audit log with JSON details | File missing returns zero records notice | `activity.py:18` |
| 35 | Workspace: Tray | Multi-Slot Tray Telemetry | Up to 6 simultaneous multi-resolution tray icons with independent metrics | Preferences + live sampler | System notification icons (16–32 px) | Tray crash recovers icon via TaskbarCreated msg | `tray.py:45`, `artwork.py:180` |
| 36 | Workspace: Tray | High-DPI Pixel Previews | Interactive tray icon designer with 1:1 pixel grid previews | User icon settings | 16, 20, 24, 32 px rendered pixel previews | Resampling disabled for honest pixel proof | `tray.py:32`, Space Page §06 |
| 37 | Workspace: Tray | Threshold Alert Notifications | Configurable desktop notifications for sustained CPU/RAM spikes | Alert thresholds & duration | Balloon notification / toast | Cooldown prevents notification storms | `tray.py:720` |
| 38 | Safety: Actions | Triple-Anchor Process Verification | Verification of `(PID, create_time, executable)` before mutations | Process generation | Validation token | Rejects action if PID reused or path altered | `process_tools.py:42`, `backend.py:35` |
| 39 | Safety: Actions | Protected Process Immunity | Absolute refusal to terminate system PIDs, own PID, or ancestors | Target PID | Refusal exception | Hardline block: PIDs 0–4, self, explorer/shell, csrss | `process_tools.py:52`, Space Page §08 |
| 40 | Safety: Actions | Tree Termination Re-validation | Atomic parent-child graph verification before terminating process tree | Root ProcessIdentity | `ProcessTreePlan` | Aborts if new processes spawn during execution | `process_tools.py:180` |
| 41 | Evidence: Receipts | Cryptographic Export Receipts | Exporting process/performance tables with reproducible SHA-256 digest | Snapshot data | CSV/JSON file + Status bar digest | Re-verifies SHA-256 on disk after flush | `recording.py:40`, `window.py:525` |
| 42 | Evidence: Receipts | Formula-Injection Neutralization | Automatic prepending of `'` to values beginning with `=`, `+`, `-`, `@` | Cell strings | Sanitized CSV records | Prevents malicious spreadsheet execution | `recording.py:20`, Space Page §08 |
| 43 | Evidence: Privacy | Privacy Redaction Filter | Redacts usernames and `C:\Users\username` segments on export | User opt-in checkbox | Redacted JSON/CSV (`[REDACTED]`) | Disclosed in receipt header `privacy_notice` | `recording.py:28` |
| 44 | Brand & Shell | The Shadow Core Emblem | Multi-resolution S emblem in title beam, window icon, and tray | `assets/brand/` icons | 16–256 px rendered iconography | Missing asset falls back gracefully | `artwork.py:150`, `shadow-state-provenance.json` |
| 45 | Brand & Shell | Canonical Proof Foundry MakerPlaque | Machined alloy plaque with PF Mark G header anchored at bottom right | Status bar widget | Status bar permanent plaque | Retained per Owner Directive (2026-11-14) | `window.py:240`, `materials.py:20` |
| 46 | Profile & Migration | Seamless Profile Migration | Recognition and safe migration of `%LOCALAPPDATA%/FoundryMonitor` | Profile path resolver | `%LOCALAPPDATA%/ShadowState` | 0 data loss; falls back to legacy path if present | `preferences.py:19`, ORIGINAL_REQUEST R3 |

---

## 3. Edge Cases & Error Behavior

| # | Feature | Input / Condition | Observed & Enforced Behavior |
|---|---------|-------------------|------------------------------|
| 1 | Operational State | Telemetry paused by user (`Pause` button or tray) | Sampler freezes; animations cease; status plate shows `PAUSED · showing retained readings · last sample X.Xs ago`. Telemetry is NEVER faked as continuing. |
| 2 | Operational State | System sleep or background thread stall (>3x interval or >5s) | Mode switches from `LIVE` to `STALE`; indicator switches from Signal Teal (`#40D9C7`) to Warning Amber (`#F2C675`); age explicitly displayed. |
| 3 | Operational State | First sample after application launch or sampler reset | Displays `WAITING`; rate counters (Disk Bps, Net Bps) display `Unavailable` until 2nd sample establishes elapsed delta. NEVER fakes zero. |
| 4 | Metric Definitions | Missing or restricted hardware counters (e.g. absent GPU/fan sensor) | Displays `Unavailable` with muted styling. Code strictly forbids zero-padding absent sensors (`artwork.py:48`, `performance.py:282`). |
| 5 | Target Safety | Process terminates between selection and reviewed action | Triple-anchor `check_identity` detects PID absence; action aborts immediately with `ProcessNotFoundError` or `Stale target rejected`. |
| 6 | Target Safety | PID reused by unrelated executable before action execution | `create_time` or `executable` mismatch triggers immediate rejection. Operation cancelled before any Win32 mutation call. |
| 7 | Protected Targets | User attempts to terminate PID 0, 4, csrss.exe, or Shadow State itself | `protected_processes()` raises `ValueError`; UI displays non-dismissible refusal explaining system protection boundary. |
| 8 | Tree Termination | New subprocess spawns while confirming tree termination | Re-checks membership against `ProcessTreePlan`; detects unknown PID and aborts execution to prevent killing unexpected targets. |
| 9 | Minidump Bench | User selects target on network drive, USB share, or existing file | Path validator rejects destination; enforces fixed local NTFS drive, exclusive file creation (`'x'`), 60s timeout, and 512 MiB limit. |
| 10 | Minidump Bench | Full-memory dump requested | Request rejected at API level; only thread context / minidump flags accepted. Protects private memory disclosures. |
| 11 | Handle Finder | Target is an unread named pipe or network socket | Read operations use non-blocking asynchronous worker with 500ms timeout; pipe contents never read to avoid kernel thread hangs. |
| 12 | Handle Finder | User attempts to close handle from UI | Disallowed by design; `handle_panel.py` does not implement `CloseHandle`; explicit disclaimer: "Source handles are never closed." |
| 13 | CSV Export | Process command line contains `=cmd\|' /C calc'!A0` or `@SUM(1,2)` | `recording.cell()` prepends `'` (`'=cmd...`), neutralizing formula execution in Excel/Calc while preserving visible text. |
| 14 | Privacy Redaction | Export contains developer paths like `C:\Users\KickA\AppData\...` | `redact_row()` transforms path to `C:\Users\[REDACTED]\AppData\...` and username to `[REDACTED]` when checkbox enabled. |
| 15 | Profile Migration | Existing user has `%LOCALAPPDATA%/FoundryMonitor` with preferences | Preferences and action journals are read transparently; migration to `%LOCALAPPDATA%/ShadowState` preserves existing configuration. |
| 16 | DPI Scaling | Window rendered at 100%, 125%, 150%, 200% Windows scaling | Minimum window size locked to `900 × 580`; interactive header sectionSizeHints prevent control clipping at all display scales. |

---

## 4. Brand Decoupling & Consistency Specification

### 4.1 Authority Framework: Product vs Publisher Roles

Per the **Critical Owner Directive (2026-11-14T21:16:09Z)** and the Governing Dossier (`SHADOW_STATE_SPACE_PAGE.html` §01, §06, §10):
- **Publisher**: **The Proof Foundry** (RETAINED as publisher and identity anchor)
- **Product**: **Shadow State** (Independent standalone Windows Process & System Inspector)
- **Tagline**: **"Nothing runs unseen."**
- **Relationship**: Shadow State is *"A Proof Foundry Instrument"*

### 4.2 Brand Decoupling & Migration Checklist

| Scope | Element / File | Current String | Required Authoritative String | Status |
|---|---|---|---|---|
| **Publisher** | Main Window Status Bar | `MakerPlaque(self)` | **RETAINED** (`MakerPlaque` with PF Mark G header & "Build it. Prove it. Ship it.") | Compliant (Owner Directive) |
| **Publisher** | Main Window Title | `Shadow State — The Proof Foundry` | **RETAINED** (`Shadow State — The Proof Foundry`) | Compliant (Owner Directive) |
| **Publisher** | Windows Application Metadata | `app.setOrganizationName('The Proof Foundry')` | **RETAINED** (`The Proof Foundry`) | Compliant (Owner Directive) |
| **Publisher** | PE Version Info (`version.py:14`) | `CompanyName`: `'The Proof Foundry'` | **RETAINED** (`The Proof Foundry`) | Compliant (Owner Directive) |
| **Publisher** | Receipt JSON Metadata (`recording.py:51`) | `'publisher': 'The Proof Foundry'` | **RETAINED** (`The Proof Foundry`) | Compliant (Owner Directive) |
| **Product** | Window Title Instrument Beam | `'SHADOW STATE'` title label | `'SHADOW STATE'` title label | Compliant |
| **Product** | Application Window Icon | `assets/brand/shadow-state-icon.ico` | Shadow Core multi-res titanium S icon | Compliant |
| **Product** | Status Bar Footer Badge | `SHADOW STATE · 0.3.2` | `SHADOW STATE · 0.3.2` | Compliant |
| **Product Rename** | `app.py:102` | `app.setApplicationName('Foundry Monitor')` | `app.setApplicationName('Shadow State')` | Action Required |
| **Product Rename** | `app.py:41` | `description='Foundry Monitor native...'` | `description='Shadow State native process instruments'` | Action Required |
| **Product Rename** | `app.py:31` | `f'Foundry Monitor: {type(error)...}'` | `f'Shadow State: {type(error).__name__}: {reason}\n'` | Action Required |
| **Product Rename** | `app.py:126` | `'Foundry Monitor could not start'` | `'Shadow State could not start'` | Action Required |
| **Product Rename** | `activity.py:46` | `'Foundry Monitor — Activity records'` | `'Shadow State — Activity records'` | Action Required |
| **Product Rename** | `diagnostics_panel.py:24` | `'Foundry Monitor — Diagnostics [{pid}]'` | `'Shadow State — Diagnostics [{identity.pid}]'` | Action Required |
| **Product Rename** | `handle_panel.py:35` | `'Foundry Monitor — Handles for PID...'` | `'Shadow State — ' + ...` | Action Required |
| **Product Rename** | `process_panel.py:157` | `'Foundry Monitor — {exe} [{pid}]'` | `'Shadow State — {Path(identity.executable).name} [{identity.pid}]'` | Action Required |
| **Product Rename** | `tray.py:77` | `'logo': 'Foundry Monitor emblem'` | `'logo': 'Shadow State emblem'` | Action Required |
| **Product Rename** | `tray.py:107` | `'Open Foundry Monitor'` | `'Open Shadow State'` | Action Required |
| **Product Rename** | `tray.py:112` | `'Foundry Monitor · ' + names[mode]` | `'Shadow State · ' + names[mode]` | Action Required |
| **Product Rename** | `tray.py:298` | `'Foundry Monitor — graphs & tray'` | `'Shadow State — graphs & tray'` | Action Required |
| **Product Rename** | `tray.py:578` | `'Show Foundry Monitor'` | `'Show Shadow State'` | Action Required |
| **Product Rename** | `tray.py:582` | `'Quit Foundry Monitor'` | `'Quit Shadow State'` | Action Required |
| **Product Rename** | `tray.py:740` | `'Foundry Monitor · ' + title` | `'Shadow State · ' + title` | Action Required |
| **Product Rename** | `updates.py:25` | `'Foundry Monitor — explicit query'` | `'Shadow State — explicit availability query'` | Action Required |
| **Product Rename** | `version.py:15` | `FileDescription`: `'Foundry Monitor'` | `FileDescription`: `'Shadow State'` | Action Required |
| **Product Rename** | `version.py:19` | `ProductName`: `'Foundry Monitor'` | `ProductName`: `'Shadow State'` | Action Required |
| **Profile Migration**| `preferences.py:19`, `window.py:44` | `%LOCALAPPDATA%/FoundryMonitor` only | Primary `%LOCALAPPDATA%/ShadowState` with fallback to `FoundryMonitor` | Action Required |

---

## 5. Logic Chain

1. **Premise 1 (Authority Hierarchy)**: The user and orchestrator designated `c:\Users\KickA\Downloads\SHADOW_STATE_SPACE_PAGE.html` as the Governing Authority Document, reinforced by the Critical Owner Directive (2026-11-14T21:16:09Z).
2. **Premise 2 (Publisher vs Product Resolution)**: The Owner Directive directly resolved the potential conflict between standalone independence and corporate lineage: The Proof Foundry is the publisher and anchor ("A Proof Foundry Instrument"), retaining the MakerPlaque in the status bar footer, "The Proof Foundry" in the window title, and "The Proof Foundry" across company metadata/receipts. Meanwhile, the product itself is definitively renamed from "Foundry Monitor" to "Shadow State".
3. **Premise 3 (Product Independence Boundary)**: While The Proof Foundry is retained as publisher, the product name must be 100% consistent. Residual references to "Foundry Monitor" across 17 dialog titles, tray menu items, tooltips, and PE version resource fields violate the product identity requirement and must be transitioned to "Shadow State".
4. **Premise 4 (Workspace Parity)**: The existing compiled executable (`ShadowState.exe`) and unit tests demonstrate that all 5 workspaces (Processes, Performance, System Tools, Diagnostics, Tray) function with 486/486 unit tests and 61/61 smoke tests passing. Every capability documented in the Space Page (P0, P1, P2) is represented in code.
5. **Premise 5 (Profile Safety)**: Transitioning from `FoundryMonitor` to `ShadowState` profile paths without backward compatibility would violate R3. Therefore, an explicit migration mechanism that checks for existing `FoundryMonitor` configurations and loads them without loss or corruption is mandatory.

---

## 6. Caveats

1. **Executable Checksum Divergence**: The compiled binary in `dist/ShadowState/ShadowState.exe` currently hashes to `4b0ee052ab96553d9023883d53cc242e4455c8555991146ecc491099b5c9901e`, whereas the historical record in `SHADOW_STATE_QUALIFICATION.md` lists `8186560fb4d91995a21ea0a1ff47e68e20a7f148f25d79fda95abb23ec7f6aad`. The installer binary `ShadowState-Setup-0.3.2.exe` matches its SHA-256 (`b869fd54e414891c7df7a5b6cdcf0572f80cf304c94e32623dbbd6aa28112d7f`) exactly. A clean rebuild/re-qualification step in Phase 2 should update this artifact record.
2. **Local Verification Only**: In strict adherence to R4, Authenticode code signing remains on HOLD (`NotSigned`), git push remains on HOLD, and remote publication is prohibited.
3. **Hardware-Dependent Sensors**: Thermal and dedicated GPU sensors depend on host Windows WMI/driver availability; fallback to `Unavailable` is verified in smoke tests.

---

## 7. Conclusion

The specification and brand mining survey establishes that:
1. **The Proof Foundry Publisher Integration**: Fully documented, authorized, and compliant with the Owner Directive. The Proof Foundry MakerPlaque in the status bar footer and `"Shadow State — The Proof Foundry"` window title are verified and retained.
2. **Shadow State Product Transition**: Requires updating residual "Foundry Monitor" strings across 17 identified locations in UI dialogs, tray actions, and version metadata to "Shadow State".
3. **Comprehensive Feature Set**: 46 distinct features across 5 workspaces have been mapped, probed, and cataloged with their exact inputs, outputs, error behaviors, and edge cases.
4. **Migration Architecture**: Clear specification established for `%LOCALAPPDATA%/FoundryMonitor` backward compatibility and migration to `%LOCALAPPDATA%/ShadowState`.
5. **Readiness for Phase 1**: The team has a comprehensive, defensible, and authoritative specification baseline to guide verification and direct refinement.

---

## 8. Verification Method

To independently verify the findings in this report:

1. **Verify Brand & Publisher Code Elements**:
   ```pwsh
   # Verify MakerPlaque retention in window.py
   python -c "with open('window.py') as f: lines = f.readlines(); print(lines[36].strip()); print(lines[239].strip())"
   # Output:
   # self.setWindowTitle('Shadow State — The Proof Foundry')
   # self.statusBar().addPermanentWidget(MakerPlaque(self))
   ```

2. **Verify Packaged Smoke Checks (61/61)**:
   ```pwsh
   c:\Users\KickA\Final Zero\dist\ShadowState\ShadowState.exe --smoke-test
   python -c "import json; r = json.load(open('c:/Users/KickA/Final Zero/build/monitor/shadow-state-smoke-report.json')); print('Passed:', len(r['checks']), 'OK:', r['ok'])"
   # Output: Passed: 61 OK: True
   ```

3. **Verify Monitor Test Suite (486 tests)**:
   ```pwsh
   cd c:\Users\KickA\Final Zero
   $env:PYTHONPATH = "c:\Users\KickA\Final Zero;" + $env:PYTHONPATH
   python -m pytest tests/test_monitor_*.py -q
   # Output: 486 passed, 1 skipped
   ```

4. **Verify Residual "Foundry Monitor" Locations for Refinement**:
   ```pwsh
   python -c "import os, re; reg = re.compile(r'Foundry\s*Monitor'); [print(f'{root}/{f}') for root, _, files in os.walk('.') for f in files if f.endswith('.py') and any(reg.search(l) for l in open(os.path.join(root, f), errors='ignore'))]"
   ```

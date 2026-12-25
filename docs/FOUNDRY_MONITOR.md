# Foundry Monitor 0.3.2

Foundry Monitor is a separate native Qt/PySide6 system workbench. It shares Final Zero's Blender-rendered frames, metal controls, inset instruments and bottom-right Proof Foundry maker plaque. It has its own executable, settings, activity records, shortcuts and installer. No Electron, browser UI or runtime 3D renderer is bundled.

The 0.3 identity is its own Blender Cycles instrument: titanium casing, smoked glass, a cyan telemetry trace and an amber status bar. The dedicated tray scene simplifies the geometry for 16–32 px display. Editable source is `assets/design/foundry-monitor-identity.blend`; provenance is `assets/brand/foundry-monitor-provenance.json`. App, installer and default artwork icons use this identity; the PF maker plaque remains shared.

## Working features

| Workspace | Implemented behavior |
|---|---|
| Processes | Incremental tree/flat model; CPU share of total machine capacity, RSS, read/write rates, thread/handle counts, owner and executable; measured activity colors, combined text/activity filters, numeric sorting, configurable columns, exact PID filtering, remembered geometry and layout |
| Process inspector | Independent live CPU/RAM graphs; threads, loader modules, memory-region metadata, top-level windows, connections and accessible regular files; local SHA-256, version information and cached Authenticode trust |
| Handles | Per-process native object names, types and access rights, plus a global file-handle finder; isolated helpers with cancellation and deadlines; stale generations refused and source handles never closed |
| Diagnostics | Reviewed normal minidumps with owner/System-only output access, bounded helper lifetime and output size, cancellation cleanup and durable outcomes; bounded PE architecture, subsystem and declared mitigation metadata |
| Reviewed process controls | Priority, CPU affinity, suspend/resume, terminate and exact reviewed process-tree termination; process-generation checks, critical-process protection, durable intent/outcome records and original priority/affinity state |
| Performance | Aggregate/per-core CPU, RAM, commit/kernel memory, disk and NIC rates, device-selected history, GPU physical-engine counters and dedicated/shared memory bytes; installed NVIDIA NVML temperature/power/fan/memory readings where supported; adjustable retained history, CSV export |
| Tray | Up to six independent CPU, RAM, combined CPU/RAM, disk, network, GPU, supported GPU memory or artwork icons; select an individual CPU core, disk, NIC or GPU; graphs/bars/numbers, colors, scales, refresh interval, history duration and local artwork; opt-in sustained CPU/RAM alerts |
| System tools | Services, drivers, connections, adapters, sessions, users, autoruns, machine journal, hardware/storage/display information, update history, explicit cached/online update availability, observed session-change journal and top-level windows; process navigation and pointer-based window identification |
| Services | Reviewed start/stop/restart, current-state/configuration/PID revalidation, dependent/critical-service refusal and durable outcomes; Windows permissions remain authoritative |
| Recording and records | Bounded CSV process recording, CSV/JSON snapshot export, searchable native action ledger; shutdown waits for reviewed mutations and recording flush |

CPU and transfer rates require a baseline. Unavailable counters are never presented as zero. Process metadata warms in a bounded queue before identity-sensitive actions are enabled. A single native Windows system query supplies process counters; a visibly identified, throttled psutil fallback handles unsupported native queries. Cached fallback records are not recorded as fresh samples.

Normal launch inspects the machine. Changes require review. Process controls revalidate PID, creation time and executable identity; tree control rechecks the entire reviewed membership before the first action. Newly appearing descendants are never silently added. Routine inspection does not read process environment variables, arguments or memory contents. Memory maps describe regions, not their bytes. The separate diagnostic capture requires explicit review because even a normal minidump can contain private memory. It writes only to a new local `.dmp` file, never uploads, and does not offer full-memory capture. Handle names and file searches remain partial; pipes/device names are omitted where name queries can block. No match does not prove a file is unlocked.

Executable verification can open a VirusTotal report for the computed SHA-256 only after another explicit click and confirmation. It sends the hash through the browser; it does not upload the executable, query reputation automatically or invent a malware rating. PE mitigation fields are file declarations, not claims about runtime enforcement.

The session journal observes Windows session notifications while Monitor runs. Startup snapshots are marked as baselines, never reconstructed logons. It retains two bounded 1 MiB files and at most 2,000 displayed records, reports unsaved events, and flushes during shutdown. Counter pause does not discard session events. Update availability never runs on tab selection: choose cached availability or review an online query. Discovery does not download/install updates or enable disabled Windows services.

## Tray operation

Choose **Tools > Customize tray graphs** or **Performance > Tray settings**. Add up to six instruments and save. The same settings dialog is available from a tray icon. Windows controls whether each icon appears directly on the taskbar or in the overflow area.

The 0.3.2 tray renderer is designed at actual notification-area sizes. Instrument
markers identify **C** (CPU), **M** (memory), **D** (disk), **N** (network), **G**
(GPU) and **V** (GPU memory); combined CPU/RAM shows both C and M. Paired readings
use separate upper/lower lanes: CPU/RAM, read/write or receive/send. Their scale
is shared. A solid right-edge level makes the latest reading visible even while
history is short. A zero baseline and an unavailable dash are distinct; pause
uses amber bars and stale readings use an exclamation mark.

Tooltips identify the instrument, selected device, units and retained paused/stale
readings. Settings show actual **16/20/24/32 physical-pixel** previews on dark and
light backgrounds, separately from the enlarged inspection preview. Custom
colors and artwork remain supported. Continuous graphs remain connected at every
supported refresh/history combination; real missing intervals remain gaps, and
readings older than the selected time window are clipped. These changes use the
existing sampler and add no polling.

Close-to-tray is off by default. When enabled, closing hides the window only while a usable notification area exists; **Quit** exits. Disabling tray icons brings a hidden window back. Pause/resume stays synchronized across the main process view, system tools, Performance and tray counters. Individual process inspectors have their own sampling controls. Logo-only hidden mode with alerts disabled stops aggregate sampling.

Settings and action records live under `%LOCALAPPDATA%\FoundryMonitor`. Uninstall preserves this profile. Exports and recordings are written only to user-selected files. Recording is bounded to 200,000 rows / 64 MiB; overload and dropped samples remain visible. CSV exports escape spreadsheet formulas. Explicit exports refuse an existing target when overwrite approval has not been given.

## Activity and color organization

Process filters show **All**, **Working**, **Heavy CPU**, **Suspended**, **New** and
**Unknown** counts. Each combines with the text search. Counts describe the whole
sample; the separate match count excludes parents retained only to explain the
tree. Filtering never silently retargets a selected process action. Selecting a
PID from another workspace clears the activity filter so the process can be found.

| Cue | Meaning |
|---|---|
| Mint / Active | Measured CPU ≥0.1% of the whole machine or combined I/O ≥4 KiB/s; Windows “running” alone does not establish activity |
| Slate / Idle or Unavailable | Idle requires available CPU/read/write counters below the activity thresholds; missing counters remain explicitly unavailable |
| Amber / Suspended | Windows reports stopped/suspended; retained usage does not override this state |
| Violet / New | First observed within five seconds after the initial inventory; not a claim about the process's actual launch time |
| Amber / coral CPU cells | Process CPU ≥10% / ≥25% of the whole machine; these indicate resource use, not malware or safety |
| Blue RAM / I/O cells | Amount or throughput emphasis; not a claim that RAM or a device is saturated |

System utilization cards and the clickable CPU/RAM header instruments use
amber at 70% and coral at 90%. Every color has a text label or explanation.
Service and connection state colors reflect literal reported state; configured
or registered does not mean active or trusted. System pages combine a state
filter with search, preserve an empty filter choice, and explain disabled actions.

Performance graphs label their series and clearly mark paused/stale readings.
Selected disks and NICs follow their identity across reordering; a missing device
stays unavailable until another is selected. The empty process-detail pane
collapses to leave more room for the table. Layout migration preserves old widths,
hidden columns and sorting while introducing Activity beside the process name.

Colors live in cached native Qt item roles. No animation, additional polling or
runtime 3D renderer was added. Unchanged system snapshots skip cell rebuilding;
the native counter worker and shared per-frame snapshots remain in use.

## Competitive scope and research

MiTeC Task Manager DeLuxe 5.2.0 is the comparison baseline, not a claimed certification. Its official catalog includes process/service/device monitoring, detailed process graphs, window exploration, sessions and system inspection. These informed the three-workspace organization above. [MiTeC's official feature and release record](https://www.mitec.cz/wp/tmx/).

Full feature parity or superiority is not claimed without comparative measurements. Remote handle closure is deliberately unavailable. There is no embedded VirusTotal ranking, generic NPU provider, CPU thermal provider or AMD/Intel thermal provider. Supported NVIDIA thermal readings use an already installed NVML driver library; no driver is installed. GPU memory bytes can also come from vendor-independent Windows counters. Absent devices/providers are shown as unavailable, and a saved tray source is not silently replaced by another device. Startup inventory is read-only here; Final Zero handles backed-up supported Run-entry changes.

The process sampler uses one bounded `SystemProcessInformation` query and validates structure sizes, entry offsets, string pointers and exact process creation ticks. Microsoft documents this native interface as potentially changeable, which is why the explicit fallback exists. [Microsoft native system-information reference](https://learn.microsoft.com/en-us/windows/win32/api/winternl/nf-winternl-ntquerysysteminformation).

GPU totals follow busiest physical-engine semantics instead of adding unrelated percentages. No graphics-card presence or usage is invented when counters are unavailable. [Microsoft GPU accounting explanation](https://devblogs.microsoft.com/directx/gpus-in-the-task-manager/).

The component materials remain shared with Final Zero: precision metal for process controls, instrument glass for live charts, switchboard surfaces for services/autoruns, cast panels for hardware and vault panels for account/activity records. Layout, text, tables, focus and input are actual Qt widgets. [Mechanical design and editable Blender sources](FINAL_ZERO_MECHANICAL_DESIGN.md).

## Build and run

```powershell
python -m pip install -r requirements.txt 'pyinstaller==6.16.0' 'pyinstaller-hooks-contrib==2025.8'
python foundry_monitor.py
python foundry_monitor.py --focus-exe 'C:\Example\App.exe'
.\build_shadow_state.ps1
python scripts/verify_monitor_package.py --executable dist/ShadowState/ShadowState.exe --product-name "Shadow State" --company-name "The Proof Foundry"
.\scripts\verify_monitor_smoke.ps1
.\build_shadow_state_installer.ps1
```

The installer build requires Inno Setup and verifies the packaged source before compilation. The separate Windows CI workflow runs every Monitor test, lint, package-integrity checks and the same packaged smoke contract used by installed/upgrade acceptance. Hosted CI execution has not been observed.

`--focus-exe` selects a matching process after discovery; it performs no mutation. The smoke report path must be new. Smoke creates an isolated profile and inert children; real process controls and handle checks affect only those owned fixtures. Service mutation, actual dump capture and global handle-finder acceptance run only inside the explicitly prepared disposable Windows guest.

## Qualification

The 0.1.0 evidence remains historical in [the Final Zero 1.2.0 qualification record](WINDOWS_INSTALL_ACCEPTANCE.md). The preserved 0.2.0 and 0.3.0 qualifications are under `build/monitor/baselines`. The [current qualification record](FOUNDRY_MONITOR_QUALIFICATION.md) identifies the actually accepted version, exact artifact hashes, source tests, runtime measurements and install/upgrade evidence. Both source and packaged checks are required; a passing old executable does not qualify changed source.

The owner has no Windows 11 test image or trusted signing service. Windows 11 desktop behavior, ARM, reboot/Explorer restart and long-duration soak behavior require additional evidence. The local installer remains unsigned and unpublished.

# Final Zero product direction

Updated 2026-11-03. Current work order for Final Zero 1.2.0 and the separate
Foundry Monitor 0.3.2 companion. Current Monitor evidence is tracked in
[its qualification record](FOUNDRY_MONITOR_QUALIFICATION.md). The 0.3.2 Windows 10
Sandbox matrix passed 411 parent checks; its separate packaged runtime report
passed 32 checks. The historical 0.3.1 Windows 10
Sandbox matrix passed 411 parent checks; its separate packaged runtime report
passed 32 checks. The prior 0.3.0 Windows 10
Sandbox matrix passed 411 parent checks; the separate packaged runtime report
passed 32 checks. Monitor remains unsigned, untagged and unpublished.
The prior 0.1.0/0.2.0/0.3.0 evidence remains
historical, and Final Zero 1.2.0 binaries are retained unchanged.

## Product decision

Final Zero helps someone remove unwanted files and software, understand the
consequences, and recover the actions for which a recovery copy actually exists.
Its distinguishing feature is a complete, trustworthy job: choose scope, review,
act, see the result, and find the recovery path or explicit permanent outcome.

The target user wants control over their own Windows computer without an account,
an opaque health score, or exaggerated space-recovery claims. The app should be
useful to a first-time user and precise enough for an experienced operator.

Qt Widgets is the active desktop. The shared chassis and controls establish one
machine; workspace materials explain the work performed there. The Blender
library is a component source, with text, data and interaction remaining native.
See [mechanical design](FINALZERO_MECHANICAL_DESIGN.md).

Foundry Monitor 0.3.2 is a separate native companion with a C++ Qt process model,
advanced inspection and reviewed controls, services, thirteen system views,
recording and six customizable tray graphs with selectable devices. Native
handle inspection and file-handle search connect a process to accessible objects;
reviewed normal minidumps provide private diagnostics. The live session journal
distinguishes observed changes from baseline snapshots. Cached/online update
discovery is explicit and does not install anything. PE declarations and a
reviewed hash-only VirusTotal browser link extend executable inspection.

The 0.3.1 interface organizes real states with shared colors and filters. Working
means sampled CPU/I/O activity, not merely a running Windows state. Heavy CPU
highlights usage rather than danger; memory and I/O amount cues stay informational.
Activity filtering cannot silently retarget process actions, and old column
layouts migrate without losing later choices. Performance cards and device
histories share existing samples, while system tools filter reported states.
Cached native colors and state-dependent styling avoid extra polling or animation.

Version 0.3.2 makes the tray readable at its real size: instrument identities,
strong current levels, separate paired lanes and distinct paused/stale marks.
History respects the chosen time window without false gaps or old samples
reappearing. Tooltips identify the source, and 16/20/24/32 px previews show actual
physical sizes on light and dark backgrounds. Focused rendering tests and 20
native tray-fixture checks passed; full qualification remains separate.

The performance workspace uses real CPU, RAM, disk, network, GPU engine and GPU
memory counters. Installed NVIDIA NVML can supply supported thermal, power and
fan readings; stable UUIDs identify selectable sensor devices. Missing providers,
generic CPU/AMD/Intel thermal coverage and NPU telemetry remain explicit gaps.
Native Windows system-counter calls release Python's interpreter lock, with
delayed-call tests proving Python callbacks remain runnable. Shared counter
frames and cached IP-bound NIC membership preserve consistent totals and devices.
Monitor has a distinct Blender-made instrument icon and dedicated tray artwork,
with Final Zero's shared mechanical materials and existing PF maker plaque.
Process/service changes and dump capture verify reviewed identities and retain
durable outcomes. [Scope and comparison boundaries](FOUNDRY_MONITOR.md) identify
remaining gaps; complete MiTeC parity is not claimed.

## What the competitive research changes

BCUninstaller documents broad inventory coverage, batch operation, original
uninstaller use and leftover review. These are concrete workflow benchmarks.
Final Zero 1.2.0 adds a persisted queue of reviewed official uninstallers, run one
at a time with per-program outcomes and a separate leftover review. It does not
claim equivalent inventory breadth or unattended handling of every vendor's
prompts. [Official BCU overview](https://www.bcuninstaller.com/).

IObit documents program removal followed by residual-file handling and a larger
tool catalog. The useful product lesson is that removal and follow-up should be
one understandable journey. Feature-count parity is not evidence that the same
user job works better. [Official IObit manual](https://www.iobit.com/product-manuals/iu-help/).

Windows distinguishes Run and RunOnce, and per-user and machine registrations.
Startup controls must preserve the exact supported registration and its type;
the interface must not imply that every listed startup source can be changed.
[Microsoft Run/RunOnce reference](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys).

## Current acceptance work

The founder review selected these concrete defects ahead of more features:

| User job | Required behavior |
|---|---|
| Edit folders, then scan | Unsaved scope is visible; Save and scan saves successfully before any scan begins |
| Understand the last action | Home describes the actual latest record and its current recovery status |
| Complete an action when receipt storage fails | The completed journaled work remains visible; receipt failure is a separate, explicit warning |
| Disable and restore startup | Durable backup precedes deletion; exact Run key and value type are retained; changed live registrations are protected |
| Navigate during a scan | The requested inventory loads after the foreground job finishes |
| Recover from an empty filter | Clear search and category filters without losing loaded rows or checked choices |
| Open a shortcut while the app is running | The requested workspace activates in the correct configuration instance |
| Launch with a damaged configuration | A visible error explains startup failure; the windowed executable does not disappear silently |
| Produce a distributable | CI runs the packaged executable's isolated workflow and package-integrity check before uploading artifacts |
| Remove several programs | Persist the reviewed queue, keep custody of bootstrap children, show each outcome, and stop remaining work on restart or uncertain results |
| Return after closing Final Zero | An independent watcher retains the launched Windows Job and records its outcome; reopening resumes monitoring without relaunching the vendor |
| Understand recovery | One Recovery center shows available file, registry and startup backups alongside exact restore effects and unavailable reasons |
| Inspect a running process | Open the separate Monitor with live, explicitly limited inspection and identity-checked actions |
| Find a file handle | Search accessible disk-file names with a bounded helper; show denied/partial results and never imply that no match proves a file is unlocked |
| Capture process diagnostics | Review the exact process and new private output; preserve target identity and record capture/cancellation outcomes |
| Follow sessions and updates | Record observed WTS events without inventing past activity; make cached/online update discovery explicit and separate from installation |
| Customize a tray instrument | Select real cores/devices, retain unavailable selections and display missing data honestly |
| Keep working during a slow system read | Release Python's interpreter lock during native counter calls, preserve bounded histories and show unavailable/stale readings honestly |
| Find current work quickly | Combine activity and text filters, distinguish Windows state from sampled work, preserve process identity and show direct match counts |
| Upgrade a customized process view | Migrate widths, visibility, order and sorting by column name, and preserve later choices for the new Activity column |

The source tests, packaged tests and actual native renders are the evidence.
Monitor 0.3.2 passed 1,285 source tests (19 skipped) in 104.80 seconds and
61 packaged smoke checks, both with native exit 0. Its Windows 10 Sandbox matrix
passed 411 parent checks, including 0.3.1 → 0.3.2 upgrades in both install modes
and real non-admin use; the separate runtime report passed 32 checks. Six
installed/upgraded smokes each passed 61 checks. Current tray proof includes
20 native checks, 864 generated contact-sheet frames and exact preview pixels
at 100%, 125% and 150% DPI. The 120.103-second six-icon Performance phase used
22.728% of one CPU core (1.4205% of the guest), peaked at 147.664 MiB RSS and had
an 82.198 ms maximum GUI heartbeat gap. These are instrumented guest measurements,
not bare-metal, long-soak or comparative speed evidence. The exact current index
is `build/monitor/verified-artifacts-0.3.2.json`. Historically,
Monitor 0.3.1 passed 1,219 source tests (19 skipped) in 107.56 seconds and
61 packaged smoke checks, both with native exit 0. The Windows 10 Sandbox matrix
passed 411 parent checks, covering both install modes, genuine 0.3.0 → 0.3.1
upgrades, real non-admin use and profile custody; the separate runtime report
passed 32 checks. The 120.078-second six-icon Performance phase used 22.498% of
one CPU core, peaked at 148.703 MiB RSS and had a 115.348 ms maximum GUI heartbeat
gap. These guest measurements do not establish long-duration soak results or a
comparative speedup. The preserved 0.3.0 candidate passed 1,149 source tests (19 skipped) and
57 packaged smoke checks, both with native exit 0. Its complete Windows 10
Sandbox matrix passed 411 parent checks with zero failures, including fresh
installs, reinstalls, genuine 0.2.0 upgrades, non-admin use and profile custody.
The separate packaged runtime report passed 32 checks. All three earlier failed
matrices remain preserved;
the exact native API behind the earlier guest stall was not proved. The passing
120.097-second six-icon Performance workload measured 21.129% of one CPU core,
141.031 MiB peak RSS and a 77.228 ms maximum GUI heartbeat gap. These guest results
do not establish bare-metal or long-duration soak performance.
Test totals alone do not establish administrator permissions, third-party
uninstaller behavior, or installer upgrade acceptance on another Windows machine.
Current measured results live in [native status](NATIVE_QT_STATUS.md), the
[Windows install qualification](WINDOWS_INSTALL_ACCEPTANCE.md) and
`build/native/verified-artifacts.json`. The previous local 1.1.0 baseline passed 752 source
tests (18 optional build tests skipped) and the Windows 10 Enterprise build
19041 Sandbox matrix: current-user/all-users install, reinstall, genuine
published v1.0.10 upgrade, running-app guards and uninstall custody. A separate
non-elevated account and disposable real registry/task operations were also
checked. That baseline does not qualify the changed 1.2.0 / Monitor 0.1.0 artifacts.
The Final Zero 1.2.0 / Monitor 0.1.0 baseline candidates passed 822 source tests (18 optional build/release checks skipped), packaged integrity, and the expanded Sandbox matrices from both baselines. Both apps passed non-administrator use; real queue/registry/task checks passed. Both remain unsigned, untagged and unpublished.

The earlier Final Zero source Qt performance report passed 13 checks with a 120-second
tray-monitor phase: 1.12% of one CPU core, 1.445 MiB RSS growth, a 40.942 ms maximum
UI heartbeat gap and 20.355 ms scan-cancellation latency. The measured workload
uses disposable demo files and read-only live counters. It is neither a packaged
measurement nor a long-duration Monitor-companion benchmark; see native status.

## Next work, in order

1. Extend the passed 0.3.2 packaged/runtime and Windows install/upgrade acceptance
   with long-duration soak tests and broader real hardware coverage. Preserve
   the historical 0.3.1 and 0.3.0 Windows 10 Sandbox matrices, exact
   artifact identities, unchanged Final Zero 1.2.0 binaries and historical failures.
2. Complete remote CI acceptance before publication. The owner has
   confirmed that Windows 11 access and a signing certificate are unavailable;
   retain these as explicit limitations without blocking authorized local work.
   ARM, reboot persistence, Explorer restart and broader interrupted/parallel
   installations remain future qualification.
3. Expand Programs inventory and vendor coverage only when each source has a
   working removal and failure contract. Folder-name matches are optional
   candidates; leftover archive/delete always requires a separate review.
4. Add accessibility acceptance for contrast themes and screen readers, alongside
   keyboard and mixed-DPI checks. Material styling must preserve these controls.
5. Expand the companion's long-run stale-data acceptance separately from
   Final Zero's lightweight tray sampler. Additional sensor
   providers, remote handle closure and wider competitor coverage require
   separate implementation and acceptance; current diagnostics do not establish
   full MiTeC parity.

Release quality means a person can complete the job and understand what happened.
Archive bytes are not free bytes; a rendered graph is not a process manager;
a passing mocked registry test is not an administrator-level host qualification.

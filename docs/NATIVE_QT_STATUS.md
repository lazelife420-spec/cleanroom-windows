# Native Qt desktop status

Updated 2026-11-03. Current work is local Qt candidate **1.2.0** and separate
**Foundry Monitor 0.3.2**. Both are unsigned, untagged and unpublished. Monitor
qualification is tracked in [its current record](FOUNDRY_MONITOR_QUALIFICATION.md).
The 0.3.2 Windows 10 Sandbox matrix passed 411 parent checks; its separate packaged
runtime report passed 32 checks. The prior 0.3.1 Windows 10 Sandbox matrix passed 411 parent checks; its separate
packaged runtime report passed 32 checks. The prior 0.3.0 Windows 10 Sandbox matrix
passed 411 parent checks; its separate packaged runtime report passed 32 checks. Existing Final Zero
1.2.0 binaries are retained unchanged. The 0.3.1 Monitor installer is preserved
for the current genuine upgrade matrix; older baselines remain historical.
Historical Final Zero 1.2.0 / Monitor 0.1.0
Windows 10 evidence remains below. The previous **1.1.0**
Windows 10 install/upgrade baseline passed; see the
[qualification record and repeat command](WINDOWS_INSTALL_ACCEPTANCE.md).

## Supported application

Final Zero uses Python with PySide6/Qt Widgets. The main window, review dialogs,
receipt viewer, table models, worker delivery, and system tray are native Qt
components. There is no Electron or embedded browser in this desktop build.

- Source entry: `python finalzero.py`.
- Compatibility entry: `python startup_manager_gui.py` opens the same Qt app.
- Portable build: `powershell -ExecutionPolicy Bypass -File build_exe.ps1` produces
  `dist/Final Zero/FinalZero.exe`. Keep its `_internal` directory beside it.
- `build_native.ps1` and `FinalZero.spec` are compatibility build entry points
  for the same `Final Zero` distribution.
- Retired Tk sources and their UI-specific tests are preserved under
  `legacy/tk_desktop/`, outside the active runtime and test collection.

The nine workspaces are Home, Clean files, Archive & restore, Activity, Startup,
Programs, Registry repair, Schedule, and Settings. The navigation groups them
into Workspace, System, and Tools. The Tools menu exposes supporting workflows
without launching another legacy interface.

## Workflow and backend map

| Native surface | Operation and backend | Result and recovery |
|---|---|---|
| Home / Clean files | `Final ZeroService.scan` calls the standard or bounded parallel scanner in `main.py` / `performance_engine.py` on a background worker | Read-only candidate list; nothing checked automatically; stop retains discovered results |
| Clean files → Archive | `Final ZeroService.archive` → `main.apply_actions` and collision-safe `file_transactions` | Moved items are journaled, receipted, and listed for restore; duplicate-content separation records every move |
| Clean files → Delete | `DeleteDialog` → `Final ZeroService.delete` → the shared action engine | Explicit Recycle Bin or permanent-delete choice; changed files are skipped; permanent deletion requires `DELETE` and has no Final Zero recovery copy |
| Programs → leftover review | `find_leftovers`, `archive_leftovers`, `delete_leftovers` with protected-directory checks | Optional folders start unchecked; archive preserves a restore path, permanent deletion does not |
| Archive & restore | `Final ZeroService.restore` → file restore or registry import adapter | Existing live files are preserved using conflict-safe names; changed type/size, links, ambiguous copies and stale operation identities cannot be restored |
| Archive → delete copies | `preview_prune` → typed Qt review → journaled `Final ZeroService.prune` | Eligible/skipped counts, fingerprints rechecked under the history lock, durable intents before removal; original live paths are protected |
| Registry repair | `registry_health` missing-file scanners → fresh result comparison → `registry_operations.archive_targets` | A valid export and durable intent precede removal; failed mutations retain their valid exports and report failure |
| Programs → official uninstall | `uninstaller.list_installed_programs`, exact registration lookup and `ProgramQueue` | Persists reviewed selections, runs official uninstallers sequentially, retains child-process custody and per-program results; vendor changes have no Final Zero rollback |
| Archive / Tools → Recovery center | `load_recovery` and `restore_recovery`, dispatched through the existing foreground worker | Verified archive/registry copies and disabled-startup backups share one review; stale selections are rejected before mutation and unavailable records explain why |
| Programs → Force remove | Reviewed token plan in `AdvancedService.force_preview` / `force_apply` | Rechecks the installed-program registration and reviewed folder metadata, exports registry targets before removal, and archives or permanently deletes only checked targets; partial failures are reported |
| Startup | `startup_manager` inventory with `startup_manager_admin` mutation helpers | Supported Run-key entries can be disabled and re-enabled; folder and task sources are inspection-only in this UI |
| Schedule | `WindowsTaskScheduler` COM adapter in `task_scheduler.py` | Inspect, create/update daily or weekly, run now, and remove; current signed-in user, no stored password, archive-first headless command, no archive pruning |
| Tray | `NativeTray` with `QSystemTrayIcon`, native metric painting and an independent local counter sampler | Custom CPU/RAM/disk/network graphs, bars, percentages or artwork; scan/stop, receipt, archive, system tools, proof export, show/hide and Quit; restores the visible window if the tray disappears |
| Rewind | Restorable day buckets from current history → `Final ZeroService.restore` | Restores the remaining archived items for a chosen day; does not claim recovery for permanently deleted items |
| Activity / custody / proof | `cleanup_log_io`, `receipt_core.custody`, `ledger`, `audit` | Actual actions, available copies, explicit gaps, and self-contained HTML audit export |
| Receipt viewer | `receipt_desktop` Qt window → `receipt_core.parse`, `validate`, `export` | Summary, recorded items, raw text, current copy checks, clipboard summary and HTML export; older receipt text remains readable |
| Local receipt library | Tools → enumeration of the configured local receipt directory | Search and open saved receipt files in the Qt viewer; no separate database or import migration |
| Explorer commands | Qt editor → `shell_context_menu` and `shell_actions` | Manages Final Zero’s own per-user commands; install from a packaged app so registered paths do not depend on source Python |
| Settings / diagnostics | Atomic YAML settings write and metadata-only diagnostics | Scan scope, rules, exclusions, scanner controls, tray preference, benchmark/cache commands, and desktop/tool entry points |

A successful archive on the same volume moves data but does not inherently free
disk space. Recycle Bin deletion usually keeps those bytes allocated until the
bin is emptied. Permanent deletion and archive pruning remove the recovery copy.
Receipts distinguish those actions instead of calling every outcome reversible.

`cleanup_log_io.ActionJournal` records durable intents before mutations and
atomically commits action history. Recovery can discover completed operations
from an interrupted journal. Registry exports remain available after a failed
removal rather than being discarded to make the history look successful.

## Added in the 1.2.0 candidate

Programs now has a native removal queue with review, stop, resume, retry and
per-program leftover review. The journal beside the active configuration records
intent and process identity before vendor execution. A suspended vendor process
is assigned to a Windows Job; an independent helper retains that Job and the root
process handle, starts only the already-reviewed process, and persists its final
outcome. A bootstrap parent exiting does not release the next queue item while
its children are running. Closing Final Zero or stopping the queue leaves the
active vendor running; reopening can recover its monitor or saved outcome without
launching it again. Unknown results remain explicit and block unsafe continuation.

The queue rechecks the exact uninstall registration before launch and after
completion. Exit codes, remaining registration, cancellation and restart requests
produce distinct outcomes. A recorded restart-required result blocks preparing
another queue until Windows has restarted. A successful exit plus an absent registration does not
claim all files are removed. Leftover folder candidates are conservative matches,
start unchecked and require their own review for archive or permanent deletion;
the reviewed metadata is checked again before action. There is no automatic
rollback of a vendor uninstaller, and its own prompts/elevation may still appear.

Recovery center combines archived files/folders, registry exports, disabled
startup entries and irreversible history in one vault surface. Each row explains
what restore will do or why it is unavailable. Pending/failed registry mutations
and backups of still-active startup values remain inspection-only. All selected
records are refreshed and compared before any restore begins. Startup restoration
also compares the reviewed backup inside the store lock; a changed backup cannot
silently become a different restored command. Permanent deletion is never shown
as recoverable, and Recycle Bin history does not imply current Bin availability.

### Separate Foundry Monitor 0.3.2 companion

`python foundry_monitor.py` and `dist/FoundryMonitor/FoundryMonitor.exe` run a
separate Qt application. Its installer target is `dist/FoundryMonitor-Setup-0.3.2.exe`.
Final Zero's Tools menu opens it. The shared Blender materials and PF plaque
provide visual continuity; settings, process lifetimes and installer guards stay
independent.

Version 0.3.2 replaces the tiny tray layout with distinct metric glyphs, larger
plots, full-height levels and separate lanes for paired readings. A strong latest
level distinguishes live zero from missing data; paused and stale states have
different overlays. Normalized history uses explicit missing markers, so legal
2 s/30 s, 5 s/30 s and 5 s/60 s settings no longer break continuous readings into
false gaps. Signed timestamps outside a shortened window are clipped correctly.
Instrument-specific tooltips and dark/light previews retain selected identity;
preview images stay exactly 16/20/24/32 physical pixels at different DPI scales.

Focused rendering tests and the native Windows tray fixture passed. The latter
passed 20 checks, rendered seven metric contact sheets and verified its own icon
and temporary-profile cleanup. Report:
`build/monitor/tray-0.3.2-release/tray-visual-report.json`.
This fixture uses generated readings; it does not establish packaged runtime or
installer acceptance. Separate native preview reports verify exact 16/20/24/32
physical pixels and integer pixel origins at 100%, 125% and 150% DPI.

The final 0.3.2 source suite passed **1,285 tests / 19 skipped** in 104.80 seconds;
packaged smoke passed **61 checks**, both with native exit 0. Package integrity
matched 45 modules and 65 artwork files. Windows 10 Sandbox run
`a5a7f408963641f88b14afcdeedc8485` passed **411 parent checks**, covering both
install modes, real non-admin use, 0.3.1 → 0.3.2 upgrades, busy guards and profile
custody. Six installed/upgraded smokes each passed 61 checks. The separate runtime
report passed **32 checks**; all thresholds remained unchanged.

The current 120.103-second six-icon Performance phase used 22.728% of one CPU core
(1.4205% of the guest), peaked at 147.664 MiB RSS, grew by 8.945 MiB and had an
82.198 ms maximum GUI heartbeat gap. The 14.999-second process phase used 11.772%
of one core with a 42.118 ms maximum gap; hidden six-icon monitoring used 2.966%
of one core. Both QA workers stopped after 834 resource reads without errors or
slow reads. These are instrumented Windows 10 Sandbox measurements, not bare-metal,
long-duration soak or comparative speed evidence. The current immutable index is
`build/monitor/verified-artifacts-0.3.2.json`; older visual and timing evidence below
retains its original release scope.

Version 0.3.1 gives process activity its own column and filters. Working means
CPU ≥0.1% total or combined I/O ≥4 KiB/s; Heavy CPU means ≥10% total. The separate
Windows State column does not imply measured work. Suspended processes are amber,
active work mint and newly observed rows violet. Missing rates remain unknown;
idle requires complete readings below the activity thresholds. CPU cell heat
uses 10%/25% total thresholds and describes usage, not process safety. RAM and I/O
amounts use blue without claiming resource pressure. New hints expire after five
seconds on sampled updates; metadata warming does not create false new arrivals.

Activity and search filters combine, preserve contextual tree parents and count
only direct matches. A selected row leaving the filter cannot transfer reviewed
controls to another process. The native C++ model stores cached cell brushes and
semantic roles without Python painting overrides or another sampler. Old saved
eleven-column headers are decoded at their original count, then migrated by
column name; later saves preserve Activity visibility, widths, order and sorting.

Performance adds labeled graph cards, explicit live/paused/stale states and
selected core/disk/network histories. System workspaces add reported-state
filters, colored status fields and useful empty/disabled explanations. Existing
mechanical parts remain in use; shared color styling changes only when its state
changes. The historical 0.3.1 source suite passed **1,219 tests / 19 skipped** in
107.56 seconds, and the packaged smoke passed **61 checks**, both with native
exit 0. Its Windows 10 Sandbox matrix passed **411 parent checks**, covering both
install modes, real non-admin use, 0.3.0 → 0.3.1 upgrades, running-app guards and
profile custody. Six installed/upgraded smokes each passed 61 checks. The separate
runtime report passed **32 checks**; all runtime thresholds remained unchanged.

The historical 0.3.1 instrumented 120.078-second six-icon Performance phase used 22.498% of one
CPU core (1.4062% of the guest), peaked at 148.703 MiB RSS, grew by 8.988 MiB and
had a 115.348 ms maximum GUI heartbeat gap. The 15.017-second process phase used
7.596% of one core with a 37.567 ms maximum gap. Hidden six-icon monitoring used
3.12% of one core. Both QA workers stopped. These are Windows 10 Sandbox results,
not bare-metal, long-duration soak or evidence of a comparative speedup.
The historical 0.3.1 evidence is `build/monitor/source-tests-0.3.1-release.log`,
`build/monitor/packaged-smoke-0.3.1-release.json` and
`build/monitor/verified-artifacts-0.3.1.json`.

The incremental C++ Qt process model uses batched native Windows counters. Inspectors show
threads, modules, memory-region metadata, windows and executable hash/cached
trust. Reviewed priority, affinity, suspend/resume and termination/tree controls
verify exact process generations and journal outcomes. Services support reviewed
start/stop/restart with configuration and dependency guards.

The handle inspector resolves accessible object types, names and granted access
for a verified process generation. The global finder searches disk-file handle
names. Both use isolated helpers with cancellation and deadlines; denied,
changed, omitted and incomplete results stay visible. Pipes/device names are
omitted and remote handle closure is not implemented. Normal metadata inspection
does not read target contents.

The separate diagnostic bench offers an explicitly reviewed normal minidump to
a new private local file. Dumps may contain sensitive stack/context data; no
full-memory capture or upload is offered. Capture retains target/output handles,
enforces time/size limits and records outcomes. PE fields describe executable
header declarations, not proof that runtime mitigations are enabled. A separate
reviewed VirusTotal link opens the verified hash in the browser without uploading
the executable.

Performance and up to six customized tray icons share one sampler. Per-core CPU,
commit/kernel memory, disks, NICs and supported GPU engines have real histories.
Tray sources can select individual cores/devices. Installed NVIDIA NVML supplies
supported temperature, fan, power and GPU memory readings; persisted selections
use UUIDs rather than reorderable device indices. Windows GPU adapter memory is
reported in bytes, with no invented percentage when capacity is unavailable.

The Windows system sampler uses native CPU/memory and I/O providers with bounded buffers.
`WinDLL` releases Python's interpreter lock during operating-system calls;
there is no fallback to the former GIL-held psutil counter path. CPU accounting
counts interrupt/DPC time once. Disk/NIC totals and individual devices use the
same frame, while cached IP-bound adapter membership preserves the previous NIC
identifiers and aggregate scope. Injected native-delay tests verify continued
Python main-thread execution. The earlier guest's 945 ms sampler duration and
951 ms UI gap motivated this change; the exact slow API remains unproved.

The QA harness also isolates its own CPU/RSS/handle queries on a native worker.
Immutable samples and generation checks require fresh start/end boundaries;
expired boundaries fail. CPU percentages use the resource sample timestamps.
Terminal heartbeat intervals cannot disappear during a phase transition, and
an independent Python heartbeat plus bounded Qt dispatch timing help distinguish
future stalls. The fourth complete 0.3.0 guest run passed with these measurement changes.

System tools provide thirteen native views, including the WTS session journal
and available-update search alongside drivers, sessions, users, autoruns, events,
hardware, update history and window identification. The journal records only
notifications observed while Monitor runs; delayed metadata cannot relabel a
reused session ID. Cached and online update discovery are explicit commands and
never download or install updates. Recording, snapshot export and an action
ledger complete the workbench. Close waits for reviewed actions, helper cleanup
and recording/journal flush; hidden windows stop process polling unless explicit
recording requires it.

Monitor's distinct app/tray identity is modeled in Blender with machined metal,
smoked glass, a cyan telemetry trace and an amber indicator. The dedicated tray
scene simplifies small details. Both transparent ICOs contain 16–256 px frames;
editable source and SHA-256 provenance accompany the renders. Shared workspace
materials and the existing bottom-right PF plaque remain unchanged.

[Monitor scope and limitations](FOUNDRY_MONITOR.md) and its
[current qualification record](FOUNDRY_MONITOR_QUALIFICATION.md) track this
candidate separately from the historical 0.1.0/0.2.0/0.3.0 evidence. The prior 0.3.0 source passed
**1,149 tests / 19 skipped** in 98.47 seconds; the rebuilt package passed
**57 smoke checks**, both with native exit 0. Guard regressions require ordinary-host
acceptance commands to return exit 1 without reports or error dialogs.
The source log and packaged report are
`build/monitor/source-tests-0.3.0-release.log` and
`build/monitor/packaged-smoke-0.3.0-release.json`. The fourth 0.3.0 Windows 10 Sandbox
matrix passed **411 parent checks** with zero failures, covering both install
modes, fresh install/reinstall, genuine 0.2.0 upgrades, genuine non-admin use and
upgrade, busy guards, profile custody, service lifecycle, dumps and global handle
search. Its packaged runtime passed **32 checks**. All three failed guest matrices
remain preserved.

The prior 0.3.0 instrumented 120.097-second six-icon Performance phase used 21.129% of one
CPU core (1.3205% of the whole guest), peaked at 141.031 MiB RSS, grew by 9.172 MiB
and had a 77.228 ms maximum GUI heartbeat gap. The visible process phase used
7.705% of one core with a 30.082 ms maximum gap. Hidden six-icon monitoring used
3.12% of one core; paused monitoring measured 0.0%. The resource reader completed
835 samples without errors or slow native reads, and both QA workers stopped.
These are Windows 10 Sandbox results, not bare-metal, Windows 11 or long-soak
qualification. Generic CPU/AMD/Intel
thermal sensors, NPU telemetry and full MiTeC parity are not claimed.
Final Zero's lightweight tray remains available independently.

## Interface and materials

The interface uses a shared component layer in `final_zero/widgets.py`:
virtual table models, consistent selection details, safe inspection, dark row
menus, explicit primary and destructive actions, and empty/loading states.
Tables can be searched and sorted without creating a widget for every row.
Cleaner category and installed-program filters help narrow large inventories.

`skin.py`, `materials.py` and `controls.py` compose 18 actual Blender Cycles
renders: periodic metal/glass/paper surfaces, machined rims, actuator states,
fasteners and grips. Cached textures and nine-slice edges preserve their scale;
Qt supplies live text, focus and input. Filters, tables, inspectors and actions
share one mounted work frame. Programs prioritizes official uninstall; secondary
actions share a native menu. Cleaner shows real scan/review/action/receipt state,
and per-profile pane sizes survive restarts. See the
[context, research and design record](FINALZERO_MECHANICAL_DESIGN.md). The
lower-right maker plaque uses the official website’s PF Mark G header asset.
Its source URL and SHA-256 are recorded in `assets/brand/pf-website-assets.json`;
the image is bundled locally and does not require a network request at runtime.

## Roadmap reconciliation

The historical plans remain useful product context, but their file locations,
framework restrictions, old test counts, and PR-specific stop rules describe
older lanes. The owner’s current direction explicitly replaces the Tk desktop
and adds real deletion alongside archive. Release publication is still separate.

| Earlier plan | Direction retained in the native app | Scope distinction |
|---|---|---|
| `HOME_CLEANER_V2_IMPLEMENTATION_PLAN.md` | Shared components, focused workspaces, readable state, review before action, explicit proof/recovery information | Native composition now lives in `final_zero/`, rather than extracting more pieces from the retired monolithic Tk window |
| `FACTORY-PR22-MASTER-HANDOFF.md` and sign-off checklists | Grouped navigation, consistent list interaction, safe inspection, native dark menus, useful tray, responsive controls, honest custody | Historical Tk geometry and PR-specific sign-off claims do not establish Qt acceptance; use current native renders and tests |
| `RECEIPT-CORE-PHASE1-IMPLEMENTATION-PLAN.md` | Reusable custody, trust, paths, schema, parsing and rendering beneath the app | Existing `receipt_core/` remains the proof boundary; desktop widgets do not redefine proof semantics |
| `RECEIPT-CORE-RECEIPTVAULT-PLAN.md` | Local proof files, plain-text compatibility, read-only viewing, no mandatory account or cloud | The simple receipt library is not the planned indexed ReceiptVault product |
| `PERFORMANCE_ENGINE.md` | Parallel enumeration, bounded work, metadata state, size-first hashing, benchmark/cache controls | Cleaner scans retain unchanged eligible files in results; incremental bookkeeping must not make outstanding candidates disappear |
| `RELEASE-v1.0.9.md` / `RELEASE-v1.0.10.md` | Expose real tools, conservative leftover matching, unchecked optional targets, visible failure states | These historical release notes and screenshots are not a release announcement for the Qt migration |

The broader ReceiptVault roadmap still proposes a local index, import workflow,
structured date/kind/trust searches, audit indexing and receipt/log correlation.
Those are future features. Opening an external receipt or browsing current local
receipts does not by itself implement that index or import system.

Disk Foresight and arbitrary recommendation scores are not presented as separate
finished tools in the Qt surface. A catalog entry should correspond to an actual
usable workflow, as the v1.0.9 notes require.

## Blender identity and mechanical workspaces

The Final Zero product mark is an actual Blender model: a continuous titanium C,
a separate mint enamel archive drawer, and a graphite chassis. Editable source,
three scenes, rebuild instructions, and file hashes live in `assets/design/`.
`scripts/blender_final_zero_brand.py` renders it; `scripts/generate_icons.py`
packages the renders. Dedicated tray geometry is exported at ten native sizes
from 16 through 256 px, with a graphite keyline for light and dark taskbars.
The application and tray use separate ICOs. The PF maker plaque remains at the
lower right, separate from the product identity.

Every workspace shares the same chassis, header mounting, filter deck, action
placement and inspection grip. Each has its own functional surface: Programs
uses warm cast alloy, Startup blue switchboard metal, Archive a dark vault,
Activity a paper ledger, Registry a precision panel, and Schedule an instrument
panel with a recessed time counter. Related review dialogs inherit their
workspace material. Receipt previews use paper.

`MaterialButton` retains native Qt input and accessibility while the face and
label travel 2 px on a real press. Navigation remains latched. The pane grip
really resizes the list/inspector by mouse and keyboard. The status lamp follows
worker state. These controls use static, shared textures and native paint;
there are no decorative animation loops or browser surfaces. Interaction,
keyboard, disabled-state, icon-frame and workflow behavior were covered by the
preceding baseline checks; current candidate qualification is tracked below.

## Follow-up acceptance and organization

### Customizable system tray monitor

Right-click the notification icon and choose **Customize tray icon…**, or open
**Settings → Tray monitor**. The default is a CPU + memory history graph.
Single CPU or RAM meters support history, level bars and a percentage number;
paired meters and disk/network transfer rates support history or bars. Primary
and secondary colors and 0.5 / 1 / 2 / 5 second updates are saved locally under
`desktop.tray_monitor`. Settings previews show actual 16 / 24 / 32 px frames on
light and dark backgrounds, clearly distinguishing example data from live data.
Unsaved previews do not change the active tray. Save applies changes immediately;
Discard restores the saved values. A local PNG/ICO can replace the Final Zero
emblem in artwork mode. Artwork mode stops monitoring work.

`telemetry.py` collects aggregate CPU, available/used physical memory, disk read /
write and network receive / send counters on one independent worker. It does
not compete with the cleaner's single foreground job. A one-item mailbox and
60-sample graph history bound memory use; no process inventory or network request
is needed. Throughput graphs share an automatic recent-peak scale, while CPU/RAM
use 0–100%. Hover text includes actual rates and units. First samples, failed
counters and delayed readings are shown explicitly instead of fabricated zeros.
Notification icons are painted at six native sizes from 16 through 64 px.

Windows controls taskbar versus hidden-icons placement. Monitoring continues
while Final Zero is hidden to the tray and stops on Quit. If the shell's tray
disappears, the window returns and sampling pauses; the icon recovers when the
tray is available again. The sampler can shut down without waiting indefinitely
on a stalled Windows query. The separate Foundry Monitor companion supplies the
expanded process/service diagnostic workbench; it does not replace these
lightweight tray counters.

The preceding tray milestone passed **643 tests / 18 skipped** and packaged
Windows verification. The current candidate adds workflow, pane-memory and
rendered-part checks; its complete verification is listed below. Reapplying an
unchanged shared theme returns immediately instead of rebuilding styles across
existing windows.

Archive defaults to restorable copies, keeping historical restores and deleted
copies out of Select All. Explicit views expose attention items, restored items,
deleted copies, or all history. Startup filters by source; Activity filters by
action, with text search combined in each view.

Restore now checks current archive type/size and operation identity under the
history lock. Force removal and normal leftover review fingerprint directory
metadata before confirmation and recheck it before mutation. Historical archive
records without hashes do not establish detection of same-size content changes.

A read-only check against real Windows exposed wrapped COM missing-task errors
and premature COM proxy release. Both were corrected. The packaged Schedule page
was checked through Windows accessibility: absent task detected, Save enabled,
Remove disabled, and clean exit. Real startup/program inventories and registry
reference scans also passed through Qt workers; registry findings stayed
unchecked. Real in-memory task definitions confirmed weekly flags, current-user
logon mode, least privilege, overlap policy and config quoting. No host tasks
were registered or run, and no host registry values were repaired during these
checks. Source and ordinary packaged smoke tests use isolated adapters. The
later [Windows Sandbox qualification](WINDOWS_INSTALL_ACCEPTANCE.md) also ran
real registry and scheduled-task mutations against disposable guest fixtures.

## Configuration and local data

The [product direction and release work order](PRODUCT_DIRECTION.md) keeps
Final Zero focused on cleanup, removal, recovery and receipts. The full task
manager is a separate companion product; the present tray monitor is an optional
lightweight component.

Settings now distinguish saved values from a draft. Scan redirects unsaved scope
to Settings; Save and scan waits for a successful atomic save before starting.
Discard restores saved values. Excluding a selected file preserves other draft
exclusions, and close-to-tray behavior follows the saved preference.

Home describes the latest actual history record and its present recovery state.
Its next action selects that record in Archive or Activity, clearing stale
filters. The newest saved receipt is labeled separately because it can describe
an earlier action. Filtered lists offer one way to clear both search and category
filters; navigation during a running job loads the requested inventory afterward.

Receipt storage failure after successful leftover, registry or force removal is
reported separately from the completed journaled work. The interface still
refreshes its result and recovery records. Archive pruning also surfaces its
receipt warning.

Startup changes preserve the exact Run key, including WOW6432Node, and the value
type. A locked, atomic recovery-store write precedes removal, and the current
value is rechecked. Restore refuses to overwrite a different live value.
Standard-user HKCU writes use Windows permissions; HKLM writes require admin.
Retained backups of still-active values are inspection-only recovery records.
Damaged recovery-store files are preserved and block mutations.

The packaged app discovers or creates per-user
`%LOCALAPPDATA%/Final Zero/cleanup_config.yaml`; developer-specific configuration
is not bundled. Source mode may use the repository’s `cleanup_config.yaml`;
use `--config` to select an explicit file. Scan paths, archive destination, and
history location are displayed in the app’s settings and diagnostics.

Receipts and native logs live under the per-user Final Zero directory. Archive
files go to the configured destination, which may be on another drive. The
one-time historical data-directory migration preserves the original directory.
Copies are verified and published atomically without replacing existing profile
files; interrupted copies and receipt writes remain retryable. Nothing in the
native migration requires bulk rewriting old receipts. Published v1.0.10 already
used the Final Zero profile directory. Tests separately cover its archive rows
without `event_id`/`kind` and startup backups without `value_type`, including
preservation of newer files and conflicting live startup values.

Installed scheduling compatibility scripts resolve the adjacent packaged
executable. Installer guards refuse replacement or removal while the native app
or the previous desktop is running. Uninstall preserves configuration, history,
receipts and archived files, and limits its task/Explorer cleanup to registrations
owned by the exact installed executable. Historical uninstall-log receipt
deletes are handled by checked export/restore of the remaining association
trees, with recovery copies retained if restoration cannot be verified. Both
install modes passed the reassigned-association regression after upgrading the
published old app; see the qualification record for exact scope.

Each explicit configuration has its own instance lock. Reopening an explicit
workspace forwards that navigation to its existing window; an ordinary relaunch
preserves the current page. Invalid configuration files produce a visible startup
error without replacement. Build and release workflows now run
`scripts/verify_packaged_smoke.ps1` against the real Windows Qt platform and
`scripts/verify_native_package.py` for source/assets/runtime integrity before
uploading artifacts. These gates were run locally; the edited build and release
CI workflows have not been executed remotely as part of this pass.

Demo mode creates disposable sample files and restricts file actions to that
workspace. It disables live Windows registry, startup, uninstall, Explorer, and
scheduled-task changes. Normal launch is required for those tools.

## Verification and limits

Run from the repository root:

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:QT_QPA_PLATFORM = 'offscreen'
python -m pytest -q
python scripts/native_desktop_gate.py --output build/native-review --benchmark
powershell -ExecutionPolicy Bypass -File build_exe.ps1
powershell -ExecutionPolicy Bypass -File scripts/verify_packaged_smoke.ps1
python scripts/verify_native_package.py
```

Use a new smoke-report path. The native render gate captures actual Qt widgets
against temporary sample files, including a compact window; its benchmark mode
measures table and scan/operation responsiveness. The executable smoke verifies
the packaged GUI against a disposable profile and records its own outcome.

### Current 1.2.0 runtime measurement

`build/runtime-qualification-final-20261103/runtime-performance.json` passed
**13 checks** on Windows 10 build 19045 with 16 logical CPUs, native Qt and
disposable demo files. Its **120-second tray monitoring phase** measured:

| Measurement | Observed result |
|---|---|
| Idle logo CPU, 20-second phase | 0.0% of one core; no sampling worker |
| Tray monitoring CPU | 1.12% of one core; 0.07% normalized across 16 logical CPUs |
| Monitoring RSS growth | 1.445 MiB; peak 120.203 MiB |
| UI heartbeat gap | Maximum 40.942 ms; p99 22 ms |
| Live samples and history | 237 valid CPU/RAM samples; history bounded at 60 |
| Sampling workers and handles | One worker; handles 472 → 470 |
| Stop scan latency | 20.355 ms; stopped after 1,201 of 10,000 fixture files |

Disabling monitoring stopped the sampler; fixture files were preserved. These
are source-runtime observations on this machine, not packaged measurements,
24-hour qualification, a reboot/Explorer-restart test or a Foundry Monitor
companion performance benchmark. Final 1.2.0 qualification passed **822 tests / 18 skipped in 80.96 seconds**, both package-integrity checks, and Windows 10 install matrices from published 1.0.10 and local 1.1.0. Monitor passed both install modes and genuine non-admin use. Exact hashes and nested report counts are in [Windows qualification](WINDOWS_INSTALL_ACCEPTANCE.md).

### Previous 1.1.0 qualification baseline

The following results belong to the previous local Qt build and do not qualify
the new candidate or companion:

- Full suite: **752 passed, 18 skipped in 74.80 seconds**. The skipped cases are the optional
  build-artifact test group; the executable and installer were built directly.
- Ruff passed for the native desktop, receipt viewer and changed safety/tool code.
- Packaged Windows smoke passed real file scan/archive/restore/permanent deletion,
  registry repair/restore and force-remove/restore with isolated registry adapters,
  schedule save/run/remove with an isolated task adapter, tray preferences,
  live CPU/RAM samples and native tray hide/show.
- Windows 10 Enterprise build 19041 Sandbox acceptance passed **235 parent
  checks**, with separate nested reports for **14 standard-user checks**
  (`elevated: false`) and **12 real-system checks**. Both install modes passed
  fresh install, reinstall, genuine published v1.0.10 upgrade, busy-app guards
  and uninstall/data-preservation checks. Standalone receipt viewing and real
  scheduled execution of the installed headless app also passed. The scheduler
  test exposed a missing `win32timezone` package import; it was added and the
  complete matrix rerun successfully. These report counts are not additive
  independent test totals. See [exact artifacts and scope](WINDOWS_INSTALL_ACCEPTANCE.md).
- All **31** checked application/startup modules in the executable's embedded
  Python archive matched the baseline source bytecode; **31 brand files and 19 material
  files** match their source assets. The gate reads the actual executable payload
  and requires `win32timezone`. No Tk, CustomTkinter, pystray or retired UI modules
  are bundled.
- The preceding Qt workflow render review covered 920×600 and 150% scaling;
  the preceding material acceptance also covered 125% and 200% scaling.
- At the preceding performance milestone on this machine, a 100,000-row list
  loaded in 201.7 ms, sorted in 220.0 ms and
  filtered in 111.1 ms. Scanning 5,000 sample files took 393.8 ms with a maximum
  UI heartbeat gap of 24.5 ms. Archiving 1,000 files took 1,635.4 ms and restoring
  them took 1,308.3 ms. These are local measurements, not guarantees for other
  hardware or folders. See `build/native/founder-benchmark/native-gate.json`.
- Source tests include disk-full receipt failures, startup backup failures,
  corrupted recovery stores, stale startup reviews, key/type preservation,
  standard-user policy, settings draft behavior and second-process activation.
- Both local artifacts are unsigned and unpublished. Windows 11, ARM, reboot
  persistence, signing, remote CI and third-party uninstallers remain untested
  in this qualification. The Windows 10 result does not establish those outcomes.
- Baseline outputs were `dist/Final Zero/FinalZero.exe` and
  `dist/FinalZero-Setup-1.1.0.exe`. Current builds target installer **1.2.0**;
  rebuilt paths require fresh hashes. Earlier preview artifacts were moved out of
  `dist` into `build/retired-desktop/`.

Source and ordinary packaged smoke tests inject isolated registry and scheduler
adapters. The separate Sandbox system report verifies real HKCU startup backup /
restore with value-type preservation, registry export/import, and registration,
execution and removal of a real task that archives and restores a disposable
file through the installed executable. The standard-user report verifies a
separate non-elevated account; its packaged system workflows still use adapters.
No owner-host installation, uninstallation, task or registry changes were made.
This does not prove HKLM repair permissions, a particular third-party uninstaller,
every parallel-install arrangement, or every Windows installation. Normal
operations report actual Windows failures.

The owner has confirmed Windows 11 access and a production signing certificate
are unavailable. Those remain explicit qualification/release limits; they do not
require repeated approval requests for the authorized local development work.
ARM, remote CI, reboot persistence and broad vendor-uninstaller coverage remain
unverified. The expanded guest harness uses uniquely owned registry/scripts for
real queue fixtures and separate Monitor install/reinstall/uninstall tests. The
final reports for both baselines passed; exact hashes and counts are retained in
the current Windows qualification record.

No version tag, public release, hosted Truth File update, or installation of
Explorer commands follows automatically from building this local application.

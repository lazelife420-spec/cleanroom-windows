# Windows install and upgrade qualification

> Monitor 0.2.0 has a [separate current qualification record](FOUNDRY_MONITOR_QUALIFICATION.md).
> This page preserves the exact Final Zero 1.2.0 / Monitor 0.1.0 baseline evidence;
> its old Monitor hashes and counts do not qualify the new companion.

Updated 2026-11-03. **Final Zero 1.2.0 and Foundry Monitor 0.1.0 passed local
Windows 10 qualification.** Both remain unsigned, untagged and unpublished.
Tests installed and removed applications only inside disposable Windows Sandbox
guests; no owner-host install, uninstall, registry or task changes were made.

## Exact tested candidates

| Installer | SHA-256 |
|---|---|
| FinalZero-Setup-1.2.0.exe | `64ccf037f1755515f1202a1ca86b9af91565241d18bd49bb78cb4b83fd6945a5` |
| FoundryMonitor-Setup-0.1.0.exe | `848156592ce96e4e0a7c3da217c924ae408ac5f1c82fbe60758fd170f9c66d85` |

Executable hashes, sizes, Authenticode status, source matches and report paths
are in `build/native/verified-artifacts-1.2.0.json`. Portable executables need
their adjacent `_internal` directories. These are local checksums, not public
release attestations.

## Completed Windows matrices

Both fresh guests used **Windows 10 Enterprise build 19041**. Each matrix
covered current-user/all-users installs, reinstall, baseline upgrade, native
launch, busy-app guards, uninstall and synthetic profile preservation.

| Upgrade baseline | Run ID | Parent checks | Nested non-admin checks | Real registry/task checks | Real program-queue checks |
|---|---|---:|---:|---:|---:|
| 1.0.10 (published) | `d5cac4fd2245475292f2ae560c362d16` | 334 | 49 | 12 | 14 |
| 1.1.0 (qualified) | `a94335bfb5c5443b80d4f222bbb917aa` | 334 | 49 | 12 | 14 |

All checks passed. The nested report counts describe their own reports and are
not additive independent test totals. Evidence lives under
`build/windows-acceptance/<run-id>/input/` and `output/`.

- `acceptance-report.json`: complete matrix and pinned installer versions.
- `standard-user-report.json`: a separate account, `elevated: false`, both apps'
  per-user install/use/reinstall/uninstall, Monitor busy guards and data custody.
- `system-report.json`: real disposable HKCU startup backup/restore, registry
  export/import and actual Task Scheduler execution of the installed Final Zero.
- `program-queue-report.json`: real Windows Job children, sequential launch,
  exact registration checks, exit 37 failure, exit 3010 restart pause, unstarted
  remaining items, durable results and monitor reattachment without relaunch.
- `*-packaged-smoke.json` and `.png`: installed native windows and workflows,
  including Monitor under the separate non-administrator token.
- `*install.log`, `*upgrade.log`, `*uninstall.log`: actual Inno operations and
  rejection of changes while the relevant app remains running.

The queue guest test releases desktop handles and reconstructs the queue from
its journal. A separate source regression also exits an entire disposable
desktop process and recovers through the surviving watcher. Neither constitutes
an actual Windows reboot or power-loss test. Ordinary Job children are tracked;
work handed to external services or WMI is not universally contained.

The genuine published baseline is
[v1.0.10](https://github.com/lazelife420-spec/cleanroom-windows/releases/tag/v1.0.10),
SHA-256 `bfeed9a31164b76dc0d18e90b6b083b0f7ea9afc3a59a789c401304373bd65e1`.
The other baseline is the previously qualified **local** 1.1.0 installer,
SHA-256 `9254ebe54596e96d1f020a098d6ec42affac6b36bc33993caefb358d3da45975`.
It was never represented as a published release. Historical receipt-association
reassignment remains protected across both upgrades and uninstall.

## Defect found and corrected

The initial Monitor non-admin run failed when a Windows service's extended
description query raised `QueryServiceConfig2W` / WinError 2. The list now queries
only displayed fields, retains readable services, marks partial fields and
reports incomplete enumeration. Empty inventory still fails smoke. Both full
matrices above passed after rebuilding. The failed earlier run
`969ed77293844a0ead1d195d1cfdc756` remains separate evidence; its Monitor installer
hash is superseded.

The combined source suite passed **822 tests / 18 skipped in 80.96
seconds**. Skips are optional build/release checks; installers were built and
qualified directly. Final Zero verification matched 36 embedded source modules,
31 brand files and 19 material files, including the required `win32timezone`.
Monitor matched its launcher, 13 actual Monitor/shared UI modules, 50 artwork
files, Windows Qt runtime and version. Neither bundles the retired UI.

## Repeat

Build both distributions and installers, then run from the repository root:

```powershell
.\scripts\start_windows_install_acceptance.ps1 `
  -Installer .\dist\FinalZero-Setup-1.2.0.exe `
  -PreviousInstaller .\build\windows-acceptance\baselines\FinalZero-Setup-1.0.10-published.exe `
  -PreviousVersion 1.0.10 `
  -MonitorInstaller .\dist\FoundryMonitor-Setup-0.1.0.exe
```

Repeat with `FinalZero-Setup-1.1.0-qualified.exe` and `-PreviousVersion 1.1.0`.
The launcher hashes every input into its manifest, uses a new run directory,
maps input read-only and output writable, and disables guest networking,
clipboard, audio/video, printer redirection and virtual GPU. Require the final
report's `stage: complete`, `ok: true`, every check passed and all nested reports.
A successful launcher invocation alone is not acceptance. Dispose the owned
guest after preserving its evidence. Never run guest mutation scripts on the host.

## Scope and remaining limits

Profiles are compatible synthetic fixtures, not captured owner data. Source
regressions also cover exact published historical archive/startup schemas.
Ordinary Final Zero smoke uses isolated registry/task adapters; the separate
system report proves the real guest operations. Monitor smoke reads live system
data and terminates only its own inert child.

Windows 11 access and a trusted signing identity are unavailable, as confirmed
by the owner. Windows 11, ARM64, actual reboot/power-loss interruption, Explorer
restart, hosted CI, 24-hour soak, and every third-party vendor uninstaller remain
unqualified. Monitor is an initial process-inspection companion, not full MiTeC
feature parity. See [native status](NATIVE_QT_STATUS.md) and
[Monitor scope](FOUNDRY_MONITOR.md).

The previous 1.1.0-only matrix remains in run
`5335e8ff7a0549629c7eb0b74fe37155` and
`build/native/verified-artifacts-1.1.0.json`; its earlier counts and hashes do not
replace the current records above.

# Foundry Monitor 0.3.2 qualification (superseded)

> **Superseded.** This records the earlier Foundry Monitor-branded 0.3.2
> artifacts. The product is now Shadow State; the current qualification record
> is [SHADOW_STATE_QUALIFICATION.md](SHADOW_STATE_QUALIFICATION.md).

This is a local, unsigned, untagged and unpublished candidate. The exact accepted
index is [verified-artifacts-0.3.2.json](../build/monitor/verified-artifacts-0.3.2.json).
Final Zero 1.2.0 binaries remain unchanged. Recorded at 2026-11-04T04:38:41.933281+00:00.

## Deliverables

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| FoundryMonitor.exe | 4,434,933 | `1950dc0cbbad0431056f805de2e0df3f931479bb3b19571a03c12cbd6b424d15` |
| FoundryMonitor-Setup-0.3.2.exe | 44,103,477 | `536d809519e8e03540562b2ea9f2cc82ebcbe20c80769a46dc832d0301ca3ec8` |

Both artifacts are NotSigned. The complete prior 0.3.1 payload, installer and
qualification remain under `build/monitor/baselines`; its immutable index is
`build/monitor/verified-artifacts-0.3.1.json`. Earlier indices remain untouched.

## Tray changes verified in this release

- Native metric icons identify CPU, RAM, paired CPU/RAM, disk, network, GPU and GPU
  memory. Larger plots and solid latest-reading markers make current levels clear;
  paired metrics use separate lanes. Zero, missing, paused and stale are distinct.
- Normalized graph timelines no longer invent gaps at legal interval/history
  combinations, including 2 s/30 s, 5 s/30 s and 5 s/60 s. Older negative normalized
  timestamps clip out when the history window shrinks.
- Tooltips retain instrument identity and describe the current reading/state.
  Preference previews preserve exact 16, 20, 24 and 32 physical pixels on dark and
  light backgrounds at 100%, 125% and 150% DPI. No new sampler was added.

## Source, package and native tray verification

The full repository suite passed **1,285 tests, with 19 skipped, in 104.80 seconds**,
native exit 0: `build/monitor/source-tests-0.3.2-release.log`. The skips remain
eighteen optional build/release checks and one offscreen WTS test; real builds and
Windows acceptance ran separately. The earlier pre-window-scale-fix test run is
retained and superseded by this final run. Package integrity matched the launcher,
**45 modules**, **65 artwork
files**, version and Windows Qt runtime. Packaged smoke passed **61 checks**, native
exit 0. No legacy/browser UI is bundled.

The final tray fixture passed **20 checks**, native exit 0. Its seven contact
sheets contain **864 generated frames** across exact 16/20/24/32 pixels, dark/light
backgrounds, supported graph/bar/number styles, zero/low/high/missing readings and
paused/stale states. All six native source sizes (16/20/24/32/48/64) were present.
One owned Windows tray icon exercised all style/state combinations, then was
hidden and destroyed; the isolated profile remained unwritten and was removed.
The shell chooses its own slot dimensions; these are separate from source pixels.
Report: `build/monitor/tray-0.3.2-release/tray-visual-report.json`.

Native preference reports at `evidence/monitor-tray-preferences-pixels-20261104-`
`{100,125,150}/report.json` verify eight exact-size preview targets per scale and
integer physical pixel origins. These are illustrative fixtures, not live counter
benchmarks. Earlier 0.3.1 activity/performance/system layout captures remain
historical evidence and are not presented as new 0.3.2 visual results.

## Windows 10 installation and runtime

Accepted run: `build/windows-acceptance/a5a7f408963641f88b14afcdeedc8485`.
Windows: `Microsoft Windows NT 10.0.19041.0`. All input installer and script hashes match.

The parent matrix passed **411 checks**. Separate nested reports passed runtime
**32**, standard-user **83**, native service **15**, diagnostic dump **16**, and
handle finder **12** checks. Parent and nested counts are not summed. Six installed
or upgraded Monitor smokes each passed **61 checks**; retained Final Zero smoke
checks also passed.

Both installation modes, real nonadministrator use, clean install/reinstall,
**0.3.1 → 0.3.2 upgrades**, running-app guards, normal launch, uninstall and profile
custody passed. Service actions used a unique inert service; dump/handle actions
used owned inert children inside the disposable guest. Dump inspection read only
the MDMP header and size, never its contents or hash. No owner-host installation,
uninstall, registry/task/service or session mutations were performed.

| Packaged phase | Seconds | CPU, one core | CPU, whole guest | Peak RSS | Worst UI heartbeat gap |
|---|---:|---:|---:|---:|---:|
| process_view | 14.999 | 11.772% | 0.7357% | 139.062 MiB | 42.118 ms |
| six_icons_performance | 120.103 | 22.728% | 1.4205% | 147.664 MiB | 82.198 ms |
| hidden_monitoring | 10.010 | 2.966% | 0.1854% | 148.008 MiB | 37.688 ms |
| paused | 5.004 | 0.312% | 0.0195% | 141.848 MiB | 23.241 ms |

These measurements come from this 0.3.2 guest run. Runtime thresholds are unchanged;
native visibility, fresh phase boundaries, outstanding heartbeat intervals and
worker shutdown are checked. These are instrumented **Windows 10 Sandbox** results,
not bare-metal benchmarks or long-duration soak results. Host/guest conditions vary;
they do not establish a comparative speedup over MiTeC or a previous Monitor release.

## Remaining qualification limits

Trusted signing, Windows 11, ARM, reboot/Explorer restart, long-duration soak,
hosted CI and real NVML thermal hardware remain unqualified. The owner has no
Windows 11 image or signing service. Full MiTeC parity/superiority is not claimed;
see [implemented features and remaining gaps](SHADOW_STATE.md).
Earlier failed 0.3.0 runs and investigations remain in the preserved
[0.3.0 qualification](../build/monitor/baselines/FOUNDRY_MONITOR_0.3.0_QUALIFICATION.md).
The separately accepted [0.3.1 qualification](../build/monitor/baselines/FOUNDRY_MONITOR_0.3.1_QUALIFICATION.md)
retains the preceding UI evidence. No old timing or visual result is relabeled as current.

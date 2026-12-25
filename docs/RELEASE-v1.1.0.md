# Cleanroom v1.1.0 — local Qt candidate

Cleanroom is a Proof Foundry Windows cleanup utility with an archive-first
proof-loop, explicit deletion, local action records and recovery where a valid
archive copy exists.

This version is an untagged, unpublished development candidate. It replaces the
earlier desktop with Qt/PySide6. It does not establish a new public release or
supersede the published v1.0.10 download until publication actually occurs.

## Candidate changes

- Native workspaces for file cleanup, archive/restore, activity, startup,
  registered-program removal, registry repair, scheduling and settings.
- Blender-rendered component materials with native text, input and table models.
- Local customizable tray counters and graphs.
- Explicit saved-versus-draft settings, Save and scan, actual latest-action
  recovery state and direct navigation to its record.
- Durable startup backups, exact registry location/type preservation and
  separate reporting of receipt failures after completed work.
- Migration copies and the completion receipt publish atomically; interrupted
  copies remain retryable and existing profile files are preserved.
- Installed scheduling compatibility scripts resolve the packaged executable.
- Real scheduled execution includes the `win32timezone` dependency required by
  the frozen Windows task integration.
- Running-app installer guards and exact-executable ownership checks for
  uninstall cleanup of scheduled tasks and Explorer commands.
- Checked preservation of reassigned receipt associations across historical
  upgrade/uninstall records, with recovery exports retained on interruption or
  restoration failure.

## Local artifacts and evidence

Built local outputs are `dist/Cleanroom/Cleanroom.exe` (with its `_internal` folder)
and `dist/Cleanroom-Setup-1.1.0.exe`.

Current evidence is recorded in [native Qt status](NATIVE_QT_STATUS.md), the
[Windows install qualification](WINDOWS_INSTALL_ACCEPTANCE.md) and local
`build/native/verified-artifacts.json`. The [product direction](PRODUCT_DIRECTION.md)
defines the remaining release work. Native screenshots and workflow reports are
local acceptance artifacts; no v1.1.0 public screenshot URLs are claimed here.

Public-release artifact freeze and checksums: **PENDING_FINAL_BUILD**.

The source suite passed **752 tests, with 18 optional build tests skipped**.
Windows 10 Enterprise build 19041 Sandbox qualification passed **235 parent
checks**, with nested reports for **14 standard-user checks** (`elevated: false`)
and **12 real-system checks**. Both install modes passed fresh install,
reinstall, genuine published v1.0.10 upgrade, busy-app guards and uninstall
custody. The standalone receipt viewer and real scheduled headless archive /
restore also passed. Upgrade data was compatible synthetic user data, not a
captured owner profile; source tests additionally use the published old schema.

Tested local installer SHA-256:
`9254ebe54596e96d1f020a098d6ec42affac6b36bc33993caefb358d3da45975`.

The candidate is unsigned. Windows 11, ARM, reboot persistence, remote CI and
third-party uninstallers remain untested. The historical receipt-association
regressions passed in both install modes; broader parallel-install and forced
interruption coverage remains future work. Published checksums and attestations will describe the
exact final release artifacts; this local candidate hash is not that record.

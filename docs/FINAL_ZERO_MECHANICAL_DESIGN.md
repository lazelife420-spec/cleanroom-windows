# Final Zero: mechanical interface research and implementation

Updated 2026-11-03. Local development, not a public release.

## Context reconstructed

The current chat was read back to its initial scan request: the explicit Qt
choice, archive and delete, complete native migration, official PF maker mark,
different workspace materials, one-machine continuity, Blender identity and
customizable tray monitor. Repository context was reconciled against the PR22
handoff/sign-off, Home/Cleaner plan, receipt plans, dependency audit, release
notes and current native status. Historical Tk restrictions are superseded.
Git HEAD is `6dbdc5a`; current Qt changes are in the working tree. A local build
is neither an installed update nor a published release.

The missed requirements were already documented:

- [PR22 master handoff](FACTORY-PR22-MASTER-HANDOFF.md): an integrated frame,
  deliberate actions and useful program guidance, rather than stacked strips
  around a raw table.
- [Home/Cleaner plan](HOME_CLEANER_V2_IMPLEMENTATION_PLAN.md): visible workflow,
  actual receipt state and recovery explanations.
- [PR22 sign-off](PR22-SIGNOFF.md): remembered pane sizes and intentional empty
  states.

The earlier Blender work supplied identity. UI surfaces were mostly gradients
and lines. Functional test counts did not resolve that visual gap.

## Research that changed the implementation

Material should express hierarchy. Windows distinguishes base, transient and
modal surfaces. Final Zero uses a shared housing, mounted work modules, inset
displays and raised controls. This is a physical interpretation for this app,
not a claim that painted Qt surfaces are native Mica.
[Microsoft materials](https://learn.microsoft.com/en-us/windows/apps/design/signature-experiences/materials)

An instrument works when its display and controls follow the same organization
and show real engagement state. Console 1's hardware/display relationship is a
useful reference. Final Zero's workflow positions follow scan, selection, action
and receipt outcomes; they do not animate invented progress.
[Softube Console 1 manual](https://www.softube.com/user-manuals/console-1-mixing-system-mk-iii)

Important commands should stay visible; secondary commands can share a menu.
Official uninstall is now the primary Programs action. Install location,
guidance and Force Remove share More actions, with the same guarded callbacks
available through the row menu.
[Microsoft command bars](https://learn.microsoft.com/en-ca/windows/apps/design/controls/command-bar)

Useful diagnostics connect a selected object to details and related causes.
Process Explorer's selected-process/handle/DLL inspection is a functional
reference; MiTeC establishes a broader process/services/network baseline. The
tray monitor is not that full task manager. Programs and Startup now have
specific inspectors; automatic links between program, startup and process must
wait for verified executable identity rather than fuzzy name matching.
[Process Explorer](https://learn.microsoft.com/en-us/sysinternals/downloads/process-explorer),
[MiTeC Task Manager DeLuxe](https://www.mitec.cz/wp/tmx/)

Blender's metal, roughness, coat and normal inputs describe distinct physical
properties. The assets use different light responses and modeled edges,
gaskets, sockets and fasteners. Input names were also checked against the
installed Blender 5.2.3 API; some current manual URLs were unavailable through
the research browser.
[Blender Principled implementation](https://github.com/blender/blender/blob/main/source/blender/nodes/shader/nodes/node_shader_bsdf_principled.cc)

Qt retains real text, focus, keyboard behavior, table models and hit targets.
Offline renders are cached and composed in logical coordinates. Nine-slice
edges and periodic tiles preserve grain density and fastener proportions.
Normal widget updates handle painting; there is no runtime 3D engine or
decorative animation loop.
[Qt High DPI](https://doc.qt.io/qt-6/highdpi.html),
[QWidget painting](https://doc.qt.io/qt-6/qwidget.html)

## Physical language implemented

| Part / workspace | Material and purpose |
|---|---|
| Shared housing and control deck | Powder-coated graphite; common construction across pages |
| Cleaner | Brushed titanium work module, inset list, real workflow instrument |
| Programs | Warm cast-alloy service panel and explicit uninstall hierarchy |
| Startup | Blue anodized switchboard and state-specific enable/disable guidance |
| Archive | Dark anodized vault framing around recovery records |
| Registry | Satin precision panel, reviewed references and backup-first repair |
| Schedule / readouts | Smoked-glass instruments with native editable controls |
| Activity / completed record | Warm ledger paper and dark readable text |
| Actuators | Graphite, mint and oxide enamel caps with distinct pressed geometry |
| Inspection grip | Real Qt splitter with rendered grip and saved proportions |

There are 18 actual Cycles renders, an editable 18-scene `.blend`, a generator
and SHA-256 provenance. Eight periodic tiles are fully opaque through their
edges. The mesh extends beyond the camera crop while UVs keep the visible tile
period, avoiding antialiased seams. Resizable frames retain their corner and
edge widths. Labels and readings are never baked into images.

Data pages mount filters, tables, inspectors and actions in one frame. Empty or
unselected lists use the full display. At narrow widths Cleaner retains the
workflow positions and hides the duplicate readout; attention messages remain
expanded. Program actions stay reachable when the inspector is hidden.
Per-profile `desktop-layout.json` remembers real pane adjustments separately
from cleanup rules. Hidden zero-width panes do not replace saved proportions.

## Acceptance and remaining scope

Inspect actual Qt renders at 920×600 and 125%, 150%, 200% scaling, including
pressed, disabled, selected and empty states. Test keyboard activation, workflow
truth, real pane resizing and restart restoration. Build and run the packaged
workflow against disposable files and isolated registry/task adapters. Bundled
source and material hashes must agree.

The local render gate in `build/native/blender-final/native-gate.json` loaded
100,000 rows in 212.2 ms, sorted in 222.5 ms and filtered in 109.6 ms. Scanning
5,000 files took 400.6 ms; the maximum UI heartbeat gap was 32.4 ms. These are
local measurements, not guarantees for other machines. No performance advantage
over a competitor is claimed without a controlled comparison.

The full process/services manager, verified process-to-program links, indexed
ReceiptVault and comprehensive Windows contrast-theme support remain future
scope. Keyboard and scaling checks do not establish complete accessibility
conformance.
[Microsoft accessibility checklist](https://learn.microsoft.com/en-us/windows/apps/design/accessibility/accessibility-checklist)

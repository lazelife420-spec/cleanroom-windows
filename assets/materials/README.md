# Final Zero physical UI components

These PNGs are actual Cycles renders from editable Blender geometry and procedural
Principled BSDF materials, not CSS gradients or generated illustrations.

Rebuild from the repository root:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' --background --python scripts/blender_final_zero_materials.py -- --samples 24
```

The editable scenes are in `assets/design/final-zero-materials.blend`; provenance
and output hashes are in `assets/design/final-zero-materials.json`. Lighting comes
from the same upper-left studio key in every scene. Qt draws text and interactive
states over the cached images. Blender is not required by the running app.

| Asset | Size | Intended use |
|---|---|---|
| `graphite.png` | 512 × 512 | Powder-coated common chassis |
| `titanium.png` | 512 × 512 | Brushed service panels and Cleaner |
| `cast.png` | 512 × 512 | Warm cast alloy for Programs |
| `switchboard.png` | 512 × 512 | Blue anodized Startup panels |
| `vault.png` | 512 × 512 | Dark hard-anodized archive drawers |
| `precision.png` | 512 × 512 | Satin Registry / Settings instruments |
| `glass.png` | 512 × 512 | Smoked instrument displays |
| `paper.png` | 512 × 512 | Warm ledger / Activity stock |
| `panel-rim.png`, `well-rim.png` | 256 × 256 | Transparent-center nine-slice frames; 18 px insets |
| `button-{graphite,mint,oxide}-{normal,pressed}.png` | 192 × 64 | Separate sockets and moving enamel / metal caps; 12 px nine-slice insets |
| `fastener.png` | 64 × 64 | Captive machined hex-drive head with real recessed socket |
| `grip.png` | 64 × 32 | Seven machined flutes in a recessed finger grip |

Tiles use periodic four-dimensional noise sampled on a torus so both axes wrap
without an artificial material seam. Sun illumination is spatially uniform for
the material coupons. Component renders add a broad reflection to reveal actual
bevels and recesses. Textured faces may receive a translucent Qt glaze to meet
text contrast requirements; render each material at a consistent pixel scale.

Preserve native edge dimensions when stretching components. Stretch the nine-slice
center and straight edge strips, not the corners. Pressed caps have 2 px downward
travel; labels should travel with their cap. Keep fasteners small and structural.

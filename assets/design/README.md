# Final Zero Blender identity

`final-zero-identity.blend` is the editable source. It contains three real modeled
scenes: the product emblem, simplified notification glyph, and horizontal lockup.
The C is one continuous machined part; the enamel drawer, lid, pull, and graphite
chassis are separate geometry. Materials and studio lights are procedural.

Re-render from the repository root:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' --background --python scripts/blender_final_zero_brand.py -- --samples 48 --resolution 1024
python scripts/generate_icons.py
```

The font uses Windows Bahnschrift when installed. Font files are referenced,
not redistributed. The app uses the rendered PNG/ICO exports and has no Blender
runtime dependency. The tray uses its own simplified front elevation plus a
subpixel graphite edge, rather than shrinking the full hardware badge.
`final-zero-identity.json` records source and output hashes. The Proof Foundry
maker mark remains a separate official asset in the application's lower right.

## UI material library

`final-zero-materials.blend` contains 18 editable Cycles scenes. The generator
`scripts/blender_final_zero_materials.py` builds eight periodic physical material
tiles, two transparent machined rims, six actuator states, a fastener and a grip.
Their PNGs are in `assets/materials/`; `final-zero-materials.json` records hashes,
dimensions and render provenance. `final-zero-materials-preview.png` is the board.

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' --background --python scripts/blender_final_zero_materials.py -- --samples 24
```

Rims use 18-pixel source insets; button caps use 12. Qt preserves those edges
with nine-slice painting, tiles the surfaces, and supplies all live text and
input. Material tiles extend beyond the orthographic crop with UVs retaining
the visible tile period, so all tile pixels are fully opaque. The application
does not require Blender at runtime.

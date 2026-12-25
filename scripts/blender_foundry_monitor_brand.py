"""Model Foundry Monitor's instrument identity with the Final Zero Blender parts.

blender --background --python scripts/blender_foundry_monitor_brand.py -- --samples 64
Then run: python scripts/generate_foundry_monitor_icons.py
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_final_zero_brand import camera, material, plate, prism, rounded_points, setup

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / 'assets' / 'brand'
DESIGN = ROOT / 'assets' / 'design'


def ring(scene, name, width, inner_width, radius, z, depth, mat):
    outside = rounded_points(0, 0, width, width, radius)
    inside = rounded_points(0, 0, inner_width, inner_width, max(.05, radius - (width - inner_width) / 2))
    count = len(outside)
    vertices = [(x, y, level) for level in (z, z + depth) for x, y in outside + inside]
    faces = []
    for i in range(count):
        j = (i + 1) % count
        faces.extend([(i, j, j + count * 2, i + count * 2),
                      (i + count, i + count * 3, j + count * 3, j + count),
                      (i + count * 2, j + count * 2, j + count * 3, i + count * 3),
                      (i, i + count, j + count, j)])
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    bevel = obj.modifiers.new('Continuous machined bezel radii', 'BEVEL')
    bevel.width, bevel.segments = .022, 4
    bevel.harden_normals = True
    normals = obj.modifiers.new('Weighted bezel normals', 'WEIGHTED_NORMAL')
    normals.keep_sharp = True
    return obj


def trace(scene, name, points, z, width, mat):
    curve = bpy.data.curves.new(name, 'CURVE')
    curve.dimensions = '3D'
    curve.resolution_u = 1
    curve.bevel_depth, curve.bevel_resolution = width, 5
    curve.use_fill_caps = True
    spline = curve.splines.new('POLY')
    spline.points.add(len(points) - 1)
    for target, (x, y) in zip(spline.points, points):
        target.co = (x, y, z, 1)
    curve.materials.append(mat)
    obj = bpy.data.objects.new(name, curve)
    scene.collection.objects.link(obj)
    return obj


def disc(scene, name, x, y, radius, z, mat):
    points = [(x + radius * math.cos(i * math.tau / 32), y + radius * math.sin(i * math.tau / 32)) for i in range(32)]
    return prism(scene, name, points, z, .018, mat, .008)


def instrument(scene, materials, *, tray=False):
    graphite, titanium, rubber, glass, cyan, amber, grid = materials
    plate(scene, 'Anodized instrument chassis', 0, 0, 2.98, 2.98, -.25, .22, graphite, .40, .055)
    ring(scene, 'Brushed titanium bezel', 2.84, 2.47, .34, -.015, .11, titanium)
    plate(scene, 'Recessed elastomer gasket', 0, 0, 2.49, 2.49, -.025, .04, rubber, .20, .018)
    plate(scene, 'Smoked instrument glass', 0, 0, 2.34, 2.34, .005, .03, glass, .15, .014)
    if not tray:
        for position in (-.60, 0, .60):
            trace(scene, 'Etched vertical graticule', [(position, -.92), (position, .92)], .043, .005, grid)
            trace(scene, 'Etched horizontal graticule', [(-.92, position), (.92, position)], .043, .005, grid)
        for x in (-1.23, 1.23):
            for y in (-1.23, 1.23):
                disc(scene, 'Fastener counterbore', x, y, .075, .095, rubber)
                disc(scene, 'Satin captured fastener', x, y, .047, .106, titanium)
                trace(scene, 'Fastener slot', [(x - .025, y), (x + .025, y)], .129, .008, rubber)
    # The two peaks form an M-shaped telemetry trace; the amber bar is a
    # separate status instrument, not a baked CPU reading or fake live graph.
    width = .105 if tray else .073
    points = [(-.96, -.12), (-.64, -.12), (-.38, .52), (-.05, -.51),
              (.31, .43), (.57, -.12), (.94, -.12)]
    trace(scene, 'Cyan ceramic telemetry trace', points, .115, width, cyan)
    trace(scene, 'Amber status bar', [(.64, .77), (.97, .77)], .115, .10 if tray else .065, amber)
    if not tray:
        for x, height in ((-.88, .12), (-.70, .19), (-.52, .29)):
            plate(scene, 'Recessed signal registration', x, -.83 + height / 2, .055, height,
                  .054, .012, grid, .018, .005)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=64)
    parser.add_argument('--resolution', type=int, default=1024)
    parser.add_argument('--threads', type=int, default=4)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    BRAND.mkdir(parents=True, exist_ok=True)
    DESIGN.mkdir(parents=True, exist_ok=True)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    graphite = material('Monitor anodized graphite', (.026, .043, .059), .72, .38, True)
    titanium = material('Monitor brushed titanium', (.44, .55, .62), .88, .30, True)
    rubber = material('Monitor matte gasket', (.006, .010, .014), .0, .66)
    glass = material('Monitor smoked glass', (.006, .021, .030), .28, .25)
    glass.node_tree.nodes['Principled BSDF'].inputs['Coat Weight'].default_value = .22
    cyan = material('Monitor cyan ceramic trace', (.006, .49, .70), .16, .25)
    amber = material('Monitor amber status enamel', (.98, .36, .025), .20, .25)
    for mat, color in ((cyan, (.008, .56, .84, 1)), (amber, (1, .32, .008, 1))):
        shader = mat.node_tree.nodes['Principled BSDF']
        shader.inputs['Emission Color'].default_value = color
        shader.inputs['Emission Strength'].default_value = .45
    grid = material('Monitor etched graticule', (.025, .068, .083), .34, .48)
    materials = graphite, titanium, rubber, glass, cyan, amber, grid
    app = setup('Foundry Monitor — machined instrument', args.samples)
    instrument(app, materials)
    camera(app, 'Instrument orthographic', (0, -.24, 9), (0, 0, 0), 3.38, args.resolution, args.resolution)
    tray = setup('Foundry Monitor — dedicated tray instrument', args.samples)
    instrument(tray, materials, tray=True)
    camera(tray, 'Notification front elevation', (0, 0, 9), (0, 0, 0), 3.18, 512, 512)
    for scene, filename in ((app, 'foundry-monitor-render.png'), (tray, 'foundry-monitor-tray-render.png')):
        scene.render.threads_mode = 'FIXED'
        scene.render.threads = args.threads
        scene.render.filepath = str(BRAND / filename)
        bpy.ops.render.render(write_still=True, scene=scene.name)
    bpy.context.window.scene = app
    blend = DESIGN / 'foundry-monitor-identity.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    files = [Path(__file__), ROOT / 'scripts/blender_final_zero_brand.py', blend,
             BRAND / 'foundry-monitor-render.png', BRAND / 'foundry-monitor-tray-render.png']
    manifest = {'generator': 'Blender Cycles', 'blender_version': bpy.app.version_string,
                'samples': args.samples, 'transparent_background': True,
                'design': 'Machined graphite/titanium instrument, cyan M-shaped telemetry trace and amber status enamel.',
                'source': str(blend.relative_to(ROOT)).replace('\\', '/'),
                'files': {str(path.relative_to(ROOT)).replace('\\', '/'): hashlib.sha256(path.read_bytes()).hexdigest() for path in files}}
    (BRAND / 'foundry-monitor-provenance.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print('Foundry Monitor Blender instrument and dedicated tray render complete.')


if __name__ == '__main__':
    main()

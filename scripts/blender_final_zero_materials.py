"""Build offline-rendered physical Qt surfaces and nine-slice components in Blender.

blender --background --python scripts/blender_final_zero_materials.py -- --samples 24
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'assets' / 'materials'
DESIGN = ROOT / 'assets' / 'design'
MANIFEST = {}


def linear_color(hex_color):
    values = [int(hex_color[i:i+2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in values)


def pbr(name, color, metal=.5, roughness=.4, grain=(12, 12), contrast=.1, bump=.06, coat=0):
    """A periodic 4D torus noise is continuous across both texture tile edges."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = nodes.get('Principled BSDF')
    base = linear_color(color)
    shader.inputs['Base Color'].default_value = (*base, 1)
    shader.inputs['Metallic'].default_value = metal
    shader.inputs['Roughness'].default_value = roughness
    shader.inputs['Coat Weight'].default_value = coat
    shader.inputs['Coat Roughness'].default_value = .26
    tex = nodes.new('ShaderNodeTexCoord')
    split = nodes.new('ShaderNodeSeparateXYZ')
    links.new(tex.outputs['UV'], split.inputs[0])
    trig = []
    for axis, scale in (('X', grain[0]), ('Y', grain[1])):
        angle = nodes.new('ShaderNodeMath')
        angle.operation = 'MULTIPLY'
        angle.inputs[1].default_value = 2 * math.pi
        links.new(split.outputs[axis], angle.inputs[0])
        for op in ('SINE', 'COSINE'):
            fn = nodes.new('ShaderNodeMath')
            fn.operation = op
            links.new(angle.outputs[0], fn.inputs[0])
            mult = nodes.new('ShaderNodeMath')
            mult.operation = 'MULTIPLY'
            mult.inputs[1].default_value = scale
            links.new(fn.outputs[0], mult.inputs[0])
            trig.append(mult.outputs[0])
    vector = nodes.new('ShaderNodeCombineXYZ')
    for source, target in zip(trig[:3], vector.inputs):
        links.new(source, target)
    noise = nodes.new('ShaderNodeTexNoise')
    noise.noise_dimensions = '4D'
    noise.inputs['Scale'].default_value = 1
    noise.inputs['Detail'].default_value = 2
    noise.inputs['Roughness'].default_value = .58
    links.new(vector.outputs[0], noise.inputs['Vector'])
    links.new(trig[3], noise.inputs['W'])
    ramp = nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = .18
    ramp.color_ramp.elements[1].position = .82
    ramp.color_ramp.elements[0].color = (*(c * (1 - contrast) for c in base), 1)
    ramp.color_ramp.elements[1].color = (*(min(1, c * (1 + contrast)) for c in base), 1)
    links.new(noise.outputs['Fac'], ramp.inputs[0])
    links.new(ramp.outputs[0], shader.inputs['Base Color'])
    rough = nodes.new('ShaderNodeMapRange')
    rough.inputs['To Min'].default_value = max(.02, roughness - .09)
    rough.inputs['To Max'].default_value = min(1, roughness + .09)
    links.new(noise.outputs['Fac'], rough.inputs['Value'])
    links.new(rough.outputs['Result'], shader.inputs['Roughness'])
    relief = nodes.new('ShaderNodeBump')
    relief.inputs['Strength'].default_value = bump
    relief.inputs['Distance'].default_value = .004
    links.new(noise.outputs['Fac'], relief.inputs['Height'])
    links.new(relief.outputs['Normal'], shader.inputs['Normal'])
    return mat


def points(width, height, radius, steps=10):
    result = []
    for cx, cy, start in ((width/2-radius,height/2-radius,0),
                          (-width/2+radius,height/2-radius,90),
                          (-width/2+radius,-height/2+radius,180),
                          (width/2-radius,-height/2+radius,270)):
        for i in range(steps + 1):
            angle = math.radians(start + i * 90 / steps)
            result.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return result


def mesh_object(scene, name, vertices, faces, material, bevel=0):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    # All fronts use local planar UVs, preserving brush direction on separate parts.
    uv = mesh.uv_layers.new(name='Machining coordinates')
    xs, ys = [v[0] for v in vertices], [v[1] for v in vertices]
    dx, dy = max(xs) - min(xs), max(ys) - min(ys)
    for polygon in mesh.polygons:
        for loop in polygon.loop_indices:
            co = mesh.vertices[mesh.loops[loop].vertex_index].co
            uv.data[loop].uv = ((co.x - min(xs)) / max(.0001, dx), (co.y - min(ys)) / max(.0001, dy))
    if bevel:
        mod = obj.modifiers.new('Manufactured edge radius', 'BEVEL')
        mod.width, mod.segments = bevel, 3
        mod.harden_normals = True
        normals = obj.modifiers.new('Weighted machined normals', 'WEIGHTED_NORMAL')
        normals.keep_sharp = True
    return obj


def solid(scene, name, outline, z, depth, mat, bevel=0):
    n = len(outline)
    vertices = [(x,y,z) for x,y in outline] + [(x,y,z+depth) for x,y in outline]
    faces = [tuple(reversed(range(n))), tuple(range(n,2*n))]
    faces += [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]
    return mesh_object(scene, name, vertices, faces, mat, bevel)


def plate(scene, name, width, height, z, depth, mat, radius=.05, bevel=.012, y=0):
    obj = solid(scene,name,points(width,height,radius),z,depth,mat,bevel)
    obj.location.y = y
    return obj


def ring(scene, name, outer, inner, z, depth, mat, bevel=.008):
    assert len(outer) == len(inner)
    n = len(outer)
    vertices = [(x,y,z) for x,y in outer + inner] + [(x,y,z+depth) for x,y in outer + inner]
    faces = []
    for i in range(n):
        j = (i+1)%n
        faces += [(i,j,j+2*n,i+2*n), (i+n,i+3*n,j+3*n,j+n),
                  (i+2*n,j+2*n,j+3*n,i+3*n), (i,i+n,j+n,j)]
    return mesh_object(scene,name,vertices,faces,mat,bevel)


def setup(name, width, height, scale, samples, *, texture=False):
    scene = bpy.data.scenes.new(name)
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = samples
    scene.cycles.use_denoising = not texture
    scene.cycles.seed = 1937
    scene.render.film_transparent = True
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = .15
    world = bpy.data.worlds.new(name + ' studio')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs[0].default_value = (.55,.61,.68,1)
    world.node_tree.nodes['Background'].inputs[1].default_value = .8
    scene.world = world
    data = bpy.data.cameras.new('Orthographic component camera')
    camera = bpy.data.objects.new('Orthographic component camera',data)
    scene.collection.objects.link(camera)
    camera.location = (0,0,8)
    data.type, data.ortho_scale = 'ORTHO', scale
    scene.camera = camera
    sun = bpy.data.lights.new('Upper left studio key', 'SUN')
    sun.energy, sun.angle = 2.0, .6
    sun_obj = bpy.data.objects.new('Upper left studio key', sun)
    scene.collection.objects.link(sun_obj)
    sun_obj.rotation_euler = Vector((-.6,.8,1.8)).to_track_quat('Z','Y').to_euler()
    if not texture:
        light = bpy.data.lights.new('Broad edge reflection', 'AREA')
        light.energy, light.shape, light.size = 180, 'RECTANGLE', 3
        light.size_y = 4
        obj = bpy.data.objects.new('Broad edge reflection', light)
        scene.collection.objects.link(obj)
        obj.location = (-2,3,4)
        obj.rotation_euler = (-obj.location).to_track_quat('-Z','Y').to_euler()
    return scene


def render(scene, filename, **metadata):
    path = OUTPUT / filename
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True, scene=scene.name)
    MANIFEST[filename] = dict(scene=scene.name, width=scene.render.resolution_x,
                             height=scene.render.resolution_y, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), **metadata)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--samples', type=int, default=24)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    OUTPUT.mkdir(parents=True, exist_ok=True)
    DESIGN.mkdir(parents=True, exist_ok=True)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    palette = {
        'graphite': ('Graphite powder coat', '#283139', .30, .64, (42,42), .30, .23),
        'titanium': ('Brushed titanium service panel', '#657781', .77, .38, (1.3,80), .26, .16),
        'cast': ('Warm fine cast aluminum', '#65584b', .65, .53, (24,24), .35, .28),
        'switchboard': ('Blue anodized switchboard aluminum', '#355669', .76, .35, (2,88), .23, .12),
        'vault': ('Dark hard-anodized vault metal', '#2d4147', .72, .40, (1.4,80), .22, .12),
        'precision': ('Satin precision instrument alloy', '#58646d', .82, .31, (1.8,100), .22, .12),
        'glass': ('Smoked glass over a graphite instrument', '#172f34', .28, .16, (10,10), .08, .018),
        'paper': ('Warm uncoated ledger stock', '#d7d0b9', .0, .91, (55,55), .13, .18),
    }
    mats = {}
    for key, (name,color,metal,rough,grain,contrast,bump) in palette.items():
        mat = pbr(name,color,metal,rough,grain,contrast,bump, .5 if key == 'glass' else 0)
        mats[key] = mat
        scene = setup(name,512,512,2,args.samples,texture=True)
        # Extend geometry beyond the camera crop: an edge coincident with the
        # frame would be antialiased against transparency and show tile seams.
        coupon = mesh_object(scene,'Seamless planar material coupon',
                             [(-1.05,-1.05,0),(1.05,-1.05,0),(1.05,1.05,0),(-1.05,1.05,0)],
                             [(0,1,2,3)],mat)
        # Preserve precisely one UV period across the visible two-unit region.
        for loop in coupon.data.loops:
            co = coupon.data.vertices[loop.vertex_index].co
            coupon.data.uv_layers.active.data[loop.index].uv = (co.x / 2 + .5, co.y / 2 + .5)
        render(scene,key+'.png',tileable=True,material=name)
    edge = pbr('Machined nickel bevel', '#91a1aa', .9,.25,(2,65),.12,.04)
    rubber = pbr('Elastomer gasket', '#10191d', .0,.84,(36,36),.12,.08)
    for name in ('panel-rim','well-rim'):
        scene = setup(name,256,256,2.56,args.samples)
        ring(scene,'Cast supporting frame',points(2.50,2.50,.09),points(2.20,2.20,.035),0,.07,mats['graphite'],.014)
        ring(scene,'Machined outer bevel',points(2.46,2.46,.08),points(2.40,2.40,.06),.07,.02,edge,.008)
        ring(scene,'Inner service gasket',points(2.28,2.28,.055),points(2.20,2.20,.025),.025,.03,rubber,.006)
        if name == 'panel-rim':
            ring(scene,'Inner edge polish',points(2.33,2.33,.06),points(2.29,2.29,.05),.07,.018,mats['precision'],.007)
        render(scene,name+'.png',slice_insets=[18,18,18,18],center='transparent')
    cap_mats = {'graphite':mats['precision'],
                'mint':pbr('Mint enamel actuator','#59c6a0',.24,.30,(22,22),.13,.035,.42),
                'oxide':pbr('Oxide red enamel actuator','#815357',.26,.34,(22,22),.13,.04,.34)}
    for key, mat in cap_mats.items():
        for pressed in (False,True):
            state = 'pressed' if pressed else 'normal'
            scene = setup(f'{key} actuator — {state}',192,64,1.92,args.samples)
            plate(scene,'Fixed black actuator socket',1.88,.60,0,.05,rubber,.06,.018)
            plate(scene,'Fixed machined rim',1.84,.56,.045,.045,mats['graphite'],.055,.016)
            plate(scene,'Moving cap',1.77,.46,.065 if pressed else .13,.09,mat,.045,.024,y=-.015 if pressed else .005)
            render(scene,f'button-{key}-{state}.png',slice_insets=[12,12,12,12],pressed=pressed,
                   travel_px=2 if pressed else 0)
    scene = setup('Captive hex fastener',64,64,.64,args.samples)
    outer = [(math.cos(i*2*math.pi/60)*.248,math.sin(i*2*math.pi/60)*.248) for i in range(60)]
    inner = []
    corners = [(math.cos(i*math.pi/3)*.092,math.sin(i*math.pi/3)*.092) for i in range(6)]
    for i in range(60):
        a,b = corners[i//10],corners[(i//10+1)%6]
        t = (i%10)/10
        inner.append((a[0]*(1-t)+b[0]*t,a[1]*(1-t)+b[1]*t))
    solid(scene,'Black captive seat',[(x*1.17,y*1.17) for x,y in outer],0,.025,rubber,.01)
    ring(scene,'Machined hex-drive fastener head',outer,inner,.02,.08,edge,.012)
    solid(scene,'Hex socket floor',inner,.022,.009,rubber,.002)
    render(scene,'fastener.png',transparent=True)
    scene = setup('Knurled service grip',64,32,.64,args.samples)
    plate(scene,'Grip recess',.60,.27,0,.035,rubber,.045,.012)
    for i in range(7):
        strip = plate(scene,'Machined gripping flute',.025,.16,.04,.025,edge,.008,.004)
        strip.location.x = -.18 + i*.06
    render(scene,'grip.png',transparent=True)
    bpy.context.window.scene = bpy.data.scenes['Brushed titanium service panel']
    blend = DESIGN / 'final-zero-materials.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    manifest = dict(generator='scripts/blender_final_zero_materials.py',blender=bpy.app.version_string,
                    source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    blend_sha256=hashlib.sha256(blend.read_bytes()).hexdigest(),
                    samples=args.samples,render_engine='Cycles',assets=MANIFEST)
    (DESIGN/'final-zero-materials.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(f'Created {len(MANIFEST)} actual Blender material and component renders.')


if __name__ == '__main__':
    main()

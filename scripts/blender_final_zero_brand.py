"""Model and render the Final Zero product mark in Blender. Run with --background.

blender --background --python scripts/blender_final_zero_brand.py -- --samples 48
"""
from pathlib import Path
import argparse
import math
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / 'assets' / 'brand'
DESIGN = ROOT / 'assets' / 'design'


def material(name, color, metal=0.0, roughness=0.35, brushed=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = (*color, 1)
    shader.inputs['Metallic'].default_value = metal
    shader.inputs['Roughness'].default_value = roughness
    if brushed:
        nodes, links = m.node_tree.nodes, m.node_tree.links
        coord = nodes.new('ShaderNodeTexCoord')
        scale = nodes.new('ShaderNodeVectorMath')
        scale.operation = 'MULTIPLY'
        scale.inputs[1].default_value = (3, 240, 6)
        noise = nodes.new('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value = 3
        noise.inputs['Detail'].default_value = 1.5
        ramp = nodes.new('ShaderNodeMapRange')
        ramp.inputs['To Min'].default_value = roughness - .055
        ramp.inputs['To Max'].default_value = roughness + .055
        links.new(coord.outputs['Generated'], scale.inputs[0])
        links.new(scale.outputs['Vector'], noise.inputs['Vector'])
        links.new(noise.outputs['Fac'], ramp.inputs['Value'])
        links.new(ramp.outputs['Result'], shader.inputs['Roughness'])
    return m


def prism(scene, name, points, z, depth, mat, bevel=.04, edge=None):
    n = len(points)
    mesh = bpy.data.meshes.new(name)
    vertices = [(x, y, z) for x, y in points] + [(x, y, z + depth) for x, y in points]
    # Input outline is counter-clockwise.
    faces = [tuple(reversed(range(n))), tuple(range(n, 2*n))]
    faces += [(i, (i+1) % n, (i+1) % n+n, i+n) for i in range(n)]
    mesh.from_pydata(vertices, [], faces)
    mesh.materials.append(mat)
    if edge:
        mesh.materials.append(edge)
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    if bevel:
        modifier = obj.modifiers.new('Machined edge radii', 'BEVEL')
        modifier.width = bevel
        modifier.segments = 4
        modifier.affect = 'EDGES'
        modifier.harden_normals = True
        modifier.material = 1 if edge else -1
        normals = obj.modifiers.new('Weighted face normals', 'WEIGHTED_NORMAL')
        normals.keep_sharp = True
        normals.weight = 40
    return obj


def rounded_points(cx, cy, width, height, radius, steps=10):
    points = []
    for x, y, start in ((cx+width/2-radius, cy+height/2-radius, 0),
                         (cx-width/2+radius, cy+height/2-radius, 90),
                         (cx-width/2+radius, cy-height/2+radius, 180),
                         (cx+width/2-radius, cy-height/2+radius, 270)):
        for i in range(steps+1):
            angle = math.radians(start + i*90/steps)
            points.append((x + radius*math.cos(angle), y + radius*math.sin(angle)))
    return points


def plate(scene, name, cx, cy, width, height, z, depth, mat, radius=.18, bevel=.025):
    return prism(scene, name, rounded_points(cx,cy,width,height,radius), z, depth, mat, bevel)


def camera(scene, name, location, target, scale, width, height):
    data = bpy.data.cameras.new(name)
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat('-Z','Y').to_euler()
    data.type = 'ORTHO'
    data.ortho_scale = scale
    scene.camera = obj
    scene.render.resolution_x, scene.render.resolution_y = width, height


def light(scene, name, location, power, size, color=(1,1,1)):
    data = bpy.data.lights.new(name, 'AREA')
    data.energy, data.shape, data.size, data.color = power, 'DISK', size, color
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (-obj.location).to_track_quat('-Z','Y').to_euler()


def setup(name, samples):
    scene = bpy.data.scenes.new(name)
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.film_transparent = True
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.exposure = .45
    world = bpy.data.worlds.new(name + ' studio')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs[0].default_value = (.17,.21,.26,1)
    world.node_tree.nodes['Background'].inputs[1].default_value = .45
    scene.world = world
    light(scene,'Large softbox',(-3,4,6),650,5,(.86,.95,1))
    light(scene,'Edge reflection',(4,1,4),450,3,(.75,1,.91))
    light(scene,'Lower softbox',(-1,-4,3),260,3,(1,.90,.75))
    return scene


def text(scene, name, body, location, size, mat):
    data = bpy.data.curves.new(name, 'FONT')
    data.body, data.size, data.space_character = body, size, 1.1
    data.extrude, data.bevel_depth, data.bevel_resolution = .008, .003, 3
    font = Path(r'C:\Windows\Fonts\bahnschrift.ttf')
    if font.is_file():
        data.font = bpy.data.fonts.load(str(font))
    obj = bpy.data.objects.new(name,data)
    scene.collection.objects.link(obj)
    obj.location = location
    obj.data.materials.append(mat)
    return obj


def emblem(scene, materials, *, simple=False):
    metal, edge, graphite, enamel, dark, pale = materials
    # One continuous C: open architecture, with an archive drawer in its cavity.
    outline = [(-.68,1.02),(.94,1.02),(.94,.56),(-.43,.56),(-.64,.35),
               (-.64,-.35),(-.43,-.56),(.94,-.56),(.94,-1.02),(-.68,-1.02),
               (-1.08,-.62),(-1.08,.62)]
    outline.reverse()
    if not simple:
        plate(scene,'Graphite chassis',0,0,2.96,2.96,-.28,.22,graphite,.40,.055)
        plate(scene,'Recessed instrument well',0,0,2.65,2.65,-.055,.025,dark,.29,.018)
    prism(scene,'Continuous titanium C',outline,.015,.23 if simple else .29,
          pale if simple else metal,.035 if simple else .06,edge if not simple else None)
    # The drawer is a separate real part, with a recessed finger pull.
    plate(scene,'Archive drawer enamel face',.19,-.05,1.16,.56,.07,.24,enamel,.10,.035)
    if not simple:
        plate(scene,'Drawer lid highlight',.19,.26,1.24,.11,.12,.22,edge,.035,.018)
        plate(scene,'Recessed finger pull',.19,-.045,.43,.075,.313,.012,dark,.023,.006)
        # Two restrained registration cuts in the lower chassis.
        for x in (-1.09,1.09):
            plate(scene,'Chassis witness cut',x,-1.26,.20,.025,-.02,.01,edge,.009,.003)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--samples',type=int,default=48)
    parser.add_argument('--resolution',type=int,default=1024)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    BRAND.mkdir(parents=True,exist_ok=True)
    DESIGN.mkdir(parents=True,exist_ok=True)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj,do_unlink=True)
    metal = material('Brushed titanium',(.62,.70,.75),.83,.29,True)
    edge = material('Polished bevels',(.78,.86,.91),.92,.20)
    graphite = material('Anodized graphite',(.031,.046,.062),.68,.39,True)
    enamel = material('Mint vitreous enamel',(.025,.57,.35),.32,.24)
    dark = material('Recess rubber',(.009,.016,.023),.10,.50)
    pale = material('Tray high contrast ceramic',(.89,.96,.97),.18,.29)
    materials = metal,edge,graphite,enamel,dark,pale
    app = setup('Final Zero — machined emblem',args.samples)
    emblem(app,materials)
    camera(app,'Emblem orthographic',(0,-.42,9),(0,0,0),3.48,args.resolution,args.resolution)
    app.render.filepath = str(BRAND/'final-zero-render.png')
    bpy.ops.render.render(write_still=True,scene=app.name)
    tray = setup('Final Zero — notification icon',args.samples)
    emblem(tray,materials,simple=True)
    camera(tray,'Tray front elevation',(0,0,9),(0,0,0),2.52,512,512)
    tray.render.filepath = str(BRAND/'final-zero-tray-render.png')
    bpy.ops.render.render(write_still=True,scene=tray.name)
    lockup = setup('Final Zero — horizontal lockup',args.samples)
    # Scene instances keep the emblem in the editable scene without rasterizing it.
    for obj in app.objects:
        if obj.type == 'MESH':
            copy = obj.copy()
            copy.data = obj.data
            copy.location.x -= 3.25
            lockup.collection.objects.link(copy)
    text(lockup,'Final Zero wordmark','FINALZERO',(-1.37,-.13,.13),.72,pale)
    text(lockup,'Descriptor','ARCHIVE  /  RESTORE  /  CLEAR',(-1.30,-.68,.13),.16,edge)
    camera(lockup,'Lockup orthographic',(0,-.48,11),(0,0,0),9.7,1940,680)
    lockup.render.filepath = str(BRAND/'final-zero-logo-horizontal.png')
    bpy.ops.render.render(write_still=True,scene=lockup.name)
    bpy.context.window.scene = app
    bpy.ops.wm.save_as_mainfile(filepath=str(DESIGN/'final-zero-identity.blend'))
    print('Final Zero Blender scenes and renders complete.')


if __name__ == '__main__':
    main()

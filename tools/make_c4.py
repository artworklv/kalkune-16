"""Builds web/public/c4.glb: the C4 charge (CC0 model, data/c4/) and a radio detonator (modelled here).

Run with the Python of Blender (it does not touch the house scene or the preferences):
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python tools/make_c4.py

Axes in the glb (three.js): the charge lies with its bottom face on y = 0, the long side along z.
The detonator stands on y = 0, its front face (button, display) looks to +z, the antenna points up (+y).
"""
import math
import os

import bmesh
import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'data', 'c4')
OUT = os.path.join(ROOT, 'data', 'glb', 'c4.glb')      # raw GLB; tools/pack_glb.sh writes web/public/c4.glb
TEX = 512           # texture size in the glb
SCALE = 1.25        # the model is a small charge (0.2 m); a bigger one reads better at game distance


def image(name, noncolor=False, flip_green=False, size=TEX):
    src = bpy.data.images.load(os.path.join(SRC, name))
    if noncolor:
        src.colorspace_settings.name = 'Non-Color'
    src.scale(size, size)
    px = np.array(src.pixels[:], np.float32).reshape(-1, 4)
    if flip_green:
        px[:, 1] = 1.0 - px[:, 1]          # DirectX normal map -> OpenGL (glTF): invert the green channel
    # a generated image: the exporter (format AUTO) writes its pixels; a loaded file would go out at its own size
    img = bpy.data.images.new('c4_normal_gl' if flip_green else os.path.splitext(name)[0], size, size, alpha=True,
                              is_data=noncolor)
    if noncolor:
        img.colorspace_settings.name = 'Non-Color'
    img.pixels[:] = px.ravel()
    img.pack()
    bpy.data.images.remove(src)
    return img


def tex_node(nt, img, x, y):
    n = nt.nodes.new('ShaderNodeTexImage')
    n.image = img
    n.location = (x, y)
    return n


def charge():
    bpy.ops.import_scene.fbx(filepath=os.path.join(SRC, 'C4.fbx'))
    ob = next(o for o in bpy.context.selected_objects if o.type == 'MESH')
    ob.name = 'c4'
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    me = ob.data
    zmin = min(v.co.z for v in me.vertices)
    cx = (min(v.co.x for v in me.vertices) + max(v.co.x for v in me.vertices)) / 2
    cy = (min(v.co.y for v in me.vertices) + max(v.co.y for v in me.vertices)) / 2
    for v in me.vertices:
        v.co.x = (v.co.x - cx) * SCALE
        v.co.y = (v.co.y - cy) * SCALE
        v.co.z = (v.co.z - zmin) * SCALE

    m = bpy.data.materials.new('c4_charge')
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    base = tex_node(nt, image('C4_Base_Color.png'), -600, 300)
    nt.links.new(base.outputs['Color'], bsdf.inputs['Base Color'])
    rough = tex_node(nt, image('C4_Roughness.png', noncolor=True), -600, 0)
    metal = tex_node(nt, image('C4_Metallic.png', noncolor=True), -600, -250)
    # glTF packs roughness (G) and metallic (B) in one image; the exporter does this from the two inputs
    sep_r = nt.nodes.new('ShaderNodeSeparateColor')
    sep_m = nt.nodes.new('ShaderNodeSeparateColor')
    nt.links.new(rough.outputs['Color'], sep_r.inputs['Color'])
    nt.links.new(metal.outputs['Color'], sep_m.inputs['Color'])
    nt.links.new(sep_r.outputs['Red'], bsdf.inputs['Roughness'])
    nt.links.new(sep_m.outputs['Red'], bsdf.inputs['Metallic'])
    nrm = tex_node(nt, image('C4_Normal_DirectX.png', noncolor=True, flip_green=True), -600, -500)
    nm = nt.nodes.new('ShaderNodeNormalMap')
    nt.links.new(nrm.outputs['Color'], nm.inputs['Color'])
    nt.links.new(nm.outputs['Normal'], bsdf.inputs['Normal'])
    emi = tex_node(nt, image('C4_Emissive.png', size=256), -600, -800)
    nt.links.new(emi.outputs['Color'], bsdf.inputs['Emission Color'])
    bsdf.inputs['Emission Strength'].default_value = 1.0
    me.materials.clear()
    me.materials.append(m)
    return ob


def pbr(name, color, rough, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (*color, 1.0)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    return m


def rounded_box(name, size, loc, bevel, mat, segments=3):
    """Box with bevelled edges; `size` and `loc` in metres (Blender axes, z up)."""
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=segments, affect='EDGES', profile=0.5)
    bmesh.ops.translate(bm, verts=bm.verts, vec=loc)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def cylinder(name, r, depth, loc, mat, rot=(0, 0, 0), verts=24, r2=None):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=verts, radius1=r, radius2=r if r2 is None else r2, depth=depth)
    bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=__import__('mathutils').Euler(rot).to_matrix())
    bmesh.ops.translate(bm, verts=bm.verts, vec=loc)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = len(p.vertices) == 4
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def sphere(name, r, loc, mat):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=r)
    bmesh.ops.translate(bm, verts=bm.verts, vec=loc)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def detonator():
    """A handheld radio firing device: olive body, rubber antenna, red guarded firing button, arming toggle, LEDs."""
    olive = pbr('det_olive', (0.105, 0.115, 0.07), 0.62)
    black = pbr('det_rubber', (0.018, 0.018, 0.018), 0.85)
    red = pbr('det_red', (0.55, 0.02, 0.015), 0.35)
    steel = pbr('det_steel', (0.62, 0.62, 0.6), 0.3, 1.0)
    led_r = pbr('det_led_red', (0.9, 0.05, 0.02), 0.2)
    led_r.node_tree.nodes['Principled BSDF'].inputs['Emission Color'].default_value = (1.0, 0.08, 0.02, 1)
    led_r.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 4.0
    led_g = pbr('det_led_green', (0.05, 0.8, 0.1), 0.2)
    led_g.node_tree.nodes['Principled BSDF'].inputs['Emission Color'].default_value = (0.1, 1.0, 0.15, 1)
    led_g.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 3.0
    label = pbr('det_label', (0.75, 0.72, 0.6), 0.7)

    # Blender axes: x = width, y = depth (front face at -y), z = height
    W, D, H = 0.062, 0.032, 0.118
    parts = [
        rounded_box('det_body', (W, D, H), (0, 0, H / 2), 0.006, olive),
        rounded_box('det_grip_l', (0.006, D * 0.8, H * 0.55), (-W / 2 - 0.001, 0, H * 0.35), 0.0025, black),
        rounded_box('det_grip_r', (0.006, D * 0.8, H * 0.55), (W / 2 + 0.001, 0, H * 0.35), 0.0025, black),
        rounded_box('det_face', (W * 0.78, 0.003, H * 0.36), (0, -D / 2 - 0.001, H * 0.33), 0.0012, label),
        # firing button in a guard ring, upper front
        cylinder('det_guard', 0.0125, 0.008, (0, -D / 2 - 0.003, H * 0.72), black, rot=(math.pi / 2, 0, 0), r2=0.0115),
        cylinder('det_button', 0.0085, 0.009, (0, -D / 2 - 0.006, H * 0.72), red, rot=(math.pi / 2, 0, 0), r2=0.0078),
        # arming toggle with its steel lever on the top
        cylinder('det_toggle_base', 0.006, 0.006, (-0.016, 0.0, H + 0.003), steel),
        cylinder('det_toggle', 0.0018, 0.016, (-0.016, -0.003, H + 0.011), steel, rot=(0.35, 0, 0)),
        # antenna: brass foot, rubber whip, ball tip
        cylinder('det_ant_foot', 0.0065, 0.012, (0.017, 0.0, H + 0.006), steel),
        cylinder('det_antenna', 0.0035, 0.15, (0.017, 0.0, H + 0.087), black, r2=0.0024),
        sphere('det_ant_tip', 0.0042, (0.017, 0.0, H + 0.163), black),
        sphere('det_led_arm', 0.0026, (-0.014, -D / 2 - 0.0005, H * 0.9), led_r),
        sphere('det_led_link', 0.0026, (0.014, -D / 2 - 0.0005, H * 0.9), led_g),
    ]
    # three screws on the face plate
    for i, (x, z) in enumerate(((-0.021, 0.19), (0.021, 0.19), (-0.021, 0.48), (0.021, 0.48))):
        parts.append(cylinder(f'det_screw{i}', 0.0016, 0.002, (x, -D / 2 - 0.0028, H * z), steel, rot=(math.pi / 2, 0, 0), verts=10))
    bpy.ops.object.select_all(action='DESELECT')
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    ob = bpy.context.active_object
    ob.name = 'detonator'
    ob.location = (0.0, 0.3, 0.0)    # next to the charge in the .glb file; the game reads each root object alone
    return ob


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    c4 = charge()
    det = detonator()
    for o in bpy.data.objects:
        o.select_set(o in (c4, det))
    bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', use_selection=True, export_yup=True,
                              export_apply=True, export_image_format='AUTO')
    print('c4.glb', os.path.getsize(OUT) // 1024, 'KiB')


if __name__ == '__main__':
    main()

"""Check renders of the first-person clips: the scene as it is, with spheres at the palm centres and arrows for the
hand axes (red fwd, blue palm normal). Used by w_ak74m_fp.py and w_svd_fp.py."""
import bpy, os
import numpy as np
from mathutils import Vector

import rifle_kit as K

_made = []


def _mat(name, col):
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = m.node_tree.nodes['Principled BSDF']
        b.inputs['Base Color'].default_value = col
        b.inputs['Emission Color'].default_value = col
        b.inputs['Emission Strength'].default_value = 1.2
    return m


def _obj(o, mat):
    o.data.materials.append(mat)
    _made.append(o)
    return o


def _arrow(p, d, L, r, mat):
    d = d.normalized()
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=L, location=p + d * (L / 2))
    o = bpy.context.object
    o.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    _obj(o, mat)
    bpy.ops.mesh.primitive_cone_add(radius1=r * 2.5, depth=r * 6, location=p + d * (L + r * 3))
    o = bpy.context.object
    o.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    _obj(o, mat)


def _setup():
    sc = bpy.context.scene
    try:
        sc.render.engine = 'BLENDER_EEVEE'
    except TypeError:
        sc.render.engine = 'BLENDER_EEVEE_NEXT'
    w = sc.world or bpy.data.worlds.new('check')
    sc.world = w
    w.use_nodes = True
    bg = w.node_tree.nodes['Background']
    bg.inputs[0].default_value = (0.42, 0.44, 0.47, 1)
    bg.inputs[1].default_value = 0.6
    cam = bpy.data.objects.get('check_cam')
    if cam is None:
        cam = bpy.data.objects.new('check_cam', bpy.data.cameras.new('check_cam'))
        sc.collection.objects.link(cam)
    sc.camera = cam
    sun = bpy.data.objects.get('check_sun')
    if sun is None:
        sun = bpy.data.objects.new('check_sun', bpy.data.lights.new('check_sun', 'SUN'))
        sun.data.energy = 3.0
        sc.collection.objects.link(sun)
    return sc, cam, sun


def render_marks(marks, unit=1.0, view=Vector((-0.75, -0.55, 0.37)), width=None, label=''):
    """marks: [(pos, fwd, normal)] in world space. view: direction from the target to the camera. Returns an
    H x W x 3 image."""
    sc, cam, sun = _setup()
    mats = (_mat('chk_palm', (1, 0.8, 0.0, 1)), _mat('chk_fwd', (1, 0.05, 0.05, 1)),
            _mat('chk_n', (0.1, 0.3, 1, 1)))
    for p, f, n in marks:
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.007 * unit, location=p)
        _obj(bpy.context.object, mats[0])
        _arrow(p, f, 0.06 * unit, 0.0015 * unit, mats[1])
        _arrow(p, n, 0.05 * unit, 0.0015 * unit, mats[2])
    c = sum((m[0] for m in marks), Vector()) / len(marks)
    v = view.normalized()
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = width or 0.75 * unit
    cam.location = c + v * 3 * unit
    cam.rotation_euler = (-v).to_track_quat('-Z', 'Y').to_euler()
    cam.data.clip_start = 0.01 * unit
    cam.data.clip_end = 10 * unit
    sun.rotation_euler = (-(v + Vector((0, 0, 1)))).normalized().to_track_quat('-Z', 'Y').to_euler()
    sc.render.resolution_x, sc.render.resolution_y = 800, 600
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'PNG'
    path = os.path.join(bpy.app.tempdir, '_chk.png')
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = K.read_png(path)
    # the markers once more alone, drawn over the picture (they are inside the hands)
    hidden = [o for o in sc.objects if o.type == 'MESH' and o not in _made and not o.hide_render]
    for o in hidden:
        o.hide_render = True
    sc.render.film_transparent = True
    sc.render.image_settings.color_mode = 'RGBA'
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(path)
    w, h = im.size
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)
    bpy.data.images.remove(im)
    px = px.reshape(h, w, 4)[::-1]
    a = px[..., 3:4]
    img = img * (1 - a * 0.85) + px[..., :3] * a * 0.85
    sc.render.film_transparent = False
    sc.render.image_settings.color_mode = 'RGB'
    for o in hidden:
        o.hide_render = False
    for o in _made:
        bpy.data.objects.remove(o, do_unlink=True)
    _made.clear()
    print('check frame', label, flush=True)
    return img


def save_grid(tiles, path):
    """2 x 2 grid of 4 tiles."""
    top = np.concatenate(tiles[:2], 1)
    bot = np.concatenate(tiles[2:4], 1)
    K.write_png(path, np.clip(np.concatenate([top, bot], 0), 0, 1))
    print('wrote', path, flush=True)

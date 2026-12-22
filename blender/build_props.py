"""Build the weapon models (web/public/weapons.glb, arsenal.glb) from the Sketchfab models of blender/weapons/ (see README.md
there) and the decal atlases (web/public/fx/decals*.png).

Run headless (does not touch the house scene or the Blender preferences):
    /Applications/Blender.app/Contents/MacOS/Blender -b -P blender/build_props.py

Environment switches for iteration:
    PROPS_FAST=1          256 px bakes with few samples
    PROPS_ONLY=w_ak74m    build and preview only these roots (comma list); no glb, no FX atlases
    PROPS_FX_ONLY=1       write the decal atlases only

Conventions (Blender): metres; weapon forward +Y, up +Z, right +X; origin on the bore axis vertically above the
trigger. Each root empty (WEAPONS) has the mesh children <root>_body and, where the weapon has them, <root>_mag, _bolt,
_bipod, _cover, _handle, _scope (extra role), all with one baked material <root>; the weapons also have the empties
muzzle, sight, eye, grip_r, grip_l, mount_* and (SVD) lens, sight_iron, eye_iron (extras: role; fwd, palm in the
weapon frame; r).

Outputs:
    blender/tex/props/<root>_color.jpg, <root>_orm.png (R AO, G roughness, B metallic), <root>_normal.png
    data/glb/weapons.glb, arsenal.glb (tools/pack_glb.sh: web/public/)
    web/public/fx/decals.png, decals_n.png (4 x 4 tiles of 256 px) (particles.png: blender/build_fx.py);
        tile index = row * 4 + col, row 0 at the top of the image
    blender/previews/weapons_<root>.png (side view above, 3/4 view below)
"""
import bpy, json, math, os, re, struct, time
import numpy as np
from mathutils import Vector, Matrix

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_K = os.path.join(ROOT, 'blender', 'build_k16.py')
K = {'__file__': _K, '__name__': 'k16mod'}
exec(open(_K).read(), K)                      # numpy helpers only (AGENTS.md 5.3)
fbm, height_to_normal = K['fbm'], K['height_to_normal']

TEX = os.path.join(ROOT, 'blender', 'tex', 'props')
PREV = os.path.join(ROOT, 'blender', 'previews')
PUB = os.path.join(ROOT, 'web', 'public')
RAW = os.path.join(ROOT, 'data', 'glb')      # raw GLBs (not in git); tools/pack_glb.sh writes the game GLBs
FXD = os.path.join(PUB, 'fx')
for d in (TEX, PREV, FXD):
    os.makedirs(d, exist_ok=True)

FAST = os.environ.get('PROPS_FAST') == '1'
ONLY = set(filter(None, os.environ.get('PROPS_ONLY', '').split(',')))
FX_ONLY = os.environ.get('PROPS_FX_ONLY') == '1'

# ----------------------------------------------------------------------------- scene


def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.node_groups,
                 bpy.data.cameras, bpy.data.lights, bpy.data.worlds):
        for d in list(coll):
            coll.remove(d)


def link(ob):
    bpy.context.scene.collection.objects.link(ob)
    return ob


# ----------------------------------------------------------------------------- materials (bake sources)

M = {}      # source material name -> its bake nodes (adopt_material)


def set_pass(p, img):
    for d in M.values():
        nt = d['mat'].node_tree
        for l in list(d['out'].inputs['Surface'].links) + list(d['emit'].inputs['Color'].links):
            nt.links.remove(l)
        if p in ('col', 'rough', 'metal'):
            nt.links.new(d[p], d['emit'].inputs['Color'])
            nt.links.new(d['emit'].outputs[0], d['out'].inputs['Surface'])
        else:
            nt.links.new(d['bsdf'].outputs[0], d['out'].inputs['Surface'])
        d['tgt'].image = img
        nt.nodes.active = d['tgt']


# root, raw GLB, bake sizes (px) of the colour, the normal and the AO/roughness/metal map: blender/weapons/<root>.py
# gives each root (prepare)
WEAPONS = [
    ('w_pm', 'weapons.glb', 1024, 1024, 512), ('w_ak74m', 'weapons.glb', 2048, 2048, 1024),
    ('w_svd', 'weapons.glb', 2048, 2048, 1024), ('w_rpg7', 'weapons.glb', 2048, 2048, 1024),
    ('pg7v', 'weapons.glb', 1024, 1024, 512),
    ('w_tt', 'arsenal.glb', 1024, 512, 512), ('w_deagle', 'arsenal.glb', 1024, 512, 512),
    ('w_val', 'arsenal.glb', 2048, 512, 1024), ('w_m16', 'arsenal.glb', 2048, 512, 1024),
    ('w_aks74u', 'arsenal.glb', 2048, 512, 1024), ('w_mp5', 'arsenal.glb', 2048, 512, 1024),
    ('w_rpk74m', 'arsenal.glb', 2048, 512, 1024), ('w_pkp', 'arsenal.glb', 2048, 512, 1024),
    ('w_m249', 'arsenal.glb', 2048, 512, 1024),
]


# ----------------------------------------------------------------------------- assembly, bake, export material

def select_only(obs, active):
    bpy.ops.object.select_all(action='DESELECT')
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active


def bbox(obs):
    lo, hi = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for ob in obs:
        for v in ob.data.vertices:
            c = ob.matrix_world @ v.co
            lo = Vector(map(min, lo, c))
            hi = Vector(map(max, hi, c))
    return lo, hi


def pixels(img):
    w, h = img.size
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    return a.reshape(h, w, 4)


def write_png(path, arr, noncolor=True):
    """arr: (h, w, 3|4) floats, row 0 = BOTTOM (Blender order). Writes 8-bit PNG (RGBA if 4 channels)."""
    h, w, c = arr.shape
    if c == 3:
        arr = np.concatenate([arr, np.ones((h, w, 1), np.float32)], 2)
    img = bpy.data.images.new('_w', w, h, alpha=(c == 4))
    if noncolor:
        img.colorspace_settings.name = 'Non-Color'
    img.pixels.foreach_set(np.clip(arr, 0, 1).astype(np.float32).ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)


def cycles_device():
    """Metal or OptiX GPU when present (session only: a background run does not save the preferences)."""
    for kind in ('METAL', 'OPTIX'):
        try:
            p = bpy.context.preferences.addons['cycles'].preferences
            p.compute_device_type = kind
            p.get_devices()
            for d in p.devices:
                d.use = d.type == kind
            if any(d.use for d in p.devices):
                return 'GPU'
        except (KeyError, TypeError, AttributeError):
            pass
    return 'CPU'


def bake(obs, root, res):
    """Bakes the source materials of `obs` (one object or a list that shares one UV atlas) into one texture set;
    `res` = the sizes (px) of the colour, the normal and the AO/roughness/metal map."""
    obs = obs if isinstance(obs, list) else [obs]
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = cycles_device()
    sc.render.bake.margin = max(4, res[0] // 256)
    sc.render.bake.margin_type = 'EXTEND'
    sc.render.bake.use_clear = True
    sc.render.bake.target = 'IMAGE_TEXTURES'
    sc.world.light_settings.distance = 0.08
    for o in sc.objects:
        o.hide_render = o not in obs
    select_only(obs, obs[0])
    spp = dict(col=64, rough=32, metal=16, normal=32, ao=128)
    if FAST:
        spp = {k: 8 for k in spp}
    imgs = {}
    for p in ('col', 'rough', 'metal', 'normal', 'ao'):
        t = time.time()
        size = res[0] if p == 'col' else res[1] if p == 'normal' else res[2]
        img = bpy.data.images.new(f'{root}_{p}', size, size, alpha=False)
        if p != 'col':
            img.colorspace_settings.name = 'Non-Color'
        set_pass(p, img)
        sc.cycles.samples = spp[p]
        if p in ('col', 'rough', 'metal'):
            bpy.ops.object.bake(type='EMIT')
        elif p == 'normal':
            bpy.ops.object.bake(type='NORMAL', normal_space='TANGENT')
        else:
            bpy.ops.object.bake(type='AO')
        imgs[p] = img
        print(f'  bake {root} {p} {size}px {spp[p]} spp {time.time() - t:.1f}s', flush=True)
    set_pass('normal', None)
    for o in sc.objects:
        o.hide_render = False
    return save_maps(imgs, root)


def save_maps(imgs, root):
    """Writes the baked images {col, rough, metal, normal, ao} as the 3 maps of `root` and removes them; returns the paths."""
    paths = dict(col=os.path.join(TEX, f'{root}_color.jpg'), orm=os.path.join(TEX, f'{root}_orm.png'),
                 nrm=os.path.join(TEX, f'{root}_normal.png'))
    c = imgs['col']
    c.filepath_raw = paths['col']
    c.file_format = 'JPEG'
    c.save(quality=90)
    ao = pixels(imgs['ao'])[..., 0]
    for _ in range(2):       # light denoise of the 128-sample AO (3 x 3 box)
        ao = sum(np.roll(np.roll(ao, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9
    orm = np.dstack([ao, pixels(imgs['rough'])[..., 0], pixels(imgs['metal'])[..., 0]])
    write_png(paths['orm'], orm)
    write_png(paths['nrm'], pixels(imgs['normal'])[..., :3])
    for img in imgs.values():
        bpy.data.images.remove(img)
    return paths


def gltf_output_group():
    """The glTF settings group of the add-on (all its sockets: a later glTF import reuses the group by name)."""
    from io_scene_gltf2.blender.com.material_helpers import create_settings_group, get_gltf_node_name
    name = get_gltf_node_name()
    return bpy.data.node_groups.get(name) or create_settings_group(name)


def export_material(root, paths):
    m = bpy.data.materials.new(root)
    m.use_nodes = True
    nt = m.node_tree
    N = nt.nodes
    bsdf = next(n for n in N if n.type == 'BSDF_PRINCIPLED')

    def tex(path, noncolor, y):
        n = N.new('ShaderNodeTexImage')
        n.image = bpy.data.images.load(path)
        if noncolor:
            n.image.colorspace_settings.name = 'Non-Color'
        n.location = (-700, y)
        return n

    col = tex(paths['col'], False, 300)
    nt.links.new(col.outputs['Color'], bsdf.inputs['Base Color'])
    orm = tex(paths['orm'], True, 0)
    sep = N.new('ShaderNodeSeparateColor')
    nt.links.new(orm.outputs['Color'], sep.inputs['Color'])
    nt.links.new(sep.outputs['Green'], bsdf.inputs['Roughness'])
    nt.links.new(sep.outputs['Blue'], bsdf.inputs['Metallic'])
    g = N.new('ShaderNodeGroup')
    g.node_tree = gltf_output_group()
    nt.links.new(sep.outputs['Red'], g.inputs['Occlusion'])
    nrm = tex(paths['nrm'], True, -300)
    nm = N.new('ShaderNodeNormalMap')
    nt.links.new(nrm.outputs['Color'], nm.inputs['Color'])
    nt.links.new(nm.outputs['Normal'], bsdf.inputs['Normal'])
    return m


def add_empties(rob, info):
    """The empties of a weapon root: muzzle, grip_r, grip_l (extras role, fwd, palm), sight (a point on the line of the
    sights, ahead of the eye), eye (the eye on that line), sight_iron and eye_iron (the irons of a weapon with a scope
    of its own), lens (the eye lens of a scope; extra r = its radius) and mount_<sight|muzzle|under|side> (the module
    models of attachments.glb). Positions in metres, weapon frame."""
    def empty(name, pos):
        e = link(bpy.data.objects.new(name, None))
        e.location = Vector(pos)
        e['role'] = name
        e.empty_display_size = 0.02
        e.parent = rob
        return e
    for key in ('muzzle', 'sight', 'eye', 'sight_iron', 'eye_iron'):
        if key in info:
            empty(key, info[key])
    if 'lens' in info:
        empty('lens', info['lens']['pos'])['r'] = round(info['lens']['r'], 5)
    for name, pos in info.get('mounts', {}).items():
        empty(f'mount_{name}', pos)
    for gname, (pos, fwd, palm) in info.get('grips', {}).items():
        e = empty(gname, (0, 0, 0))
        y = Vector(fwd).normalized()
        z = Vector(palm)
        z = (z - y * z.dot(y)).normalized()
        x = y.cross(z)
        e.matrix_world = Matrix.Translation(Vector(pos)) @ Matrix((x, y, z)).transposed().to_4x4()
        e['fwd'] = [round(c, 4) for c in fwd]
        e['palm'] = [round(c, 4) for c in palm]


# ----------------------------------------------------------------------------- imported weapons (blender/weapons/)

WDIR = os.path.join(ROOT, 'blender', 'weapons')


def load_prepare(root):
    """`prepare` of blender/weapons/<root>.py."""
    p = os.path.join(WDIR, f'{root}.py')
    g = {'__file__': p, '__name__': 'k16weapon_' + root}
    exec(compile(open(p).read(), p, 'exec'), g)
    return g['prepare']


def adopt_material(m):
    """Registers an imported material (Principled BSDF) for the bake passes of `set_pass`."""
    if m.name in M:
        return
    nt = m.node_tree
    N = nt.nodes
    bsdf = next(n for n in N if n.type == 'BSDF_PRINCIPLED')
    out = next((n for n in N if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None) or N.new('ShaderNodeOutputMaterial')
    # the source textures read the source UV map by name: the bake writes into the new atlas (the active UV map)
    for n in N:
        if n.type == 'TEX_IMAGE' and not n.inputs['Vector'].links:
            uv = N.new('ShaderNodeUVMap')
            uv.uv_map = 'UVMap'
            nt.links.new(uv.outputs['UV'], n.inputs['Vector'])

    def source(name):
        inp = bsdf.inputs[name]
        if inp.links:
            return inp.links[0].from_socket
        if name == 'Base Color':
            n = N.new('ShaderNodeRGB')
            n.outputs[0].default_value = inp.default_value
        else:
            n = N.new('ShaderNodeValue')
            n.outputs[0].default_value = inp.default_value
        return n.outputs[0]

    M[m.name] = dict(mat=m, col=source('Base Color'), rough=source('Roughness'), metal=source('Metallic'), bsdf=bsdf,
                     emit=N.new('ShaderNodeEmission'), out=out, tgt=N.new('ShaderNodeTexImage'))


def make_imported(root, prepare, res):
    """A weapon from blender/weapons/<root>.py (see README.md there): the parts body, mag and bolt get one new UV atlas
    and one baked material; each part keeps its vertices in the weapon frame (identity transform under the root)."""
    t0 = time.time()
    info = prepare()
    parts = []
    for gname, obs in info['parts'].items():
        obs = [o for o in obs if o.type == 'MESH']
        if not obs:
            continue
        for o in obs:
            o.parent = None if o.parent is None else o.parent
        select_only(obs, obs[0])
        bpy.ops.object.make_single_user(object=True, obdata=True)
        bpy.ops.object.convert(target='MESH')
        for o in obs:
            mw = o.matrix_world.copy()
            o.parent = None
            o.matrix_world = mw
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        for o in obs:
            uvs = o.data.uv_layers
            if not len(uvs):
                uvs.new(name='UVMap')
            first = uvs[0]
            for u in list(uvs)[1:]:
                uvs.remove(u)
            first.name = 'UVMap'
            for m in o.data.materials:
                if m is not None:
                    adopt_material(m)
        bpy.ops.object.join()
        ob = bpy.context.view_layer.objects.active
        ob.name = ob.data.name = f'{root}_{gname}'
        ob['role'] = gname
        for k, v in info.get('extras', {}).get(gname, {}).items():
            ob[k] = v
        parts.append(ob)
    # one atlas for all parts: a new UV map (active for the bake), the source map stays the render map
    for ob in parts:
        bake_uv = ob.data.uv_layers.new(name='bake')
        ob.data.uv_layers.active = bake_uv
        ob.data.uv_layers['UVMap'].active_render = True
    select_only(parts, parts[0])
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.003)
    bpy.ops.object.mode_set(mode='OBJECT')
    # one joined copy of all parts: with several objects Blender writes the bake margin of each one over the UV islands
    # of the others
    copies = []
    for ob in parts:
        c = link(ob.copy())
        c.data = ob.data.copy()
        copies.append(c)
    select_only(copies, copies[0])
    if len(copies) > 1:
        bpy.ops.object.join()
    whole = bpy.context.view_layer.objects.active
    paths = bake(whole, root, (512, 512, 256) if FAST else res)
    bpy.data.meshes.remove(whole.data, do_unlink=True)
    mat = export_material(root, paths)
    rob = link(bpy.data.objects.new(root, None))
    rob.empty_display_size = 0.05
    if 'rail' in info:
        rob['rail'] = info['rail']
    tris = 0
    for ob in parts:
        uvs = ob.data.uv_layers
        uvs.remove(uvs['UVMap'])
        uvs['bake'].name = 'UVMap'
        uvs[0].active_render = True
        ob.data.materials.clear()
        ob.data.materials.append(mat)
        for p in ob.data.polygons:
            p.material_index = 0
        ob.parent = rob
        tris += sum(len(p.vertices) - 2 for p in ob.data.polygons)
    add_empties(rob, info)
    body = next(o for o in parts if o['role'] == 'body')
    return dict(root=rob, body=body, parts=parts, tris=tris, checks=info.get('checks', []), info=info,
                time=time.time() - t0)


# ----------------------------------------------------------------------------- previews

def setup_preview_world():
    sc = bpy.context.scene
    w = sc.world
    w.use_nodes = True
    nt = w.node_tree
    N = nt.nodes
    N.clear()
    out = N.new('ShaderNodeOutputWorld')
    bg = N.new('ShaderNodeBackground')
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    nt.links.new(tc.outputs['Generated'], sep.inputs[0])
    rp = N.new('ShaderNodeValToRGB')
    rp.color_ramp.elements[0].position = 0.35
    rp.color_ramp.elements[0].color = (0.03, 0.03, 0.032, 1)
    rp.color_ramp.elements[1].position = 0.8
    rp.color_ramp.elements[1].color = (0.75, 0.78, 0.82, 1)
    mr = N.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = -1
    nt.links.new(sep.outputs['Z'], mr.inputs['Value'])
    nt.links.new(mr.outputs[0], rp.inputs['Fac'])
    nt.links.new(rp.outputs['Color'], bg.inputs['Color'])
    bg.inputs['Strength'].default_value = 0.4
    nt.links.new(bg.outputs[0], out.inputs['Surface'])


def render_previews(res):
    sc = bpy.context.scene
    try:
        sc.render.engine = 'BLENDER_EEVEE'
    except TypeError:
        sc.render.engine = 'BLENDER_EEVEE_NEXT'
    sc.eevee.taa_render_samples = 32
    sc.render.resolution_x, sc.render.resolution_y = 1600, 450
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'PNG'
    sc.render.film_transparent = False
    setup_preview_world()
    cam = link(bpy.data.objects.new('cam', bpy.data.cameras.new('cam')))
    sc.camera = cam
    lights = []
    for nm, loc, pw, sz in (('key', (1.2, -1.0, 1.6), 400, 1.2), ('fill', (-1.4, 0.6, 0.6), 120, 2.0),
                            ('rim', (0.3, 1.8, 1.2), 250, 0.8), ('under', (0.8, 0, -1.2), 50, 2.0)):
        ld = bpy.data.lights.new(nm, 'AREA')
        ld.energy = pw
        ld.size = sz
        lo = link(bpy.data.objects.new(nm, ld))
        lights.append((lo, Vector(loc)))
    for r in res:
        rob = r['root']
        for o in sc.objects:
            if o.type == 'MESH':
                o.hide_render = o not in r['parts']
        lo, hi = bbox(r['parts'])
        c = (lo + hi) / 2
        L = max(hi.y - lo.y, 0.2)
        for lo_, rel in lights:
            lo_.location = c + rel * max(L, 0.4)
            lo_.rotation_euler = (c - lo_.location).to_track_quat('-Z', 'Y').to_euler()
            lo_.data.energy = {'key': 180, 'fill': 45, 'rim': 120, 'under': 15}[lo_.name] * max(L, 0.4) ** 2
        shots = []
        for view in ('side', 'q34'):
            if view == 'side':
                cam.data.type = 'ORTHO'
                cam.data.ortho_scale = max(L * 1.08, (hi.z - lo.z) * 1.08 * 1600 / 450)
                cam.location = c + Vector((2.0, 0, 0))
                cam.rotation_euler = Vector((-1, 0, 0)).to_track_quat('-Z', 'Y').to_euler()
            else:
                cam.data.type = 'PERSP'
                cam.data.lens = 50
                cam.data.sensor_fit = 'HORIZONTAL'
                d = Vector((0.8, 0.4, 0.45)).normalized()
                dist = max(L * 1.15, (hi.z - lo.z) * 1.5 * 1600 / 450) / (36 / 50)
                cam.location = c + d * dist
                cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
            cam.data.clip_start = 0.01
            cam.data.clip_end = 20
            path = os.path.join(PREV, f'_tmp_{view}.png')
            sc.render.filepath = path
            bpy.ops.render.render(write_still=True)
            img = bpy.data.images.load(path)
            shots.append(pixels(img).copy())
            bpy.data.images.remove(img)
            os.remove(path)
        # rows are bottom-up: the 3/4 view first gives it the lower half
        out = np.concatenate([shots[1], shots[0]], 0)
        p = os.path.join(PREV, f'weapons_{rob.name}.png')
        write_png(p, out[..., :3], noncolor=True)
        print('  preview', p, flush=True)
    for o in sc.objects:
        o.hide_render = False
    for lo_, _ in lights:
        bpy.data.objects.remove(lo_, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)


# ----------------------------------------------------------------------------- glTF export

def export_glb(results, name):
    os.makedirs(RAW, exist_ok=True)
    path = os.path.join(RAW, name)
    obs = []
    for r in results:
        obs += [r['root']] + list(r['root'].children)
    select_only(obs, obs[0])
    op = bpy.ops.export_scene.gltf
    valid = set(op.get_rna_type().properties.keys())
    kw = dict(filepath=path, export_format='GLB', use_selection=True, export_extras=True, export_yup=True,
              export_apply=True, export_tangents=False, export_animations=False,
              export_image_format='AUTO',
              export_cameras=False, export_lights=False, export_texcoords=True, export_normals=True,
              export_materials='EXPORT', export_morph=False, export_skins=False)
    op(**{k: v for k, v in kw.items() if k in valid})
    # Blender object names must be unique (muzzle.001 ...): give every empty its plain role name in the glTF
    data = open(path, 'rb').read()
    jlen = struct.unpack_from('<I', data, 12)[0]
    js = json.loads(data[20:20 + jlen])
    for n in js.get('nodes', []):
        n['name'] = re.sub(r'\.\d{3}$', '', n.get('name', ''))
    jb = json.dumps(js, separators=(',', ':')).encode()
    jb += b' ' * (-len(jb) % 4)
    rest = data[20 + jlen:]
    out = struct.pack('<4sII', b'glTF', 2, 12 + 8 + len(jb) + len(rest)) + struct.pack('<I4s', len(jb), b'JSON') + jb + rest
    open(path, 'wb').write(out)
    return path


# ----------------------------------------------------------------------------- FX atlases (numpy)

def rgbh(h):
    return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)


def sstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def seed(s):
    K['RNG'] = np.random.default_rng(s)
    return K['RNG']


def grid(n):
    c = (np.arange(n) + 0.5) / n * 2 - 1
    v, u = np.meshgrid(-c, c, indexing='ij')   # row 0 = top: v = +1 at the top
    return u, v


def seg_dist(u, v, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = np.clip(((u - ax) * dx + (v - ay) * dy) / max(dx * dx + dy * dy, 1e-9), 0, 1)
    return np.hypot(u - ax - t * dx, v - ay - t * dy)


def cracks(u, v, rng, n, r0, r1, width, jag=0.25):
    """Radial jagged crack lines; returns intensity 0..1."""
    out = np.zeros_like(u)
    for _ in range(n):
        a = rng.uniform(0, 2 * np.pi)
        L = rng.uniform(r1 * 0.5, r1)
        r = r0
        p = (r * np.cos(a), r * np.sin(a))
        w = width
        while r < L:
            r += rng.uniform(0.04, 0.09)
            a += rng.normal(0, jag * 0.3)
            q = (r * np.cos(a), r * np.sin(a))
            out = np.maximum(out, 1 - sstep(w * 0.4, w, seg_dist(u, v, p, q)))
            p = q
            w *= 0.93
            if rng.random() < 0.15 and r < L * 0.8:     # branch
                b = a + rng.choice([-1, 1]) * rng.uniform(0.3, 0.7)
                q2 = ((r + 0.12) * np.cos(b), (r + 0.12) * np.sin(b))
                out = np.maximum(out, 0.8 * (1 - sstep(w * 0.3, w * 0.8, seg_dist(u, v, p, q2))))
    return out


def tile_crater(s, core, rim, chip_r=0.55, hole_r=0.12, irr=0.35, ncr=6, crl=0.85, aniso=1.0, soft=False, dust=None):
    rng = seed(s)
    u, v = grid(256)
    uu = u / aniso
    r = np.hypot(uu, v)
    n1, n2, n3 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 8, 4, seed=f'decal_{s}:1'), fbm(256, 256, 16, 3, seed=f'decal_{s}:2')
    edge = chip_r * (1 + irr * (n1 - 0.5) * 2)
    chip = 1 - sstep(edge - 0.02, edge + (0.12 if soft else 0.01), r)
    hedge = hole_r * (1 + 0.6 * (n2 - 0.5))
    hole = 1 - sstep(hedge * 0.75, hedge * 1.15, r)
    depth = np.clip(1 - r / np.maximum(edge, 1e-3), 0, 1)
    terr = np.floor((depth + 0.25 * n3) * 4) / 4                 # stepped chipped layers
    h = -chip * (0.35 * depth ** 0.7 + 0.12 * terr) - hole * 0.6 + 0.06 * np.exp(-((r - edge) / 0.03) ** 2)
    h += chip * 0.06 * (n3 - 0.5)
    cr = cracks(u, v, rng, ncr, hole_r * 0.8, crl, 0.009) * 0.7 if ncr else np.zeros_like(u)
    shade = np.clip(1 - 0.35 * depth - 0.25 * terr + 0.15 * (n3 - 0.5), 0.3, 1.1)
    col = rim[None, None, :] * shade[..., None]
    col = col * (1 - hole[..., None]) + core[None, None, :] * hole[..., None] * (0.8 + 0.3 * n2[..., None])
    col = col * (1 - 0.7 * cr[..., None])
    a = np.maximum(np.maximum(chip, hole), cr * 0.9)
    if dust is not None:                                          # faint powder/dirt halo
        halo = (1 - sstep(edge * 0.9, edge * 1.9, r)) * (0.5 + 0.5 * n2) * 0.35
        col = col * (1 - (halo * (1 - a))[..., None]) + dust * (halo * (1 - a))[..., None]
        a = np.maximum(a, halo)
    h -= cr * 0.08
    return col, a, h


def tile_wood(s, core, light, hole_r=0.11):
    rng = seed(s)
    u, v = grid(256)
    n1, n2 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 8, 4, aniso=(4, 1), seed=f'decal_{s}:1')
    r = np.hypot(u, v)
    ang = np.arctan2(v, u)
    # splintered area: long along the grain (u), short across it
    reach = 0.2 + 0.55 * np.abs(np.cos(ang)) ** 6 + 0.12 * (n1 - 0.5)
    spl = np.zeros_like(u)
    for _ in range(14):
        sgn = rng.choice([-1, 1])
        a = rng.normal(0, 0.22) + (0 if sgn > 0 else np.pi)
        L = rng.uniform(0.3, 0.85)
        w = rng.uniform(0.015, 0.04)
        p0 = (hole_r * np.cos(a), hole_r * np.sin(a))
        p1 = (L * np.cos(a), L * np.sin(a))
        d = seg_dist(u, v, p0, p1)
        t = np.clip(r / L, 0, 1)
        spl = np.maximum(spl, (1 - sstep(w * (1 - t) * 0.5, w * (1 - t) + 1e-3, d)))
    chip = 1 - sstep(reach * 0.75, reach, r)
    hole = 1 - sstep(hole_r * (0.8 + 0.4 * (n1 - 0.5)), hole_r * 1.2, r)
    a = np.clip(np.maximum(np.maximum(chip * 0.95, spl), hole), 0, 1)
    grain = 0.75 + 0.35 * n2
    col = light[None, None, :] * grain[..., None]
    col = col * (1 - 0.3 * (chip * (1 - spl))[..., None])
    col = col * (1 - hole[..., None]) + core[None, None, :] * hole[..., None]
    h = 0.25 * spl - 0.3 * chip * (1 - r / 0.8) - 0.7 * hole + 0.05 * n2
    return col, a, h


def tile_metal(s):
    seed(s)
    u, v = grid(256)
    n1 = fbm(256, 256, 6, 4, seed=f'decal_{s}:0')
    r = np.hypot(u, v) * (1 + 0.15 * (n1 - 0.5))
    dent = np.exp(-(r / 0.2) ** 2)
    ring = np.exp(-((r - 0.23) / 0.06) ** 2)
    scuff = 1 - sstep(0.3, 0.5, r)
    col = rgbh('#9a9ea2')[None, None, :] * (0.75 + 0.5 * ring[..., None]) * (1 - 0.45 * dent[..., None])
    col = col + rgbh('#4a4a48')[None, None, :] * 0.3 * dent[..., None]
    a = np.clip(np.maximum(ring * 1.1, dent) * 0.95 + 0.4 * scuff * n1, 0, 1)
    h = -0.6 * dent + 0.15 * ring
    return col, a, h


def tile_blood(s, kind):
    rng = seed(s)
    u, v = grid(256)
    n1, n2 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 12, 3, seed=f'decal_{s}:1')
    c0, c1 = rgbh('#5a0a0a'), rgbh('#2a0303')
    m = np.zeros_like(u)
    if kind == 'splat':
        r = np.hypot(u, v)
        m = 1 - sstep(0.32 + 0.22 * (n1 - 0.5) * 2 - 0.01, 0.34 + 0.22 * (n1 - 0.5) * 2, r)
        for _ in range(26):
            a = rng.uniform(0, 2 * np.pi)
            d = rng.uniform(0.38, 0.88)
            rr = rng.uniform(0.012, 0.045) * (1.1 - d * 0.6)
            cx, cy = d * np.cos(a), d * np.sin(a)
            m = np.maximum(m, 1 - sstep(rr * 0.85, rr, np.hypot(u - cx, v - cy)))
            t0 = (cx - 0.12 * np.cos(a), cy - 0.12 * np.sin(a))           # streak toward the centre
            m = np.maximum(m, 1 - sstep(rr * 0.25, rr * 0.5, seg_dist(u, v, t0, (cx, cy))))
    elif kind == 'spray':
        for _ in range(60):
            a = rng.normal(0, 0.28)
            d = rng.uniform(-0.75, 0.85)
            cx, cy = d, d * np.tan(a) * 0.7 + rng.normal(0, 0.05)
            rr = rng.uniform(0.01, 0.05) * (1.15 - 0.5 * abs(d))
            el = 1 + 2.5 * rng.random()
            m = np.maximum(m, 1 - sstep(rr * 0.85, rr, np.hypot((u - cx) / el, v - cy)))
        m = np.maximum(m, (1 - sstep(0.2, 0.32, np.hypot((u + 0.55) / 1.3, v))) * (n1 > 0.42))
    else:   # drops
        for _ in range(6):
            cx, cy = rng.uniform(-0.55, 0.55, 2)
            rr = rng.uniform(0.06, 0.16)
            ang = np.arctan2(v - cy, u - cx)
            crown = rr * (1 + 0.18 * np.maximum(0, np.sin(ang * rng.integers(7, 12) + rng.uniform(0, 6))) ** 3)
            d = np.hypot(u - cx, v - cy)
            m = np.maximum(m, 1 - sstep(crown * 0.92, crown, d))
            for _ in range(5):
                b = rng.uniform(0, 2 * np.pi)
                q = (cx + rr * 1.6 * np.cos(b), cy + rr * 1.6 * np.sin(b))
                m = np.maximum(m, 1 - sstep(0.006, 0.012, np.hypot(u - q[0], v - q[1])))
    from_edge = np.clip(m * 2.2 - 0.1, 0, 1)
    t = np.clip(0.55 + 0.6 * (n2 - 0.5) - 0.4 * from_edge, 0, 1)        # darker (dried) at the edges
    col = c0[None, None, :] * (1 - t[..., None]) + c1[None, None, :] * t[..., None]
    a = m * 0.94
    h = 0.15 * m + 0.05 * n2 * m
    return col, a, h


def tile_scorch(s):
    seed(s)
    u, v = grid(256)
    n1 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0')
    r = np.hypot(u, v)
    ang = np.arctan2(v, u)
    n2 = fbm(256, 256, 8, 4, seed=f'decal_{s}:1')
    streak = 0.5 + 0.5 * np.sin(ang * 17 + 9 * n1) * np.sin(ang * 7 + 5 * n2)
    a = np.clip((1 - sstep(0.1, 0.95, r + 0.35 * (n1 - 0.5))) * (0.8 + 0.2 * streak) * (0.8 + 0.4 * n2), 0, 1) * 0.95
    col = rgbh('#141210')[None, None, :] * (0.8 + 0.5 * n1[..., None])
    return col, a, 0.03 * n1


def tile_wound_cloth(s):
    rng = seed(s)
    u, v = grid(256)
    n1, n2 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 24, 3, seed=f'decal_{s}:1')
    r = np.hypot(u, v)
    ang = np.arctan2(v, u)
    fray = 0.12 * (1 + 0.35 * np.sin(ang * 13 + 4 * n1) + 0.3 * (n2 - 0.5))
    hole = 1 - sstep(fray * 0.85, fray, r)
    fib = np.zeros_like(u)
    for _ in range(40):
        a = rng.uniform(0, 2 * np.pi)
        p0 = (0.1 * np.cos(a), 0.1 * np.sin(a))
        L = rng.uniform(0.13, 0.22)
        b = a + rng.normal(0, 0.3)
        fib = np.maximum(fib, 1 - sstep(0.003, 0.008, seg_dist(u, v, p0, (L * np.cos(b), L * np.sin(b)))))
    soak_r = 0.68 * (1 + 0.25 * (n1 - 0.5) * 2)
    soak = (1 - sstep(soak_r * 0.6, soak_r, r))
    col = rgbh('#4a0808')[None, None, :] * (0.7 + 0.5 * n2[..., None]) * (1 - 0.3 * sstep(0.3, 0.8, r)[..., None])
    col = col * (1 - hole[..., None]) + rgbh('#120202')[None, None, :] * hole[..., None]
    col = col * (1 - 0.4 * fib[..., None])
    a = np.clip(np.maximum(soak * 0.85, np.maximum(hole, fib * 0.9)), 0, 1)
    h = -0.6 * hole + 0.1 * fib - 0.05 * soak
    return col, a, h


def tile_wound_skin(s):
    seed(s)
    u, v = grid(256)
    n1, n2 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 16, 3, seed=f'decal_{s}:1')
    r = np.hypot(u, v) * (1 + 0.2 * (n1 - 0.5))
    hole = 1 - sstep(0.07, 0.1, r)
    raw = 1 - sstep(0.14, 0.2, r)
    bruise = 1 - sstep(0.25, 0.8, r)
    col = rgbh('#5a2030')[None, None, :] * (0.8 + 0.4 * n2[..., None])
    col = col * (1 - raw[..., None]) + rgbh('#7a1010')[None, None, :] * raw[..., None]
    col = col * (1 - hole[..., None]) + rgbh('#2a0202')[None, None, :] * hole[..., None]
    a = np.clip(np.maximum(bruise * 0.55, np.maximum(raw * 0.95, hole)), 0, 1)
    h = -0.7 * hole + 0.1 * (raw - hole)
    return col, a, h


def tile_scuff(s):
    rng = seed(s)
    u, v = grid(256)
    n1, n2 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 20, 3, seed=f'decal_{s}:1')
    r = np.hypot(u, v)
    area = 1 - sstep(0.3 + 0.2 * (n1 - 0.5), 0.6 + 0.2 * (n1 - 0.5), r)
    tear = 1 - sstep(0.06 + 0.04 * n2, 0.1 + 0.04 * n2, r)
    fib = np.zeros_like(u)
    for _ in range(50):
        a = rng.uniform(0, 2 * np.pi)
        d = rng.uniform(0.05, 0.4)
        p0 = (d * np.cos(a), d * np.sin(a))
        b = rng.uniform(0, 2 * np.pi)
        L = rng.uniform(0.04, 0.12)
        fib = np.maximum(fib, 1 - sstep(0.003, 0.007, seg_dist(u, v, p0, (p0[0] + L * np.cos(b), p0[1] + L * np.sin(b)))))
    col = rgbh('#7a7c68')[None, None, :] * (0.85 + 0.3 * n2[..., None])
    col = col * (1 - tear[..., None]) + rgbh('#2a2c22')[None, None, :] * tear[..., None]
    col = col * (1 - fib[..., None]) + rgbh('#9a9c86')[None, None, :] * fib[..., None]
    a = np.clip(np.maximum(area * 0.7, np.maximum(tear, fib * 0.9)), 0, 1)
    h = -0.3 * tear + 0.15 * fib + 0.05 * n2 * area
    return col, a, h


def make_decals():
    pl_core, pl_rim, pl_dust = rgbh('#3a3836'), rgbh('#d8d4cc'), rgbh('#8a857c')
    tiles = [
        tile_crater(101, pl_core, pl_rim, 0.55, 0.12, 0.35, 6, 0.85, dust=pl_dust),
        tile_crater(102, pl_core, pl_rim, 0.62, 0.13, 0.5, 8, 0.9, aniso=1.25, dust=pl_dust),
        tile_crater(103, rgbh('#1e1c1a'), rgbh('#5a544c'), 0.32, 0.16, 0.25, 0, 0, soft=True),
        tile_crater(104, rgbh('#7a3a26'), rgbh('#c06a4a'), 0.7, 0.14, 0.45, 4, 0.8, dust=rgbh('#8a4a36')),
        tile_wood(105, rgbh('#2a1a10'), rgbh('#a07850')),
        tile_wood(106, rgbh('#2a1a10'), rgbh('#a07850'), 0.09),
        tile_metal(107),
        tile_crater(108, rgbh('#4a4844'), rgbh('#c8c0b0'), 0.3, 0.1, 0.3, 11, 0.98),
        tile_crater(109, rgbh('#2a2a28'), rgbh('#6a6a66'), 0.5, 0.15, 0.45, 0, 0, soft=True, dust=rgbh('#3a3a38')),
        tile_blood(110, 'splat'),
        tile_blood(111, 'spray'),
        tile_blood(112, 'drops'),
        tile_scorch(113),
        tile_wound_cloth(114),
        tile_wound_skin(115),
        tile_scuff(116),
    ]
    # ceramic chip (tile 7): white glaze rim around the chipped biscuit, long star cracks
    col, a, h = tiles[7]
    tiles[7] = (col, a, h)
    T = 256
    C = np.zeros((4 * T, 4 * T, 4), np.float32)
    H = np.zeros((4 * T, 4 * T), np.float32)
    for i, (col, a, h) in enumerate(tiles):
        rr, cc = divmod(i, 4)
        # fade every tile to 0 at its border (no bleeding between tiles)
        u, v = grid(T)
        fade = 1 - sstep(0.9, 0.99, np.maximum(np.abs(u), np.abs(v)))
        C[rr * T:(rr + 1) * T, cc * T:(cc + 1) * T, :3] = np.clip(col, 0, 1)
        C[rr * T:(rr + 1) * T, cc * T:(cc + 1) * T, 3] = np.clip(a * fade, 0, 1)
        H[rr * T:(rr + 1) * T, cc * T:(cc + 1) * T] = h * fade
    flip = C[::-1]                       # Blender rows are bottom-up
    write_png(os.path.join(FXD, 'decals.png'), flip, noncolor=False)
    n = height_to_normal(H[::-1].astype(np.float64), 12.0)
    write_png(os.path.join(FXD, 'decals_n.png'), n.astype(np.float32))
    return C, n


# ----------------------------------------------------------------------------- main

def main():
    t0 = time.time()
    clear_scene()
    sc = bpy.context.scene
    if sc.world is None:
        sc.world = bpy.data.worlds.new('World')
    if FX_ONLY:
        make_decals()
        print(f'fx atlases written to {FXD}', flush=True)
        return
    results = []
    for root, name, *res in WEAPONS:
        if ONLY and root not in ONLY:
            continue
        r = make_imported(root, load_prepare(root), res)
        r['glb'] = name
        r['root'].hide_set(False)
        results.append(r)
        # park each finished weapon so the next one bakes alone (bake hides every other object)
        print(f'{root}: {r["tris"]} triangles ({r["time"]:.0f}s)', flush=True)
    render_previews(results)
    print('\nroot        triangles   check')
    for r in results:
        cs = '; '.join(f'{l} {m:.1f} mm vs {t:.2f} ({(m / t - 1) * 100:+.1f} %)' for l, m, t in r['checks'])
        print(f'{r["root"].name:10s} {r["tris"]:9d}   {cs}')
        g = r['info'].get('grips', {})
        for k, (pos, fwd, palm) in g.items():
            print(f'    {k}: pos {tuple(round(c, 3) for c in pos)} fwd {[round(c, 3) for c in fwd]} '
                  f'palm {[round(c, 3) for c in palm]}')
    if not ONLY:
        for name in dict.fromkeys(w[1] for w in WEAPONS):
            p = export_glb([r for r in results if r['glb'] == name], name)
            print(f'\n{p}: {os.path.getsize(p) / 1e6:.2f} MB')
        make_decals()
        for f in ('decals.png', 'decals_n.png'):
            print(f'  fx/{f}: {os.path.getsize(os.path.join(FXD, f)) / 1e3:.0f} kB')
    print(f'done in {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    main()

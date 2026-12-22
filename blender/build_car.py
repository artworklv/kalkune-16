"""Build the Moskvich-2137 (data/glb/car.glb; tools/pack_glb.sh car.glb writes web/public/car.glb) from the Sketchfab
"AZLH-2140 SL Moskvich" (zhe_kan, CC BY 4.0; blender/vehicles/sources.json, data/sketchfab/moskvich_2140sl/model.glb).

Run headless (does not touch the house scene or the Blender preferences):
    /Applications/Blender.app/Contents/MacOS/Blender -b -P blender/build_car.py

Environment switches for iteration:
    CAR_FAST=1        512 px bake with few samples
    CAR_STAGE=convert stop after the conversion: previews with the source materials, no bake, no glb

Car frame (Blender): metres; forward +Y, up +Z, right +X; origin on the ground midway between the axles. The glTF
export (+Y up) gives three.js forward -Z, up +Y, right +X. blender/vehicles/moskvich_2137.py has the rules of the
conversion from the sedan to the 2137 wagon.

glb contents (all children of the root `car`; positions in the car frame):
    body              one mesh, material k16_car_body (baked atlas: colour, ORM, normal)
    wheel_FL/FR/RL/RR node at the wheel centre with 2 child meshes tyre_<pos> and rim_<pos> (rim and hub cap),
                      material k16_car_body
    steering          origin at the hub; extra `axis` = the column axis in three.js axes, from the dash to the
                      driver (a positive turn about it turns the wheel to the left)
    door_FL/FR/RL/RR  the door skin, its inner panel, handles, trim and mirror, material k16_car_body; origin at the
                      hinge (front edge, bottom); extra `hinge` = [0, 1, 0]
    tailgate          origin on the hinge line (top); extra `hinge` = [1, 0, 0]
    glass_0..7        material k16_car_glass: 0 windshield, 1 tailgate, 2 door FL, 3 door FR, 4 door RL, 5 door RR,
                      6 quarter L, 7 quarter R
    lamp_front        headlamps and front indicators, material k16_car_lamp_front (emissive = its colour map)
    lamp_rear         the 2 vertical rear lamps, material k16_car_lamp_rear (red emissive)
                      both lamp materials have the emissive strength 0 (KHR_materials_emissive_strength)
    ray_shell         closed low-poly shell of the body (window openings open), no material
    empties (extra `role` = the name): seat_0..4, eye_0..4, lean_1, lean_2, lean_4, exit_L, exit_R, light_front,
        engine, fuel, exhaust
The source has no separate door objects: `split_doors` takes the loose parts of each door out of the body meshes.

Outputs:
    blender/vehicles/inventory_2140sl.txt (the source objects, their class and what the conversion did with them)
    blender/tex/props/car_color.jpg, car_orm.png, car_normal.png
    data/glb/car.glb
    blender/previews/car_side.png, car_front.png, car_rear.png, car_top.png, car_back.png
"""
import bpy, bmesh, json, math, os, re, struct, time
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_P = os.path.join(ROOT, 'blender', 'build_props.py')
P = {'__file__': _P, '__name__': 'props'}
exec(open(_P).read(), P)                      # helpers of the weapon build (its main does not run)
_C = os.path.join(ROOT, 'blender', 'vehicles', 'moskvich_2137.py')
C = {'__file__': _C, '__name__': 'moskvich_2137'}
exec(compile(open(_C).read(), _C, 'exec'), C)

SRC = os.path.join(ROOT, 'data', 'sketchfab', 'moskvich_2140sl', 'model.glb')
INV = os.path.join(ROOT, 'blender', 'vehicles', 'inventory_2140sl.txt')
PREV = P['PREV']
RAW = P['RAW']
FAST = os.environ.get('CAR_FAST') == '1'
STAGE = os.environ.get('CAR_STAGE', '')
P['FAST'] = FAST                              # the bake of build_props.py reads it

SOURCE_TURN = math.pi       # the source looks to -Y: turn it so that the front is +Y
TRIS_BODY = 60000           # body + doors + interior + rear_new
SHELL_TRIS = 3000
TARGET_HEIGHT = 1.52        # inside HEIGHT +- TOL (the source is 1.443 m high on its wheels)
BODY_LIFT = 0.03            # the body on its wheels (of the height correction)
SEAT_EYE = Vector((0, -0.08, 0.62))
TANK = ((-0.55, 0.35), (0.20, 0.45), (1.35, 1.85))    # vehicles.js PARTS tank box, three.js axes (x, y, z)

link = P['link']
select_only = P['select_only']
tris = C['tris']
bbox = C['bbox']
verts_np = C['verts_np']
edit = C['edit']
face_parts = C['face_parts']
faces_bbox = C['faces_bbox']


def three(v):
    """Blender car frame -> three.js car frame."""
    return (round(v[0], 4), round(v[2], 4), round(-v[1], 4))


def log(*a):
    print(*a, flush=True)


def world_verts(o):
    v = verts_np(o)
    M = np.array(o.matrix_world)
    return v @ M[:3, :3].T + M[:3, 3]


# ----------------------------------------------------------------------------- import, place (plan steps 2.2, 2.4)

def import_source():
    P['clear_scene']()
    sc = bpy.context.scene
    if sc.world is None:
        sc.world = bpy.data.worlds.new('World')
    bpy.ops.import_scene.gltf(filepath=SRC)
    obs = [o for o in bpy.data.objects if o.type == 'MESH']
    node = {}
    for o in obs:
        node[o.name] = o.parent.name if o.parent else o.name
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    for o in list(bpy.data.objects):
        if o.type != 'MESH':
            bpy.data.objects.remove(o, do_unlink=True)
    select_only(obs, obs[0])
    bpy.ops.object.make_single_user(object=True, obdata=True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    out = []
    for o in obs:
        src = o.name
        o.name = node[src]
        o['node'] = node[src]
        o['mesh_src'] = src
        uvs = o.data.uv_layers
        if not len(uvs):
            uvs.new(name='UVMap')
        for u in list(uvs)[1:]:
            uvs.remove(u)
        uvs[0].name = 'UVMap'
        o.data.transform(Matrix.Rotation(SOURCE_TURN, 4, 'Z'))
        out.append(o)
    return out


def part_boxes(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    r = [faces_bbox(p) for p in face_parts(bm)]
    bm.free()
    return r


def find_wheels(obs):
    """Tyre-like loose parts (radius 0.27..0.34, round in y-z, narrow in x, on the ground) grouped by corner:
    centre = middle of the bbox of the group."""
    groups = {}
    for o in obs:
        if len(o.data.polygons) > 20000:
            continue
        for lo, hi in part_boxes(o):
            d = hi - lo
            r = max(d.y, d.z) / 2
            if 0.27 <= r <= 0.34 and abs(d.y - d.z) < 0.03 and d.x < 0.25 and lo.z < 0.05:
                c = (lo + hi) / 2
                k = ('F' if c.y > 0 else 'R') + ('L' if c.x < 0 else 'R')
                g = groups.setdefault(k, [lo.copy(), hi.copy()])
                g[0] = Vector(map(min, g[0], lo))
                g[1] = Vector(map(max, g[1], hi))
    assert len(groups) == 4, f'wheels: {sorted(groups)}'
    return {k: ((lo + hi) / 2, (hi.y - lo.y) / 2) for k, (lo, hi) in groups.items()}


def place(obs):
    W = find_wheels(obs)
    wb = (W['FL'][0].y + W['FR'][0].y) / 2 - (W['RL'][0].y + W['RR'][0].y) / 2
    s = C['WHEELBASE'] / wb
    cx = sum(w[0].x for w in W.values()) / 4
    cy = sum(w[0].y for w in W.values()) / 4
    zmin = min(w[0].z - w[1] for w in W.values())
    M = Matrix.Translation((-s * cx, -s * cy, -s * zmin)) @ Matrix.Scale(s, 4)
    for o in obs:
        o.data.transform(M)
    W = find_wheels(obs)
    log(f'source wheelbase {wb:.4f} m -> scale {s:.4f}')
    return W, s


def split_parts(obs):
    """Objects whose loose parts lie far apart (all 4 wheels, all lamps, all panes in one mesh) become one object per
    loose part (name#n)."""
    out = []
    for o in obs:
        lo, hi = bbox(o)
        span = max((hi - lo).x, (hi - lo).y)
        boxes = part_boxes(o)
        big = max(max((h - l).x, (h - l).y) for l, h in boxes)
        if len(boxes) < 2 or len(boxes) > 40 or span < 1.0 or big > 0.7 * span:
            out.append(o)
            continue
        select_only([o], o)
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.mesh.separate(type='LOOSE')
        bpy.ops.object.mode_set(mode='OBJECT')
        parts = [x for x in bpy.context.selected_objects]
        parts.sort(key=lambda x: tuple(np.round(verts_np(x).mean(0), 3)))
        for n, x in enumerate(parts):
            x.name = f'{o["node"]}#{n}'
            x['node'] = o['node']
            out.append(x)
    return out


# ----------------------------------------------------------------------------- body corrections

def correct_body(obs, glass_doors):
    """Width and height of the body (not the wheels) to the real values: x scale, a small lift on the wheels and a
    vertical stretch of the greenhouse above the belt (the source is 2 % narrow and 5 % low)."""
    paint = obs['paint']
    lo, hi = bbox(paint)
    kx = min(1.03, max(0.97, C['WIDTH'] / (hi.x - lo.x)))
    z_belt = min(l.z for l, h in glass_doors) + BODY_LIFT
    z_roof = hi.z + BODY_LIFT
    dw = TARGET_HEIGHT - z_roof
    for o in obs['all']:
        v = verts_np(o)
        v[:, 0] *= kx
        v[:, 2] += BODY_LIFT
        t = np.clip((v[:, 2] - z_belt) / (z_roof - z_belt), 0, 1)
        v[:, 2] += dw * t * t * (3 - 2 * t)
        o.data.vertices.foreach_set('co', v.ravel())
        o.data.update()
    log(f'body corrections: x scale {kx:.4f}, lift {BODY_LIFT:.3f} m, greenhouse +{dw:.3f} m above z {z_belt:.3f}')
    return dict(kx=kx, lift=BODY_LIFT, greenhouse=dw)


# ----------------------------------------------------------------------------- seats, steering

def scan_down(tree, x, y, z0=1.15):
    hit = tree.ray_cast(Vector((x, y, z0)), Vector((0, 0, -1)), 2.0)
    return hit[0].z if hit[0] else 0.0


def find_seats(obs, hub):
    """H-points (0.10 m in front of the backrest, on the cushion) by vertical rays on the interior."""
    tree = C['bvh_of'](obs)
    # front seats: the cushion runs across x, 0.25 m behind the steering hub
    yp = hub.y - 0.25
    xs = np.arange(-0.72, 0.721, 0.01)
    zh = np.array([scan_down(tree, x, yp) for x in xs])
    zc = float(np.median(zh[(xs > -0.45) & (xs < -0.15)]))
    run = (zh > zc - 0.06) & (zh < zc + 0.12)
    left = xs[run & (xs < -0.05)]
    right = xs[run & (xs > 0.05)]
    seat_x = (abs((left.min() + left.max()) / 2) + abs((right.min() + right.max()) / 2)) / 2

    def along(x, y0, y1):
        ys = np.arange(y0, y1, -0.005)
        return ys, np.array([scan_down(tree, x, y) for y in ys])

    def h_point(x, y0, y1):
        ys, z = along(x, y0, y1)
        cush = np.where((z > 0.42) & (z < 0.80))[0]
        if not len(cush):
            raise RuntimeError(f'no seat cushion at x {x:.2f}: ' + ' '.join(f'{a:.2f}:{b:.2f}' for a, b in zip(ys[::10], z[::10])))
        i0 = cush[0]
        zc = z[i0 + 10]
        back = np.where((np.arange(len(z)) > i0 + 10) & (z > zc + 0.12))[0][0]
        yb = ys[back]
        yh = yb + 0.10
        return Vector((x, yh, scan_down(tree, x, yh))), yb, ys, z

    f, yb_f, _, _ = h_point(-seat_x, hub.y - 0.05, hub.y - 1.2)
    rear_x = max(seat_x, 0.36)
    r, yb_r, ys, z = h_point(-rear_x, yb_f - 0.25, yb_f - 1.2)
    rm, _, _, _ = h_point(0.0, yb_f - 0.25, yb_f - 1.2)
    seats = [f, Vector((seat_x, f.y, f.z)), r, rm, Vector((rear_x, r.y, r.z))]
    # top of the rear seat back: where the rays first reach 0.03 m below the highest point behind the cushion
    k0 = int(np.argmin(np.abs(ys - yb_r)))
    zmax = float(z[k0:k0 + 80].max())
    top = next(k for k in range(k0, len(z)) if z[k] >= zmax - 0.03)
    return seats, dict(seat_x=seat_x, y_back_front=yb_f, y_back_rear=yb_r, y_seat_top=float(ys[top]),
                       z_seat_top=zmax)


def extract_steering(interior):
    """The steering wheel: the loose parts of the interior of its size in front of the driver; origin at the hub,
    axis = the smallest principal axis of its vertices, from the dash to the driver."""
    sel = []

    def run(bm):
        parts = face_parts(bm)
        for p in parts:
            lo, hi = faces_bbox(p)
            d, c = hi - lo, (lo + hi) / 2
            if 0.28 <= d.x <= 0.45 and 0.15 <= d.z <= 0.42 and d.y < 0.3 and c.x < -0.1 and 0.7 < c.z < 1.2:
                sel.append(p)
        hub = sum(((faces_bbox(p)[0] + faces_bbox(p)[1]) / 2 for p in sel), Vector()) / len(sel)
        for p in parts:
            lo, hi = faces_bbox(p)
            if p not in sel and ((lo + hi) / 2 - hub).length < 0.08 and max(hi - lo) < 0.16:
                sel.append(p)
        geom = [f for p in sel for f in p]
        co = np.array([tuple(v.co) for f in geom for v in f.verts])
        return geom, co, hub

    bm = bmesh.new()
    bm.from_mesh(interior.data)
    geom, co, hub = run(bm)
    # new object with these faces
    nb = bmesh.new()
    uv_src = bm.loops.layers.uv.active
    uv_dst = nb.loops.layers.uv.new('UVMap')
    vmap = {}
    for f in geom:
        vs = []
        for v in f.verts:
            if v not in vmap:
                vmap[v] = nb.verts.new(v.co)
            vs.append(vmap[v])
        try:
            nf = nb.faces.new(vs)
        except ValueError:
            continue
        nf.material_index = f.material_index
        for l, nl in zip(f.loops, nf.loops):
            nl[uv_dst].uv = l[uv_src].uv
    bmesh.ops.delete(bm, geom=geom, context='FACES')
    bm.to_mesh(interior.data)
    bm.free()
    log(f'steering wheel: {len(geom)} faces')
    me = bpy.data.meshes.new('steering')
    nb.to_mesh(me)
    nb.free()
    for m in interior.data.materials:
        me.materials.append(m)
    ob = link(bpy.data.objects.new('steering', me))
    c = Vector(co.mean(0))
    cov = np.cov((co - co.mean(0)).T)
    w, V = np.linalg.eigh(cov)
    axis = Vector(V[:, 0])
    if axis.y > 0:
        axis = -axis
    me.transform(Matrix.Translation(-c))
    ob.location = c
    return ob, c, axis.normalized()


# ----------------------------------------------------------------------------- materials

def principled(name, color, rough, metal=0.0, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    b.inputs['Alpha'].default_value = alpha
    if alpha < 1:
        try:
            m.surface_render_method = 'BLENDED'
        except AttributeError:
            m.blend_method = 'BLEND'
    return m


def mean_luminance(img):
    a = P['pixels'](img)[..., :3]
    return float((a * np.array([0.2126, 0.7152, 0.0722])).sum(-1).mean())


def repaint(m):
    """Paint = red x (0.75 + 0.25 x luminance of the source colour map); roughness 0.38. Returns the mean factor."""
    nt = m.node_tree
    N = nt.nodes
    b = next(n for n in N if n.type == 'BSDF_PRINCIPLED')
    red = C['srgb'](C['PAINT'])
    inp = b.inputs['Base Color']
    lum = 1.0
    if inp.links:
        src = inp.links[0].from_socket
        tex = inp.links[0].from_node
        if tex.type == 'TEX_IMAGE' and tex.image is not None:
            lum = mean_luminance(tex.image)
        bw = N.new('ShaderNodeRGBToBW')
        nt.links.new(src, bw.inputs[0])
        ma = N.new('ShaderNodeMath')
        ma.operation = 'MULTIPLY_ADD'
        nt.links.new(bw.outputs[0], ma.inputs[0])
        ma.inputs[1].default_value = 0.25
        ma.inputs[2].default_value = 0.75
        mix = N.new('ShaderNodeMix')
        mix.data_type = 'RGBA'
        mix.blend_type = 'MULTIPLY'
        mix.inputs['Factor'].default_value = 1.0
        nt.links.new(ma.outputs[0], mix.inputs['A'])
        mix.inputs['B'].default_value = (*red, 1)
        nt.links.new(mix.outputs['Result'], inp)
    else:
        inp.default_value = (*red, 1)
    r = b.inputs['Roughness']
    for l in list(r.links):
        nt.links.remove(l)
    r.default_value = C['PAINT_ROUGH']
    return 0.75 + 0.25 * lum, red


# ----------------------------------------------------------------------------- doors

def split_doors(obs, boxes):
    """Move the loose parts of `obs` that lie in a door box (`boxes` = the 4 door skins of the paint) into one object
    for each door, origin at the hinge. Returns {'FL': object, ...}."""
    key = {}
    cy = sorted((lo.y + hi.y) / 2 for lo, hi in boxes)
    for lo, hi in boxes:
        c = (lo + hi) / 2
        key[('F' if c.y > cy[1] else 'R') + ('L' if c.x < 0 else 'R')] = (lo, hi)
    assert sorted(key) == ['FL', 'FR', 'RL', 'RR'], sorted(key)
    pieces, count = {k: [] for k in key}, {k: 0 for k in key}
    for o in obs:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.faces.index_update()
        own = {k: set() for k in key}
        for p in face_parts(bm):
            lo, hi = faces_bbox(p)
            x = (lo + hi).x / 2
            for k, (dlo, dhi) in key.items():
                if abs(x) > 0.55 and (x < 0) == (dlo.x < 0) and lo.y >= dlo.y - 0.02 and hi.y <= dhi.y + 0.02 \
                        and lo.z >= dlo.z - 0.05 and hi.z <= dhi.z + 0.03:
                    own[k].update(f.index for f in p)
                    count[k] += 1
        for k, faces in own.items():
            if not faces:
                continue
            d = o.copy()
            d.data = o.data.copy()
            link(d)
            db = bmesh.new()
            db.from_mesh(o.data)
            db.faces.index_update()
            bmesh.ops.delete(db, geom=[f for f in db.faces if f.index not in faces], context='FACES')
            db.to_mesh(d.data)
            db.free()
            pieces[k].append(d)
        gone = set().union(*own.values())
        if gone:
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index in gone], context='FACES')
            bm.to_mesh(o.data)
        bm.free()
    out = {}
    for k in ('FL', 'FR', 'RL', 'RR'):
        assert count[k] >= 2, f'door {k}: {count[k]} parts'
        select_only(pieces[k], pieces[k][0])
        bpy.ops.object.join()
        d = bpy.context.view_layer.objects.active
        d.name = d.data.name = f'door_{k}'
        out[k] = d
        log(f'door {k}: {count[k]} loose parts, {tris(d)} triangles')
    return out


def hinge_doors(door_obs, boxes):
    """The origin of each door at its hinge: 3 cm inside its skin, the front edge, the bottom."""
    for k, d in door_obs.items():
        lo, hi = next(b for b in boxes if (b[0].x < 0) == (k[1] == 'L')
                      and ((b[0] + b[1]).y > sum((a[0] + a[1]).y for a in boxes) / 4) == (k[0] == 'F'))
        h = Vector((lo.x + 0.03 if k[1] == 'L' else hi.x - 0.03, hi.y, lo.z))
        d.data.transform(Matrix.Translation(-h))
        d.location = h
        d['hinge'] = [0.0, 1.0, 0.0]


# ----------------------------------------------------------------------------- decimate, shell

def decimate(obs, ratio):
    for o in obs:
        if ratio >= 1 or len(o.data.polygons) < 8:
            continue
        md = o.modifiers.new('dec', 'DECIMATE')
        md.decimate_type = 'COLLAPSE'
        md.ratio = ratio
        md.use_symmetry = True
        md.symmetry_axis = 'X'
        select_only([o], o)
        bpy.ops.object.modifier_apply(modifier=md.name)


def ray_shell(obs, panes):
    """Closed low-poly shell of the outer body (plan step 2.13): the skin made 6 cm thick inward (Solidify), Voxel
    Remesh, Decimate to SHELL_TRIS; a coarser voxel when the result is not closed or covers a pane."""
    copies = []
    for o in obs:
        c = o.copy()
        c.data = o.data.copy()
        link(c)
        copies.append(c)
    select_only(copies, copies[0])
    bpy.ops.object.join()
    src = bpy.context.view_layer.objects.active
    src.data.materials.clear()
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.remove_doubles(threshold=0.0005)
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode='OBJECT')
    for voxel in (0.035, 0.045, 0.055, 0.065):
        sh = src.copy()
        sh.data = src.data.copy()
        link(sh)
        for k, kw in (('SOLIDIFY', dict(thickness=0.06, offset=-1.0, use_even_offset=False)),
                      ('REMESH', dict(mode='VOXEL', voxel_size=voxel, use_smooth_shade=False))):
            md = sh.modifiers.new(k.lower(), k)
            for a, b in kw.items():
                setattr(md, a, b)
            select_only([sh], sh)
            bpy.ops.object.modifier_apply(modifier=md.name)
        t0 = tris(sh)
        md = sh.modifiers.new('dec', 'DECIMATE')
        md.ratio = SHELL_TRIS * 0.96 / max(t0, 1)
        md.use_collapse_triangulate = True
        select_only([sh], sh)
        bpy.ops.object.modifier_apply(modifier=md.name)
        bm = bmesh.new()
        bm.from_mesh(sh.data)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-5)
        bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=8)
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
        bm.to_mesh(sh.data)
        bm.free()
        sh.data.validate()
        for p in sh.data.polygons:
            p.use_smooth = False
        oe, ok = shell_checks(sh, panes)
        log(f'ray shell: voxel {voxel} {t0} -> {tris(sh)} triangles, open edges {oe}, panes clear {all(ok.values())}')
        if oe == 0 and all(ok.values()) and tris(sh) <= SHELL_TRIS:
            break
        bpy.data.objects.remove(sh, do_unlink=True)
        sh = None
    bpy.data.objects.remove(src, do_unlink=True)
    if sh is None:
        raise SystemExit('ray shell: no voxel size gives a closed shell with the panes clear')
    sh.name = sh.data.name = 'ray_shell'
    return sh


def shell_checks(sh, panes):
    """Closed (each edge in 2 faces); a ray through the centre of each pane meets no shell face within 0.05 m."""
    bm = bmesh.new()
    bm.from_mesh(sh.data)
    open_edges = sum(1 for e in bm.edges if len(e.link_faces) != 2)
    tree = BVHTree.FromBMesh(bm)
    bm.free()
    res = {}
    for name, ob in panes.items():
        v = verts_np(ob)
        me = ob.data
        c = Vector(v.mean(0))
        n = Vector()
        for p in me.polygons:
            n += p.normal * p.area
        n.normalize()
        hit = False
        for sgn in (1, -1):
            h = tree.ray_cast(c - n * sgn * 0.05, n * sgn, 0.10)
            hit = hit or h[0] is not None
        res[name] = not hit
    return open_edges, res


# ----------------------------------------------------------------------------- previews

def render_previews(tag=''):
    sc = bpy.context.scene
    try:
        sc.render.engine = 'BLENDER_EEVEE'
    except TypeError:
        sc.render.engine = 'BLENDER_EEVEE_NEXT'
    sc.eevee.taa_render_samples = 24 if FAST else 64
    sc.render.resolution_x, sc.render.resolution_y = 1600, 900
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'PNG'
    sc.render.film_transparent = False
    P['setup_preview_world']()
    sc.world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.9
    tmp = []
    cam = link(bpy.data.objects.new('cam', bpy.data.cameras.new('cam')))
    sc.camera = cam
    sun = link(bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN')))
    sun.data.energy = 3.5
    sun.data.angle = math.radians(3)
    sun.rotation_euler = (math.radians(50), 0, math.radians(-35))
    gme = bpy.data.meshes.new('ground')
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=12)
    bm.to_mesh(gme)
    bm.free()
    ground = link(bpy.data.objects.new('ground', gme))
    gm = principled('ground', (0.25, 0.25, 0.24), 0.9)
    gme.materials.append(gm)
    tmp += [cam, sun, ground]
    c = Vector((0, -0.1, 0.72))
    views = {'side': ((-1, 0, 0.06), 'ORTHO', 5.0), 'front': ((-0.75, 1.0, 0.28), 'PERSP', 0),
             'rear': ((-0.8, -1.0, 0.32), 'PERSP', 0), 'top': ((0, -0.0001, 1), 'ORTHO', 5.0),
             'back': ((-0.25, -1.0, 0.2), 'PERSP', 0)}
    for name, (d, kind, ortho) in views.items():
        d = Vector(d).normalized()
        cam.data.type = kind
        if kind == 'ORTHO':
            cam.data.ortho_scale = ortho
            cam.location = c + d * 10
        else:
            cam.data.lens = 50
            cam.location = c + d * 7.2
        cam.data.clip_start = 0.05
        cam.data.clip_end = 40
        cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
        if name == 'top':
            cam.rotation_euler = (0, 0, math.pi / 2)
        sc.render.filepath = os.path.join(PREV, f'car_{name}{tag}.png')
        bpy.ops.render.render(write_still=True)
        log('  preview', sc.render.filepath)
    for o in tmp:
        bpy.data.objects.remove(o, do_unlink=True)


# ----------------------------------------------------------------------------- export

def export_glb(root):
    os.makedirs(RAW, exist_ok=True)
    path = os.path.join(RAW, 'car.glb')
    obs = [root] + list(root.children_recursive)
    select_only(obs, root)
    op = bpy.ops.export_scene.gltf
    valid = set(op.get_rna_type().properties.keys())
    kw = dict(filepath=path, export_format='GLB', use_selection=True, export_extras=True, export_yup=True,
              export_apply=True, export_tangents=False, export_animations=False, export_image_format='AUTO',
              export_cameras=False, export_lights=False, export_texcoords=True, export_normals=True,
              export_materials='EXPORT', export_morph=False, export_skins=False)
    op(**{k: v for k, v in kw.items() if k in valid})
    data = open(path, 'rb').read()
    jlen = struct.unpack_from('<I', data, 12)[0]
    js = json.loads(data[20:20 + jlen])
    for n in js.get('nodes', []):
        n['name'] = re.sub(r'\.\d{3}$', '', n.get('name', ''))
    # lamps: emissive colour in the file, strength 0 (the game raises it)
    for mt in js.get('materials', []):
        if mt.get('name') == 'k16_car_lamp_front':
            mt['emissiveFactor'] = [1.0, 1.0, 1.0]
            bc = mt.get('pbrMetallicRoughness', {}).get('baseColorTexture')
            if bc:
                mt['emissiveTexture'] = dict(bc)
        elif mt.get('name') == 'k16_car_lamp_rear':
            mt['emissiveFactor'] = [1.0, 0.09, 0.05]
        else:
            continue
        mt.setdefault('extensions', {})['KHR_materials_emissive_strength'] = {'emissiveStrength': 0.0}
    used = js.setdefault('extensionsUsed', [])
    if 'KHR_materials_emissive_strength' not in used:
        used.append('KHR_materials_emissive_strength')
    jb = json.dumps(js, separators=(',', ':')).encode()
    jb += b' ' * (-len(jb) % 4)
    rest = data[20 + jlen:]
    out = struct.pack('<4sII', b'glTF', 2, 12 + 8 + len(jb) + len(rest)) + struct.pack('<I4s', len(jb), b'JSON') + jb + rest
    open(path, 'wb').write(out)
    return path


# ----------------------------------------------------------------------------- main

def main():
    t0 = time.time()
    obs = import_source()
    W, scale = place(obs)
    obs = split_parts(obs)
    wheels = [w[0] for w in W.values()]

    # paint: the material with the largest area on the outside (rays from the sides, the ends and above; the
    # interior material has more area in total)
    solid = [o for o in obs if not any(C['is_glass'](m) for m in o.data.materials if m)]
    pmat = [o.data.materials[p.material_index].name if o.data.materials else '' for o in solid for p in o.data.polygons]
    tree = C['bvh_of'](solid)
    area = {}
    for a in np.arange(-2.2, 2.21, 0.05):
        for b in np.arange(0.05, 1.6, 0.05):
            for o_, d in (((3, a, b), (-1, 0, 0)), ((-3, a, b), (1, 0, 0)), ((b - 0.8, a, 3), (0, 0, -1))):
                h = tree.ray_cast(Vector(o_), Vector(d), 6.0)
                if h[2] is not None:
                    area[pmat[h[2]]] = area.get(pmat[h[2]], 0) + 1
    paint_mat = bpy.data.materials[max(area, key=area.get)]
    log(f'paint material: {paint_mat.name} (outside ray hits: {sorted(area.items(), key=lambda kv: -kv[1])[:4]})')
    paint = max((o for o in obs if paint_mat.name in o.data.materials), key=lambda o: len(o.data.polygons))
    parts = part_boxes(paint)
    hood = max((p for p in parts if p[0].y > 0.4 and (p[1] - p[0]).x > 1.0), key=lambda p: p[1].y)
    firewall = hood[0].y

    # seats (for the cabin box) and the steering hub guess from the parts of the interior
    probe = [o for o in obs if not any(C['is_glass'](m) for m in o.data.materials if m) and o is not paint]
    hub0 = Vector((-0.36, 0.30, 0.92))
    seats0, sinfo0 = find_seats(probe, hub0)
    cabin = (Vector((-0.70, sinfo0['y_seat_top'] - 0.05, 0.20)), Vector((0.70, firewall, 1.25)))

    cls = {o: C['classify'](o, o['node'], wheels, cabin) for o in obs}
    ends = bbox(paint)[0].y, bbox(paint)[1].y
    action = {}
    for o in obs:
        if o['node'] in C['DROP_NODES']:
            action[o] = 'drop: ' + C['DROP_NODES'][o['node']]
        elif C['is_sl_bumper'](o, cls[o], ends, paint_mat, part_boxes(o)):
            action[o] = 'drop: plastic SL bumper'
        elif cls[o] == 'glass':
            c = sum(bbox(o), Vector()) / 2
            if c.y < -0.6 and abs(c.x) < 0.3:
                action[o] = 'drop: rear window (sedan)'
        elif cls[o] == 'lamp':
            c = sum(bbox(o), Vector()) / 2
            if c.y < 0:
                action[o] = 'drop: sedan rear lamp'
    with open(INV, 'w') as fh:
        fh.write('# Source objects of data/sketchfab/moskvich_2140sl/model.glb (blender/build_car.py):\n'
                 '# node (glTF node; #n = loose part n), materials, triangles, bbox in the car frame after the turn\n'
                 '# and the scale (front +Y, origin on the ground between the axles), class (plan step 2.3), action.\n')
        fh.write(f'# scale {scale:.4f}; wheel centres: ' +
                 ', '.join(f'{k} {tuple(round(c, 3) for c in W[k][0])}' for k in ('FL', 'FR', 'RL', 'RR')) + '\n')
        for o in sorted(obs, key=lambda o: o.name):
            lo, hi = bbox(o)
            fh.write(f'{o.name:42s} {",".join(m.name for m in o.data.materials if m):40s} {tris(o):6d}  '
                     f'({lo.x:+.3f},{lo.y:+.3f},{lo.z:+.3f})..({hi.x:+.3f},{hi.y:+.3f},{hi.z:+.3f})  {cls[o]:8s} '
                     f'{action.get(o, "keep")}\n')
    gone = [o for o in obs if o in action]
    obs = [o for o in obs if o not in action]
    cls = {o: cls[o] for o in obs}
    for o in gone:
        bpy.data.objects.remove(o, do_unlink=True)

    glass = [o for o in obs if cls[o] == 'glass']
    glass_boxes = [bbox(g) for g in glass]
    doors_g = [b for b in glass_boxes if abs((b[0] + b[1]).x / 2) > 0.4]
    non_wheel = [o for o in obs if cls[o] != 'wheel']
    corr = correct_body(dict(paint=paint, all=non_wheel), doors_g)
    glass_boxes = [bbox(g) for g in glass]
    parts = part_boxes(paint)
    doors = [p for p in parts if (p[0].x > 0.5 or p[1].x < -0.5) and (p[1] - p[0]).z > 0.9]
    assert len(doors) == 4, f'doors {len(doors)}'

    # the interior object: the largest non-paint body object
    interior = max((o for o in obs if cls[o] in ('body', 'interior') and o is not paint), key=tris)
    body_obs = [o for o in obs if cls[o] in ('body', 'interior') and o is not interior]
    hub_obj, hub, axis = extract_steering(interior)
    seats, sinfo = find_seats([interior], hub)

    mats = dict(paint=None, chrome=principled('car_chrome', (0.80, 0.80, 0.80), 0.12, 1.0),
                rubber=principled('car_rubber', (0.018, 0.018, 0.018), 0.85),
                mat=principled('car_floor_mat', (0.03, 0.03, 0.028), 0.9),
                glass=principled('k16_car_glass', C['srgb']('#2b3a38'), 0.05, 0.0, 0.35),
                lamp_rear=principled('k16_car_lamp_rear', (0.55, 0.02, 0.015), 0.15),
                pipe=principled('car_pipe', (0.12, 0.11, 0.10), 0.6, 1.0))
    paint_factor, red = repaint(paint_mat)
    mats['paint'] = principled('car_paint_new', [c * paint_factor for c in red], C['PAINT_ROUGH'])
    log(f'paint: {C["PAINT"]} x {paint_factor:.3f} (new parts)')
    log('seats: ' + ', '.join(f'{k} {v:.3f}' for k, v in sinfo.items()))
    new, m = C['convert'](paint, body_obs, interior, glass_boxes, doors, mats, link, sinfo)
    m.update(sinfo)
    empty_ = [o for o in body_obs if not len(o.data.polygons)]      # parts that the cut removed whole
    body_obs = [o for o in body_obs if o not in empty_]
    obs = [o for o in obs if o not in empty_]
    for o in empty_:
        bpy.data.objects.remove(o, do_unlink=True)

    # the source glass: windshield and doors; the rest goes to its pane
    panes = {}
    door_c = [((b[0] + b[1]) / 2) for b in glass_boxes if abs((b[0] + b[1]).x / 2) > 0.4]
    yB = sum(c.y for c in door_c) / len(door_c)
    for g in glass:
        c = sum(bbox(g), Vector()) / 2
        if abs(c.x) < 0.4 and c.y > 0:
            k = 0
        elif abs(c.x) > 0.4:
            k = (2 if c.y > yB else 4) + (0 if c.x < 0 else 1)
        else:
            raise RuntimeError(f'glass {g.name} {c}')
        assert k not in panes, k
        panes[k] = g
    panes[1] = new['glass_tailgate']
    panes[6] = new['glass_qL']
    panes[7] = new['glass_qR']
    assert sorted(panes) == list(range(8)), sorted(panes)
    for k, g in panes.items():
        g.name = g.data.name = f'glass_{k}'
        g.data.materials.clear()
        g.data.materials.append(mats['glass'])
    yfr = max(bbox(panes[2])[0].y, bbox(panes[3])[0].y)
    yrr = min(bbox(panes[4])[1].y, bbox(panes[5])[1].y)
    y_b_pillar = (yfr + yrr) / 2

    # lamps: front (headlamps, indicators moved back onto the body where the plastic bumper held them)
    lamps = [o for o in obs if cls[o] == 'lamp']
    wheel_parts = [o for o in obs if cls[o] == 'wheel']
    tree = C['bvh_of']([paint])
    for o in lamps:
        lo, hi = bbox(o)
        if hi.z < 0.62:
            c = (lo + hi) / 2
            h = tree.ray_cast(Vector((c.x, hi.y + 0.3, c.z)), Vector((0, -1, 0)), 1.0)
            if h[0] is not None and 0 < lo.y - h[0].y < 0.15:
                o.data.transform(Matrix.Translation((0, h[0].y + 0.002 - lo.y, 0)))
                log(f'  {o.name}: moved {h[0].y + 0.002 - lo.y:+.3f} m onto the body')
    select_only(lamps, lamps[0])
    bpy.ops.object.join()
    lf = bpy.context.view_layer.objects.active
    lf.name = lf.data.name = 'lamp_front'
    lmat = lf.data.materials[0]
    lmat.name = 'k16_car_lamp_front'
    lr = new['lamp_rear']

    # wheels: an empty per corner at the wheel centre with 2 child meshes, tyre_<k> (the parts of tyre size, plan
    # step 2.3) and rim_<k> (rim and cap); the game squashes and hides the tyre by its name
    wheel_obs, wheel_meshes = {}, []
    groups = {k: [o for o in wheel_parts if ((sum(bbox(o), Vector()) / 2) - W[k][0]).length < 0.2]
              for k in ('FL', 'FR', 'RL', 'RR')}
    assert sum(len(g) for g in groups.values()) == len(wheel_parts)
    for k in ('FL', 'FR', 'RL', 'RR'):
        c = W[k][0]
        w = link(bpy.data.objects.new(f'wheel_{k}', None))
        w.empty_display_size = 0.3
        w.location = c

        def radius(o):
            lo, hi = bbox(o)
            return max(hi.y - lo.y, hi.z - lo.z) / 2

        for name, ws in ((f'tyre_{k}', [o for o in groups[k] if radius(o) >= 0.27]),
                         (f'rim_{k}', [o for o in groups[k] if radius(o) < 0.27])):
            assert ws, name
            select_only(ws, ws[0])
            bpy.ops.object.join()
            o = bpy.context.view_layer.objects.active
            o.name = o.data.name = name
            o.data.transform(Matrix.Translation(-c))
            o.location = (0, 0, 0)
            o.parent = w
            wheel_meshes.append(o)
        wheel_obs[k] = w
    bpy.context.view_layer.update()

    if STAGE == 'convert':
        render_previews('_convert')
        log(f'stage convert done in {time.time() - t0:.0f}s')
        return

    # ray shell before the decimation (body objects, rear_new, tailgate)
    # the shell from the skin, rear_new, the tailgate and the larger trim (badges and handles spike the solidify)
    big = [o for o in body_obs if o is not paint and (bbox(o)[1] - bbox(o)[0]).length > 0.5]
    shell = ray_shell([paint] + big + [new['rear_new'], new['tailgate']],
                      {f'glass_{k}': panes[k] for k in range(8)})

    # width without the mirrors (objects that stand out of the paint at the A-pillar)
    pw = np.abs(verts_np(paint)[:, 0]).max()
    side = [o for o in body_obs + [new['rear_new'], new['tailgate']] + wheel_meshes
            if not (np.abs(world_verts(o)[:, 0]).max() > pw + 0.03 and bbox(o)[0].z > 0.7)]
    width_nm = 2 * max(np.abs(world_verts(o)[:, 0]).max() for o in side)

    # the doors: their loose parts leave the body meshes
    door_obs = split_doors([paint, interior] + [o for o in body_obs if o is not paint], doors)
    for o in [o for o in body_obs if o is not paint and not len(o.data.polygons)]:      # an object that was all door
        body_obs.remove(o)
        obs.remove(o)
        bpy.data.objects.remove(o, do_unlink=True)

    # decimation: body + doors + interior + rear_new to TRIS_BODY (the source objects only; rear_new is simple)
    solid = [paint, interior] + [o for o in body_obs if o is not paint]
    dec = solid + list(door_obs.values())
    total = sum(tris(o) for o in dec)
    keep = tris(new['rear_new'])
    ratio = min(1.0, (TRIS_BODY - keep) / total * 0.985)
    decimate(dec, ratio)
    log(f'decimate: {total} + {keep} (rear_new) -> {sum(tris(o) for o in dec) + keep} triangles (ratio {ratio:.3f})')

    # body: one mesh
    select_only(solid + [new['rear_new']], paint)
    bpy.ops.object.join()
    body = bpy.context.view_layer.objects.active
    body.name = body.data.name = 'body'
    body_tris = tris(body) + sum(tris(d) for d in door_obs.values())

    # bake one atlas: body, doors, wheels, steering, tailgate
    tg = new['tailgate']
    bake_obs = [body] + list(door_obs.values()) + wheel_meshes + [hub_obj, tg]
    for o in bake_obs:
        uvs = o.data.uv_layers
        if 'UVMap' not in uvs:
            uvs.new(name='UVMap')
        for m_ in o.data.materials:
            if m_ is not None:
                P['adopt_material'](m_)
        b_uv = uvs.new(name='bake')
        uvs.active = b_uv
        uvs['UVMap'].active_render = True
    select_only(bake_obs, body)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.002)
    bpy.ops.object.mode_set(mode='OBJECT')
    paths = P['bake'](bake_obs, 'car', 512 if FAST else 4096)
    cmat = P['export_material']('car', paths)
    cmat.name = 'k16_car_body'
    for o in bake_obs:
        uvs = o.data.uv_layers
        uvs.remove(uvs['UVMap'])
        uvs['bake'].name = 'UVMap'
        uvs[0].active_render = True
        o.data.materials.clear()
        o.data.materials.append(cmat)
        for p in o.data.polygons:
            p.material_index = 0
            p.use_smooth = True if o is not body and o not in door_obs.values() else p.use_smooth

    # nodes and empties
    root = link(bpy.data.objects.new('car', None))
    root.empty_display_size = 0.5
    hub_obj.name = hub_obj.data.name = 'steering'
    ax3 = three(axis)
    hub_obj['axis'] = [round(c, 4) for c in Vector(ax3).normalized()]
    hz = m['tailgate_hinge']
    tg.data.transform(Matrix.Translation(-Vector(hz)))
    tg.location = Vector(hz)
    tg['hinge'] = [1.0, 0.0, 0.0]
    hinge_doors(door_obs, doors)
    lr.name = lr.data.name = 'lamp_rear'
    nodes = [body] + [wheel_obs[k] for k in ('FL', 'FR', 'RL', 'RR')] + list(door_obs.values()) + [hub_obj, tg] + \
            [panes[k] for k in range(8)] + [lf, lr, shell]
    bpy.context.view_layer.update()                       # matrix_world of the objects moved above
    for o in nodes:
        mw = o.matrix_world.copy()
        o.parent = root
        o.matrix_world = mw

    def empty(name, pos):
        e = link(bpy.data.objects.new(name, None))
        e.location = Vector(pos)
        e['role'] = name
        e.empty_display_size = 0.05
        e.parent = root
        return e

    E = {}
    for s, p in enumerate(seats):
        E[f'seat_{s}'] = Vector(p)
        E[f'eye_{s}'] = Vector(p) + SEAT_EYE
    for s, sx in ((1, 0.92), (2, -0.92), (4, 0.92)):
        E[f'lean_{s}'] = Vector((sx, seats[s].y - 0.05, seats[s].z + 0.70))
    E['exit_L'] = Vector((-1.25, y_b_pillar, 0.05))
    E['exit_R'] = Vector((1.25, y_b_pillar, 0.05))
    E['light_front'] = Vector((0, m['bumpers']['front'] + 7.0, 1.0))
    lo_h, hi_h = hood
    hc = (lo_h + hi_h) / 2
    tree = C['bvh_of']([body])
    h = tree.ray_cast(Vector((hc.x, hc.y, 2.0)), Vector((0, 0, -1)), 3.0)
    E['engine'] = Vector((hc.x, hc.y, (h[0].z if h[0] else hi_h.z) - 0.15))
    (tx0, tx1), (ty0, ty1), (tz0, tz1) = TANK
    E['fuel'] = Vector(((tx0 + tx1) / 2, -(tz0 + tz1) / 2, (ty0 + ty1) / 2))
    E['exhaust'] = Vector(m['exhaust']) if 'exhaust' in m else Vector((-0.32, m['bumpers']['rear'] + 0.05, 0.24))
    for k, p in E.items():
        empty(k, p)
    shell.hide_render = True
    for o in bpy.data.objects:                            # the import bookkeeping is not game data
        for k in ('node', 'mesh_src'):
            if k in o:
                del o[k]
    bpy.context.view_layer.update()

    p = export_glb(root)
    render_previews()

    # checks and report
    allv = np.concatenate([world_verts(o) for o in nodes + wheel_meshes if o.type == 'MESH' and o is not shell])
    L = allv[:, 1].max() - allv[:, 1].min()
    Wd = width_nm
    H = allv[:, 2].max() - allv[:, 2].min()
    Wc = {k: Vector(wheel_obs[k].location) for k in wheel_obs}
    wbase = (Wc['FL'].y + Wc['FR'].y) / 2 - (Wc['RL'].y + Wc['RR'].y) / 2
    tr = (Wc['FR'].x - Wc['FL'].x, Wc['RR'].x - Wc['RL'].x)
    open_edges, pane_ok = shell_checks(shell, {f'glass_{k}': panes[k] for k in range(8)})
    checks = [('length', L, C['LENGTH'], C['TOL']['length']), ('width', Wd, C['WIDTH'], C['TOL']['width']),
              ('height', H, C['HEIGHT'], C['TOL']['height']), ('wheelbase', wbase, C['WHEELBASE'], 0.002)]
    log('\n--- Moskvich-2137 ---')
    log(f'body corrections: {corr}')
    fail = []
    for name, v, t, tol in checks:
        ok = abs(v - t) <= tol
        log(f'{name:10s} {v:.3f} m (real {t:.3f} +- {tol}) {"ok" if ok else "FAIL"}')
        if not ok:
            fail.append(name)
    log(f'track      front {tr[0]:.3f} rear {tr[1]:.3f} (real {C["TRACK"][0]:.3f} / {C["TRACK"][1]:.3f})')
    log(f'triangles  body + doors {body_tris} (limit {TRIS_BODY}) {"ok" if body_tris <= TRIS_BODY else "FAIL"}; ' +
        ', '.join(f'{o.name} {tris(o)}' for o in nodes + wheel_meshes if o.type == 'MESH' and o is not body))
    if body_tris > TRIS_BODY:
        fail.append('triangles')
    log(f'ray shell  {tris(shell)} triangles, open edges {open_edges}; pane rays: ' +
        ', '.join(f'{k} {"pass" if v else "BLOCKED"}' for k, v in pane_ok.items()))
    if open_edges or not all(pane_ok.values()) or tris(shell) > SHELL_TRIS:
        fail.append('ray_shell')
    log('measures   ' + ', '.join(f'{k} {v:.3f}' for k, v in m.items() if isinstance(v, float)))
    log('wheel centres (three.js): ' + ', '.join(f'{k} {three(Wc[k])}' for k in ('FL', 'FR', 'RL', 'RR')))
    log('steering hub (three.js) ' + str(three(hub)) + ' axis ' + str(hub_obj['axis'][:]))
    for k, v in E.items():
        log(f'  {k:12s} three.js {three(v)}')
    log(f'{p}: {os.path.getsize(p) / 1e6:.2f} MB; done in {time.time() - t0:.0f}s')
    if fail:
        raise SystemExit('car checks failed: ' + ', '.join(fail))


if __name__ == '__main__':
    main()

"""Build the Moskvich-2140 SL (data/glb/car.glb; tools/pack_glb.sh car.glb writes web/public/car.glb) from the Sketchfab
model "AZLH-2140 SL Moskvich" (zhe_kan, CC BY 4.0; blender/vehicles/sources.json, data/sketchfab/moskvich_2140sl/).

The car keeps the shape, the size and the beige paint of the original model (owner, 2026-12-22), with about a sixth of
its triangles (owner, 2026-12-22). The source is the high model: the script makes a light mesh from it (SHARE), takes
the normals of the source for it, and bakes the colours, the relief and the letters of the source into one atlas
(`bake_from`). The steering wheel, the instruments and the colours of the cabin are not of the source, which has only
grey blocks there: blender/vehicles/moskvich_dash.py makes them after photos. A check measures how far the source is from the light mesh.

Run headless (does not touch the house scene or the Blender preferences):
    blender -b -P blender/build_car.py
CAR_FAST=1 bakes 512 px with few samples.

Car frame (Blender): metres; forward +Y, up +Z, right +X; origin on the ground midway between the axles. The glTF
export (+Y up) gives three.js forward -Z, up +Y, right +X.

glb contents (all children of the root `car`; positions in the car frame):
    body              one mesh, material k16_car_body (baked atlas: colour, ORM, normal)
    wheel_FL/FR/RL/RR node at the wheel centre with 2 child meshes tyre_<pos> and rim_<pos> (rim and hub cap),
                      material k16_car_body
    steering          origin at the hub; extra `axis` = the column axis in three.js axes, from the dash to the
                      driver (a positive turn about it turns the wheel to the left)
    dash_face         the instruments and the plates of the dash; dash_live: the lamps and the clock; needle_tach and
                      needle_speed: the needles (origin at the pivot, 0 = up; extra `axis` = towards the driver);
                      material k16_car_dash, whose picture web/src/dash.js draws (extras `rects`, `face`)
    door_FL/FR/RL/RR  the door skin, its inner panel, handles, trim and mirror, material k16_car_body; origin at the
                      hinge (front edge, bottom); extra `hinge` = [0, 1, 0]
    glass_0..5        material k16_car_glass: 0 windshield, 1 rear window, 2 door FL, 3 door FR, 4 door RL, 5 door RR
    lamp_front        headlamps and front indicators, material k16_car_lamp_front
    lamp_rear         the 2 rear lamps, material k16_car_lamp_rear
                      both lamp materials: emissive = their colour map, strength 0 (the game raises it)
    ray_shell         closed low-poly shell of the body (window openings open), no material
    empties (extra `role` = the name): seat_0..4, eye_0..4, lean_1, lean_2, lean_4, exit_L, exit_R, light_front,
        engine, fuel, exhaust
The source has no separate door objects: `split_doors` takes the loose parts of each door out of the body meshes.

Outputs:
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

with open(os.path.join(ROOT, 'blender', 'vehicles', 'sources.json')) as _fh:
    SRC = os.path.join(ROOT, json.load(_fh)['moskvich_2140sl']['file'])
_D = os.path.join(ROOT, 'blender', 'vehicles', 'moskvich_dash.py')
D = {'__file__': _D, '__name__': 'moskvich_dash'}
with open(_D) as _fh:
    exec(compile(_fh.read(), _D, 'exec'), D)      # the steering wheel, the instruments, the colours of the cabin
PREV = P['PREV']
RAW = P['RAW']
FAST = os.environ.get('CAR_FAST') == '1'
P['FAST'] = FAST                              # the bake of build_props.py reads it

SOURCE_TURN = math.pi       # the source looks to -Y: turn it so that the front is +Y
WHEELBASE = 2.400
LENGTH, WIDTH, HEIGHT = 4.166, 1.536, 1.443   # of the source: the build must not change them
SHELL_TRIS = 3000
# The share of the triangles of the source that stays in the game. door = its skin and inner panel; trim = its handles,
# strip and mirror.
SHARE = {'Body': 0.12, 'Interior': 0.10, 'Bump': 0.10, 'Decore': 0.25, 'Grile': 0.7, 'door': 0.15, 'trim': 0.6, 'tyre': 0.28,
         'rim': 0.28, 'glass': 0.09}
LETTERS = ('AZLH', 'Moskvich', 'Moskvich.001', 'SL', 'SL.001', 'SL.002')      # only in the textures, on their plates
PLATES = ('Cube', 'Cube.001', 'Cube.002', 'Screenshot 2026-04-24 082530', 'Screenshot 2026-04-24 082530.001')
PLATE_DENSITY = 3.5         # the plates of the letters and the numbers get this many times more texels per metre
LONGEST = 0.30              # m: longer edges of the skin are cut, so that a dent has vertices to bend
RAY_OUT, RAY_IN = 0.008, 0.03          # m: a ray of the bake starts this far over the light mesh and ends this far below
MAX_OFF = 0.004             # m: the 99.9 % of the vertices of the source are nearer than this to the light mesh
SEAT_EYE = Vector((0, -0.08, 0.62))
TANK = ((-0.55, 0.35), (0.20, 0.45), (1.35, 1.85))    # vehicles.js TANK_BOX, three.js axes (x, y, z)

link = P['link']
select_only = P['select_only']


# ----------------------------------------------------------------------------- mesh helpers

def tris(ob):
    return sum(len(p.vertices) - 2 for p in ob.data.polygons)


def bbox(ob):
    a = np.empty(len(ob.data.vertices) * 3)
    ob.data.vertices.foreach_get('co', a)
    a = a.reshape(-1, 3)
    return Vector(a.min(0)), Vector(a.max(0))


def verts_np(ob):
    a = np.empty(len(ob.data.vertices) * 3)
    ob.data.vertices.foreach_get('co', a)
    return a.reshape(-1, 3)


def face_parts(bm):
    """Loose parts of a bmesh by shared vertices: lists of faces."""
    bm.faces.ensure_lookup_table()
    seen = set()
    parts = []
    for f in bm.faces:
        if f.index in seen:
            continue
        seen.add(f.index)
        stack, part = [f], []
        while stack:
            g = stack.pop()
            part.append(g)
            for v in g.verts:
                for h in v.link_faces:
                    if h.index not in seen:
                        seen.add(h.index)
                        stack.append(h)
        parts.append(part)
    return parts


def faces_bbox(faces):
    co = np.array([tuple(v.co) for f in faces for v in f.verts])
    return Vector(co.min(0)), Vector(co.max(0))


def edit(ob, fn):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    fn(bm)
    bm.to_mesh(ob.data)
    bm.free()


def bvh_of(obs):
    vs, ps = [], []
    for ob in obs:
        base = len(vs)
        vs += [tuple(v.co) for v in ob.data.vertices]
        ps += [[base + i for i in p.vertices] for p in ob.data.polygons]
    return BVHTree.FromPolygons(vs, ps)


def three(v):
    """Blender car frame -> three.js car frame."""
    return (round(v[0], 4), round(v[2], 4), round(-v[1], 4))


def log(*a):
    print(*a, flush=True)


def world_verts(o):
    v = verts_np(o)
    M = np.array(o.matrix_world)
    return v @ M[:3, :3].T + M[:3, 3]


# ----------------------------------------------------------------------------- import, place

def import_source():
    """The objects of the source by their name, in the car frame (not centred yet), without parents."""
    P['clear_scene']()
    sc = bpy.context.scene
    if sc.world is None:
        sc.world = bpy.data.worlds.new('World')
    bpy.ops.import_scene.gltf(filepath=SRC)
    obs = {o.name: o for o in bpy.data.objects if o.type == 'MESH'}
    for o in obs.values():
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = Matrix.Rotation(SOURCE_TURN, 4, 'Z') @ mw
    for o in list(bpy.data.objects):
        if o.type != 'MESH':
            bpy.data.objects.remove(o, do_unlink=True)
    select_only(list(obs.values()), obs['Body'])
    bpy.ops.object.make_single_user(object=True, obdata=True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for o in obs.values():
        for u in list(o.data.uv_layers)[1:]:        # the cabin has a second, unused map
            o.data.uv_layers.remove(u)
        o.data.uv_layers[0].name = 'UVMap'
    return obs


def part_boxes(ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    r = [faces_bbox(p) for p in face_parts(bm)]
    bm.free()
    return r


def corner(c):
    return ('F' if c.y > 0 else 'R') + ('L' if c.x < 0 else 'R')


def separate(o):
    """The loose parts of `o` as objects."""
    select_only([o], o)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.separate(type='LOOSE')
    bpy.ops.object.mode_set(mode='OBJECT')
    return list(bpy.context.selected_objects)


def middle(o):
    lo, hi = bbox(o)
    return (lo + hi) / 2


def join(obs, name):
    select_only(obs, obs[0])
    if len(obs) > 1:
        bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    o.name = o.data.name = name
    return o


def place(obs):
    """Centres the car between its axles, on the ground. Returns the wheel centres and the wheel parts of each corner."""
    lo, hi = bbox(obs['Tyre.001'])
    mid = (lo + hi) / 2
    M = Matrix.Translation((-mid.x, -mid.y, -lo.z))
    for o in obs.values():
        o.data.transform(M)
    groups = {}
    for p in separate(obs.pop('Tyre.001')):
        groups.setdefault(corner(middle(p)), []).append(p)
    assert sorted(groups) == ['FL', 'FR', 'RL', 'RR'], sorted(groups)
    centres = {}
    for k, ps in groups.items():
        boxes = [bbox(p) for p in ps]
        centres[k] = (Vector(map(min, *[b[0] for b in boxes])) + Vector(map(max, *[b[1] for b in boxes]))) / 2
    wb = (centres['FL'].y + centres['FR'].y - centres['RL'].y - centres['RR'].y) / 2
    assert abs(wb - WHEELBASE) < 0.005, f'wheelbase {wb:.3f}'
    return centres, groups


def copy_of(o, name):
    c = o.copy()
    c.data = o.data.copy()
    c.name = c.data.name = name
    return link(c)


def apply(o, kind, **kw):
    md = o.modifiers.new(kind, kind)
    for k, v in kw.items():
        setattr(md, k, v)
    select_only([o], o)
    bpy.ops.object.modifier_apply(modifier=md.name)


def corner_normals(o):
    a = np.empty(len(o.data.loops) * 3, np.float32)
    o.data.corner_normals.foreach_get('vector', a)
    return a.reshape(-1, 3)


def light(high, name, share, mirror=False, longest=0.0):
    """The light mesh of `high` with `share` of its triangles and the normals of `high`."""
    o = copy_of(high, name)

    def weld(bm):       # the glTF splits the vertices at each seam: the collapse needs one surface
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=5e-5)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-5)
    edit(o, weld)
    apply(o, 'DECIMATE', ratio=share, use_symmetry=mirror, symmetry_axis='X')

    def cut(bm):
        while longest:
            long = [e for e in bm.edges if e.calc_length() > longest]
            if not long:
                break
            bmesh.ops.subdivide_edges(bm, edges=long, cuts=1)
            bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    edit(o, cut)
    o.data.polygons.foreach_set('use_smooth', [True] * len(o.data.polygons))
    o.data.set_sharp_from_angle(angle=math.radians(40))
    own = corner_normals(o)
    apply(o, 'DATA_TRANSFER', object=high, use_loop_data=True, data_types_loops={'CUSTOM_NORMAL'}, loop_mapping='NEAREST_POLYNOR')
    # some corners get the normal of the other side of the sheet, or of the part beside it: these keep their own
    new = corner_normals(o)
    bad = (own * new).sum(1) < 0.8
    new[bad] = own[bad]
    o.data.normals_split_custom_set(new)
    log(f'  {name}: {tris(high)} -> {tris(o)} triangles')
    return o


# ----------------------------------------------------------------------------- atlas

def unwrap(obs):
    """One new UV map for `obs`; the plates (their faces have the attribute `plate`) with more texels."""
    for o in obs:
        for u in list(o.data.uv_layers):
            o.data.uv_layers.remove(u)
        o.data.uv_layers.new(name='UVMap')
    select_only(obs, obs[0])
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.0)
    bpy.ops.object.mode_set(mode='OBJECT')
    for o in obs:
        if 'plate' in o.data.attributes:
            uv = o.data.uv_layers[0].uv
            for f, a in zip(o.data.polygons, o.data.attributes['plate'].data):
                if a.value:
                    for l in f.loop_indices:
                        uv[l].vector *= PLATE_DENSITY
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.select_all(action='SELECT')
    bpy.ops.uv.pack_islands(margin=0.0025, margin_method='FRACTION', rotate=True)
    bpy.ops.object.mode_set(mode='OBJECT')


def bake_from(high, low, res):
    """Bakes the materials of the objects `high` into the atlas of the objects `low`; `res` = the sizes (px) of the
    colour, the normal and the AO/roughness/metal map. Returns the paths of the files (as `bake` of build_props.py)."""
    sc = bpy.context.scene
    for o in high:
        for m in o.data.materials:
            P['adopt_material'](m)
    target = join([copy_of(o, 'bake_low') for o in low], 'bake_low')
    m = bpy.data.materials.new('bake_low')
    m.use_nodes = True
    node = m.node_tree.nodes.new('ShaderNodeTexImage')
    m.node_tree.nodes.active = node
    target.data.materials.clear()
    target.data.materials.append(m)
    target.data.polygons.foreach_set('material_index', [0] * len(target.data.polygons))
    for o in sc.objects:
        o.hide_render = o not in high and o is not target
    sc.render.engine = 'CYCLES'
    sc.cycles.device = P['cycles_device']()
    b = sc.render.bake
    b.margin, b.margin_type, b.use_clear, b.target = max(4, res[0] // 256), 'EXTEND', True, 'IMAGE_TEXTURES'
    b.use_selected_to_active, b.cage_extrusion, b.max_ray_distance = True, RAY_OUT, RAY_IN
    sc.world.light_settings.distance = 0.08
    select_only(high + [target], target)
    out = {}
    for p, spp in (('col', 64), ('rough', 16), ('metal', 16), ('normal', 32), ('ao', 128)):
        size = res[0] if p == 'col' else res[1] if p == 'normal' else res[2]
        img = node.image = bpy.data.images.new(f'car_{p}', size, size, alpha=False)
        if p != 'col':
            img.colorspace_settings.name = 'Non-Color'
        P['set_pass'](p, None)
        sc.cycles.samples = 8 if FAST else spp
        t = time.time()
        if p == 'normal':
            bpy.ops.object.bake(type='NORMAL', normal_space='TANGENT')
        else:
            bpy.ops.object.bake(type='AO' if p == 'ao' else 'EMIT')
        out[p] = img
        log(f'  bake {p} {size}px {time.time() - t:.1f}s')
    b.use_selected_to_active = False
    paths = P['save_maps'](out, 'car')
    bpy.data.objects.remove(target, do_unlink=True)
    for o in sc.objects:
        o.hide_render = False
    return paths


# ----------------------------------------------------------------------------- seats, steering

def scan_down(tree, x, y, z0=1.15):
    hit = tree.ray_cast(Vector((x, y, z0)), Vector((0, 0, -1)), 2.0)
    return hit[0].z if hit[0] else 0.0


def find_seats(obs, hub):
    """H-points (0.10 m in front of the backrest, on the cushion) by vertical rays on the interior."""
    tree = bvh_of(obs)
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


def clear_driver(interior):
    """Removes the steering wheel and the column of the source; returns the hub of that wheel."""
    hub = None

    def run(bm):
        nonlocal hub
        parts = [(p, *faces_bbox(p)) for p in face_parts(bm)]
        mid = [(lo + hi) / 2 for _, lo, hi in parts if 0.28 <= (hi - lo).x <= 0.45 and 0.15 <= (hi - lo).z <= 0.42
               and (hi - lo).y < 0.3 and (lo + hi).x < -0.2 and 0.7 < (lo + hi).z / 2 < 1.2]
        hub = sum(mid, Vector()) / len(mid)
        gone = [f for p, lo, hi in parts for f in p if lo.x > -0.56 and hi.x < -0.17 and lo.y > 0.15 and hi.y < 0.78 and lo.z > 0.55 and hi.z < 1.1]
        log(f'the wheel and the column of the source: {len(gone)} faces removed')
        bmesh.ops.delete(bm, geom=gone, context='FACES')
    edit(interior, run)
    return hub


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


# ----------------------------------------------------------------------------- doors

def split_doors(obs, boxes, name='door'):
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
        d.name = d.data.name = f'{name}_{k}'
        out[k] = d
        log(f'{name} {k}: {count[k]} loose parts, {tris(d)} triangles')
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


# ----------------------------------------------------------------------------- shell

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


def off_by(high, low):
    """How far the vertices of the source (without the letters and the numbers) are from the light mesh: mean, 99.9 % (m)."""
    tree = bvh_of(low)
    d = []
    for o in high:
        if o.name not in LETTERS + PLATES:
            d.append([tree.find_nearest(p)[3] for p in verts_np(o)[::2]])
            if max(d[-1]) > MAX_OFF:
                log(f'  {o.name}: up to {max(d[-1]) * 1000:.1f} mm off')
    d = np.concatenate(d)
    return float(d.mean()), float(np.percentile(d, 99.9))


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
        if mt.get('name') in ('k16_car_lamp_front', 'k16_car_lamp_rear'):
            mt['emissiveFactor'] = [1.0, 1.0, 1.0]
            bc = mt.get('pbrMetallicRoughness', {}).get('baseColorTexture')
            if bc:
                mt['emissiveTexture'] = dict(bc)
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
    W, wheel_parts = place(obs)
    paint, interior = obs.pop('Body'), obs.pop('Interior')
    panes = {}
    for g in separate(obs.pop('Windows')):
        c = middle(g)
        k = (0 if c.y > 0 else 1) if abs(c.x) < 0.3 else {'FL': 2, 'FR': 3, 'RL': 4, 'RR': 5}[('F' if c.y > -0.2 else 'R') + corner(c)[1]]
        assert k not in panes, k
        panes[k] = g
    assert sorted(panes) == list(range(6)), sorted(panes)
    glass = principled('k16_car_glass', (0.024, 0.041, 0.039), 0.05, 0.0, 0.35)
    for k, g in panes.items():
        g.name = g.data.name = f'glass_{k}'
        g.data.materials.clear()
        g.data.materials.append(glass)
        panes[k] = light(g, f'pane_{k}', SHARE['glass'])
        bpy.data.objects.remove(g, do_unlink=True)
        panes[k].name = panes[k].data.name = f'glass_{k}'

    lamps = separate(obs.pop('Light'))
    front = [o for o in lamps if middle(o).y > 0]
    back = [o for o in lamps if o not in front]
    lf, lr = join(front, 'lamp_front'), join(back, 'lamp_rear')
    lf.data.materials[0].name = 'k16_car_lamp_front'
    rear = lf.data.materials[0].copy()
    rear.name = 'k16_car_lamp_rear'
    lr.data.materials.clear()
    lr.data.materials.append(rear)

    trim = list(obs.values())
    boxes = part_boxes(paint)
    doors = [p for p in boxes if (p[0].x > 0.5 or p[1].x < -0.5) and (p[1] - p[0]).z > 0.9]
    assert len(doors) == 4, f'doors {len(doors)}'
    hood = max((p for p in boxes if p[0].y > 0.4 and (p[1] - p[0]).x > 1.0), key=lambda p: p[1].y)
    seats, sinfo = find_seats([interior], clear_driver(interior))
    cabin = interior.data.materials[0].copy()      # the underbody has the same material
    interior.data.materials[0] = cabin
    D['colour_cabin'](cabin)
    dash_mat = principled('k16_car_dash', (0.03, 0.03, 0.03), 0.55)
    dash = D['instruments'](bvh_of([interior]), dash_mat, link)
    wheel_mats = [principled('wheel_foam', (0.040, 0.039, 0.035), 0.62), principled('wheel_spoke', (0.034, 0.034, 0.032), 0.45),
                  principled('wheel_pad', (0.026, 0.026, 0.025), 0.70), principled('wheel_thread', (0.10, 0.098, 0.09), 0.8)]
    column_mats = [principled('dash_plastic', (0.020, 0.020, 0.019), 0.55), principled('dash_edge', (0.026, 0.026, 0.025), 0.75)]
    log('seats: ' + ', '.join(f'{k} {v:.3f}' for k, v in sinfo.items()))

    # the shell: the skin with the bumpers (the smaller parts spike the solidify)
    shell = ray_shell([paint, obs['Bump']], {f'glass_{k}': g for k, g in panes.items()})

    # the high model: the doors, the wheels and the rest of each source object
    door_high = split_doors([paint, interior], doors, 'high_door')
    door_trim = split_doors(trim, doors, 'high_trim')      # the handles, the strips, the mirror
    for o in [o for o in trim if not len(o.data.polygons)]:      # an object that was all door
        trim.remove(o)
        bpy.data.objects.remove(o, do_unlink=True)
    high = [paint, interior] + trim + list(door_high.values()) + list(door_trim.values()) + \
        [D['wheel'](True, wheel_mats, link), D['fixed'](True, column_mats, link)]

    # wheels: an empty at each centre with 2 child meshes, tyre_<k> and rim_<k> (rim and cap): a burnt car has no tyres
    wheel_obs, wheel_meshes = {}, []
    for k in ('FL', 'FR', 'RL', 'RR'):
        w = wheel_obs[k] = link(bpy.data.objects.new(f'wheel_{k}', None))
        w.location = W[k]
        tyre = [p for p in wheel_parts[k] if p.data.materials[p.data.polygons[0].material_index].name == 'Tyre']
        for kind, ps in (('tyre', tyre), ('rim', [p for p in wheel_parts[k] if p not in tyre])):
            h = join(ps, f'high_{kind}_{k}')
            high.append(h)
            wheel_meshes.append(light(h, f'{kind}_{k}', SHARE[kind]))

    # the light model
    door_obs = {k: join([light(h, f'light_{k}', SHARE['door'], longest=LONGEST), light(door_trim[k], f'light_trim_{k}', SHARE['trim'])], f'light_{k}')
                for k, h in door_high.items()}
    parts = [light(paint, 'light_paint', SHARE['Body'], True, LONGEST), light(interior, 'light_cabin', SHARE['Interior'])]
    for o in trim:
        if o.name in LETTERS:
            continue
        if o.name in PLATES:
            c = copy_of(o, 'light_' + o.name)
            # the screws of the number plates are in the textures too
            edit(c, lambda bm: bmesh.ops.delete(bm, geom=[f for p in face_parts(bm) if len(p) > 20 for f in p], context='FACES'))
            c.data.attributes.new('plate', 'BOOLEAN', 'FACE').data.foreach_set('value', [True] * len(c.data.polygons))
        else:
            c = light(o, 'light_' + o.name, SHARE.get(o.name, 1.0))
        parts.append(c)
    parts.append(D['fixed'](False, column_mats, link))
    body = join(parts, 'light_body')
    hub_obj = D['wheel'](False, wheel_mats, link)
    low = [body] + list(door_obs.values()) + wheel_meshes + [hub_obj]
    n_high, off = sum(tris(o) for o in high), off_by(high, low)

    unwrap(low)
    paths = bake_from(high, low, (512, 512, 512) if FAST else (4096, 2048, 2048))
    for o in high:
        bpy.data.objects.remove(o, do_unlink=True)
    for name, o in [('body', body), ('steering', hub_obj)] + [(f'door_{k}', o) for k, o in door_obs.items()]:
        o.name = o.data.name = name
    cmat = P['export_material']('car', paths)
    cmat.name = 'k16_car_body'
    for o in low:
        if 'plate' in o.data.attributes:
            o.data.attributes.remove(o.data.attributes['plate'])
        o.data.materials.clear()
        o.data.materials.append(cmat)
        o.data.polygons.foreach_set('material_index', [0] * len(o.data.polygons))
    for o in wheel_meshes:
        k = o.name[-2:]
        o.data.transform(Matrix.Translation(-W[k]))
        o.parent = wheel_obs[k]
    bpy.context.view_layer.update()

    # nodes and empties
    root = link(bpy.data.objects.new('car', None))
    hub_obj.data.transform(Matrix.Translation(-D['HUB']))
    hub_obj.location = D['HUB']
    hub_obj['axis'] = [round(c, 4) for c in Vector(three(D['COLUMN'])).normalized()]
    hinge_doors(door_obs, doors)
    nodes = [body] + list(wheel_obs.values()) + list(door_obs.values()) + [hub_obj] + [panes[k] for k in range(6)] + dash + [lf, lr, shell]
    bpy.context.view_layer.update()                       # matrix_world of the objects moved above
    for o in nodes:
        mw = o.matrix_world.copy()
        o.parent = root
        o.matrix_world = mw

    E = {}
    for s, p in enumerate(seats):
        E[f'seat_{s}'] = Vector(p)
        E[f'eye_{s}'] = Vector(p) + SEAT_EYE
    E['eye_0'] = E['eye_0'] + Vector((0, 0.08, 0))      # nearer to the instruments
    for s, sx in ((1, 0.92), (2, -0.92), (4, 0.92)):
        E[f'lean_{s}'] = Vector((sx, seats[s].y - 0.05, seats[s].z + 0.70))
    y_b_pillar = (bbox(panes[2])[0].y + bbox(panes[4])[1].y) / 2
    E['exit_L'] = Vector((-1.25, y_b_pillar, 0.05))
    E['exit_R'] = Vector((1.25, y_b_pillar, 0.05))
    allv = np.concatenate([world_verts(o) for o in nodes + wheel_meshes if o.type == 'MESH' and o is not shell])
    y0, y1 = allv[:, 1].min(), allv[:, 1].max()
    E['light_front'] = Vector((0, y1 + 7.0, 1.0))
    hc = (hood[0] + hood[1]) / 2
    E['engine'] = Vector((hc.x, hc.y, hood[1].z - 0.15))
    (tx0, tx1), (ty0, ty1), (tz0, tz1) = TANK
    E['fuel'] = Vector(((tx0 + tx1) / 2, -(tz0 + tz1) / 2, (ty0 + ty1) / 2))
    E['exhaust'] = Vector((-0.30, y0 + 0.10, 0.23))
    for name, pos in E.items():
        e = link(bpy.data.objects.new(name, None))
        e.location = pos
        e['role'] = name
        e.parent = root
    shell.hide_render = True
    bpy.context.view_layer.update()

    p = export_glb(root)
    render_previews()

    # checks and report
    pw = np.abs(world_verts(body)[:, 0]).max() * 2
    open_edges, pane_ok = shell_checks(shell, {f'glass_{k}': g for k, g in panes.items()})
    log('\n--- Moskvich-2140 SL ---')
    fail = []
    for name, v, t in (('length', y1 - y0, LENGTH), ('width', pw, WIDTH), ('height', allv[:, 2].max(), HEIGHT)):
        ok = abs(v - t) <= 0.01
        log(f'{name:10s} {v:.3f} m (source {t:.3f}) {"ok" if ok else "FAIL"}')
        if not ok:
            fail.append(name)
    total = sum(tris(o) for o in nodes + wheel_meshes if o.type == 'MESH' and o is not shell)
    log(f'source to light mesh: mean {off[0] * 1000:.2f} mm, 99.9 % {off[1] * 1000:.1f} mm; {n_high} -> {total} triangles')
    if off[1] > MAX_OFF:
        fail.append('shape')
    log('triangles  ' + ', '.join(f'{o.name} {tris(o)}' for o in nodes + wheel_meshes if o.type == 'MESH'))
    log(f'ray shell  open edges {open_edges}; pane rays: ' + ', '.join(f'{k} {"pass" if v else "BLOCKED"}' for k, v in pane_ok.items()))
    if open_edges or not all(pane_ok.values()):
        fail.append('ray_shell')
    log('wheel centres (three.js): ' + ', '.join(f'{k} {three(W[k])}' for k in ('FL', 'FR', 'RL', 'RR')))
    for k, v in E.items():
        log(f'  {k:12s} three.js {three(v)}')
    log(f'{p}: {os.path.getsize(p) / 1e6:.2f} MB; done in {time.time() - t0:.0f}s')
    if fail:
        raise SystemExit('car checks failed: ' + ', '.join(fail))


if __name__ == '__main__':
    main()

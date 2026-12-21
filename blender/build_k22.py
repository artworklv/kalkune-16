"""Kalkūnes iela 22, the unfinished house of the site (house index 5, key '22'). build_k16.py loads this file and calls
it. Section 2h of AGENTS.md has the decisions.

Sources:
- The owner's package data/k22/ (AGENT.md, Kalkunes22_Atlas.pdf, source/geometry.py): a visual reconstruction from
  photos of the shell before its demolition. Wing A with 2 brick stair towers to the court, wing B with loggias to
  the court, the lower link J with a passage between them; empty openings, boarded openings at F1, open channels.
  blender/k22_geometry.py is its generator, changed for the place on the site.
- The airborne laser scan of LĢIA (tile 2443-42-21, tools/extract_ground.py, class 6): the roof outline. Wing A
  game x -76.85..-43.30, z 35.40..47.80 (the 2 stair towers 1.24 m out of its court face, 16 m apart); wing B
  x -84.40..-72.00, z -3.90..29.30; J (1.7 m lower roof) x -76.85..-72.00, z 29.30..35.40. The scan gives an angle of
  about 1 degree to house 16: the model uses 0, as for houses 18 and 14.
- OpenStreetMap way 716932383 ('Kalkūnes iela 22', abandoned apartments): the same L-shaped outline within 1 m.
  The roads: the track 716932385 (build_site.py TRACK_WT) runs past the street doors of B.

The frame of the house is the game frame (houses.js), as for houses 18 and 14. The heights of the package (0 = the
ground at the street doors, F1 +0.48) go up by DY (build_site.py `levels`: the ground of the scan at the 4 street
doors).
"""
import importlib.util, math, os
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, 'data', 'k22')
H = 5                                   # the index of the house in the game and in the server
NAME = 'Kalkūnes iela 22'


def _load_geometry():
    spec = importlib.util.spec_from_file_location('k22_geometry', os.path.join(ROOT, 'blender', 'k22_geometry.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


G = _load_geometry()
# Game height of the package level 0 (the ground at the street doors). build_site.py `levels` sets it from the laser
# scan; this value is for a check build without the other houses only.
DY = -0.79

LEVELS = ['B1', 'F1', 'F2', 'F3', 'F4', 'F5', 'AT']
CELL_Z = [round(G.zlev(f) - 0.23, 3) for f in range(1, 7)]    # package heights: B1 | F1 | ... | F5 | AT (attic, roof)
BLOCKS = ['N1', 'N2', 'N3', 'N4', 'N5']                     # A (u 0..16), A (16..32), B (0..16), B (16..32), J
STAIRS = (8, 24)                                            # u of the 2 stair halls of each wing

# the material of the package -> the material of the game
MATS = {'Silicate': 'k22_silicate', 'RainBrick': 'k22_rainbrick', 'WashedStone': 'k22_stone', 'Cast': 'k22_cast',
        'Foundation': 'k22_foundation', 'Weathered': 'k22_bitumen', 'Bitumen': 'k22_bitumen', 'Closure': 'k22_closure',
        'Flashing': 'galvanized'}
# materials of build_k16.py that this house uses (the hatches: lids, ladders, curb flashing)
K16_MATS = ('galvanized', 'metal_dark', 'drip')
# name: (texture key, uv tile (m), roughness, metallic, normal key, alpha), as MATDEF in build_k16.py. The tiles and
# the roughness of data/k22/textures/pbr.json.
MATDEF = {
    'k22_silicate': ('k22_silicate', (3.12, 2.4), 0.9, 0, 'k22_silicate_n', None),     # light calcium-silicate brick
    'k22_rainbrick': ('k22_rainbrick', (3.12, 2.4), 0.94, 0, 'k22_rainbrick_n', None),  # the same, with rain streaks
    'k22_stone': ('k22_stone', (1.72, 1.72), 0.88, 0, 'k22_stone_n', None),             # panels of washed stone chips
    'k22_cast': ('k22_cast', (2.0, 2.0), 0.92, 0, 'k22_cast_n', None),                  # slabs, flights, lintels
    'k22_foundation': ('k22_foundation', (2.0, 2.0), 0.92, 0, 'k22_cast_n', None),      # the basement walls
    'k22_closure': ('k22_closure', (2.0, 2.0), 0.91, 0, None, None),                    # the light infill at F1
    'k22_bitumen': ('k22_bitumen', (4.0, 4.0), 0.96, 0, 'k22_bitumen_n', None),         # the roofs and the caps
}
# The textures of the package (2048 x 1536 and 1536 x 1536 for the walls) as JPEG of this size for the game:
# (package file, texture key, size, tint)
TEXTURES = [
    ('Silicate_Color', 'k22_silicate', 1024, None),
    ('RainBrick_Color', 'k22_rainbrick', 1024, None),
    ('WashedStone_Color', 'k22_stone', 1024, None),
    ('Cast_Color', 'k22_cast', 512, None),
    ('Cast_Color', 'k22_foundation', 512, (0.90, 0.905, 0.89)),     # the darker foundation colour of the package
    ('Closure_Color', 'k22_closure', 512, None),
    ('Bitumen_Color', 'k22_bitumen', 512, None),
    ('Silicate_NormalGL', 'k22_silicate_n', 512, None),
    ('RainBrick_NormalGL', 'k22_rainbrick_n', 512, None),
    ('WashedStone_NormalGL', 'k22_stone_n', 512, None),
    ('Cast_NormalGL', 'k22_cast_n', 512, None),
    ('Bitumen_NormalGL', 'k22_bitumen_n', 512, None),
]
# Wall parts for the wall holes (liners, rebar) and the collapse rule of the server; a box of the package of another
# part is a slab, a step, a cap or a lining.
WALL_PARTS = {'EndWall', 'Structure', 'Partitions', 'Basement', 'Core', 'Ribbon', 'Recess', 'Pilaster', 'DeckCheeks',
              'Vents', 'Attic', 'Link', 'Passage', 'LinkHead'}


def textures(k, T):
    """The textures of the package (procedural from the photos, CC0 of the owner): smaller JPEG for the game."""
    np = k.np
    for src, key, size, tint in TEXTURES:
        _, px = k.load_pixels(os.path.join(PKG, 'textures', src + '.jpg'))
        px = px[..., :3].copy()
        if tint:
            px *= np.array(tint)[None, None, :]
        T[key] = k.save_image(key, np.clip(px, 0, 1), key.endswith('_n'), jpeg=size)


# ----------------------------------------------------------------------------- coordinates

def rect(w, u0, v0, u1, v1):
    """A rectangle of a wing (local u, v) -> game rectangle [x0, z0, x1, z1]."""
    X0, Y0, X1, Y1 = G.rect(w, u0, v0, u1, v1)
    return [round(X0, 3), round(-Y1, 3), round(X1, 3), round(-Y0, 3)]


def wing_rects():
    """The outer wall faces: A, B, J and the 4 stair towers (game rectangles)."""
    out = [rect('A', 0, 0, G.L, G.D), rect('B', 0, 0, G.L, G.D), rect('J', 0, 0, G.JS, G.JD)]
    for w in ('A', 'B'):
        out += [rect(w, c - 1.69, -1.24, c + 1.69, 0) for c in STAIRS]
    return out


def block_at(x, z):
    """Index of the block (BLOCKS) of a game point."""
    jx0, jz0, jx1, jz1 = rect('J', 0, 0, G.JS, G.JD)
    if jx0 < x < jx1 and jz0 < z < jz1:
        return 4
    if z > G.AZ0 - 2.0:                     # wing A with its stair towers (B ends 6.1 m before its court face)
        return 0 if x > G.AX0 - G.SA * 16 else 1
    return 2 if z < G.BZ0 + G.SB * 16 else 3


def level_at(h):
    """Index of the level (LEVELS) of a package height."""
    return sum(h >= c for c in CELL_Z)


# ----------------------------------------------------------------------------- build

STATE = {}


def build(k):
    """The boxes and the flights of the generator as faces of the static cells (STATE['geo']: object name -> Geo).
    A face that another box covers exactly (the opposite face of a neighbour) is not made."""
    faces = []          # (points in Blender world, material)
    for row in G.elements:
        verts, idx = G.block_mesh(row)
        mat = MATS[row[3]]
        for f in idx:
            faces.append(([(verts[i][0], verts[i][1], verts[i][2] + DY) for i in f], mat, row[2] != 'Grade'))
    # the pairs of equal axis-aligned faces with opposite normals are inside the walls: both go
    seen = defaultdict(list)
    for n, (pts, _, flat) in enumerate(faces):
        if not flat:
            continue
        key = tuple(sorted((round(p[0], 4), round(p[1], 4), round(p[2], 4)) for p in pts))
        seen[key].append(n)
    hidden = set()
    for ids in seen.values():
        if len(ids) == 2:
            hidden.update(ids)
    out = defaultdict(k.Geo)
    for n, (pts, mat, _) in enumerate(faces):
        if n in hidden:
            continue
        put(out, pts, mat)
    for s in G.stairs:
        verts, idx = G.stair_mesh(s)
        for f in idx:
            put(out, [(verts[i][0], verts[i][1], verts[i][2] + DY) for i in f], 'k22_cast')
    hatches(k, out)
    STATE['geo'] = dict(out)
    print('K22 boxes', len(G.elements), 'flights', len(G.stairs), 'faces', sum(len(g.F) for g in out.values()),
          'hidden pairs', len(hidden) // 2, 'frame y', DY)


def vside(w, s):
    """The edge of a rectangle of wing w on the side of s * v (s = 1 or -1), in Blender axes ('-x', '+x', '-y', '+y')."""
    x0, y0 = G.xy(w, 0, 0)
    x1, y1 = G.xy(w, 0, 1)
    dx, dy = (x1 - x0) * s, (y1 - y0) * s
    return ('+x' if dx > 0 else '-x') if abs(dx) > abs(dy) else ('+y' if dy > 0 else '-y')


def hatches(k, out):
    """The way to the roof of each stair hall (owner request): a ladder from the landing of F5 through the hatch of the
    attic floor (G.HATCH), and a ladder from the attic floor through the roof hatch with its curb (G.RHATCH, in front of
    the attic hatch toward the stair well). The rungs are on the -v edge of each opening (the side of the stair well):
    the climber faces the well and steps off forward. Each lid is hinged on its +v edge, behind the climber. The
    ladders are deco (no collision): deco__N<n>_F5 and deco__N<n>_AT."""
    at, cb = G.TOP + DY, G.CURB + DY
    rungs, hinge = {}, {}
    for w in ('A', 'B'):
        rungs[w], hinge[w] = vside(w, -1), vside(w, 1)
        for c in STAIRS:
            X, Y = G.xy(w, c, G.HATCH[2])
            cell = BLOCKS[block_at(X, -Y)]
            X0, Y0, X1, Y1 = G.rect(w, c + G.HATCH[0], G.HATCH[2], c + G.HATCH[1], G.HATCH[3])
            k.hatch_lid(f'door_{cell}_AT_hatch0', X0 + 0.01, X1 - 0.01, Y0 + 0.01, Y1 - 0.01, at - 0.04, at, hinge[w])
            k.ladder(out[f'deco__{cell}_F5'], X0, X1, Y0, Y1, rungs[w], G.zlev(5) + DY, at - 0.1, at - 0.05, H)
            X0, Y0, X1, Y1 = G.rect(w, c + G.RHATCH[0], G.RHATCH[2], c + G.RHATCH[1], G.RHATCH[3])
            o = G.CURB_T + 0.02
            k.hatch_lid(f'door_{cell}_RF_hatch0', X0 - o, X1 + o, Y0 - o, Y1 + o, cb, cb + 0.04, hinge[w], 105.0, 'galvanized')
            k.ladder(out[f'deco__{cell}_AT'], X0, X1, Y0, Y1, rungs[w], at, cb - 0.06, cb + 0.05, H)


def put(out, pts, mat):
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    cz = sum(p[2] for p in pts) / len(pts) - DY
    out[f'solid__{BLOCKS[block_at(cx, -cy)]}_{LEVELS[level_at(cz)]}'].poly(pts, mat)


def objects(k):
    """(object name, Geo): solid__N1_F2, ... (they collide) and the ladders deco__N1_F5, ... (no collision)."""
    return sorted(STATE['geo'].items())


# ----------------------------------------------------------------------------- site data for build_site.py

def doors():
    """The 4 street doors: (game x, z of the middle of the door, the direction out of the house (dx, dz))."""
    out = []
    for c in STAIRS:
        x0, z0, x1, z1 = rect('A', c - 0.045, -1.24, c + 1.245, -0.95)
        out.append(((x0 + x1) / 2, z0, (0.0, -1.0)))
    for c in STAIRS:
        x0, z0, x1, z1 = rect('B', c - 0.045, -1.24, c + 1.245, -0.95)
        out.append((x0, (z0 + z1) / 2, (-1.0, 0.0)))
    return out


def pads():
    """Game rectangles [x0, z0, x1, z1] in front of the street doors (3 m): the street level of the house."""
    out = []
    for x, z, (dx, dz) in doors():
        if dz:
            out.append([x - 1.0, z - 3.0, x + 1.0, z])
        else:
            out.append([x - 3.0, z - 1.0, x, z + 1.0])
    return out


def platform():
    """Game rectangles [x0, z0, x1, z1] where the ground is the street level of the house (build_site.py `levels`):
    the wings with 1.5 m round them, J with the 2 mouths of its passage."""
    ax0, az0, ax1, az1 = rect('A', 0, -1.24, G.L, G.D + 0.21)
    bx0, bz0, bx1, bz1 = rect('B', 0, -1.24, G.L, G.D + 0.21)
    jx0, jz0, jx1, jz1 = rect('J', 0, 0, G.JS, G.JD)
    return [[ax0 - 1.5, az0 - 1.5, ax1 + 1.5, az1 + 1.5], [bx0 - 1.5, bz0 - 1.5, bx1 + 1.5, bz1 + 1.5], [jx0 - 6.0, jz0, jx1 + 6.0, jz1]]


def ground_holes():
    """Game polygons [(x, z)] where the ground of the site is open: the house over its basement and the stair towers
    (their floor is at the level of the ground)."""
    return [[(x0, z0), (x1, z0), (x1, z1), (x0, z1)] for x0, z0, x1, z1 in wing_rects()]


def paths():
    """Game polylines and widths of the dirt paths from the track (build_site.py TRACK_WT) to the house (agent
    choices: the map has no path into the court). The street doors of B face the track; a drive goes from the track
    south of the court to the 2 street doors of A; a path goes through the passage of J and on to the track west of
    the house."""
    out = []
    da1, da2, db1, db2 = doors()
    for x, z, _ in (db1, db2):
        out.append(([(x - 0.2, z), (-92.5 if z > 12 else -88.5, z)], 2.0))
    cz = G.AZ0 - 1.24 - 3.0             # the drive in the court, 3 m in front of the towers of A
    out.append(([(-58.5, -11.0), (-58.5, cz)], 3.0))
    out.append(([(da2[0], cz), (da1[0], cz)], 2.5))
    for x, z, _ in (da1, da2):
        out.append(([(x, cz), (x, z - 0.2)], 2.0))
    jx0, jz0, jx1, jz1 = rect('J', 0, 0, G.JS, G.JD)
    mid = (jz0 + jz1) / 2
    out.append(([(da2[0], cz), (jx1 + 4.0, mid), (jx1 + 0.05, mid)], 2.0))
    out.append(([(jx0 - 0.05, mid), (jx0 - 6.0, mid), (-97.0, 33.5)], 2.0))
    return out


# ----------------------------------------------------------------------------- meta

def r3(v):
    return round(v, 3)


def walls():
    """Wall parts [x0, z0, x1, z1, thickness, bottom, top, brick] (game): the axis of each wall box of the generator;
    brick = 1 for calcium-silicate brick, 0 for a panel or concrete."""
    out = []
    for row in G.elements:
        if row[2] not in WALL_PARTS:
            continue
        X0, Y0, lo, X1, Y1, hi = row[4:10]
        dx, dz = X1 - X0, Y1 - Y0
        t, l = min(dx, dz), max(dx, dz)
        if t > 0.6 or l < 0.1 or hi - lo < 0.25:
            continue
        if dx >= dz:
            w = [X0, -(Y0 + Y1) / 2, X1, -(Y0 + Y1) / 2, dz]
        else:
            w = [(X0 + X1) / 2, -Y1, (X0 + X1) / 2, -Y0, dx]
        out.append([r3(v) for v in w] + [r3(lo + DY), r3(hi + DY), int(row[3] in ('Silicate', 'RainBrick'))])
    return out


def meta():
    """Data of the house for the game (k16_meta.json, key `k22`). Rectangles [x0, z0, x1, z1] and heights are game
    coordinates (the frame of the house is the game frame)."""
    y = lambda h: r3(h + DY)
    floors = {lvl: y(G.zlev(i)) for i, lvl in enumerate(LEVELS)}
    ceil = {lvl: y(G.zlev(i + 1) - G.T) for i, lvl in enumerate(LEVELS[:-1])}
    ceil['AT'] = y(G.ROOF - 0.16)
    halls = []
    wells = []
    for w in ('A', 'B'):
        for c in STAIRS:
            halls.append(rect(w, c - 1.42, -0.95, c + 1.42, 4.355))
            wells.append(rect(w, c - 1.42, 4.48, c - 0.18, 9.33) + [y(G.Z + 0.3)])
    streets = []
    for x, z, (dx, dz) in doors():
        streets.append([r3(x + dx * 9), r3(z + dz * 9), r3(math.atan2(dx, dz))])
    return dict(
        name=NAME, key='22',
        boxes=wing_rects(),
        blocks={b: r for b, r in zip(BLOCKS, [rect('A', 0, 0, 16, G.D), rect('A', 16, 0, G.L, G.D), rect('B', 0, 0, 16, G.D),
                                              rect('B', 16, 0, G.L, G.D), rect('J', 0, 0, G.JS, G.JD)])},
        wings=dict(A=rect('A', 0, 0, G.L, G.D), B=rect('B', 0, 0, G.L, G.D), J=rect('J', 0, 0, G.JS, G.JD)),
        ground=y(0.0), floors=floors, ceil=ceil,
        roof=y(G.ROOF + 0.045), top=y(G.ROOF + 0.17), link_roof=y(G.TOP + 0.445), slab=G.T,
        cells=dict(y=[y(c) for c in CELL_Z], levels=LEVELS, split=[r3(G.AX0 - G.SA * 16), r3(G.BZ0 + G.SB * 16), r3(G.AZ0 - 2.0)]),
        stairs=halls, wells=wells,
        walls=walls(),
        streets=streets,
        channels=[dict(id=o['id'], rect=[r3(o['x0']), r3(-o['y1']), r3(o['x1']), r3(-o['y0'])]) for o in G.holes],
    )


# ----------------------------------------------------------------------------- check build without the other houses

def _check(out_dir):
    import bpy, json
    from mathutils import Vector
    spec = importlib.util.spec_from_file_location('build_k16', os.path.join(ROOT, 'blender', 'build_k16.py'))
    k16 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k16)
    me = k16.K22
    k = __import__('types').SimpleNamespace(**vars(k16))
    k.clear_scene()
    coll = bpy.data.collections.new('K22')
    bpy.context.scene.collection.children.link(coll)
    T = {}
    me.textures(k, T)
    # the materials of this house only (make_materials reads MATDEF of build_k16.py)
    saved = k16.MATDEF
    k16.MATDEF = dict(me.MATDEF, **{m: saved[m] for m in K16_MATS})
    mats = k16.make_materials(T)
    k16.MATDEF = saved
    me.build(k)
    for name, g in me.objects(k):
        k.make_object(name, g, coll, mats)
    # the hatch lids: door objects at their hinge, as door_objects in build_k16.py
    lids = {}
    for name, g, hinge, angle, kind, fixed in k16.DOORS:
        lids[name] = k.make_object(name, g, coll, mats, hinge, {'open': angle, 'kind': kind, **({'fixed': 1} if fixed else {})})
        lids[name].rotation_euler[2] = k16.DOOR_TURN.get(name, 0.0)
    print('K22 hatch doors', sorted(lids))
    for z in k16.LADDERS:
        print('K22 ladder', z)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'k22_meta.json'), 'w', encoding='utf-8') as fh:
        json.dump(dict(k22=me.meta(), ladders=k16.LADDERS), fh, ensure_ascii=False)
    bpy.ops.export_scene.gltf(filepath=os.path.join(out_dir, 'k22.glb'), export_format='GLB', export_extras=True, export_yup=True)
    # a grass plane at the ground of the house
    bpy.ops.mesh.primitive_plane_add(size=160, location=(-64, -22, DY - 0.005))
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items] else 'BLENDER_EEVEE'
    scene.render.resolution_x, scene.render.resolution_y = 1600, 1000
    world = bpy.data.worlds.new('sky')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.62, 0.68, 0.76, 1)
    world.node_tree.nodes['Background'].inputs['Strength'].default_value = 1.0
    scene.world = world
    scene.view_settings.view_transform = 'AgX'
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
    sun.data.energy = 3.0
    sun.rotation_euler = (math.radians(55), 0, math.radians(-40))
    scene.collection.objects.link(sun)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.clip_end = 600
    centre = Vector((-64.0, -22.0, DY + 7.0))
    # Blender Y = -game z. Views: (camera game x, z, height above the ground, look-at game x, z, height, lens)
    views = {
        'court_se': (-22, -12, 8, -66, 24, 7, 24),       # the court from the south-east: A left, B right, J in the corner
        'court': (-50, 2, 2, -70, 32, 8, 20),             # A's towers and J's court portal from inside the court
        'north': (-60, 85, 10, -60, 40, 7, 30),            # the outer face of A (loggias)
        'west': (-125, 12, 10, -80, 14, 7, 30),            # the street doors of B and the track side
        'notch': (-98, 52, 4, -76, 32, 7, 26),             # the outer corner: J's openings, the end of A, the end of B
        'south': (-78, -50, 8, -78, 6, 7, 30),             # the far end of B
        'east': (-10, 41, 8, -50, 41, 7, 30),              # the end of A
        'top': (-30, -50, 70, -64, 22, 0, 30),
        'hatch': (-50.3, 35.2, 18.6, -51.7, 38.0, 15.2, 22),   # the roof hatch of stair A1, the lids open (after the export)
        'hatch_down': (-50.6, 37.8, 18.2, -51.75, 37.8, 13.6, 20),   # down through the roof hatch of A1: the ladder
    }
    for name, (cx, cz, ch, tx, tz, th, lens) in views.items():
        if name.startswith('hatch'):
            for n, ob in lids.items():
                ob.rotation_euler[0] = ob['open']
        cam.location = Vector((cx, -cz, DY + ch))
        cam.data.lens = lens
        cam.rotation_euler = (Vector((tx, -tz, DY + th)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
        scene.render.filepath = os.path.join(out_dir, f'k22_{name}.png')
        bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    import sys
    _check(sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/k22_check')

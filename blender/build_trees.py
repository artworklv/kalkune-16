"""Billboard trees of the site (web/src/trees.js): 6 kinds of trees, a lilac bush and a white willow of late October in Latvia, modelled here with
random branches and leaf cards (no downloaded model) and rendered from the side into one atlas with alpha.

  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P blender/build_trees.py

Writes web/public/trees/trees.png (RGBA, 3 columns x 3 rows of tiles of 512 x 1024 px, 1536 x 3072 px; v = 0 at the
bottom) and web/public/trees/trees.json:
  {size: [1536, 3072], kinds: {name: {uv: [u0, v0, u1, v1], w, h, trunk}}}
`uv` is the rectangle of the tree in the atlas: v0 is the foot of the trunk, the middle of u0..u1 is the axis of the
trunk. `w` and `h` are the width and the height of this rectangle in metres, `trunk` is the radius of the trunk at
the ground (the collision of trees.js; the radius of KINDS × the width scale of `fit`). The order of `kinds` is the
kind index of k16_meta.json `trees` (build_site.py `place_trees`) and of the tiles of the territory (build_town.py):
a new kind goes to the end of KINDS.

The tile has the colour of a grey sky light (0.8) and a soft key light from the front and above: the game lights the
cards again (trees.js), so the tile has only a mild shading. Around each tree the colour spreads into the transparent
pixels (`bleed`): the mipmaps have no dark fringe. Each kind has its own random numbers (seed `tree:<kind>`).
Do not save preferences."""
import json
import math
import os
import struct
import zlib

import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'web', 'public', 'trees')
TW, TH, COLS, ROWS = 512, 1024, 3, 3      # tile and atlas layout
BASE_PX = 8                               # the foot of the trunk: pixels above the bottom of its tile
SAMPLES = 48

# name: height, width (m), trunk radius at the ground (m), and the look (late October)
KINDS = {
    'birch': dict(h=16.0, w=7.0, trunk=0.14),
    'linden': dict(h=15.0, w=9.0, trunk=0.22),
    'maple': dict(h=12.0, w=9.0, trunk=0.18),
    'rowan': dict(h=7.0, w=5.0, trunk=0.08),
    'spruce': dict(h=20.0, w=7.0, trunk=0.20),
    'pine': dict(h=18.0, w=8.0, trunk=0.18),
    'lilac': dict(h=2.7, w=3.3, trunk=0.05),      # a bush of many stems, still green in late October
    'willow': dict(h=14.0, w=13.0, trunk=0.30),     # the white willows of the park behind house 16 (build_park.py)
}

# Deciduous kinds: crown base (part of h), the height of the widest crown (part of the crown), primary branches, their
# angle from the vertical (deg), bend, up tendency of the 3 orders, twigs, leaves kept (late October), leaf colours,
# bark colours (trunk, twigs), stems.
DECIDUOUS = {
    'birch': dict(base=0.30, widest=0.40, n1=34, a1=(28, 48), bend=0.06, up=(0.06, -0.02, -0.30), n2=(5, 8), n3=(4, 6),
                  keep=0.40, leaf=0.19, leaves=('#d8b440', '#c9a531', '#e3c65c', '#a89a3a', '#bf9228'),
                  bark=('#e6e3da', '#4a3530'), marks='#2b2826', stems=1),
    'linden': dict(base=0.25, widest=0.42, n1=30, a1=(45, 65), bend=0.05, up=(0.05, 0.02, -0.05), n2=(6, 9), n3=(4, 6),
                   keep=0.30, leaf=0.22, leaves=('#c9a03a', '#b8902e', '#a5923a', '#d4b04a', '#9b7a2a'),
                   bark=('#4d443c', '#3f3630'), marks=None, stems=1),
    'maple': dict(base=0.25, widest=0.48, n1=26, a1=(38, 58), bend=0.07, up=(0.05, 0.03, 0.0), n2=(6, 9), n3=(4, 6),
                  keep=0.50, leaf=0.22, leaves=('#c8552a', '#d8782e', '#b23a20', '#d9a035', '#a8421e'),
                  bark=('#514843', '#433a35'), marks=None, stems=1),
    'rowan': dict(base=0.22, widest=0.55, n1=18, a1=(30, 50), bend=0.08, up=(0.05, 0.04, 0.02), n2=(5, 8), n3=(4, 6),
                  keep=0.30, leaf=0.17, leaves=('#c4692a', '#cf8a30', '#9e3a1e', '#8c8434', '#b5552a'),
                  bark=('#6f675e', '#5a4f47'), marks=None, stems=3, berries='#b8241c'),
    'lilac': dict(base=0.10, widest=0.50, n1=56, a1=(25, 60), bend=0.10, up=(0.04, 0.03, 0.0), n2=(4, 7), n3=(3, 5),
                  keep=0.80, leaf=0.075, leaves=('#4c6b34', '#587a3b', '#3f5a2c', '#6d8440', '#8a8a3c'),
                  bark=('#6a6056', '#5a5048'), marks=None, stems=8, lean=(8, 38)),
    # Salix alba in late October (85% of the leaves stay, as the willows of the pond): a wide crown of several stems,
    # the twigs hang (the up tendency of the 3rd order is negative), narrow grey-green leaves with some yellow.
    'willow': dict(base=0.18, widest=0.45, n1=28, a1=(40, 70), bend=0.10, up=(0.03, -0.25, -0.65), n2=(6, 9), n3=(5, 8),
                   keep=0.85, leaf=0.15, leaves=('#8a9a4a', '#a3ad5c', '#b9b36a', '#c9bb55', '#7f8e49'),
                   bark=('#6b6257', '#5a524a'), marks=None, stems=3),
}
CONIFER = {
    'spruce': dict(leaves=('#2f4a2c', '#26402a', '#38553a', '#2b4528'), bark=('#4e3e33', '#4e3e33')),
    'pine': dict(leaves=('#3c5a34', '#34502d', '#48663c', '#30482b'), bark=('#6b5446', '#b8703a')),
}


def lin(hexc):
    """'#rrggbb' -> linear RGB (the colour attribute of Blender is linear)."""
    c = np.array([int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)])
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def unit(v):
    return v / max(np.linalg.norm(v), 1e-9)


def basis(d):
    """Two unit vectors perpendicular to d and to each other."""
    a = np.array([1.0, 0, 0]) if abs(d[0]) < 0.9 else np.array([0, 1.0, 0])
    e1 = unit(np.cross(d, a))
    return e1, np.cross(d, e1)


def turn(d, a, phi):
    """The direction at angle a (rad) from d, at azimuth phi round d."""
    e1, e2 = basis(d)
    return unit(math.cos(a) * d + math.sin(a) * (math.cos(phi) * e1 + math.sin(phi) * e2))


class Mesh:
    """Vertices, faces and vertex colours (linear RGB) of one tree."""

    def __init__(self):
        self.V, self.F, self.C = [], [], []

    def prism(self, p0, p1, r0, r1, c0, c1, sides=5):
        d = unit(p1 - p0)
        e1, e2 = basis(d)
        b = len(self.V)
        for p, r, c in ((p0, r0, c0), (p1, r1, c1)):
            for i in range(sides):
                a = 2 * math.pi * i / sides
                self.V.append(p + r * (math.cos(a) * e1 + math.sin(a) * e2))
                self.C.append(c)
        for i in range(sides):
            j = (i + 1) % sides
            self.F.append((b + i, b + j, b + sides + j, b + sides + i))

    def card(self, c, u, v, a, b, col):
        """A diamond: centre c, half axes a along u and b along v."""
        n = len(self.V)
        self.V += [c + a * u, c + b * v, c - a * u, c - b * v]
        self.C += [col] * 4
        self.F.append((n, n + 1, n + 2, n + 3))


def grow(m, p, d, L, r0, r1, nseg, bend, up, rng, colour):
    """A branch from p along d (bending at random, with an up tendency); colour(t) -> linear RGB. Returns its points
    and radii."""
    pts, ds = [np.array(p, float)], []
    for _ in range(nseg):
        d = unit(d + rng.normal(0, bend, 3) + np.array([0, 0, up]))
        ds.append(d)
        pts.append(pts[-1] + d * (L / nseg))
    rs = np.linspace(r0, r1, nseg + 1)
    for i in range(nseg):
        m.prism(pts[i], pts[i + 1], rs[i], rs[i + 1], colour(i / nseg), colour((i + 1) / nseg), 5 if r0 > 0.03 else 3)
    return pts, rs, ds


def along(pts, t):
    """Point and segment index at part t of a polyline (equal segments)."""
    f = t * (len(pts) - 1)
    i = min(int(f), len(pts) - 2)
    return pts[i] + (pts[i + 1] - pts[i]) * (f - i), i


def pick(rng, cols):
    c = lin(cols[rng.integers(len(cols))]) * rng.uniform(0.82, 1.12)
    return np.clip(c, 0, 1)


def rand_card(rng):
    u = unit(rng.normal(size=3))
    v = unit(np.cross(u, unit(rng.normal(size=3))))
    return u, v


def deciduous(kind, rng):
    K, S = KINDS[kind], DECIDUOUS[kind]
    H, R = K['h'], K['w'] / 2
    m = Mesh()
    bark, twig = lin(S['bark'][0]), lin(S['bark'][1])
    marks = lin(S['marks']) if S['marks'] else None

    def trunk_col(t):
        if marks is not None and rng.random() < 0.22 and t < 0.8:
            return marks
        return bark * rng.uniform(0.9, 1.05)

    crown0 = S['base'] * H
    smax = S['widest']
    q = math.log(0.5) / math.log(smax)
    env = lambda s: max(0.0, math.sin(math.pi * min(1.0, max(0.0, s)) ** q)) ** 0.7
    stems = []
    for k in range(S['stems']):
        lean = 0.0 if S['stems'] == 1 else math.radians(rng.uniform(*S.get('lean', (7, 15))))
        d = turn(np.array([0, 0, 1.0]), lean, 2 * math.pi * k / S['stems'] + rng.uniform(-0.4, 0.4))
        r0 = K['trunk'] * (1.0 if S['stems'] == 1 else 0.7)
        stems.append(grow(m, (0, 0, -0.2), d, H * 0.92, r0, 0.025, 48 if marks is not None else 16, 0.012, 0.015, rng, trunk_col))
    leaf_cols = S['leaves']

    def leaves_on(pts, t0, n_per):
        for i in range(1, len(pts)):
            if (i / (len(pts) - 1)) < t0:
                continue
            for _ in range(n_per):
                if rng.random() > S['keep']:
                    continue
                c = pts[i] + rng.normal(0, 0.09, 3)
                u, v = rand_card(rng)
                s = S['leaf'] * rng.uniform(0.7, 1.2)
                m.card(c, u, v, s, s * 0.6, pick(rng, leaf_cols))

    for si, (tp, tr, _) in enumerate(stems):
        n1 = S['n1'] // len(stems)
        for j in range(n1):
            t = (crown0 / H) + (0.96 - crown0 / H) * (j + rng.uniform(0, 1)) / n1
            p, i = along(tp, t)
            s = (p[2] - crown0) / (H - crown0)
            reach = R * env(s) * rng.uniform(0.78, 1.05) + 0.3
            a = math.radians(rng.uniform(*S['a1'])) * (1.0 - 0.45 * max(0.0, s - 0.6))
            phi = j * 2.39996 + si * 1.3 + rng.uniform(-0.3, 0.3)
            d = turn(np.array([0, 0, 1.0]), a, phi)
            L = min(reach / max(math.sin(a), 0.35), H - p[2] + 1.0)
            r = tr[i] * 0.55
            pts1, rs1, ds1 = grow(m, p, d, L, r, 0.012, 6, S['bend'], S['up'][0], rng, lambda t: twig)
            for _ in range(rng.integers(*S['n2'])):
                t2 = rng.uniform(0.2, 1.0)
                p2, i2 = along(pts1, t2)
                d2 = turn(ds1[i2], math.radians(rng.uniform(30, 55)), rng.uniform(0, 2 * math.pi))
                L2 = L * 0.45 * (1 - 0.5 * t2) + 0.25
                pts2, _, ds2 = grow(m, p2, d2, L2, rs1[i2] * 0.6, 0.006, 4, S['bend'] * 1.5, S['up'][1], rng, lambda t: twig)
                for _ in range(rng.integers(*S['n3'])):
                    t3 = rng.uniform(0.25, 1.0)
                    p3, i3 = along(pts2, t3)
                    d3 = turn(ds2[i3], math.radians(rng.uniform(30, 60)), rng.uniform(0, 2 * math.pi))
                    L3 = L2 * 0.5 + 0.15
                    pts3, _, _ = grow(m, p3, d3, L3, 0.012, 0.005, 3, S['bend'] * 2, S['up'][2], rng, lambda t: twig)
                    leaves_on(pts3, 0.2, 5)
                    if S.get('berries') and rng.random() < 0.35:
                        for _ in range(9):
                            u, v = rand_card(rng)
                            m.card(pts3[-1] + rng.normal(0, 0.06, 3), u, v, 0.045, 0.045, pick(rng, (S['berries'],)))
                leaves_on(pts2, 0.5, 3)
            leaves_on(pts1, 0.6, 2)
        leaves_on(tp, 0.9, 6)
    return m


def spruce(rng):
    K, S = KINDS['spruce'], CONIFER['spruce']
    H, R = K['h'], K['w'] / 2
    m = Mesh()
    bark = lin(S['bark'][0])
    tp, tr, _ = grow(m, (0, 0, -0.2), np.array([0, 0, 1.0]), H + 0.2, K['trunk'], 0.012, 22, 0.004, 0.0, rng, lambda t: bark)

    def needles(pts, n_per, size):
        for i in range(1, len(pts)):
            for _ in range(n_per):
                c = pts[i] + rng.normal(0, 0.07, 3)
                u, v = rand_card(rng)
                m.card(c, u, v, size, size * 0.35, pick(rng, S['leaves']))

    z, whorl = 1.4, 0.0
    while z < H - 0.3:
        s = (z - 1.4) / (H - 1.4)
        reach = R * (1 - s) ** 0.95 * rng.uniform(0.85, 1.05) + 0.25
        p, i = along(tp, (z + 0.2) / (H + 0.2))
        whorl += 0.7
        for k in range(5):
            phi = whorl + k * 2 * math.pi / 5 + rng.uniform(-0.25, 0.25)
            a = math.radians(102 - 34 * s + rng.uniform(-5, 5))
            d = turn(np.array([0, 0, 1.0]), a, phi)
            pts, rs, ds = grow(m, p, d, reach, 0.045 * (1 - s) + 0.012, 0.005, 5, 0.04, 0.06, rng, lambda t: bark)
            needles(pts, 4, 0.16)
            side = 1
            for t in np.arange(0.15, 0.96, max(0.12, 0.25 / reach)):
                p2, i2 = along(pts, t)
                h = unit(np.array([ds[i2][0], ds[i2][1], 0.0]) + 1e-6)
                sideways = unit(np.cross(np.array([0, 0, 1.0]), h)) * side
                side = -side
                d2 = unit(0.55 * h + 0.8 * sideways + np.array([0, 0, -0.35]))
                L2 = 0.45 * reach * (1 - t) + 0.18
                pts2, _, _ = grow(m, p2, d2, L2, 0.006, 0.003, 3, 0.08, -0.12, rng, lambda t: bark)
                needles(pts2, 3, 0.14)
        z += 0.34 * rng.uniform(0.8, 1.2)
    # the leader
    needles([tp[-1] + np.array([0, 0, -0.1 * k]) for k in range(6)], 3, 0.13)
    return m


def pine(rng):
    K, S = KINDS['pine'], CONIFER['pine']
    H, R = K['h'], K['w'] / 2
    m = Mesh()
    low, high = lin(S['bark'][0]), lin(S['bark'][1])
    tcol = lambda t: (low if t < 0.45 else high) * rng.uniform(0.9, 1.05)
    tp, tr, _ = grow(m, (0, 0, -0.2), np.array([0, 0, 1.0]), H * 0.97, K['trunk'], 0.02, 20, 0.03, 0.02, rng, tcol)

    def tuft(c, r, n):
        for _ in range(n):
            u, v = rand_card(rng)
            m.card(c + rng.normal(0, r, 3) * np.array([1, 1, 0.55]), u, v, 0.26, 0.1, pick(rng, S['leaves']))

    crown0 = 0.55 * H
    for j in range(5):         # dead stubs on the bare trunk
        p, i = along(tp, rng.uniform(0.25, 0.5))
        grow(m, p, turn(np.array([0, 0, 1.0]), math.radians(rng.uniform(70, 100)), rng.uniform(0, 2 * math.pi)),
             rng.uniform(0.3, 0.8), tr[i] * 0.25, 0.01, 2, 0.05, 0.0, rng, lambda t: low * 0.8)
    n1 = 26
    for j in range(n1):
        t = crown0 / H + (0.97 - crown0 / H) * (j + rng.uniform(0, 1)) / n1
        p, i = along(tp, t)
        s = (p[2] - crown0) / (H - crown0)
        reach = R * max(0.15, 1 - ((s - 0.4) / 0.65) ** 2) * rng.uniform(0.7, 1.05)
        a = math.radians(rng.uniform(55, 80) - 25 * s)
        d = turn(np.array([0, 0, 1.0]), a, j * 2.39996 + rng.uniform(-0.4, 0.4))
        L = reach / max(math.sin(a), 0.4)
        pts, rs, ds = grow(m, p, d, L, tr[i] * 0.45, 0.02, 5, 0.12, 0.03, rng, lambda t: high * 0.8)
        for _ in range(rng.integers(4, 8)):
            t2 = rng.uniform(0.3, 1.0)
            p2, i2 = along(pts, t2)
            d2 = turn(ds[i2], math.radians(rng.uniform(30, 60)), rng.uniform(0, 2 * math.pi))
            pts2, _, _ = grow(m, p2, d2, 0.4 * L * (1 - 0.4 * t2) + 0.3, rs[i2] * 0.6, 0.012, 3, 0.15, 0.08, rng, lambda t: high * 0.7)
            tuft(pts2[-1], 0.35, 40)
            tuft(pts2[len(pts2) // 2], 0.25, 16)
        tuft(pts[-1], 0.4, 44)
    tuft(tp[-1], 0.35, 40)
    return m


def fit(m, K):
    """Scales the tree to the height and the width of its kind (the width of the crown without the 2% of the leaves
    farthest out). Returns the largest distance of a vertex from the axis and the horizontal scale."""
    V = np.array(m.V)
    r = np.hypot(V[:, 0], V[:, 1])
    sxy = K['w'] / 2 / np.percentile(r, 98)
    V[:, :2] *= sxy
    V[:, 2] *= K['h'] / V[:, 2].max()
    m.V = V
    return float(r.max() * sxy), float(sxy)


def to_blender(name, m):
    me = bpy.data.meshes.new(name)
    me.from_pydata(m.V.tolist(), [], m.F)
    col = me.color_attributes.new('Col', 'FLOAT_COLOR', 'POINT')
    C = np.ones((len(m.C), 4), np.float32)
    C[:, :3] = np.array(m.C)
    col.data.foreach_set('color', C.ravel())
    mat = bpy.data.materials.get('tree')
    if mat is None:
        mat = bpy.data.materials.new('tree')
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
        vc = nt.nodes.new('ShaderNodeVertexColor')
        vc.layer_name = 'Col'
        nt.links.new(vc.outputs['Color'], bsdf.inputs['Base Color'])
        bsdf.inputs['Roughness'].default_value = 0.8
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def setup_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    sc = bpy.context.scene
    try:
        sc.render.engine = 'BLENDER_EEVEE'
    except TypeError:
        sc.render.engine = 'BLENDER_EEVEE_NEXT'
    sc.eevee.taa_render_samples = SAMPLES
    sc.render.resolution_x, sc.render.resolution_y = TW, TH
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = True
    sc.render.filter_size = 1.0
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGBA'
    sc.render.image_settings.color_depth = '8'
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'None'
    if sc.world is None:
        sc.world = bpy.data.worlds.new('World')
    w = sc.world
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == 'BACKGROUND')
    bg.inputs['Color'].default_value = (0.8, 0.8, 0.8, 1)
    bg.inputs['Strength'].default_value = 0.75
    sun = bpy.data.objects.new('key', bpy.data.lights.new('key', 'SUN'))
    sun.data.energy = 1.4
    sun.data.angle = math.radians(25)
    sun.rotation_euler = (math.radians(50), 0, math.radians(-20))
    sc.collection.objects.link(sun)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    cam.data.type = 'ORTHO'
    cam.data.clip_end = 300
    cam.rotation_euler = (math.radians(90), 0, 0)
    sc.collection.objects.link(cam)
    sc.camera = cam
    return sc, cam


def bleed(rgba, steps=8):
    """Spreads the colour of the visible pixels into the transparent pixels round them (steps), then the mean colour
    of the tree into the rest: the mipmaps get no dark fringe. Straight alpha, row 0 = bottom."""
    a = rgba[..., 3]
    have = a > 1 / 255
    col = rgba[..., :3] * have[..., None]
    w = have.astype(np.float32)
    mean = (col.sum((0, 1)) / max(w.sum(), 1))
    for _ in range(steps):
        sc = np.zeros_like(col)
        sw = np.zeros_like(w)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            sc += np.roll(np.roll(col * w[..., None], dy, 0), dx, 1)
            sw += np.roll(np.roll(w, dy, 0), dx, 1)
        new = (~have) & (sw > 0)
        col[new] = sc[new] / sw[new][:, None]
        w = np.where(new, 1.0, w).astype(np.float32)
        have = have | new
    col[~have] = mean
    out = rgba.copy()
    out[..., :3] = col
    return out


def write_png(path, rgba):
    """RGBA floats (row 0 = bottom) -> 8-bit PNG."""
    h, w = rgba.shape[:2]
    px = np.round(np.clip(rgba[::-1], 0, 1) * 255).astype(np.uint8)
    data = b''.join(b'\x00' + px[y].tobytes() for y in range(h))

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))

    with open(path, 'wb') as fh:
        fh.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
                 + chunk(b'IDAT', zlib.compress(data, 9)) + chunk(b'IEND', b''))


def render_tile(sc, cam, ob, kind, reach):
    """The tree from the side (looking along +Y): RGBA floats (TH, TW, 4), row 0 = bottom, and pixels per metre.
    `reach` = the largest distance of the tree from its axis: the tile holds the tree in each turn."""
    K = KINDS[kind]
    B = max(2 * reach * 1.03, (K['h'] + 0.3) * 1.03 / 2)      # the tile is B x 2B metres
    ppm = TH / (2 * B)
    cam.data.ortho_scale = 2 * B
    cam.location = (0, -80, B - BASE_PX / ppm)
    for o in sc.objects:
        if o.type == 'MESH':
            o.hide_render = o is not ob
    path = os.path.join(bpy.app.tempdir or '/tmp', f'k16_tree_{kind}.png')
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path)
    px = np.empty(TW * TH * 4, np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    return px.reshape(TH, TW, 4), ppm


LINE_W, LINE_H, LINE_PX = 64.0, 20.0, 32       # the tree line of the far layer (build_town.py): metres per repeat, height, px/m


def treeline(sc, cam):
    """A row of 14 random trees over LINE_W metres, 16-20 m high, tileable along u, rendered as the kinds: RGBA
    floats (LINE_H * LINE_PX, LINE_W * LINE_PX, 4), row 0 = bottom."""
    rng = np.random.default_rng(zlib.crc32(b'tree:line'))
    table = (('spruce', .35), ('pine', .25), ('birch', .30), ('linden', .10))
    obs = []
    for n in range(14):
        r, acc, kind = rng.random(), 0.0, table[-1][0]
        for kd, w in table:
            acc += w
            if r <= acc:
                kind = kd
                break
        m = spruce(rng) if kind == 'spruce' else pine(rng) if kind == 'pine' else deciduous(kind, rng)
        K = dict(KINDS[kind], h=rng.uniform(16.0, 20.0))
        K['w'] = K['h'] * KINDS[kind]['w'] / KINDS[kind]['h']
        fit(m, K)
        x = (n + rng.uniform(0.1, 0.9)) * LINE_W / 14
        y = rng.uniform(-2, 2)                   # one depth for the tree and its wrap copies: the same overlap at both edges
        for dx in (-LINE_W, 0.0, LINE_W):        # the trees near the edges wrap: the strip repeats without a seam
            if -12 < x + dx < LINE_W + 12:
                ob = to_blender(f'line_{n}_{int(dx)}', m)
                ob.location = (x + dx, y, 0)
                obs.append(ob)
    W, H = int(LINE_W * LINE_PX), int(LINE_H * LINE_PX)
    sc.render.resolution_x, sc.render.resolution_y = W, H
    cam.data.ortho_scale = LINE_W
    cam.location = (LINE_W / 2, -80, LINE_H / 2 - BASE_PX / LINE_PX)
    for o in sc.objects:
        if o.type == 'MESH':
            o.hide_render = o not in obs
    path = os.path.join(bpy.app.tempdir or '/tmp', 'k16_treeline.png')
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path)
    px = np.empty(W * H * 4, np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    sc.render.resolution_x, sc.render.resolution_y = TW, TH
    return px.reshape(H, W, 4)


def main():
    sc, cam = setup_scene()
    os.makedirs(OUT, exist_ok=True)
    atlas = np.zeros((TH * ROWS, TW * COLS, 4), np.float32)
    meta = {}
    for n, kind in enumerate(KINDS):
        rng = np.random.default_rng(zlib.crc32(f'tree:{kind}'.encode()))
        m = spruce(rng) if kind == 'spruce' else pine(rng) if kind == 'pine' else deciduous(kind, rng)
        reach, sxy = fit(m, KINDS[kind])
        ob = to_blender(f'tree_{kind}', m)
        tile, ppm = render_tile(sc, cam, ob, kind, reach)
        print(f'tree {kind}: {len(m.F)} faces, {ppm:.1f} px/m, width scale {sxy:.2f}')
        solid = tile[..., 3] > 0.5
        rows, cols = np.nonzero(solid)
        half = float(np.max(np.abs(cols + 0.5 - TW / 2))) + 1.0
        top = float(rows.max()) + 1.0
        col, row = n % COLS, ROWS - 1 - n // COLS          # the first COLS kinds in the upper row
        x0, y0 = col * TW, row * TH
        atlas[y0:y0 + TH, x0:x0 + TW] = bleed(tile)
        A = (TW * COLS, TH * ROWS)
        meta[kind] = dict(uv=[round((x0 + TW / 2 - half) / A[0], 5), round((y0 + BASE_PX) / A[1], 5),
                              round((x0 + TW / 2 + half) / A[0], 5), round((y0 + top) / A[1], 5)],
                          w=round(2 * half / ppm, 3), h=round((top - BASE_PX) / ppm, 3), trunk=round(KINDS[kind]['trunk'] * sxy, 3))
    write_png(os.path.join(OUT, 'trees.png'), atlas)
    if os.environ.get('TREES_PREVIEW'):        # a check by eye: the atlas over a grey sky
        a = atlas[..., 3:]
        write_png(os.environ['TREES_PREVIEW'], np.concatenate([atlas[..., :3] * a + np.array([0.62, 0.66, 0.7]) * (1 - a), np.ones_like(a)], 2))
    line = bleed(treeline(sc, cam))
    write_png(os.path.join(OUT, 'treeline.png'), line)
    print(f'treeline: {line.shape[1]} x {line.shape[0]} px, {LINE_W} m per repeat, {LINE_H} m high')
    with open(os.path.join(OUT, 'trees.json'), 'w', encoding='utf-8') as fh:
        json.dump(dict(size=[TW * COLS, TH * ROWS], kinds=meta,
                       treeline=dict(file='treeline.png', size=[line.shape[1], line.shape[0]], w=LINE_W, h=LINE_H)), fh, indent=1)
    print('trees:', json.dumps(meta))


if __name__ == '__main__':
    main()

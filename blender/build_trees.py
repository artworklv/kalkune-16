"""The trees of the game (web/src/trees.js): 6 kinds of trees, a lilac bush, a white willow and the 8 plants of the sands
(build_sands.py) of late October in Latvia, modelled here with random branches and cards of twigs (no downloaded model; the bark is Poly Haven, CC0).

  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P blender/build_trees.py
  tools/pack_glb.sh trees.glb

A tree has two forms, made from one model:
- near: a mesh of the stem and the branches (2 levels) and cards that turn to the eye, each with the picture of a twig;
- far: one card with a picture of the whole tree from the nearest of VIEWS directions (the impostor).

Writes
- data/glb/trees.glb: 3 quads that carry the textures: `k16_tree_leaf` (the twigs: LEAF_COLS kinds side by side, a row for
  each of VARIANTS, then the next LEAF_COLS kinds below), `k16_tree_bark` (a column for each kind; colour and normal), `k16_tree_impostor` (IMP_COLS x IMP_ROWS
  tiles; colour, and a normal map with the shade of the crown in its blue channel);
- web/public/trees/trees.bin: the geometry (little-endian, game axes: y up, metres). A card is 16 floats: centre, size,
  U, roll, V, facing, normal, shade + 2 x variant. A bark vertex is 12 floats: position, normal, direction of the
  branch, u round the branch, v along it, tint; its indices are uint32;
- web/public/trees/trees.json: {kinds: {name: {w, h, trunk, crown: {y, r}, imp: {b, foot}, cards: {at, n}, bark: [{v, nv,
  i, ni}, ...], tint}}, treeline}. `at`, `v`, `i` are byte offsets, `trunk` is the radius of the collision, `imp.b` the
  width of an impostor tile (its height is 2 x b), `imp.foot` the ground above the bottom of the tile;
- web/public/trees/treeline.png: the tree line of the far layer (build_town.py --parts takes it).

The order of `kinds` is the kind index of k16_meta.json `trees` (build_site.py `place_trees`) and of the tiles of the
territory (build_town.py): a new kind goes to the end of KINDS. `w`, `h` and `trunk` of KINDS are a contract with these
files: the model is scaled to them (`fit`).

`pose` is the numpy twin of the card shader of trees.js: the impostor shows the same tree as the cards.
Each kind has its own random numbers (seed `tree:<kind>`). TREES_PREVIEW=<png> writes a check picture; TREES_ONLY=<kind,…>
makes only these kinds and no output. Do not save preferences."""
import json
import math
import os
import struct
import zlib

import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'web', 'public', 'trees')
GLB = os.path.join(ROOT, 'data', 'glb', 'trees.glb')
PHOTOS = os.path.join(ROOT, 'data', 'polyhaven', 'textures')
SAMPLES = 64
LEAF_PX, VARIANTS, LEAF_COLS = 512, 4, 8  # a tile of the twig atlas; no atlas is larger than 4096 px
LEAF_SHARE = (1.0, 0.9, 0.8, 0.65)        # the leaves of each variant
BARK_W, BARK_H, GUTTER = 256, 1024, 8     # a column of the bark atlas: 240 px of the photo and its wrapped edges
IMP_W, IMP_H, VIEWS = 256, 512, 8         # a tile of the impostor atlas
IMP_COLS, IMP_ROWS = 16, 8
FOOT_PX = 4                               # the ground: pixels above the bottom of an impostor tile
LEAF_SCALE = 1.5                          # the leaves are larger than in nature: a twig of a card stands for several
CURVE = 0.35                              # the corners of a card lean outward (trees.js: the same number)

# name: height, width (m), trunk radius at the ground (m): the size of the trees that the site and the tiles place
KINDS = {
    'birch': dict(h=16.003, w=7.463, trunk=0.112),
    'linden': dict(h=14.991, w=10.453, trunk=0.195),
    'maple': dict(h=11.989, w=9.642, trunk=0.169),
    'rowan': dict(h=7.002, w=5.248, trunk=0.057),
    'spruce': dict(h=19.99, w=9.209, trunk=0.227),
    'pine': dict(h=17.971, w=8.767, trunk=0.159),
    'lilac': dict(h=2.7, w=4.106, trunk=0.036),      # a bush of many stems, still green in late October
    'willow': dict(h=13.979, w=12.957, trunk=0.284),     # the white willows of the park behind house 16 (build_park.py)
    # the sands (build_sands.py), after the panoramas of the place
    'sallow': dict(h=4.2, w=4.4, trunk=0.045),           # Salix caprea: a round grey-green bush of many stems
    'buckthorn': dict(h=3.0, w=3.0, trunk=0.040),        # Hippophae: silver leaves, orange berries round the shoots
    'boxelder': dict(h=8.0, w=6.6, trunk=0.110),         # Acer negundo: several leaning stems, yellow-green
    'aspen': dict(h=11.0, w=4.6, trunk=0.090),           # Populus tremula: a slim pale stem, yellow
    'cherry': dict(h=6.4, w=5.2, trunk=0.080),           # Prunus padus: copper and red leaves, low boughs
    'pinelet': dict(h=4.0, w=2.6, trunk=0.050),          # a young pine with boughs down to the ground
    'briar': dict(h=1.7, w=2.3, trunk=0.015),            # Rosa: arching stems, red hips
    'wormwood': dict(h=1.25, w=0.95, trunk=0.008),       # Artemisia and Tanacetum: dry brown stalks
}
N_LEAF_ROWS = VARIANTS * -(-len(KINDS) // LEAF_COLS)

# Deciduous kinds: crown base (part of h), the height of the widest crown (part of the crown), primary branches, their
# angle from the vertical (deg), bend, up tendency of the 2 orders, stems.
# The twig card: `leaf` = (outline, length in nature, leaves of variant 0), the part of green leaves, colours, the colour
# of the twigs, `card` = its size (m), `n` = cards of a tree, `hang` = how far the leaves hang (down in the picture).
GREEN = ('#5d7034', '#748446', '#879150')
DECIDUOUS = {
    'birch': dict(base=0.30, widest=0.40, n1=34, a1=(28, 48), bend=0.06, up=(0.06, -0.10), stems=1,
                  leaf=('birch', 0.055, 210), green=0.15, leaves=('#d8b440', '#c9a531', '#e3c65c', '#a89a3a', '#bf9228'),
                  twig='#4a3530', card=1.0, n=620, hang=0.7),
    'linden': dict(base=0.25, widest=0.42, n1=30, a1=(45, 65), bend=0.05, up=(0.05, 0.02), stems=1,
                   leaf=('heart', 0.085, 125), green=0.20, leaves=('#c9a03a', '#b8902e', '#a5923a', '#d4b04a', '#9b7a2a'),
                   twig='#3f3630', card=1.3, n=760, hang=0.35),
    'maple': dict(base=0.25, widest=0.48, n1=26, a1=(38, 58), bend=0.07, up=(0.05, 0.03), stems=1,
                  leaf=('palm', 0.110, 95), green=0.15, leaves=('#c8552a', '#d8782e', '#b23a20', '#d9a035', '#a8421e'),
                  twig='#433a35', card=1.25, n=700, hang=0.3),
    'rowan': dict(base=0.22, widest=0.55, n1=18, a1=(30, 50), bend=0.08, up=(0.05, 0.04), stems=3,
                  leaf=('pinnate', 0.150, 40), green=0.25, leaves=('#c4692a', '#cf8a30', '#9e3a1e', '#8c8434', '#b5552a'),
                  twig='#5a4f47', card=0.8, n=380, hang=0.2, berries='#b8241c'),
    'lilac': dict(base=0.10, widest=0.50, n1=24, a1=(25, 60), bend=0.10, up=(0.04, 0.03), stems=8, lean=(8, 38),
                  leaf=('heart', 0.075, 26), green=0.85, leaves=('#4c6b34', '#587a3b', '#3f5a2c', '#6d8440', '#8a8a3c'),
                  twig='#5a5048', card=0.45, n=260, hang=0.1),
    # Salix alba: a wide crown of several stems, the twigs hang, narrow grey-green leaves with some yellow
    'willow': dict(base=0.16, widest=0.45, n1=27, a1=(48, 80), bend=0.10, up=(0.03, -0.18), stems=3,
                   leaf=('lance', 0.090, 430), green=0.55, leaves=('#8a9a4a', '#a3ad5c', '#b9b36a', '#c9bb55', '#7f8e49'),
                   twig='#5a524a', card=1.3, n=700, hang=0.0),
    # `low` = the lowest card (m), `bark` = the triangles of the 2 bark levels
    'sallow': dict(base=0.06, widest=0.55, n1=36, a1=(18, 50), bend=0.07, up=(0.10, 0.05), stems=9, lean=(6, 36), low=0.12, bark=(1300, 300),
                   leaf=('ovate', 0.070, 74), green=0.45, leaves=('#76803f', '#8d8436', '#697845', '#a18a36', '#7f8a58'),
                   twig='#5d5344', card=0.60, n=300, hang=0.1),
    'buckthorn': dict(base=0.05, widest=0.58, n1=30, a1=(20, 55), bend=0.11, up=(0.06, 0.03), stems=6, lean=(5, 32), low=0.10, bark=(1100, 260),
                      leaf=('lance', 0.058, 210), green=0.0, leaves=('#687a55', '#73835c', '#5a6b48', '#828a64', '#8c7a3e'),
                      twig='#6b5b4c', card=0.52, n=330, hang=0.0, berries='#e07a14', clusters=9),
    'boxelder': dict(base=0.14, widest=0.55, n1=30, a1=(30, 62), bend=0.10, up=(0.05, -0.02), stems=4, lean=(6, 24), low=0.35, bark=(2200, 420),
                     leaf=('pinnate', 0.190, 34), green=0.25, leaves=('#c2b833', '#d2c03c', '#a9ad3a', '#dcc84c', '#b39f34'),
                     twig='#6c6a4c', card=0.95, n=480, hang=0.35),
    'aspen': dict(base=0.24, widest=0.40, n1=32, a1=(28, 52), bend=0.05, up=(0.10, 0.03), stems=1, low=0.7, bark=(1800, 400),
                  leaf=('round', 0.055, 150), green=0.12, leaves=('#d9b23a', '#e2bf4c', '#c99f33', '#d08a2e', '#b9a83f'),
                  twig='#625a4c', card=0.85, n=460, hang=0.55),
    'cherry': dict(base=0.10, widest=0.45, n1=30, a1=(32, 66), bend=0.07, up=(0.08, 0.02), stems=3, lean=(4, 16), low=0.3, bark=(2000, 420),
                   leaf=('ovate', 0.085, 92), green=0.14, leaves=('#a9672f', '#95502e', '#b78438', '#7d4630', '#a5883f', '#86702f'),
                   twig='#3f322d', card=0.80, n=290, hang=0.45),
    'briar': dict(base=0.05, widest=0.62, n1=20, a1=(35, 75), bend=0.16, up=(-0.10, -0.12), stems=10, lean=(12, 52), low=0.05, bark=(700, 160),
                  leaf=('pinnate', 0.075, 40), green=0.3, leaves=('#a8762f', '#8c7a35', '#b5562c', '#6f7a3a'),
                  twig='#6a4034', card=0.42, n=170, hang=0.15, berries='#c02a18', clusters=4),
    'wormwood': dict(base=0.30, widest=0.70, n1=14, a1=(12, 32), bend=0.05, up=(0.12, 0.08), stems=9, lean=(2, 20), low=0.03, bark=(330, 60),
                     leaf=('lance', 0.022, 170), green=0.06, leaves=('#8d7650', '#7b6444', '#a08a5e', '#6d5a40', '#97906a'),
                     twig='#7d6444', card=0.36, n=62, hang=0.0, berries='#a8842f', clusters=7),
}
CONIFER = {
    'spruce': dict(leaves=('#2f4a2c', '#26402a', '#38553a', '#2b4528'), twig='#4e3e33', card=1.4, n=900),
    'pine': dict(leaves=('#3c5a34', '#34502d', '#48663c', '#30482b'), twig='#6b4a34', card=1.1, n=520),
    'pinelet': dict(leaves=('#486a3c', '#3d5c34', '#567a45', '#3a5631'), twig='#7a5a40', card=0.60, n=120),
}
CONE = ('spruce', 'pinelet')
# The bark: photo, saturation, mean colour (None = as the photo)
BARK = {
    'birch': ('sakura_bark', 0.0, None), 'linden': ('bark_brown_02', 1.0, '#5a5148'), 'maple': ('bark_brown_01', 0.35, '#625a50'),
    'rowan': ('bark_platanus', 0.4, '#7a7369'), 'spruce': ('knotted_pine_bark', 1.0, '#5b4a3d'), 'pine': ('pine_bark', 1.0, None),
    'lilac': ('bark_brown_01', 0.35, '#6a6056'), 'willow': ('bark_willow', 1.0, '#6b6257'),
    'sallow': ('bark_willow', 0.6, '#6d685a'), 'buckthorn': ('bark_brown_01', 0.35, '#655a4d'), 'boxelder': ('bark_brown_02', 0.6, '#786f60'),
    'aspen': ('bark_platanus', 0.5, '#8e917c'), 'cherry': ('sakura_bark', 0.4, '#4d423c'), 'pinelet': ('knotted_pine_bark', 1.0, '#79604a'),
    'briar': ('bark_brown_01', 0.6, '#6e4a3c'), 'wormwood': ('bark_brown_01', 0.5, '#84694a'),
}
PINE_HIGH = '#b8703a'                     # the bark of a pine above 45% of its height
BIRCH_TWIG = '#5c463c'                    # the thin boughs of a birch
UP = np.array([0.0, 0.0, 1.0])


def lin(hexc):
    """'#rrggbb' -> linear RGB (the colour attribute of Blender is linear)."""
    c = np.array([int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)])
    return to_linear(c)


def to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def unit(v):
    return v / max(np.linalg.norm(v), 1e-9)


def units(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def basis(d):
    """Two unit vectors perpendicular to d and to each other."""
    a = np.array([1.0, 0, 0]) if abs(d[0]) < 0.9 else np.array([0, 1.0, 0])
    e1 = unit(np.cross(d, a))
    return e1, np.cross(d, e1)


def turn(d, a, phi):
    """The direction at angle a (rad) from d, at azimuth phi round d."""
    e1, e2 = basis(d)
    return unit(math.cos(a) * d + math.sin(a) * (math.cos(phi) * e1 + math.sin(phi) * e2))


def path(p, d, L, nseg, bend, up, rng):
    """A branch from p along d (bending at random, with an up tendency): its nseg + 1 points and nseg directions."""
    pts, ds = [np.array(p, float)], []
    for _ in range(nseg):
        d = unit(d + rng.normal(0, bend, 3) + np.array([0, 0, up]))
        ds.append(d)
        pts.append(pts[-1] + d * (L / nseg))
    return np.array(pts), np.array(ds)


def along(pts, t):
    """Point and segment index at part t of a polyline (equal segments)."""
    f = t * (len(pts) - 1)
    i = min(int(f), len(pts) - 2)
    return pts[i] + (pts[i + 1] - pts[i]) * (f - i), i


def pick(rng, cols):
    c = lin(cols[rng.integers(len(cols))]) * rng.uniform(0.82, 1.12)
    return np.clip(c, 0, 1)


# ---------------------------------------------------------------- the pictures of the twigs
class Mesh:
    """Vertices, faces and vertex colours (linear RGB) of one twig."""

    def __init__(self):
        self.V, self.F, self.C = [], [], []

    def tube(self, pts, r0, r1, col, sides=5):
        b, n = len(self.V), len(pts) - 1
        for i, p in enumerate(pts):
            d = unit(pts[min(i + 1, n)] - pts[max(i - 1, 0)])
            e1, e2 = basis(d)
            r = r0 + (r1 - r0) * i / n
            for k in range(sides):
                a = 2 * math.pi * k / sides
                self.V.append(p + r * (math.cos(a) * e1 + math.sin(a) * e2))
                self.C.append(col)
        for i in range(n):
            for k in range(sides):
                j = (k + 1) % sides
                q = b + i * sides
                self.F.append((q + k, q + j, q + sides + j, q + sides + k))

    def leaf(self, p, d, n, L, shape, col, rng):
        """A leaf from p along d with its face to n: `shape` = the points of the right edge (x across, y along) from the
        base to the tip. The leaf is folded at the midrib and curls; the midrib is lighter, the edge has spots."""
        n = unit(n - d * np.dot(n, d))
        side = np.cross(d, n)
        fold, curl = math.tan(math.radians(rng.uniform(15, 35))), rng.uniform(-0.1, 0.45)
        b = len(self.V)
        at = lambda x, y: p + L * (y * d + x * side + (abs(x) * fold - curl * max(y, 0) ** 2) * n)
        for x, y in shape:
            mid = np.clip(col * 1.22 + 0.02, 0, 1)
            for q, c in ((-x, col * rng.uniform(0.78, 1.08)), (0.0, mid), (x, col * rng.uniform(0.78, 1.08))):
                self.V.append(at(q, y))
                self.C.append(np.clip(c, 0, 1))
        for i in range(len(shape) - 1):
            q = b + 3 * i
            self.F += [(q, q + 1, q + 4, q + 3), (q + 1, q + 2, q + 5, q + 4)]

    def palm(self, p, d, n, L, col, rng):
        """A maple leaf: 5 pointed lobes round a point near its base."""
        n = unit(n - d * np.dot(n, d))
        side = np.cross(d, n)
        curl = rng.uniform(0.0, 0.5)
        lobes = ((-118, 0.42), (-58, 0.78), (0, 1.0), (58, 0.78), (118, 0.42))
        ring = [(-165, 0.16)]
        for k, (a, r) in enumerate(lobes):
            ring += [(a - 17, r * 0.62), (a - 10, r * 0.66), (a - 6, r * 0.84), (a, r), (a + 6, r * 0.84), (a + 10, r * 0.66), (a + 17, r * 0.62)]
            if k < 4:
                ring.append(((a + lobes[k + 1][0]) / 2, 0.34))
        ring.append((165, 0.16))
        b = len(self.V)

        def at(x, y):
            return p + L * ((y + 0.28) * d + x * side + (0.35 * abs(x) - curl * (x * x + y * y)) * n)
        self.V.append(at(0, 0))
        self.C.append(np.clip(col * 1.25 + 0.02, 0, 1))
        for a, r in ring:
            t = math.radians(a)
            r *= 0.72
            self.V.append(at(r * math.sin(t), r * math.cos(t)))
            self.C.append(np.clip(col * rng.uniform(0.75, 1.1), 0, 1))
        for i in range(len(ring) - 1):
            self.F.append((b, b + 1 + i, b + 2 + i))
        self.tube([p, at(0, 0)], 0.004, 0.003, col * 0.7, 3)

    def ball(self, c, r, col):
        b = len(self.V)
        for i in range(1, 4):
            for k in range(6):
                a, t = 2 * math.pi * k / 6, math.pi * i / 4
                self.V.append(c + r * np.array([math.sin(t) * math.cos(a), math.sin(t) * math.sin(a), math.cos(t)]))
                self.C.append(col * (0.8 + 0.3 * math.cos(t)))
        self.V += [c + np.array([0, 0, r]), c - np.array([0, 0, r])]
        self.C += [col * 1.2, col * 0.6]
        for k in range(6):
            j = (k + 1) % 6
            self.F += [(b + 18, b + k, b + j), (b + 19, b + 12 + j, b + 12 + k)]
            self.F += [(b + i * 6 + k, b + (i + 1) * 6 + k, b + (i + 1) * 6 + j, b + i * 6 + j) for i in range(2)]


def outline(kind):
    """The right edge of a leaf: (half width, place along the leaf), from the base to the tip; the length is 1."""
    s = np.linspace(0, 1, 15)
    if kind == 'birch':
        w = 0.34 * np.where(s < 0.33, (s / 0.33) ** 0.8, ((1 - s) / 0.67) ** 0.95)
        w = w * (1 + 0.11 * np.where(np.arange(15) % 2 == 1, 1, -1))
        return list(zip(w, s))
    if kind == 'heart':
        w = 0.47 * np.sin(np.pi * s ** 0.52) ** 0.85 * (1 + 0.04 * np.where(np.arange(15) % 2 == 1, 1, -1))
        y = s - 0.13 * np.sin(np.pi * np.clip(s / 0.35, 0, 1))      # the 2 lobes at the stalk
        return list(zip(np.maximum(w, 0), y))
    if kind == 'ovate':
        return list(zip(0.27 * np.sin(np.pi * s ** 0.85) ** 0.8, s))
    if kind == 'round':
        w = 0.46 * np.sin(np.pi * np.clip(s, 0, 1) ** 0.8) ** 0.62 * (1 + 0.05 * np.where(np.arange(15) % 2 == 1, 1, -1))
        return list(zip(np.maximum(w, 0), s))
    if kind == 'lance':
        return list(zip(0.075 * np.sin(np.pi * s ** 0.8) ** 0.8, s))
    return list(zip(0.17 * np.sin(np.pi * s ** 0.9) ** 0.75, s))      # a leaflet of the rowan


EYE = np.array([0.0, -1.0, 0.0])      # the camera of the pictures looks along +Y


def twig_leaves(kind, S, share, variant, rng):
    """One twig of a deciduous kind in the picture plane (x, z), its root at the origin, about S['card'] high."""
    m = Mesh()
    shape, length, count = S['leaf']
    size, L0 = S['card'], length * LEAF_SCALE
    count = max(3, round(count * share))
    twig = lin(S['twig'])
    edge = None if shape in ('palm', 'pinnate') else outline(shape)
    leaflet = outline('leaflet')
    hanging = kind == 'willow'
    strands = []
    main, ds = path((0, 0, 0), np.array([rng.uniform(-0.1, 0.1), 0, 1.0]), size * 0.80, 8, 0.05, 0.02, rng)
    m.tube(main, 0.007 * size + 0.002, 0.002, twig)
    strands.append((main, 0.18, 1.0))
    n2 = int(rng.integers(8, 12))
    for k in range(n2):
        t = 0.04 + 0.80 * (k + rng.uniform(0.1, 0.9)) / n2
        p, i = along(main, t)
        s = 1 if k % 2 else -1
        a = math.radians(rng.uniform(14, 42) if hanging else rng.uniform(38, 62))
        d = unit(ds[i] * math.cos(a) + np.array([s, rng.uniform(-0.4, 0.4), 0]) * math.sin(a))
        L = size * (rng.uniform(0.5, 0.8) * (1 - 0.6 * t) + 0.2 if hanging else rng.uniform(0.34, 0.52) * (1 - 0.45 * t) + 0.08)
        pts, _ = path(p, d, L, 5, 0.07, -0.10 if kind == 'birch' else 0.05, rng)
        m.tube(pts, 0.004 * size + 0.001, 0.0015, twig, 4)
        strands.append((pts, 0.12, L / size))
    weight = np.array([w for *_, w in strands])
    each = np.floor(np.cumsum(weight) / weight.sum() * count + 0.5).astype(int)
    each = np.diff(np.concatenate([[0], each]))
    flip = 1
    for (pts, t0, _), n in zip(strands, each):
        for j in range(n):
            t = min(1.0, t0 + (1 - t0) * (j + rng.uniform(0.2, 1.0)) / n)
            p, i = along(pts, t)
            d0 = unit(pts[i + 1] - pts[i])
            flip = -flip
            across = np.cross(d0, EYE) * flip
            a = math.radians(rng.uniform(15, 35) if hanging else rng.uniform(35, 75)) * (0.3 if t > 0.97 else 1)
            d = unit(d0 * math.cos(a) + across * math.sin(a) + rng.normal(0, 0.22, 3) + np.array([0, 0, -S['hang'] if not hanging else 0.3]))
            n3 = EYE + rng.normal(0, 0.45, 3)
            col = pick(rng, GREEN if rng.random() < S['green'] else S['leaves'])
            q = p + d * 0.12 * L0
            L = L0 * rng.uniform(0.75, 1.15)
            if shape == 'palm':
                m.palm(p, d, n3, L, col, rng)
            elif shape == 'pinnate':
                rib, rd = path(p, d, L, 4, 0.06, -0.06, rng)
                m.tube(rib, 0.0025, 0.0015, col * 0.7, 3)
                nn = unit(n3 - d * np.dot(n3, d))
                for g in range(6):
                    lp, li = along(rib, 0.22 + 0.12 * g)
                    for s in (-1, 1):
                        ld = unit(rd[li] * 0.55 + np.cross(rd[li], nn) * s)
                        m.leaf(lp, ld, nn + rng.normal(0, 0.15, 3), L * 0.36 * (1 - 0.05 * abs(g - 2)), leaflet, col * rng.uniform(0.9, 1.08), rng)
                m.leaf(rib[-1], rd[-1], nn, L * 0.32, leaflet, col, rng)
            else:
                m.tube([p, q], 0.0025, 0.002, col * 0.7, 3)
                m.leaf(q, d, n3, L, edge, col, rng)
    if S.get('clusters'):              # small bunches round the shoots (berries, hips, dry heads)
        for _ in range(S['clusters'] if variant < 3 else 2):
            pts, t0, _ = strands[int(rng.integers(len(strands)))]
            t = rng.uniform(0.35, 1.0)
            for j in range(9 if kind != 'briar' else 1):
                p, _ = along(pts, min(1.0, t + 0.018 * j))
                m.ball(p + rng.normal(0, 0.008, 3) + np.array([0, -0.012, 0]), {'briar': 0.013, 'wormwood': 0.0065}.get(kind, 0.0085), pick(rng, (S['berries'],)))
    elif S.get('berries') and variant in (0, 2):
        c = strands[2][0][-1] + np.array([0, -0.05, -0.02])
        for _ in range(34):
            m.ball(c + rng.normal(0, 1, 3) * np.array([0.045, 0.03, 0.028]), 0.011, pick(rng, (S['berries'],)))
    return m


def needles(m, pts, ds, n, L, lean, cols, rng, width=0.0022):
    """`n` needles all round a shoot, leaning along it."""
    for j in range(n):
        p, i = along(pts, (j + rng.uniform(0, 1)) / n)
        d = unit(turn(ds[i], lean * rng.uniform(0.75, 1.2), rng.uniform(0, 2 * math.pi)))
        w = np.cross(d, EYE + rng.normal(0, 0.3, 3))
        w = unit(w) * width
        l, col, b = L * rng.uniform(0.75, 1.1), pick(rng, cols), len(m.V)
        m.V += [p - w, p + w, p + d * l * 0.6 + w * 0.9, p + d * l, p + d * l * 0.6 - w * 0.9]
        m.C += [col * 0.75, col * 0.75, col, np.clip(col * 1.25, 0, 1), col]
        m.F.append((b, b + 1, b + 2, b + 3, b + 4))


def twig_spruce(S, share, rng):
    """A flat frond: an axis with side shoots at 50 degrees, needles all round."""
    m, size, twig = Mesh(), S['card'], lin(S['twig'])
    axis, ds = path((0, 0, 0), UP, size * 0.93, 10, 0.02, 0.0, rng)
    m.tube(axis, 0.010, 0.003, twig)
    per = lambda L: max(10, round(300 * L * share))
    needles(m, axis, ds, per(size) * 2, 0.018 * 2.2, 0.95, S['leaves'], rng, 0.0030)
    for k in range(11):
        t = 0.05 + 0.86 * k / 10
        for s in (-1, 1):
            p, i = along(axis, min(1, t + rng.uniform(0, 0.05)))
            a = math.radians(rng.uniform(44, 56))
            d = unit(UP * math.cos(a) + np.array([s, rng.uniform(-0.25, 0.25), 0]) * math.sin(a))
            L = size * 0.56 * (1 - t) ** 0.75 * rng.uniform(0.85, 1.1) + 0.06
            pts, dd = path(p, d, L, 6, 0.04, 0.03, rng)
            m.tube(pts, 0.004, 0.002, twig, 3)
            needles(m, pts, dd, per(L) * 2, 0.018 * 2.2, 0.9, S['leaves'], rng, 0.0030)
            for g in range(int(L / 0.10)):      # the shoots of the 3rd order
                q, j = along(pts, 0.25 + 0.7 * g / max(1, int(L / 0.10)))
                sg = 1 if g % 2 else -1
                e = unit(dd[j] * 0.7 + np.cross(dd[j], EYE) * sg * 0.7)
                pp, de = path(q, e, 0.13 * rng.uniform(0.7, 1.2) * (0.5 + L / size), 3, 0.05, 0.02, rng)
                needles(m, pp, de, round(44 * share), 0.018 * 2.2, 0.9, S['leaves'], rng, 0.0030)
    return m


def twig_pine(S, share, rng):
    """A round tuft: 5 to 7 shoots with long needles in pairs."""
    m, size, twig = Mesh(), S['card'], lin(S['twig'])
    axis, ds = path((0, 0, 0), UP, size * 0.72, 6, 0.05, 0.0, rng)
    m.tube(axis, 0.013, 0.006, twig)
    shoots = [(axis[2:], ds[2:])]
    for k in range(7):
        p, i = along(axis, 0.18 + 0.72 * k / 6)
        s = 1 if k % 2 else -1
        a = math.radians(rng.uniform(35, 70))
        d = unit(UP * math.cos(a) + np.array([s, rng.uniform(-0.5, 0.5), 0]) * math.sin(a))
        pts, dd = path(p, d, size * rng.uniform(0.26, 0.42), 5, 0.06, 0.10, rng)
        m.tube(pts, 0.008, 0.004, twig, 4)
        shoots.append((pts[1:], dd[1:]))
    for pts, dd in shoots:
        L = np.linalg.norm(pts[-1] - pts[0])
        needles(m, pts, dd, round(620 * share * (0.12 + L)), 0.06 * 1.7, 0.85, S['leaves'], rng, 0.0026)
    return m


def fit_twig(m, size):
    """Scales the twig into its square picture (size x size, the root at the bottom centre), 12 px free at the edges."""
    V = np.array(m.V)
    free = size * 12 / LEAF_PX
    V[:, 2] = np.maximum(V[:, 2], -0.04 * size)
    k = (size - 2 * free) / (V[:, 2].max() - min(0, V[:, 2].min()))
    wide = (size / 2 - free) / (np.abs(V[:, 0]).max() * k)
    if wide < 1:           # a wide twig: narrower by at most 25%, the rest smaller as a whole
        k *= min(1.0, wide / 0.75)
        V[:, 0] *= max(wide, 0.75)
    V *= k
    V[:, 2] += free - min(0, V[:, 2].min())
    m.V = V
    return k


def leaf_row(k, v):
    """The row (0 = bottom) of the variant v of the kind k in the twig atlas."""
    return N_LEAF_ROWS - 1 - (k // LEAF_COLS * VARIANTS + v)


def twig_atlas(sc, cam, kinds):
    """The twig pictures: RGBA sRGB, row 0 = bottom; variant 0 is the upper row."""
    A = np.zeros((LEAF_PX * N_LEAF_ROWS, LEAF_PX * LEAF_COLS, 4), np.float32)
    sc.render.resolution_x = sc.render.resolution_y = LEAF_PX
    for n, kind in enumerate(KINDS):
        if kind not in kinds:
            continue
        for v in range(VARIANTS):
            rng = np.random.default_rng(zlib.crc32(f'twig:{kind}:{v}'.encode()))
            S = DECIDUOUS.get(kind) or CONIFER[kind]
            m = twig_spruce(S, LEAF_SHARE[v], rng) if kind == 'spruce' else twig_pine(S, LEAF_SHARE[v], rng) if kind in ('pine', 'pinelet') \
                else twig_leaves(kind, S, LEAF_SHARE[v], v, rng)
            k = fit_twig(m, S['card'])
            ob = to_blender(f'twig_{kind}_{v}', m)
            cam.data.ortho_scale = S['card']
            cam.location = (0, -20, S['card'] / 2)
            tile = bleed(render(sc, [ob], LEAF_PX, LEAF_PX))
            y, x = leaf_row(n, v) * LEAF_PX, n % LEAF_COLS * LEAF_PX
            A[y:y + LEAF_PX, x:x + LEAF_PX] = tile
            print(f'twig {kind} {v}: {len(m.F)} faces, scale {k:.2f}, cover {(tile[..., 3] > 0.5).mean():.2f}')
            bpy.data.objects.remove(ob)
    return A


# ---------------------------------------------------------------- the bark atlas
def photo(name):
    """A Poly Haven photo: floats as stored (sRGB for a colour map), row 0 = bottom."""
    img = bpy.data.images.load(os.path.join(PHOTOS, name))
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    return px.reshape(h, w, 4)[..., :3]


def shrink(a, h, w):
    """The mean of the source pixels below each pixel (area filter)."""
    for axis, n in ((0, h), (1, w)):
        a = np.moveaxis(a, axis, 0)
        s = np.concatenate([np.zeros((1, *a.shape[1:]), np.float64), np.cumsum(a, 0, np.float64)])
        e = np.linspace(0, a.shape[0], n + 1)
        i = np.minimum(e.astype(int), a.shape[0] - 1)
        c = s[i] + (s[i + 1] - s[i]) * (e - i).reshape(-1, *([1] * (a.ndim - 1)))
        a = np.moveaxis(np.diff(c, axis=0) * n / a.shape[0], 0, axis)
    return a


def bark_atlas():
    """Colour (sRGB) and normal map, row 0 = bottom, and the tint of each kind (the upper stem of a pine, the boughs of a birch)."""
    W = BARK_W * len(KINDS)
    col, nor, tints = np.zeros((BARK_H, W, 4), np.float32), np.zeros((BARK_H, W, 4), np.float32), {k: np.ones(3) for k in KINDS}
    inner, rep = BARK_W - 2 * GUTTER, BARK_H // 4
    for n, kind in enumerate(KINDS):
        name, sat, mean = BARK[kind]
        c = shrink(to_linear(photo(f'{name}_diff_1k.jpg')), rep, inner)
        lum = c @ np.array([0.2126, 0.7152, 0.0722])
        c = lum[..., None] + (c - lum[..., None]) * sat
        if kind == 'birch':
            k = smooth(0.25, 0.60, lum / np.percentile(lum, 95))[..., None]
            c = lin('#2e2a27') * (1 - k) + lin('#e8e4da') * k
            rng = np.random.default_rng(zlib.crc32(b'bark:birch'))
            yy, xx = np.mgrid[0:rep, 0:inner]
            for _ in range(7):       # the black lens marks
                x0, y0, a, b = rng.uniform(0, inner), rng.uniform(0, rep), rng.uniform(14, 48), rng.uniform(1.8, 5)
                dx, dy = (xx - x0 + inner / 2) % inner - inner / 2, (yy - y0 + rep / 2) % rep - rep / 2
                e = np.clip(1.3 - (np.abs(dx) / a) ** 1.6 - (dy / b) ** 2, 0, 1)[..., None]
                c = c * (1 - e) + lin('#1f1c1a') * e
            tints[kind] = lin(BIRCH_TWIG) / c.mean((0, 1))
        elif mean:
            c = c * lin(mean) / c.mean((0, 1))
        else:
            tints[kind] = lin(PINE_HIGH) * 1.1 / c.mean((0, 1))
        v = shrink(photo(f'{name}_nor_gl_1k.jpg') * 2 - 1, rep, inner)
        v = units(v) * 0.5 + 0.5
        for dst, src in ((col, to_srgb(c)), (nor, v)):
            strip = np.concatenate([src[:, -GUTTER:], src, src[:, :GUTTER]], 1)
            dst[:, n * BARK_W:(n + 1) * BARK_W, :3] = np.tile(strip, (4, 1, 1))
    col[..., 3] = nor[..., 3] = 1
    return col, nor, {k: [round(float(x), 4) for x in t] for k, t in tints.items()}


# ---------------------------------------------------------------- the trees
class Tree:
    """Branches (points, end radii, order 0..2) and the cards: anchor point, axis V, axis U, size, facing, roll, the way
    of the anchor to the middle of the card (part of the size along V)."""

    def __init__(self):
        self.branches, self.cards = [], []

    def branch(self, pts, r0, r1, order):
        self.branches.append([np.array(pts, float), r0, r1, order])

    def card(self, p, v, u, size, facing, roll=0.0, out=0.5):
        v = unit(np.array(v, float))
        u = unit(u - v * np.dot(u, v))
        self.cards.append((p, v, u, size, facing, roll, out))


def crown_env(kind, S):
    """Radius of the crown (part of the largest) at the part s of its height."""
    if kind in CONE:
        return lambda s: (1 - np.clip(s, 0, 1)) ** 0.95 * 0.96 + 0.04
    if kind == 'pine':
        return lambda s: np.sqrt(np.clip(1 - ((s - 0.45) / 0.62) ** 2, 0.05, 1))
    q = math.log(0.5) / math.log(S['widest'])
    return lambda s: np.maximum(np.sin(math.pi * (0.10 + 0.90 * np.clip(s, 0.0, 1.0)) ** q), 0.0) ** 0.7      # the lowest boughs are long


def deciduous(kind, rng):
    K, S = KINDS[kind], DECIDUOUS[kind]
    H, R = K['h'], K['w'] / 2
    T = Tree()
    crown0, env, many = S['base'] * H, crown_env(kind, S), S['stems'] > 1
    stems = []
    for k in range(S['stems']):
        lean = 0.0 if not many else math.radians(rng.uniform(*S.get('lean', (7, 15))))
        d = turn(UP, lean, 2 * math.pi * k / S['stems'] + rng.uniform(-0.4, 0.4))
        r0 = K['trunk'] * (0.7 if many else 1.0)
        pts, ds = path((0, 0, -0.25), d, H * 0.92, 12, 0.02, 0.02, rng)
        T.branch(pts, r0, 0.02, 0)
        stems.append((pts, ds, r0))
    anchors = []      # (point, direction, weight): where a twig card grows
    n1 = S['n1'] // len(stems)
    for si, (tp, _, r0) in enumerate(stems):
        for j in range(n1):
            t = S['base'] + (0.96 - S['base']) * (j + rng.uniform(0, 1)) / n1
            p, i = along(tp, t)
            s = (p[2] - crown0) / (H - crown0)
            reach = R * float(env(s)) * rng.uniform(0.78, 1.05) + 0.3
            a = math.radians(rng.uniform(*S['a1'])) * (1.0 - 0.45 * max(0.0, s - 0.6))
            d = turn(UP, a, j * 2.39996 + si * 1.3 + rng.uniform(-0.3, 0.3))
            L = min(reach / max(math.sin(a), 0.35), H - p[2] + 1.0)
            r = (r0 + (0.02 - r0) * t) * 0.55
            pts1, ds1 = path(p, d, L, 4, S['bend'], S['up'][0], rng)
            T.branch(pts1, r, 0.012, 1)
            anchors += [(pts1, ds1, 0.55, 1.0, 1.0)]
            for g in range(int(rng.integers(3, 6))):
                t2 = rng.uniform(0.2, 0.95)
                p2, i2 = along(pts1, t2)
                d2 = turn(ds1[i2], math.radians(rng.uniform(30, 58)), rng.uniform(0, 2 * math.pi))
                L2 = L * 0.45 * (1 - 0.5 * t2) + 0.25
                pts2, ds2 = path(p2, d2, L2, 2, S['bend'] * 1.5, S['up'][1], rng)
                T.branch(pts2, (r + (0.012 - r) * t2) * 0.6, 0.006, 2)
                anchors.append((pts2, ds2, 0.3, 1.0, L2 / L + 0.5))
        anchors.append((tp, [UP] * (len(tp) - 1), 0.88, 1.0, 1.2))
    # the cards: spread over the twigs by weight, evenly along each one
    w = np.array([a[4] for a in anchors])
    low = 0.15 if kind == 'lilac' else S.get('low', 0.9)
    hang = kind == 'willow'
    tries = 0
    while len(T.cards) < S['n'] and tries < 40 * S['n']:
        pts, ds, t0, t1, _ = anchors[int(np.searchsorted(np.cumsum(w) / w.sum(), (tries * 0.61803398875) % 1.0))]
        tries += 1
        p, i = along(pts, rng.uniform(t0, t1))
        size = S['card'] * rng.uniform(0.75, 1.2)
        v = -UP if hang else unit(ds[i] + rng.normal(0, 0.35, 3))
        p = p + rng.normal(0, 0.12 * size, 3)
        if hang and rng.random() < 0.45:         # a curtain of twigs: this card goes on below another one
            p = p - UP * size * rng.uniform(0.6, 1.5)
        if p[2] + min(0.0, v[2]) * size < low:
            continue
        T.card(p, v, np.cross(v, unit(rng.normal(size=3))), size, 0.8 if hang else 0.65, 0.0 if hang else math.radians(rng.uniform(-35, 35)))
    return T


def spruce(rng):
    K, S = KINDS['spruce'], CONIFER['spruce']
    H, R = K['h'], K['w'] / 2
    T = Tree()
    tp, _ = path((0, 0, -0.25), UP, H * 0.985 + 0.25, 12, 0.004, 0.0, rng)
    T.branch(tp, K['trunk'], 0.012, 0)
    z, whorl, spots = 1.5, 0.0, []
    while z < H - 0.7:
        s = (z - 1.5) / (H - 1.5)
        whorl += 0.7
        for k in range(5):
            phi = whorl + k * 2 * math.pi / 5 + rng.uniform(-0.25, 0.25)
            reach = R * (1 - s) ** 0.95 * rng.uniform(0.82, 1.08) + 0.3
            d = turn(UP, math.radians(104 - 38 * s + rng.uniform(-5, 5)), phi)
            p, _ = along(tp, (z + rng.uniform(-0.15, 0.15) + 0.25) / (H * 0.985 + 0.25))
            pts, ds = path(p, d, reach, 3, 0.03, 0.05, rng)
            T.branch(pts, 0.045 * (1 - s) + 0.012, 0.005, 1)
            spots.append((pts, ds, reach, s))
        z += 0.78 * rng.uniform(0.85, 1.15) * (1 - 0.35 * s)
    total = sum(r + 0.5 for *_, r, _ in spots)
    n = 0
    for pts, ds, reach, s in spots:
        size0 = S['card'] * (1 - 0.5 * s)
        many = max(1, round((S['n'] - 12) * (reach + 0.5) / total))
        for j in range(many):
            t = 1.0 - (j + rng.uniform(0, 0.6)) / many * 0.85
            p, i = along(pts, t)
            size = min(size0 * rng.uniform(0.8, 1.2), reach * 0.8 + 0.5)
            side = unit(np.cross(UP, ds[i]))
            # the side fronds spread from the branch like the fingers of a hand; every third one stands on its edge
            fan = rng.uniform(-0.75, 0.75)
            v = unit(ds[i] * math.cos(fan) + side * math.sin(fan) + np.array([0, 0, rng.uniform(-0.38, -0.02)]))
            u = np.cross(UP, v) if n % 3 else np.cross(np.cross(UP, v), v)
            n += 1
            T.card(p, v, unit(u + rng.normal(0, 0.18, 3)), size, 0.12, 0.0, 0.12)
    for j in range(12):       # the leader
        p = tp[-1] - UP * (0.12 * j)
        a = j * 2.4
        v = unit(UP + (0.25 + 0.05 * j) * np.array([math.cos(a), math.sin(a), 0]))
        T.card(p, v, np.array([-math.sin(a), math.cos(a), 0]), 0.55 + 0.02 * j, 0.5, 0.0, 0.0)
    return T


def pinelet(rng):
    """A young pine: a whorl of rising boughs for each year, the tufts at their ends and along them."""
    K, S = KINDS['pinelet'], CONIFER['pinelet']
    H, R = K['h'], K['w'] / 2
    T = Tree()
    tp, _ = path((0, 0, -0.25), UP, H * 0.93 + 0.25, 10, 0.02, 0.01, rng)
    T.branch(tp, K['trunk'], 0.010, 0)
    spots = [(tp[-1] - UP * 0.10 * j, UP) for j in range(4)]
    whorls = 7
    for w in range(whorls):
        s = w / whorls
        for k in range(5):
            phi = w * 0.9 + k * 2 * math.pi / 5 + rng.uniform(-0.2, 0.2)
            p, _ = along(tp, min(0.985, (0.12 + H * 0.90 * s + rng.uniform(-0.04, 0.04) + 0.25) / (H * 0.93 + 0.25)))
            L = (R * (1 - s) ** 0.8 + 0.18) * rng.uniform(0.85, 1.12)
            pts, ds = path(p, turn(UP, math.radians(76 - 34 * s + rng.uniform(-6, 6)), phi), L, 4, 0.05, 0.14, rng)
            T.branch(pts, 0.020 * (1 - s) + 0.006, 0.005, 1)
            spots += [(along(pts, t)[0], ds[-1]) for t in (1.0, 0.66)[:2 if s < 0.5 else 1]]
    for j in range(S['n']):
        p, d = spots[j % len(spots)]
        v = unit(d + UP * 0.30 + rng.normal(0, 0.35, 3))
        T.card(p + rng.normal(0, 0.06, 3), v, np.cross(v, unit(rng.normal(size=3))), S['card'] * rng.uniform(0.75, 1.15), 0.75, math.radians(rng.uniform(-35, 35)), 0.2)
    return T


def pine(rng):
    K, S = KINDS['pine'], CONIFER['pine']
    H, R = K['h'], K['w'] / 2
    T = Tree()
    tp, _ = path((0, 0, -0.25), UP, H * 0.95, 12, 0.03, 0.02, rng)
    T.branch(tp, K['trunk'], 0.03, 0)
    for _ in range(5):         # dead stubs on the bare trunk
        p, _ = along(tp, rng.uniform(0.25, 0.5))
        pts, _ = path(p, turn(UP, math.radians(rng.uniform(70, 100)), rng.uniform(0, 2 * math.pi)), rng.uniform(0.3, 0.8), 2, 0.05, 0.0, rng)
        T.branch(pts, 0.025, 0.01, 1)
    crown0, n1, ends = 0.52, 26, []
    for j in range(n1):
        t = crown0 + (0.97 - crown0) * (j + rng.uniform(0, 1)) / n1
        p, _ = along(tp, t)
        s = (t - crown0) / (1 - crown0)
        reach = R * max(0.2, 1 - ((s - 0.4) / 0.68) ** 2) * rng.uniform(0.7, 1.08)
        a = math.radians(rng.uniform(55, 80) - 25 * s)
        L = reach / max(math.sin(a), 0.4)
        r = 0.45 * (K['trunk'] + (0.03 - K['trunk']) * t)
        pts, ds = path(p, turn(UP, a, j * 2.39996 + rng.uniform(-0.4, 0.4)), L, 4, 0.12, 0.05, rng)
        T.branch(pts, r, 0.02, 1)
        ends.append((pts[-1], ds[-1]))
        for _ in range(int(rng.integers(4, 8))):
            t2 = rng.uniform(0.3, 1.0)
            p2, i2 = along(pts, t2)
            pts2, ds2 = path(p2, turn(ds[i2], math.radians(rng.uniform(30, 60)), rng.uniform(0, 2 * math.pi)),
                             0.4 * L * (1 - 0.4 * t2) + 0.3, 2, 0.15, 0.10, rng)
            T.branch(pts2, r * 0.45, 0.012, 2)
            ends += [(pts2[-1], ds2[-1]), (pts2[1], ds2[0])]
    ends += [(tp[-1], UP), (tp[-1] - UP * 0.4, UP)]
    for j in range(S['n']):
        p, d = ends[j % len(ends)]
        size = S['card'] * rng.uniform(0.75, 1.2)
        v = unit(d + UP * 0.35 + rng.normal(0, 0.45, 3))
        T.card(p + rng.normal(0, 0.24, 3) * np.array([1, 1, 0.55]), v, np.cross(v, unit(rng.normal(size=3))), size, 0.8,
               math.radians(rng.uniform(-35, 35)), 0.25)
    return T


def fit(kind, T):
    """Scales the branches and the cards to the size of the kind: the top of the cards at h, the width of the crown
    without the 2% of the cards farthest out at w. Returns the cards as arrays, with their normals and their shade."""
    K = KINDS[kind]
    p, v, u, size, facing, roll, out = (np.array(x, float) for x in zip(*T.cards))
    for _ in range(4):
        c = p + v * (size * out)[:, None]
        sz = K['h'] / (np.percentile(c[:, 2] + size * 0.42, 99.7))
        sxy = (K['w'] / 2) / np.percentile(np.hypot(c[:, 0], c[:, 1]) + size * 0.42, 94)
        p = p * np.array([sxy, sxy, sz])
        for b in T.branches:
            b[0] = b[0] * np.array([sxy, sxy, sz])
    c = p + v * (size * out)[:, None]
    # the few cards and boughs beyond the crown come back to its edge
    S = DECIDUOUS.get(kind)
    base = {'spruce': 0.06, 'pine': 0.50, 'pinelet': 0.04}.get(kind) if S is None else S['base']
    crown0, H, R = base * K['h'] * 0.95, K['h'], K['w'] / 2
    env = crown_env(kind, S)
    s = (c[:, 2] - crown0) / (H - crown0)

    def edge(z):       # the radius of the crown at the height z: a round top
        t = (z - crown0) / (H - crown0)
        return R * np.where(t > S['widest'] if S else t > 0.45, np.minimum(1, env(np.clip(t, 0, 1)) * 1.08 + 0.10), 1.0)
    c[:, :2] *= np.minimum(1, np.maximum(edge(c[:, 2] + size * 0.3) - size * 0.42, 0.05) / np.maximum(np.hypot(c[:, 0], c[:, 1]), 1e-6))[:, None]
    for b in T.branches:
        b[0][:, :2] *= np.minimum(1, edge(b[0][:, 2]) * 0.92 / np.maximum(np.hypot(b[0][:, 0], b[0][:, 1]), 1e-6))[:, None]
    rho = np.hypot(c[:, 0], c[:, 1]) / (R * np.maximum(env(np.clip(s, 0.02, 0.98)), 0.15))
    if kind not in CONE:
        rho = np.maximum(rho, np.abs(s * 2 - 1) ** 2)      # the top and the bottom of the crown are its shell too
    ao = (0.35 + 0.65 * smooth(0.2, 1.0, rho)) * (0.7 + 0.3 * np.clip(s, 0, 1))
    if kind in CONE:
        radial = units(np.stack([c[:, 0], c[:, 1], np.zeros(len(c))], 1))
        n = units(radial + np.array([0, 0, 0.45]))
    else:
        mid = crown0 + (H - crown0) * 0.35
        n = units((c - np.array([0, 0, mid])) / np.array([R, R, (H - crown0) / 2]) ** 2)
    order = np.random.default_rng(zlib.crc32(f'order:{kind}'.encode())).permutation(len(c))
    variant = np.random.default_rng(zlib.crc32(f'variant:{kind}'.encode())).integers(0, VARIANTS, len(c))
    cards = dict(c=c, size=size, u=u, roll=roll, v=v, facing=facing, n=n, ao=ao, variant=variant)
    return {k: a[order] for k, a in cards.items()}, dict(y=round(float((crown0 + H) / 2), 3), r=round(float(R), 3), base=crown0)


def resample_path(pts, n):
    """n + 1 points at equal parts of a polyline."""
    f = np.linspace(0, len(pts) - 1, n + 1)
    i = np.minimum(f.astype(int), len(pts) - 2)
    return pts[i] + (pts[i + 1] - pts[i]) * (f - i)[:, None]


def tubes(kind, T, level):
    """The bark mesh: vertices (n, 12) in Blender axes (position, normal, direction, u, v, tint) and triangles."""
    H = KINDS[kind]['h']
    many = sum(1 for b in T.branches if b[3] == 0)
    own = DECIDUOUS.get(kind, {}).get('bark', (2500, 500) if kind != 'pinelet' else (900, 200))
    if level == 0:
        shape = {0: (8, 12) if many < 4 else (5, 6), 1: (3, 3) if kind == 'spruce' else (5, 4), 2: (3, 2)}
        limit = own[0]
    else:
        shape = {0: (6, 6) if many == 1 else (5, 5) if many < 4 else (4, 3), 1: (3, 1) if kind == 'spruce' else (3, 2)}
        limit = own[1]
    if kind == 'wormwood':      # thin stalks
        shape = {0: (3, 3), 1: (3, 1)} if level == 0 else {0: (3, 1)}
    picked = [b for b in T.branches if b[3] in shape]
    tris = lambda b: 2 * shape[b[3]][0] * shape[b[3]][1]
    room = limit - sum(tris(b) for b in picked if b[3] == 0)
    keep = []
    for b in sorted((b for b in picked if b[3] > 0), key=lambda b: (b[3], -b[1])):      # the thinnest ones go first
        if tris(b) <= room:
            room -= tris(b)
            keep.append(b)
    out, index = [], []
    for pts, r0, r1, order in [b for b in picked if b[3] == 0] + keep:
        sides, n = shape[order]
        L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
        if order == 0 and n >= 5:       # rings at the root flare
            at = np.concatenate([[0, 0.25, 0.5, 0.95][:4 if n > 6 else 3], np.linspace(0.95, L[-1], n + 1 - (3 if n > 6 else 2))[1:]])
            t = at / L[-1]
        else:
            t = np.linspace(0, 1, n + 1)
        P = np.stack([np.interp(t * L[-1], L, pts[:, a]) for a in range(3)], 1)
        n = len(P) - 1
        rs = r0 + (r1 - r0) * t
        if order == 0:
            rs = rs * (1 + 0.5 * np.clip(1 - np.maximum(P[:, 2], 0) / 0.6, 0, 1) ** 1.5)
        ds = units(P[np.minimum(np.arange(n + 1) + 1, n)] - P[np.maximum(np.arange(n + 1) - 1, 0)])
        e1, _ = basis(ds[0])
        b = len(out)
        vs = t * L[-1] / (4 * max(2 * math.pi * r0, 0.4))
        for i in range(n + 1):
            e1 = unit(e1 - ds[i] * np.dot(e1, ds[i]))
            e2 = np.cross(ds[i], e1)
            tint = float(smooth(0.40, 0.52, P[i, 2] / H)) if kind == 'pine' else float(smooth(0.055, 0.02, rs[i])) if kind == 'birch' else 0.0
            for k in range(sides + 1):
                a = 2 * math.pi * k / sides
                nn = math.cos(a) * e1 + math.sin(a) * e2
                out.append((*(P[i] + rs[i] * nn), *nn, *ds[i], k / sides, vs[i], tint))
        for i in range(n):
            for k in range(sides):
                q, w = b + i * (sides + 1) + k, sides + 1
                index += [(q, q + 1, q + w + 1), (q, q + w + 1, q + w)]
    return np.array(out, np.float32), np.array(index, np.uint32)


# ---------------------------------------------------------------- the pictures of the whole trees
def spin(a, phi):
    c, s = math.cos(phi), math.sin(phi)
    return np.stack([a[:, 0] * c - a[:, 1] * s, a[:, 0] * s + a[:, 1] * c, a[:, 2]], 1)


def pose(kind, C, phi):
    """The corners (n, 4, 3) and corner normals of the cards of a tree turned by phi round its axis, for an eye far away
    at -Y: the twin of the card shader in trees.js."""
    c, u, v, n = (spin(C[k], phi) for k in ('c', 'u', 'v', 'n'))
    f, cr, sr = C['facing'][:, None], np.cos(C['roll'])[:, None], np.sin(C['roll'])[:, None]
    rb, ub = np.array([1.0, 0, 0]), (-UP if kind == 'willow' else UP)
    rb, ub = rb * cr + ub * sr, ub * cr - rb * sr

    def axis(fixed, board):
        d = (fixed * board).sum(1, keepdims=True)
        s = np.where(f < 0.5, 1.0, d / np.maximum(np.abs(d), 0.35 * f))
        return units(fixed * s * (1 - f) + board * f)
    r, w = axis(u, rb), axis(v, ub)
    corners = np.array([(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)])
    P = c[:, None] + (r[:, None] * corners[None, :, :1] + w[:, None] * corners[None, :, 1:]) * C['size'][:, None, None]
    N = units(n[:, None] + CURVE * 2 * (r[:, None] * corners[None, :, :1] + w[:, None] * corners[None, :, 1:]))
    return P, N, corners


def picture_mesh(kind, C, bark, tint, phi, name, scale=1.0, at=(0, 0, 0)):
    """The tree as one Blender mesh with 2 materials (twigs, bark), UVs into the atlases and the attributes `nrm`
    (normal of the view and shade, 0..1) and `lit` (the shade of the tree line)."""
    k = list(KINDS).index(kind)
    P, N, corners = pose(kind, C, phi)
    n = len(P)
    V, I = bark
    BP, BN = spin(V[:, :3], phi), spin(V[:, 3:6], phi)
    verts = np.concatenate([P.reshape(-1, 3), BP]) * scale + np.array(at)
    row = leaf_row(k, C['variant'][:, None])
    uv0 = np.stack([(k % LEAF_COLS + corners[None, :, 0] + 0.5) / LEAF_COLS + 0 * row, (row + corners[None, :, 1] + 0.5) / N_LEAF_ROWS], 2).reshape(-1, 2)
    uv1 = np.stack([(k * BARK_W + GUTTER + V[:, 9] * (BARK_W - 2 * GUTTER)) / (BARK_W * len(KINDS)), V[:, 10]], 1)
    uvs = np.concatenate([uv0, uv1])
    nor = np.concatenate([N.reshape(-1, 3), BN])
    ao = np.concatenate([np.repeat(C['ao'], 4), np.full(len(V), 0.75)])
    tones = np.concatenate([np.ones((4 * n, 3)), 1 + V[:, 11:] * (np.array(tint) - 1)])
    me = bpy.data.meshes.new(name)
    faces = np.arange(4 * n).reshape(-1, 4).tolist() + (I + 4 * n).tolist()
    me.from_pydata(verts.tolist(), [], faces)
    loops = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get('vertex_index', loops)
    me.uv_layers.new(name='uv').data.foreach_set('uv', uvs[loops].astype(np.float32).ravel())
    a = me.attributes.new('nrm', 'FLOAT_COLOR', 'POINT')
    a.data.foreach_set('color', np.stack([nor[:, 0] * 0.5 + 0.5, nor[:, 2] * 0.5 + 0.5, ao, np.ones(len(ao))], 1).astype(np.float32).ravel())
    a = me.attributes.new('lit', 'FLOAT_COLOR', 'POINT')
    lit = ao * (0.80 + 0.30 * nor[:, 2])
    a.data.foreach_set('color', np.stack([lit, lit, lit, np.ones(len(ao))], 1).astype(np.float32).ravel())
    a = me.attributes.new('tint', 'FLOAT_COLOR', 'POINT')
    a.data.foreach_set('color', np.concatenate([tones, np.ones((len(tones), 1))], 1).astype(np.float32).ravel())
    me.materials.append(bpy.data.materials['twig'])
    me.materials.append(bpy.data.materials['bark'])
    me.polygons.foreach_set('material_index', np.concatenate([np.zeros(n, np.int32), np.ones(len(I), np.int32)]))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def picture_material(name, png):
    """An emission material: `mode` 0 = the colour of the atlas, 1 = the attribute `nrm`, 2 = the colour x `lit`."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    m.surface_render_method = 'DITHERED'
    nt = m.node_tree
    nt.nodes.clear()
    new, link = nt.nodes.new, nt.links.new
    out, tex = new('ShaderNodeOutputMaterial'), new('ShaderNodeTexImage')
    tex.image = bpy.data.images.load(png)
    colour = tex.outputs['Color']

    def mix(kind, a, b, fac):
        x = new('ShaderNodeMix')
        x.data_type, x.blend_type = 'RGBA', kind
        x.inputs[0].default_value = 1.0
        for sock, v in ((x.inputs[0], fac), (x.inputs[6], a), (x.inputs[7], b)):
            if hasattr(v, 'node'):
                link(v, sock)
            else:
                sock.default_value = v
        return x.outputs[2]

    def attr(n):
        a = new('ShaderNodeAttribute')
        a.attribute_name = n
        return a
    colour = mix('MULTIPLY', colour, attr('tint').outputs['Color'], 1.0)
    mode = [new('ShaderNodeValue') for _ in range(2)]
    for i, v in enumerate(mode):
        v.name = f'mode{i + 1}'
    colour = mix('MIX', colour, mix('MULTIPLY', colour, attr('lit').outputs['Color'], 1.0), mode[1].outputs[0])
    colour = mix('MIX', colour, attr('nrm').outputs['Color'], mode[0].outputs[0])
    em, clear, shader = new('ShaderNodeEmission'), new('ShaderNodeBsdfTransparent'), new('ShaderNodeMixShader')
    link(colour, em.inputs['Color'])
    cut = new('ShaderNodeMath')
    cut.operation = 'GREATER_THAN'
    cut.inputs[1].default_value = 0.5
    link(tex.outputs['Alpha'], cut.inputs[0])
    link(cut.outputs[0], shader.inputs[0])
    link(clear.outputs[0], shader.inputs[1])
    link(em.outputs[0], shader.inputs[2])
    link(shader.outputs[0], out.inputs['Surface'])


def picture_mode(sc, mode):
    for name in ('twig', 'bark'):
        nodes = bpy.data.materials[name].node_tree.nodes
        nodes['mode1'].outputs[0].default_value = float(mode == 1)
        nodes['mode2'].outputs[0].default_value = float(mode == 2)
    sc.view_settings.view_transform = 'Raw' if mode == 1 else 'Standard'


def impostors(sc, cam, trees):
    """The atlas of the trees from VIEWS directions: colour, normal map (half size), and the tile of each kind."""
    A = np.zeros((IMP_H * IMP_ROWS, IMP_W * IMP_COLS, 4), np.float32)
    N = np.zeros((IMP_H * IMP_ROWS // 2, IMP_W * IMP_COLS // 2, 4), np.float32)
    N[...] = (0.5, 0.5, 1, 1)
    tiles = {}
    for kind, (C, bark0, tint) in trees.items():
        k, reach = list(KINDS).index(kind), 0.0
        for v in range(VIEWS):
            P = pose(kind, C, -v * 2 * math.pi / VIEWS)[0]
            reach = max(reach, float(np.percentile(np.abs(P[..., 0]).max(1), 99.8)))
        B = max(2 * reach * 1.03, (KINDS[kind]['h'] + 0.3) * 1.03 / 2)
        foot = FOOT_PX * 2 * B / IMP_H
        tiles[kind] = dict(b=round(B, 4), foot=round(foot, 4))
        cam.data.ortho_scale = 2 * B
        cam.location = (0, -80, B - foot)
        for v in range(VIEWS):
            ob = picture_mesh(kind, C, bark0, tint, -v * 2 * math.pi / VIEWS, 'imp')
            col, row = (k & 1) * VIEWS + v, IMP_ROWS - 1 - (k >> 1)
            x, y = col * IMP_W, row * IMP_H
            picture_mode(sc, 0)
            tile = render(sc, [ob], IMP_W, IMP_H)
            A[y:y + IMP_H, x:x + IMP_W] = bleed(tile)
            picture_mode(sc, 1)
            nt = render(sc, [ob], IMP_W, IMP_H)
            a = nt[..., 3:]
            q = lambda z: z.reshape(IMP_H // 2, 2, IMP_W // 2, 2, -1).sum((1, 3))
            small = np.concatenate([q(nt[..., :3] * a) / np.maximum(q(a), 1e-4), q(a) / 4], 2)
            small = bleed(small, 6)
            small[..., 3] = 1
            N[y // 2:(y + IMP_H) // 2, x // 2:(x + IMP_W) // 2] = small
            bpy.data.objects.remove(ob)
        print(f'impostor {kind}: tile {B:.2f} x {2 * B:.2f} m, {IMP_H / (2 * B):.1f} px/m')
    picture_mode(sc, 0)
    return A, N, tiles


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


def render(sc, obs, w, h):
    """The objects `obs` alone, from the camera: RGBA floats as stored (h, w, 4), row 0 = bottom."""
    sc.render.resolution_x, sc.render.resolution_y = w, h
    for o in sc.objects:
        if o.type == 'MESH':
            o.hide_render = o not in obs
    path = os.path.join(bpy.app.tempdir or '/tmp', 'k16_tree_tile.png')
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path)
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    return px.reshape(h, w, 4)


LINE_W, LINE_H, LINE_PX = 64.0, 20.0, 32       # the tree line of the far layer (build_town.py): metres per repeat, height, px/m


def treeline(sc, cam, trees):
    """A row of 14 random trees over LINE_W metres, 16-20 m high, tileable along u: RGBA floats (LINE_H * LINE_PX,
    LINE_W * LINE_PX, 4), row 0 = bottom."""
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
        scale = rng.uniform(16.0, 20.0) / KINDS[kind]['h']
        x = (n + rng.uniform(0.1, 0.9)) * LINE_W / 14
        y = rng.uniform(-2, 2)                   # one depth for the tree and its wrap copies: the same overlap at both edges
        phi = rng.uniform(0, 2 * math.pi)
        for dx in (-LINE_W, 0.0, LINE_W):        # the trees near the edges wrap: the strip repeats without a seam
            if -12 < x + dx < LINE_W + 12:
                obs.append(picture_mesh(kind, *trees[kind], phi, f'line_{n}_{int(dx)}', scale, (x + dx, y, 0)))
    picture_mode(sc, 2)
    cam.data.ortho_scale = LINE_W
    cam.location = (LINE_W / 2, -80, LINE_H / 2 - 8 / LINE_PX)
    return render(sc, obs, int(LINE_W * LINE_PX), int(LINE_H * LINE_PX))


# ---------------------------------------------------------------- the files
def game(a):
    """Blender axes -> game axes."""
    return np.stack([a[:, 0], a[:, 2], -a[:, 1]], 1)


def write_bin(path, trees):
    """trees.bin (see the head of this file); returns the tables of trees.json."""
    out, at, meta = [], 0, {}

    def put(a):
        nonlocal at
        b = a.tobytes()
        out.append(b)
        at += len(b)
        return at - len(b)
    for kind, (C, bark0, bark1, crown) in trees.items():
        n = len(C['c'])
        rows = np.concatenate([game(C['c']), C['size'][:, None], game(C['u']), C['roll'][:, None], game(C['v']), C['facing'][:, None],
                               game(C['n']), (np.clip(C['ao'], 0, 0.999) + 2 * C['variant'])[:, None]], 1).astype('<f4')
        K = KINDS[kind]
        m = meta[kind] = dict(w=K['w'], h=K['h'], trunk=K['trunk'], crown=dict(y=crown['y'], r=crown['r']), base=round(crown['base'], 3),
                              cards=dict(at=put(rows), n=n), bark=[])
        for V, I in (bark0, bark1):
            V = np.concatenate([game(V[:, :3]), game(V[:, 3:6]), game(V[:, 6:9]), V[:, 9:]], 1).astype('<f4')
            m['bark'].append(dict(v=put(V), nv=len(V), i=put(I.astype('<u4')), ni=I.size))
    with open(path, 'wb') as fh:
        fh.write(b''.join(out))
    return meta


def write_glb(path, materials):
    """One quad for each material ({name, alpha, color, normal}: paths of PNG files): the GLB carries the textures."""
    pos = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], '<f4')
    nor = np.array([[0, 0, 1]] * 4, '<f4')
    tan = np.array([[1, 0, 0, 1]] * 4, '<f4')
    uv = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], '<f4')
    blob, views = b'', []

    def view(b):
        nonlocal blob
        views.append(dict(buffer=0, byteOffset=len(blob), byteLength=len(b)))
        blob += b + b'\0' * (-len(b) % 4)
        return len(views) - 1
    acc = [dict(bufferView=view(pos.tobytes()), componentType=5126, count=4, type='VEC3', min=[0, 0, 0], max=[1, 1, 0]),
           dict(bufferView=view(nor.tobytes()), componentType=5126, count=4, type='VEC3'),
           dict(bufferView=view(tan.tobytes()), componentType=5126, count=4, type='VEC4'),
           dict(bufferView=view(uv.tobytes()), componentType=5126, count=4, type='VEC2'),
           dict(bufferView=view(np.array([0, 1, 2, 0, 2, 3], '<u2').tobytes()), componentType=5123, count=6, type='SCALAR')]
    images, mats, meshes, nodes = [], [], [], []

    def image(p):
        images.append(dict(bufferView=view(open(p, 'rb').read()), mimeType='image/png', name=os.path.splitext(os.path.basename(p))[0]))
        return dict(index=len(images) - 1)
    for i, m in enumerate(materials):
        d = dict(name=m['name'], pbrMetallicRoughness=dict(baseColorTexture=image(m['color']), metallicFactor=0.0))
        if m['alpha']:
            d.update(alphaMode='MASK', alphaCutoff=0.5)
        if m.get('normal'):
            d['normalTexture'] = image(m['normal'])
        mats.append(d)
        meshes.append(dict(primitives=[dict(attributes=dict(POSITION=0, NORMAL=1, TANGENT=2, TEXCOORD_0=3), indices=4, material=i)]))
        nodes.append(dict(mesh=i, name=m['node'], translation=[2.0 * i, 0, 0]))
    doc = dict(asset=dict(version='2.0', generator='build_trees.py'), scene=0, scenes=[dict(nodes=list(range(len(nodes))))], nodes=nodes,
               meshes=meshes, materials=mats, accessors=acc, bufferViews=views, images=images, samplers=[{}],
               textures=[dict(source=i, sampler=0) for i in range(len(images))], buffers=[dict(byteLength=len(blob))])
    js = json.dumps(doc, separators=(',', ':')).encode()
    js += b' ' * (-len(js) % 4)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as fh:
        fh.write(struct.pack('<III', 0x46546C67, 2, 28 + len(js) + len(blob)) + struct.pack('<II', len(js), 0x4E4F534A) + js
                 + struct.pack('<II', len(blob), 0x004E4942) + blob)


def over(rgba, bg=(0.62, 0.66, 0.70)):
    a = rgba[..., 3:]
    return np.concatenate([rgba[..., :3] * a + np.array(bg) * (1 - a), np.ones_like(a)], 2)


def main():
    sc, cam = setup_scene()
    os.makedirs(OUT, exist_ok=True)
    only = [k for k in os.environ.get('TREES_ONLY', '').split(',') if k]
    kinds = only or list(KINDS)
    tmp = bpy.app.tempdir or '/tmp'
    png = {n: os.path.join(tmp, f'tree_{n}.png') for n in ('leaf', 'bark', 'bark_n', 'impostor', 'impostor_n')}
    leaf = twig_atlas(sc, cam, kinds)
    write_png(png['leaf'], leaf)
    bark, bark_n, tints = bark_atlas()
    write_png(png['bark'], bark)
    write_png(png['bark_n'], bark_n)
    picture_material('twig', png['leaf'])
    picture_material('bark', png['bark'])
    trees = {}
    for kind in kinds:
        rng = np.random.default_rng(zlib.crc32(f'tree:{kind}'.encode()))
        T = spruce(rng) if kind == 'spruce' else pine(rng) if kind == 'pine' else pinelet(rng) if kind == 'pinelet' else deciduous(kind, rng)
        C, crown = fit(kind, T)
        trees[kind] = (C, tubes(kind, T, 0), tubes(kind, T, 1), crown)
        print(f'tree {kind}: {len(C["c"])} cards, bark {len(trees[kind][1][1])} / {len(trees[kind][2][1])} triangles')
    imp, imp_n, tiles = impostors(sc, cam, {k: (*t[:2], tints[k]) for k, t in trees.items()})
    write_png(png['impostor'], imp)
    write_png(png['impostor_n'], imp_n)
    for kind in kinds:         # the size of the picture against the contract (KINDS)
        k = list(KINDS).index(kind)
        y, x = (IMP_ROWS - 1 - (k >> 1)) * IMP_H, (k & 1) * VIEWS * IMP_W
        solid = imp[y:y + IMP_H, x:x + VIEWS * IMP_W, 3].reshape(IMP_H, VIEWS, IMP_W) > 0.5
        ppm = IMP_H / (2 * tiles[kind]['b'])
        half = max(np.abs(np.nonzero(solid.any((0, 1)))[0] + 0.5 - IMP_W / 2)) + 0.5
        print(f'size {kind}: w {2 * half / ppm:.2f} ({KINDS[kind]["w"]}), h {(np.nonzero(solid.any((1, 2)))[0].max() + 1 - FOOT_PX) / ppm:.2f} ({KINDS[kind]["h"]})')
    if os.environ.get('TREES_PREVIEW'):        # a check by eye: views 0 and 2 of each kind over a grey sky, and the twigs
        path = os.environ['TREES_PREVIEW']
        cols = []
        for kind in kinds:
            k = list(KINDS).index(kind)
            y, x = (IMP_ROWS - 1 - (k >> 1)) * IMP_H, (k & 1) * VIEWS * IMP_W
            cols += [imp[y:y + IMP_H, x + v * IMP_W:x + (v + 1) * IMP_W] * np.array([1, 1, 1, 1]) for v in (0, 2)]
        write_png(path, over(np.concatenate(cols, 1)))
        write_png(path.replace('.png', '_twigs.png'), over(leaf))
        write_png(path.replace('.png', '_bark.png'), bark)
    if only:
        return
    line = bleed(treeline(sc, cam, {k: (*t[:2], tints[k]) for k, t in trees.items()}))
    write_png(os.path.join(OUT, 'treeline.png'), line)
    write_glb(GLB, [dict(node='tex_leaf', name='k16_tree_leaf', alpha=True, color=png['leaf']),
                    dict(node='tex_bark', name='k16_tree_bark', alpha=False, color=png['bark'], normal=png['bark_n']),
                    dict(node='tex_impostor', name='k16_tree_impostor', alpha=True, color=png['impostor'], normal=png['impostor_n'])])
    meta = write_bin(os.path.join(OUT, 'trees.bin'), trees)
    for kind, m in meta.items():
        m['imp'], m['tint'] = tiles[kind], tints[kind]
    with open(os.path.join(OUT, 'trees.json'), 'w', encoding='utf-8') as fh:
        json.dump(dict(kinds=meta, treeline=dict(file='treeline.png', size=[line.shape[1], line.shape[0]], w=LINE_W, h=LINE_H)), fh, indent=1)
    print('trees: written')


if __name__ == '__main__':
    main()

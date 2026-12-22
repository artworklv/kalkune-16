"""The park behind house 16 (owner requirement 52, section 2k of AGENTS.md): the wood of OpenStreetMap way 1292405621
behind the rear facade, read from the laser scan and the satellite image by tools/extract_park.py (data/park.json).
build_k16.py loads this file; build_site.py asks it for the trees (`trees`, in `place_trees`), the leaf litter
(`floor`, in `ground`) and the ring the other trees keep out of (`clear`).

- The trees are the billboard trees of web/src/trees.js (blender/build_trees.py), at the tree tops of the scan with
  the height of the scan: a pale crown of the image is a `willow`, a dark crown a linden, a maple or a birch (the
  tallest mostly lindens). Under the closed canopy more trees stand between the tops (`fill` of park.json, with the
  height of the canopy at their place): the owner asked for a dense forest. The 3 willows next to the house are
  meshes (build_pond.py WILLOWS `house_*`): no billboard stands in their crowns.
- Under the closed canopy (`floor` of park.json) stand small trees (rowans, maples, birches: the undergrowth), and
  the ground is leaf litter (material `park_floor`: Poly Haven forest_leaves_03). The scrub of the scan (1.5-4.5 m)
  at the edges is small rowans.
- The owner's sources are the Street View panoramas of June 2026 (the parking place at the end of house 18) and of
  May 2023 (the dirt road south of the park): a wall of pale willows with bushes to the ground at the east edge,
  dark deciduous trees of 18-22 m behind them, a mown lawn between the house and the edge, an unmown meadow with
  groups of bushes at the south and west edges.
Game coordinates (x, z, y up).
"""
import json
import math
import os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = json.load(open(os.path.join(ROOT, 'data', 'park.json'), encoding='utf-8'))

WILLOW_H = 14.0                       # the height of the billboard willow (build_trees.py KINDS)
TALL = 17.0                           # a dark crown this high is mostly a linden
UNDER_PER_M2 = 1 / 40                 # the undergrowth under the canopy: one small tree for each 40 m²
UNDER_GAP = 3.0                       # least distance between the trees of the park
BILLBOARD_FROM_WILLOW = 0.5           # a billboard keeps this far from the crowns of the mesh willows (build_pond.py)
SINK = 0.10                           # the foot of a billboard, into the ground (as the yard trees)

# name: (texture key, uv tile (m), roughness, metallic, normal key, alpha), as MATDEF in build_k16.py
MATDEF = {
    'park_floor': ('park_floor', (3.0, 3.0), 1.0, 0, 'park_floor_n', None),
}


def poly():
    """The ring of the wood (game x, z)."""
    return [tuple(p) for p in DATA['poly']]


def clear():
    """The ring grown by the edge trees: the trees of the other zones keep out of it."""
    return [tuple(p) for p in DATA['clear']]


def floor():
    """The polygons of the leaf litter under the closed canopy (game x, z); they can overlap."""
    return [[tuple(p) for p in poly] for poly in DATA['floor']]


def _inside(ring, x, z):
    hit = False
    for (ax, az), (bx, bz) in zip(ring, ring[1:] + ring[:1]):
        if (az > z) != (bz > z) and x < ax + (z - az) / (bz - az) * (bx - ax):
            hit = not hit
    return hit


def _area(ring):
    return abs(sum(x0 * z1 - x1 * z0 for (x0, z0), (x1, z1) in zip(ring, ring[1:] + ring[:1]))) / 2


def textures(k, T):
    """The leaf litter: the Poly Haven photo with the roughness in the blue channel of the normal map (as the mud of
    the pond, build_pond.py `photo`)."""
    _, px = k.load_pixels(os.path.join(k.PH, 'textures', 'forest_leaves_03_diff_1k.jpg'))
    T['park_floor'] = k.save_image('park_floor', px[..., :3] * np.array((0.90, 0.86, 0.80))[None, None, :], jpeg=1024)
    _, pn = k.load_pixels(os.path.join(k.PH, 'textures', 'forest_leaves_03_nor_gl_1k.jpg'))
    _, pr = k.load_pixels(os.path.join(k.PH, 'textures', 'forest_leaves_03_rough_1k.jpg'))
    pn = pn[..., :3].copy()
    pn[..., 2] = np.clip(0.5 * pr[..., 0] / pr[..., 0].mean(), 0, 1)
    T['park_floor_n'] = k.save_image('park_floor_normal', pn, True, size=512)
    k.NR_KEYS.add('park_floor_n')


def trees(k, names, kinds, height, free):
    """The billboard trees of the park: rows [kind index, x, y, z, yaw, scale] of k16_meta.json `trees` and the
    count of each kind. `names` = the kinds of trees.json in order, `kinds` = their table (h of each kind), `height(x,
    z)` = the ground of the game, `free(x, z)` = the rules of the site (platforms, roads, spawn bands; not the pond
    rule: the park trees have their own distance to the willows)."""
    rng = k.rng_for('park:trees')
    rows, made, placed = [], {}, []

    def put(name, x, z, scale):
        made[name] = made.get(name, 0) + 1
        placed.append((x, z))
        rows.append([names.index(name), round(float(x), 2), round(height(x, z) - SINK, 2), round(float(z), 2),
                     round(float(rng.uniform(0, 2 * math.pi)), 3), round(float(scale), 3)])

    def ok(x, z, pad):
        return free(x, z) and bool(k.POND.clear_of(x, z, BILLBOARD_FROM_WILLOW)) and \
            all((x - px) ** 2 + (z - pz) ** 2 >= pad * pad for px, pz in placed)

    dark = ['linden', 'maple', 'birch']

    def put_dark(x, z, h):
        name = dark[rng.choice(3, p=[0.55, 0.25, 0.20] if h >= TALL else [0.30, 0.40, 0.30])]
        put(name, x, z, np.clip(h / kinds[name]['h'], 0.6, 1.6))

    # 1. the tree tops of the scan, then the trees between them under the closed canopy
    for x, z, h, c in DATA['trees']:
        if not ok(x, z, 0.0):
            continue
        if c == 'w':
            put('willow', x, z, np.clip(h / WILLOW_H, 0.6, 1.4))
        else:
            put_dark(x, z, h)
    for x, z, h, c in DATA['fill']:
        if not ok(x, z, 0.0):
            continue
        if c == 'w':
            put('willow', x, z, np.clip(h / WILLOW_H, 0.6, 1.4))
        else:
            put_dark(x, z, h)
    # 2. the undergrowth under the closed canopy (the polygons overlap: the area is a rough count)
    fl = floor()
    pts = [p for poly in fl for p in poly]
    xs, zs = [p[0] for p in pts], [p[1] for p in pts]
    n = int(sum(_area(poly) for poly in fl) * UNDER_PER_M2)
    under = ['rowan', 'maple', 'birch']
    cx, cz = rng.uniform(min(xs), max(xs), 4 * n), rng.uniform(min(zs), max(zs), 4 * n)
    count = 0
    for x, z in zip(cx, cz):
        if count == n:
            break
        if any(_inside(poly, x, z) for poly in fl) and ok(x, z, UNDER_GAP):
            put(under[rng.choice(3, p=[0.5, 0.3, 0.2])], x, z, rng.uniform(0.45, 0.7))
            count += 1
    # 3. the scrub of the scan at the edges
    for x, z, h in DATA['scrub']:
        if ok(x, z, 0.0):
            put('rowan', x, z, rng.uniform(0.35, 0.55))
    return rows, made


def meta():
    """k16_meta.json `park`: the ring of the wood and the leaf litter (game x, z; the HUD of main.js)."""
    return dict(poly=[[round(x, 2), round(z, 2)] for x, z in poly()],
                floor=[[[round(x, 2), round(z, 2)] for x, z in p] for p in floor()])

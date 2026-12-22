"""The garages north of house 14 with the car ramp and the pipe fence along the road (owner request of 2026-12-22).

Sources: data/garages.json (rows, boxes, doors, roof heights, colours). The rows, the slopes and the heights come from
the laser scan (class 6), the doors and their colours from Google Street View (September 2011 between the rows, April
2024 and June 2026 from the road), the colour of the roofs from the satellite image. The ramp: the laser scan
(2 decks 1.05 m above the ground) and Street View. The fence: the owner's photo and Street View 2011.

The garages are the house with the index 6 (key `G`): 2 leaves for each gate, a lamp and a switch in each box. `plan`
of the meta has the measures of the rows for the wall holes (web/src/plans.js `planG`, tools/points.py of the server). `gates` of the meta tells the server which leaves, which switch and which place
for a car belong to a box: it opens and closes the boxes that nobody sees (kalkune-16-server src/game/garages.rs).

Row frame: X = u along the front (left to right for a person who looks at the doors), Y = w into the garage, Z = game y.
Game (x, z, y up); Blender (x, -z, y).
Preview without the houses:  Blender -b --factory-startup -P blender/build_garages.py -- <folder> [view,...]
"""
import json
import math
import os
import random

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROWS = json.load(open(os.path.join(ROOT, 'data', 'garages.json'), encoding='utf-8'))
DEPTH = {'G1e': 6.75, 'G1w': 6.75, 'G2w': 7.2, 'G2e': 7.2, 'G4': 6.0}      # rows that stand back to back
FELT = {'G3c', 'G3d', 'G3e'}
GROUND_GRID = (-114, -238, 56, -92)      # the ground of the game round the garages for the client and the server (x0, z0, x1, z1)
H = 6                               # the index of the garages in HOUSES of build_k16.py
# the cells of the rows: solid__Q<n>_site
BLOCK = {'G1e': 1, 'G1w': 1, 'G2w': 2, 'G2e': 2, 'G3a': 3, 'G3b': 4, 'G3c': 5, 'G3d': 5, 'G3e': 5, 'G4': 6, 'G4b': 6, 'G5': 7, 'G6': 8}
PARTY = 0.125                       # half of the wall between two boxes
BACK = 0.20                         # the back wall
LEAF = 0.05                         # the thickness of a leaf; its outer face is SET inside the face of the wall
SET = 0.06
OPEN = math.radians(106)            # a leaf opens outward by this angle
HEAD = 1.98                         # the least clear height of a gate
CAR = (0.80, 2.10, 1.56)            # half width, half length and height of the Moskvich-2137 (vehicles.js HALF)
CAR_IN = 0.40                       # a parked car stands this far behind the gate
# the lamps (lights.js LAMP_KINDS) and how often: a bare bulb is the common lamp of a garage
LAMP_MIX = [('bulb_ceiling', 34), ('bulb_wall', 20), ('bulkhead', 16), ('plafond', 12), ('fluor_flat', 11), ('fluor_wood', 7)]
# the random trees of the site keep out of this ring; the trees of the laser scan stand there (TREES)
KEEP = [(-112, -92), (-46, -84), (-24, -86), (-4, -116), (30, -166), (40, -176), (20, -190), (-8, -218), (-36, -206), (-112, -182)]
DOOR_H = 2.12
WALL = 0.25
CELLS = (12, 10)                    # the door atlas: columns, rows
CELL = 256                          # px of a gate as it is drawn; the file has ATLAS px on a side
ATLAS = 2048

# name: (texture key, uv tile (m), roughness, metallic, normal key, alpha), as MATDEF in build_k16.py
MATDEF = {
    'gar_brick': ('k22_silicate', (3.12, 2.4), 0.9, 0, 'k22_silicate_n', None),
    'gar_redbrick': ('#8a4030', None, 0.9, 0, None, None),
    'gar_door': ('gar_doors', None, 0.55, 0.0, 'gar_doors_n', None),
    'gar_slate': ('town_roof_slate', (1.6, 1.6), 0.9, 0, None, None),
    'gar_slate_dark': ('town_roof_slate', (1.6, 1.6), 0.9, 0, None, None),
    'gar_slate_brown': ('town_roof_slate', (1.6, 1.6), 0.9, 0, None, None),
    'gar_zinc': ('paint', (2, 2), 0.42, 0.55, None, None),
    'gar_white': ('paint', (2, 2), 0.5, 0.1, None, None),
    'gar_blue': ('paint', (2, 2), 0.5, 0.1, None, None),
    'gar_maroon': ('paint', (2, 2), 0.55, 0.1, None, None),
    'gar_felt': ('town_roof_felt', (4, 4), 0.95, 0, 'town_roof_felt_n', None),
    'gar_steel': ('paint', (1, 1), 0.5, 0.3, None, None),         # the ramp, tanks, downpipes: grey paint
    'gar_redsteel': ('paint', (1, 1), 0.6, 0.2, None, None),      # lintels, barrels
    'gar_rust': ('wt_rust', (1.2, 1.2), 0.85, 0.2, 'wt_rust_n', None),
    'gar_pipe': ('wt_rust', (0.7, 0.7), 0.75, 0.3, 'wt_rust_n', None),       # the fence: worn brown-black paint
    'gar_black': ('#1d1b1a', None, 0.6, 0.2, None, None),
    'gar_wood': ('boards', (1.2, 2.4), 0.9, 0, 'boards_n', None),
    'gar_concrete': ('town_wall_panel', (2, 2), 0.95, 0, 'town_wall_panel_n', None),
    'gar_pebble': ('town_ballast', (0.8, 0.8), 0.95, 0, 'town_ballast_n', None),
    'gar_yellow': ('#b99a2a', None, 0.5, 0.2, None, None),
    # inside: no weather (autumn.js WEATHER has no row for them)
    'gar_inner': ('k22_silicate', (3.12, 2.4), 0.95, 0, 'k22_silicate_n', None),
    'gar_floor': ('town_wall_panel', (2, 2), 0.95, 0, 'town_wall_panel_n', None),
    'gar_ceil': ('boards', (1.2, 2.4), 0.95, 0, 'boards_n', None),
    'gar_shelf': ('boards', (0.9, 1.8), 0.85, 0, 'boards_n', None),
    'gar_jar': ('#6f8f5a', None, 0.2, 0, None, None),
    'gar_rubber': ('#17171a', None, 0.9, 0, None, None),
    'gar_tool': ('paint', (1, 1), 0.5, 0.3, None, None),
    # the unpaved ground between the rows
    'gar_dirt': ('gar_dirt', (3.0, 3.0), 1.0, 0, 'gar_dirt_n', None),
}
TINT = {
    'gar_brick': ('k22_silicate', '#b3aa99'), 'gar_slate': ('town_roof_slate', '#8b8987'), 'gar_slate_dark': ('town_roof_slate', '#5f5b5a'),
    'gar_slate_brown': ('town_roof_slate', '#7b6a63'), 'gar_zinc': ('paint', '#a9b1b8'), 'gar_white': ('paint', '#d3d2cc'),
    'gar_blue': ('paint', '#4d7384'), 'gar_maroon': ('paint', '#6c3a38'), 'gar_felt': ('town_roof_felt', '#5a5a5c'),
    'gar_steel': ('paint', '#87929a'), 'gar_redsteel': ('paint', '#8a3a2e'), 'gar_rust': ('wt_rust', '#6b4635'),
    'gar_pipe': ('wt_rust', '#4a342c'), 'gar_wood': ('boards', '#7b7468'), 'gar_concrete': ('town_wall_panel', '#8b8578'),
    'gar_pebble': ('town_ballast', '#94877a'),
    'gar_inner': ('k22_silicate', '#a29a8c'), 'gar_floor': ('town_wall_panel', '#75706a'), 'gar_ceil': ('boards', '#6a6156'),
    'gar_shelf': ('boards', '#80725c'), 'gar_tool': ('paint', '#41604c'),
}

# rain barrels: row, u, material, on legs
BARRELS = [('G1e', 24.6, 'gar_black', 1), ('G1e', 32.8, 'gar_redsteel', 0), ('G1e', 40.3, 'gar_redsteel', 1), ('G1e', 48.6, 'gar_redsteel', 1),
           ('G1e', 56.5, 'gar_redsteel', 1), ('G1w', 22.95, 'gar_steel', 0), ('G1w', 27.2, 'gar_redsteel', 0), ('G1w', 39.4, 'gar_steel', 0),
           ('G1w', 50.8, 'gar_steel', 0), ('G1w', 71.3, 'gar_steel', 1), ('G3b', 3.4, 'gar_redsteel', 0), ('G3b', 22.9, 'gar_redsteel', 1),
           ('G3b', 39.4, 'gar_redsteel', 1), ('G3d', 8.8, 'gar_steel', 1), ('G3d', 17.6, 'gar_redsteel', 1), ('G3d', 25.6, 'gar_redsteel', 0)]
PIPES = [('G1w', 19.4), ('G2w', 25.3), ('G2w', 34.2), ('G2w', 43.0)]        # downpipes to the ground
POLES = [(-32.6, -148.2, 8.2), (-29.8, -187.0, 8.6), (-22.6, -168.6, 7.6)]
SHED = (-46.9, -159.3, -40.2, -153.2, 0.5)                                    # the plank shed on the end of row G1w

# the ramp (laser scan): 2 decks x0..x1, the flat part, the foot of the slope, the height of the deck
RAMP = dict(decks=[(-24.15, -23.05), (-22.35, -21.25)], z0=-106.4, z1=-100.5, z2=-96.2, h=1.05, foot=-0.03)
# the fence: 2 lines with the mouth of the road to the garages between them (Street View 2011)
FENCE = [[(-21.2, -92.4), (-18.7, -98.6), (-13.3, -107.6), (-10.6, -111.6)],
         [(-4.6, -118.4), (2.7, -128.0), (8.4, -135.2), (14.1, -142.6), (20.4, -150.1), (29.0, -162.0), (32.9, -168.0)]]
MODULE, PANEL_L, PANEL_H = 1.62, 1.22, 0.49
# the unpaved ground between the rows (satellite image): points, half width
LANES = [
    ([(-29.5, -80), (-28.6, -100), (-28.3, -135), (-28.0, -166), (-32, -180), (-36, -188)], 3.0),
    ([(-57, -80), (-57, -110), (-55.0, -140), (-54, -152), (-60, -166), (-66, -172)], 4.0),
    ([(-3, -113.5), (-5.0, -122), (-4.2, -146), (2.5, -158), (13, -168), (27, -176.5), (44, -177)], 2.3),
    ([(-28, -112), (-14, -112.4), (-3, -113)], 2.0),
    ([(-104, -176), (-82, -174.5), (-69, -172), (-44, -190.5), (-30, -202), (-14, -216), (3, -230), (15, -235)], 2.8),
    ([(-97, -88), (-93, -105), (-88.5, -130), (-84, -150), (-79.5, -168)], 1.6),
    ([(-97, -86), (-79, -80.5), (-60, -77.5), (-46, -76.5)], 2.6),
]
TREES = [tuple(t) for t in json.load(open(os.path.join(ROOT, 'data', 'garages_trees.json'), encoding='utf-8'))]


def rgb(c):
    return np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)]) / 255.0


# ----------------------------------------------------------------------------- the door atlas

DIGITS = {'0': '757', '1': '262', '2': '727', '3': '737', '4': '571', '5': '747', '6': '477', '7': '711', '8': '777', '9': '771'}
GLYPH = {'0': ['111', '101', '101', '101', '111'], '1': ['010', '110', '010', '010', '111'], '2': ['111', '001', '111', '100', '111'],
         '3': ['111', '001', '111', '001', '111'], '4': ['101', '101', '111', '001', '001'], '5': ['111', '100', '111', '001', '111'],
         '6': ['111', '100', '111', '101', '111'], '7': ['111', '001', '010', '010', '010'], '8': ['111', '101', '111', '101', '111'],
         '9': ['111', '101', '111', '001', '111']}


def door_cell(k, i, u, number):
    """The colour and the height field of one gate (row 0 = its foot)."""
    S = CELL
    y, x = np.mgrid[0:S, 0:S] / S
    sd = f'gar_door:{i}'
    n0 = k.fbm(S, S, 2, 6, seed=sd + 'a')
    n1 = k.fbm(S, S, 5, 5, seed=sd + 'b')
    st = k.fbm(S, S, 3, 5, aniso=(14, 1), seed=sd + 'c')         # vertical streaks
    rng = np.random.default_rng(i + 7)
    base = rgb(u['col'])
    base = (base * 0.80 + base.mean() * 0.20) * 0.94                # the strips of Street View are more saturated than the paint
    c = base[None, None] * (0.84 + 0.32 * n0)[..., None]
    fade = np.clip((n1 - 0.52) * 3, 0, 1)[..., None] * 0.28      # the paint fades in patches
    c = c * (1 - fade) + (base * 0.6 + 0.36) * fade
    h = 0.12 * n0
    kind = u['kind']
    gap = np.abs(x - 0.5) < 0.007
    rust = np.clip((st - 0.60) * 4, 0, 1) * np.clip(0.35 + (0.5 - np.abs(y - 0.5)), 0, 1) * 0.55
    if kind == 'rust':
        rust = np.maximum(rust, np.clip((0.6 * n1 + 0.4 * k.fbm(S, S, 9, 4, seed=sd + 'd') - 0.5) * 16, 0, 1) * 0.92)
    if kind == 'plank':
        f = (x * 14) % 1
        t = rng.random(15)[(x * 14).astype(int)]
        c *= (0.8 + 0.35 * t)[..., None] * (0.85 + 0.3 * st)[..., None]
        ln = (f < 0.07)
        c[ln] *= 0.4
        h -= ln * 0.8
    elif kind == 'corr':
        w = 0.5 + 0.5 * np.sin(x * 2 * math.pi * 18)
        c *= (0.78 + 0.34 * w)[..., None]
        h += w * 1.4
        gap = gap & False
    elif kind == 'sect':
        f = (y * 14) % 1
        ln = f < 0.09
        c[ln] *= 0.45
        h -= ln * 0.8
        gap = gap & False
        rust *= 0
    else:
        for q in ([0.52] if rng.random() < 0.6 else [0.36, 0.68]):       # the seams of the sheets
            ln = np.abs(y - q - rng.uniform(-.03, .03)) < 0.005
            c[ln] *= 0.72
            h -= ln * 0.5
        rim = (np.minimum(np.minimum(x % 0.5, 0.5 - x % 0.5), np.minimum(y, 1 - y) * 0.85) < 0.02)
        h += rim * 0.5
        c[rim] *= 0.92
    c = c * (1 - rust[..., None]) + (rgb('#6a3320') * (0.7 + 0.6 * n1[..., None])) * rust[..., None]
    c *= (1 - 0.35 * np.clip(1 - y / 0.10, 0, 1) * (0.5 + n1))[..., None]          # splashes at the foot
    if kind == 'strap':
        b = (np.minimum(x, 1 - x) < 0.022) | (y > 0.975) | (np.abs(x - .5) < 0.012)
        b |= ((np.abs(y - .13) < .018) | (np.abs(y - .87) < .018)) & (np.minimum(x, 1 - x) < 0.27)
        c[b] = rgb('#1c1b1c')
        h += b * 0.8
    elif kind == 'bike':
        for cx in (0.29, 0.72):
            r = np.hypot(x - cx, (y - 0.30) * 0.85)
            c[np.abs(r - 0.15) < 0.007] = rgb('#8a5a2c')
        for (ax, ay, bx, by) in ((.29, .30, .43, .30), (.43, .30, .60, .50), (.60, .50, .38, .50), (.38, .50, .29, .30), (.43, .30, .38, .53), (.72, .30, .59, .57)):
            t = np.clip(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2), 0, 1)
            c[np.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay)) < 0.006] = rgb('#8a5a2c')
        for cx, cy, r in ((.43, .47, .07), (.55, .45, .08), (.47, .38, .05), (.57, .36, .05)):
            c[np.hypot(x - cx, y - cy) < r * (0.8 + 0.5 * n1)] = rgb('#dcd9cc')
    if kind != 'sect':
        ln = (np.abs(y - 0.5) < 0.012) & (np.abs(x - 0.5) < 0.10)      # the bar with the padlock
        c[ln] = c[ln] * 0.4
        h += ln * 0.8
    c[gap] = 0.03
    h -= gap * 1.5
    if number:
        s = 4
        for q, ch in enumerate(str(number)):
            for r, line in enumerate(GLYPH[ch]):
                for p, bit in enumerate(line):
                    if bit == '1':
                        yy, xx = S - 26 - r * s, 14 + q * 4 * s + p * s
                        c[yy - s:yy, xx:xx + s] = rgb('#d8d4c8')
    return np.clip(c, 0, 1), h


def textures(k, T):
    W, H = CELLS[0] * CELL, CELLS[1] * CELL
    col, nor = np.zeros((H, W, 3)), np.zeros((H, W, 3))
    i = 0
    for r in ROWS:
        for j, u in enumerate(r['units']):
            c, h = door_cell(k, i, u, r['num'] - j if r['num'] else None)
            a, b = i // CELLS[0] * CELL, i % CELLS[0] * CELL
            col[a:a + CELL, b:b + CELL] = c
            nor[a:a + CELL, b:b + CELL] = k.height_to_normal(h, 3.0)
            u['cell'] = i
            i += 1
    T['gar_doors'] = k.save_image('gar_doors', scaled(col), jpeg=None)
    T['gar_doors_n'] = k.save_image('gar_doors_normal', scaled(nor), True, size=ATLAS // 2)
    # the roofs and the concrete: textures of the territory (build_town.py writes them, blender/tex)
    tex = os.path.join(ROOT, 'blender', 'tex')
    for key in sorted({v for m in MATDEF.values() for v in (m[0], m[4]) if v and v.startswith('town_')} - set(T)):
        file = key[:-2] + '_normal.png' if key.endswith('_n') else key + '.jpg'
        T[key] = k.bpy.data.images.load(os.path.join(tex, file))
        if key.endswith('_n'):
            T[key].colorspace_settings.name = 'Non-Color'
    # the ground between the rows: trodden soil with fine gravel (Poly Haven dense_sand and farm_soil of web/public/soil)
    soil = os.path.join(ROOT, 'web', 'public', 'soil')
    _, a = k.load_pixels(os.path.join(soil, 'dense_sand_diff_1k.jpg'))
    _, b = k.load_pixels(os.path.join(soil, 'farm_soil_diff_1k.jpg'))
    m = np.clip((k.fbm(1024, 1024, 3, 6, seed='gar_dirt:0') - 0.42) * 4, 0, 1)[..., None]
    a, b = a[..., :3] / a[..., :3].mean((0, 1)) * rgb('#85755f'), b[..., :3] / b[..., :3].mean((0, 1)) * rgb('#6f6150')
    T['gar_dirt'] = k.save_image('gar_dirt', a * m + b * (1 - m), jpeg=1024)
    _, n = k.load_pixels(os.path.join(soil, 'farm_soil_nor_gl_1k.jpg'))
    T['gar_dirt_n'] = k.save_image('gar_dirt_normal', n[..., :3], True, size=512)


def scaled(a):
    """The atlas in ATLAS x ATLAS px (each texel = the mean of 2 x 2 samples)."""
    h, w = a.shape[:2]
    at = lambda n, m, o: np.minimum(((np.arange(ATLAS) + o) * n / ATLAS).astype(int), n - 1)
    return sum(a[np.ix_(at(h, ATLAS, i), at(w, ATLAS, j))] for i in (0.25, 0.75) for j in (0.25, 0.75)) / 4


# ----------------------------------------------------------------------------- geometry

class Row:
    """Collects the boxes of a row in the row frame and writes them to a Geo in the Blender world."""

    def __init__(self, k, g, r):
        self.k, self.g = k, g
        a, b = np.array(r['A'], float), np.array(r['B'], float)
        t = (b - a) / np.linalg.norm(b - a)
        self.a, self.t, self.i = a, t, np.array([t[1], -t[0]])       # i: into the garage
        self.l = k.Geo()

    def P(self, u, w, y):
        p = self.a + self.t * u + self.i * w
        return (p[0], -p[1], y)

    def flush(self):
        g, l = self.g, self.l
        for f, m in zip(l.F, l.M):
            pts = [self.P(*l.V[q]) for q in f]
            ln = None
            if f[0] in l.N:
                ln = []
                for q in f:
                    n = l.N[q]
                    d = self.t * n[0] + self.i * n[1]
                    ln.append((d[0], -d[1], n[2]))
            b = len(g.V)
            g.V.extend(pts)
            g.F.append(tuple(range(b, b + len(pts))))
            g.UV.extend([l.UV[q] for q in f])
            g.M.append(m)
            if ln:
                for q, v in enumerate(ln):
                    g.N[b + q] = v


def roof_mat(name, u):
    if name in FELT:
        return 'gar_felt'
    r, g, b = u['rc']
    lum = (r + g + b) / 3
    if lum > 188:
        return 'gar_white'
    if b - r > 14:
        return 'gar_blue'
    if r - g > 26:
        return 'gar_maroon'
    if lum < 105:
        return 'gar_slate_dark'
    if r - g > 9:
        return 'gar_slate_brown'
    if b >= r and lum > 147:
        return 'gar_zinc'
    return 'gar_slate'


def sheet(l, u0, u1, w0, w1, y0, y1, mat, amp=0.024, period=0.2, seg=6):
    """A corrugated sheet from the eave (w0, y0) to (w1, y1), with a face for each side."""
    n = max(2, int(round((u1 - u0) / period * seg)))
    us = np.linspace(u0, u1, n + 1)
    hs = amp * np.cos(us / period * 2 * math.pi)
    dh = -amp * 2 * math.pi / period * np.sin(us / period * 2 * math.pi)
    sl = (y1 - y0) / (w1 - w0)
    for a in range(n):
        q = [(us[a], w0, y0 + hs[a]), (us[a + 1], w0, y0 + hs[a + 1]), (us[a + 1], w1, y1 + hs[a + 1]), (us[a], w1, y1 + hs[a])]
        nn = [(-dh[a], -sl, 1), (-dh[a + 1], -sl, 1), (-dh[a + 1], -sl, 1), (-dh[a], -sl, 1)]
        nn = [tuple(np.array(v) / np.linalg.norm(v)) for v in nn]
        uv = [(p[0] / 1.6, p[1] / 1.6) for p in q]
        l.poly(q, mat, (0, 0, 1), uv=uv, ln=nn)
    # the edge of the sheet at the eave and its underside there
    for a in range(n):
        p, q = (us[a], w0, y0 + hs[a]), (us[a + 1], w0, y0 + hs[a + 1])
        r0, r1 = (us[a], w0 + 0.45, y0 + 0.45 * sl + hs[a] - 0.012), (us[a + 1], w0 + 0.45, y0 + 0.45 * sl + hs[a + 1] - 0.012)
        p2, q2 = (p[0], p[1], p[2] - 0.012), (q[0], q[1], q[2] - 0.012)
        l.poly([p2, q2, q, p], mat, (0, -1, 0))
        l.poly([p2, q2, r1, r0], mat, (0, 0, -1))


def pick(rnd, mix):
    x = rnd.random() * sum(w for _, w in mix)
    for name, w in mix:
        x -= w
        if x < 0:
            return name
    return mix[-1][0]


def boxes():
    """The numbers of all boxes: dicts with the row, the row frame and the measures (row frame; heights = game y).
    `f` = the front face, `D` = the back face, `floor`, `head` = the top of the gate, `roof` = (front, back)."""
    out = []
    for r in ROWS:
        a, b = np.array(r['A'], float), np.array(r['B'], float)
        t = (b - a) / np.linalg.norm(b - a)
        i = np.array([t[1], -t[0]])
        f = r['e0'] + (0.10 if r['parapet'] else 0.40)          # the scan has the edge of the roof
        D = DEPTH.get(r['name'], r['depth'])
        for j, u in enumerate(r['units']):
            yf, yb = u['roof']
            top = lambda w, yf=yf, yb=yb, D=D: yf + (yb - yf) / D * w - 0.05
            # a low roof over a high street: the floor is a little lower, so that a person goes in upright
            floor = min(u['sill'] + 0.05, top(f) - 0.14 - HEAD)
            head = min(floor + DOOR_H, top(f) - 0.14)
            out.append(dict(r=r, j=j, u=u, a=a, t=t, i=i, f=f, D=D, top=top, floor=floor, head=head, slope=(yb - yf) / D,
                            id=len(out), num=(r['num'] - j) if r['num'] else None))
    return out


BOXES = boxes()


def at(b, u, w):
    """Game (x, z) of a point of the row frame."""
    p = b['a'] + b['t'] * u + b['i'] * w
    return float(p[0]), float(p[1])


def clear_depth(b):
    """The free depth behind the gate, up to the shelves and the bench on the back wall."""
    return b['D'] - BACK - (b['f'] + WALL) - 0.55


def car_place(b):
    """The place of a parked car: the row frame (u, w) of its middle, or None when the box is too small. The car must
    have 0.30 m to each jamb, 0.55 m to each wall, 0.30 m to the shelves and 0.20 m under the lintel."""
    u, hw, hl, h = b['u'], *CAR
    m = (u['d0'] + u['d1']) / 2
    side = min(m - (u['u0'] + PARTY), (u['u1'] - PARTY) - m) - hw
    if (u['d1'] - u['d0']) / 2 - hw < 0.30 or side < 0.55 or b['head'] - b['floor'] - h < 0.20:
        return None
    if clear_depth(b) < CAR_IN + 2 * hl + 0.299:
        return None
    return m, b['f'] + WALL + CAR_IN + hl


def leaf_uv(c, x0, x1):
    cu, cv = c % CELLS[0] / CELLS[0], c // CELLS[0] / CELLS[1]
    du, dv, e = 1 / CELLS[0], 1 / CELLS[1], 0.006
    a, b = cu + du * (e + (1 - 2 * e) * x0), cu + du * (e + (1 - 2 * e) * x1)
    return a, b, cv + dv * e, cv + dv * (1 - e)


def build_gate(k, b):
    """The leaves of a gate as doors: 2 leaves (kind `garage`, they open outward), or one that swings up under the
    ceiling (kind `lift`: the sectional gate)."""
    u, f, floor, head = b['u'], b['f'], b['floor'], b['head']
    d0, d1, c = u['d0'], u['d1'], u['cell']
    q, m = f + SET, (d0 + d1) / 2
    s = floor + 0.02
    th = math.atan2(-b['t'][1], b['t'][0])                       # the turn of the row about the Blender Z axis
    name = f'door_Q{BLOCK[b["r"]["name"]]}_{b["id"]:03d}'

    def leaf(x0, x1, hu, tag, angle, kind, zh):
        """A leaf from x0 to x1 (row frame u) with its hinge at u = hu, built along X at the hinge."""
        px, pz = at(b, hu, q)
        hx, hy = px, -pz
        g = k.Geo()
        X0, X1 = hx + x0 - hu, hx + x1 - hu
        a0, a1, v0, v1 = leaf_uv(c, (x0 - d0) / (d1 - d0), (x1 - d0) / (d1 - d0))
        # the inside shows the half of the drawing without the number (it is on the left leaf)
        i0, i1, _, _ = leaf_uv(c, 0.5, 1.0) if tag == '_a' and kind == 'garage' else (a0, a1, 0, 0)
        for y, n, uu in ((hy, -1, (a0, a1)), (hy + LEAF, 1, (i1, i0) if tag == '_a' and kind == 'garage' else (a0, a1))):
            g.poly([(X0, y, s), (X1, y, s), (X1, y, head), (X0, y, head)], 'gar_door', (0, n, 0),
                   uv=[(uu[0], v0), (uu[1], v0), (uu[1], v1), (uu[0], v1)] if n < 0 else [(uu[0], v0), (uu[1], v0), (uu[1], v1), (uu[0], v1)])
        mu, mv = (a0 + a1) / 2, (v0 * 3 + v1) / 4
        for pts, n in (([(X0, hy, s), (X0, hy + LEAF, s), (X0, hy + LEAF, head), (X0, hy, head)], (-1, 0, 0)),
                       ([(X1, hy, s), (X1, hy + LEAF, s), (X1, hy + LEAF, head), (X1, hy, head)], (1, 0, 0)),
                       ([(X0, hy, s), (X1, hy, s), (X1, hy + LEAF, s), (X0, hy + LEAF, s)], (0, 0, -1)),
                       ([(X0, hy, head), (X1, hy, head), (X1, hy + LEAF, head), (X0, hy + LEAF, head)], (0, 0, 1))):
            g.poly(pts, 'gar_door', n, uv=[(mu, mv)] * 4)
        if kind == 'garage':
            e, o = (X0, X1) if hu == d0 else (X1, X0)              # the edge at the hinge, the free edge
            sg = 1 if o > e else -1
            for z in (s + 0.28, head - 0.28):
                k.box(g, min(e, e + sg * 0.10), max(e, e + sg * 0.10), hy - 0.012, hy, z - 0.05, z + 0.05, 'gar_black')
            zm = s + 1.05
            k.box(g, min(o - sg * 0.10, o - sg * 0.03), max(o - sg * 0.10, o - sg * 0.03), hy - 0.03, hy, zm - 0.09, zm + 0.09, 'gar_black')
            # the frame of angle steel on the inside
            i0, i1 = hy + LEAF, hy + LEAF + 0.03
            for z in (s + 0.02, (s + head) / 2, head - 0.06):
                k.box(g, X0 + 0.02, X1 - 0.02, i0, i1, z, z + 0.04, 'gar_redsteel')
        k.DOORS.append((f'{name}{tag}', g, (hx, hy, zh), angle, kind, True))
        k.DOOR_TURN[f'{name}{tag}'] = th
    if u['kind'] == 'sect':
        leaf(d0 + 0.01, d1 - 0.01, (d0 + d1) / 2, '_a', math.radians(83), 'lift', head)
    else:
        leaf(d0 + 0.008, m - 0.004, d0, '_a', -OPEN, 'garage', s)
        leaf(m + 0.004, d1 - 0.008, d1, '_b', OPEN, 'garage', s)
    b['doors'] = [n for n, *_ in k.DOORS if n.startswith(name)]


def build_box(k, L, S, C, b):
    """One box: walls, floor, ceiling and roof (`L`, the solid of the row), the small parts (`S`, no collision), the
    collision of parts of `S` (`C`)."""
    r, u, f, D, top, floor, head, slope = (b[q] for q in ('r', 'u', 'f', 'D', 'top', 'floor', 'head', 'slope'))
    rnd = random.Random(f'garage:{b["id"]}')
    par, U, j = r['parapet'], r['units'], b['j']
    a, e, d0, d1 = u['u0'], u['u1'], u['d0'], u['d1']
    base, t0 = floor - 0.75, top(f)
    ceil = lambda w: top(w) - 0.12
    fi, Di = f + WALL, D - BACK
    a1, e1 = a + (PARTY if j else WALL), e - (PARTY if j < len(U) - 1 else WALL)
    # the front wall: 2 piers, the lintel, the sill; its inner face is above the floor only
    face = lambda n, c, v: {'-y': 'gar_brick', '+y': None, '-x': 'gar_brick', '+x': 'gar_brick', '-z': 'gar_brick', '+z': None}[n]
    for x0, x1, z0, z1 in ((a, d0, base, t0), (d1, e, base, t0), (d0, d1, head, t0)):
        k.box(L, x0, x1, f, fi, z0, z1, face)
    k.box(L, d0, d1, f, fi, base, floor, lambda n, c, v: 'gar_concrete' if n in ('-y', '+z') else None)
    P = lambda pts, m, n: L.poly(pts, m, n)
    for x0, x1, z0 in ((a1, d0, floor), (d1, e1, floor), (d0, d1, head)):
        P([(x0, fi, z0), (x1, fi, z0), (x1, fi, ceil(fi)), (x0, fi, ceil(fi))], 'gar_inner', (0, 1, 0))
    # the outer faces of the sides and of the back (between two boxes they are inside the wall or show the step of the roofs)
    for x, nx in ((a, -1), (e, 1)):
        P([(x, f, base), (x, D, base), (x, D, top(D)), (x, f, t0)], 'gar_brick', (nx, 0, 0))
    P([(a, D, base), (e, D, base), (e, D, top(D)), (a, D, top(D))], 'gar_brick', (0, 1, 0))
    # the room
    for x, nx in ((a1, 1), (e1, -1)):
        P([(x, fi, floor), (x, Di, floor), (x, Di, ceil(Di)), (x, fi, ceil(fi))], 'gar_inner', (nx, 0, 0))
    P([(a1, Di, floor), (e1, Di, floor), (e1, Di, ceil(Di)), (a1, Di, ceil(Di))], 'gar_inner', (0, -1, 0))
    P([(a1, fi, floor), (e1, fi, floor), (e1, Di, floor), (a1, Di, floor)], 'gar_floor', (0, 0, 1))
    P([(a1, fi, ceil(fi)), (e1, fi, ceil(fi)), (e1, Di, ceil(Di)), (a1, Di, ceil(Di))], 'gar_ceil', (0, 0, -1))
    # a ramp of concrete from the ground to the floor, so that a car goes in without a step
    rw = 0.7
    L.poly([(d0 - 0.05, f - rw, floor - 0.14), (d1 + 0.05, f - rw, floor - 0.14), (d1 + 0.05, f, floor), (d0 - 0.05, f, floor)], 'gar_concrete', (0, 0, 1))
    for x, nx in ((d0 - 0.05, -1), (d1 + 0.05, 1)):
        L.poly([(x, f - rw, floor - 0.30), (x, f, floor - 0.30), (x, f, floor), (x, f - rw, floor - 0.14)], 'gar_concrete', (nx, 0, 0))
    # the lintel channel or the red bricks at the corners of the gate
    if par or u['kind'] == 'sect':
        k.box(S, d0 - 0.28, d1 + 0.28, f - 0.015, f + 0.02, head, head + 0.09, 'gar_redsteel')
    else:
        for x0, x1 in ((d0 - 0.36, d0 - 0.12), (d1 + 0.12, d1 + 0.36)):
            for z in (floor + 0.18, head - 0.22):
                if x0 > a and x1 < e:
                    k.box(S, x0, x1, f - 0.004, f + 0.02, z, z + 0.085, 'gar_redbrick', skip=('+y',))
    if r['name'] == 'G1e' and 6 <= j <= 14 and j % 2 == 0:                          # toothed quoins of red brick
        for x0, sx in ((d0, -1), (d1, 1)):
            for n in range(int((head - floor) / 0.088)):
                w = 0.25 if n % 2 else 0.12
                if n % 4 < 2:
                    k.box(S, min(x0, x0 + sx * w), max(x0, x0 + sx * w), f - 0.004, f + 0.02, floor + n * 0.088 + .005, floor + n * 0.088 + 0.08, 'gar_redbrick', skip=('+y',))
    # the roof: the sheets are drawn in waves, a flat slab collides
    yf, yb = u['roof']
    m = roof_mat(r['name'], u)
    o = f - (0.12 if par else 0.42)
    slab = [(a, o, yf + slope * o - 0.05), (e, o, yf + slope * o - 0.05), (e, D, yb - 0.05), (a, D, yb - 0.05)]
    slab += [(p[0], p[1], p[2] + 0.07) for p in slab]
    if m == 'gar_felt':
        k.hexa(L, slab, m)
        k.box(S, a, e, o - 0.012, o, yf - 0.13, yf + 0.03, 'gar_steel')
    else:
        k.hexa(C, slab, m)
        flat = m in ('gar_zinc', 'gar_white', 'gar_blue', 'gar_maroon')
        z = rnd.uniform(-0.012, 0.012)
        sheet(S, a - 0.03, e + 0.05, o, D + 0.02, yf + slope * o + z, yb + z, m, amp=0.014 if flat else 0.024)
        k.box(S, a, e, f - 0.05, f, t0 - 0.13, t0, 'gar_wood')
        if not par:
            for x in np.arange(a + 0.3, e, 0.9):
                k.box(S, x, x + 0.06, o + 0.06, f, t0 - 0.09, t0 - 0.02, 'gar_wood')
    # the things on the back wall: shelves with jars and cans, a bench, tyres
    def solid(x0, x1, w0, w1, z0, z1, m):
        k.box(C, x0, x1, w0, w1, z0, z1, m)
    small = r['name'] == 'G4b'
    if not small:
        kind = rnd.choice(('shelf', 'shelf', 'bench', 'both', 'tyres'))
        x0, x1 = a1 + 0.12, e1 - 0.12
        if kind in ('shelf', 'both', 'tyres'):
            q = x1 - rnd.uniform(1.4, 2.2) if kind == 'both' else x0
            for z in (1.15, 1.55, 1.92) if ceil(Di) - floor > 2.15 else (1.10, 1.48):
                k.box(S, q, x1, Di - 0.32, Di - 0.01, floor + z, floor + z + 0.03, 'gar_shelf')
                x = q + 0.08
                while x < x1 - 0.15:
                    w = rnd.choice((0.05, 0.05, 0.055, 0.08, 0.11))
                    h = {0.05: 0.17, 0.055: 0.24, 0.08: 0.20, 0.11: 0.18}[w]
                    if rnd.random() < 0.62:
                        mm = rnd.choice(('gar_jar', 'gar_jar', 'gar_steel', 'gar_redsteel', 'gar_black', 'gar_white')) if w < 0.1 else rnd.choice(('gar_shelf', 'gar_tool'))
                        if w < 0.1:
                            k.cylinder(S, x + w, Di - 0.16, floor + z + 0.03, floor + z + 0.03 + h, w, mm, 8)
                        else:
                            k.box(S, x, x + 2 * w, Di - 0.29, Di - 0.06, floor + z + 0.03, floor + z + 0.03 + h, mm)
                    x += 2 * w + rnd.uniform(0.03, 0.18)
            for x in (q + 0.05, (q + x1) / 2, x1 - 0.09):
                k.box(S, x, x + 0.04, Di - 0.30, Di - 0.26, floor, floor + (1.95 if ceil(Di) - floor > 2.15 else 1.51), 'gar_shelf')
            solid(q, x1, Di - 0.32, Di, floor + 1.10, floor + 1.18, 'gar_shelf')
        if kind in ('bench', 'both'):
            q = x0 + rnd.uniform(1.3, 1.9)
            k.box(S, x0, q, Di - 0.52, Di - 0.02, floor + 0.80, floor + 0.86, 'gar_shelf')
            for x in (x0 + 0.03, q - 0.09):
                for w in (Di - 0.49, Di - 0.11):
                    k.box(S, x, x + 0.06, w, w + 0.06, floor, floor + 0.80, 'gar_shelf')
            k.box(S, x0 + 0.15, x0 + 0.33, Di - 0.46, Di - 0.22, floor + 0.86, floor + 1.02, 'gar_tool')      # the vice
            k.box(S, x0 + 0.20, x0 + 0.28, Di - 0.54, Di - 0.46, floor + 0.93, floor + 1.02, 'gar_steel')
            k.box(S, q - 0.55, q - 0.12, Di - 0.40, Di - 0.20, floor + 0.86, floor + 1.04, 'gar_redsteel')     # the tool box
            solid(x0, q, Di - 0.52, Di, floor + 0.78, floor + 0.88, 'gar_shelf')
        if kind == 'tyres' or rnd.random() < 0.35:
            n = rnd.randint(2, 4)
            x = a1 + 0.36 if kind != 'bench' and kind != 'both' else e1 - 0.36
            for q in range(n):
                k.cylinder(S, x, Di - 0.36, floor + 0.17 * q, floor + 0.17 * q + 0.155, 0.30, 'gar_rubber', 16)
                k.cylinder(S, x, Di - 0.36, floor + 0.17 * q + 0.155, floor + 0.17 * q + 0.165, 0.17, 'gar_steel', 12)
            solid(x - 0.27, x + 0.27, Di - 0.63, Di - 0.09, floor, floor + 0.17 * n, 'gar_rubber')
    # the lamp and its switch (beside the gate, at the latch side of the player's right hand)
    lamp = 'bulkhead' if small else pick(rnd, LAMP_MIX)
    um, wm = (a1 + e1) / 2, (fi + Di) / 2
    if lamp == 'bulb_wall':
        lu, lw, ly, n = um, Di, floor + min(1.95, ceil(Di) - floor - 0.25), -b['i']
        if ceil(Di) - floor < 2.2:
            ly = ceil(Di) - 0.18
    else:
        lu, lw, ly, n = um, wm, ceil(wm), b['i']
    x, z = at(b, lu, lw)
    pts = [at(b, uu, ww) for uu in (a1, e1) for ww in (fi, Di)]
    xs, zs = [p[0] for p in pts], [p[1] for p in pts]
    sw = len(k.SWITCHES)
    side = d1 + 0.22 if e1 - d1 > 0.32 else d0 - 0.22
    sx, sz = at(b, side, fi)
    r3 = lambda v: round(float(v), 3)
    block = f'Q{BLOCK[r["name"]]}'
    k.LAMPS.append(dict(k=lamp, p=[r3(x), r3(ly), r3(z)], r=round(math.atan2(n[0], n[1]), 4), lvl='G', apt=None, name='Гараж',
                        rooms=[[r3(min(xs)), r3(max(xs)), r3(min(zs)), r3(max(zs))]], sw=sw, h=H, sec=block, sky=0.12,
                        size=[r3(e1 - a1), r3(Di - fi)]))
    k.SWITCHES.append(dict(p=[r3(sx), r3(floor + 1.35), r3(sz)], r=round(math.atan2(b['i'][0], b['i'][1]), 4), lamps=[len(k.LAMPS) - 1], h=H))
    b['sw'], b['lamp'] = sw, len(k.LAMPS) - 1
    # for the grid of the lamps (lights.js): the room to the middle of its walls, and the ceiling at the front and the back
    b['room'] = dict(q=[[r3(c) for c in at(b, uu, ww)] for uu, ww in ((a1 - 0.06, f + SET + LEAF / 2), (e1 + 0.06, f + SET + LEAF / 2), (e1 + 0.06, Di + 0.08), (a1 - 0.06, Di + 0.08))],
                     y=[r3(floor), r3(ceil(f) + 0.06), r3(ceil(Di) + 0.06)])


def build_row(k, g, s, c, r, bs):
    """The boxes `bs` of row `r`: the solid (`g`), the parts without collision (`s`), the collision helper (`c`)."""
    RS, RD, RC = Row(k, g, r), Row(k, s, r), Row(k, c, r)
    for b in bs:
        build_box(k, RS.l, RD.l, RC.l, b)
        build_gate(k, b)
    l, U, f = RD.l, r['units'], bs[0]['f']
    if r['name'] in ('G2e', 'G4', 'G6', 'G5'):                                    # the cable on the front
        for p, u in zip(U, U[1:]):
            z0, z1 = p['roof'][0] - 0.36, u['roof'][0] - 0.36
            k.beam(l, ((p['u0'] + p['u1']) / 2, f - 0.02, z0), ((u['u0'] + u['u1']) / 2, f - 0.02, z1), 0.03, 0.03, 'gar_black')
            k.box(l, p['u1'] - 0.07, p['u1'] + 0.07, f - 0.07, f, z0 - 0.07, z0 + 0.07, 'gar_black')
    if r['name'] == 'G3e':                                                        # pebble panels of the high end box
        u, D = U[0], bs[0]['D']
        y0, y1 = u['sill'] + 0.75, u['roof'][1] - 0.35
        l.poly([(u['u0'] - .02, f + .35, y0), (u['u0'] - .02, D - .2, y0), (u['u0'] - .02, D - .2, y1), (u['u0'] - .02, f + .35, y1)], 'gar_pebble', (-1, 0, 0))
        l.poly([(.4, D + .02, y0), (u['u1'] - .3, D + .02, y0), (u['u1'] - .3, D + .02, y1), (.4, D + .02, y1)], 'gar_pebble', (0, 1, 0))
    near = lambda x: next((b for b in bs if b['u']['u0'] <= x <= b['u']['u1']), bs[-1])
    for n, x, m, legs in BARRELS:
        if n != r['name']:
            continue
        b = near(x)
        y0, ry, w = b['floor'] - 0.05, b['u']['roof'][0], f - 0.40
        z = y0 + (0.45 if legs else 0.05)
        k.cylinder(l, x, w, z, z + 0.88, 0.29, m, 16)
        for q in (0.29, 0.58):
            k.cylinder(l, x, w, z + q, z + q + 0.025, 0.305, m, 16)
        if legs:
            for sx in (-0.2, 0.2):
                for sy in (-0.2, 0.2):
                    k.beam(l, (x + sx, w + sy, y0 - 0.15), (x + sx, w + sy, z + 0.02), 0.035, 0.035, m)
        k.box(RC.l, x - 0.26, x + 0.26, w - 0.26, w + 0.26, y0 - 0.1, z + 0.88, m)
        pm = 'gar_steel' if m != 'gar_redsteel' else m
        k.cylinder(l, x, w, z + 0.86, ry - 0.12, 0.05, pm, 8)
        k.box(l, max(U[0]['u0'], x - 2.1), min(U[-1]['u1'], x + 2.1), f - 0.50, f - 0.42, ry - 0.14, ry - 0.07, pm)
    for n, x in PIPES:
        if n == r['name']:
            b = near(x)
            k.cylinder(l, x, f - 0.09, b['floor'] - 0.15, b['u']['roof'][0] - 0.12, 0.05, 'gar_steel', 8)
    for R in (RS, RD, RC):
        R.flush()


def B(x, z, y):
    return (x, -z, y)


def tube(k, g, pts, r, mat, n=8, closed=False):
    """A pipe along the points (Blender world), with mitred corners."""
    pts = [np.array(p, float) for p in pts]
    m = len(pts)
    rings = []
    for i, p in enumerate(pts):
        a = pts[i - 1] if i or closed else p
        b = pts[(i + 1) % m] if i < m - 1 or closed else p
        d = b - a
        d /= np.linalg.norm(d)
        s = np.cross(d, (0, 0, 1.0))
        if np.linalg.norm(s) < 0.05:
            s = np.cross(d, (1.0, 0, 0)) if not rings else rings[-1][1]
            s = s - d * (s @ d)
        s /= np.linalg.norm(s)
        if rings and s @ rings[-1][1] < 0:
            s = -s
        q = np.cross(s, d)
        rings.append(([(s * math.cos(2 * math.pi * j / n) + q * math.sin(2 * math.pi * j / n)) for j in range(n)], s, p))
    L = 0
    for i in range(m if closed else m - 1):
        (na, _, pa), (nb, _, pb) = rings[i], rings[(i + 1) % m]
        ln = np.linalg.norm(pb - pa)
        for j in range(n):
            j2 = (j + 1) % n
            q = [tuple(pa + na[j] * r), tuple(pa + na[j2] * r), tuple(pb + nb[j2] * r), tuple(pb + nb[j] * r)]
            g.poly(q, mat, tuple(na[j] + na[j2]), uv=[(j / n * .4, L), (j2 / n * .4, L), (j2 / n * .4, L + ln), (j / n * .4, L + ln)],
                   ln=[tuple(na[j]), tuple(na[j2]), tuple(nb[j2]), tuple(nb[j])])
        L += ln


def build_fence(k, g, gy, c):
    """The low pipe fence of the owner's photo: posts, between them a frame of pipe with round corners and 3 bars at one
    of its ends, held by 2 short pipes at each side."""
    mat = 'gar_pipe'
    n = 0
    for line in FENCE:
        P = [np.array(p, float) for p in line]
        L = [0]
        for a, b in zip(P, P[1:]):
            L.append(L[-1] + np.linalg.norm(b - a))
        cnt = int(L[-1] // MODULE)
        at = lambda s: next((P[i] + (P[i + 1] - P[i]) * (s - L[i]) / (L[i + 1] - L[i]) for i in range(len(P) - 1) if s <= L[i + 1] + 1e-6), P[-1])
        rnd = random.Random(len(line))
        posts = []
        for i in range(cnt + 1):
            p = at(i * MODULE)
            y = gy(*p)
            posts.append((p, y))
            lean = (rnd.uniform(-.025, .025), rnd.uniform(-.025, .025))
            tube(k, g, [B(p[0], p[1], y - 0.3), B(p[0] + lean[0], p[1] + lean[1], y + 0.76 + rnd.uniform(-.02, .02))], 0.024, mat)
            top = B(p[0] + lean[0], p[1] + lean[1], y + 0.76)
            k.box(g, top[0] - .02, top[0] + .02, top[1] - .02, top[1] + .02, top[2] - .01, top[2] + .018, mat)
        for (pa, ya), (pb, yb) in zip(posts, posts[1:]):
            d = pb - pa
            ln = np.linalg.norm(d)
            o = (ln - PANEL_L) / 2
            tilt = rnd.uniform(-.02, .02)

            def Q(s, h):
                q = pa + d * (s / ln)
                return B(q[0], q[1], ya + (yb - ya) * s / ln + 0.20 + h + tilt * (s / ln - .5))
            for h in (0.03, 0.27, 0.49):                       # collision: 3 rails instead of the round pipes
                k.beam(c, Q(0, h), Q(ln, h), 0.05, 0.05, mat)
            rr = 0.13
            pts = []
            for cx, cy, a0 in ((o + PANEL_L - rr, rr, -90), (o + PANEL_L - rr, PANEL_H - rr, 0), (o + rr, PANEL_H - rr, 90), (o + rr, rr, 180)):
                for q in range(0, 91, 18):
                    t = math.radians(a0 + q)
                    pts.append(Q(cx + rr * math.cos(t), cy + rr * math.sin(t)))
            tube(k, g, pts, 0.017, mat, closed=True)
            side = (0, 0, 1, 0, 1, 1)[n % 6]
            for e in (0.19, 0.29, 0.39):
                x = o + (e if not side else PANEL_L - e)
                tube(k, g, [Q(x, 0.0), Q(x, PANEL_H)], 0.013, mat, n=6)
            for h in (0.17, 0.32):
                tube(k, g, [Q(0, h), Q(o, h)], 0.014, mat, n=6)
                tube(k, g, [Q(ln - o, h), Q(ln, h)], 0.014, mat, n=6)
            n += 1


def build_ramp(k, g, gy, d):
    """The car ramp: 2 decks of planks and sheet steel in frames of channel steel, on trestles with concrete pads."""
    R = RAMP
    S, W = 'gar_steel', 'gar_wood'
    xm = (R['decks'][0][0] + R['decks'][1][1]) / 2
    top = gy(xm, R['z0']) + R['h']
    foot = gy(xm, R['z2']) + R['foot']
    y = lambda z: top if z <= R['z1'] else top + (foot - top) * (z - R['z1']) / (R['z2'] - R['z1'])
    for x0, x1 in R['decks']:
        for za, zb in ((R['z0'], R['z1']), (R['z1'], R['z2'])):
            for x in (x0 + 0.04, x1 - 0.04):                                          # the channels
                k.beam(g, B(x, za, y(za) - 0.09), B(x, zb, y(zb) - 0.09), 0.07, 0.20, S)
                k.beam(g, B(x, za, y(za) + 0.03), B(x, zb, y(zb) + 0.03), 0.09, 0.04, S)
            if za == R['z0']:
                n = 5
                w = (x1 - x0 - 0.2) / n
                for i in range(n):                                                      # planks along the deck
                    x = x0 + 0.1 + w * (i + .5)
                    k.beam(g, B(x, za + .01, top - 0.02), B(x, zb, top - 0.02), w - 0.012, 0.05, W)
            else:
                k.beam(g, B((x0 + x1) / 2, za, y(za) - 0.005), B((x0 + x1) / 2, zb, y(zb) - 0.005), x1 - x0 - 0.16, 0.02, 'gar_rust')
                for t in np.arange(0.06, 1, 0.085):                                     # the grip bars of the slope
                    z = za + (zb - za) * t
                    k.box(d, x0 + 0.1, x1 - 0.1, -z - .015, -z + .015, y(z) + .002, y(z) + 0.022, 'gar_rust')
        for z in (R['z0'] + 0.25, -104.0, -101.7, -99.7):                              # the trestles
            gr = gy((x0 + x1) / 2, z)
            h = y(z) - 0.19
            k.box(g, x0 - 0.25, x1 + 0.25, -z - 0.28, -z + 0.28, gr - 0.3, gr + 0.05, 'gar_concrete')
            k.box(g, x0 - 0.02, x1 + 0.02, -z - 0.06, -z + 0.06, h - 0.11, h, S)
            for x, s in ((x0 + 0.08, -1), (x1 - 0.08, 1)):
                for dz in (-0.17, 0.17):
                    k.beam(g, B(x + s * 0.12, z + dz, gr + 0.04), B(x, z + dz * .2, h - 0.1), 0.07, 0.07, S)
                k.beam(g, B(x + s * .07, z - .13, gr + 0.3), B(x + s * .07, z + .13, gr + 0.3), 0.04, 0.04, S)
            if h - gr > 0.5:
                k.beam(g, B(x0 + .02, z, gr + 0.32), B(x1 - .02, z, gr + 0.32), 0.05, 0.05, S)
        k.box(g, x0, x1, -R['z0'] - 0.03, -R['z0'] + 0.06, top - 0.02, top + 0.14, 'gar_rust')        # the stop at the end
    z = R['z0'] + 0.9                                                                    # the portal for a lamp
    xa, xb = R['decks'][0][0] - 0.35, R['decks'][1][1] + 0.35
    ya, yb = gy(xa, z), gy(xb, z)
    tube(k, g, [B(xa, z, ya - .3), B(xa, z, top + 2.05), B(xb, z, top + 2.05), B(xb, z, yb - .3)], 0.03, S)
    z = R['z1'] + 0.7                                                                    # the yellow guard between the decks
    for x in (R['decks'][1][0] - 0.05, ):
        yy = y(z)
        # no collision: it stands higher than the bumper of a car that goes over it
        tube(k, d, [B(x, z, yy - .1), B(x, z, yy + .5), B(x, z + .62, y(z + .62) + .5), B(x, z + .62, y(z + .62) - .1)], 0.016, 'gar_yellow')
    x, z = -20.1, -107.0                                                                 # the ash bin and the barrel
    b = gy(x, z) - 0.10
    c = [(x - .42, -z - .28, b + .12), (x + .42, -z - .28, b + .12), (x + .42, -z + .28, b + .12), (x - .42, -z + .28, b + .12),
         (x - .58, -z - .42, b + .85), (x + .58, -z - .42, b + .85), (x + .58, -z + .42, b + .85), (x - .58, -z + .42, b + .85)]
    k.hexa(g, c, S)
    k.box(g, x - .62, x + .62, -z - .46, -z + .46, b + .84, b + .89, S)
    b = gy(-19.0, -106.2) - 0.03
    k.cylinder(g, -19.0, 106.2, b, b + .88, .29, 'gar_rust', 18)
    for q in (0.0, .29, .58, .85):
        k.cylinder(g, -19.0, 106.2, b + q, b + q + .03, .305, 'gar_rust', 18)


def build_extras(k, g, gy):
    x0, z0, x1, z1, y = SHED
    b = gy((x0 + x1) / 2, z0) - 0.4
    c = [(x0, -z1, b), (x1, -z1, b), (x1, -z0, b), (x0, -z0, b), (x0, -z1, y - .05), (x1, -z1, y - .25), (x1, -z0, y - .25), (x0, -z0, y - .05)]
    k.hexa(g, c, 'gar_wood')
    r = [(x0 - .3, -z1 - .25, y), (x1 + .3, -z1 - .25, y - .2), (x1 + .3, -z0 + .25, y - .2), (x0 - .3, -z0 + .25, y)]
    k.hexa(g, r + [(p[0], p[1], p[2] + .05) for p in r], 'gar_slate_dark')
    for x, z, h in POLES:
        b = gy(x, z)
        k.box(g, x - .1, x + .1, -z - .24, -z - .06, b - .3, b + 2.2, 'gar_concrete')
        tube(k, g, [(x, -z, b + .3), (x + .05, -z, b + h)], 0.11, 'gar_wood', n=10)
        k.box(g, x - .5, x + .5, -z - .04, -z + .04, b + h - .5, b + h - .4, 'gar_wood')
        for q in (-.42, .42):
            k.cylinder(g, x + q, -z, b + h - .4, b + h - .24, .035, 'gar_white', 8)
    # the concrete slabs of the court between the rows of G3
    for i in range(6):
        for j in range(4):
            u, w = -88.6 + i * 2.55 + j * .30, -105.4 + j * 2.75 + i * .35
            if w > -95.5 + 0.1 * i:
                continue
            q = [(u, w), (u + 2.5, w + .33), (u + 2.2, w + 3.0), (u - .30, w + 2.68)]
            g.poly([B(a, c, gy(a, c) + .035) for a, c in q], 'gar_concrete', (0, 0, 1))


def rings():
    """The footprints of the rows (game x, z): the ground under them is bare soil."""
    out = []
    for r in ROWS:
        bs = [b for b in BOXES if b['r'] is r]
        b, u0, u1 = bs[0], r['units'][0]['u0'], r['units'][-1]['u1']
        out.append([at(b, u, w) for u, w in ((u0, b['f']), (u1, b['f']), (u1, b['D']), (u0, b['D']))])
    return out


def dirt():
    """The unpaved ground between the rows: polygons of game (x, z); they can overlap."""
    out = []
    for pts, hw in LANES:
        out += strip(pts, 2 * hw)
    for b in BOXES:                                              # the ways to the gates
        u, f = b['u'], b['f']
        m = (u['d0'] + u['d1']) / 2
        out.append([at(b, m + x, w) for x, w in ((-1.15, f - 4.5), (1.15, f - 4.5), (1.35, f + 0.05), (-1.35, f + 0.05))])
    out += strip([(-22.7, -106.8), (-22.7, -92), (-24.5, -84)], 3.2)      # the ramp and its way to the road
    return [fine(p) for p in out + rings()]


def fine(ring, step=1.5):
    """The ring with a point each `step` m or less: an edge of the ground mesh is straight between its points, a long one
    would cut through the relief."""
    out = []
    for (ax, az), (bx, bz) in zip(ring, ring[1:] + ring[:1]):
        n = max(1, math.ceil(math.hypot(bx - ax, bz - az) / step))
        out += [(ax + (bx - ax) * i / n, az + (bz - az) * i / n) for i in range(n)]
    return out


def strip(points, width):
    h = width / 2
    out = []
    for (ax, az), (bx, bz) in zip(points, points[1:]):
        l = math.hypot(bx - ax, bz - az)
        nx, nz = (az - bz) / l * h, (bx - ax) / l * h
        out.append([(ax + nx, az + nz), (bx + nx, bz + nz), (bx - nx, bz - nz), (ax - nx, az - nz)])
    r = h / math.cos(math.pi / 12)
    for x, z in points[1:-1]:
        out.append([(x + r * math.cos(i * math.pi / 6), z + r * math.sin(i * math.pi / 6)) for i in range(12)])
    return out


def level(grid, X, Z):
    """The ground under the floors of the boxes (6 cm below the floor), level in front of the gates to 1.0 m, over to
    the terrain in 1.6 m. `grid` = the heights at the game points X, Z (build_site.py `levels`)."""
    out, best = grid.copy(), np.zeros(grid.shape)
    inside = np.full(grid.shape, np.inf)
    for r in ROWS:
        bs = [b for b in BOXES if b['r'] is r]
        b = bs[0]
        px, pz = X - b['a'][0], Z - b['a'][1]
        u, w = px * b['t'][0] + pz * b['t'][1], px * b['i'][0] + pz * b['i'][1]
        u0, u1, f, D = r['units'][0]['u0'], r['units'][-1]['u1'], b['f'], b['D']
        y = np.interp(u, [(q['u']['d0'] + q['u']['d1']) / 2 for q in bs], [q['floor'] for q in bs])
        d = np.hypot(np.maximum(np.maximum(u0 - 0.3 - u, 0), u - u1 - 0.3), np.maximum(np.maximum(f - 1.0 - w, 0), w - D - 0.3))
        t = np.clip(d / 1.6, 0, 1)
        k = 1 - t * t * (3 - 2 * t)
        near = k > best
        # a box floor steps by up to 5 cm to its neighbour: the ground is under the lower one
        out = np.where(near, grid + (y - 0.12 - grid) * k, out)
        best = np.maximum(best, k)
        under = (u > u0 - 0.8) & (u < u1 + 0.8) & (w > f - 0.7) & (w < D + 0.8)
        inside = np.where(under, np.minimum(inside, y - 0.14), inside)      # two rows back to back: the lower floor
    return np.minimum(out, inside)


def trees():
    """The trees of the laser scan round the garages: (x, z, height, kind)."""
    rnd = random.Random('garage:trees')
    out = []
    for x, z, h in TREES:
        if 0 < x < 30 and z > -166:
            kind = 'willow'
        elif abs(x + 25) < 1.2 and abs(z + 100) < 1.5:
            kind = 'maple'
        else:
            kind = rnd.choices(('birch', 'linden', 'maple'), (3, 4, 3))[0] if h > 9 else rnd.choice(('maple', 'rowan', 'rowan'))
        out.append((x, z, h, kind))
    return out


def build(k, gy):
    """All parts as {name: Geo}; the leaves go to k.DOORS, the lamps to k.LAMPS, the switches to k.SWITCHES.
    `gy(x, z)`: the height of the ground (game y)."""
    G = {}
    for r in ROWS:
        n = f'Q{BLOCK[r["name"]]}_site'
        g, s, c = (G.setdefault(f'{p}__{n}', k.Geo()) for p in ('solid', 'deco', 'col'))
        build_row(k, g, s, c, r, [b for b in BOXES if b['r'] is r])
    yard, deco, col = (G.setdefault(n, k.Geo()) for n in ('solid__Q9_site', 'deco__Q9_site', 'col__Q9_site'))
    build_fence(k, deco, gy, col)
    build_ramp(k, yard, gy, deco)
    build_extras(k, yard, gy)
    small = [b['id'] for b in BOXES if car_place(b) is None]
    print(f'garages: {len(BOXES)} boxes, a car fits in {len(BOXES) - len(small)}, not in {small}')
    return G


def plan():
    """The rows for the wall holes. The row frame: game (x, z) = `a` + `t` u + (t[1], -t[0]) w, u from 0, w = 0 on the front
    face, `D` = the back face, `block` = Q<n> of the cells. A box: `u` = its sides, `d` = the sides of the gate, `floor`,
    `head` = the top of the gate, `top` = the height of the walls under the roof at the front and at the back face,
    `eave` = how far the roof stands out in front of the front face."""
    out = []
    for r in ROWS:
        bs = [b for b in BOXES if b['r'] is r]
        b, u0 = bs[0], r['units'][0]['u0']
        n = lambda v: round(float(v), 3)
        out.append(dict(a=[n(c) for c in at(b, u0, b['f'])], t=[round(float(c), 6) for c in b['t']], D=n(b['D'] - b['f']), block=BLOCK[r['name']],
                        eave=0.12 if r['parapet'] else 0.42,
                        boxes=[dict(u=[n(q['u']['u0'] - u0), n(q['u']['u1'] - u0)], d=[n(q['u']['d0'] - u0), n(q['u']['d1'] - u0)], floor=n(q['floor']),
                                    head=n(q['head']), top=[n(q['top'](q['f'])), n(q['top'](q['D']))]) for q in bs]))
    return out


def meta(numbers):
    """k16_meta.json `gar`. `numbers(name)` = the number of a door in the game, `numbers.sw(i)` = that of a switch."""
    gates = []
    for b in BOXES:
        u = b['u']
        m = (u['d0'] + u['d1']) / 2
        r3 = lambda v: round(float(v), 3)
        x, z = at(b, m, b['f'])
        g = dict(d=[numbers.door(n) for n in b['doors']], a=[round(-OPEN, 4), round(OPEN, 4)] if len(b['doors']) == 2 else [round(math.radians(83), 4)],
                 sw=numbers.switch(b['sw']), lamp=numbers.lamp(b['lamp']), c=[r3(x), r3(b['floor']), r3(z)], n=[r3(-b['i'][0]), r3(-b['i'][1])],
                 q=b['room']['q'], y=b['room']['y'], num=b['num'])
        c = car_place(b)
        if c:
            back = random.Random(f'garage:car:{b["id"]}').random() < 0.3        # some drivers park with the tail first
            x, z = at(b, *c)
            fx, fz = (-b['i'] if back else b['i'])
            g['car'] = [r3(x), r3(b['floor']), r3(z), round(math.atan2(-fx, -fz), 4)]
        gates.append(g)
    return dict(name='Гаражи · Kalkūni', gates=gates, rows=[[[round(x, 2), round(z, 2)] for x, z in r] for r in rings()],
                area=[list(p) for p in KEEP], plan=plan())


# ----------------------------------------------------------------------------- the preview

ROAD = [(-21.3, -70), (-21.3, -81.6), (-2.4, -113.0), (29.3, -158.1), (37.3, -167.4), (45.9, -176.0), (60, -189)]


def _dist(pts, X, Z):
    d = np.full(X.shape, 1e9)
    for (a, b), (c, e) in zip(pts, pts[1:]):
        L = (c - a) ** 2 + (e - b) ** 2
        t = np.clip(((X - a) * (c - a) + (Z - b) * (e - b)) / L, 0, 1)
        d = np.minimum(d, np.hypot(X - a - t * (c - a), Z - b - t * (e - b)))
    return d


def _check(out, only):
    import bpy
    import importlib.util
    import types
    from mathutils import Vector
    spec = importlib.util.spec_from_file_location('build_k16', os.path.join(ROOT, 'blender', 'build_k16.py'))
    k16 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k16)
    k = types.SimpleNamespace(**vars(k16))
    k16.clear_scene()
    k16.MATDEF.update(MATDEF)
    G = json.load(open(os.path.join(ROOT, 'data', 'ground.json')))
    H = np.fromfile(os.path.join(ROOT, 'data', G['file']), '<i2').reshape(G['nz'], G['nx']) / 1000 + G['base'] - 114.49

    def grid(X, Z):
        a, b = np.clip(np.asarray(X) - G['x0'], 0, G['nx'] - 2), np.clip(np.asarray(Z) - G['z0'], 0, G['nz'] - 2)
        i, j = a.astype(int), b.astype(int)
        s, t = a - i, b - j
        return (H[j, i] * (1 - s) + H[j, i + 1] * s) * (1 - t) + (H[j + 1, i] * (1 - s) + H[j + 1, i + 1] * s) * t
    gy = lambda x, z: float(grid(x, z))
    T = {}
    textures(k, T)
    tex = os.path.join(ROOT, 'blender', 'tex')

    def img(key):
        if key in T:
            return T[key]
        if key.startswith('soil/'):
            T[key] = bpy.data.images.load(os.path.join(ROOT, 'web', 'public', key + '_diff_1k.jpg'))
            return T[key]
        nm = key[:-2] + '_normal' if key.endswith('_n') and not os.path.exists(os.path.join(tex, key + '.jpg')) else key
        p = next(os.path.join(tex, nm + e) for e in ('.jpg', '.png') if os.path.exists(os.path.join(tex, nm + e)))
        T[key] = bpy.data.images.load(p)
        if key.endswith('_n'):
            T[key].colorspace_settings.name = 'Non-Color'
        return T[key]

    def lin_mean(i):
        a = np.empty(i.size[0] * i.size[1] * 4, np.float32)
        i.pixels.foreach_get(a)
        return k16.srgb_to_linear(a.reshape(-1, 4)[:, :3]).mean(0)
    mats = {}
    for name, (t, tile, rough, metal, nk, _) in MATDEF.items():
        m = mats[name] = bpy.data.materials.new('k16_' + name)
        m.use_nodes = True
        nt = m.node_tree
        bs = nt.nodes['Principled BSDF']
        bs.inputs['Roughness'].default_value, bs.inputs['Metallic'].default_value = rough, metal
        if t[0] == '#':
            bs.inputs['Base Color'].default_value = (*k16.srgb_to_linear(rgb(t)), 1)
            continue
        tn = nt.nodes.new('ShaderNodeTexImage')
        tn.image = img(t)
        src = tn.outputs['Color']
        mul = nt.nodes.new('ShaderNodeVectorMath')
        mul.operation = 'MULTIPLY'
        f = k16.srgb_to_linear(rgb(TINT[name][1])) / lin_mean(tn.image) if name in TINT else np.ones(3)
        mul.inputs[1].default_value = tuple(f)
        nt.links.new(src, mul.inputs[0])
        # the low-frequency change of tone of the game (autumn.js `macro`, decision 77)
        nz = nt.nodes.new('ShaderNodeTexNoise')
        nz.inputs['Scale'].default_value = 0.35
        nz.inputs['Detail'].default_value = 5
        ge = nt.nodes.new('ShaderNodeNewGeometry')
        nt.links.new(ge.outputs['Position'], nz.inputs['Vector'])
        mr = nt.nodes.new('ShaderNodeMapRange')
        mr.inputs[1].default_value, mr.inputs[2].default_value = 0.3, 0.7
        mr.inputs[3].default_value, mr.inputs[4].default_value = 0.80, 1.16
        nt.links.new(nz.outputs[0], mr.inputs[0])
        m2 = nt.nodes.new('ShaderNodeVectorMath')
        m2.operation = 'SCALE'
        nt.links.new(mul.outputs[0], m2.inputs[0])
        nt.links.new(mr.outputs[0], m2.inputs['Scale'])
        nt.links.new(m2.outputs[0], bs.inputs['Base Color'])
        if nk:
            ti, nm = nt.nodes.new('ShaderNodeTexImage'), nt.nodes.new('ShaderNodeNormalMap')
            ti.image = img(nk)
            nt.links.new(ti.outputs[0], nm.inputs['Color'])
            nt.links.new(nm.outputs[0], bs.inputs['Normal'])
    coll = bpy.data.collections.new('GARAGES')
    bpy.context.scene.collection.children.link(coll)
    grid = lambda X, Z, H0=grid: H0(X, Z)
    for name, g in build(k, gy).items():
        ob = k16.make_object(name, g, coll, mats)
        if ob and name.startswith('col'):
            ob.hide_render = True
        print(name, 'tris', sum(len(f) - 2 for f in g.F))
    for q, (name, g, hinge, angle, kind, _) in enumerate(k.DOORS):
        ob = k16.make_object(name, g, coll, mats, hinge)
        ob.rotation_mode = 'ZXY' if kind == 'lift' else 'XYZ'
        wide = os.environ.get('GAR_OPEN') == '1'
        ob.rotation_euler = (angle if wide and kind == 'lift' else 0, 0, k.DOOR_TURN[name] + (angle if wide and kind != 'lift' else 0))
    for L in k.LAMPS if os.environ.get('GAR_OPEN') == '1' else []:
        p = bpy.data.objects.new('lamp', bpy.data.lights.new('lamp', 'POINT'))
        p.location, p.data.energy, p.data.color = (L['p'][0], -L['p'][2], L['p'][1] - 0.3), 40, (1, .75, .5)
        coll.objects.link(p)

    # the ground of the scan with the unpaved lanes (the game has polygons of the same materials)
    st = 0.5
    xs, zs = np.arange(-125, 70, st), np.arange(-225, -60, st)
    X, Z = np.meshgrid(xs, zs)
    Y = grid(X, Z)
    Y = level(Y, X, Z)
    dirt = np.zeros(X.shape)
    for pts, w in LANES:
        dirt = np.maximum(dirt, np.clip((w + 0.9 - _dist(pts, X, Z)) / 1.8, 0, 1))
    for r in ROWS:
        R = Row(k, None, r)
        for u in r['units']:
            m = (u['d0'] + u['d1']) / 2
            a, b = R.a + R.t * m, R.a + R.t * m - R.i * 5.0
            dirt = np.maximum(dirt, 0.62 * np.clip((1.9 - _dist([tuple(a), tuple(b)], X, Z)) / 1.0, 0, 1))
    dirt = np.maximum(dirt, np.clip((1.7 - _dist([(-22.7, -97), (-23.5, -90), (-24, -84)], X, Z)) / 1.2, 0, 1) * .9)
    dirt = np.maximum(dirt, np.clip((2.6 - _dist([(-22.7, -105.5), (-22.7, -98)], X, Z)) / 1.4, 0, 1) * .55)
    road = np.clip((2.75 - _dist(ROAD, X, Z)) / 0.5, 0, 1)
    edge = np.clip((4.2 - _dist(ROAD, X, Z)) / 1.4, 0, 1)
    dirt = np.maximum(dirt, edge * .8)
    me = bpy.data.meshes.new('ground')
    nz_, nx_ = X.shape
    idx = np.arange(nz_ * nx_).reshape(nz_, nx_)
    fc = np.stack([idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:], idx[:-1, :-1]], -1).reshape(-1, 4)
    me.from_pydata(np.stack([X, -Z, Y], -1).reshape(-1, 3).tolist(), [], fc.tolist())
    for nme, v in (('dirt', dirt), ('road', road)):
        me.attributes.new(nme, 'FLOAT', 'POINT').data.foreach_set('value', v.astype(np.float32).ravel())
    me.shade_smooth()
    gob = bpy.data.objects.new('ground', me)
    coll.objects.link(gob)
    m = bpy.data.materials.new('ground')
    m.use_nodes = True
    nt = m.node_tree
    N, Lk = nt.nodes, nt.links
    bs = N['Principled BSDF']
    ge = N.new('ShaderNodeNewGeometry')

    def tx(key, s, tint):
        mp = N.new('ShaderNodeMapping')
        mp.inputs['Scale'].default_value = (1 / s, 1 / s, 1)
        t = N.new('ShaderNodeTexImage')
        t.image = img(key)
        Lk.new(ge.outputs['Position'], mp.inputs[0])
        Lk.new(mp.outputs[0], t.inputs[0])
        mu = N.new('ShaderNodeVectorMath')
        mu.operation = 'MULTIPLY'
        mu.inputs[1].default_value = tuple(k16.srgb_to_linear(rgb(tint)) / lin_mean(t.image))
        Lk.new(t.outputs[0], mu.inputs[0])
        return mu.outputs[0]

    def mask(att, sc, lo, hi):
        a = N.new('ShaderNodeAttribute')
        a.attribute_name = att
        n = N.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value, n.inputs['Detail'].default_value = sc, 8
        Lk.new(ge.outputs['Position'], n.inputs[0])
        q = N.new('ShaderNodeMath')
        q.operation = 'ADD'
        Lk.new(a.outputs['Fac'], q.inputs[0])
        Lk.new(n.outputs[0], q.inputs[1])
        r = N.new('ShaderNodeMapRange')
        r.inputs[1].default_value, r.inputs[2].default_value = lo, hi
        Lk.new(q.outputs[0], r.inputs[0])
        return r.outputs[0]

    def mix(a, b, f):
        x = N.new('ShaderNodeMix')
        x.data_type = 'RGBA'
        Lk.new(f, x.inputs[0])
        Lk.new(a, x.inputs[6])
        Lk.new(b, x.inputs[7])
        return x.outputs[2]
    var = N.new('ShaderNodeTexNoise')
    var.inputs['Scale'].default_value = .18
    var.inputs['Detail'].default_value = 6
    Lk.new(ge.outputs['Position'], var.inputs[0])
    grass = mix(tx('grass', 2.5, '#5d6a34'), tx('grass', 3.7, '#7d7a48'), var.outputs[0])
    dirtc = mix(tx('soil/dense_sand', 1.7, '#8a7a66'), tx('soil/farm_soil', 2.3, '#75654f'), var.outputs[0])
    gn = N.new('ShaderNodeTexNoise')
    gn.inputs['Scale'].default_value, gn.inputs['Detail'].default_value = .55, 7
    Lk.new(ge.outputs['Position'], gn.inputs[0])
    gr = N.new('ShaderNodeMapRange')
    gr.inputs[1].default_value, gr.inputs[2].default_value, gr.inputs[4].default_value = .54, .70, .65
    Lk.new(gn.outputs[0], gr.inputs[0])
    dirtc = mix(dirtc, tx('dirt', 1.5, '#8f8371'), gr.outputs[0])
    c = mix(grass, dirtc, mask('dirt', .9, .92, 1.12))
    c = mix(c, tx('asphalt', 3.0, '#84807b'), mask('road', 1.3, .95, 1.05))
    Lk.new(c, bs.inputs['Base Color'])
    bs.inputs['Roughness'].default_value = .95
    bp = N.new('ShaderNodeBump')
    bp.inputs['Strength'].default_value, bp.inputs['Distance'].default_value = .5, .04
    fn = N.new('ShaderNodeTexNoise')
    fn.inputs['Scale'].default_value, fn.inputs['Detail'].default_value = 9, 8
    Lk.new(ge.outputs['Position'], fn.inputs[0])
    Lk.new(fn.outputs[0], bp.inputs['Height'])
    Lk.new(bp.outputs[0], bs.inputs['Normal'])
    me.materials.append(m)

    # the trees of the scan as the billboards of the game
    tj = json.load(open(os.path.join(ROOT, 'web', 'public', 'trees', 'trees.json')))
    tm = bpy.data.materials.new('trees')
    tm.use_nodes = True
    t = tm.node_tree.nodes.new('ShaderNodeTexImage')
    t.image = bpy.data.images.load(os.path.join(ROOT, 'web', 'public', 'trees', 'trees.png'))
    b0 = tm.node_tree.nodes['Principled BSDF']
    b0.inputs['Roughness'].default_value = 1
    tm.node_tree.links.new(t.outputs[0], b0.inputs['Base Color'])
    tm.node_tree.links.new(t.outputs[1], b0.inputs['Alpha'])
    tg = []
    for kind, x, z, h in (('maple', -25.4, -99.9, 6.2), ('willow', 10.0, -140.0, 12.5), ('willow', 21.0, -158.5, 11.5), ('willow', 27.0, -161.5, 11.5),
                          ('birch', -98, -135, 17), ('linden', -96, -125, 15), ('maple', -99, -148, 14), ('linden', -100, -118, 15), ('birch', -94, -152, 14),
                          ('maple', -3, -186, 11), ('linden', 3, -181, 10), ('maple', -8, -190, 10), ('maple', 16.5, -120, 9), ('rowan', -6, -98, 4)):
        q = tj['kinds'][kind]
        s = h / q['h']
        u0, v0, u1, v1 = q['uv']
        for a in range(2):
            an = .4 + a * math.pi / 2 + x
            dx, dy = math.cos(an) * q['w'] * s / 2, math.sin(an) * q['w'] * s / 2
            y = gy(x, z) - .1
            tg.append(([(x - dx, -z - dy, y), (x + dx, -z + dy, y), (x + dx, -z + dy, y + h), (x - dx, -z - dy, y + h)], [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]))
    me = bpy.data.meshes.new('trees')
    me.from_pydata([p for q, _ in tg for p in q], [], [tuple(range(i * 4, i * 4 + 4)) for i in range(len(tg))])
    uvl = me.uv_layers.new()
    for i, v in enumerate([c for _, q in tg for c in q]):
        uvl.data[i].uv = v
    me.materials.append(tm)
    coll.objects.link(bpy.data.objects.new('trees', me))

    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    pr = bpy.context.preferences.addons['cycles'].preferences
    pr.compute_device_type = 'METAL'
    pr.get_devices()
    for d in pr.devices:
        d.use = True
    sc.cycles.device = 'GPU'
    sc.cycles.samples = 96
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = 'AgX'
    sc.view_settings.look = 'AgX - Base Contrast'
    sc.view_settings.exposure = 0.15
    sc.render.resolution_x, sc.render.resolution_y = 1600, 900
    sc.render.image_settings.file_format = 'JPEG'
    sc.render.image_settings.quality = 90
    w = bpy.data.worlds.new('sky')
    w.use_nodes = True
    sc.world = w
    N, Lk = w.node_tree.nodes, w.node_tree.links
    tc, sx, cr, cl = N.new('ShaderNodeTexCoord'), N.new('ShaderNodeSeparateXYZ'), N.new('ShaderNodeValToRGB'), N.new('ShaderNodeTexNoise')
    Lk.new(tc.outputs['Generated'], sx.inputs[0])
    mp = N.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (1, 1, 3.4)
    Lk.new(tc.outputs['Generated'], mp.inputs[0])
    Lk.new(mp.outputs[0], cl.inputs[0])
    cl.inputs['Scale'].default_value, cl.inputs['Detail'].default_value = 2.6, 9
    cr.color_ramp.elements[0].position, cr.color_ramp.elements[1].position = .42, .66
    cr.color_ramp.elements[0].color, cr.color_ramp.elements[1].color = (.40, .47, .58, 1), (.80, .82, .85, 1)
    Lk.new(cl.outputs[0], cr.inputs[0])
    Lk.new(cr.outputs[0], N['Background'].inputs[0])
    N['Background'].inputs[1].default_value = 1.05
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
    sun.data.energy, sun.data.angle = 2.6, math.radians(2.5)
    sun.data.color = (1.0, .93, .82)
    sun.rotation_euler = (Vector((0, 0, 0)) - Vector((.62, -.55, .55))).to_track_quat('-Z', 'Y').to_euler()
    coll.objects.link(sun)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    coll.objects.link(cam)
    sc.camera = cam
    os.makedirs(out, exist_ok=True)
    E = lambda x, z, h=2.3: (x, z, gy(x, z) + h)
    V = {   # name: eye (x, z, y), look at, horizontal field of view
        'air_south': ((8, -58, 30), (-38, -130, -4), 62),
        'air_north': ((-72, -222, 27), (-26, -140, -5), 66),
        'air_east': ((48, -120, 24), (-30, -138, -4), 62),
        'lane1': (E(-28.3, -133.5), (-28.9, -100, -1.7), 100),
        'lane1n': (E(-28.3, -133.5), (-28.6, -170, -1.7), 100),
        'fence': (E(17.6, -140.8, 1.5), (14.6, -143.0, gy(14.6, -143) + .38), 68),
        'fence_far': (E(5.8, -125.7, 2.2), (-3, -135, -2.4), 90),
        'ramp': (E(-17.2, -111.4, 2.0), (-22.6, -102.0, -2.3), 72),
        'ramp_s': (E(-28.9, -95.4, 1.9), (-22.4, -101.4, -2.3), 78),
        'court': (E(-91.3, -103.0), (-80, -104.5, -2.0), 100),
        'g3e': (E(-77.8, -80.2), (-81.5, -87, -1.9), 95),
        'g5': (E(-42.8, -187.8), (-30.6, -190, -2.2), 78),
        'g5r': (E(-29.9, -203.4, 2.0), (-22, -200, -2.6), 95),
        'g6': (E(14.5, -164.0, 2.0), (9.0, -170, -2.0), 95),
        'g4': (E(-29.4, -177.0, 2.1), (-19, -178, -2.3), 90),
        'lane2': (E(-60.4, -124), (-66, -140, -2.4), 95),
        'west': (E(-86.0, -156.2), (-81.5, -141, -2.6), 95),
        'box': (E(-29.5, -121.2, 1.7), (-37, -120.4, -2.5), 75),
        'box2': (E(-18.6, -113.0, 1.7), (-30, -112, -2.5), 75),
        'g2e': (E(-6.2, -131.0), (-10.5, -144, -2.0), 90),
    }
    for n, (e, a, fov) in V.items():
        if only and n not in only:
            continue
        cam.location = Vector(B(*e))
        cam.data.angle = math.radians(fov)
        cam.data.clip_end = 700
        cam.rotation_euler = (Vector(B(*a)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
        sc.render.filepath = os.path.join(out, n + '.jpg')
        bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    import sys
    a = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    _check(a[0] if a else '/tmp/garages', set(a[1].split(',')) if len(a) > 1 else None)

"""The sands (Пески, AGENTS.md section 2p), a part of the tiles of the territory: the end of the embankment of a road
bridge over the railway that was never finished, the sand pit in it, the 2 rows of 3 piers, the 6 frames of the
abutment with their reinforcement, the masts and the cabinets of the railway, and the plants of the place.
build_town.py loads this file and calls `init`, `refine` (the relief of 0.5 m in the ground heights), `classes`,
`fine`, `nodes`, `finish` (the ground mesh), `details` and `rows` (trees, bushes, stalks, grass).

Input: data/sands.json (tools/extract_sands.py). Coordinates: the game frame; geometry through `T.BL` and the local
frame `Fr` of build_lake.py. `T` is the module build_town.
"""
import json, math, os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = json.load(open(os.path.join(ROOT, 'data', 'sands.json'), encoding='utf-8'))
BOX, FINE, STEP = tuple(D['box']), tuple(D['fine']['box']), D['fine']['step']
tup = lambda ps: [tuple(p) for p in ps]
SAND, TURF = [tup(p) for p in D['sand']], tup(D['turf'])
T = L = None                # build_town.py, build_lake.py (`init`)
H = None                    # game heights of the fine grid
EDGE = 5.0                  # m: the fine relief goes over into the grid of 1 m
SCARP = 0.80                # a steeper face at the pit is bare sand; the loose sand itself lies up to LOOSE
LOOSE = 1.0
GRAVEL = {39066578, 845377260, 531511656, 520212728}      # the roads of light sand and gravel (OpenStreetMap ways)
MIDDLE = 0.38               # m: half the width of the grass between the ruts
TRACK = 520212728           # the track beside the railway: 2 ruts, grass between them

MATDEF = {
    'sands_road': ('sands_road', (2.6, 2.6), 1.0, 0, 'sands_road_n', None),
    'sands_sand': ('sands_sand', (4.2, 4.2), 1.0, 0, 'sands_sand_n', None),
    'sands_turf': ('sands_turf', (3.0, 3.0), 1.0, 0, 'sands_turf_n', None),
    'sands_cliff': ('sands_cliff', (2.6, 2.6), 1.0, 0, 'sands_cliff_n', None),
    'sands_concrete': ('sands_concrete', (1.6, 1.6), 0.9, 0, 'sands_concrete_n', None),
}
QA_COLOUR = {'sands_road': '#c0a68c', 'sands_sand': '#d9bd92', 'sands_turf': '#77705a', 'sands_cliff': '#b98a62', 'sands_concrete': '#b9b3a5'}
DARK = '#93836f'             # the old concrete of the abutment
CONCRETE, RUST, STEEL, CABINET, WHITE, BLACK = '#aaa192', '#6d4433', '#a9adad', '#c3c5c0', '#e4e3dc', '#1b1c1e'
GREY = 0.72                 # the mean of the texture of the concrete: the vertex colour paints it


def init(module):
    global T, L, H
    T, L = module, module.LAKE
    h = np.array(D['fine']['cm'], float).reshape(-1, D['fine']['nx']) / 100 + D['fine']['base'] - T.F1
    X, Z = np.meshgrid(FINE[0] + np.arange(h.shape[1]) * STEP, FINE[1] + np.arange(h.shape[0]) * STEP)
    # the mean of the returns rounds the lip of the scarp: a mask makes it as sharp as the panoramas show it
    near = np.clip(1 - (sand_dist(X, Z) - 3) / 4, 0, 1)
    soft = blur(h, 3)
    h = h + near * np.clip((h - soft) * .7, -.40, .40)
    # the way of the cars up through the sand: an even ramp in the scan's own heights, 2 ruts, loose heaps
    line = tup(D['ruts'])
    d = T.np_line_dist(line, X, Z)
    P = T.resample(line, .5)
    px, pz = np.array([p[0] for p in P]), np.array([p[1] for p in P])
    inner = (px > FINE[0]) & (px < FINE[2]) & (pz > FINE[1]) & (pz < FINE[3])
    px, pz = px[inner], pz[inner]
    prof = soft[np.rint((pz - FINE[1]) / STEP).astype(int), np.rint((px - FINE[0]) / STEP).astype(int)]
    ker = np.exp(-.5 * (np.arange(-18, 19) / 6) ** 2)
    prof = np.convolve(np.pad(prof, 18, mode='edge'), ker / ker.sum(), 'valid')
    ramp = prof[np.argmin((X[..., None] - px) ** 2 + (Z[..., None] - pz) ** 2, axis=-1)]
    k = np.clip((3.4 - d) / 2.0, 0, 1)
    k = k * k * (3 - 2 * k)
    h = h * (1 - k) + ramp * k
    rut = -.07 * np.exp(-((d - .80) / .24) ** 2) + .035 * np.exp(-((d - 1.25) / .25) ** 2)
    loose = .045 * np.sin(X * 2.1 + 1.3 * np.sin(Z * 1.7)) * np.sin(Z * 2.6 + X * .8)
    H = h + np.where(sand_dist(X, Z) < 1.0, rut + loose, rut * .4 * (near > 0))


def blur(a, r):
    ker = np.exp(-.5 * (np.arange(-2 * r, 2 * r + 1) / r) ** 2)
    ker /= ker.sum()
    for axis in (0, 1):
        p = np.pad(a, [(2 * r, 2 * r) if k == axis else (0, 0) for k in (0, 1)], mode='edge')
        a = np.apply_along_axis(lambda v: np.convolve(v, ker, 'valid'), axis, p)
    return a


def sand_dist(x, z):
    """The distance to the sand (0 in it)."""
    x, z = np.asarray(x, float), np.asarray(z, float)
    out = np.full(x.shape, 99.0)
    for p in SAND:
        out = np.minimum(out, np.where(T.RM.poly_inside(p, x, z), 0.0, T.np_ring_dist(p, x, z)))
    return out


def refine(x, z, h):
    """The heights `h` of the 1 m grid at the points, with the relief of the scan at 0.5 m round the pit."""
    if H is None:
        return h
    X, Z = np.asarray(x, float), np.asarray(z, float)
    d = np.minimum(np.minimum(X - FINE[0], FINE[2] - X), np.minimum(Z - FINE[1], FINE[3] - Z))
    if not np.any(d > 0):
        return h
    u, v = np.clip((X - FINE[0]) / STEP, 0, H.shape[1] - 1.001), np.clip((Z - FINE[1]) / STEP, 0, H.shape[0] - 1.001)
    i, k = u.astype(int), v.astype(int)
    u, v = u - i, v - k
    f = (H[k, i] * (1 - u) + H[k, i + 1] * u) * (1 - v) + (H[k + 1, i] * (1 - u) + H[k + 1, i + 1] * u) * v
    w = np.clip(d / EDGE, 0, 1)
    w = w * w * (3 - 2 * w)
    return h * (1 - w) + f * w


def covers(x, z):
    return BOX[0] <= x <= BOX[2] and BOX[1] <= z <= BOX[3]


def spot():
    """The name of the place for the HUD and the map: within `r` m of the point."""
    return dict(name=D['name'], note='недостроенный путепровод', x=D['point'][0], z=D['point'][1], r=75)


def h01(*p):
    return T.h01('sands', *p)


def textures(TX, photo, put):
    soil = os.path.join(ROOT, 'web', 'public', 'soil')
    def load(pid):
        return tuple(T.k16.load_pixels(os.path.join(soil, f'{pid}_{s}_1k.jpg'))[1][..., :3].copy() for s in ('diff', 'nor_gl'))
    rgb, fbm = T.k16.rgb, T.k16.fbm
    def tint(px, colour, keep=1.0):
        """`keep` = the part of the own colours of the photo."""
        g = px.mean(2, keepdims=True)
        px = px * keep + g * (1 - keep)
        return np.clip(px * (rgb(colour) / px.reshape(-1, 3).mean(0))[None, None, :], 0, 1)
    px, pn = load('dense_sand')
    C = px.shape[0]
    patch = fbm(C, C, 3, 5, seed='sands:1')[..., None]
    pt, pm = photo('aerial_sand')
    put('sands_sand', np.clip((tint(pt, '#cc9d62', .6) - .55) * 1.25 + .55, 0, 1) * (0.86 + 0.28 * patch), pm)
    pt, pm = photo('gravelly_sand')
    put('sands_road', tint(pt, '#b8946a', .6) * (0.90 + 0.20 * patch), pm)
    # the heath: grey sand with moss, lichen and the straw of thin grass
    moss, straw = fbm(C, C, 5, 6, seed='sands:2')[..., None], fbm(C, C, 40, 3, seed='sands:3')[..., None]
    k = np.clip((moss - .42) * 5, 0, 1) * (.55 + .45 * straw)
    heath = tint(px, '#95794f', .6) * (1 - k) + tint(px, '#62622f', .3) * k
    s = np.clip((straw - .62) * 6, 0, 1)
    put('sands_turf', np.clip(heath * (1 - .5 * s) + rgb('#b39f63')[None, None, :] * .5 * s, 0, 1), pn)
    px, pn = load('excavated_soil_wall')
    put('sands_cliff', tint(px, '#ae7f55', .5), pn)
    px, pn = photo('concrete_wall_008')
    g = px.mean(2, keepdims=True)
    px = (px * .4 + g * .6) / g.mean()
    pores = fbm(px.shape[0], px.shape[0], 60, 3, seed='sands:4')[..., None]
    px = (1 + (px - 1) * 1.7) * (1 - .30 * np.clip((pores - .66) * 6, 0, 1))      # the marks of the boards and the pores
    put('sands_concrete', np.clip(px / px.mean() * GREY, 0, 1), pn)


# ============================================================================= the ground mesh

def rough(poly):
    """The edge of the sand: points each 0.7 m, moved by a noise."""
    out = []
    for (ax, az), (bx, bz) in zip(poly, poly[1:] + poly[:1]):
        n = max(1, round(math.dist((ax, az), (bx, bz)) / .7))
        for q in range(n):
            x, z = ax + (bx - ax) * q / n, az + (bz - az) * q / n
            out.append((x + (.9 * (h01(round(x, 1), round(z, 1)) - .5) if q else 0), z + (.9 * (h01(round(z, 1), round(x, 1)) - .5) if q else 0)))
    return out


def band(pts, w):
    """A trodden path as one polygon with uneven edges."""
    P = T.resample(pts, .8)
    side = lambda sg: [(x - uz * sg * w / 2 * (.75 + .5 * h01(round(x, 1), round(z, 1), sg)), z + ux * sg * w / 2 * (.75 + .5 * h01(round(x, 1), round(z, 1), sg))) for x, z, ux, uz in P]
    return side(1) + side(-1)[::-1]


def touches(rect, box, pad=0.0):
    return not (rect[2] < box[0] - pad or rect[0] > box[2] + pad or rect[3] < box[1] - pad or rect[1] > box[3] + pad)


def classes(rect):
    out = []
    for r in T.FEAT.near(T.FEAT.roads, rect, 8):
        if r['id'] == TRACK:         # the edges of the grass between the ruts (`finish` gives it its material)
            out.append((sum((T.S.strip(p, 2 * MIDDLE) for _, p in T.clip_line(r['pts'], rect, 4)), []), 'town_grass'))
    if touches(rect, T.bbox(TURF + [BOX[:2], BOX[2:]])):
        trails = [band(tup(t['pts']), t['w']) for t in D['trails']]
        out += [([rough(TURF)], 'sands_turf'), (trails[1:], 'sands_road'), ([rough(p) for p in SAND] + trails[:1], 'sands_sand')]
    return out


def fine(X, Z):
    return (X > FINE[0]) & (X < FINE[2]) & (Z > FINE[1]) & (Z < FINE[3])


def nodes(rect):
    """The free vertices of the pit: 0.5 m on the slopes round it, 0.25 m in the sand (the ruts)."""
    if not touches(rect, FINE):
        return []
    X, Z = np.meshgrid(np.arange(FINE[0], FINE[2] + .01, .25), np.arange(FINE[1], FINE[3] + .01, .25))
    d = sand_dist(X, Z)
    gz, gx = np.gradient(refine(X, Z, T.gy(X, Z)), .25)
    half = (np.rint(X * 4) % 2 == 0) & (np.rint(Z * 4) % 2 == 0)
    keep = (d < .8) | (half & (d < 9) & ((np.hypot(gx, gz) > .25) | (d < 3)))
    # a node close to an edge of the sand gives a sliver
    for p in SAND:
        keep &= T.np_ring_dist(rough(p), X, Z) > .12
    keep &= (X > rect[0] + .1) & (X < rect[2] - .1) & (Z > rect[1] + .1) & (Z < rect[3] - .1)
    return list(zip(X[keep].tolist(), Z[keep].tolist()))


def finish(cls, V, Hv, faces, cx, cy, names):
    """The light roads, the grass between the ruts of the track, and the steep faces at the pit: bare sand walls."""
    dirt = np.nonzero(cls == names.index('town_dirt'))[0]
    if len(dirt):
        x, z = cx[dirt], -cy[dirt]
        for r in T.FEAT.near(T.FEAT.roads, (x.min(), z.min(), x.max(), z.max()), 8):
            if r['id'] in GRAVEL:
                d = T.np_line_dist(r['pts'], x, z)
                cls[dirt[d < r['width'] / 2 + 2.5]] = names.index('sands_road')
                if r['id'] == TRACK:
                    cls[dirt[d < MIDDLE]] = names.index('town_grass')
    grass = names.index('town_grass')
    near = np.nonzero((cx > FINE[0]) & (cx < FINE[2]) & (-cy > FINE[1]) & (-cy < FINE[3]))[0]
    if not len(near):
        return
    d = sand_dist(cx[near], -cy[near])
    soft = {names.index(n) for n in ('town_grass', 'sands_sand', 'sands_turf')}
    for fi, dist in zip(near, d):
        if dist > 4.5 or cls[fi] not in soft:
            continue
        a, b, c = (np.array([*V[q], Hv[q]]) for q in faces[fi][:3])
        n = np.cross(b - a, c - a)
        if math.hypot(n[0], n[1]) > (LOOSE if dist == 0 else SCARP + .12 * max(0.0, dist - 1.5)) * abs(n[2]):
            cls[fi] = names.index('sands_cliff')
        elif cls[fi] == grass and dist < 1.6 + 1.2 * h01(round(cx[fi]), round(cy[fi]), 'foot'):      # trodden sand, no lawn at the foot of the walls
            cls[fi] = names.index('sands_turf')


def verge(dist, x, z):
    """The vertex colour in the middle of the track: grass grows there (a strip this narrow is all verge else)."""
    for r in T.FEAT.near(T.FEAT.roads, (x.min(), z.min(), x.max(), z.max()), 0):
        if r['id'] == TRACK:
            dist = np.where(T.np_line_dist(r['pts'], x, z) < MIDDLE + .03, np.maximum(dist, 1.1), dist)
    return dist


def scarp_uv(pts):
    """The texture of a wall: along the wall and up, no stretch on a steep face."""
    a, b, c = (np.array(p) for p in pts[:3])
    n = np.abs(np.cross(b - a, c - a))
    k = 1 if n[0] > n[1] else 0
    return [(p[k] / 2.6, (p[2] + .35 * p[1 - k]) / 2.6) for p in pts]


# ============================================================================= the concrete

def paint(g, n0, fn):
    """The colour of each vertex from n0 on: `fn(x, y, z)` of its place (Blender axes), linear."""
    for q in range(n0, len(g.V)):
        g.C[q] = fn(*g.V[q])


def value(x, y, z, s):
    """A smooth noise 0..1 of a place."""
    return .5 + .5 * math.sin(x * s * 1.7 + 2.1 * math.sin(z * s * .6) + 1.1) * math.sin(y * s * 1.3 + 1.7 * math.sin(z * s * .45 + x * s) + .4)


def weathered(ground, top, seed, tone=1.0, colour=CONCRETE):
    """The look of a pier: rain stains that hang from the top, rust under the reinforcement, damp and lime at the foot."""
    base, rust, damp, lime = (np.array(L.lin(c, GREY)) for c in (colour, '#8f5836', '#6c6e52', '#dcd9d0'))
    def fn(x, y, z):
        streak = value(x * 7 + seed, y * 7, 0, 1.0)
        c = base * tone * (.66 + .44 * value(x, y, z + seed, .9)) * (1 - .42 * streak * min(1, max(0, (z - ground) / 4)))
        k = max(0.0, 1 - (top - z) / 1.3) * (.25 + .6 * streak)
        c = c * (1 - k) + rust * k
        k = max(0.0, 1 - (z - ground) / .55) * .65
        c = c * (1 - k) + damp * k
        k = max(0.0, 1 - abs(z - ground - .75) / .45) * .4 * value(x + seed, y, z, 3.1)
        c = c * (1 - k) + lime * k
        return tuple(float(min(1, v)) for v in c)
    return fn


def pier(F, foot, head, w, v_, bars, seed, ground, tone=1.0, colour=CONCRETE):
    """A square pier from the point `foot` to `head` (local u, h, v), chamfered, with `bars` of reinforcement out of its
    top. `ground` = the local height of the ground."""
    g = F.g
    ch = .03
    a, b = w / 2, v_ / 2
    ring = [(-a + ch, -b), (0, -b), (a - ch, -b), (a, -b + ch), (a, 0), (a, b - ch), (a - ch, b), (0, b), (-a + ch, b), (-a, b - ch), (-a, 0), (-a, -b + ch)]
    m = 15
    rows = []
    for q in range(m + 1):
        t = q / m
        c = [foot[k] + (head[k] - foot[k]) * t for k in range(3)]
        chip = lambda s: .035 * (h01(seed, s, 'chip') - .3) if q == m else 0.0      # the top is not level
        rows.append([(c[0] + u, c[1] + chip(s), c[2] + v) for s, (u, v) in enumerate(ring)])
    n0 = len(g.V)
    g.col = (1.0, 1.0, 1.0)
    per = [0.0]
    for p, q in zip(ring, ring[1:] + ring[:1]):
        per.append(per[-1] + math.dist(p, q))
    H_ = math.dist(foot, head)
    for q in range(m):
        for s in range(12):
            e = (s + 1) % 12
            mid = ((ring[s][0] + ring[e][0]) / 2, 0, (ring[s][1] + ring[e][1]) / 2)
            uv = [((per[s + d0] + seed % 7 * .31) / 1.6, (q + d1) / m * H_ / 1.6) for d0, d1 in ((0, 0), (1, 0), (1, 1), (0, 1))]
            F.quad([rows[q][s], rows[q][e], rows[q + 1][e], rows[q + 1][s]], 'sands_concrete', mid, uv=uv)
    F.quad(rows[m], 'sands_concrete', (0, 1, 0))
    y = lambda h: F.P(0, h, 0)[2]
    paint(g, n0, weathered(y(ground), y(head[1]), seed, tone, colour))
    # the reinforcement: rusty rods, some of them bent
    for k, (u, v) in enumerate(bars):
        r = lambda s: h01(seed, k, s)
        ln = .42 + .26 * r('len')
        bu, bv = (.16 * (r('bu') - .5), .16 * (r('bv') - .5)) if r('bend') < .75 else (.55 * (r('bu') - .5), .55 * (r('bv') - .5))
        p = (head[0] + u, head[1] - .05, head[2] + v)
        q1 = (p[0] + bu * .3, p[1] + ln * .55, p[2] + bv * .3)
        q2 = (p[0] + bu, p[1] + ln, p[2] + bv)
        col = ('#6d4433', '#5b3a30', '#7d5340')[int(r('c') * 3)]
        F.bar(p, q1, .016, col, n=6)
        F.bar(q1, q2, .016, col, n=6)
    # the wires that hold the rods together
    if len(bars) > 6:
        us, vs = max(p[0] for p in bars) + .015, max(p[1] for p in bars) + .015
        h = head[1] + .13
        c = [(head[0] + s * us, h + .02 * t, head[2] + t * vs) for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        for p, q in zip(c, c[1:] + c[:1]):
            F.bar(p, q, .005, RUST, n=3)


def loop(F, u, h, v, side):
    """A steel loop that lifted the pier."""
    P = [(u + side * .07 * math.sin(t), h + .075 * math.cos(t), v) for t in np.linspace(0, math.pi, 6)]
    for p, q in zip(P, P[1:]):
        F.bar(p, q, .009, RUST, n=4)


def block(F, u0, u1, h0, h1, v0, v1, seed, tone=1.0):
    """A block of concrete with uneven corners."""
    g, n0 = F.g, len(F.g.V)
    j = lambda *q: .05 * (h01(seed, *q) - .5)
    c = [(u + j(a, 'u'), h + j(a, 'h'), v + j(a, 'v')) for a, (h, u, v) in enumerate((h, u, v) for h in (h0, h1) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1)))]
    m = np.mean(c, 0)
    for f in ((0, 1, 5, 4), (3, 2, 6, 7), (0, 3, 7, 4), (1, 2, 6, 5), (4, 5, 6, 7)):
        p = [c[q] for q in f]
        F.quad(p, 'sands_concrete', tuple(np.mean(p, 0) - m))
    y = F.P(0, h0, 0)[2]
    paint(g, n0, weathered(y - .1, y + 9, seed, tone))


SQUARE = lambda s: [(-s, -s), (0, -s), (s, -s), (-s, s), (0, s), (s, s), (-s, -s * .33), (-s, s * .33), (s, -s * .33), (s, s * .33)]


def piers(inside, g):
    """The 2 rows of 3 piers on both sides of the railway."""
    for row, name in ((D['east'], 'e'), (D['west'], 'w')):
        a, b = row[0], row[-1]
        yaw = math.atan2(b['z'] - a['z'], b['x'] - a['x'])
        for k, p in enumerate(row):
            if not inside(p['x'], p['z']):
                continue
            y = T.hmod(p['x'], p['z'])
            top = p['top'] - T.F1 - y
            F = L.Fr(g, p['x'], y, p['z'], yaw)
            seed = 11 + k * 7 + (31 if name == 'w' else 0)
            du, dv = .10 * (h01(seed, 'lu') - .5), .10 * (h01(seed, 'lv') - .5)
            pier(F, (0, -.6, 0), (du, top, dv), .46, .46, SQUARE(.165), seed, 0.0, 1.0 if name == 'e' else .97)
            for h in (.17 * top, .83 * top):
                loop(F, .23 + du * h / top, h, 0, 1)


def abutment(inside, g):
    """The frames of the abutment: each has a leg that stands and a leg that leans to the railway, on a footing."""
    fr = D['frames']
    a, b = fr[0], fr[-1]
    yaw = math.atan2(b['z'] - a['z'], b['x'] - a['x'])
    c, s = math.cos(yaw), math.sin(yaw)
    foot = []
    for k, p in enumerate(fr):
        ys = [T.hmod(p['x'] - s * v, p['z'] + c * v) for v in (-.2, 1.2, 2.6)]
        foot.append(min(ys))
    base = float(np.median(foot)) + .42                       # the top of the footing
    for k, p in enumerate(fr):
        if not inside(p['x'], p['z']):
            continue
        F = L.Fr(g, p['x'], base, p['z'], yaw)
        top = p['top'] - T.F1 - base
        four = [(-.11, -.11), (.11, -.11), (.11, .11), (-.11, .11)]
        pier(F, (0, -.3, -.24), (0, top, -.18), .35, .35, four, 71 + k * 5, 0.0, .95, DARK)
        pier(F, (0, -.3, 2.62), (0, top - .04, .19), .35, .35, four, 73 + k * 5, 0.0, .88, DARK)
        loop(F, .175, .2 * top, -.2, 1)
        w = 1.09 if 0 < k < len(fr) - 1 else 1.0
        block(F, -w, w, -1.3, .0, -.62, .30, 91 + k, .82)    # the strip under the legs that stand
        block(F, -.42, .42, -1.3, .06, 2.10, 3.0, 97 + k, .80)
    # a heap of cut branches at the feet
    x, z = fr[0]['x'] + s * .9 - c * .4, fr[0]['z'] - c * .9 - s * .4
    if inside(x, z):
        y = T.hmod(x, z)
        F = L.Fr(g, x, y, z, yaw)
        for k in range(26):
            r = lambda q: h01('brush', k, q)
            t, ln = r('t') * 6.283, .5 + .8 * r('l')
            p = (.7 * (r('u') - .5), .08 + .45 * r('h') * (1 - abs(r('u') - .5)), .8 * (r('v') - .5))
            F.bar(p, (p[0] + math.cos(t) * ln, max(.03, p[1] + .35 * (r('e') - .55)), p[2] + math.sin(t) * ln), (.014, .005), ('#6b5a4a', '#7a6a58', '#584a3e')[k % 3], n=3)


def debris(inside, g):
    """The broken slabs in the pit."""
    for k, (x, z, s) in enumerate(D['debris']):
        if not inside(x, z):
            continue
        r = lambda q: h01('debris', k, q)
        F = L.Fr(g, x, T.hmod(x, z), z, r('yaw') * 6.283, .30 * (r('tilt') - .5))
        w, d, h = .5 * s * (.8 + .4 * r('w')), .5 * s * (.5 + .4 * r('d')), .16 + .12 * r('h')
        block(F, -w, w, -.12, h, -d, d, 131 + k, 1.12)
        for q in range(3):                                    # rods out of the break
            v = d * (q - 1) * .6
            F.bar((w - .05, h * .5, v), (w + .22 + .2 * r(q), h * .5 + .16 * (r(q + 9) - .2), v + .1 * (r(q + 5) - .5)), .008, RUST, n=4)


# ============================================================================= the railway

def masts(inside, g):
    """The 2 concrete masts beside the railway (the panoramas of 2011): bands, 2 rusty arms, a ladder in a cage."""
    M = D['masts']
    dx, dz = .879, .477                                        # along the railway here
    for k, p in enumerate(M):
        if not inside(p['x'], p['z']):
            continue
        o = M[1 - k]
        yaw = math.atan2(dz, dx)
        y = T.hmod(p['x'], p['z'])
        F = L.Fr(g, p['x'], y, p['z'], yaw)
        to = 1.0 if (o['x'] - p['x']) * -math.sin(yaw) + (o['z'] - p['z']) * math.cos(yaw) > 0 else -1.0      # the side of the railway
        top = p['top'] - T.F1 - y
        n = 12
        n0 = len(g.V)
        g.col = (1.0, 1.0, 1.0)
        rad = lambda h: .205 - .0065 * h
        lv = list(np.linspace(-.5, top, 11))
        for h0, h1 in zip(lv, lv[1:]):
            for q in range(n):
                t0, t1 = 2 * math.pi * q / n, 2 * math.pi * (q + 1) / n
                c = [(rad(h) * math.cos(t), h, rad(h) * math.sin(t)) for h, t in ((h0, t0), (h0, t1), (h1, t1), (h1, t0))]
                F.quad(c, 'sands_concrete', (math.cos((t0 + t1) / 2), 0, math.sin((t0 + t1) / 2)), uv=[(q * .07, h0 / 1.6), (q * .07 + .07, h0 / 1.6), (q * .07 + .07, h1 / 1.6), (q * .07, h1 / 1.6)])
        F.quad([(rad(top) * math.cos(t), top, rad(top) * math.sin(t)) for t in np.arange(0, 6.28, 2 * math.pi / n)], 'sands_concrete', (0, 1, 0))
        yb = F.P(0, 0, 0)[2]
        paint(g, n0, weathered(yb, yb + top + 2, 151 + k, .86))
        def band(h, col=STEEL, w=.05):
            r = rad(h) + .012
            for q in range(n):
                t0, t1 = 2 * math.pi * q / n, 2 * math.pi * (q + 1) / n
                F.quad([(r * math.cos(t0), h - w, r * math.sin(t0)), (r * math.cos(t1), h - w, r * math.sin(t1)), (r * math.cos(t1), h + w, r * math.sin(t1)), (r * math.cos(t0), h + w, r * math.sin(t0))],
                       'lake_solid', (math.cos((t0 + t1) / 2), 0, math.sin((t0 + t1) / 2)), col)
        for h in (.9, 2.1, 3.6, 5.0, 6.4, 7.7):
            band(h, STEEL if h != 6.4 else RUST)
        # the arms over the track
        for h, ln, back in ((7.95, 2.7, .7), (6.65, 1.5, .35)):
            F.box(-.045, .045, h - .05, h + .05, min(-to * back, to * ln), max(-to * back, to * ln), 'lake_solid', RUST)
            F.bar((0, h - .75, to * rad(h)), (0, h - .04, to * ln * .55), .022, RUST)
            F.bar((0, h, to * (ln - .06)), (0, h - .30, to * (ln - .06)), (.045, .035), '#4a3a34', n=8)
        F.box(-.03, .03, 2.05, 2.13, min(0, to * 1.2), max(0, to * 1.2), 'lake_solid', STEEL)
        # the ladder on the side of the traveller, its cage from 2.6 m on
        u0 = rad(0) + .24
        for v in (-.2, .2):
            F.bar((u0, .25, v), (u0, 8.4, v), .025, STEEL, n=6)
        for h in np.arange(.45, 8.4, .32):
            F.bar((u0, h, -.2), (u0, h, .2), .010, STEEL if h01(k, round(h, 2)) > .35 else '#8b6a55', n=5)
        for h in (.9, 3.6, 6.4, 8.2):
            for v in (-.2, .2):
                F.bar((u0, h, v), (rad(h) * .7, h, v * .6), .014, STEEL)
        arc = [(u0 + .62 * math.sin(t), -.33 * math.cos(t)) for t in np.linspace(.0, math.pi, 9)]
        for h in np.arange(2.7, 8.6, .95):
            for (ua, va), (ub, vb) in zip(arc, arc[1:]):
                F.bar((ua, h, va), (ub, h, vb), .016, STEEL)
        for q in (2, 4, 6):
            F.bar((arc[q][0], 2.7, arc[q][1]), (arc[q][0], 8.45, arc[q][1]), .010, STEEL if q != 4 else '#93705c')


def cabinets(inside, g):
    """The relay cabinets and the small posts with a number at the track."""
    yaw = math.atan2(.477, .879)
    for k, (x, z, plinth) in enumerate(D['cabinets']):
        if not inside(x, z):
            continue
        F = L.Fr(g, x, T.hmod(x, z), z, yaw + (.12 if k else -.05), .03 * k)
        w, d, h0, h1 = .46, .29, .16 if plinth else .06, 1.52 if plinth else 1.42
        block(F, -w - .07, w + .07, -.4, h0, -d - .07, d + .07, 171 + k, .95)
        F.box(-w, w, h0, h1, -d, d, 'lake_solid', CABINET)
        c = [(-w - .03, h1, -d - .03), (w + .03, h1, -d - .03), (w + .03, h1, d + .03), (-w - .03, h1, d + .03)]
        e = [(u, h + (.10 if v < 0 else .045), v) for u, h, v in c]
        F.quad(e, 'lake_solid', (0, 1, 0), '#b4b6b0')
        for q in range(4):
            r = (q + 1) % 4
            F.quad([c[q], c[r], e[r], e[q]], 'lake_solid', ((c[q][0] + c[r][0]) / 2, 0, (c[q][2] + c[r][2]) / 2), '#a6a8a2')
        for sg in (-1, 1):                                     # the doors on both sides: the gap, 3 hinges, the lock
            v = sg * (d + .004)
            rim = ((-w + .05, w - .05, h0 + .05, h0 + .062), (-w + .05, w - .05, h1 - .062, h1 - .05), (-w + .05, -w + .062, h0 + .05, h1 - .05), (w - .062, w - .05, h0 + .05, h1 - .05))
            for u0, u1, y0, y1 in rim:
                F.quad([(u0, y0, v), (u1, y0, v), (u1, y1, v), (u0, y1, v)], 'lake_solid', (0, 0, sg), '#6f726e')
            for y in (h0 + .2, (h0 + h1) / 2, h1 - .2):
                F.box(-w + .02, -w + .05, y - .04, y + .04, min(v, v + sg * .02), max(v, v + sg * .02), 'lake_solid', '#8c8e8a')
            y = (h0 + h1) / 2
            F.box(w - .16, w - .09, y - .06, y + .06, min(v, v + sg * .025), max(v, v + sg * .025), 'lake_solid', '#4b4d4b')
    for k, (x, z) in enumerate(D['posts']):
        if not inside(x, z):
            continue
        F = L.Fr(g, x, T.hmod(x, z), z, yaw + .4)
        n = 11                                                 # whitewashed stones round the foot
        ring = [(.47 * (.85 + .3 * h01(k, q, 'r')) * math.cos(6.283 * q / n), .47 * (.85 + .3 * h01(k, q, 'r')) * math.sin(6.283 * q / n)) for q in range(n)]
        for q in range(n):
            (ua, va), (ub, vb) = ring[q], ring[(q + 1) % n]
            F.quad([(ua, -.06, va), (ub, -.06, vb), (ub * .4, .15, vb * .4), (ua * .4, .15, va * .4)], 'lake_solid', (ua + ub, .7, va + vb), ('#c4c2b8', '#b5b2a7', '#d0cec5')[q % 3])
        F.quad([(u * .4, .15, v * .4) for u, v in ring], 'lake_solid', (0, 1, 0), '#bfbdb3')
        s = .085
        F.box(-s, s, 0, .32, -s, s, 'lake_solid', BLACK)
        F.box(-s, s, .32, .84, -s, s, 'lake_solid', WHITE)
        for p, q in (((-s, -s), (s, -s)), ((s, -s), (s, s)), ((s, s), (-s, s)), ((-s, s), (-s, -s))):
            F.quad([(p[0], .84, p[1]), (q[0], .84, q[1]), (0, .97, 0)], 'lake_solid', (p[0] + q[0], .1, p[1] + q[1]), BLACK)
        if k == 0:                                             # the number 0
            for sg in (-1, 1):
                v = sg * (s + .003)
                for u0, u1, y0, y1 in ((-.045, -.025, .47, .71), (.025, .045, .47, .71), (-.030, .030, .69, .72), (-.030, .030, .46, .49)):
                    F.quad([(u0, y0, v), (u1, y0, v), (u1, y1, v), (u0, y1, v)], 'lake_solid', (0, 0, sg), BLACK)


def camp(inside, g):
    """A fire place with 2 logs on the edge of the heath, above the pit."""
    x, z = 1200.5, -353.5
    if not inside(x, z):
        return
    F = L.Fr(g, x, T.hmod(x, z), z, .5)
    F.quad([(.42 * math.cos(t), .025, .42 * math.sin(t)) for t in np.arange(0, 6.28, .5236)], 'lake_solid', (0, 1, 0), '#26231f')
    for q in range(10):
        t, r = q * .6283, .52 + .05 * h01('fire', q)
        u, v, s = r * math.cos(t), r * math.sin(t), .10 + .05 * h01('fire', q, 's')
        L.Fr(g, F.x + u * F.c - v * F.s, F.y, F.z + u * F.s + v * F.c, t + h01('fire', q, 'y')).box(-s, s, -.05, s * 1.3, -s * .8, s * .8, 'lake_solid', ('#77726a', '#5f5b55', '#8a847a')[q % 3])
    for q in range(5):
        t = q * 1.3
        F.bar((.30 * math.cos(t), .03, .30 * math.sin(t)), (-.10 * math.cos(t), .16, -.10 * math.sin(t)), .028, '#2c2723', n=5)
    for v, yaw in ((-1.35, .1), (1.45, -.25)):
        c, s = math.cos(yaw), math.sin(yaw)
        a, b = (-.95 * c, .15, v - .95 * s), (.95 * c, .15, v + .95 * s)
        F.bar(a, b, (.17, .145), '#6a5a49', n=9)
        for e, sg, r in ((a, -1, .17), (b, 1, .145)):
            F.quad([(e[0] + sg * .002, e[1] + r * math.cos(t), e[2] + r * math.sin(t)) for t in np.arange(0, 6.28, .698)], 'lake_solid', (sg, 0, 0), '#b59a72')


def details(i, j, rect, geo):
    if not touches(rect, BOX):
        return
    inside = lambda x, z: rect[0] <= x < rect[2] and rect[1] <= z < rect[3]
    g = L.CGeo()
    for make in (piers, abutment, debris, masts, cabinets, camp):
        make(inside, g)
    if g.F:
        geo[f'solid__W_{i}_{j}_sands'] = g


def rows(rect, kinds, kind_i):
    """(trees, clumps of grass) of the tile, as `rows` of build_lake.py."""
    inside = lambda q: rect[0] <= q[0] < rect[2] and rect[1] <= q[1] < rect[3]
    P, G = [q for q in D['trees'] if inside(q)], [q for q in D['grass'] if inside(q)]
    at = lambda Q: T.hmod(np.array([q[0] for q in Q]), np.array([q[1] for q in Q])) if Q else []
    trees = [[kind_i[k], x, round(float(y) - (.10 if h > 2 else .04), 2), z, round(h01(x, z, 'yaw') * 6.283, 3), round(min(1.6, max(.35, h / kinds[k]['h'])), 2)]
             for (x, z, h, k), y in zip(P, at(P))]
    return trees, [v for (x, z, h, k), y in zip(G, at(G)) for v in (x, round(float(y), 2), z, h, k)]

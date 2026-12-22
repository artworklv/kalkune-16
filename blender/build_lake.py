"""The lake Mičurinieša ezers with its banks and the dachas of Mičurinietis (AGENTS.md section 2o), a part of the tiles
of the territory: build_town.py loads this file and calls `apply` (the water, the bed, the houses of data/lake.json),
`classes` (sand, garden beds, the bed of the lake), `water` and `wall`, `gen_dacha`, `details` (jetties, boats, the
buoy, fences, greenhouses, poles, pylons, wires) and `rows` (trees, hedges, reeds).

Input: data/lake.json (tools/extract_lake.py). Everything stands where the laser scan, the cadastre or the two
satellite images have it; the look of a house behind its roof (walls, windows) is a rule of its id, from photos of
dachas of this village (white silicate brick, painted boards, plaster, a gable of boards).

Coordinates: the game frame; geometry in Blender (x, -z, height) through `T.BL`. `T` is the module build_town.
"""
import functools, json, math, os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = json.load(open(os.path.join(ROOT, 'data', 'lake.json'), encoding='utf-8'))
BOX = tuple(D['box'])
T = None                    # build_town.py (set by `apply`)
LEVEL = POND = None         # game heights of the water
RING = [tuple(p) for p in D['ring']]
PRING = [tuple(p) for p in D['pond']['ring']]
IDS = {D['id'], -D['id']}   # the lake and the small pond on the north bank
SHORE = []                  # [(x0, z0, distance to the shore, inside)] on the 1 m nodes round each water (`apply`)
WAYS = [('service', 3.4, [(2243.86, 383.26), (2241.4, 345.0), (2241.6, 302.0), (2262.0, 292.0), (2300.0, 283.0)]),
        ('track', 2.3, [(1985.0, 47.0), (2008.0, 70.0), (2032.0, 92.0), (2060.0, 114.0), (2076.0, 126.0), (2088.0, 138.0), (2101.0, 155.0), (2125.0, 163.0), (2140.0, 172.0)])]
DEEP = 8.0                  # m of water at the vertex colour 1

MATDEF = {
    'lake_sand': ('lake_sand', (2.2, 2.2), 1.0, 0, 'lake_sand_n', None),
    'lake_bed': ('lake_sand', (2.2, 2.2), 1.0, 0, 'lake_sand_n', None),
    'lake_soil': ('lake_soil', (1.8, 1.8), 1.0, 0, 'lake_soil_n', None),
    'lake_gravel': ('lake_sand', (1.6, 1.6), 1.0, 0, 'lake_sand_n', None),
    'lake_paint': ('lake_planks', (1.3, 1.3), 0.8, 0, 'lake_planks_n', None),
    'lake_roof': ('lake_iron', (1.2, 1.2), 0.55, 0.2, 'lake_iron_n', None),
    'lake_solid': ('#ffffff', None, 0.6, 0, None, None),
    'lake_wire': ('#26282a', None, 0.6, 0, None, None),
    'lake_mesh': ('wt_mesh', (0.5, 0.5), 0.6, 0.6, None, 'clip'),
    'lake_film': ('#dfe8ea', None, 0.35, 0, None, 0.45),
    'lake_water': ('#3b5566', None, 0.1, 0, None, 0.8),
}
TINT = {'lake_bed': ('lake_sand', '#77704c'), 'lake_gravel': ('lake_sand', '#b59d78')}
SHARE = {'lake_mesh': 'k16_wt_mesh'}
QA_COLOUR = {'lake_sand': '#c9b48a', 'lake_bed': '#6f6a4c', 'lake_soil': '#4a3a2b', 'lake_gravel': '#b8a583', 'lake_paint': '#b0a890', 'lake_roof': '#9a9a98',
             'lake_solid': '#8a8a88', 'lake_mesh': '#8a8d90', 'lake_film': '#e8eef0', 'lake_water': '#2f5a5c'}

# the paints of the boards and roofs (sRGB); the textures of lake_paint and lake_roof are grey with this mean
GREY = 0.72
WOOD = {'yellow': '#c4a758', 'green': '#5f7f63', 'blue': '#7393a3', 'ochre': '#bd7a3e', 'grey': '#99917f', 'brown': '#5e4636',
        'red': '#84443a', 'white': '#dcd8cc', 'dark': '#4d4640', 'raw': '#a58a63'}
ROOF = {'red': '#9c4247', 'brown': '#6a4a40', 'slate': '#8d8f8e', 'dark': '#4e5358', 'green': '#587a6b', 'blue': '#6b8cab', 'light': '#c3c4bf'}
STEEL, RUST, BLACK, WHITE = '#7b8082', '#7a4a33', '#17181a', '#dcdcd6'


@functools.lru_cache(None)
def lin(colour, mean=1.0):
    c = T.k16.srgb_to_linear(T.k16.rgb(colour)) / T.k16.srgb_to_linear(np.array([mean] * 3))
    return tuple(float(min(1.0, v)) for v in c)


def h01(*p):
    return T.h01('lake', *p)


def textures(TX, photo, put):
    """The textures of town_parts.glb: sand and tilled soil (Poly Haven), and the grey planks and corrugated iron
    that the vertex colours paint."""
    soil = os.path.join(ROOT, 'web', 'public', 'soil')
    def load(pid):
        return tuple(T.k16.load_pixels(os.path.join(soil, f'{pid}_{s}_1k.jpg'))[1][..., :3].copy() for s in ('diff', 'nor_gl'))
    def tint(px, colour):
        return px * (T.k16.rgb(colour) / px.reshape(-1, 3).mean(0))[None, None, :]
    # chain-link: the texture of the fence of the water tower (build_randene.py)
    TX['wt_mesh'] = T.bpy.data.images.load(os.path.join(ROOT, 'blender', 'tex', 'wt_mesh.png'), check_existing=True)
    px, pn = load('dense_sand')
    put('lake_sand', tint(px, '#cfae76'), pn)
    px, pn = load('farm_soil')
    put('lake_soil', tint(px, '#54422f'), pn)
    for key, pid in (('lake_planks', 'white_planks_clean'), ('lake_iron', 'worn_corrugated_iron')):
        px, pn = photo(pid)
        g = px.mean(2, keepdims=True)
        px = np.clip((px * .35 + g * .65) / g.mean() * GREY, 0, 1)
        put(key, px, pn)


# ============================================================================= the ground and the water

def covers(x, z):
    return BOX[0] <= x <= BOX[2] and BOX[1] <= z <= BOX[3]


def bed(d):
    """The depth of the water d metres from the shore: a shelf, then a slope to 6.4 m. No
    sounding of the lake is public: the slope is a guess."""
    return 0.06 + 0.26 * np.minimum(d, 4.0) + 0.42 * np.clip(d - 4.0, 0, 9.0) + 0.08 * np.clip(d - 13.0, 0, 20.0)


def apply(town, module):
    """Puts the lake into town.json (in memory), into the ground grid and into the list of the houses."""
    global T, LEVEL, POND
    T = module
    LEVEL = D['level'] - T.F1
    POND = D['pond']['level'] - T.F1
    w = next(w for w in town['water'] if w['id'] == D['id'])
    w.update(rings=[[list(p) for p in RING]], level=round(LEVEL, 2), fixed=True, name=D['name'])
    town['water'].append(dict(id=-D['id'], name=None, level=round(POND, 2), fixed=True, rings=[[list(p) for p in PRING]]))
    # the bed and the bank in the ground grid
    G, x0, z0 = T.GRID, T.GJ['x0'], T.GJ['z0']
    for ring, lev, pad, deepest in ((RING, LEVEL, 14, 9.0), (PRING, POND, 8, 1.7)):
        bx = T.bbox(ring)
        i0, k0 = int(bx[0]) - pad - x0, int(bx[1]) - pad - z0
        i1, k1 = int(bx[2]) + pad - x0, int(bx[3]) + pad - z0
        X, Z = np.meshgrid(np.arange(i0, i1) + x0, np.arange(k0, k1) + z0)
        X, Z = X.astype(float), Z.astype(float)
        d = T.np_ring_dist(ring, X.ravel(), Z.ravel()).reshape(X.shape)
        m = T.RM.poly_inside(ring, X, Z)
        SHORE.append((i0 + x0, k0 + z0, d, m))
        g = G[k0:k1, i0:i1]
        depth = np.minimum(bed(d), deepest)
        if ring is RING:                                   # the arm in the north is a marsh
            depth = np.where(X < 1765, np.minimum(depth, 1.3 + np.clip(X - 1735, 0, 30) / 30 * 2.5), depth)
        depth = depth * (1 + 0.12 * np.sin(X * .31 + Z * .17) * np.sin(Z * .23 - X * .11))
        dry = np.maximum(g, lev + 0.04 + 0.12 * np.minimum(d, 2.5)) * 1.0
        k = np.clip((d - 9) / 4, 0, 1)
        dry = dry * (1 - k) + np.where(d > 13, g, np.maximum(g, lev + 0.1)) * k
        g[:] = np.where(m, lev - depth, np.where(d < pad - .5, dry, g))
    # the roads: gravel streets without curbs (both images), the asphalt of the road to the village (the panoramas of
    # August 2026), and the tracks that OpenStreetMap does not have
    for r in town['roads']:
        if r['id'] == 1459123002:
            r.update(surface='asphalt', width=6.0)
        elif r['cls'] in ('street', 'service') and any(covers(*p) for p in r['pts']):
            r.update(surface='dirt', curb=False, sidewalk=None, lit=False, width=min(r['width'], 4.2))
    for k, (cls, wd, pts) in enumerate(WAYS):
        town['roads'].append(dict(id=-1000 - k, cls=cls, width=wd, surface='dirt', curb=False, sidewalk=None, lit=False, name=None, pts=[list(p) for p in pts]))
    # the houses: the roofs of the scan, the buildings that the cadastre does not have
    B = town['buildings']
    for q in D['more']:
        r = T.min_rect([tuple(p) for p in q['pts']])
        B.append(dict(id=len(B), key=str(q['id']), cad=None, osm=None, addr=None, pts=q['pts'], area=r[3] * r[4], tags={}, h=4.0, y0=0, ridge=True,
                      levels=1, roof='gabled', type=q['type'], style='wall_wood', roof_mat='roof_slate', rect=list(r)))
    n = 0
    for b in B:
        r = D['roofs'].get(b.get('key', str(b['id'])))
        if r is None or not b['type']:
            continue
        n += 1
        b['lake'] = True
        rect = list(T.min_rect([tuple(p) for p in b['pts']]))
        kind = r.get('roof', 'mono_v')
        ridge, eave = r.get('ridge', 2.7), r.get('eave', 2.1)
        if kind == 'short':                                # the ridge goes along the short side
            rect = [rect[0], rect[1], rect[2] + math.pi / 2, rect[4], rect[3]]
            kind = 'long'
        eave = min(max(eave, 2.05), 6.5)
        if kind == 'flat':                                 # a flat roof of the fit is a low slope in this village
            kind, ridge = 'mono_v', max(eave, ridge) + .25
        ridge = min(max(ridge, eave + .3), eave + 4.5)
        if rect[3] * rect[4] > 95 and b['type'] == 'house':      # the large houses have hipped roofs (both images)
            eave = max(eave, 2.6)
            kind, ridge = 'hip', eave + min(max(ridge - eave, .22 * rect[4]), .32 * rect[4])
        b.update(rect=rect, eave=round(eave, 2), ridge_h=round(ridge, 2), form=kind, sign=r.get('sign', 1), tone=r.get('tone', 'slate'),
                 levels=2 if eave > 4.4 else 1, roof='gabled', roof_mat='roof_slate')
    print(f"lake: level {LEVEL:.2f}, pond {POND:.2f}, {n} houses ({len(D['more'])} not in the cadastre)")


def shore(n, X, Z):
    """(distance to the shore of the water `n` (0 the lake, 1 the pond), inside it) at the nearest node; 99 far away."""
    x0, z0, d, m = SHORE[n]
    i, k = np.rint(np.asarray(X) - x0).astype(int), np.rint(np.asarray(Z) - z0).astype(int)
    ok = (i >= 0) & (k >= 0) & (i < d.shape[1]) & (k < d.shape[0])
    i, k = np.clip(i, 0, d.shape[1] - 1), np.clip(k, 0, d.shape[0] - 1)
    return np.where(ok, d[k, i], 99.0), ok & m[k, i]


def is_lake(w):
    return w['id'] in IDS


def classes(rect):
    """[(polygons, material)] of the ground round the lake, in the game frame."""
    if rect[2] < BOX[0] or rect[0] > BOX[2] or rect[3] < BOX[1] or rect[1] > BOX[3]:
        return []
    tup = lambda ps: [[tuple(q) for q in p] for p in ps]
    return [(tup(D['sand']), 'lake_sand'), (tup(D['beds']), 'lake_soil')]


def sandy(x, z):
    """The points of the bed at the beaches: sand to 10 m from the bank."""
    out = np.zeros(np.shape(x), bool)
    for p in D['sand']:
        p = [tuple(q) for q in p]
        b = T.bbox(p)
        m = (x > b[0] - 10) & (x < b[2] + 10) & (z > b[1] - 10) & (z < b[3] + 10)
        if m.any():
            out[m] |= T.np_ring_dist(p, x[m], z[m]) < 9
    return out


def lots(x, z):
    """The points on a garden lot: its grass is mown (grass.js)."""
    out = np.zeros(np.shape(x), bool)
    for p in D['lots']:
        b = T.bbox(p)
        m = (x > b[0]) & (x < b[2]) & (z > b[1]) & (z < b[3])
        if m.any():
            out[m] |= T.RM.poly_inside([tuple(q) for q in p], x[m], z[m])
    return out


def fine(X, Z):
    """The grid nodes of 1 m of the ground mesh: the bank and the shelf, the round pond, the sand."""
    return (shore(0, X, Z)[0] < 5.5) | (shore(1, X, Z)[0] < 5.5)


def water(geo, i, j, rect, w):
    """The surface: a triangulated polygon with rings of vertices at the shore, its vertex colour is the depth."""
    from mathutils import Vector
    from mathutils.geometry import delaunay_2d_cdt
    ring = w['rings'][0]
    c = T.clip_rect([tuple(p) for p in ring], rect)
    if len(c) < 3:
        return
    # vertices along the border of the tile: the depth there is that of the next tile
    x0, z0, x1, z1 = rect
    edge = lambda p, q: any(abs(p[k] - v) < 1e-6 and abs(q[k] - v) < 1e-6 for k, v in ((0, x0), (0, x1), (1, z0), (1, z1)))
    c = [r for p, q in zip(c, c[1:] + c[:1]) for r in ([(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t) for t in np.linspace(0, 1, max(1, int(math.dist(p, q))), endpoint=False)] if edge(p, q) else [p])]
    pts = [Vector((x, -z)) for x, z in c]
    if sum(a.x * b.y - b.x * a.y for a, b in zip(pts, pts[1:] + pts[:1])) < 0:
        pts.reverse()
    b = T.bbox(c)
    X, Z = np.meshgrid(np.arange(math.floor(b[0]), b[2], 1.0) + .5, np.arange(math.floor(b[1]), b[3], 1.0) + .5)
    d = shore(0 if w['id'] == D['id'] else 1, X, Z)[0]
    ix, iz = np.floor(X).astype(int), np.floor(Z).astype(int)
    keep = T.RM.poly_inside(c, X, Z) & (((d > .6) & (d < 6) & ((ix + iz) % 2 == 0)) | ((d >= 6) & (d < 18) & (ix % 4 == 0) & (iz % 4 == 0)) | ((ix % 12 == 0) & (iz % 12 == 0) & (d > 6)))
    inner = [Vector((x, -z)) for x, z in zip(X[keep], Z[keep])]
    V, _, F, *_ = delaunay_2d_cdt(pts + inner, [], [list(range(len(pts)))], 1, 1e-5)
    gx, gz = np.array([v.x for v in V]), np.array([-v.y for v in V])
    dep = np.clip((w['level'] - T.gy(gx, gz)) / DEEP, 0, 1)
    # the vertices on the ring itself are at the edge of the water
    on = T.np_ring_dist(ring, gx, gz) < .02
    dep[on] = 0.0
    g = geo.setdefault(f'water__W_{i}_{j}_lake', CGeo())
    g.smooth = True
    n0 = len(g.V)
    for v, q in zip(V, dep):
        g.V.append((v.x, v.y, w['level']))
        g.C.append((float(q),) * 3)
        g.A0.append(0.0)
        g.A1.append(0.0)
    for f in F:
        f = list(f)
        a, b_, c_ = (V[q] for q in f[:3])
        if (b_.x - a.x) * (c_.y - a.y) - (c_.x - a.x) * (b_.y - a.y) < 0:
            f.reverse()
        g.F.append(tuple(n0 + q for q in f))
        g.UV.extend([(V[q].x / 4, V[q].y / 4) for q in f])
        g.M.append('lake_water')


def wall(geo, i, j, rect, w):
    """The invisible wall on the shore of the lake and of the round pond (the water cannot be entered), open at the
    jetties: there it goes along the edges of the deck."""
    rings = D['wall'] if w['id'] == D['id'] else [w['rings'][0]]
    g = geo.setdefault(f'col__W_{i}_{j}', T.TGeo())
    for ring in rings:
        ring = T.ccw([tuple(p) for p in ring])           # a collision triangle stops only who comes from its front
        for _, part in T.clip_line(ring + ring[:1], rect, 0.0):
            for (ax, az), (bx, bz) in zip(part, part[1:]):
                T.quad(g, (ax, w['level'] - 2.5, az), (bx, w['level'] - 2.5, bz), (bx, w['level'] + 3, bz), (ax, w['level'] + 3, az), 'town_shore', (bz - az, 0, -(bx - ax)))


# ============================================================================= geometry with vertex colours

class CGeo:
    """Made in `init_geo`: a TGeo with one colour for each face (`col`, linear)."""


def init_geo():
    global CGeo

    class _C(T.TGeo):
        def __init__(self):
            super().__init__()
            self.C = []
            self.col = (1.0, 1.0, 1.0)

        def poly(self, pts, mat, nh=None, uv=None, ln=None, a0=0.0, a1=0.0, **kw):
            n0 = len(self.V)
            super().poly(pts, mat, nh, uv, ln, a0=a0, a1=a1, **kw)
            self.C.extend([self.col] * (len(self.V) - n0))
    CGeo = _C


class Fr:
    """A local frame at (x, y, z) of the game: u along `yaw` (from +x toward +z), h up, v across."""

    def __init__(self, g, x, y, z, yaw, tilt=0.0):
        self.g, self.x, self.y, self.z = g, x, y, z
        self.c, self.s, self.t = math.cos(yaw), math.sin(yaw), tilt

    def P(self, u, h, v):
        h += u * self.t
        return T.BL(self.x + u * self.c - v * self.s, self.y + h, self.z + u * self.s + v * self.c)

    def box(self, u0, u1, h0, h1, v0, v1, mat, col=None, mean=1.0, a0=0.0):
        g = self.g
        if col:
            g.col = lin(col, mean)
        c = [self.P(u, h, v) for h in (h0, h1) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
        ctr = np.mean(c, 0)
        tu, tv = (T.k16.MATDEF[mat][1] or (1, 1))
        L, W, H = u1 - u0, v1 - v0, h1 - h0
        for idx, (a, b) in (((0, 1, 5, 4), (L, H)), ((3, 2, 6, 7), (L, H)), ((0, 3, 7, 4), (W, H)), ((1, 2, 6, 5), (W, H)), ((4, 5, 6, 7), (L, W)), ((0, 1, 2, 3), (L, W))):
            pts = [c[k] for k in idx]
            # the grain of the planks along the long side of the face
            uv = [(0, 0), (a / tu, 0), (a / tu, b / tv), (0, b / tv)] if a >= b else [(0, 0), (0, a / tv), (b / tu, a / tv), (b / tu, 0)]
            o = (u0 * .37 + h0 * .91 + v0 * .53) % 1
            uv = [(p + o, q + o) for p, q in uv]
            m = np.mean(pts, 0) - ctr
            g.poly(pts, mat, tuple(m), uv=uv, a0=a0)

    def quad(self, pts, mat, nh, col=None, mean=1.0, uv=None, a0=0.0, a1=0.0):
        if col:
            self.g.col = lin(col, mean)
        o = self.P(0, 0, 0)
        n = self.P(*nh) if nh else None
        n = (n[0] - o[0], n[1] - o[1], n[2] - o[2]) if n else None
        self.g.poly([self.P(*p) for p in pts], mat, n, uv=uv, a0=a0, a1=a1)

    def bar(self, p, q, r, col, mat='lake_solid', n=4):
        """A round or square bar between two local points."""
        self.g.col = lin(col)
        a, b = np.array(self.P(*p)), np.array(self.P(*q))
        d = b - a
        L = np.linalg.norm(d)
        if L < 1e-4:
            return
        d /= L
        up = np.array([0, 0, 1.0]) if abs(d[2]) < .9 else np.array([1.0, 0, 0])
        s = np.cross(d, up)
        s /= np.linalg.norm(s)
        t = np.cross(s, d)
        ra, rb = r if isinstance(r, tuple) else (r, r)
        for k in range(n):
            t0, t1 = 2 * math.pi * (k + .5) / n, 2 * math.pi * (k + 1.5) / n
            e0, e1 = s * math.cos(t0) + t * math.sin(t0), s * math.cos(t1) + t * math.sin(t1)
            self.g.poly([tuple(a + e0 * ra), tuple(a + e1 * ra), tuple(b + e1 * rb), tuple(b + e0 * rb)], mat, tuple(e0 + e1))


# ============================================================================= the houses

def gen_dacha(b, solid, deco, glass):
    """A house, a shed or a garage with the roof of the scan: walls up to the slope, a gable, windows with casings, a
    chimney, a porch."""
    bid, t = b['id'], b['type']
    ring = [tuple(p) for p in b['pts']]
    n = len(ring)
    cx, cz, ang, lo, sh = b['rect']
    ca, sa = math.cos(ang), math.sin(ang)
    U = lambda x, z: ((x - cx) * ca + (z - cz) * sa, -(x - cx) * sa + (z - cz) * ca)
    yg = b['yg']
    house = t == 'house' and b['area'] > 15
    base = 0.32 if house else 0.08
    yf, y0 = yg + base, yg - 0.5
    eave, ridge = yg + b['eave'], yg + b['ridge_h']
    if eave < yf + 2.0:
        eave = yf + 2.0
        ridge = max(ridge, eave + .3)
    hu, hv = lo / 2, sh / 2
    if b['form'] == 'long':
        roof = lambda u, v: ridge - (ridge - eave) * abs(v) / hv
    elif b['form'] == 'hip':
        roof = lambda u, v: eave + (ridge - eave) * max(0.0, min(1.0, (hv - abs(v)) / hv, (hu - abs(u)) / hv))
    elif b['form'] == 'mono_u':
        roof = lambda u, v: (eave + ridge) / 2 + b['sign'] * (ridge - eave) / 2 * u / hu
    else:
        roof = lambda u, v: (eave + ridge) / 2 + b['sign'] * (ridge - eave) / 2 * v / hv
    # ---- the finish
    r = h01(bid, 'wall')
    if house:
        wall, paint = ('town_wall_silicate', None) if r < .34 else ('town_wall_plaster', None) if r < .52 else ('town_wall_brick', None) if r < .58 else ('lake_paint', WOOD[('yellow', 'green', 'blue', 'ochre', 'brown', 'grey', 'white')[int(h01(bid, 'paint') * 7)]])
    else:
        wall, paint = ('lake_paint', WOOD[('grey', 'brown', 'raw', 'dark', 'green')[int(h01(bid, 'paint') * 5)]]) if r < .72 else ('town_wall_silicate', None) if r < .86 else ('lake_roof', ROOF[('green', 'light', 'brown')[int(h01(bid, 'paint') * 3)]])
    gable_mat, gable_paint = (wall, paint) if h01(bid, 'gable') < .35 or wall == 'lake_paint' else ('lake_paint', WOOD[('grey', 'brown', 'white', 'green')[int(h01(bid, 'gp') * 4)]])
    trim = WOOD['white'] if h01(bid, 'trim') < .7 else WOOD[('blue', 'green', 'brown')[int(h01(bid, 'tr2') * 3)]]
    solid.col = deco.col = (1.0, 1.0, 1.0)

    def face(g, pts, mat, col, nh, s, **kw):
        """A wall polygon: `pts` game points, `s` their metres along the wall. Boards stand upright (the planks of the
        texture lie along u)."""
        tu, tv = T.k16.MATDEF[mat][1]
        up = mat in ('lake_paint', 'lake_roof')
        uv = [((p[1] - yg) / tu, q / tv) if up and mat == 'lake_paint' else (q / tu, (p[1] - yg) / tv) for p, q in zip(pts, s)]
        g.col = lin(col, GREY) if col else (1.0, 1.0, 1.0)
        g.poly([T.BL(*p) for p in pts], mat, T.BL(*nh), uv=uv, a0=bid, **kw)

    # the side of the door: toward the nearest road
    _, road, rp = T.nearest_road(b['c'])
    best, door = 1e9, -1
    for e in range(n):
        (ax, az), (bx, bz) = ring[e], ring[(e + 1) % n]
        if math.hypot(bx - ax, bz - az) < 1.7:
            continue
        d = math.hypot((ax + bx) / 2 - rp[0], (az + bz) / 2 - rp[1]) if rp else e
        if d < best:
            best, door = d, e
    wi = 0
    for e in range(n):
        (ax, az), (bx, bz) = ring[e], ring[(e + 1) % n]
        L = math.hypot(bx - ax, bz - az)
        if L < .05:
            continue
        ux, uz = (bx - ax) / L, (bz - az) / L
        nx, nz = uz, -ux
        nh = (nx, 0, nz)
        at = lambda s, y, d=0.0: (ax + ux * s - nx * d, y, az + uz * s - nz * d)
        top = lambda s: roof(*U(ax + ux * s, az + uz * s)) - .03
        # the foundation
        T.fquad(solid, at(0, y0, -.03), at(L, y0, -.03), at(L, yf, -.03), at(0, yf, -.03), 'town_plinth', nh, 0, L, y0, yf, a0=bid)
        T.quad(solid, at(0, yf, -.03), at(L, yf, -.03), at(L, yf, 0), at(0, yf, 0), 'town_plinth', (0, 1, 0), a0=bid)
        # the openings: (s0, s1, bottom, top, kind)
        flat_top = min(top(0), top(L), eave) - .12
        opens = []
        ww, wh = (1.0, 1.1) if house else (.6, .5)
        c0 = min(max(L * (.5 if L < 4 else .3 + .4 * h01(bid, 'door')), .8), L - .8)
        if e == door:
            dw, dh = (2.3, 1.95) if t == 'garage' else (.85, min(2.0, flat_top - yf - .05))
            if L > dw + .5:
                c = L / 2 if t == 'garage' else c0
                opens.append((c - dw / 2, c + dw / 2, yf, yf + dh, 'door'))
        bays = int(L // 2.7) if house else (1 if L > 3.2 and h01(bid, e, 'sw') < .45 and t != 'garage' else 0)
        sill = yf + (.85 if house else 1.1)
        if sill + wh < flat_top:
            for q in range(bays):
                c = (q + .5) * L / bays
                if any(c - ww / 2 - .25 < o[1] and c + ww / 2 + .25 > o[0] for o in opens):
                    continue
                opens.append((c - ww / 2, c + ww / 2, sill, sill + wh, 'win'))
        if b['levels'] == 2 and house and sill + wh + 1.7 < min(top(0), top(L)):
            for q in range(max(1, bays)):
                c = (q + .5) * L / max(1, bays)
                if L > 1.8:
                    opens.append((c - ww / 2, c + ww / 2, sill + 2.45, min(sill + 2.45 + wh, min(top(0), top(L)) - .15), 'win'))
        # the crossing of the ridge line on this wall, and an attic window below it
        (u0, v0), (u1, v1) = U(ax, az), U(bx, bz)
        cuts = {0.0, L}
        if b['form'] == 'long' and v0 * v1 < 0:
            sr = L * v0 / (v0 - v1)
            cuts.add(sr)
            if house and ridge - eave > 1.5 and L > 3 and h01(bid, 'attic') < .8:
                opens.append((sr - .35, sr + .35, eave + .35, eave + 1.05, 'win'))
        for o in opens:
            cuts |= {o[0], o[1]}
        cuts = sorted(cuts)
        yb = min(top(0), top(L), eave)                       # the walls change to the gable here
        for a, c in zip(cuts, cuts[1:]):
            if c - a < 1e-4:
                continue
            col = sorted((o for o in opens if o[0] <= a + 1e-6 and o[1] >= c - 1e-6), key=lambda o: o[2])
            y = yf
            for lo_, hi_ in [(o[2], o[3]) for o in col] + [(None, None)]:
                end = lo_ if lo_ is not None else None
                ta, tc = (end, end) if end is not None else (top(a), top(c))
                if min(ta, tc) > y + 1e-4 or max(ta, tc) > y + 1e-4:
                    mid = yb if y < yb - .02 and max(ta, tc) > yb + .05 else None
                    if mid:
                        face(solid, [at(a, y), at(c, y), at(c, mid), at(a, mid)], wall, paint, nh, [a, c, c, a])
                        y1 = mid
                        gm, gp = gable_mat, gable_paint
                    else:
                        y1, (gm, gp) = y, ((wall, paint) if y < yb - .02 else (gable_mat, gable_paint))
                    pts = [at(a, y1), at(c, y1)] + ([at(c, tc)] if tc > y1 + 1e-4 else []) + ([at(a, ta)] if ta > y1 + 1e-4 else [])
                    if len(pts) > 2:
                        face(solid, pts, gm, gp, nh, [a, c] + ([c] if tc > y1 + 1e-4 else []) + ([a] if ta > y1 + 1e-4 else []))
                if hi_ is not None:
                    y = hi_
        fr = Fr(solid, ax, 0, az, math.atan2(uz, ux))         # u along the wall, v < 0... (nx, nz) = -v
        out = -1.0 if (-math.sin(math.atan2(uz, ux)) * nx + math.cos(math.atan2(uz, ux)) * nz) < 0 else 1.0
        V = lambda d: out * d                                 # d metres out of the wall
        def slab(g, s0, s1, h0, h1, d0, d1, mat, col, mean=1.0):
            fr.g = g
            fr.box(s0, s1, h0, h1, min(V(d0), V(d1)), max(V(d0), V(d1)), mat, col, mean, a0=bid)
        for s0, s1, ya, yt, kind in opens:
            for p0, p1, p2, p3, m in (((s0, ya), (s1, ya), (s1, ya), (s0, ya), (0, 1, 0)), ((s0, yt), (s1, yt), (s1, yt), (s0, yt), (0, -1, 0)),
                                      ((s0, ya), (s0, yt), (s0, yt), (s0, ya), (ux, 0, uz)), ((s1, ya), (s1, yt), (s1, yt), (s1, ya), (-ux, 0, -uz))):
                solid.col = (1.0, 1.0, 1.0)
                T.quad(solid, at(p0[0], p0[1]), at(p1[0], p1[1]), at(p2[0], p2[1], .12), at(p3[0], p3[1], .12), 'town_frame', m, a0=bid)
            if kind == 'door':
                dc = WOOD[('brown', 'green', 'dark', 'blue', 'red')[int(h01(bid, 'dc') * 5)]] if t != 'garage' else ('#6b3a2c' if h01(bid, 'dc') < .5 else '#5b6a62')
                w_ = s1 - s0
                face(solid, [at(s0, ya, .08), at(s1, ya, .08), at(s1, yt, .08), at(s0, yt, .08)], 'lake_paint', dc, nh, [0, w_, w_, 0])
                slab(deco, s1 - .16, s1 - .11, ya + .95, ya + 1.05, -.08, -.02, 'lake_solid', STEEL)
                if t == 'garage':
                    slab(deco, (s0 + s1) / 2 - .02, (s0 + s1) / 2 + .02, ya, yt, -.08, -.055, 'lake_solid', '#2b2b2b')
                if house:                                     # a step of concrete and a small roof on 2 posts
                    slab(solid, s0 - .25, s1 + .25, yg - .3, yf - .02, .035, 1.0, 'town_plinth', None)
                    slab(solid, s0 - .1, s1 + .1, yg - .3, yf - .17, 1.0, 1.32, 'town_plinth', None)
                    if h01(bid, 'canopy') < .65 and flat_top > yt + .02:
                        slab(solid, s0 - .45, s1 + .45, yt + .1, yt + .16, 0, 1.25, 'lake_roof', ROOF[b['tone']], GREY)
                        for sp in (s0 - .38, s1 + .3):
                            slab(solid, sp, sp + .08, yg - .2, yt + .1, 1.1, 1.18, 'lake_paint', trim, GREY)
            else:
                m = (s0 + s1) / 2
                f = .055
                for q in ((s0, s1, ya, ya + f), (s0, s1, yt - f, yt), (s0, s0 + f, ya, yt), (s1 - f, s1, ya, yt)) + (((m - .02, m + .02, ya, yt), (s0, s1, yt - .36, yt - .32)) if yt - ya > .8 else ()):
                    slab(deco, *q, -.11, -.06, 'lake_paint', trim, GREY)
                T.quad(glass, at(s0, ya, .09), at(s1, ya, .09), at(s1, yt, .09), at(s0, yt, .09), 'town_window', nh, a0=bid, a1=wi, uv=[(0, 0), (1, 0), (1, 1), (0, 1)])
                wi += 1
                if wall != 'town_wall_plaster' or h01(bid, 'cas') < .4:
                    k = .09                                   # the casing of boards
                    for q in ((s0 - k, s1 + k, yt, yt + k + .02), (s0 - k, s1 + k, ya - k * .7, ya), (s0 - k, s0, ya, yt), (s1, s1 + k, ya, yt)):
                        slab(deco, *q, 0, .025, 'lake_paint', trim, GREY)
                # the room behind the pane
                deco.col = (1.0, 1.0, 1.0)
        if house:                                             # the inner face of the wall
            for a, c in zip(cuts, cuts[1:]):
                col = [o for o in opens if o[0] <= a + 1e-6 and o[1] >= c - 1e-6 and o[2] < yf + 2.3]
                ys = [yf] + [v for o in sorted(col, key=lambda o: o[2]) for v in (o[2], o[3])] + [max(yf + 2.0, yb - .05)]
                for p, q in zip(ys[::2], ys[1::2]):
                    if q > p + .02 and c > a + 1e-3:
                        T.fquad(deco, at(a, p, .16), at(c, p, .16), at(c, q, .16), at(a, q, .16), 'town_wallpaper', (-nx, 0, -nz), a, c, p, q, a0=bid)
    deco.col = solid.col = (1.0, 1.0, 1.0)
    flat = [T.BL(x, 0, z) for x, z in ring]
    deco.poly([(p[0], p[1], yf + .01) for p in flat], 'town_linoleum', (0, 0, 1), a0=bid)
    deco.poly([(p[0], p[1], max(yf + 2.0, eave - .06)) for p in flat], 'town_ceiling', (0, 0, -1), a0=bid)
    # ---- the roof: 2 slopes or 1, 6 cm thick, with verge boards
    R = Fr(solid, cx, 0, cz, ang)
    o, th = (.38 if house else .22), .07
    rc = ROOF[b['tone']]
    rmat = 'lake_roof' if b['tone'] in ('red', 'green', 'blue', 'brown', 'dark') or h01(bid, 'rm') < .25 else None
    def slope(pts, nh):
        """pts: the 4 corners (u, h, v): eave, eave, top, top."""
        w_ = math.hypot(pts[1][0] - pts[0][0], pts[1][2] - pts[0][2])
        l_ = math.dist(pts[0], pts[3])
        uv = [(0, 0), (w_ / 1.2, 0), (w_ / 1.2, l_ / 1.2), (0, l_ / 1.2)]
        R.g = solid
        solid.col = (1.0, 1.0, 1.0)
        R.quad(pts, rmat or 'town_roof_slate', nh, col=rc if rmat else None, mean=GREY, uv=uv, a0=bid)
        low = [(u, h - th, v) for u, h, v in pts]
        R.quad(low, 'lake_paint', tuple(-q for q in nh), col=WOOD['raw'], mean=GREY, a0=bid)
        for p, q in ((0, 1), (1, 2), (2, 3), (3, 0)):
            a, c = pts[p], pts[q]
            nn = ((a[0] + c[0]) / 2 - np.mean([z_[0] for z_ in pts]), 0, (a[2] + c[2]) / 2 - np.mean([z_[2] for z_ in pts]))
            R.quad([(a[0], a[1] - .14, a[2]), (c[0], c[1] - .14, c[2]), c, a], 'lake_paint', nn, col=trim, mean=GREY, a0=bid)
    if b['form'] == 'long':
        k = (ridge - eave) / hv
        for sg in (1, -1):
            slope([(-hu - o, eave - k * o + th, sg * (hv + o)), (hu + o, eave - k * o + th, sg * (hv + o)), (hu + o, ridge + th, 0), (-hu - o, ridge + th, 0)], (0, 1, sg * k))
        R.box(-hu - o, hu + o, ridge + th - .02, ridge + th + .04, -.11, .11, 'lake_solid', '#6e6f70' if not rmat else rc, a0=bid)
    elif b['form'] == 'hip':
        k = (ridge - eave) / hv
        ru, y1 = max(.02, hu - hv), eave - k * o + th
        for sg in (1, -1):
            slope([(-hu - o, y1, sg * (hv + o)), (hu + o, y1, sg * (hv + o)), (ru, ridge + th, 0), (-ru, ridge + th, 0)], (0, 1, sg * k))
            slope([(sg * (hu + o), y1, -hv - o), (sg * (hu + o), y1, hv + o), (sg * ru, ridge + th, .01), (sg * ru, ridge + th, -.01)], (sg * k, 1, 0))
        R.g = solid
        for su in (1, -1):
            for sv in (1, -1):
                R.bar((su * (hu + o), y1 + .02, sv * (hv + o)), (su * ru, ridge + th + .02, 0), .07, rc if rmat else '#6e6f70')
        R.bar((-ru, ridge + th + .02, 0), (ru, ridge + th + .02, 0), .07, rc if rmat else '#6e6f70')
    else:
        k = b['sign'] * (ridge - eave) / 2
        m = (eave + ridge) / 2 + th
        if b['form'] == 'mono_u':
            k /= hu
            slope([(-hu - o, m - k * (hu + o), -hv - o), (-hu - o, m - k * (hu + o), hv + o), (hu + o, m + k * (hu + o), hv + o), (hu + o, m + k * (hu + o), -hv - o)], (-k, 1, 0))
        else:
            k /= hv
            slope([(-hu - o, m - k * (hv + o), -hv - o), (hu + o, m - k * (hv + o), -hv - o), (hu + o, m + k * (hv + o), hv + o), (-hu - o, m + k * (hv + o), hv + o)], (0, 1, -k))
    if house and h01(bid, 'chimney') < .75:
        cu, cv = hu * (h01(bid, 'cu') - .5) * .9, hv * .22 * (1 if h01(bid, 'cv') < .5 else -1)
        yr = roof(cu, cv)
        R.box(cu - .22, cu + .22, yr - .3, max(ridge, yr) + .65, cv - .22, cv + .22, 'town_wall_brick' if h01(bid, 'cb') < .7 else 'town_wall_silicate', '#ffffff', a0=bid)
        R.box(cu - .27, cu + .27, max(ridge, yr) + .65, max(ridge, yr) + .72, cv - .27, cv + .27, 'town_plinth', '#ffffff', a0=bid)
    # ---- a barrel for the rain at a corner, a wood pile at the wall of a shed
    q = ring[int(h01(bid, 'bc') * n)]
    w_ = math.hypot(q[0] - cx, q[1] - cz) or 1
    if house and h01(bid, 'barrel') < .45:
        x, z = q[0] + (q[0] - cx) / w_ * .55, q[1] + (q[1] - cz) / w_ * .55
        y = ground(x, z)
        Fr(solid, x, y, z, 0).bar((0, -.1, 0), (0, .88, 0), .29, ('#2f5f8f', RUST, '#4d6b52')[int(h01(bid, 'bcol') * 3)], n=10)
        Fr(solid, x, y, z, 0).bar((0, .80, 0), (0, .81, 0), (.27, .001), '#101820', n=10)
    solid.col = deco.col = (1.0, 1.0, 1.0)


# ============================================================================= what stands on the ground

LAT = None                  # (x0, z0, heights) of the ground on the 1 m nodes round the tile (`details`)


def lattice(rect):
    """The heights of the ground for the many posts and boards of the tile: one call of the road model."""
    global LAT
    x0, z0 = int(rect[0]) - 40, int(rect[1]) - 40
    X, Z = np.meshgrid(np.arange(x0, int(rect[2]) + 41, 1.0), np.arange(z0, int(rect[3]) + 41, 1.0))
    LAT = (x0, z0, T.hmod(X, Z))


def ground(x, z):
    x0, z0, H = LAT
    u, v = x - x0, z - z0
    i, k = int(u), int(v)
    if u < 0 or v < 0 or i + 1 >= H.shape[1] or k + 1 >= H.shape[0]:
        return float(T.hmod(x, z))
    u, v = u - i, v - k
    return float((H[k, i] * (1 - u) + H[k, i + 1] * u) * (1 - v) + (H[k + 1, i] * (1 - u) + H[k + 1, i + 1] * u) * v)


def along(pts, step):
    """[(ax, az, bx, bz, s)]: pieces of at most `step` metres of the polyline."""
    s = 0.0
    for (ax, az), (bx, bz) in zip(pts, pts[1:]):
        L = math.hypot(bx - ax, bz - az)
        if L < .02:
            continue
        n = max(1, int(round(L / step)))
        for k in range(n):
            yield ax + (bx - ax) * k / n, az + (bz - az) * k / n, ax + (bx - ax) * (k + 1) / n, az + (bz - az) * (k + 1) / n, s + L * k / n
        s += L


def barrier(col, F, a, b, h, mat):
    """The collision of a fence: one quad for each side."""
    q = [F.P(a, -.3, 0), F.P(b, -.3, 0), F.P(b, h, 0), F.P(a, h, 0)]
    col.poly(q, mat)
    col.poly(q[::-1], mat)


def fence(f, inside, g, veil, col):
    """One border of a lot: chain-link on steel posts, pickets, boards, profiled sheet; a gate at the street. The
    hedges are trees (`rows`), with chain-link in them."""
    kind, seed = f['kind'], f['seed']
    H = {'mesh': 1.5, 'hedge': 1.3, 'picket': 1.15, 'board': 1.75, 'sheet': 1.7}[kind]
    pick = lambda o: o[seed % len(o)]
    paint = WOOD[pick(('grey', 'brown', 'green', 'grey', 'yellow'))] if kind in ('picket', 'board') else None
    gate = f.get('gate')
    rng = np.random.default_rng(seed)
    pts = [tuple(p) for p in f['pts']]
    if gate:                                                 # the opening: the line without the gate
        s0, s1 = gate['s'] - gate['w'] / 2, gate['s'] + gate['w'] / 2
    for ax, az, bx, bz, s in along(pts, 2.5):
        mx, mz = (ax + bx) / 2, (az + bz) / 2
        if not inside(mx, mz):
            continue
        L = math.hypot(bx - ax, bz - az)
        parts = [(0.0, L)]
        if gate:
            parts = [(max(0, a), min(L, b)) for a, b in ((0.0, s0 - s), (s1 - s, L)) if min(L, b) - max(0, a) > .1]
        yaw = math.atan2(bz - az, bx - ax)
        ha, hb = ground(ax, az), ground(bx, bz)
        F = Fr(g, ax, ha, az, yaw, (hb - ha) / L)
        for a, b in parts:
            post = STEEL if kind in ('mesh', 'sheet') and seed % 3 else RUST if kind in ('mesh', 'hedge') else WOOD['grey']
            w = .03 if kind in ('mesh', 'hedge', 'sheet') else .045
            F.box(a - w, a + w, -.3, H + .06, -w, w, 'lake_solid', post)
            if kind in ('mesh', 'hedge'):
                veil.poly([F.P(a, .04, 0), F.P(b, .04, 0), F.P(b, H, 0), F.P(a, H, 0)], 'lake_mesh', None, uv=[((s + a) * 2, 0), ((s + b) * 2, 0), ((s + b) * 2, H * 2), ((s + a) * 2, H * 2)])
                if seed % 2:
                    F.bar((a, H, 0), (b, H, 0), .018, post)
            elif kind == 'sheet':
                F.quad([(a, .05, .03), (b, .05, .03), (b, H, .03), (a, H, .03)], 'lake_roof', (0, 0, 1), pick((ROOF['green'], ROOF['brown'], ROOF['light'])), GREY, uv=[(0, 0), ((b - a) / 1.2, 0), ((b - a) / 1.2, H / 1.2), (0, H / 1.2)])
                F.quad([(a, .05, .02), (b, .05, .02), (b, H, .02), (a, H, .02)], 'lake_roof', (0, 0, -1), None, uv=[(0, 0), ((b - a) / 1.2, 0), ((b - a) / 1.2, H / 1.2), (0, H / 1.2)])
            else:
                for h in (.3, H - .3):
                    F.box(a, b, h, h + .07, .02, .05, 'lake_paint', WOOD['grey'], GREY)
                pw, gap = (.075, .055) if kind == 'picket' else (.135, .015)
                u = a + gap
                while u + pw < b:
                    if rng.random() > .03:                   # now and then a board is gone
                        h = H + rng.uniform(-.03, .03)
                        sh = rng.uniform(.82, 1.08)
                        g.col = tuple(min(1, c * sh) for c in lin(paint, GREY))
                        for v, nz in ((.07, 1), (.05, -1)):
                            q = [(u, .07, v), (u + pw, .07, v), (u + pw, h, v)] + ([(u + pw / 2, h + .06, v)] if kind == 'picket' else []) + [(u, h, v)]
                            uv = [(p[1] / 1.3, (p[0] + s) / 1.3) for p in q]
                            F.quad(q, 'lake_paint', (0, 0, nz), uv=uv)
                    u += pw + gap
            barrier(col, F, a, b, H + .25, 'town_shore' if kind in ('mesh', 'hedge') else 'town_fence')
    if gate:
        x = z = None
        s = 0.0
        for (ax, az), (bx, bz) in zip(pts, pts[1:]):
            L = math.hypot(bx - ax, bz - az)
            if s <= gate['s'] <= s + L + 1e-6:
                k = (gate['s'] - s) / L
                x, z, yaw = ax + (bx - ax) * k, az + (bz - az) * k, math.atan2(bz - az, bx - ax)
            s += L
        if x is None or not inside(x, z):
            return
        y, w = ground(x, z), gate['w'] / 2
        F = Fr(g, x, y, z, yaw)
        steel = gate['style'] == 'steel'
        for u in (-w, w):
            F.box(u - .05, u + .05, -.4, 1.75, -.05, .05, 'lake_solid', RUST if steel else WOOD['brown'])
        red = pick(('#6e3428', '#4d6350', '#5a5e60'))
        leaves = ((-w + .07, -.015), (.015, w - .07)) if w > 1 else ((-w + .07, w - .07),)
        for a, b in leaves:
            if steel:                                         # sheet below, bars above (the panorama at the road)
                F.box(a, b, .12, 1.15, -.012, .012, 'lake_solid', red)
                for h in (.12, 1.15, 1.5):
                    F.box(a, b, h - .02, h + .02, -.02, .02, 'lake_solid', red)
                for q in np.arange(a, b + .01, (b - a) / 4):
                    F.box(q - .012, q + .012, 1.15, 1.5, -.012, .012, 'lake_solid', red)
            else:                                             # a frame with slanted laths
                c = pick((WOOD['grey'], WOOD['brown'], WOOD['raw']))
                for q in ((a, b, .12, .2), (a, b, 1.32, 1.4), (a, a + .08, .12, 1.4), (b - .08, b, .12, 1.4)):
                    F.box(*q, -.02, .02, 'lake_paint', c, GREY)
                q = a - 1.1
                while q < b:
                    u0, h0, u1, h1 = q, .2, q + 1.12, 1.32
                    if u0 < a: h0, u0 = h0 + (a - u0), a
                    if u1 > b: h1, u1 = h1 - (u1 - b), b
                    if u1 > u0 + .05:
                        F.quad([(u0, h0, .03), (u0 + .07, h0, .03), (u1, h1 - .07, .03), (u1, h1, .03)], 'lake_paint', (0, 0, 1), c, GREY)
                        F.quad([(u0, h0, .015), (u0 + .07, h0, .015), (u1, h1 - .07, .015), (u1, h1, .015)], 'lake_paint', (0, 0, -1), c, GREY)
                    q += .15
        barrier(col, F, -w, w, 1.75, 'town_fence')


def greenhouse(q, g, film):
    """A tunnel of film on hoops."""
    cx, cz, ang, lo, w = q
    F = Fr(g, cx, ground(cx, cz), cz, ang)
    r, hh = w / 2, min(2.1, w * .72)
    arc = [(-math.cos(math.pi * k / 10) * r, math.sin(math.pi * k / 10) ** .8 * hh) for k in range(11)]
    m = max(2, int(round(lo / 1.0)))
    for k in range(m + 1):
        u = -lo / 2 + lo * k / m
        for (v0, h0), (v1, h1) in zip(arc, arc[1:]):
            F.bar((u, h0, v0), (u, h1, v1), .014, STEEL, n=3)
    F.g = film
    for (v0, h0), (v1, h1) in zip(arc, arc[1:]):
        nh = (0, (v1 - v0), -(h1 - h0))
        for u0, u1 in ((-lo / 2, 0), (0, lo / 2)):
            F.quad([(u0, h0, v0), (u1, h0, v0), (u1, h1, v1), (u0, h1, v1)], 'lake_film', nh)
    for u in (-lo / 2, lo / 2):
        F.quad([(u, h, v) for v, h in arc], 'lake_film', (1 if u > 0 else -1, 0, 0))
    F.g = g
    for v0, v1, h0, h1 in ((-.4, -.36, 0, 1.75), (.36, .4, 0, 1.75), (-.4, .4, 1.71, 1.75)):
        F.box(-lo / 2 - .03, -lo / 2 + .01, h0, h1, v0, v1, 'lake_paint', WOOD['raw'], GREY)
    F.box(-lo / 2, lo / 2, -.1, .16, -r - .03, -r + .02, 'lake_paint', WOOD['grey'], GREY)
    F.box(-lo / 2, lo / 2, -.1, .16, r - .02, r + .03, 'lake_paint', WOOD['grey'], GREY)


def jetty(j, g, col):
    (ax, az), (bx, bz), w = j['a'], j['b'], j['w']
    L = math.hypot(bx - ax, bz - az) + 1.0                   # 1 m on the bank
    yaw = math.atan2(bz - az, bx - ax)
    x, z = ax - math.cos(yaw), az - math.sin(yaw)
    top = LEVEL + .42
    F = Fr(g, x, top, z, yaw)
    rng = np.random.default_rng(int(abs(ax) * 10))
    u = 0.0
    while u < L:
        b = rng.uniform(.12, .16)
        sh = rng.uniform(.75, 1.1)
        g.col = tuple(min(1, c * sh) for c in lin(WOOD['grey'], GREY))
        e = rng.uniform(-.03, .03)
        F.box(u, u + b, -.035, 0, -w / 2 + e, w / 2 + e, 'lake_paint')
        u += b + .012
    for v in (-w / 2 + .12, w / 2 - .16):
        F.box(.1, L, -.14, -.036, v, v + .05, 'lake_paint', WOOD['brown'], GREY)
    n = max(2, int(L // 2.2) + 1)
    for k in range(n):
        u = .4 + (L - .55) * k / (n - 1)
        for v in (-w / 2 + .02, w / 2 - .02):
            p = F.P(u, 0, v)
            y = float(T.gy(p[0], -p[1])) - .4 - top
            tall = .55 if k == n - 1 and L > 9 else .02
            F.bar((u, y, v), (u, tall, v), .055, WOOD['dark'], n=7)
        F.bar((u, -.2, -w / 2), (u, -.2, w / 2), .035, WOOD['dark'])
    # a step from the bank
    h = ground(x, z)
    if top - h > .3:
        F.box(-.45, -.02, h - top - .2, (h - top) / 2, -w / 2, w / 2, 'lake_paint', WOOD['grey'], GREY)
    c = [F.P(u, 0.0, v) for u, v in ((0, -w / 2), (L, -w / 2), (L, w / 2), (0, w / 2))]
    if L > 12:                                               # a bench at the end of the long ones
        F.box(L - 1.5, L - 1.2, .42, .46, -w / 2 + .1, w / 2 - .1, 'lake_paint', WOOD['raw'], GREY)
        for v in (-w / 2 + .2, w / 2 - .25):
            F.box(L - 1.4, L - 1.3, 0, .42, v, v + .06, 'lake_paint', WOOD['raw'], GREY)


def boat(b, g):
    """A rowing boat of 3.8 m: 7 sections of a clinker hull, thwarts, oars."""
    up = b['kind'] == 'upturned'
    y = ground(b['x'], b['z']) + .56 if up else LEVEL - .1
    F = Fr(g, b['x'], y, b['z'], b['yaw'])
    k = -1.0 if up else 1.0
    col = {'rower': '#6f8a6c', 'upturned': '#b98a52', 'moored': '#7a8c94'}[b['kind']]
    sec = []
    for q in range(8):
        t = q / 7
        w = .66 * math.sin(math.pi * (.16 + .80 * t) ** .8) ** .7 if q < 7 else .03
        keel = .02 + .10 * (2 * t - 1) ** 4 + (.16 if q == 7 else 0)
        sheer = .44 + .14 * (2 * t - 1) ** 2
        sec.append((-1.9 + 3.8 * t, w, keel, sheer))
    prof = lambda s: [(-s[1], s[3]), (-s[1] * .88, s[2] + (s[3] - s[2]) * .45), (-s[1] * .5, s[2] + .03), (0, s[2]), (s[1] * .5, s[2] + .03), (s[1] * .88, s[2] + (s[3] - s[2]) * .45), (s[1], s[3])]
    for a, c in zip(sec, sec[1:]):
        pa, pc = prof(a), prof(c)
        for q in range(6):
            for off, sg, cc in ((0, 1, col), (.02, -1, WOOD['raw'])):
                pts = [(a[0], k * (pa[q][1] + off), pa[q][0]), (c[0], k * (pc[q][1] + off), pc[q][0]), (c[0], k * (pc[q + 1][1] + off), pc[q + 1][0]), (a[0], k * (pa[q + 1][1] + off), pa[q + 1][0])]
                m = (pa[q][0] + pa[q + 1][0]) / 2
                n = (0, sg * k * (-1 if abs(m) < .5 * a[1] else -.2), sg * (m * 3 or .01))
                F.quad(pts, 'lake_paint', n, cc, GREY)
        for sg in (-1, 1):                                    # the gunwale
            F.bar((a[0], k * a[3], sg * a[1]), (c[0], k * c[3], sg * c[1]), .022, WOOD['brown'])
    s = sec[0]
    F.quad([(s[0], k * h, v) for v, h in prof(s)], 'lake_paint', (-1, 0, 0), col, GREY)
    F.quad([(s[0] + .02, k * h, v) for v, h in prof(s)], 'lake_paint', (1, 0, 0), WOOD['raw'], GREY)
    if not up:
        for u, w in ((-1.45, .56), (-.35, .62), (.75, .55)):
            F.box(u - .13, u + .13, .30, .33, -w, w, 'lake_paint', WOOD['raw'], GREY)
        for sg in (-1, 1):
            if b['kind'] == 'rower':
                F.bar((-.1, .5, sg * .66), (.35, .06, sg * 2.0), .022, WOOD['raw'])
                F.bar((.35, .06, sg * 2.0), (.5, -.02, sg * 2.35), (.03, .08), WOOD['raw'])
            else:
                F.bar((-1.2, .36, sg * .2), (1.1, .42, sg * .22), .022, WOOD['raw'])
    else:
        for u in (-1.1, 1.1):                                 # it lies on 2 beams
            F.box(u - .07, u + .07, -.62, -.44, -.8, .8, 'lake_paint', WOOD['grey'], GREY)


def buoy(g):
    """The water quality buoy of the project Lakes Go Digital (photos of LHEI, 2026): 2 black floats, 2 truncated
    pyramids of a white frame with solar panels, a weather station."""
    F = Fr(g, D['buoy']['x'], LEVEL, D['buoy']['z'], .6)
    for s, st in ((-.62, False), (.62, True)):
        n = 14
        rim = [(s + .66 * math.cos(2 * math.pi * k / n), .66 * math.sin(2 * math.pi * k / n)) for k in range(n)]
        F.quad([(u, .16, v) for u, v in rim], 'lake_solid', (0, 1, 0), BLACK)
        for (u0, v0), (u1, v1) in zip(rim, rim[1:] + rim[:1]):
            F.quad([(u0, -.2, v0), (u1, -.2, v1), (u1, .16, v1), (u0, .16, v0)], 'lake_solid', (u0 + u1 - 2 * s, 0, v0 + v1), BLACK)
        lo, hi, h0, h1 = .40, .24, .2, .82
        P = lambda r, h, k: (s + r * (1, 1, -1, -1)[k % 4], h, r * (-1, 1, 1, -1)[k % 4])
        for k in range(4):
            F.bar(P(lo, h0, k), P(hi, h1, k), .025, WHITE)
            F.bar(P(hi, h1, k), P(hi, h1, k + 1), .02, WHITE)
            F.bar(P(lo, h0, k), P(lo, h0, k + 1), .02, WHITE)
            m = ((1, 0, 0), (0, 0, 1), (-1, 0, 0), (0, 0, -1))[k]
            q = [P(lo * .86, h0 + .05, k), P(lo * .86, h0 + .05, k + 1), P(hi * .86, h1 - .04, k + 1), P(hi * .86, h1 - .04, k)]
            q = [(u + m[0] * .05, h, v + m[2] * .05) for u, h, v in q]
            F.quad(q, 'lake_solid', (m[0], .3, m[2]), '#10141d')
        if st:
            F.bar((s, h1, 0), (s, h1 + .3, 0), .02, WHITE, n=6)
            F.box(s - .32, s + .32, h1 + .3, h1 + .34, -.02, .02, 'lake_solid', WHITE)
            F.bar((s - .28, h1 + .2, 0), (s - .28, h1 + .52, 0), .1, WHITE, n=10)
            F.quad([(s - .28 + .1 * math.cos(q), h1 + .52, .1 * math.sin(q)) for q in np.arange(0, 6.28, .628)], 'lake_solid', (0, 1, 0), WHITE)
            for q in range(5):
                F.bar((s, h1 + .1 + q * .05, 0), (s, h1 + .13 + q * .05, 0), .075, WHITE, n=8)
            F.bar((s + .28, h1 + .1, 0), (s + .28, h1 + .56, 0), .03, WHITE, n=6)
            for q in range(3):
                a = q * 2.094
                e = (s + .28 + .16 * math.cos(a), h1 + .57, .16 * math.sin(a))
                F.bar((s + .28, h1 + .57, 0), e, .008, BLACK)
                F.bar(e, (e[0], e[1] - .05, e[2]), .035, BLACK, n=6)
    for x, z in D['floats']:
        Fr(g, x, LEVEL, z, 0).bar((0, -.1, 0), (0, .16, 0), (.16, .06), WHITE, n=8)


def wire(g, a, b, sag, r=.012, n=14):
    """A wire between two game points (x, y, z) with its sag: 2 crossed ribbons. Their normals are the directions from
    the axis to the edge: town.js widens a ribbon to one pixel with them (a far wire is thinner than a pixel)."""
    P = [np.array(a) + (np.array(b) - np.array(a)) * t - np.array([0, 4 * sag * t * (1 - t), 0]) for t in np.linspace(0, 1, n + 1)]
    d = np.array([b[2] - a[2], 0, a[0] - b[0]], float)
    d /= np.linalg.norm(d) or 1
    up = np.array([0, 1.0, 0])
    for p, q in zip(P, P[1:]):
        for e in (d, up):
            q4 = [T.BL(*(p - e * r)), T.BL(*(q - e * r)), T.BL(*(q + e * r)), T.BL(*(p + e * r))]
            lo, hi = T.BL(*-e), T.BL(*e)
            g.poly(q4, 'lake_wire', None, uv=[(0, 0)] * 4, ln=[lo, lo, hi, hi])


VERGE = 0.8                 # m from the edge of a road to the axis of a pole (owner: on the grass, not on the road)
POLES = None


def road_gap(x, z):
    """The distance from the point to the edge of the nearest road (< 0 on it), the point on its axis, its half width
    and direction."""
    best = (99.0, None, 0.0, None)
    for q in T.FEAT.roads.near(x - 20, z - 20, x + 20, z + 20):
        for (ax, az), (bx, bz) in zip(q['pts'], q['pts'][1:]):
            L = math.hypot(bx - ax, bz - az)
            if L < .01:
                continue
            d, t = T.seg_dist(x, z, ax, az, bx, bz)
            if d - q['width'] / 2 < best[0]:
                best = (d - q['width'] / 2, (ax + (bx - ax) * t, az + (bz - az) * t), q['width'] / 2, ((bx - ax) / L, (bz - az) / L))
    return best


def pole_places():
    """The poles of D['lines'] (each 36 m or less). A pole on a road or at its edge goes to the grass beside it: all
    poles of a line on one side where that is free, clear of houses, gates, trees and of the other roads."""
    global POLES
    if POLES is not None:
        return POLES
    gates = []
    for f in D['fences']:
        if 'gate' in f:
            for ax, az, bx, bz, q in along([tuple(p) for p in f['pts']], .5):
                if q <= f['gate']['s'] < q + .8:
                    gates.append((ax, az))
    def free(x, z):
        return (road_gap(x, z)[0] >= VERGE - .02 and not any(T.inside(b['pts'], x, z) or T.ring_dist(b['pts'], x, z) < .9 for b in T.FEAT.blds.near(x - 2, z - 2, x + 2, z + 2))
                and all(math.hypot(a - x, c - z) > 2.4 for a, c in gates) and all(math.hypot(q[0] - x, q[1] - z) > .9 for q in D['trees']))
    def verge(x, z, u, side):
        """The free place beside the road next to the point, on the side `side` of the direction u, or None."""
        gap, foot, half, d = road_gap(x, z)
        if gap >= VERGE and (free(x, z) or half == 0):
            return x, z
        if d[0] * u[0] + d[1] * u[1] < 0:
            d = (-d[0], -d[1])
        for out in (VERGE, VERGE + .5, VERGE + 1.1):
            for k in sorted(np.arange(-14, 14.1, 1.0), key=abs):
                o = side * (half + out)
                q = foot[0] + d[0] * k - d[1] * o, foot[1] + d[1] * k + d[0] * o
                if free(*q):
                    return q
        return None
    POLES, moved = [], 0
    for line in D['lines']:
        P = []
        for (ax, az), (bx, bz) in zip(line, line[1:]):
            L = math.hypot(bx - ax, bz - az)
            n = max(1, round(L / 36))
            P += [(ax + (bx - ax) * k / n, az + (bz - az) * k / n) for k in range(n)]
        P.append(tuple(line[-1]))
        U = []
        for k in range(len(P)):
            a, b = P[max(0, k - 1)], P[min(len(P) - 1, k + 1)]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            U.append(((b[0] - a[0]) / L, (b[1] - a[1]) / L))
        sides = {sd: [verge(*p, u, sd) for p, u in zip(P, U)] for sd in (1, -1)}
        sd = min((1, -1), key=lambda q: (sum(p is None for p in sides[q]), sum(math.dist(a, b) for a, b in zip(sides[q], P) if a)))
        Q = [a or b for a, b in zip(sides[sd], sides[-sd])]
        for p, q in zip(P, Q):
            if q is None:                                     # the wires go on to the next pole
                print(f'lake: no free verge for the pole at {p}: left out')
            else:
                moved += p != q
        POLES.append([q for q in Q if q])
    n = sum(map(len, POLES))
    print(f'lake: {n} street poles, {moved} moved to the verge, the nearest {min(road_gap(*p)[0] for q in POLES for p in q):.2f} m from the edge of a road')
    return POLES


def street_poles(inside, g, w):
    """The poles of the street lines at the bends and each 35 m, a crossarm, 4 insulators and wires."""
    for P in pole_places():
        if not any(inside(a[0] + (b[0] - a[0]) * k / 8, a[1] + (b[1] - a[1]) * k / 8) for a, b in zip(P, P[1:]) for k in range(9)):
            continue
        tops = []
        for k, (x, z) in enumerate(P):
            a, b = P[max(0, k - 1)], P[min(len(P) - 1, k + 1)]
            yaw = math.atan2(b[1] - a[1], b[0] - a[0])
            y = ground(x, z)
            F = Fr(g, x, y, z, yaw)
            H = 7.8
            c = lambda p: (p[0], p[2], -p[1])
            tops.append([c(F.P(0, H - .25 + .1, v)) for v in (-.55, -.2, .2, .55)])
            if not inside(x, z):
                continue
            conc = h01(round(x), round(z), 'pole') < .4
            F.bar((0, -.4, 0), (0, H, 0), (.14, .09), '#9a978f' if conc else '#5d5346', n=8)
            if not conc:                                      # a concrete stub beside a wooden pole
                F.box(.12, .26, -.4, 1.5, -.08, .08, 'lake_solid', '#8f8c84')
            F.box(-.05, .05, H - .35, H - .25, -.7, .7, 'lake_solid', STEEL)
            for v in (-.55, -.2, .2, .55):
                F.bar((0, H - .25, v), (0, H - .13, v), (.035, .025), WHITE, n=6)
        for k in range(len(P) - 1):
            if inside((P[k][0] + P[k + 1][0]) / 2, (P[k][1] + P[k + 1][1]) / 2):
                for p, q in zip(tops[k], tops[k + 1]):
                    wire(w, p, q, .35, .007, 6)


def pylons(inside, g, w):
    """The 2 lines of 20 kV on lattice towers (the wires at the heights of the scan)."""
    for line, sags in zip(D['pylons'], D['sags']):
        arms = []
        for k, (x, z, top, hs) in enumerate(line):
            a, b = line[max(0, k - 1)], line[min(len(line) - 1, k + 1)]
            yaw = math.atan2(b[1] - a[1], b[0] - a[0])
            y = ground(x, z)
            F = Fr(g, x, y, z, yaw)
            top, hs = top - T.F1 - y, [h - T.F1 - y for h in hs]
            reach = (2.7, 3.6, 2.7)
            c = lambda p: (p[0], p[2], -p[1])
            arms.append([c(F.P(0, h, sg * r)) for h, r in zip(hs, reach) for sg in (-1, 1)] + [c(F.P(0, top, 0))])
            if not inside(x, z):
                continue
            half = lambda h: max(.16, 1.55 * (1 - h / (hs[0] + 1)) + .55) if h < hs[0] + 1 else max(.1, .55 * (1 - (h - hs[0] - 1) / (top - hs[0] - 1)) + .1)
            lev = [0.0]
            while lev[-1] < top - 1:
                lev.append(min(top, lev[-1] + max(1.3, half(lev[-1]) * 1.9)))
            lev[-1] = top
            for h0, h1 in zip(lev, lev[1:]):
                a0, a1 = half(h0), half(h1)
                C = lambda r, h, q: (r * (1, 1, -1, -1)[q % 4], h, r * (-1, 1, 1, -1)[q % 4])
                for q in range(4):
                    F.bar(C(a0, h0, q), C(a1, h1, q), .055, '#7c8284')
                    F.bar(C(a0, h0, q), C(a1, h1, q + 1), .028, '#7c8284')
                    F.bar(C(a0, h0, q + 1), C(a1, h1, q), .028, '#7c8284')
                    F.bar(C(a1, h1, q), C(a1, h1, q + 1), .028, '#7c8284')
            for q in range(4):
                u, _, v = (1.0, 0, -1.0) if q == 0 else (1.0, 0, 1.0) if q == 1 else (-1.0, 0, 1.0) if q == 2 else (-1.0, 0, -1.0)
                F.box(u * half(0) - .35, u * half(0) + .35, -.6, .25, v * half(0) - .35, v * half(0) + .35, 'town_plinth', '#ffffff')
            for h, r in zip(hs, reach):
                e = h + 1.1
                for sg in (-1, 1):
                    for u in (-half(e), half(e)):
                        F.bar((u, e, sg * half(e)), (0, e, sg * r), .04, '#7c8284')
                        F.bar((u, e + .9, sg * half(e + .9)), (0, e, sg * r), .035, '#7c8284')
                    F.bar((0, e, sg * r), (0, h, sg * r), .05, '#4a3a34', n=6)
        for k, sag in enumerate(sags):
            A, B = arms[k], arms[k + 1]
            n = 24
            for p, q in zip(A, B):
                pts = [(np.array(p) + (np.array(q) - np.array(p)) * t - np.array([0, 4 * sag * t * (1 - t), 0])) for t in np.linspace(0, 1, n + 1)]
                for a, b in zip(pts, pts[1:]):
                    if inside((a[0] + b[0]) / 2, (a[2] + b[2]) / 2):
                        wire(w, tuple(a), tuple(b), 0, .016, 1)


def details(i, j, rect, geo):
    """All that stands at the lake and on the lots, in the tile."""
    x0, z0, x1, z1 = rect
    inside = lambda x, z: x0 <= x < x1 and z0 <= z < z1
    g, veil, film, col, w = CGeo(), T.TGeo(), T.TGeo(), T.TGeo(), T.TGeo()
    for f in D['fences']:
        fence(f, inside, g, veil, col)
    for q in D['green']:
        if inside(q[0], q[1]):
            greenhouse(q, g, film)
    for q in D['jetties']:
        if inside(*q['b']):
            jetty(q, g, col)
    for q in D['boats']:
        if inside(q['x'], q['z']):
            boat(q, g)
    if inside(D['buoy']['x'], D['buoy']['z']):
        buoy(g)
    for q in D['logs']:
        if inside(*q['a']):
            F = Fr(g, 0, 0, 0, 0)
            (ax, az), (bx, bz) = q['a'], q['b']
            F.bar((ax, ground(ax, az) + .15, az), (bx, LEVEL + .05, bz), (q['r'], q['r'] * .5), '#4b4036', n=8)
            for k in range(5):                                # dead branches
                t = .35 + .13 * k
                p = (ax + (bx - ax) * t, ground(ax, az) * (1 - t) + LEVEL * t + .15 * (1 - t), az + (bz - az) * t)
                a = k * 2.1
                F.bar(p, (p[0] + math.cos(a) * 1.1, p[1] + .7, p[2] + math.sin(a) * 1.1), (.035, .012), '#5a4d41')
    street_poles(inside, g, w)
    pylons(inside, g, w)
    for name, q in ((f'solid__W_{i}_{j}_lake', g), (f'deco__W_{i}_{j}_veil', veil), (f'glass__W_{i}_{j}_film', film), (f'deco__W_{i}_{j}_wires', w)):
        if q.F:
            geo[name] = q
    if col.F:
        # the fences: their own collision (a chain-link lets a bullet through: town_shore)
        geo[f'col__W_{i}_{j}_lots'] = col


def rows(rect, kinds, kind_i):
    """(trees, reeds) of the tile: [kind, x, y, z, yaw, scale] and flat [x, y, z, height, kind]."""
    x0, z0, x1, z1 = rect
    inside = lambda x, z: x0 <= x < x1 and z0 <= z < z1
    out = []
    for x, z, h, k in D['trees']:
        if inside(x, z):
            q = kinds[k]
            out.append([kind_i[k], x, z, h01(x, z, 'yaw') * 6.283, min(1.55, max(.22, h / q['h']))])
    for f in D['fences']:
        if f['kind'] != 'hedge':
            continue
        gate = f.get('gate')
        for ax, az, bx, bz, s in along([tuple(p) for p in f['pts']], .95):
            if inside(ax, az) and not (gate and abs(s - gate['s']) < gate['w'] / 2 + .6):
                r = h01(round(ax, 1), round(az, 1), 'hedge')
                out.append([kind_i['lilac'], ax + (r - .5) * .3, az + (r * 7 % 1 - .5) * .3, r * 6.283, (1.45 + .7 * ((r * 13) % 1)) / kinds['lilac']['h'] * (1.0 if f['seed'] % 3 else 1.25)])
    trees = []
    if out:
        hs = T.hmod(np.array([q[1] for q in out]), np.array([q[2] for q in out]))
        # the willow scrub in the water stands on the bed near the shore
        trees = [[q[0], round(q[1], 2), round(max(float(h), LEVEL - .7) - .12, 2), round(q[2], 2), round(q[3], 3), round(q[4], 2)] for q, h in zip(out, hs)]
    R = [q for q in D['reeds'] if inside(q[0], q[1])]
    reeds = []
    if R:
        hs = T.hmod(np.array([q[0] for q in R]), np.array([q[1] for q in R]))
        wet = shore(0, [q[0] for q in R], [q[1] for q in R])[1]
        for (x, z, h, k), y, w in zip(R, hs, wet):
            if y < LEVEL - 1.3 and w:
                continue                                      # deeper than reeds grow
            reeds += [x, round(float(y), 2), z, round(h + max(0.0, min(.9, LEVEL - float(y))), 2), k]
    return trees, reeds

"""The water tower of Randene ("Ūdenstornis", Artēziskā aka 3), the fifth structure of the game (house index 4, key
'WT'). build_k16.py loads this file and calls it. Section 2g of AGENTS.md has the decisions.

Sources (data/randene/, the owner's package, and the agent's queries):
- VZD (cadastre), building 44600040591003: water tower, in use since 1987, 225 m3. The polygon of the cadastral map
  (KKEngineeringStructurePoly, LKS-2020) is a triangle A, B, C round the centre O (655385.850, 191896.124): the axes
  of the 3 pylons. Randene_225m3.pdf: 3 faceted concrete pylons, 3 tiers of round tanks between them, a platform
  with a mast on top; the lower pylons are wide, above the steps under the lowest tanks only their outer parts go on.
- The airborne laser scan of LĢIA (tile 2443-42-21, tools/extract_ground.py): ground 114.66 m, the top of the
  concrete 31.0 m and the top of the mast 40.7 m above it; the mast 1 m from O (MAST); points on the faces of the
  lower pylons from 3.3 to 7.0 m from O.
- OpenStreetMap (data/randene/osm_tower.json): the equipment booth (way 1264879648, 3.45 x 2.42 m), the tracks to the
  tower (build_site.py `tracks`).
- The owner's photos (blender/ref/randene/): the mast (red and white lattice, 3 panel antennas, dishes, guy wires),
  the booth (light grey steel, arched roof, louvres, on concrete blocks), the fence (rusty mesh on steel posts).

The frame of the tower (houses.js): origin O on the ground (game y DY), turned by YAW (three.js rotation.y). In the
frame, pylon 0 (the pylon with the ladder, at VZD point C) lies on +x; pylons 1 and 2 at 120 and 240 degrees. A pylon
point is (r, t): r from O along the axis of the pylon, t across it (to +z of the frame for pylon 0).
"""
import json, math, os
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = 4                                   # the index of the house in the game and in the server
NAME = 'Ūdenstornis, Randene'

# ----------------------------------------------------------------------------- frame and dimensions

# O (VZD) in the game frame; the turn that puts the 3 VZD points at 0, 120 and 240 degrees (best fit, 3 degrees)
OX, OZ = -168.721, 148.155
YAW = math.radians(-44.7)
COS, SIN = math.cos(YAW), math.sin(YAW)
# Game height of the ground at the tower. build_site.py `levels` sets it from the laser scan (the platform of the
# fence); this value is for a check build without the other houses only.
DY = 0.17

CELL_Y = [0.05, 8.0, 15.6, 22.0]        # level boundaries of the cells: G0 | L1 | L2 | L3 | L4
LEVELS = ['G0', 'L1', 'L2', 'L3', 'L4']
PYLONS = [0.0, 120.0, 240.0]            # degrees in the frame; pylon 0 has the ladder
R_IN, R_OUT, R_UP = 3.3, 7.0, 5.2       # the lower pylon from R_IN, the upper part from R_UP, both to R_OUT
HALF, CHAMFER, CHAMFER_IN = 1.2, 0.3, 0.4
FOOT = -0.6                             # the pylons go this deep into the ground
STEP = 15.6                             # top of the wide lower parts: the steps under the lowest tanks
PYLON_TOP = 30.25                       # the flat top of a pylon, under its hood
RING = 3.6                              # height of the precast elements of the pylons (owner's photo: joints each ~3.6 m)
# The hood on each pylon (owner's photos): a hipped concrete roof on a fascia, out over the inner face of the pylon
# above its column of tanks. (r0, r1, half width, top of the fascia, ridge; laser scan: the concrete ends at 31.0).
HOOD = (3.6, R_OUT + 0.15, HALF + 0.15, 30.37, 31.0)
DECK, DECK_T = 28.2, 0.3                # the platform between the pylons, over the tanks
SHAFT = (5.4, -0.9, 6.8, 0.9)           # pylon 0: the shaft of the ladder (r0, t0, r1, t1)
SHAFT_DOOR = (5.72, 6.58, 2.05)         # its door in the -t face: r0, r1, height
SHAFT_FLOOR = 0.05
CABLE_LADDER = (6.12, 6.42)             # r of the 2 rails of the cable ladder on the -t face, over the door
DOORWAY = (0.45, 2.0)                   # the opening to the platform in the inner wall: half width, height
# The tanks: 9 (VZD: 225 m3; the owner's photo gives larger tanks, about 40 m3 each). One column of 3 tanks on the
# inner side of each pylon (owner's photo from a gap: 2 columns side by side, the third behind them), under its hood.
# A tank (owner's sketch): a flat top, a convex cone down to a cylindrical belt, a convex cone down to a flat bottom;
# both flat ends are END x the diameter. The tanks of a column stand on each other, flat end on flat end, without
# fixings. The bottom of the lowest tank is at the step of its pylon and rests on its edge, with a short hub under it
# (owner's photo).
TANK_D, TANK_R = 2.65, 2.1
TANK_H = 4.05
TOP_C, BELT, BOT_C, END = 0.33, 0.40, 0.27, 0.40     # parts of TANK_H; END = radius of a flat end / TANK_R
BULGE = 0.12                                         # the cones are convex by this much (metres)
HUB = (0.5, 0.35)                                    # radius and height of the hub under the lowest tank
TANK_ANG = [0.0, 120.0, 240.0]
# The mast (laser scan): a lattice on the platform, a pole with the antennas, the red obstruction light on top.
MAST = (-0.66, -0.73)
LATTICE_TOP, POLE_TOP, ROD_TOP = 36.2, 39.65, 40.7
BEACON_H = 39.72
# The booth (OpenStreetMap way 1264879648), corners in the frame: a -> b the long side to the pylon, a -> d the end.
BOOTH = [(5.40, -3.43), (8.56, -2.05), (9.52, -4.27), (6.36, -5.64)]
BOOTH_FLOOR, BOOTH_WALL, BOOTH_T = 0.45, 2.95, 0.06
# The fence, a rectangle of the game frame: 2.5 m and more from the tower and the booth, clear of the building
# 'Ūdenstornis 2' (OpenStreetMap way 1264879649). The gate in the side x = FENCE[2] meets the track.
FENCE = (-178.0, 139.0, -155.5, 160.5)
GATE = (155.0, 159.0)
FENCE_H = 2.0
# The ground of the game round the tower, a 2 m grid for terrain.js (k16_meta.json `wt.ground`): the tower is outside
# the crater map of `ground`. Game rectangle x0, z0, x1, z1. The ground mesh has 2 m between its vertices here
# (build_site.py NEAR).
GROUND_GRID = (-200.0, 110.0, -130.0, 180.0)

# name: (texture key or hex colour, uv tile (m) or None, roughness, metallic, normal key, alpha), as MATDEF in
# build_k16.py. Alpha 'clip': the alpha of the colour map, cut at 0.5 (a wire mesh).
MATDEF = {
    'wt_concrete': ('wt_concrete', (2.4, 2.4), 0.9, 0, 'wt_concrete_n', None),
    'wt_tank': ('wt_tank', (2.0, 2.0), 0.6, 0.05, 'wt_tank_n', None),
    'wt_tank_low': ('wt_tank_low', (2.0, 2.0), 0.65, 0.05, 'wt_tank_n', None),
    'wt_rust': ('wt_rust', (1.0, 1.0), 0.8, 0.4, 'wt_rust_n', None),
    'wt_booth': ('wt_booth', (2.5, 2.5), 0.6, 0.1, 'wt_booth_n', None),
    'wt_roof': ('wt_roof', (1.2, 1.2), 0.45, 0.7, 'wt_roof_n', None),
    'wt_door': ('wt_door', (1.0, 1.0), 0.6, 0.3, 'wt_booth_n', None),
    'wt_mesh': ('wt_mesh', (0.5, 0.5), 0.6, 0.6, None, 'clip'),
    'wt_red': ('#a3322b', None, 0.55, 0.2, None, None),
    'wt_white': ('#e3e2da', None, 0.55, 0.2, None, None),
    'wt_radome': ('#e6e6df', None, 0.5, 0, None, None),
    'wt_rru': ('#8c9194', None, 0.45, 0.6, None, None),
    'wt_dish': ('#d9d8cf', None, 0.5, 0.1, None, None),
    'wt_cable': ('#1c1c1c', None, 0.6, 0, None, None),
    'wt_louvre': ('#5d6262', None, 0.55, 0.5, None, None),
    'wt_rack': ('#3a3f44', None, 0.5, 0.5, None, None),
    'wt_beacon': ('#c41a12', None, 0.25, 0, None, None),
}


def textures(k, T):
    """The textures of the tower. Photo textures of Poly Haven (CC0, tools/fetch_assets.py), tinted to the colours of
    the package (Randene_supports.svg) and of the owner's photos; the panel joints, the streaks, the rust and the
    chain-link mesh are procedural."""
    np = k.np
    rng = np.random.default_rng(1987)

    def photo(pid):
        _, px = k.load_pixels(os.path.join(k.PH, 'textures', f'{pid}_diff_1k.jpg'))
        _, pn = k.load_pixels(os.path.join(k.PH, 'textures', f'{pid}_nor_gl_1k.jpg'))
        return px[..., :3].copy(), pn[..., :3].copy()

    def tint(px, colour):
        return px * (k.rgb(colour) / px.reshape(-1, 3).mean(0))[None, None, :]

    def grey(px):
        return px.mean(2, keepdims=True).repeat(3, 2)

    # Concrete of the pylons: 2.4 m wide, RING high; the joint of the precast elements at v = 0 (row 0: the image is
    # upside down); vertical streaks of water and rust that run down over the whole tile, dirt under the joint.
    px, pn = photo('concrete_wall_008')
    S = px.shape[0]
    c = tint(px, '#c2bfb2')
    v = np.arange(S)[:, None] / S * RING                     # metres up in the tile
    d = np.minimum(v, RING - v)
    joint = np.broadcast_to(np.clip(1 - d / 0.02, 0, 1), (S, S))
    dz = (RING - v) % RING                                   # below the joint (metres)
    under = np.broadcast_to(np.exp(-dz / 0.35) * (dz < 1.4), (S, S))
    streak = np.zeros((S, S))
    rust = np.zeros((S, S))
    xs = np.arange(S)[None, :]
    for _ in range(46):
        x0, w = rng.random() * S, 3 + rng.random() ** 2 * 26
        dx = np.minimum(np.abs(xs - x0), S - np.abs(xs - x0))
        col = np.clip(1 - dx / w, 0, 1) ** 1.5 * (0.35 + 0.65 * rng.random())
        top, length = rng.random() * RING, 0.4 + rng.random() * 2.6
        down = (top - v) % RING
        fade = np.clip(1 - down / length, 0, 1) * (down < length)
        if rng.random() < 0.3:
            rust = np.maximum(rust, col * fade)
        else:
            streak = np.maximum(streak, col * fade)
    noise = k.fbm(S, S, 3, 5, aniso=(1, 14), seed='wt_concrete:0')
    c *= (1 - 0.22 * streak[..., None] - 0.12 * (noise[..., None] - 0.5) - 0.18 * under[..., None] * noise[..., None])
    c = c * (1 - 0.55 * rust[..., None]) + k.rgb('#7a4a2a')[None, None, :] * 0.55 * rust[..., None]
    c *= 1 - 0.45 * joint[..., None]
    T['wt_concrete'] = k.save_image('wt_concrete', np.clip(c, 0, 1), jpeg=1024)
    n = pn * 2 - 1
    groove = k.height_to_normal(-joint, 6.0) * 2 - 1
    n = n + groove * np.array([1, 1, 0])[None, None, :]
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    T['wt_concrete_n'] = k.save_image('wt_concrete_normal', n * 0.5 + 0.5, True, size=1024)

    # Painted steel with rust: the light caps and belts of the tanks, the olive bowls under them (package,
    # Randene_supports.svg: #5B5748 .. #626452), the booth (photo: #A4A8A8 in the shade), the steel doors.
    px, pn = photo('rusty_metal_02')
    # the orange rust of the photo covers half of it: only its strongest spots stay, and streaks that run down
    rustmask = np.clip((px[..., 0] - px[..., 2]) * 4.0 - 0.55, 0, 1) ** 1.5
    paint = grey(px)
    paint = 0.75 * paint.mean() + 0.25 * paint             # flatter paint

    def painted(name, colour, keep, streaks=0.0, stain=None):
        """Paint of `colour` with the rust spots of the photo (`keep` of them) and streaks that run down; `stain`:
        the streaks are dirt of this colour, not rust. name: the texture (the seeds of its noise)."""
        base = tint(paint, colour)
        m = rustmask * keep
        if streaks:
            run = k.fbm(S, S, 6, 4, aniso=(1, 16), seed=f'{name}:0')
            run = np.clip((run - 0.62) * 4.0, 0, 1) * streaks
            if stain:
                base = base * (1 - run[..., None]) + k.rgb(stain)[None, None, :] * run[..., None]
            else:
                m = np.maximum(m, run * keep)
        m = m[..., None]
        return np.clip(base * (1 - m) + tint(px, '#7b4b2c') * m, 0, 1)

    # The tanks (owner's request and photo): red paint, faded by the sun in patches, with rust spots and rust that
    # runs down from them; the lower cones darker and more rusty.
    def red_paint(name, colour, faded, rusty, runs):
        base = tint(paint, colour)
        fade = np.clip((k.fbm(S, S, 3, 5, seed=f'{name}:0') - 0.45) * 2.5, 0, 1)[..., None]
        base = base * (1 - fade * 0.55) + k.rgb(faded)[None, None, :] * fade * 0.55
        chalk = k.fbm(S, S, 24, 4, seed=f'{name}:1')[..., None]
        base *= 0.92 + 0.16 * chalk
        spots = np.clip(rustmask * rusty + np.clip((k.fbm(S, S, 10, 5, seed=f'{name}:2') - 0.68) * 5.0, 0, 1) * rusty, 0, 1)
        run = np.clip((k.fbm(S, S, 7, 4, aniso=(1, 18), seed=f'{name}:3') - 0.55) * 3.0, 0, 1) * runs
        base = base * (1 - run[..., None] * 0.6) + k.rgb('#5e2c1c')[None, None, :] * run[..., None] * 0.6
        m = spots[..., None]
        return np.clip(base * (1 - m) + tint(px, '#6f3a20') * m, 0, 1)

    T['wt_tank'] = k.save_image('wt_tank', red_paint('wt_tank', '#a85646', '#c58a7a', 0.45, 0.45), jpeg=1024)
    T['wt_tank_low'] = k.save_image('wt_tank_low', red_paint('wt_tank_low', '#8c4436', '#a8705f', 0.7, 0.8), jpeg=1024)
    T['wt_tank_n'] = k.save_image('wt_tank_normal', pn, True, size=1024)
    # the booth: 2.5 x 2.5 m, v = 0 at the floor of the booth, v = 1 at the top of the walls: grime runs down from the
    # roof edge
    booth = painted('wt_booth', '#c2c6c4', 0.12, 0.15)
    g = np.linspace(0, 1, S)[:, None]
    grime = np.clip((g - 0.72) / 0.28, 0, 1) ** 1.5 * (0.5 + 0.5 * k.fbm(S, S, 6, 4, aniso=(1, 10), seed='wt_booth:1'))
    booth *= (1 - 0.35 * grime[..., None])
    T['wt_booth'] = k.save_image('wt_booth', np.clip(booth, 0, 1), jpeg=1024)
    T['wt_booth_n'] = k.save_image('wt_booth_normal', pn, True, size=1024)
    T['wt_door'] = k.save_image('wt_door', painted('wt_door', '#7a8378', 0.5, 0.4), jpeg=512)

    # rusty steel: posts, the gate, beams, pipes, the ladder
    px, pn = photo('rust_coarse_01')
    T['wt_rust'] = k.save_image('wt_rust', np.clip(tint(px, '#5b4130'), 0, 1), jpeg=1024)
    T['wt_rust_n'] = k.save_image('wt_rust_normal', pn, True, size=1024)
    # galvanized arched roof of the booth (photo: #A4A69B in the shade)
    px, pn = photo('worn_corrugated_iron')
    T['wt_roof'] = k.save_image('wt_roof', np.clip(tint(px, '#b3b5ac'), 0, 1), jpeg=1024)
    T['wt_roof_n'] = k.save_image('wt_roof_normal', pn, True, size=1024)

    # Chain-link mesh (rabitz) 50 mm, wire 3 mm, galvanized with rust: 0.5 x 0.5 m, 1024 px. Alpha = wire.
    S = 1024
    yy, xx = np.mgrid[0:S, 0:S] / S * 0.5
    cell, half = 0.05, 0.002                  # the diagonals of a diamond: 50 mm; the wire: 4 mm (with its coat of rust)
    a = ((xx + yy) / cell) % 1.0
    b = ((xx - yy) / cell) % 1.0
    da = np.abs(a - 0.5) * cell / math.sqrt(2)     # metres from the axis of the wire
    db = np.abs(b - 0.5) * cell / math.sqrt(2)
    wire = np.maximum(np.clip(1 - da / half, 0, 1), np.clip(1 - db / half, 0, 1))
    shade = 0.7 + 0.3 * np.clip(1 - da / half, 0, 1)
    rustn = np.clip((k.fbm(S, S, 6, 4, seed='wt_mesh:0') - 0.45) * 3.0, 0, 1)
    col = k.rgb('#8a8d88')[None, None, :] * (1 - rustn[..., None]) + k.rgb('#6e4428')[None, None, :] * rustn[..., None]
    rgba = np.dstack([np.clip(col * shade[..., None], 0, 1), (wire > 0.25).astype(float)])
    T['wt_mesh'] = save_rgba(k, 'wt_mesh', rgba)


def save_rgba(k, name, arr):
    """A PNG with an alpha channel in blender/tex (save_image of build_k16.py writes RGB only)."""
    import bpy
    h, w = arr.shape[:2]
    path = os.path.join(k.TEX_OUT, name + '.png')
    tmp = bpy.data.images.new('_tmp_' + name, w, h, alpha=True)
    tmp.pixels.foreach_set(k.np.clip(arr, 0, 1).astype(k.np.float32).ravel())
    tmp.filepath_raw = path
    tmp.file_format = 'PNG'
    tmp.save()
    bpy.data.images.remove(tmp)
    old = bpy.data.images.get(name + '.png')
    if old:
        bpy.data.images.remove(old)
    return bpy.data.images.load(path)


# ----------------------------------------------------------------------------- coordinates

def to_game(lx, lz):
    """Frame (x, z) -> game (x, z)."""
    return (OX + lx * COS + lz * SIN, OZ - lx * SIN + lz * COS)


def to_frame(x, z):
    dx, dz = x - OX, z - OZ
    return (dx * COS - dz * SIN, dx * SIN + dz * COS)


def P(lx, lz, h):
    """Frame point (x, z, height above the ground of the tower) -> Blender world."""
    x, z = to_game(lx, lz)
    return (x, -z, h + DY)


def Pg(x, z, h):
    """Game point (x, z, height above the ground of the tower) -> Blender world."""
    return (x, -z, h + DY)


def Vn(lx, lz, h=0.0):
    """Frame direction -> Blender direction."""
    return (lx * COS + lz * SIN, -(-lx * SIN + lz * COS), h)


def rt(th, r, t):
    """Point of a pylon at the angle th (degrees): along its axis r, across it t -> frame (x, z)."""
    c, s = math.cos(math.radians(th)), math.sin(math.radians(th))
    return (r * c - t * s, r * s + t * c)


def splits(h0, h1):
    return [h0] + [c for c in CELL_Y if h0 + 1e-6 < c < h1 - 1e-6] + [h1]


# ----------------------------------------------------------------------------- geometry tools

class Builder:
    def __init__(self, k):
        self.k = k
        self.np = k.np
        self.geo = defaultdict(k.Geo)       # (kind, block) -> Geo; block 'T1', 'T2' or 'site'

    def g(self, kind='solid', block='T1'):
        return self.geo[(kind, block)]

    def wall(self, g, p, q, h0, h1, mat, out, holes=(), s0=0.0, tile=2.4, top=None, vtile=None):
        """The vertical face of the frame segment p -> q from h0 to h1, split at the cell levels, without the
        rectangles `holes` (u0, u1, z0, z1; u from p). `out` = a frame direction out of the face. `top` = (hp, hq):
        a slanted top edge for the last band (no holes there). UV: u = (s0 + u) / tile, v = h / vtile (= tile)."""
        L = math.hypot(q[0] - p[0], q[1] - p[1])
        if L < 1e-4:
            return
        ux, uz = (q[0] - p[0]) / L, (q[1] - p[1]) / L
        nh = Vn(*out)
        pt = lambda u, h: P(p[0] + ux * u, p[1] + uz * u, h)
        vt = vtile or tile
        uv = lambda u, h: ((s0 + u) / tile, h / vt)
        hs = splits(h0, h1)
        for i, (za, zb) in enumerate(zip(hs, hs[1:])):
            if top and i == len(hs) - 2:
                hp, hq = top
                pts = [pt(0, za), pt(L, za), pt(L, hq), pt(0, hp)]
                g.poly(pts, mat, nh, [uv(0, za), uv(L, za), uv(L, hq), uv(0, hp)])
                continue
            cut = [hl for hl in holes if hl[2] < zb and hl[3] > za]
            us = sorted({0.0, L, *[min(L, max(0.0, v)) for hl in cut for v in hl[:2]]})
            for ua, ub in zip(us, us[1:]):
                if ub - ua < 1e-4:
                    continue
                um = (ua + ub) / 2
                gaps = sorted((max(za, hl[2]), min(zb, hl[3])) for hl in cut if hl[0] < um < hl[1])
                z = za
                for g0, g1 in gaps + [(zb, zb)]:
                    if g0 - z > 1e-4:
                        g.poly([pt(ua, z), pt(ub, z), pt(ub, g0), pt(ua, g0)], mat, nh, [uv(ua, z), uv(ub, z), uv(ub, g0), uv(ua, g0)])
                    z = max(z, g1)

    def flat(self, g, pts, h, mat, up=True, tile=None):
        """A horizontal polygon of frame points at the height h."""
        vs = [P(x, z, h) for x, z in pts]
        uv = None
        if tile:
            uv = [((v[0] - OX) / tile, (v[1] + OZ) / tile) for v in vs]
        g.poly(vs, mat, (0, 0, 1 if up else -1), uv)

    def tube(self, g, a, b, r, mat, n=8, caps=False):
        """A cylinder of radius r between the Blender points a and b."""
        np = self.np
        a, b = np.array(a, float), np.array(b, float)
        d = b - a
        L = np.linalg.norm(d)
        if L < 1e-5:
            return
        d /= L
        e = np.cross(d, (0, 0, 1) if abs(d[2]) < 0.9 else (1, 0, 0))
        e /= np.linalg.norm(e)
        f = np.cross(d, e)
        ring = [e * math.cos(2 * math.pi * i / n) + f * math.sin(2 * math.pi * i / n) for i in range(n)]
        circ = 2 * math.pi * r
        for i in range(n):
            o0, o1 = ring[i], ring[(i + 1) % n]
            pts = [tuple(a + o0 * r), tuple(a + o1 * r), tuple(b + o1 * r), tuple(b + o0 * r)]
            g.poly(pts, mat, tuple(o0 + o1), [(i / n * circ, 0), ((i + 1) / n * circ, 0), ((i + 1) / n * circ, L), (i / n * circ, L)])
        if caps:
            g.poly([tuple(b + o * r) for o in ring], mat, tuple(d))
            g.poly([tuple(a + o * r) for o in ring], mat, tuple(-d))

    def vtube(self, g, x, z, h0, h1, r, mat, n=8, caps=True):
        """A vertical cylinder at the frame point (x, z), split at the cell levels."""
        hs = splits(h0, h1)
        for i, (za, zb) in enumerate(zip(hs, hs[1:])):
            self.tube(g, P(x, z, za), P(x, z, zb), r, mat, n, caps=caps and i == len(hs) - 2)

    def block(self, g, corners, mat):
        """A convex block from 8 frame corners (x, z, h) in the order of build_k16 `hexa`."""
        self.k.hexa(g, [P(*c) for c in corners], mat)

    def obox(self, g, c, ax, half, h0, h1, mat):
        """A box on the frame point c, turned to the unit frame direction ax: half sizes (along ax, across)."""
        bx, bz = -ax[1], ax[0]
        cs = []
        for h in (h0, h1):
            for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                cs.append((c[0] + ax[0] * half[0] * su + bx * half[1] * sv, c[1] + ax[1] * half[0] * su + bz * half[1] * sv, h))
        self.block(g, cs, mat)


# ----------------------------------------------------------------------------- the tower

LOWER = [(R_IN, -HALF + CHAMFER_IN), (R_IN + CHAMFER_IN, -HALF), (R_OUT - CHAMFER, -HALF), (R_OUT, -HALF + CHAMFER),
         (R_OUT, HALF - CHAMFER), (R_OUT - CHAMFER, HALF), (R_IN + CHAMFER_IN, HALF), (R_IN, HALF - CHAMFER_IN)]
UPPER = [(R_UP, -HALF), (R_OUT - CHAMFER, -HALF), (R_OUT, -HALF + CHAMFER), (R_OUT, HALF - CHAMFER),
         (R_OUT - CHAMFER, HALF), (R_UP, HALF)]


def build_pylon(b, i):
    th = PYLONS[i]
    g = b.g('solid')
    mat = 'wt_concrete'
    uoff = 0.83 * i                            # the streaks of each pylon at another place of the texture
    door = i == 0

    def ring(outline, h0, h1, holes):
        pts = [rt(th, r, t) for r, t in outline]
        cx = sum(p[0] for p in pts) / len(pts)
        cz = sum(p[1] for p in pts) / len(pts)
        s = 0.0
        for j in range(len(outline) - (0 if outline is LOWER else 1)):
            p, q = pts[j], pts[(j + 1) % len(pts)]
            out = ((p[0] + q[0]) / 2 - cx, (p[1] + q[1]) / 2 - cz)
            b.wall(g, p, q, h0, h1, mat, out, holes.get(j, ()), s0=s + uoff * 2.4, vtile=RING)
            s += math.hypot(q[0] - p[0], q[1] - p[1])
        return pts

    # The lower part: the whole outline to STEP. Pylon 0: the door of the shaft in the face -t (edge 1 -> 2).
    holes = {1: [(SHAFT_DOOR[0] - (R_IN + CHAMFER_IN), SHAFT_DOOR[1] - (R_IN + CHAMFER_IN), 0.0, SHAFT_DOOR[2])]} if door else {}
    ring(LOWER, FOOT, STEP, holes)
    # The upper part: the outer part up to the hood. Its inner face (the last edge R_UP, HALF -> R_UP, -HALF)
    # stands on the step; pylon 0 has the doorway to the platform there. The hood closes the top.
    ring(UPPER, STEP, PYLON_TOP, {})
    inner_holes = [(HALF - DOORWAY[0], HALF + DOORWAY[0], DECK, DECK + DOORWAY[1])] if door else []
    p, q = rt(th, R_UP, HALF), rt(th, R_UP, -HALF)
    b.wall(g, p, q, STEP, PYLON_TOP, mat, rt(th, -1, 0), inner_holes, s0=uoff * 2.4, vtile=RING)
    build_hood(b, th)
    # the step: the top of the lower part inside the upper part
    step = [(R_IN, -HALF + CHAMFER_IN), (R_IN + CHAMFER_IN, -HALF), (R_UP, -HALF), (R_UP, HALF), (R_IN + CHAMFER_IN, HALF), (R_IN, HALF - CHAMFER_IN)]
    b.flat(g, [rt(th, r, t) for r, t in step], STEP, 'concrete', tile=2.5)
    # the apron round the foot: 0.6 m of concrete on the ground
    ap = [(R_IN - 0.6, -HALF), (R_IN, -HALF - 0.6), (R_OUT, -HALF - 0.6), (R_OUT + 0.6, -HALF), (R_OUT + 0.6, HALF), (R_OUT, HALF + 0.6), (R_IN, HALF + 0.6), (R_IN - 0.6, HALF)]
    pa = [rt(th, r, t) for r, t in ap]
    b.flat(g, pa, 0.03, 'curb', tile=2.5)
    cx, cz = rt(th, (R_IN + R_OUT) / 2, 0)
    for j in range(len(pa)):
        p, q = pa[j], pa[(j + 1) % len(pa)]
        b.wall(g, p, q, -0.1, 0.03, 'curb', ((p[0] + q[0]) / 2 - cx, (p[1] + q[1]) / 2 - cz), tile=2.5)
    if door:
        build_shaft(b)


def build_hood(b, th):
    """The hipped concrete hood on the pylon at the angle th: a fascia from PYLON_TOP to the eaves, a soffit under
    it, 4 roof faces up to a short ridge along the axis of the pylon (45 degrees in plan)."""
    g = b.g('solid')
    r0, r1, w, eave, ridge = HOOD
    corners = [(r0, -w), (r1, -w), (r1, w), (r0, w)]
    pts = [rt(th, r, t) for r, t in corners]
    c = rt(th, (r0 + r1) / 2, 0)
    s = 0.0
    for j in range(4):
        p, q = pts[j], pts[(j + 1) % 4]
        b.wall(g, p, q, PYLON_TOP, eave, 'wt_concrete', ((p[0] + q[0]) / 2 - c[0], (p[1] + q[1]) / 2 - c[1]), s0=s, vtile=RING)
        s += math.hypot(q[0] - p[0], q[1] - p[1])
    b.flat(g, pts, PYLON_TOP, 'wt_concrete', up=False, tile=2.4)
    ra, rb = rt(th, r0 + w, 0), rt(th, r1 - w, 0)
    E = [P(x, z, eave) for x, z in pts]
    A, B = P(ra[0], ra[1], ridge), P(rb[0], rb[1], ridge)
    rise = ridge - eave

    def face(vs, out):
        # the slope: normal = out (a frame direction) tilted up by the pitch
        n = Vn(out[0] * rise, out[1] * rise, w)
        uv = [((v[0] - OX) / 2.4, (v[2] - DY) / 2.4 + (v[1] + OZ) / 2.4) for v in vs]
        g.poly(vs, 'wt_concrete', n, uv)

    ax = rt(th, 1, 0)
    side = rt(th, 0, 1)
    face([E[0], E[1], B, A], (-side[0], -side[1]))           # the long side -t
    face([E[1], E[2], B], ax)                                # the outer end
    face([E[2], E[3], A, B], side)                           # the long side +t
    face([E[3], E[0], A], (-ax[0], -ax[1]))                  # the inner end, over the tanks


def build_shaft(b):
    """The shaft of pylon 0 (on the +x axis of the frame: r = x, t = z): its inner faces, the door and the doorway
    reveals, the vertical ladder with a cage (AGENTS.md 2g)."""
    g = b.g('solid')
    d = b.g('deco')
    r0, t0, r1, t1 = SHAFT
    top = DECK + DOORWAY[1]
    ceil = PYLON_TOP - 0.05
    mat = 'concrete'
    # inner faces (normals into the shaft); the floor 2 cm over the apron round the foot
    b.wall(g, (r0, t1), (r0, t0), 0.0, ceil, mat, (1, 0), [(t1 - DOORWAY[0], t1 + DOORWAY[0], DECK, top)], tile=2.5)
    b.wall(g, (r1, t0), (r1, t1), 0.0, ceil, mat, (-1, 0), tile=2.5)
    b.wall(g, (r0, t0), (r1, t0), 0.0, ceil, mat, (0, 1), [(SHAFT_DOOR[0] - r0, SHAFT_DOOR[1] - r0, 0.0, SHAFT_DOOR[2])], tile=2.5)
    b.wall(g, (r1, t1), (r0, t1), 0.0, ceil, mat, (0, -1), tile=2.5)
    b.flat(g, [(r0, t0), (r1, t0), (r1, t1), (r0, t1)], SHAFT_FLOOR, 'concrete', tile=2.5)
    b.flat(g, [(r0, t0), (r1, t0), (r1, t1), (r0, t1)], ceil, 'concrete', up=False, tile=2.5)
    # the door reveals through the side wall (-t), and the doorway reveals through the inner wall
    a0, a1, ah = SHAFT_DOOR
    b.wall(g, (a0, -HALF), (a0, t0), 0.0, ah, mat, (1, 0))
    b.wall(g, (a1, t0), (a1, -HALF), 0.0, ah, mat, (-1, 0))
    g.poly([P(a0, -HALF, ah), P(a1, -HALF, ah), P(a1, t0, ah), P(a0, t0, ah)], mat, (0, 0, -1))
    w = DOORWAY[0]
    b.wall(g, (R_UP, -w), (r0, -w), DECK, top, mat, (0, 1))
    b.wall(g, (r0, w), (R_UP, w), DECK, top, mat, (0, -1))
    g.poly([P(R_UP, -w, top), P(r0, -w, top), P(r0, w, top), P(R_UP, w, top)], mat, (0, 0, -1))
    g.poly([P(R_UP, -w, DECK), P(r0, -w, DECK), P(r0, w, DECK), P(R_UP, w, DECK)], 'concrete', (0, 0, 1))
    # The ladder on the inner wall (r0): rails 0.5 m apart, rungs each 0.3 m, from the floor to the platform. Over
    # 2.4 m a cage of hoops (radius 0.36 m round the climber) and 5 straps.
    x = r0 + 0.16
    for t in (-0.25, 0.25):
        b.vtube(d, x, t, SHAFT_FLOOR, DECK + 0.05, 0.025, 'wt_rust', 6)
        for h in (0.6, 6.0, 12.0, 18.0, 24.0, DECK - 0.3):         # brackets into the wall
            b.tube(d, P(r0, t, h), P(x, t, h), 0.012, 'wt_rust', 4)
    h = 0.3
    while h < DECK - 0.05:
        b.tube(d, P(x, -0.25, h), P(x, 0.25, h), 0.013, 'wt_rust', 6)
        h += 0.3
    cage_c = (x + 0.36, 0.0)
    hoops = [(cage_c[0] + 0.36 * math.cos(math.radians(a)), 0.36 * math.sin(math.radians(a))) for a in range(-135, 136, 45)]
    hoops = [(x, -0.25)] + hoops + [(x, 0.25)]
    h = 2.4
    while h < DECK - 0.3:
        for p, q in zip(hoops, hoops[1:]):
            b.tube(d, P(p[0], p[1], h), P(q[0], q[1], h), 0.012, 'wt_rust', 4)
        h += 0.9
    for p in hoops[2:-2]:
        b.vtube(d, p[0], p[1], 2.4, DECK - 0.4, 0.01, 'wt_rust', 4, caps=False)
    # grab handles beside the doorway at the top
    for t in (-w - 0.12, w + 0.12):
        b.vtube(d, r0 + 0.08, t, DECK + 0.1, DECK + 1.2, 0.018, 'wt_rust', 6)
    # a bulkhead lamp box on the far wall (no light: decoration)
    b.obox(d, (r1 - 0.05, 0.0), (1, 0), (0.05, 0.12), 2.4, 2.6, 'wt_rru')
    # the cable ladder down the -t face outside, from the top of the pylon to the ice bridge (over the door)
    for r in CABLE_LADDER:
        b.vtube(d, r, -HALF - 0.06, 2.45, PYLON_TOP - 0.1, 0.02, 'galvanized', 4, caps=False)
    h = 2.6
    while h < PYLON_TOP - 0.1:
        b.tube(d, P(CABLE_LADDER[0], -HALF - 0.06, h), P(CABLE_LADDER[1], -HALF - 0.06, h), 0.01, 'galvanized', 4)
        h += 0.4
    for f in (0.3, 0.5, 0.7):
        r = CABLE_LADDER[0] + (CABLE_LADDER[1] - CABLE_LADDER[0]) * f
        b.vtube(d, r, -HALF - 0.1, 2.45, PYLON_TOP - 0.1, 0.012, 'wt_cable', 5, caps=False)


def tank_profile():
    """(r, z) of a tank from the middle of its bottom up, and the material of the band above each point: the flat
    bottom, the lower cone (convex), the belt, the upper cone (convex), the flat top (owner's sketch)."""
    R, re = TANK_R, TANK_R * END
    z1, z2 = BOT_C * TANK_H, (BOT_C + BELT) * TANK_H

    def cone(p, q, mat, n=6):
        # p -> q along a straight cone, pushed out by BULGE * sin(pi s) at a right angle to it
        (ra, za), (rb, zb) = p, q
        L = math.hypot(rb - ra, zb - za)
        nr, nz = (zb - za) / L, -(rb - ra) / L
        if nr < 0:
            nr, nz = -nr, -nz
        return [(ra + (rb - ra) * s + nr * BULGE * math.sin(math.pi * s), za + (zb - za) * s + nz * BULGE * math.sin(math.pi * s), mat)
                for s in (i / n for i in range(n))]

    out = [(0.0, 0.0, 'wt_tank_low')]
    out += cone((re, 0.0), (R, z1), 'wt_tank_low')
    out += [(R, z1, 'wt_tank'), (R + 0.02, z1 + 0.03, 'wt_tank'), (R, z1 + 0.06, 'wt_tank'), (R, z2 - 0.06, 'wt_tank'),
            (R + 0.02, z2 - 0.03, 'wt_tank')]
    out += cone((R, z2), (re, TANK_H), 'wt_tank')
    out += [(re, TANK_H, 'wt_tank'), (0.0, TANK_H, 'wt_tank')]
    return out


def build_tank(b, cx, cz, hb):
    g = b.g('solid')
    prof = tank_profile()
    n = 32
    arc = [0.0]
    for (ra, za, _), (rb, zb, _) in zip(prof, prof[1:]):
        arc.append(arc[-1] + math.hypot(rb - ra, zb - za))
    mid = hb + TANK_H * 0.45
    for shell, off, mat_in in ((1, 0.0, None), (-1, -0.012, 'wt_rust')):
        for j in range(len(prof) - 1):
            (ra, za, ma), (rb, zb, _) = prof[j], prof[j + 1]
            ra, rb = max(0.0, ra + off), max(0.0, rb + off)
            za, zb = za - off * (1 if j == 0 else 0), zb
            mat = mat_in or ma
            for i in range(n):
                a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
                pts, uv = [], []
                for (r, z, s), a in (((ra, za, arc[j]), a0), ((ra, za, arc[j]), a1), ((rb, zb, arc[j + 1]), a1), ((rb, zb, arc[j + 1]), a0)):
                    pts.append(P(cx + r * math.cos(a), cz + r * math.sin(a), hb + z))
                    uv.append((a * TANK_R / 2.0, s / 2.0))
                if ra < 1e-6:
                    pts, uv = pts[1:], uv[1:]
                elif rb < 1e-6:
                    pts, uv = pts[:3], uv[:3]
                am = (a0 + a1) / 2
                rm, zm = (ra + rb) / 2, (za + zb) / 2
                nh = Vn(math.cos(am) * rm, math.sin(am) * rm, (hb + zm) - mid)
                if shell < 0:
                    nh = tuple(-v for v in nh)
                g.poly(pts, mat, nh, uv)


def tank_bottoms():
    """[(angle, frame x, frame z, height of the bottom, tier)] of the 9 tanks: 3 on each other from the step."""
    out = []
    for ang in TANK_ANG:
        cx, cz = TANK_D * math.cos(math.radians(ang)), TANK_D * math.sin(math.radians(ang))
        for tier in range(3):
            out.append((ang, cx, cz, STEP + tier * TANK_H, tier))
    return out


def build_tanks(b):
    g = b.g('solid')
    for ang, cx, cz, hb, tier in tank_bottoms():
        build_tank(b, cx, cz, hb)
        if tier == 0:
            # the hub under the bottom of the lowest tank, beside the step of the pylon
            b.vtube(g, cx, cz, hb - HUB[1], hb, HUB[0], 'wt_tank_low', 16)


def deck_outline():
    out = []
    for th in PYLONS:
        out += [rt(th, R_UP, -HALF), rt(th, R_UP, HALF)]
    return out


def build_deck(b):
    g = b.g('solid')
    pts = deck_outline()
    b.flat(g, pts, DECK, 'concrete', tile=2.5)
    b.flat(g, pts, DECK - DECK_T, 'concrete', up=False, tile=2.5)
    cx = cz = 0.0
    for j in range(1, len(pts), 2):                  # the long sides, between two pylons
        p, q = pts[j], pts[(j + 1) % len(pts)]
        b.wall(g, p, q, DECK - DECK_T, DECK, 'concrete', ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), tile=2.5)
        # the railing 0.1 m inside the edge: posts each 1.5 m or less, rails at 0.5 and 1.1 m, a toe board
        L = math.hypot(q[0] - p[0], q[1] - p[1])
        ux, uz = (q[0] - p[0]) / L, (q[1] - p[1]) / L
        nx, nz = -(p[0] + q[0]) / 2, -(p[1] + q[1]) / 2
        nl = math.hypot(nx, nz)
        nx, nz = nx / nl * 0.1, nz / nl * 0.1
        a, c = (p[0] + nx + ux * 0.05, p[1] + nz + uz * 0.05), (q[0] + nx - ux * 0.05, q[1] + nz - uz * 0.05)
        count = max(2, math.ceil((L - 0.1) / 1.5) + 1)
        for i in range(count):
            f = i / (count - 1)
            b.vtube(g, a[0] + (c[0] - a[0]) * f, a[1] + (c[1] - a[1]) * f, DECK, DECK + 1.1, 0.024, 'galvanized', 6)
        for h in (DECK + 0.5, DECK + 1.1):
            b.tube(g, P(a[0], a[1], h), P(c[0], c[1], h), 0.022, 'galvanized', 6)
        b.k.beam(g, P(a[0], a[1], DECK + 0.075), P(c[0], c[1], DECK + 0.075), 0.02, 0.15, 'galvanized')


def build_mast(b):
    """The mast of the operator on the platform (the owner's photo): a triangular lattice in red and white bands,
    a pole with 3 panel antennas and their radio units, 2 dishes, guy wires to the pylons, the red light on top."""
    g, d = b.g('solid'), b.g('deco')
    mx, mz = MAST
    legs = [(mx + 0.35 * math.cos(math.radians(a)), mz + 0.35 * math.sin(math.radians(a))) for a in (90, 210, 330)]
    # base frame on the deck
    for p, q in zip(legs, legs[1:] + legs[:1]):
        b.k.beam(g, P(p[0], p[1], DECK + 0.08), P(q[0], q[1], DECK + 0.08), 0.12, 0.16, 'wt_rust')
    n = 12
    dz = (LATTICE_TOP - DECK) / n
    band = lambda h: 'wt_white' if int((h - DECK) / 1.3) % 2 == 0 else 'wt_red'
    for i in range(n):
        h0, h1 = DECK + i * dz, DECK + (i + 1) * dz
        m = band((h0 + h1) / 2)
        for j, p in enumerate(legs):
            q = legs[(j + 1) % 3]
            b.tube(g if i < 2 else d, P(p[0], p[1], h0), P(p[0], p[1], h1), 0.035, m, 6)
            b.tube(d, P(p[0], p[1], h1), P(q[0], q[1], h1), 0.016, m, 4)
            a, c = (p, q) if i % 2 == 0 else (q, p)
            b.tube(d, P(a[0], a[1], h0), P(c[0], c[1], h1), 0.014, m, 4)
    # the pole and its antennas
    b.vtube(d, mx, mz, LATTICE_TOP - 0.6, POLE_TOP, 0.055, 'galvanized', 8)
    for h in (36.9, 38.9):
        for a in (30, 150, 270):
            ax = (math.cos(math.radians(a)), math.sin(math.radians(a)))
            b.tube(d, P(mx, mz, h), P(mx + ax[0] * 0.42, mz + ax[1] * 0.42, h), 0.02, 'galvanized', 4)
    for a in (30, 150, 270):
        ax = (math.cos(math.radians(a)), math.sin(math.radians(a)))
        b.vtube(d, mx + ax[0] * 0.42, mz + ax[1] * 0.42, 36.6, 39.3, 0.02, 'galvanized', 4)
        c = (mx + ax[0] * 0.53, mz + ax[1] * 0.53)
        b.obox(d, c, ax, (0.06, 0.15), 36.75, 39.25, 'wt_radome')         # panel antenna 2.5 m
        c = (mx + ax[0] * 0.5, mz + ax[1] * 0.5)
        b.obox(d, c, ax, (0.07, 0.12), 36.0, 36.45, 'wt_rru')             # radio unit
    # 2 small panels lower on the lattice
    for a, h in ((210, 33.0), (330, 32.6)):
        ax = (math.cos(math.radians(a)), math.sin(math.radians(a)))
        b.obox(d, (mx + ax[0] * 0.55, mz + ax[1] * 0.55), ax, (0.05, 0.1), h, h + 0.9, 'wt_radome')
        b.tube(d, P(mx + ax[0] * 0.3, mz + ax[1] * 0.3, h + 0.45), P(mx + ax[0] * 0.5, mz + ax[1] * 0.5, h + 0.45), 0.02, 'galvanized', 4)
    # 2 dishes (radio links)
    for a, h in ((200, 30.0), (95, 30.9)):
        ax = (math.cos(math.radians(a)), math.sin(math.radians(a)))
        c = (mx + ax[0] * 0.75, mz + ax[1] * 0.75)
        build_dish(b, d, c, ax, h, 0.34)
        b.tube(d, P(mx + ax[0] * 0.3, mz + ax[1] * 0.3, h), P(c[0] - ax[0] * 0.15, c[1] - ax[1] * 0.15, h), 0.03, 'galvanized', 4)
    # the black cables up one leg
    p = legs[0]
    b.k.beam(d, P(p[0], p[1] + 0.06, DECK), P(p[0], p[1] + 0.06, LATTICE_TOP), 0.05, 0.03, 'wt_cable')
    # the red obstruction light and the lightning rod
    b.vtube(d, mx, mz, POLE_TOP, BEACON_H - 0.07, 0.05, 'metal_dark', 8)
    b.vtube(d, mx, mz, BEACON_H - 0.07, BEACON_H + 0.08, 0.075, 'wt_beacon', 10)
    b.vtube(d, mx, mz, BEACON_H + 0.08, BEACON_H + 0.11, 0.085, 'metal_dark', 10)
    b.vtube(d, mx, mz, BEACON_H + 0.11, ROD_TOP, 0.012, 'galvanized', 4)
    # guy wires from the mast to the tops of the pylons
    for th in PYLONS:
        x, z = rt(th, HOOD[0] + 0.15, 0)
        b.tube(d, P(mx, mz, 34.6), P(x, z, HOOD[3] + 0.14), 0.009, 'metal_dark', 4)
    # the cables over the deck to the shaft of pylon 0
    b.k.beam(d, P(mx, mz, DECK + 0.03), P(R_UP - 0.1, -0.6, DECK + 0.03), 0.12, 0.05, 'wt_cable')


def build_dish(b, g, c, ax, h, r):
    """A dish of radius r on the frame point c, facing the frame direction ax, at the height h."""
    n = 16
    bx, bz = -ax[1], ax[0]
    rim, back = [], []
    for i in range(n):
        a = 2 * math.pi * i / n
        u, v = math.cos(a) * r, math.sin(a) * r
        rim.append(P(c[0] + ax[0] * 0.06 + bx * u, c[1] + ax[1] * 0.06 + bz * u, h + v))
        back.append(P(c[0] - ax[0] * 0.08 + bx * u * 0.55, c[1] - ax[1] * 0.08 + bz * u * 0.55, h + v * 0.55))
    face = P(c[0] + ax[0] * 0.07, c[1] + ax[1] * 0.07, h)
    g.poly(rim, 'wt_dish', Vn(*ax))
    for i in range(n):
        j = (i + 1) % n
        g.poly([rim[i], back[i], back[j], rim[j]], 'wt_dish', Vn(-ax[0], -ax[1]))
    g.poly(back, 'wt_rru', Vn(-ax[0], -ax[1]))


# ----------------------------------------------------------------------------- the booth

def booth_axes():
    a, bb, _, d = BOOTH
    W = math.hypot(bb[0] - a[0], bb[1] - a[1])
    u = ((bb[0] - a[0]) / W, (bb[1] - a[1]) / W)
    v = (u[1], -u[0])                       # toward d (away from the pylon)
    D = abs((d[0] - a[0]) * v[0] + (d[1] - a[1]) * v[1])
    return a, u, v, W, D


def bpt(bu, bv):
    """Booth point (bu along a -> b, bv from that side toward d) -> frame (x, z)."""
    a, u, v, _, _ = booth_axes()
    return (a[0] + u[0] * bu + v[0] * bv, a[1] + u[1] * bu + v[1] * bv)


def build_booth(b):
    """The equipment booth of the owner's photo: light grey steel walls with grime under the roof edge, an arched
    galvanized roof, louvres, on concrete blocks; the door at the end that looks to the gate."""
    g, d = b.g('solid', 'T2'), b.g('deco', 'T2')
    a, u, v, W, D = booth_axes()
    F, Wt, T = BOOTH_FLOOR, BOOTH_WALL, BOOTH_T
    corners = [bpt(0, 0), bpt(W, 0), bpt(W, D), bpt(0, D)]
    inner = [bpt(T, T), bpt(W - T, T), bpt(W - T, D - T), bpt(T, D - T)]
    cx, cz = bpt(W / 2, D / 2)
    dw = 0.9
    door = (D / 2 - dw / 2, D / 2 + dw / 2, F, F + 2.0)
    # concrete blocks under the floor, and the step at the door
    for bu in (0.25, W / 2, W - 0.25):
        for bv in (0.25, D - 0.25):
            b.obox(g, bpt(bu, bv), u, (0.2, 0.2), -0.12, F - 0.1, 'curb')
    b.obox(g, bpt(W + 0.28, D / 2), u, (0.28, 0.6), -0.12, 0.22, 'curb')
    # floor
    b.flat(g, corners, F - 0.1, 'wt_booth', up=False)
    b.flat(g, inner, F, 'grate', tile=1.0)
    for j in range(4):
        p, q = corners[j], corners[(j + 1) % 4]
        b.wall(g, p, q, F - 0.1, F, 'wt_booth', ((p[0] + q[0]) / 2 - cx, (p[1] + q[1]) / 2 - cz), tile=2.5)
    # walls: the outer faces (v of the texture: 0 at the floor, 1 at the top of the walls), the inner faces
    holes = {1: [door]}
    s = 0.0
    for j in range(4):
        p, q = corners[j], corners[(j + 1) % 4]
        L = math.hypot(q[0] - p[0], q[1] - p[1])
        out = ((p[0] + q[0]) / 2 - cx, (p[1] + q[1]) / 2 - cz)
        booth_wall(b, g, p, q, out, holes.get(j, ()), s)
        pi, qi = inner[j], inner[(j + 1) % 4]
        hi = [(door[0] - T, door[1] - T, F, F + 2.0)] if j == 1 else ()
        b.wall(g, pi, qi, F, Wt, 'wt_booth', (-out[0], -out[1]), hi, tile=2.5)
        s += L
    # the door reveals and the wall tops
    p0, p1 = bpt(W - T, door[0]), bpt(W, door[0])
    b.wall(g, p0, p1, F, F + 2.0, 'wt_booth', (v[0], v[1]))
    p0, p1 = bpt(W, door[1]), bpt(W - T, door[1])
    b.wall(g, p0, p1, F, F + 2.0, 'wt_booth', (-v[0], -v[1]))
    g.poly([P(*bpt(W - T, door[0]), F + 2.0), P(*bpt(W, door[0]), F + 2.0), P(*bpt(W, door[1]), F + 2.0), P(*bpt(W - T, door[1]), F + 2.0)], 'wt_booth', (0, 0, -1))
    # the arched roof across the short side, its ridge along the long side; the arched infill of both ends
    rise, over, n = 0.32, 0.08, 10
    arc = []
    for i in range(n + 1):
        f = i / n
        bv = -over + (D + 2 * over) * f
        x = (bv - D / 2) / (D / 2 + over)
        arc.append((bv, Wt + rise * (1 - x * x) - 0.02))
    for i in range(n):
        (v0, h0), (v1, h1) = arc[i], arc[i + 1]
        for lift, up, mat in ((0.035, 1, 'wt_roof'), (0.0, -1, 'wt_roof')):
            pts = [P(*bpt(-over, v0), h0 + lift), P(*bpt(W + over, v0), h0 + lift), P(*bpt(W + over, v1), h1 + lift), P(*bpt(-over, v1), h1 + lift)]
            nh = (0, 0, up)
            g.poly(pts, mat, nh, [(0, v0 / 1.2), (W / 1.2, v0 / 1.2), (W / 1.2, v1 / 1.2), (0, v1 / 1.2)])
        for bu, sgn in ((-over, -1), (W + over, 1)):
            g.poly([P(*bpt(bu, v0), h0), P(*bpt(bu, v1), h1), P(*bpt(bu, v1), h1 + 0.035), P(*bpt(bu, v0), h0 + 0.035)], 'wt_roof', Vn(u[0] * sgn, u[1] * sgn))
    for bu, sgn in ((0.0, -1), (W, 1)):
        top = [(bv, h) for bv, h in arc if 0 <= bv <= D]
        pts = [P(*bpt(bu, D), Wt), P(*bpt(bu, 0), Wt)] + [P(*bpt(bu, bv), h) for bv, h in top]
        uv = [(D / 2.5, 1), (0, 1)] + [(bv / 2.5, 1 + (h - Wt) / 2.5) for bv, h in top]
        g.poly(pts, 'wt_booth', Vn(u[0] * sgn, u[1] * sgn), uv)
        g.poly(pts, 'wt_booth', Vn(-u[0] * sgn, -u[1] * sgn), uv)
    # 2 louvres on the side to the pylon (photo: one high on the left, one low on the right), the air conditioner
    for bu, h in ((0.55, F + 1.75), (2.25, F + 0.45)):
        build_louvre(b, d, bu, h, a, u, v)
    b.obox(d, bpt(-0.18, D * 0.35), u, (0.17, 0.4), F + 1.2, F + 1.75, 'wt_rru')
    # inside: 2 racks and a battery cabinet along the far long wall
    for bu in (0.45, 1.25):
        b.obox(g, bpt(bu + 0.3, D - T - 0.32), u, (0.3, 0.3), F, F + 2.0, 'wt_rack')
    b.obox(g, bpt(2.35, D - T - 0.3), u, (0.4, 0.28), F, F + 1.1, 'wt_rru')
    # cable entry plate on the side to the pylon, at the ice bridge
    b.obox(d, bpt(1.4, -0.015), u, (0.2, 0.015), Wt - 0.55, Wt - 0.25, 'galvanized')


def booth_wall(b, g, p, q, out, holes, s0):
    """An outer wall of the booth: texture v = 0 at the floor, 1 at the top of the wall."""
    F, Wt = BOOTH_FLOOR, BOOTH_WALL
    L = math.hypot(q[0] - p[0], q[1] - p[1])
    ux, uz = (q[0] - p[0]) / L, (q[1] - p[1]) / L
    nh = Vn(*out)
    pt = lambda uu, h: P(p[0] + ux * uu, p[1] + uz * uu, h)
    uv = lambda uu, h: ((s0 + uu) / 2.5, (h - F) / (Wt - F))
    us = sorted({0.0, L, *[x for hl in holes for x in hl[:2]]})
    for ua, ub in zip(us, us[1:]):
        um = (ua + ub) / 2
        gaps = sorted((hl[2], hl[3]) for hl in holes if hl[0] < um < hl[1])
        z = F
        for g0, g1 in gaps + [(Wt, Wt)]:
            if g0 - z > 1e-4:
                g.poly([pt(ua, z), pt(ub, z), pt(ub, g0), pt(ua, g0)], 'wt_booth', nh, [uv(ua, z), uv(ub, z), uv(ub, g0), uv(ua, g0)])
            z = max(z, g1)


def build_louvre(b, g, bu, h, a, u, v):
    """A louvre 0.6 x 0.5 m on the long side bv = 0 (to the pylon): a frame and 6 slats."""
    out = (-v[0], -v[1])
    for (u0, u1, h0, h1) in ((bu, bu + 0.6, h, h + 0.04), (bu, bu + 0.6, h + 0.46, h + 0.5), (bu, bu + 0.04, h, h + 0.5), (bu + 0.56, bu + 0.6, h, h + 0.5)):
        c = bpt((u0 + u1) / 2, -0.02)
        b.obox(g, c, u, ((u1 - u0) / 2, 0.02), h0, h1, 'wt_louvre')
    for i in range(6):
        hh = h + 0.06 + i * 0.065
        p0, p1 = bpt(bu + 0.04, -0.005), bpt(bu + 0.56, -0.005)
        q0, q1 = bpt(bu + 0.04, -0.05), bpt(bu + 0.56, -0.05)
        g.poly([P(*p0, hh + 0.05), P(*p1, hh + 0.05), P(*q1, hh), P(*q0, hh)], 'wt_louvre', Vn(out[0], out[1], 0.7))


def build_bridge(b):
    """The ice bridge: a cable tray on 2 posts from the cable ladder of pylon 0 to the booth."""
    g = b.g('deco')
    p = rt(0, (CABLE_LADDER[0] + CABLE_LADDER[1]) / 2, -HALF - 0.1)
    q = bpt(1.4, -0.03)
    h = BOOTH_WALL - 0.4
    b.k.beam(g, P(p[0], p[1], h), P(q[0], q[1], h), 0.3, 0.06, 'galvanized')
    b.k.beam(g, P(p[0], p[1], h + 0.05), P(q[0], q[1], h + 0.05), 0.16, 0.06, 'wt_cable')
    for f in (0.35, 0.75):
        x, z = p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f
        b.vtube(g, x, z, -0.3, h - 0.03, 0.04, 'wt_rust', 6)


# ----------------------------------------------------------------------------- fence and gate (game frame)

def fence_posts():
    """Posts of the fence: game (x, z), each 2.5 m or less, without the gate opening."""
    x0, z0, x1, z1 = FENCE
    sides = [((x0, z0), (x1, z0)), ((x1, z0), (x1, GATE[0])), ((x1, GATE[1]), (x1, z1)), ((x1, z1), (x0, z1)), ((x0, z1), (x0, z0))]
    out = []
    for p, q in sides:
        L = math.hypot(q[0] - p[0], q[1] - p[1])
        n = max(1, math.ceil(L / 2.5))
        out.append([(p[0] + (q[0] - p[0]) * i / n, p[1] + (q[1] - p[1]) * i / n) for i in range(n + 1)])
    return out


def build_fence(b):
    g = b.g('solid', 'site')
    seen = {(FENCE[2], z) for z in GATE}            # the gate posts are thicker (build_gate)
    for side in fence_posts():
        s = 0.0
        for i, (x, z) in enumerate(side):
            if (round(x, 3), round(z, 3)) in seen:
                continue
            seen.add((round(x, 3), round(z, 3)))
            end = i in (0, len(side) - 1)
            r = 0.045 if end else 0.03
            b.tube(g, Pg(x, z, -0.5), Pg(x, z, FENCE_H + 0.08), r, 'wt_rust', 8, caps=True)
        for (xa, za), (xb, zb) in zip(side, side[1:]):
            L = math.hypot(xb - xa, zb - za)
            # the mesh: one face, seen from both sides (the material has no back-face culling)
            g.poly([Pg(xa, za, 0.05), Pg(xb, zb, 0.05), Pg(xb, zb, FENCE_H), Pg(xa, za, FENCE_H)], 'wt_mesh', None,
                   [(s / 0.5, 0.1), ((s + L) / 0.5, 0.1), ((s + L) / 0.5, FENCE_H / 0.5), (s / 0.5, FENCE_H / 0.5)])
            b.tube(g, Pg(xa, za, FENCE_H), Pg(xb, zb, FENCE_H), 0.02, 'wt_rust', 6)
            b.tube(g, Pg(xa, za, 0.08), Pg(xb, zb, 0.08), 0.004, 'wt_rust', 4)
            s += L
    # the gate posts
    for z in GATE:
        b.tube(g, Pg(FENCE[2], z, -0.6), Pg(FENCE[2], z, FENCE_H + 0.15), 0.05, 'wt_rust', 10, caps=True)


def build_gate(b, k):
    """2 leaves of the gate in the side x = FENCE[2]: a frame of steel pipe with the mesh in it. Each leaf is a door
    of the game (door_T1_gate_<i>); it opens into the fenced yard."""
    x1 = FENCE[2]
    za, zb = GATE
    w = (zb - za) / 2 - 0.03
    for i, (hz, sgn) in enumerate(((za + 0.06, 1), (zb - 0.06, -1))):
        g = k.Geo()
        z0, z1 = hz, hz + sgn * w
        lo, hi = 0.1, 1.95
        for z in (z0, z1):
            b.tube(g, Pg(x1, z, lo), Pg(x1, z, hi), 0.022, 'wt_rust', 6, caps=True)
        for h in (lo, 1.0, hi):
            b.tube(g, Pg(x1, z0, h), Pg(x1, z1, h), 0.018, 'wt_rust', 6)
        b.tube(g, Pg(x1, z0, lo), Pg(x1, z1, 1.0), 0.012, 'wt_rust', 4)
        zl, zh = sorted((z0, z1))
        g.poly([Pg(x1, zl, lo), Pg(x1, zh, lo), Pg(x1, zh, hi), Pg(x1, zl, hi)], 'wt_mesh', None,
               [(0, lo / 0.5), ((zh - zl) / 0.5, lo / 0.5), ((zh - zl) / 0.5, hi / 0.5), (0, hi / 0.5)])
        for h in (0.35, 1.6):                  # hinge straps
            b.tube(g, Pg(x1, za - 0.03 if sgn > 0 else zb + 0.03, h), Pg(x1, z0, h), 0.012, 'galvanized', 4)
        if i == 1:                             # the latch and the drop rod of the second leaf
            b.tube(g, Pg(x1, z1, 1.0), Pg(x1, z1 - 0.18, 1.0), 0.012, 'galvanized', 4)
            b.tube(g, Pg(x1 - 0.04, z1 + 0.15, 0.0), Pg(x1 - 0.04, z1 + 0.15, 0.6), 0.01, 'galvanized', 4)
        add_door(k, f'door_T1_gate_{i}', g, Pg(x1, hz, -0.05), Pg(x1, z1, -0.05), Pg(x1 - 1.0, hz, -0.05), 'gate', True)


def add_door(k, name, g, hinge, end, toward, kind, fixed=False):
    """A door of the game (build_k16.py DOORS): `hinge` and `end` are Blender points of the closed leaf, `toward` a
    point on the side to which it opens. The leaf is turned to the X axis about the hinge, and its object gets the turn
    back (DOOR_TURN): the game collides with the box of the leaf in the frame of its node."""
    dx, dy = end[0] - hinge[0], end[1] - hinge[1]
    sw = (toward[0] - hinge[0], toward[1] - hinge[1])
    angle = math.pi / 2 if (-dy * sw[0] + dx * sw[1]) > 0 else -math.pi / 2
    th = math.atan2(dy, dx)
    c, s = math.cos(-th), math.sin(-th)
    hx, hy = hinge[0], hinge[1]
    g.V = [(hx + (x - hx) * c - (y - hy) * s, hy + (x - hx) * s + (y - hy) * c, z) for x, y, z in g.V]
    k.DOOR_TURN[name] = th
    k.DOORS.append((name, g, hinge, angle * 0.94, kind, fixed))


def build_doors(b, k):
    """The steel door of the shaft (pylon 0, face -t; it opens out) and the door of the booth (it opens out)."""
    a0, a1, ah = SHAFT_DOOR
    t = -HALF + 0.07
    g = k.Geo()
    b.block(g, [(a0 + 0.02, t - 0.025, 0.02), (a1 - 0.02, t - 0.025, 0.02), (a1 - 0.02, t + 0.025, 0.02), (a0 + 0.02, t + 0.025, 0.02),
                (a0 + 0.02, t - 0.025, ah - 0.02), (a1 - 0.02, t - 0.025, ah - 0.02), (a1 - 0.02, t + 0.025, ah - 0.02), (a0 + 0.02, t + 0.025, ah - 0.02)], 'wt_door')
    for s in (-1, 1):
        b.obox(g, (a1 - 0.12, t + s * 0.05), (1, 0), (0.06, 0.012), 1.0, 1.03, 'drip')
    add_door(k, 'door_T1_shaft', g, P(a0 + 0.02, t, 0.02), P(a1 - 0.02, t, 0.02), P(a0 + 0.02, t - 1.0, 0.02), 'door')
    a, u, v, W, D = booth_axes()
    F = BOOTH_FLOOR
    lo, hi = D / 2 - 0.44, D / 2 + 0.44
    g = k.Geo()
    bu = W - 0.03
    cs = []
    for h in (F + 0.01, F + 1.99):
        for p in (bpt(bu - 0.02, lo), bpt(bu + 0.02, lo), bpt(bu + 0.02, hi), bpt(bu - 0.02, hi)):
            cs.append((p[0], p[1], h))
    b.block(g, cs, 'wt_door')
    for s in (-1, 1):
        b.obox(g, bpt(bu + s * 0.05, hi - 0.1), u, (0.012, 0.06), F + 1.0, F + 1.03, 'drip')
    add_door(k, 'door_T2_booth', g, P(*bpt(bu, lo), F + 0.01), P(*bpt(bu, hi), F + 0.01), P(*bpt(bu + 1.0, lo), F + 0.01), 'door')


# ----------------------------------------------------------------------------- site data for build_site.py

GATE_MID = (FENCE[2], (GATE[0] + GATE[1]) / 2)


def platform():
    """Game rectangles [x0, z0, x1, z1] where the ground is the ground of the tower (build_site.py `levels`): the
    fenced yard with 3 m round it."""
    x0, z0, x1, z1 = FENCE
    return [[x0 - 3.0, z0 - 3.0, x1 + 3.0, z1 + 3.0]]


def paths():
    """Game polylines of the paths in the fenced yard: from the gate to the door of the booth and to the door of the
    shaft (build_site.py `tracks`)."""
    a, u, v, W, D = booth_axes()
    bd = to_game(*bpt(W + 0.8, D / 2))
    sd = to_game(*rt(0, (SHAFT_DOOR[0] + SHAFT_DOOR[1]) / 2, -HALF - 0.8))
    gx, gz = GATE_MID
    return [[(gx + 0.5, gz), (gx - 3.0, gz - 1.5), bd, sd]]


# ----------------------------------------------------------------------------- build

STATE = {}


def build(k):
    """Builds the tower, the booth, the fence and the gate with the tools of build_k16.py (`k`: its names). The
    static geometry goes to STATE['geo'] ((kind, block) -> Geo); the doors go to k.DOORS."""
    b = Builder(k)
    for i in range(3):
        build_pylon(b, i)
    build_tanks(b)
    build_deck(b)
    build_mast(b)
    build_booth(b)
    build_bridge(b)
    build_fence(b)
    build_gate(b, k)
    build_doors(b, k)
    STATE['geo'] = dict(b.geo)
    print('WT faces', {f'{kind}_{blk}': len(g.F) for (kind, blk), g in b.geo.items()}, 'frame y', DY)


def objects(k):
    """(object name, Geo): solid__T1_L2, deco__T2_L1, solid__T1_site, ... A face goes to the level of its centre (the
    builders split the long faces at CELL_Y)."""
    out = defaultdict(k.Geo)
    for (kind, blk), g in STATE['geo'].items():
        for i, f in enumerate(g.F):
            pts = [g.V[v] for v in f]
            zc = sum(p[2] for p in pts) / len(pts) - DY
            lvl = 'site' if blk == 'site' else LEVELS[sum(zc >= c for c in CELL_Y)]
            o = out[f'{kind}__{"T1" if blk == "site" else blk}_{lvl}']
            base = len(o.V)
            o.V.extend(pts)
            o.UV.extend(g.UV[v] for v in f)
            o.F.append(tuple(range(base, base + len(f))))
            o.M.append(g.M[i])
    return sorted(out.items())


def r3(v):
    return round(v, 3)


def meta():
    """Data of the tower for the game (k16_meta.json, key `wt`). Coordinates in the frame of the tower: x, z in the
    frame, heights above its ground (game height - y). `walls` = [x0, z0, x1, z1, thickness, bottom, top] (the
    liners and the rebar of the holes; the server counts the area below `count` for the collapse)."""
    walls = []
    for i, th in enumerate(PYLONS):
        if i == 0:
            walls.append([*rt(th, R_IN, 0), *rt(th, SHAFT[0], 0), 2 * HALF, 0.0, STEP])
            walls.append([*rt(th, R_OUT - 0.1, -HALF), *rt(th, R_OUT - 0.1, HALF), 0.2, 0.0, PYLON_TOP])
            for t in (-1.05, 1.05):
                walls.append([*rt(th, SHAFT[0], t), *rt(th, R_OUT - 0.2, t), 0.3, 0.0, PYLON_TOP])
            walls.append([*rt(th, R_UP + 0.1, -HALF), *rt(th, R_UP + 0.1, HALF), 0.2, STEP, PYLON_TOP])
        else:
            walls.append([*rt(th, R_IN, 0), *rt(th, R_UP, 0), 2 * HALF, 0.0, STEP])
            walls.append([*rt(th, R_UP, 0), *rt(th, R_OUT, 0), 2 * HALF, 0.0, PYLON_TOP])
    a, u, v, W, D = booth_axes()
    bc = [bpt(BOOTH_T / 2, BOOTH_T / 2), bpt(W - BOOTH_T / 2, BOOTH_T / 2), bpt(W - BOOTH_T / 2, D - BOOTH_T / 2), bpt(BOOTH_T / 2, D - BOOTH_T / 2)]
    for j in range(4):
        walls.append([*bc[j], *bc[(j + 1) % 4], BOOTH_T, BOOTH_FLOOR, BOOTH_WALL])
    walls = [[r3(x) for x in w] for w in walls]

    def bbox(pts, pad=0.0):
        return [r3(min(p[0] for p in pts) - pad), r3(min(p[1] for p in pts) - pad), r3(max(p[0] for p in pts) + pad), r3(max(p[1] for p in pts) + pad)]

    pylons = [bbox([rt(th, r, t) for r, t in LOWER]) for th in PYLONS]
    core = bbox([(TANK_D * math.cos(math.radians(a)), TANK_D * math.sin(math.radians(a))) for a in TANK_ANG], TANK_R)
    booth = bbox(BOOTH)
    gx, gz = to_frame(GATE_MID[0] + 4.0, GATE_MID[1])
    lx, lz = to_frame(OX, OZ)
    look = math.atan2(-(lx - gx), -(lz - gz))          # the yaw that looks from the street point to the tower
    ladder = dict(X0=r3(SHAFT[0] + 0.05), X1=r3(SHAFT[2] - 0.5), Y0=-0.5, Y1=0.5, Z0=SHAFT_FLOOR, Z1=r3(DECK + 0.4))
    return dict(
        name=NAME, key='WT',
        x=OX, y=r3(DY), z=OZ, yaw=round(YAW, 5),
        boxes=pylons + [core, booth],
        blocks={'T1': bbox([p for th in PYLONS for p in (rt(th, R_OUT, -HALF), rt(th, R_OUT, HALF))] + [(x, z) for x, z in [(-4.3, -3.7), (3.3, 3.7)]]), 'T2': booth},
        cells=dict(y=CELL_Y, levels=LEVELS),
        storeys=dict(y0=CELL_Y, h=[r3(b - a) for a, b in zip(CELL_Y, CELL_Y[1:] + [HOOD[4]])], crushed=[1.6, 1.4, 1.6, 1.8]),
        walls=walls,
        count=8.0,
        shaft=[r3(SHAFT[0]), r3(SHAFT[1]), r3(SHAFT[2]), r3(SHAFT[3])],
        deck=DECK, deck_t=DECK_T, step=STEP, top=HOOD[4], mast=ROD_TOP, floor=BOOTH_FLOOR,
        deck_rect=[-2.4, -2.6, 2.6, 2.6],
        ladder=ladder,
        beacon=[r3(MAST[0]), BEACON_H, r3(MAST[1])],
        fence=list(FENCE),
        street=[r3(gx), r3(gz), r3(look)],
    )


# ----------------------------------------------------------------------------- check build without the houses

def _check(out_dir):
    import bpy, importlib.util, types
    from mathutils import Vector
    spec = importlib.util.spec_from_file_location('build_k16', os.path.join(ROOT, 'blender', 'build_k16.py'))
    k16 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k16)
    me = k16.WT
    k = types.SimpleNamespace(**vars(k16))
    k.clear_scene()
    coll = bpy.data.collections.new('WT')
    bpy.context.scene.collection.children.link(coll)
    T = k.make_textures()
    k.K18.textures(k, T)
    k.K14.textures(k, T)
    me.textures(k, T)
    mats = k.make_materials(T)
    me.build(k)
    for name, g in me.objects(k):
        k.make_object(name, g, coll, mats)
    for name, g, hinge, angle, kind, fixed in k.DOORS:
        k.make_object(name, g, coll, mats, hinge, {'open': angle, 'kind': kind}).rotation_euler[2] = k.DOOR_TURN.get(name, 0.0)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, 'wt_meta.json'), 'w', encoding='utf-8') as fh:
        json.dump(dict(wt=me.meta()), fh, ensure_ascii=False)
    bpy.ops.export_scene.gltf(filepath=os.path.join(out_dir, 'wt.glb'), export_format='GLB', export_extras=True, export_yup=True)
    # a grass plane under it
    bpy.ops.mesh.primitive_plane_add(size=60, location=(OX, -OZ, DY - 0.01))
    scene = bpy.context.scene
    scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items] else 'BLENDER_EEVEE'
    scene.render.resolution_x, scene.render.resolution_y = 1200, 1500
    world = bpy.data.worlds.new('sky')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.55, 0.62, 0.72, 1)
    world.node_tree.nodes['Background'].inputs['Strength'].default_value = 1.2
    scene.world = world
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
    sun.data.energy = 3.5
    sun.rotation_euler = (math.radians(50), 0, math.radians(30))
    scene.collection.objects.link(sun)
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.clip_end = 500
    centre = Vector((OX, -OZ, DY + 18.0))
    gx, gz = GATE_MID
    views = dict(gate=Vector((gx + 22, -gz - 6, DY + 6)), side=Vector((OX - 30, -OZ + 28, DY + 10)), top=Vector((OX + 18, -OZ - 14, DY + 52)),
                 low=Vector((OX + 9, -OZ - 12, DY + 1.7)))
    for name, loc in views.items():
        cam.location = loc
        target = centre if name != 'low' else Vector((OX, -OZ, DY + 26))
        cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
        scene.render.filepath = os.path.join(out_dir, f'wt_{name}.png')
        bpy.ops.render.render(write_still=True)
    # the booth and the gate close up
    cam.location = Vector((gx + 8, -gz + 3, DY + 2.2))
    cam.rotation_euler = (Vector((-161, -151.5, DY + 1.5)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scene.render.filepath = os.path.join(out_dir, 'wt_booth.png')
    bpy.ops.render.render(write_still=True)
    # the view of the owner's photo of the tanks (blender/ref/randene/tanks.png): from the gap between pylons 1
    # and 2, low, looking up
    for name, (dist, h, lens) in dict(photo=(26.0, 1.7, 38), photo_far=(60.0, 1.7, 70)).items():
        cam.location = Vector(P(-dist, 0.0, h))
        cam.data.lens = lens
        cam.rotation_euler = (Vector(P(0.0, 0.0, 25.0)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
        scene.render.filepath = os.path.join(out_dir, f'wt_{name}.png')
        bpy.ops.render.render(write_still=True)
    cam.data.lens = 50
    # the top: deck, mast
    mx, mz = to_game(*MAST)
    cam.location = Vector((mx + 9, -mz - 9, DY + 33))
    cam.rotation_euler = (Vector((mx, -mz, DY + 33)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    scene.render.filepath = os.path.join(out_dir, 'wt_mast.png')
    bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    import sys
    _check(sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp/wt_check')

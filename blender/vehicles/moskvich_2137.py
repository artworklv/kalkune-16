"""The Moskvich-2137 wagon from the Sketchfab "AZLH-2140 SL Moskvich" (zhe_kan, CC BY 4.0): the rules that classify
the source objects and the parts that convert the sedan into the wagon. blender/build_car.py loads this file
(exec, `__name__` 'moskvich_2137') and calls `classify`, `measure` and `convert`.

Car frame (Blender): metres; forward +Y, up +Z, right +X; origin on the ground midway between the axles.
The rear is −Y: "behind" a point means a smaller y.

What the conversion does (plan step 2.5; blender/vehicles/inventory_2140sl.txt lists the source objects):
    - deletes the sedan rear above the shoulder line behind the rear doors (C-pillars, rear roof, rear window frame,
      trunk lid, rear panel), the rear window, the sedan rear lamps, both plastic SL bumpers, the SL badges, the
      "Moskvich" scripts and the number plates (DROP_NODES), and the trunk trim inside the cargo space;
    - sweeps the cross-section of the car just behind the rear doors back to the tail (`sweep`): the long roof, the
      upper quarter panels with the quarter windows and their chrome strips, the D-pillars with a rounded rear edge;
      the section follows the plan-view taper of the sedan quarter panels, the roof falls 0.01 m;
    - the rear end in one plane (vertical below the belt, 6 degrees forward above it): the frame round the tailgate
      opening, the sill under it, the tailgate (separate object, hinge at the top) with its glass, the 2 vertical
      rear lamps at the corners;
    - a cargo floor, chrome bumpers (C-profile, rubber strip, 2 rubber overriders) front and rear.
"""
import bmesh, math, re
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

# ----------------------------------------------------------------------------- real data (ru.wikipedia)
LENGTH, WIDTH, HEIGHT = 4.165, 1.55, 1.525
WHEELBASE = 2.400
TRACK = (1.247, 1.237)               # front, rear
TOL = dict(length=0.05, width=0.03, height=0.04)

PAINT = '#A61B16'                    # sRGB
PAINT_ROUGH = 0.38

# source nodes that the 2137 does not have (the inventory lists them with this reason)
DROP_NODES = {
    'SL_17': '2140 SL badge',
    'SL.001_18': '2140 SL badge',
    'SL.002_19': '2140 SL badge (rear)',
    'Cube.002_6': 'plates under the SL badges',
    'Moskvich_13': '"Moskvich" script on the trunk lid',
    'Moskvich.001_14': '"Moskvich" script on the trunk lid',
    'Cube.001_5': 'script holder on the trunk lid',
    'Screenshot 2026-04-24 082530_15': 'front number plate (on the plastic bumper)',
    'Screenshot 2026-04-24 082530.001_16': 'rear number plate (on the trunk lid)',
}

GLASS_RE = re.compile(r'glass|window|стекл', re.I)
LAMP_RE = re.compile(r'lamp|light|lens|фар|фонар', re.I)

# conversion sizes (metres); the plan names most of them
Z_LOW = 0.85            # the sweep starts at this height: the sedan quarter panels stay below it
ROOF_CUT = 0.55         # the roof is replaced from this far in front of the rear end of the rear door glass
TAILGATE_SILL = 0.30    # tailgate bottom = z_belt - this (the top of the rear bumper)
TAILGATE_TILT = 6.0     # degrees, the top of the tailgate forward (above the belt)
SILL_BOTTOM = 0.21      # the sill strip under the tailgate goes this far below its bottom (to the bumper top)
ROUND = 0.05            # radius of the rear edge of the roof and of the D-pillars
BROAD = 0.07            # half chord of the contour normal for the rounding and the insets
PILLAR = 0.05           # width of the frame round the tailgate (D-pillars and header)
TG_GAP = 0.004          # shut line round the tailgate
TG_GLASS = 0.035        # tailgate frame round its glass
QUARTER_FRONT = 0.10    # quarter window: front edge behind the rear door glass
QUARTER_REAR = 0.18     # quarter window: rear edge in front of the rear plane
QUARTER_DZ = 0.03       # quarter window bottom above the belt
CHROME = 0.015          # chrome strip round the quarter windows
GLASS_IN = 0.012        # glass behind the outer surface
REVEAL = 0.02           # depth of the window reveals (rubber seal)
LAMP_W, LAMP_Z = 0.10, (0.55, 0.85)
LAMP_D = 0.02
BUMPER_Z = (0.36, 0.46)
BUMPER_OFF = 0.010      # gap between the body silhouette and the back of the bumper
BUMPER_WRAP = 0.25      # the bumper wraps this far round the corners
OVERRIDER = (0.06, 0.12, 0.08)   # along the bumper, height, depth
OVERRIDER_X = 0.40


def srgb(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]


def sstep(e0, e1, x):
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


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
    r = fn(bm)
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    return r


def bvh_of(obs):
    vs, ps = [], []
    for ob in obs:
        base = len(vs)
        vs += [tuple(v.co) for v in ob.data.vertices]
        ps += [[base + i for i in p.vertices] for p in ob.data.polygons]
    return BVHTree.FromPolygons(vs, ps)


def is_glass(m):
    if m is None:
        return False
    if GLASS_RE.search(m.name):
        return True
    if not m.use_nodes:
        return m.diffuse_color[3] < 1
    b = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if b is None:
        return False
    a = b.inputs['Alpha']
    t = b.inputs.get('Transmission Weight') or b.inputs.get('Transmission')
    return (not a.links and a.default_value < 1) or (t is not None and (t.links or t.default_value > 0))


def is_emissive(m):
    if m is None or not m.use_nodes:
        return False
    b = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if b is None:
        return False
    s = b.inputs.get('Emission Strength')
    c = b.inputs.get('Emission Color')
    if s is None or c is None:
        return False
    return (s.links or s.default_value > 0) and (c.links or max(c.default_value[:3]) > 0)


# ----------------------------------------------------------------------------- classification (plan step 2.3)

def classify(ob, node, wheels, cabin):
    """First rule that matches: glass, wheel, lamp, interior, body. `wheels`: the 4 wheel centres; `cabin`: (lo, hi)
    of the cabin box."""
    mats = [m for m in ob.data.materials if m is not None]
    names = ' '.join([node] + [m.name for m in mats])
    if any(is_glass(m) for m in mats) or GLASS_RE.search(node):
        return 'glass'
    lo, hi = bbox(ob)
    c = (lo + hi) / 2
    r = max(hi.y - lo.y, hi.z - lo.z) / 2
    if 0.10 <= r <= 0.32 and hi.x - lo.x < 0.25 and min((c - w).length for w in wheels) < 0.15:
        return 'wheel'
    if any(is_emissive(m) for m in mats) or LAMP_RE.search(names):
        return 'lamp'
    clo, chi = cabin
    if all(clo[k] <= lo[k] and hi[k] <= chi[k] for k in range(3)):
        return 'interior'
    return 'body'


def is_sl_bumper(ob, cls, ends, paint, parts):
    """Plan step 2.5.2: a body object with a non-paint material, Z 0.15..0.60, that reaches to 0.06 m of the front or
    rear end, with the centre of each loose part (`parts`: bboxes; the source has both bumpers in one mesh) within
    0.60 m of an end (the SL bumpers wrap round the corners to the wheel arches: 0.30 m does not hold them).
    The lamps in the plastic bumper (the front indicators) stay: the 2137 has them at the same place."""
    if cls != 'body':
        return False
    if any(m is paint for m in ob.data.materials):
        return False
    lo, hi = bbox(ob)
    if lo.z < 0.15 or hi.z > 0.60:
        return False
    y0, y1 = ends
    if not (lo.y < y0 + 0.06 or hi.y > y1 - 0.06):
        return False
    near = [min(abs((l.y + h.y) / 2 - y0), abs((l.y + h.y) / 2 - y1)) for l, h in parts]
    return max(near) < 0.60


# ----------------------------------------------------------------------------- section of the body

def section(ob, y):
    """2D segments (x, z) of the plane y through the mesh of `ob`."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    r = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, y, 0),
                               plane_no=(0, 1, 0))
    segs = [((e.verts[0].co.x, e.verts[0].co.z), (e.verts[1].co.x, e.verts[1].co.z))
            for e in r['geom_cut'] if isinstance(e, bmesh.types.BMEdge)]
    bm.free()
    return np.array(segs)


def radial(segs, c, angles):
    """The farthest crossing of rays from `c` (2D) with the segments, for each angle."""
    A, B = segs[:, 0], segs[:, 1]
    e = B - A
    w = A - np.asarray(c)
    out = []
    for th in angles:
        d = np.array([math.cos(th), math.sin(th)])
        den = d[0] * e[:, 1] - d[1] * e[:, 0]
        with np.errstate(divide='ignore', invalid='ignore'):
            t = (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / den
            u = (w[:, 0] * d[1] - w[:, 1] * d[0]) / den
        ok = (np.abs(den) > 1e-12) & (u >= -1e-6) & (u <= 1 + 1e-6) & (t > 0)
        out.append(np.asarray(c) + d * (t[ok].max() if ok.any() else 0.0))
    return np.array(out)


class Contour:
    """The outer contour of the car body in a cross-section: (x, z) from the left at `z0` over the roof to the right,
    with the arc length s and the outward normal."""

    def __init__(self, pts):
        p = np.asarray(pts, float)
        for _ in range(3):                                   # light smoothing, ends fixed
            p[1:-1] = 0.25 * p[:-2] + 0.5 * p[1:-1] + 0.25 * p[2:]
        d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        self.p, self.s = p, d
        self.L = d[-1]

    def at(self, s, h=0.01):
        """(x, z, normal); the normal from the chord of +-h along the contour (a large h: the broad normal that
        ignores the drip rail)."""
        x = np.interp(s, self.s, self.p[:, 0])
        z = np.interp(s, self.s, self.p[:, 1])
        a = np.array([np.interp(s - h, self.s, self.p[:, 0]), np.interp(s - h, self.s, self.p[:, 1])])
        b = np.array([np.interp(s + h, self.s, self.p[:, 0]), np.interp(s + h, self.s, self.p[:, 1])])
        t = b - a
        n = np.array([-t[1], t[0]])
        n /= np.linalg.norm(n)
        return x, z, n

    def s_at_z(self, z, side):
        """Arc length where the contour crosses height z, on the left (side -1) or right (+1) half."""
        half = self.s <= self.L / 2 if side < 0 else self.s >= self.L / 2
        ss, zz = self.s[half], self.p[half, 1]
        if side > 0:
            ss, zz = ss[::-1], zz[::-1]
        # zz rises from the bottom up; first crossing
        for i in range(len(zz) - 1):
            if (zz[i] - z) * (zz[i + 1] - z) <= 0 and zz[i + 1] != zz[i]:
                return ss[i] + (z - zz[i]) / (zz[i + 1] - zz[i]) * (ss[i + 1] - ss[i])
        raise ValueError(f'contour does not reach z {z:.3f}')

    def samples(self, n, extra):
        """n samples by arc length plus the arc lengths in `extra`, sorted, without near duplicates."""
        s = list(np.linspace(0, self.L, n)) + list(extra)
        s.sort()
        out = [s[0]]
        for v in s[1:]:
            if v - out[-1] > 0.004:
                out.append(v)
            elif v in extra:
                out[-1] = v
        return out


def crossing(poly, z, side):
    """x of a polyline (left to right) at height z on one side (first crossing from that end)."""
    p = poly if side < 0 else poly[::-1]
    for i in range(len(p) - 1):
        if (p[i, 1] - z) * (p[i + 1, 1] - z) <= 0 and p[i + 1, 1] != p[i, 1]:
            t = (z - p[i, 1]) / (p[i + 1, 1] - p[i, 1])
            return p[i, 0] + t * (p[i + 1, 0] - p[i, 0]), i
    raise ValueError(f'curve does not reach z {z:.3f}')


def above(poly, z):
    """The part of a polyline above height z, with its two crossing points at z as the ends."""
    xl, il = crossing(poly, z, -1)
    xr, ir = crossing(poly, z, +1)
    ir = len(poly) - 1 - ir
    mid = [tuple(q) for q in poly[il + 1:ir] if q[1] > z + 1e-4]
    return [(xl, z)] + mid + [(xr, z)]


# ----------------------------------------------------------------------------- measurements (plan step 2.5.1)

def measure(paint, glass_parts, doors):
    """y_c, z_belt, z_wtop (rear door glass), z_roof, y_tail, the cut plane y_cut (just behind the rear doors) and the
    sedan quarter-panel half-width w(y) at Z_LOW."""
    rear = [g for g in glass_parts if (g[0] + g[1]).y / 2 < 0 and abs((g[0] + g[1]).x / 2) > 0.4]
    m = {}
    m['y_c'] = min(lo.y for lo, hi in rear)
    m['z_belt'] = min(lo.z for lo, hi in rear)
    m['z_wtop'] = max(hi.z for lo, hi in rear)
    lo, hi = bbox(paint)
    m['z_roof'] = hi.z
    m['y_door'] = min(d[0].y for d in doors)
    m['y_cut'] = m['y_door'] - 0.004
    # the sedan roof falls to the rear window above the rear doors: the roof is cut over the rear doors (y_rc) above
    # the tops of the door frames (z_t) and swept back from there
    m['y_rc'] = m['y_c'] + ROOF_CUT
    m['z_t'] = max(d[1].z for d in doors if (d[0] + d[1]).y / 2 < 0) + 0.005
    v = verts_np(paint)
    back = v[(np.abs(v[:, 0]) < 0.4) & (v[:, 2] > 0.6)]
    m['y_tail'] = float(back[:, 1].min())
    tree = bvh_of([paint])
    ys = np.linspace(m['y_cut'], m['y_tail'] + 0.03, 40)
    w = []
    for y in ys:
        hit = tree.ray_cast(Vector((2.0, y, Z_LOW)), Vector((-1, 0, 0)), 3.0)
        w.append(hit[0].x if hit[0] else np.nan)
    w = np.array(w)
    good = ~np.isnan(w)
    m['w_y'] = (ys[good][::-1], w[good][::-1])          # increasing y for np.interp
    m['w_belt'] = float(np.interp(m['y_c'], *m['w_y']))
    zs = np.linspace(m['z_belt'] - TAILGATE_SILL - SILL_BOTTOM, Z_LOW, 8)
    wt = []
    for z in zs:
        hit = tree.ray_cast(Vector((2.0, m['y_tail'] + 0.03, z)), Vector((-1, 0, 0)), 3.0)
        wt.append(hit[0].x if hit[0] else np.nan)
    m['w_tail'] = (zs, np.array(wt))
    return m


# ----------------------------------------------------------------------------- deletions (plan step 2.5.2)

def cut_sedan(obs, paint, m):
    """Deletes the sedan rear above the shoulder (Z_LOW) behind the cut plane, and the inside of the cargo space and
    the tailgate opening, in the body objects `obs`. Whole loose parts of the paint object behind the cut and above
    0.6 m go (trunk lid, rear panel, rear window frame)."""
    y_cut, z_tb, y_rc, z_t = m['y_cut'], m['z_tb'], m['y_rc'], m['z_t']
    wy = m['w_y']

    def run(bm, is_paint):
        if is_paint:
            gone = []
            for part in face_parts(bm):
                lo, hi = faces_bbox(part)
                if hi.y < y_cut and lo.z > 0.60:
                    gone += part
            bmesh.ops.delete(bm, geom=gone, context='FACES')
        def faces_geom(fs):
            return list({v for f in fs for v in f.verts}) + list({e for f in fs for e in f.edges}) + fs

        geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
        bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, y_cut, 0), plane_no=(0, 1, 0))
        high = [f for f in bm.faces if max(v.co.z for v in f.verts) > z_t - 0.05]
        bmesh.ops.bisect_plane(bm, geom=faces_geom(high), plane_co=(0, y_rc, 0), plane_no=(0, 1, 0))
        roof = [f for f in bm.faces if f.calc_center_median().y < y_rc]
        bmesh.ops.bisect_plane(bm, geom=faces_geom(roof), plane_co=(0, 0, z_t), plane_no=(0, 0, 1))
        behind = [f for f in bm.faces if f.calc_center_median().y < y_cut]
        bmesh.ops.bisect_plane(bm, geom=faces_geom(behind), plane_co=(0, 0, Z_LOW), plane_no=(0, 0, 1))
        gone = []
        for f in bm.faces:
            c = f.calc_center_median()
            if c.y < y_rc and c.z > z_t:
                gone.append(f)
                continue
            if c.y >= y_cut:
                continue
            w = float(np.interp(c.y, *wy))
            if c.z > Z_LOW or (c.z > z_tb - 0.005 and abs(c.x) < w - 0.04):
                gone.append(f)
        bmesh.ops.delete(bm, geom=gone, context='FACES')
        loose = [v for v in bm.verts if not v.link_faces]
        bmesh.ops.delete(bm, geom=loose, context='VERTS')

    for ob in obs:
        edit(ob, lambda bm, p=(ob is paint): run(bm, p))


def cut_interior(ob, m):
    """The sedan trim behind the rear seat: the rear headliner and C-pillar trim, the parcel shelf, the trunk trim
    above the cargo floor."""
    def run(bm):
        gone = []
        for f in bm.faces:
            c = f.calc_center_median()
            if c.y < m['y_cut'] and c.z > m['z_seat_top'] + 0.04:
                gone.append(f)
            elif c.y < m['y_seat_back'] - 0.06 and c.z > m['z_tb'] - 0.02:
                gone.append(f)
        bmesh.ops.delete(bm, geom=gone, context='FACES')
    edit(ob, run)


# ----------------------------------------------------------------------------- new parts (plan step 2.5.3)

class Builder:
    """One bmesh with material slots."""

    def __init__(self, mats):
        self.bm = bmesh.new()
        self.mats = mats                     # name -> material
        self.slot = {k: i for i, k in enumerate(mats)}

    def v(self, co):
        return self.bm.verts.new(Vector(co))

    def f(self, vs, mat):
        try:
            face = self.bm.faces.new(vs)
        except ValueError:
            return None
        face.material_index = self.slot[mat]
        return face

    def quad_grid(self, rows, mat, skip=None):
        """rows: list of lists of verts (same length); quads between consecutive rows."""
        out = []
        for j in range(len(rows) - 1):
            for i in range(len(rows[j]) - 1):
                if skip and skip(j, i):
                    continue
                f = self.f([rows[j][i], rows[j][i + 1], rows[j + 1][i + 1], rows[j + 1][i]], mat)
                if f:
                    out.append(f)
        return out

    def zipper(self, A, B, mat):
        """Triangles between two chains of verts that run in the same direction."""
        out = []
        i = j = 0
        while i < len(A) - 1 or j < len(B) - 1:
            if i == len(A) - 1:
                adv = 'b'
            elif j == len(B) - 1:
                adv = 'a'
            else:
                adv = 'a' if (A[i + 1].co - B[j].co).length < (A[i].co - B[j + 1].co).length else 'b'
            if adv == 'a':
                f = self.f([A[i], A[i + 1], B[j]], mat)
                i += 1
            else:
                f = self.f([A[i], B[j + 1], B[j]], mat)
                j += 1
            if f:
                out.append(f)
        return out

    def ngon(self, vs, mat):
        f = self.f(vs, mat)
        if f is None:
            return []
        r = bmesh.ops.triangulate(self.bm, faces=[f])
        return r['faces']

    def box(self, center, size, axes, mat, bevel=0.0):
        """A box with its edges along the 3 unit vectors `axes`."""
        c = Vector(center)
        hs = [s / 2 for s in size]
        ax = [Vector(a).normalized() for a in axes]
        V = {}
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    V[sx, sy, sz] = self.v(c + ax[0] * sx * hs[0] + ax[1] * sy * hs[1] + ax[2] * sz * hs[2])
        quads = [((-1, -1, -1), (-1, 1, -1), (1, 1, -1), (1, -1, -1)), ((-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)),
                 ((-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)), ((-1, 1, -1), (-1, 1, 1), (1, 1, 1), (1, 1, -1)),
                 ((-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)), ((1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1))]
        fs = [self.f([V[k] for k in q], mat) for q in quads]
        fs = [f for f in fs if f]
        bmesh.ops.recalc_face_normals(self.bm, faces=fs)
        if bevel > 0:
            edges = list({e for f in fs for e in f.edges})
            r = bmesh.ops.bevel(self.bm, geom=edges, offset=bevel, segments=2, affect='EDGES', profile=0.5)
            for f in r['faces']:
                f.material_index = self.slot[mat]

    def tube(self, a, b, r, mat, n=12):
        """An open cylinder from a to b with a closed far end."""
        a, b = Vector(a), Vector(b)
        ax = (b - a).normalized()
        u = ax.orthogonal().normalized()
        w = ax.cross(u)
        rings = []
        for p in (a, b):
            rings.append([self.v(p + (u * math.cos(t) + w * math.sin(t)) * r)
                          for t in np.linspace(0, 2 * math.pi, n, endpoint=False)])
        fs = []
        for i in range(n):
            j = (i + 1) % n
            f = self.f([rings[0][i], rings[0][j], rings[1][j], rings[1][i]], mat)
            if f:
                fs.append(f)
        self.orient(fs, lambda c: (c - a) - ax * (c - a).dot(ax))
        inner = [self.v(p.co - (p.co - b - ax * (p.co - b).dot(ax)).normalized() * 0.004) for p in rings[1]]
        for i in range(n):
            j = (i + 1) % n
            self.f([rings[1][i], rings[1][j], inner[j], inner[i]], mat)
        return fs

    def orient(self, faces, out):
        """Flips the faces whose normal points against the vector function `out(center)`."""
        flip = []
        for f in faces:
            if not f.is_valid:
                continue
            f.normal_update()
            if f.normal.dot(out(f.calc_center_median())) < 0:
                flip.append(f)
        if flip:
            bmesh.ops.reverse_faces(self.bm, faces=flip)

    def flip_all_if(self, faces, probe, want):
        """Flips all `faces` when the normal of `probe` does not point along `want`."""
        if probe is None:
            return
        probe.normal_update()
        if probe.normal.dot(Vector(want)) < 0:
            bmesh.ops.reverse_faces(self.bm, faces=[f for f in faces if f.is_valid])

    def object(self, name, link):
        import bpy
        me = bpy.data.meshes.new(name)
        bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts[:], dist=1e-5)
        self.bm.to_mesh(me)
        self.bm.free()
        for k in self.mats:
            me.materials.append(self.mats[k])
        me.uv_layers.new(name='UVMap')
        ob = bpy.data.objects.new(name, me)
        link(ob)
        return ob


def convert(paint, body_obs, interior, glass_parts, doors, mats, link, seat):
    """Plan step 2.5: deletes the sedan rear and builds the wagon parts. `mats`: paint, chrome, rubber, mat (cargo
    floor), glass, lamp_rear, pipe. `seat`: the rear seat back (y_back_rear: its front at the cushion, y_seat_top and
    z_seat_top: its top). Returns the new objects: rear_new, tailgate, glass_tailgate, glass_qL, glass_qR,
    lamp_rear; and the measurements."""
    m = measure(paint, glass_parts, doors)
    m['z_tb'] = m['z_belt'] - TAILGATE_SILL
    m['z_seat_top'] = seat['z_seat_top']
    m['y_seat_back'] = seat['y_seat_top']

    # the contour before the cut (the paint object only: the outer skin): the roof from the section over the rear
    # doors (y_rc), the C-pillars below the door frame tops from the section just behind the doors (y_cut)
    ang = np.linspace(math.pi, 0, 721)
    pc = []
    for y in (m['y_cut'] - 0.003, m['y_rc'] - 0.003):
        segs = section(paint, y)
        pc.append(radial(segs[(segs[:, :, 1].min(1) >= Z_LOW - 0.05)], (0.0, Z_LOW), ang))
    # blend the two sections over a band below z_t: the drip rail of the roof and the C-pillar meet without a step
    t = np.clip((pc[1][:, 1] - (m['z_t'] - 0.08)) / 0.08, 0, 1)
    t = (t * t * (3 - 2 * t))[:, None]
    pts = pc[0] * (1 - t) + pc[1] * t
    roof = pts[:, 1] >= m['z_t'] - 0.10                 # soften the drip rails: they made ears at the rear corners
    for _ in range(12):
        sm = pts.copy()
        sm[1:-1] = 0.25 * pts[:-2] + 0.5 * pts[1:-1] + 0.25 * pts[2:]
        pts = np.where(roof[:, None], sm, pts)
    con = Contour(pts)
    cut_sedan(body_obs, paint, m)
    cut_interior(interior, m)

    y_cut, y_tail, z_belt, z_low = m['y_cut'], m['y_tail'], m['z_belt'], Z_LOW
    z_roof = float(con.p[:, 1].max())
    tan = math.tan(math.radians(TAILGATE_TILT))
    wy = m['w_y']
    w0 = float(np.interp(y_cut, *wy))

    def k_taper(y):
        return float(np.interp(y, *wy)) / w0

    def y_rear(z):
        return y_tail + max(0.0, z - z_belt) * tan

    def surf(y, s, off=0.0):
        x, z, n = con.at(s)
        u = min(1.0, max(0.0, (y_cut - y) / (y_cut - y_tail)))
        z2 = z - 0.01 * u * min(1.0, max(0.0, (z - z_low) / (z_roof - z_low)))
        return Vector((x * k_taper(y) + n[0] * off, y, z2 + n[1] * off))

    # contour samples with the window and belt heights on both sides
    z_q0, z_q1 = z_belt + QUARTER_DZ, m['z_wtop']
    z_t, y_rc = m['z_t'], m['y_rc']
    sq = {(side, z): con.s_at_z(z, side) for side in (-1, 1) for z in (z_belt, z_q0, z_q1, z_t)}
    S = con.samples(56, list(sq.values()))
    N = len(S)
    Z = [con.at(s)[1] for s in S]
    win = [(sq[(-1, z_q0)] - 1e-6 <= s <= sq[(-1, z_q1)] + 1e-6) or
           (sq[(1, z_q1)] - 1e-6 <= s <= sq[(1, z_q0)] + 1e-6) for s in S]
    y_wf = m['y_c'] - QUARTER_FRONT
    M_IN, K_ROUND = 5, 4
    r_i = [ROUND * sstep(z_low, z_low + 0.10, z) for z in Z]

    def ring_ys(i):
        z = Z[i]
        y_wr = y_rear(z) + QUARTER_REAR
        y_end = y_rear(z) + r_i[i]
        y0 = y_rc if z >= z_t - 1e-6 else y_cut          # the roof starts over the rear doors
        ys = [y0, y_wf] + [y_wf + (y_wr - y_wf) * (k + 1) / (M_IN + 1) for k in range(M_IN)] + [y_wr]
        ys += [(y_wr + y_end) / 2, y_end]
        return ys

    B = Builder(mats)
    rings = []
    ys_i = [ring_ys(i) for i in range(N)]
    n_flat = len(ys_i[0])
    J_WF, J_WR = 1, 2 + M_IN
    for j in range(n_flat):
        rings.append([B.v(surf(ys_i[i][j], S[i])) for i in range(N)])
    for k in range(1, K_ROUND + 1):
        ph = math.pi / 2 * k / K_ROUND
        row = []
        for i in range(N):
            base = surf(ys_i[i][-1], S[i])
            _, _, n = con.at(S[i], BROAD)
            r = r_i[i]
            row.append(B.v(base - Vector((n[0], 0, n[1])) * r * (1 - math.cos(ph)) - Vector((0, r * math.sin(ph), 0))))
        rings.append(row)

    def skip(j, i):
        return J_WF <= j < J_WR and win[i] and win[i + 1]

    sweep = B.quad_grid(rings, 'paint', skip)
    top = N // 2
    probe = next((f for f in rings[3][top].link_faces if rings[4][top] in f.verts), None)
    B.flip_all_if(sweep, probe, (0, 0, 1))

    # quarter windows: reveal, glass, chrome strip
    glass_q = {}
    for side in (-1, 1):
        s0, s1 = sorted((sq[(side, z_q0)], sq[(side, z_q1)]))
        band = [i for i in range(N) if s0 - 1e-6 <= S[i] <= s1 + 1e-6]
        # reveal (rubber seal) round the opening, REVEAL into the car along the inward normal
        loop = [(rings[J_WF][i], i) for i in band] + [(rings[j][band[-1]], band[-1]) for j in range(J_WF + 1, J_WR)] + \
               [(rings[J_WR][i], i) for i in reversed(band)] + [(rings[j][band[0]], band[0]) for j in range(J_WR - 1, J_WF, -1)]
        deep = []
        for vtx, i in loop:
            _, _, n = con.at(S[i], BROAD)
            deep.append(B.v(vtx.co - Vector((n[0], 0, n[1])) * REVEAL))
        for a in range(len(loop)):
            b = (a + 1) % len(loop)
            B.f([loop[a][0], loop[b][0], deep[b], deep[a]], 'rubber')
        # glass: the window region, GLASS_IN inside the surface
        gB = Builder({'glass': mats['glass']})
        grows = []
        for jj in range(4):
            row = []
            for i in band:
                y0 = y_wf
                y1 = y_rear(Z[i]) + QUARTER_REAR
                y = y0 + (y1 - y0) * jj / 3
                row.append(gB.v(surf(y, S[i], -GLASS_IN)))
            grows.append(row)
        gB.quad_grid(grows, 'glass')
        glass_q[side] = gB
        # chrome strip: outside the opening, on the surface + 1.5 mm
        sA, sB_ = s0 - CHROME, s1 + CHROME

        def strip(pts_out, pts_in):
            A = [B.v(p) for p in pts_out]
            C = [B.v(p) for p in pts_in]
            fs = B.zipper(A, C, 'chrome')
            B.orient(fs, lambda c: Vector((c.x, 0, c.z - z_low)))

        nn = 8
        # bottom and top (along y), front and rear (along s)
        for s_edge, s_out in ((s0, s0 - CHROME), (s1, s1 + CHROME)):
            ys = np.linspace(y_wf + CHROME, y_rear(con.at(s_edge)[1]) + QUARTER_REAR - CHROME, nn)
            strip([surf(y, s_out, 0.0015) for y in ys],
                  [surf(y, s_edge, 0.0015) for y in ys])
        ss = np.linspace(sA, sB_, nn)
        strip([surf(y_wf + CHROME, s, 0.0015) for s in ss], [surf(y_wf, s, 0.0015) for s in ss])
        strip([surf(y_rear(con.at(s)[1]) + QUARTER_REAR - CHROME, s, 0.0015) for s in ss],
              [surf(y_rear(con.at(s)[1]) + QUARTER_REAR, s, 0.0015) for s in ss])

    # rear plane: the frame round the tailgate opening (cap), the sill, the jamb
    last = rings[-1]
    y_sill = y_tail - 0.003
    wt_z, wt_x = m['w_tail']
    good = ~np.isnan(wt_x)
    wt_z, wt_x = wt_z[good], wt_x[good]
    z_tb = m['z_tb']
    lower_z = [z for z in np.linspace(z_tb, z_low, 5)][:-1]
    belt_i = {side: min(range(N), key=lambda i: abs(S[i] - sq[(side, z_belt)])) for side in (-1, 1)}
    up = list(range(belt_i[-1], belt_i[1] + 1))           # contour indices from the left belt to the right belt
    low_l = list(range(0, belt_i[-1]))                    # left side below the belt (bottom up)
    low_r = list(range(belt_i[1] + 1, N))                 # right side below the belt (top down)
    O = [B.v((-float(np.interp(z, wt_z, wt_x)) + 0.004, y_sill, z)) for z in lower_z]
    O += [last[i] for i in low_l] + [last[i] for i in up] + [last[i] for i in low_r]
    O += [B.v((float(np.interp(z, wt_z, wt_x)) - 0.004, y_sill, z)) for z in reversed(lower_z)]
    # the tailgate outline: the last ring moved in by PILLAR above the belt, vertical sides below it
    ins = []
    for i in up:
        _, _, n = con.at(S[i], BROAD)
        ins.append((last[i].co.x - n[0] * PILLAR, last[i].co.z - n[1] * PILLAR))
    ins = np.array(ins)
    T = above(ins, z_belt)
    x_tg = (abs(T[0][0]) + abs(T[-1][0])) / 2
    T[0] = (-x_tg, z_belt)
    T[-1] = (x_tg, z_belt)

    def on_plane(x, z, dy=0.0):
        return (x, y_rear(z) + dy, z)

    I = [B.v(on_plane(-x_tg, z)) for z in [z_tb] + [Z[i] for i in low_l if Z[i] > z_tb]]
    I += [B.v(on_plane(x, z)) for x, z in T]
    I += [B.v(on_plane(x_tg, z)) for z in reversed([z_tb] + [Z[i] for i in low_l if Z[i] > z_tb])]
    cap = B.zipper(O, I, 'paint')
    B.flip_all_if(cap, cap[len(cap) // 2], (0, -1, 0))
    # sill under the tailgate
    wl = float(np.interp(z_tb - SILL_BOTTOM, wt_z, wt_x)) - 0.004
    wr = float(np.interp(z_tb, wt_z, wt_x)) - 0.004
    sill = [B.v((-wl, y_sill, z_tb - SILL_BOTTOM)), B.v((wl, y_sill, z_tb - SILL_BOTTOM)),
            B.v((wr, y_sill, z_tb)), B.v((-wr, y_sill, z_tb))]
    sf = B.f(sill, 'paint')
    B.flip_all_if([sf], sf, (0, -1, 0))
    # jamb: the opening edge goes 0.03 into the car
    J = [B.v(Vector(v.co) + Vector((0, 0.03, 0))) for v in I]
    jamb = []
    for a in range(len(I) - 1):
        f = B.f([I[a], I[a + 1], J[a + 1], J[a]], 'paint')
        if f:
            jamb.append(f)
    zc = (z_tb + z_roof) / 2
    B.orient(jamb, lambda c: Vector((-c.x, 0, zc - c.z)))

    # rear lamps: vertical units at the corners, between the tailgate and the side
    lamps = Builder({'lamp_rear': mats['lamp_rear']})
    w_mid = float(np.interp(sum(LAMP_Z) / 2, wt_z, wt_x))
    lx1 = w_mid - 0.012
    lx0 = max(lx1 - LAMP_W, x_tg + 0.012)
    for sg in (-1, 1):
        cx = sg * (lx0 + lx1) / 2
        lamps.box((cx, y_sill - LAMP_D / 2, sum(LAMP_Z) / 2), (lx1 - lx0, LAMP_D, LAMP_Z[1] - LAMP_Z[0]),
                  ((1, 0, 0), (0, 1, 0), (0, 0, 1)), 'lamp_rear', bevel=0.006)
    m['lamp_x'] = (lx0, lx1)

    # cargo floor: from the rear seat back at the cushion to the tail
    z_floor = z_tb - 0.03
    fy0 = seat['y_back_rear']
    fys = np.linspace(fy0, y_tail + 0.01, 8)
    row_l = [B.v((-(float(np.interp(y, *wy)) - 0.06), y, z_floor)) for y in fys]
    row_r = [B.v((float(np.interp(y, *wy)) - 0.06, y, z_floor)) for y in fys]
    floor = B.quad_grid([row_l, row_r], 'mat')
    B.flip_all_if(floor, floor[0], (0, 0, 1))
    # side trim of the cargo space (it hides the inside of the sedan quarter panels)
    x_belt = abs(con.at(sq[(1, z_belt)])[0])
    for sg in (-1, 1):
        lo_row = [B.v((sg * (float(np.interp(y, *wy)) - 0.05), y, z_floor)) for y in fys]
        mid_row = [B.v((sg * (float(np.interp(y, *wy)) - 0.05), y, z_low - 0.02)) for y in fys]
        hi_row = [B.v((sg * (x_belt * k_taper(y) - 0.04), y, z_belt - 0.02)) for y in fys]
        trim = B.quad_grid([lo_row, mid_row, hi_row], 'mat')
        B.flip_all_if(trim, trim[0], (-sg, 0, 0))
    m['z_floor'] = z_floor

    # tailgate (own object): lower panel, frame round the glass, the glass
    TB = Builder({'paint': mats['paint'], 'rubber': mats['rubber'], 'chrome': mats['chrome']})
    insg = []
    for i in up:
        _, _, n = con.at(S[i], BROAD)
        insg.append((last[i].co.x - n[0] * (PILLAR + TG_GAP), last[i].co.z - n[1] * (PILLAR + TG_GAP)))
    Tu = above(np.array(insg), z_belt)
    xt = x_tg - TG_GAP
    Tu[0], Tu[-1] = (-xt, z_belt), (xt, z_belt)
    insG = []
    for i in up:
        _, _, n = con.at(S[i], BROAD)
        d = PILLAR + TG_GAP + TG_GLASS
        insG.append((last[i].co.x - n[0] * d, last[i].co.z - n[1] * d))
    z_g0 = z_belt + 0.02
    G = above(np.array(insG), z_g0)
    xg = min(abs(G[0][0]), abs(G[-1][0]), xt - TG_GLASS)
    G[0], G[-1] = (-xg, z_g0), (xg, z_g0)
    ztb = z_tb + TG_GAP
    Tvu = [TB.v(on_plane(x, z, -0.002)) for x, z in Tu]
    Gv = [TB.v(on_plane(x, z, -0.002)) for x, z in G]
    frame = TB.zipper(Tvu, Gv, 'paint')
    low = [TB.v(on_plane(-xt, ztb, -0.002)), TB.v(on_plane(xt, ztb, -0.002)), Tvu[-1], Gv[-1], Gv[0], Tvu[0]]
    lowf = TB.ngon(low, 'paint')
    TB.flip_all_if(frame, frame[len(frame) // 2], (0, -1, 0))
    TB.flip_all_if(lowf, lowf[0], (0, -1, 0))
    # reveal of the glass opening
    Gr = [TB.v(Vector(v.co) + Vector((0, REVEAL, 0))) for v in Gv]
    for a in range(len(Gv)):
        b = (a + 1) % len(Gv)
        TB.f([Gv[a], Gv[b], Gr[b], Gr[a]], 'rubber')
    # chrome handle under the glass
    zh_ = z_belt - 0.06
    TB.box((0, y_rear(zh_) - 0.012, zh_), (0.34, 0.016, 0.022), ((1, 0, 0), (0, 1, 0), (0, 0, 1)), 'chrome', bevel=0.005)
    gT = Builder({'glass': mats['glass']})
    gT.ngon([gT.v(on_plane(x, z, GLASS_IN)) for x, z in G], 'glass')
    hinge_z = max(z for x, z in Tu)
    m['tailgate_hinge'] = (0.0, y_rear(hinge_z), hinge_z)
    m['x_tg'] = x_tg

    # bumpers
    bumpers(B, paint, m)
    # tail pipe under the rear valance, on the left (the source has none)
    pa = (-0.30, y_tail + 0.40, 0.23)
    pb = (-0.30, m['bumpers']['rear'] + 0.14, 0.23)
    B.tube(pa, pb, 0.022, 'pipe')
    m['exhaust'] = pb

    out = dict(rear_new=B.object('rear_new', link), tailgate=TB.object('tailgate', link),
               glass_tailgate=gT.object('glass_tailgate', link), glass_qL=glass_q[-1].object('glass_qL', link),
               glass_qR=glass_q[1].object('glass_qR', link), lamp_rear=lamps.object('lamp_rear', link))
    m['contour'] = con
    m['z_roof_new'] = z_roof
    return out, m


# ----------------------------------------------------------------------------- bumpers (plan step 2.5.3)

def silhouette(obs, z0, z1, front):
    """Plan-view silhouette of the end of the car between heights z0 and z1 (polar max from a point inside), from the
    left side round the end to the right side, as far as BUMPER_WRAP + the corner from the end face."""
    pts = []
    for ob in obs:
        v = verts_np(ob)
        v = v[(v[:, 2] >= z0) & (v[:, 2] <= z1)]
        pts.append(v[:, :2])
    p = np.concatenate(pts)
    sg = 1 if front else -1
    y_face = p[:, 1].max() if front else p[:, 1].min()
    c = np.array([0.0, y_face - sg * 0.9])
    d = p - c
    ang = np.arctan2(d[:, 0], d[:, 1] * sg)           # 0 = along the axis to the end
    rad = np.linalg.norm(d, axis=1)
    bins = np.radians(np.arange(-80, 80.5, 1.0))
    out = []
    for a in bins:
        sel = np.abs(ang - a) < np.radians(0.75)
        if sel.any():
            r = rad[sel].max()
            out.append(c + r * np.array([math.sin(a), sg * math.cos(a)]))
    out = np.array(out)
    for _ in range(14):
        out[1:-1] = 0.25 * out[:-2] + 0.5 * out[1:-1] + 0.25 * out[2:]
    keep = np.abs(out[:, 1] - y_face) <= BUMPER_WRAP + 0.06
    out = out[keep]
    if out[0, 0] > out[-1, 0]:
        out = out[::-1]
    return out, y_face


def resample(poly, step):
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(poly, axis=0), axis=1))]
    s = np.linspace(0, d[-1], max(2, int(d[-1] / step) + 1))
    return np.stack([np.interp(s, d, poly[:, 0]), np.interp(s, d, poly[:, 1])], 1)


def bumpers(B, paint, m):
    obs = [paint]
    zc = sum(BUMPER_Z) / 2
    h = (BUMPER_Z[1] - BUMPER_Z[0]) / 2
    prof = [(-0.004, 1.0), (0.030, 1.04), (0.050, 0.88), (0.060, 0.50), (0.062, 0.0), (0.060, -0.50), (0.050, -0.88),
            (0.030, -1.04), (-0.004, -1.0)]
    strip = [(0.061, 0.18), (0.067, 0.18), (0.067, -0.18), (0.061, -0.18)]
    prof_depth = 0.067
    m['bumpers'] = {}
    for front in (True, False):
        path, y_face = silhouette(obs, 0.42, 0.75, front)
        path = resample(path, 0.03)
        sg = 1 if front else -1
        tan = np.gradient(path, axis=0)
        tan /= np.linalg.norm(tan, axis=1)[:, None]
        nrm = np.stack([tan[:, 1], -tan[:, 0]], 1)          # right of the tangent
        mid = len(path) // 2
        if nrm[mid, 1] * sg < 0:
            nrm = -nrm
        base = path + nrm * BUMPER_OFF
        # the wraps stay inside the width of the car (the silhouette has the side bulge above the bumper)
        xmax = WIDTH / 2 - 0.004 - prof_depth
        base[:, 0] = np.clip(base[:, 0], -xmax, xmax)

        def ring(k, pr):
            return [B.v((base[k, 0] + nrm[k, 0] * a, base[k, 1] + nrm[k, 1] * a, zc + b * h)) for a, b in pr]

        def out_of(c, depth):
            """Away from the core line of the profile (or along the path at its ends)."""
            k = int(np.argmin((path[:, 0] - c.x) ** 2 + (path[:, 1] - c.y) ** 2))
            core = Vector((base[k, 0] + nrm[k, 0] * depth, base[k, 1] + nrm[k, 1] * depth, zc))
            d = c - core
            t = Vector((tan[k, 0], tan[k, 1], 0))
            along = d.dot(t)
            if k in (0, len(path) - 1) and abs(along) > 0.6 * (d - t * along).length:
                return t * along
            return d - t * along

        for pr, mat, depth in ((prof, 'chrome', 0.028), (strip, 'rubber', 0.064)):
            rows = [ring(k, pr) for k in range(len(path))]
            fs = B.quad_grid(rows, mat)
            B.orient(fs, lambda c, dp=depth: out_of(c, dp))
            B.orient(B.ngon(list(reversed(rows[0])), mat), lambda c: -Vector((tan[0, 0], tan[0, 1], 0)))
            B.orient(B.ngon(rows[-1], mat), lambda c: Vector((tan[-1, 0], tan[-1, 1], 0)))
        # overriders at x = +-OVERRIDER_X on the face
        for sx in (-1, 1):
            k = int(np.argmin(np.abs(path[:, 0] - sx * OVERRIDER_X) + (np.abs(path[:, 1] - y_face) > 0.1) * 9))
            t = Vector((tan[k, 0], tan[k, 1], 0))
            n = Vector((nrm[k, 0], nrm[k, 1], 0))
            dn = OVERRIDER[2]
            c = Vector((base[k, 0], base[k, 1], zc + 0.01)) + n * (0.072 - dn / 2)
            B.box(c, (OVERRIDER[0], OVERRIDER[1], dn), (t, Vector((0, 0, 1)), n), 'rubber', bevel=0.010)
        m['bumpers']['front' if front else 'rear'] = float(base[:, 1].max() + 0.072 if front else base[:, 1].min() - 0.072)

"""The coordinate frames of the site: WGS-84 -> LKS-92 -> the game frame (pure Python).

`lks(lat, lon)` is the transverse Mercator of LKS-92. `Frame` reads `frame` of `data/ground.json` (section 2d):
the game point (x, z) of the centre of the roof of house 16 and the unit vectors of +x and +z in (E, N).
`extract_ground.py` writes that frame; `extract_town.py` and `extract_town_ground.py` read it.
"""
import json, math, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GROUND_JSON = os.path.join(ROOT, 'data', 'ground.json')


def lks(lat, lon):
    """WGS-84 / GRS-80 latitude and longitude (degrees) -> LKS-92 (E, N): transverse Mercator, central meridian 24°,
    scale 0.9996, false easting 500000, false northing -6000000."""
    a, f = 6378137.0, 1 / 298.257222101
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    phi, lam = math.radians(lat), math.radians(lon - 24.0)
    n = a / math.sqrt(1 - e2 * math.sin(phi) ** 2)
    t, c, A = math.tan(phi) ** 2, ep2 * math.cos(phi) ** 2, lam * math.cos(phi)
    e4, e6 = e2 * e2, e2 ** 3
    m = a * ((1 - e2 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * phi - (3 * e2 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * math.sin(2 * phi)
             + (15 * e4 / 256 + 45 * e6 / 1024) * math.sin(4 * phi) - 35 * e6 / 3072 * math.sin(6 * phi))
    E = 500000 + 0.9996 * n * (A + (1 - t + c) * A ** 3 / 6 + (5 - 18 * t + t * t + 72 * c - 58 * ep2) * A ** 5 / 120)
    N = -6000000 + 0.9996 * (m + n * math.tan(phi) * (A * A / 2 + (5 - t + 9 * c + 4 * c * c) * A ** 4 / 24
                                                     + (61 - 58 * t + t * t + 600 * c - 330 * ep2) * A ** 6 / 720))
    return E, N


def wgs(E, N):
    """LKS-92 (E, N) -> WGS-84 (lat, lon), by Newton steps on `lks` (1e-9 m)."""
    lat, lon = 55.85, 26.48
    for _ in range(20):
        e, n = lks(lat, lon)
        e1, n1 = lks(lat + 1e-6, lon)
        e2, n2 = lks(lat, lon + 1e-6)
        a, b, c, d = (e1 - e) * 1e6, (e2 - e) * 1e6, (n1 - n) * 1e6, (n2 - n) * 1e6
        det = a * d - b * c
        dE, dN = E - e, N - n
        dlat, dlon = (dE * d - b * dN) / det, (a * dN - c * dE) / det
        lat, lon = lat + dlat, lon + dlon
        if abs(dlat) < 1e-12 and abs(dlon) < 1e-12:
            break
    return lat, lon


class Frame:
    """The game frame of `data/ground.json`: `to_game(E, N)` and `to_lks(x, z)`."""

    def __init__(self, path=GROUND_JSON):
        f = json.load(open(path, encoding='utf-8'))['frame']
        self.E, self.N, self.x, self.z = f['E'], f['N'], f['x'], f['z']
        self.ex, self.ez = tuple(f['ex']), tuple(f['ez'])

    def to_game(self, E, N):
        dE, dN = E - self.E, N - self.N
        return self.x + dE * self.ex[0] + dN * self.ex[1], self.z + dE * self.ez[0] + dN * self.ez[1]

    def to_lks(self, x, z):
        dx, dz = x - self.x, z - self.z
        return self.E + dx * self.ex[0] + dz * self.ez[0], self.N + dx * self.ex[1] + dz * self.ez[1]

    def wgs_to_game(self, lat, lon):
        return self.to_game(*lks(lat, lon))

    def game_to_wgs(self, x, z):
        return wgs(*self.to_lks(x, z))


# ---- plane geometry on (x, z) point lists (also used by extract_town.py, classify_town.py, build_town.py) ----

def signed_area(ring):
    a = 0.0
    for (x0, z0), (x1, z1) in zip(ring, ring[1:] + ring[:1]):
        a += x0 * z1 - x1 * z0
    return a / 2


def ccw(ring):
    """The ring with a positive signed area (and without a repeated last point)."""
    if len(ring) > 1 and ring[0] == ring[-1]:
        ring = ring[:-1]
    return ring if signed_area(ring) >= 0 else ring[::-1]


def inside(ring, x, z):
    hit = False
    for (ax, az), (bx, bz) in zip(ring, ring[1:] + ring[:1]):
        if (az > z) != (bz > z) and x < ax + (z - az) / (bz - az) * (bx - ax):
            hit = not hit
    return hit


def centroid(ring):
    a = cx = cz = 0.0
    for (x0, z0), (x1, z1) in zip(ring, ring[1:] + ring[:1]):
        w = x0 * z1 - x1 * z0
        a += w
        cx += (x0 + x1) * w
        cz += (z0 + z1) * w
    if abs(a) < 1e-9:
        return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
    return cx / (3 * a), cz / (3 * a)


def bbox(pts):
    xs, zs = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(zs), max(xs), max(zs)


def seg_dist(px, pz, ax, az, bx, bz):
    """Distance from the point to the segment, and the parameter t of the nearest point."""
    dx, dz = bx - ax, bz - az
    l2 = dx * dx + dz * dz
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (pz - az) * dz) / l2))
    return math.hypot(px - ax - t * dx, pz - az - t * dz), t


def ring_dist(ring, x, z, closed=True):
    """Distance from the point to the boundary of the ring (or to the open polyline)."""
    best = float('inf')
    pairs = zip(ring, ring[1:] + ring[:1]) if closed else zip(ring, ring[1:])
    for (ax, az), (bx, bz) in pairs:
        d, _ = seg_dist(x, z, ax, az, bx, bz)
        if d < best:
            best = d
    return best


def simplify(pts, tol, closed=True):
    """Douglas-Peucker. A closed ring keeps at least 3 points."""
    if len(pts) < 3:
        return pts
    if closed:
        # split at the point farthest from pts[0]
        far = max(range(1, len(pts)), key=lambda i: (pts[i][0] - pts[0][0]) ** 2 + (pts[i][1] - pts[0][1]) ** 2)
        a = simplify(pts[:far + 1], tol, False)
        b = simplify(pts[far:] + pts[:1], tol, False)
        out = a[:-1] + b[:-1]
        return out if len(out) >= 3 else pts
    ax, az = pts[0]
    bx, bz = pts[-1]
    worst, wi = -1.0, 0
    for i in range(1, len(pts) - 1):
        d, _ = seg_dist(pts[i][0], pts[i][1], ax, az, bx, bz)
        if d > worst:
            worst, wi = d, i
    if worst <= tol:
        return [pts[0], pts[-1]]
    return simplify(pts[:wi + 1], tol, False)[:-1] + simplify(pts[wi:], tol, False)


def segs_cross(a, b, c, d):
    def o(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)
    o1, o2, o3, o4 = o(a, b, c), o(a, b, d), o(c, d, a), o(c, d, b)
    return o1 != o2 and o3 != o4


def rect_ring(rect):
    x0, z0, x1, z1 = rect
    return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]


def ring_hits_rect(ring, rect):
    """True when the ring and the rectangle share a point (a vertex inside, or edges that cross)."""
    x0, z0, x1, z1 = rect
    bx0, bz0, bx1, bz1 = bbox(ring)
    if bx1 < x0 or bx0 > x1 or bz1 < z0 or bz0 > z1:
        return False
    for x, z in ring:
        if x0 <= x <= x1 and z0 <= z <= z1:
            return True
    rr = rect_ring(rect)
    for cx, cz in rr:
        if inside(ring, cx, cz):
            return True
    for a, b in zip(ring, ring[1:] + ring[:1]):
        for c, d in zip(rr, rr[1:] + rr[:1]):
            if segs_cross(a, b, c, d):
                return True
    return False


def rect_ring_dist(rect, ring):
    """The distance between the rectangle and the ring (0 when they share a point)."""
    if ring_hits_rect(ring, rect):
        return 0.0
    x0, z0, x1, z1 = rect
    best = float('inf')
    for x, z in ring:
        dx = max(x0 - x, 0, x - x1)
        dz = max(z0 - z, 0, z - z1)
        best = min(best, math.hypot(dx, dz))
    for cx, cz in rect_ring(rect):
        best = min(best, ring_dist(ring, cx, cz))
    return best


def grow(ring, d):
    """The convex or concave ring moved outward by d (each edge offset, neighbours intersected)."""
    ring = ccw(ring)
    n = len(ring)
    lines = []
    for i in range(n):
        (ax, az), (bx, bz) = ring[i], ring[(i + 1) % n]
        dx, dz = bx - ax, bz - az
        ln = math.hypot(dx, dz)
        nx, nz = dz / ln, -dx / ln            # outward normal of a CCW ring in (x, z)
        lines.append((ax + nx * d, az + nz * d, dx, dz))
    out = []
    for i in range(n):
        px, pz, ux, uz = lines[i - 1]
        qx, qz, vx, vz = lines[i]
        det = ux * vz - uz * vx
        if abs(det) < 1e-9:
            out.append((qx, qz))
            continue
        t = ((qx - px) * vz - (qz - pz) * vx) / det
        out.append((px + ux * t, pz + uz * t))
    return out


def min_rect(ring):
    """The minimum-area rectangle round the ring: (cx, cz, angle of the long side, long, short).
    The angle is in radians, measured from +x toward +z."""
    n = len(ring)
    best = None
    for k in range(n):
        ax, az = ring[k]
        bx, bz = ring[(k + 1) % n]
        dx, dz = bx - ax, bz - az
        ln = math.hypot(dx, dz)
        if ln < 1e-6:
            continue
        ux, uz = dx / ln, dz / ln
        us = [p[0] * ux + p[1] * uz for p in ring]
        vs = [-p[0] * uz + p[1] * ux for p in ring]
        u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)
        area = (u1 - u0) * (v1 - v0)
        if best is None or area < best[0]:
            best = (area, ux, uz, u0, u1, v0, v1)
    _, ux, uz, u0, u1, v0, v1 = best
    cu, cv = (u0 + u1) / 2, (v0 + v1) / 2
    cx, cz = cu * ux - cv * uz, cu * uz + cv * ux
    lu, lv = u1 - u0, v1 - v0
    if lu >= lv:
        return cx, cz, math.atan2(uz, ux), lu, lv
    return cx, cz, math.atan2(ux, -uz), lv, lu


class GridIndex:
    """Items by their bbox in cells of `cell` metres: `near(x0, z0, x1, z1)` gives the candidate items."""

    def __init__(self, cell=50.0):
        self.cell, self.cells = cell, {}

    def add(self, item, box):
        c = self.cell
        for i in range(int(math.floor(box[0] / c)), int(math.floor(box[2] / c)) + 1):
            for j in range(int(math.floor(box[1] / c)), int(math.floor(box[3] / c)) + 1):
                self.cells.setdefault((i, j), []).append(item)

    def near(self, x0, z0, x1=None, z1=None):
        if x1 is None:
            x1, z1 = x0, z0
        c = self.cell
        seen, out = set(), []
        for i in range(int(math.floor(x0 / c)), int(math.floor(x1 / c)) + 1):
            for j in range(int(math.floor(z0 / c)), int(math.floor(z1 / c)) + 1):
                for it in self.cells.get((i, j), ()):
                    if id(it) not in seen:
                        seen.add(id(it))
                        out.append(it)
        return out

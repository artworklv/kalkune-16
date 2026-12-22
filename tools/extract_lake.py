# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "scipy", "shapely>=2", "laspy", "pillow"]
# ///
"""The lake Mičurinieša ezers and the dachas of Mičurinietis round it (AGENTS.md section 2n). Writes data/lake.json.

    uv run tools/extract_lake.py [--lidar DIR] [--cadastre DIR] [--check out.png]

Sources: the airborne laser scan (LĢIA, CC BY 4.0: the water level, the shore, the reed belt, each tree top, the
height, the ridge and the slope of each roof), the parcels of the cadastre (VZD, data.gov.lv: the lines of the
fences), the footprints of town.json, Esri World Imagery (two dates; reference for the tables below: jetties, sand,
boats; and for the colour of each roof and the greenhouses), Google Street View of August 2026 (the kinds of the
fences and gates). Game frame (x, z) of tools/geo.py; heights `h` in metres above the ground, `level` absolute.
"""
import argparse, json, math, os, struct, sys, zipfile, zlib
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen

import laspy
import numpy as np
import shapely
from PIL import Image, ImageDraw
from scipy import ndimage as nd
from shapely.geometry import LineString, MultiPoint, Point, Polygon, box
from shapely.ops import linemerge, unary_union
from shapely.strtree import STRtree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import geo  # noqa: E402
import extract_town as town  # noqa: E402

F = geo.Frame()
BOX = (1650.0, -20.0, 2300.0, 455.0)            # x0, z0, x1, z1: the part of the territory with this detail
PAD = 30
X0, Z0, X1, Z1 = int(BOX[0]) - PAD, int(BOX[1]) - PAD, int(BOX[2]) + PAD, int(BOX[3]) + PAD
W, H = X1 - X0, Z1 - Z0
CENTRE = (2000, 230)                             # a point in the water
S = 5                                            # px per metre of the rectified image
CONIFER = (2.2, 2.0)                            # G/R and G/B of an evergreen crown in the image of April
rnd = lambda *p: zlib.crc32(':'.join(str(v) for v in p).encode()) / 2 ** 32

# ---- read from the two images (game metres) ---------------------------------------------------------------------
# jetties: (x, z) at the shore, (x, z) at the end, width
JETTIES = [((1751.0, 110.6), (1755.2, 105.0), 1.2), ((1736.8, 102.6), (1740.2, 98.0), 1.0), ((1706.4, 87.0), (1710.2, 83.6), 1.0),
           ((2033.4, 125.6), (2023.4, 139.8), 1.5), ((1983.0, 331.0), (1997.0, 321.6), 1.5), ((1959.4, 305.4), (1961.2, 299.8), 1.0),
           ((1971.0, 311.0), (1975.4, 307.0), 1.0), ((1919.8, 273.6), (1922.2, 268.6), 1.1), ((1860.6, 235.4), (1864.8, 232.4), 1.0),
           ((1896.2, 253.4), (1899.6, 250.0), 1.0), ((1935.4, 284.6), (1940.0, 280.6), 1.1), ((1847.0, 191.2), (1851.6, 190.6), 1.0)]
# bare sand: the beach and the spit on the north bank, the point in the south-west corner
SAND = [[(1779, 58), (1789, 49), (1800, 47), (1806, 50), (1822, 49.5), (1838, 47), (1848, 51), (1860, 55), (1870, 58.5), (1885, 66), (1882, 74), (1868, 69), (1856, 63.5), (1846, 60.5), (1838, 60), (1826, 62), (1812, 62), (1806, 68), (1797, 69), (1788, 65)],
        [(2196, 272), (2205, 276), (2218, 282), (2232, 290), (2238, 295), (2232, 296), (2217, 289), (2204, 285), (2194, 279)],
        [(2169, 346), (2173, 345), (2180, 358), (2184, 366), (2181, 370), (2175, 364), (2170, 356)]]
LAND = [[(1864, 58), (1874, 60), (1889, 62.5), (1882.5, 74.5), (1870, 70)]]      # filled after the laser scan (the spit)
POND = [(1846, 33), (1850, 31), (1856, 31.5), (1861, 36), (1863, 43), (1861, 48), (1856, 50), (1849, 45), (1845.5, 39)]
# willow scrub that stands in the water in front of the beach (leafless in spring, a green mat in summer)
FLOODED = [[(1805, 64), (1815, 60.5), (1836, 61), (1839, 72), (1830, 80), (1815, 82), (1804, 76)]]
# reed and sedge beds beyond the belt of the scan: (polygon, plants per m², kind)
BEDS = [([(1880, 74), (1896, 70), (1925, 82), (1948, 92), (1950, 98), (1925, 95), (1900, 91), (1884, 84)], 2.0, 'reed'),
        ([(2003, 120), (2014, 121), (2029, 128), (2024, 139), (2012, 134)], 2.2, 'sedge'),
        ([(1700, 32), (1716, 18), (1734, 33), (1754, 33), (1757, 46), (1740, 50), (1715, 49), (1704, 58)], 1.6, 'reed'),
        ([(2184, 371), (2192, 380), (2215, 378), (2236, 371), (2238, 379), (2212, 388), (2190, 392), (2180, 380)], 1.1, 'reed'),
        ([(1656, 214), (1668, 203), (1679, 195), (1722, 248), (1699, 262), (1680, 253), (1662, 238)], 1.4, 'reed')]
BOATS = [dict(x=1895.0, z=148.0, yaw=0.75, kind='rower'), dict(x=1764.6, z=35.0, yaw=1.1, kind='upturned'),
         dict(x=1998.4, z=325.4, yaw=2.2, kind='moored'), dict(x=2027.2, z=139.2, yaw=0.9, kind='moored'), dict(x=1921.0, z=267.0, yaw=0.5, kind='moored')]
BUOY = dict(x=1845.5, z=139.0)                   # the monitoring buoy of LHEI (Lakes Go Digital, 2026)
FLOATS = [(1761.0, 108.6), (1769.4, 106.8)]
LOGS = [((1984.0, 311.0), (1994.5, 320.5), 0.16), ((1987.5, 309.0), (1993.0, 316.0), 0.1), ((1889.0, 247.0), (1893.5, 243.5), 0.12), ((2030.0, 352.0), (2037.0, 358.5), 0.14)]
# the lines of the street (poles) and of the 2 x 20 kV line, read from the wires in the laser scan
STREET_LINES = [[(1705, 138), (1737, 160), (1790, 202), (1822, 232), (1862, 268), (1900, 301), (1941, 339), (1994, 394), (2032, 447)],
                [(1862, 300), (1835, 325), (1808, 353)], [(1845, 281), (1880, 318), (1907, 350), (1874, 398)],
                [(2199, 401), (2240, 385), (2297, 366)], [(2242, 302), (2297, 288)], [(1700, 0), (1745, 18), (1793, 38)],
                [(1700, 213), (1735, 250), (1768, 296), (1806, 350)]]
# each pylon: x, z, the top and the 3 pairs of wires (absolute heights of the scan; the pylons at the road are not in
# OpenStreetMap); the last pylon of each line is outside the box: heights as those of its neighbours
PYLONS = [[(1648.5, 290.0, 126.6, (117.5, 121.0, 124.6)), (1791.5, 383.5, 131.4, (119.0, 122.6, 126.4)), (2067.0, 571.0, 128.0, (115.5, 119.0, 122.8))],
          [(1660.5, 273.0, 126.2, (115.8, 119.3, 123.3)), (1847.0, 397.5, 129.6, (117.6, 121.3, 124.9)), (2084.0, 562.0, 128.0, (115.5, 119.0, 122.8))]]
SAGS = [(2.4, 9.1), (4.0, 5.9)]                  # m, of each span
# the fences and gates that the panoramas show: (x, z, radius) -> kind
SEEN = [((1956, 438), 14, 'slat'), ((1860, 417), 14, 'steel'), ((2060, 480), 40, 'board'), ((2030, 450), 14, 'hedge'), ((1801, 400), 22, 'mesh')]


BID = 90000                                     # the ids of the buildings outside the cadastre
MISSING = [(1834.5, 193.0, -.9, 8.5, 5.5)]      # (x, z, angle, long, short): in both images, not in the scan


def lidar(folder):
    ext = json.load(open(os.path.join(folder, 'extents.json')))
    cs = [F.to_lks(x, z) for x in (X0, X1) for z in (Z0, Z1)]
    e0, e1 = min(c[0] for c in cs), max(c[0] for c in cs)
    n0, n1 = min(c[1] for c in cs), max(c[1] for c in cs)
    out = []
    for url, b in ext.items():
        if not b or b[2] < e0 or b[0] > e1 or b[3] < n0 or b[1] > n1:
            continue
        l = laspy.read(os.path.join(folder, os.path.basename(url)))
        dE, dN = np.array(l.x) - F.E, np.array(l.y) - F.N
        x = F.x + dE * F.ex[0] + dN * F.ex[1]
        z = F.z + dE * F.ez[0] + dN * F.ez[1]
        m = (x > X0) & (x < X1) & (z > Z0) & (z < Z1)
        out.append(np.stack([x[m], z[m], np.array(l.z)[m], np.array(l.classification)[m]], 1))
    return np.concatenate(out)


def image(zoom, cache):
    """Esri World Imagery, rectified into the game frame at S px/m (reference only, not in git)."""
    n = 2 ** zoom
    def px(x, z):
        la, lo = F.game_to_wgs(x, z)
        return (lo + 180) / 360 * n * 256, (1 - math.asinh(math.tan(math.radians(la))) / math.pi) / 2 * n * 256
    g = [(x, z) for x in np.linspace(X0, X1, 6) for z in np.linspace(Z0, Z1, 6)]
    A = np.array([[1, x, z, x * z, x * x, z * z] for x, z in g])
    P = np.array([px(*p) for p in g])
    off = np.floor(P.min(0) / 256).astype(int)
    end = np.floor(P.max(0) / 256).astype(int) + 1
    C = np.linalg.lstsq(A, P - off * 256, rcond=None)[0]
    os.makedirs(cache, exist_ok=True)
    def tile(t):
        p = os.path.join(cache, f'{zoom}_{t[0]}_{t[1]}.jpg')
        for _ in range(4):
            if not os.path.exists(p) or os.path.getsize(p) < 500:
                u = f'https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{zoom}/{t[1]}/{t[0]}'
                open(p, 'wb').write(urlopen(Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=30).read())
            try:
                return t, np.array(Image.open(p).convert('RGB'))
            except OSError:
                os.remove(p)
        raise SystemExit(f'no tile {t}')
    ts = [(i, j) for i in range(off[0], end[0] + 1) for j in range(off[1], end[1] + 1)]
    big = np.zeros(((end[1] - off[1] + 1) * 256, (end[0] - off[0] + 1) * 256, 3), np.uint8)
    with ThreadPoolExecutor(8) as ex:
        for (i, j), a in ex.map(tile, ts):
            big[(j - off[1]) * 256:(j - off[1] + 1) * 256, (i - off[0]) * 256:(i - off[0] + 1) * 256] = a
    X, Z = np.meshgrid(X0 + (np.arange(W * S) + .5) / S, Z0 + (np.arange(H * S) + .5) / S)
    q = [np.ones_like(X), X, Z, X * Z, X * X, Z * Z]
    u, v = sum(c * a for c, a in zip(C[:, 0], q)), sum(c * a for c, a in zip(C[:, 1], q))
    return np.stack([nd.map_coordinates(big[..., c], [v, u], order=1) for c in range(3)], -1)


def parcels(folder):
    out = {}
    for f in sorted(os.listdir(folder)):
        if not f.endswith('.zip'):
            continue
        z = zipfile.ZipFile(os.path.join(folder, f))
        cs = [F.to_lks(x, y) for x in (X0, X1) for y in (Z0, Z1)]
        for n in z.namelist():
            if not n.endswith('KKParcel.shp'):
                continue
            shp = z.read(n)
            E0, N0, E1, N1 = struct.unpack_from('<4d', shp, 36)
            if E1 < min(c[0] for c in cs) or E0 > max(c[0] for c in cs) or N1 < min(c[1] for c in cs) or N0 > max(c[1] for c in cs):
                continue
            for rings, row in zip(town.shp_polys(shp), town.dbf_rows(z.read(n[:-4] + '.dbf'))):
                if not rings or row is None:
                    continue
                p = Polygon([F.to_game(e, nn) for e, nn in rings[0]]).buffer(0)
                if p.intersects(box(X0, Z0, X1, Z1)):
                    out[row['CODE']] = p
    return out


def raster(poly):
    """The 1 m cells whose centre is in the polygon."""
    im = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(im)
    for p in getattr(poly, 'geoms', [poly]):
        if p.geom_type == 'Polygon' and not p.is_empty:
            d.polygon([(x - X0 - .5, z - Z0 - .5) for x, z in p.exterior.coords], fill=1)
            for r in p.interiors:
                d.polygon([(x - X0 - .5, z - Z0 - .5) for x, z in r.coords], fill=0)
    return np.array(im).astype(bool)


def vectorise(mask, smooth=1.2, tol=0.18):
    """Polygons of a cell mask: the union of its cells, rounded."""
    boxes = []
    for r in range(H):
        row = np.flatnonzero(np.diff(np.concatenate(([0], mask[r].astype(int), [0]))))
        boxes += [box(X0 + a, Z0 + r, X0 + b, Z0 + r + 1) for a, b in zip(row[::2], row[1::2])]
    u = unary_union(boxes)
    return u.buffer(smooth, join_style=1).buffer(-2 * smooth, join_style=1).buffer(smooth, join_style=1).simplify(tol)


def turned(cx, cz, ang, lo, sh):
    """The corners of a rectangle with its long side at the angle `ang`."""
    ca, sa = math.cos(ang), math.sin(ang)
    return [(cx + u * ca - v * sa, cz + u * sa + v * ca) for u, v in ((-lo / 2, -sh / 2), (lo / 2, -sh / 2), (lo / 2, sh / 2), (-lo / 2, sh / 2))]


def round_ring(p, times=2):
    """Chaikin: the corners of the 1 m cells become a curve."""
    for _ in range(times):
        p = [q for a, b in zip(p, p[1:] + p[:1]) for q in ((a[0] * .75 + b[0] * .25, a[1] * .75 + b[1] * .25), (a[0] * .25 + b[0] * .75, a[1] * .25 + b[1] * .75))]
    return p


ring = lambda p: [[round(x, 2), round(z, 2)] for x, z in list(p.exterior.coords)[:-1]]
polys = lambda g: [p for p in getattr(g, 'geoms', [g]) if p.geom_type == 'Polygon' and not p.is_empty]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lidar', default=os.path.join(ROOT, 'data', 'lidar'))
    ap.add_argument('--cadastre', default=os.path.join(ROOT, 'data', 'town', 'cadastre'))
    ap.add_argument('--check')
    o = ap.parse_args()
    T = json.load(open(os.path.join(ROOT, 'data', 'town', 'town.json'), encoding='utf-8'))
    a = lidar(o.lidar)
    lots = parcels(o.cadastre)
    cache = os.path.join(ROOT, 'data', 'lake', 'esri')
    summer, spring = image(20, cache), image(18, cache)
    print(f'{len(a)} points, {len(lots)} parcels')

    # ---- rasters of 1 m: the ground, the highest and the lowest return
    near = np.hypot(a[:, 0] - CENTRE[0], a[:, 1] - CENTRE[1]) < 40
    level = round(float(np.median(a[near, 2])), 2)
    ix, iz = (a[:, 0] - X0).astype(int), (a[:, 1] - Z0).astype(int)
    c = a[:, 3]
    def grid(m, f, init):
        g = np.full((H, W), init)
        f.at(g, (iz[m], ix[m]), a[m, 2])
        return g
    top = grid(c != 7, np.maximum, -99.0)
    low = grid(c != 7, np.minimum, 999.0)
    gr = grid(c == 2, np.minimum, 999.0)
    bad = gr > 900
    ground = gr[tuple(nd.distance_transform_edt(bad, return_distances=False, return_indices=True))]
    ground = nd.gaussian_filter(np.where(bad, np.maximum(ground, level - .2), ground), 0.8)

    # ---- the water: open cells joined to the centre, and the reed belt at the water level round them
    empty = top < 0
    wet = nd.binary_opening(empty | (top < level + .18))
    lab, _ = nd.label(wet)
    water = lab == lab[CENTRE[1] - Z0, CENTRE[0] - X0]
    marsh = (top > level + .1) & (top < level + 3.2) & (low < level + .3) & ~empty
    belt = marsh & nd.binary_dilation(water, iterations=9)
    lab, n = nd.label(belt, np.ones((3, 3)))                         # a bird or a wave is not a reed bed
    belt &= np.isin(lab, 1 + np.flatnonzero(nd.sum_labels(belt, lab, range(1, n + 1)) >= 9))
    lab, n = nd.label(nd.binary_closing(belt | water, iterations=1))
    body = nd.binary_fill_holes(lab == lab[CENTRE[1] - Z0, CENTRE[0] - X0])
    lake = max(polys(vectorise(body)), key=lambda p: p.area)
    lake = max(polys(lake.difference(unary_union([Polygon(p) for p in LAND]))), key=lambda p: p.area)
    lake = Polygon(round_ring(list(lake.exterior.coords)[:-1])).buffer(0).simplify(.07)
    # a jetty starts where its line comes into the water, and goes at least 3 m over it (the shore under the trees is
    # known to 1-3 m, the images are off by as much)
    def foot(p, q, w):
        L = math.dist(p, q)
        u = (q[0] - p[0]) / L, (q[1] - p[1]) / L
        at = lambda s: (p[0] + u[0] * s, p[1] + u[1] * s)
        s = L
        if lake.contains(Point(q)):
            while s > -8 and lake.contains(Point(at(s))):
                s -= .1
        else:
            while s < L + 8 and not lake.contains(Point(at(s))):
                s += .1
        return tuple(round(v, 2) for v in at(s)), tuple(round(v, 2) for v in at(max(L, s + 3))), w
    jetties = [foot(*j) for j in JETTIES]
    pond = Polygon(POND).buffer(1).buffer(-1).simplify(.1)
    inlake = raster(lake)
    print(f'level {level}, lake {lake.area:.0f} m², shore {lake.length:.0f} m')

    # ---- the buildings that the cadastre does not have: clusters of roof points of the scan outside its footprints
    known = [Polygon(b['pts']).buffer(0) for b in T['buildings'] if X0 < b['pts'][0][0] < X1 and Z0 < b['pts'][0][1] < Z1]
    extra = np.zeros((H, W), bool)
    extra[iz[c == 6], ix[c == 6]] = True
    extra = nd.binary_opening(extra & ~raster(unary_union([p.buffer(1.0) for p in known])), iterations=1)
    lab, n = nd.label(extra)
    more = []
    for sl, i in zip(nd.find_objects(lab), range(1, n + 1)):
        yy, xx = np.nonzero(lab[sl] == i)
        if len(xx) < 9:
            continue
        cx, cz, ang, lo, sh = geo.min_rect([(p[0], p[1]) for p in MultiPoint([(X0 + sl[1].start + u + du, Z0 + sl[0].start + v + dv) for u, v in zip(xx, yy) for du in (0, 1) for dv in (0, 1)]).convex_hull.exterior.coords[:-1]])
        if sh < 2 or lo > 24 or len(xx) < .5 * lo * sh or not (BOX[0] < cx < BOX[2] and BOX[1] < cz < BOX[3]):
            continue
        more.append(dict(id=BID + len(more), pts=turned(cx, cz, ang, lo, sh), type='shed' if lo * sh < 26 else 'house'))
    for x, z, ang, lo, sh in MISSING:
        if not any(Polygon(b['pts']).distance(Point(x, z)) < 2 for b in more + [dict(pts=list(p.exterior.coords)) for p in known]):
            more.append(dict(id=BID + len(more), pts=turned(x, z, ang, lo, sh), type='house'))
    T['buildings'] += more

    # ---- the reeds: plants from the belt of the scan and from BEDS (x, z, height, kind)
    KINDS = ['reed', 'cattail', 'sedge']
    rng = np.random.default_rng(16)
    beds = [(Polygon(p), d, k) for p, d, k in BEDS]
    reeds, cell = [], {}
    sandy = unary_union([Polygon(p) for p in SAND] + [LineString([p, q]).buffer(w / 2 + .5) for p, q, w in jetties])
    blds = [Polygon(b['pts']).buffer(0) for b in T['buildings'] if X0 < b['pts'][0][0] < X1 and Z0 < b['pts'][0][1] < Z1]
    walls = unary_union([b.buffer(.6) for b in blds])
    street = unary_union([LineString(r['pts']).buffer(r['width'] / 2 + .3) for r in T['roads'] if len(r['pts']) > 1 and LineString(r['pts']).intersects(box(X0, Z0, X1, Z1))])
    hard = unary_union([sandy, walls, street])
    shapely.prepare(hard)
    def plant(x, z, h, k, gap):
        if not (BOX[0] < x < BOX[2] and BOX[1] < z < BOX[3]) or hard.contains(Point(x, z)):
            return
        q = (int(x), int(z))
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for u, v in cell.get((q[0] + i, q[1] + j), ()):
                    if (u - x) ** 2 + (v - z) ** 2 < gap * gap:
                        return
        cell.setdefault(q, []).append((x, z))
        reeds.append([round(x, 2), round(z, 2), round(h, 2), KINDS.index(k)])
    for r, col in zip(*np.nonzero(belt)):
        h = float(top[r, col] - level)
        for _ in range(3):
            x, z = X0 + col + rng.random(), Z0 + r + rng.random()
            patch = rnd(int(x // 9), int(z // 9), 'bed')
            k = 'sedge' if h < .7 else 'cattail' if patch < .22 else 'reed'
            plant(x, z, min(2.6, max(h, 1.0 if k != 'sedge' else .5)) * rng.uniform(.85, 1.15), k, .5)
    for p, d, k in beds:
        bx = p.bounds
        for _ in range(int((bx[2] - bx[0]) * (bx[3] - bx[1]) * d)):
            x, z = rng.uniform(bx[0], bx[2]), rng.uniform(bx[1], bx[3])
            if p.contains(Point(x, z)):
                kk = k if rng.random() < .85 else 'cattail'
                plant(x, z, (rng.uniform(1.5, 2.4) if kk != 'sedge' else rng.uniform(.5, .9)), kk, .5)

    # ---- the trees: the tops of the canopy
    veg = np.isin(c, [3, 4, 5])
    chm = np.maximum(grid(veg, np.maximum, -99.0) - ground, 0)
    house = raster(unary_union([b.buffer(.8) for b in blds]))
    wires = np.zeros((H, W), bool)
    for ln in STREET_LINES + [[p[:2] for p in line] for line in PYLONS]:
        wires |= raster(LineString(ln).buffer(1.6))
    dense = nd.uniform_filter((chm > 2.2).astype(float), 3)
    chm[(house | (wires & (dense < .5)))] = 0
    soft = nd.gaussian_filter(chm, .7)
    peak = (soft == nd.maximum_filter(soft, 3)) & (chm > 2.4) & (dense > .3)
    tops = sorted(((float(nd.maximum_filter(chm, 3)[r, q]), X0 + q + .5, Z0 + r + .5) for r, q in zip(*np.nonzero(peak))), reverse=True)
    blur = nd.uniform_filter(spring.astype(float), (9, 9, 1))
    trees, tc = [], {}
    ways_ = unary_union([LineString([(p[0] * 1.6 - q[0] * .6, p[1] * 1.6 - q[1] * .6), q]).buffer(w / 2 + 1.0) for p, q, w in jetties])
    blocked = unary_union([walls, street, lake.buffer(-1.2), pond, ways_])
    shapely.prepare(blocked)
    for h, x, z in tops:
        if not (BOX[0] < x < BOX[2] and BOX[1] < z < BOX[3]) or blocked.contains(Point(x, z)):
            continue
        if h > 5 and dense[int(z - Z0), int(x - X0)] < .75:          # a wire or a pole
            continue
        gap = max(2.0, .2 * h)
        q = (int(x // 6), int(z // 6))
        if any((u - x) ** 2 + (v - z) ** 2 < gap * gap for i in (-1, 0, 1) for j in (-1, 0, 1) for u, v in tc.get((q[0] + i, q[1] + j), ())):
            continue
        tc.setdefault(q, []).append((x, z))
        R, G, B = blur[int((z - Z0) * S), int((x - X0) * S)]
        shore = lake.exterior.distance(Point(x, z))
        r = rnd(round(x), round(z), 'kind')
        if G > R * CONIFER[0] and G > B * CONIFER[1] and h > 4:       # green in the spring image: an evergreen
            k = 'spruce' if r < .75 else 'pine'
        elif shore < 7:
            k = 'willow' if r < .62 or h < 7 else 'birch' if r < .8 else 'linden'
        elif h < 5.5:
            k = 'rowan' if r < .3 else 'willow' if r < .55 else 'birch' if r < .8 else 'lilac' if h < 4 else 'maple'
        elif z < 200 and x > 1840:                                   # the wood between the lake and the railway
            k = 'linden' if r < .38 else 'birch' if r < .74 else 'willow' if r < .92 else 'maple'
        else:
            k = 'birch' if r < .35 else 'maple' if r < .65 else 'linden' if r < .9 else 'rowan'
        trees.append([round(x, 1), round(z, 1), round(h, 1), k])
    for p in FLOODED:
        P = Polygon(p)
        b = P.bounds
        for _ in range(int(P.area / 7)):
            x, z = rng.uniform(b[0], b[2]), rng.uniform(b[1], b[3])
            if P.contains(Point(x, z)):
                trees.append([round(x, 1), round(z, 1), round(rng.uniform(2.4, 4.2), 1), 'willow'])

    # ---- the houses: the roof from the scan, its colour from the image
    PAL = dict(red=(170, 70, 75), brown=(110, 80, 75), slate=(140, 140, 138), dark=(80, 85, 92), green=(110, 145, 130), blue=(120, 155, 180), light=(205, 205, 200))
    roofs = {}
    b6 = a[(c != 7) & (c != 2) & (c != 14)]
    order = np.argsort(b6[:, 0])
    b6 = b6[order]
    for b in T['buildings']:
        P = Polygon(b['pts']).buffer(0)
        cx, cz = P.centroid.coords[0]
        if not (BOX[0] < cx < BOX[2] and BOX[1] < cz < BOX[3]):
            continue
        x0, z0, x1, z1 = P.bounds
        s = b6[np.searchsorted(b6[:, 0], x0):np.searchsorted(b6[:, 0], x1)]
        s = s[(s[:, 1] > z0) & (s[:, 1] < z1)]
        s = s[[P.contains(Point(p)) for p in s[:, :2]]] if len(s) else s
        g = float(ground[min(H - 1, max(0, int(cz - Z0))), min(W - 1, max(0, int(cx - X0)))])
        d = dict(ground=round(g, 2))
        if len(s) > 12:
            h = s[:, 2] - g
            keep = (h > 1.6) & (h < np.percentile(h, 60) + 3.5)
            s, h = s[keep], h[keep]
        if len(s) > 12:
            _, _, ang, lo, sh = geo.min_rect([tuple(p) for p in P.exterior.coords[:-1]])
            rcx, rcz = geo.min_rect([tuple(p) for p in P.exterior.coords[:-1]])[:2]
            u = (s[:, 0] - rcx) * math.cos(ang) + (s[:, 1] - rcz) * math.sin(ang)
            v = -(s[:, 0] - rcx) * math.sin(ang) + (s[:, 1] - rcz) * math.cos(ang)
            fits = []
            for name, base in (('long', np.abs(v)), ('short', np.abs(u)), ('mono_v', v), ('mono_u', u), ('flat', np.zeros(len(u)))):
                M = np.stack([np.ones(len(u)), base], 1)
                k, *_ = np.linalg.lstsq(M, h, rcond=None)
                r = h - M @ k
                w_ = np.abs(r) < np.percentile(np.abs(r), 85) + 1e-6
                if w_.sum() > 6:
                    k, *_ = np.linalg.lstsq(M[w_], h[w_], rcond=None)
                fits.append((float(np.median(np.abs(h - M @ k))), name, float(k[0]), float(k[1])))
            best = min(fits, key=lambda f: f[0] + (.05 if f[1].startswith('mono') else 0) + (0 if f[1] != 'flat' else -.02))
            kind, k0, k1 = best[1], best[2], best[3]
            if kind in ('long', 'short') and k1 > -.12:
                kind = 'flat'
            half = {'long': sh / 2, 'short': lo / 2, 'mono_v': sh / 2, 'mono_u': lo / 2}.get(kind, 0)
            if kind in ('long', 'short'):
                d.update(roof=kind, ridge=round(k0, 2), eave=round(max(1.9, k0 + k1 * half), 2))
            elif kind.startswith('mono'):
                d.update(roof=kind, ridge=round(k0 + abs(k1) * half, 2), eave=round(max(1.8, k0 - abs(k1) * half), 2), sign=1 if k1 > 0 else -1)
            else:
                hh = round(float(np.median(h)), 2)
                d.update(roof='flat', ridge=hh, eave=hh)
        win = (slice(max(0, int((z0 - Z0) * S)), int((z1 - Z0) * S)), slice(max(0, int((x0 - X0) * S)), int((x1 - X0) * S)))
        summer_, spring_ = summer[win].reshape(-1, 3), spring[win].reshape(-1, 3)
        px = summer_.astype(float)
        yy, xx = np.mgrid[max(0, int((z0 - Z0) * S)):int((z1 - Z0) * S), max(0, int((x0 - X0) * S)):int((x1 - X0) * S)]
        inn = np.array([P.contains(Point(X0 + p / S, Z0 + q / S)) for p, q in zip(xx.ravel(), yy.ravel())])
        if inn.sum() > 20:
            px = px[inn]
            lum = px.sum(1)
            px = np.median(px[lum > np.percentile(lum, 45)], 0)
            red = np.concatenate([q_[inn] for q_ in (summer_, spring_)]).astype(float)
            chroma = lambda q: np.array(q) - np.mean(q)
            red = float(np.mean((red[:, 0] > red[:, 1] + 28) & (red[:, 0] > red[:, 2] + 18)))
            d['rgb'] = [int(v) for v in px]
            d['tone'] = min(PAL, key=lambda n_: np.abs(chroma(PAL[n_]) - chroma(px)).sum() * 1.6 + abs(np.mean(PAL[n_]) - px.mean()) * .6)
            if red > .16:
                d['tone'] = 'red'
        roofs[b['id']] = d

    # ---- greenhouses: bright, colourless, long shapes outside the footprints
    lum = summer.mean(2)
    white = (lum > 178) & (np.ptp(summer, axis=2) < 42)
    big = np.kron(house | raster(street.buffer(1.0)) | raster(sandy.buffer(3)), np.ones((S, S), bool)).astype(bool)
    white &= ~big
    lab, n = nd.label(nd.binary_closing(white, iterations=2))
    green = []
    lotland = unary_union([p for p in lots.values() if p.area < 3000])
    shapely.prepare(lotland)
    for sl, i in zip(nd.find_objects(lab), range(1, n + 1)):
        yy, xx = np.nonzero(lab[sl] == i)
        if not 90 < len(xx) < 1400:
            continue
        P = MultiPoint([(X0 + (sl[1].start + p) / S, Z0 + (sl[0].start + q) / S) for p, q in zip(xx, yy)])
        cx, cz, ang, lo, sh = geo.min_rect([tuple(p) for p in P.convex_hull.exterior.coords[:-1]])
        if lo < 3.5 or lo > 13 or lo / max(sh, .5) < 1.9 or len(xx) / S / S < .55 * lo * sh or not lotland.contains(Point(cx, cz)):
            continue
        if not (BOX[0] < cx < BOX[2] and BOX[1] < cz < BOX[3]):
            continue
        green.append([round(cx, 2), round(cz, 2), round(ang, 3), round(min(lo, 8), 1), round(min(3.0, max(2.2, sh * 1.35)), 1)])

    # ---- garden beds: dark bare soil in the summer image, inside the lots
    sm = nd.uniform_filter(summer.astype(float), (5, 5, 1))
    R, G, B = sm[..., 0], sm[..., 1], sm[..., 2]
    soil = (G - R < 5) & (sm.mean(2) > 48) & (sm.mean(2) < 112) & (R > B - 6) & ~big
    soil = nd.binary_opening(soil, iterations=2)
    lab, n = nd.label(soil)
    beds_, no_bed = [], unary_union([walls, street, lake.buffer(3)])
    for sl, i in zip(nd.find_objects(lab), range(1, n + 1)):
        yy, xx = np.nonzero(lab[sl] == i)
        if not 12 * S * S < len(xx) < 260 * S * S:
            continue
        pts = [(X0 + (sl[1].start + p) / S, Z0 + (sl[0].start + q) / S) for p, q in zip(xx[::5], yy[::5])]
        hull = MultiPoint(pts).convex_hull
        if hull.geom_type != 'Polygon':
            continue
        cx, cz, ang, lo, sh = geo.min_rect([tuple(p) for p in hull.exterior.coords[:-1]])
        if len(xx) / S / S < .55 * lo * sh or sh < 2:
            continue
        R_ = Polygon(turned(cx, cz, ang, lo * .92, sh * .92))
        if lotland.contains(R_.centroid) and not R_.intersects(no_bed):
            beds_.append(ring(R_))

    # ---- the fences: the borders of the garden lots
    lot = {k: p for k, p in lots.items() if 120 < p.area < 3000 and box(*BOX).contains(p.centroid) and not (p.area / (p.length ** 2 / 16) < .28)}
    has = {k: any(p.contains(b.centroid) for b in blds) for k, p in lot.items()}
    lot = {k: p for k, p in lot.items() if has[k] or p.area < 1300}
    keep_out = unary_union([lake.buffer(2.5), unary_union([Polygon(p).buffer(1.5) for p in SAND]), street.buffer(.35), pond.buffer(2), unary_union([b.buffer(.25) for b in blds]),
                           unary_union([LineString([p, q]).buffer(3.0) for p, q, w in jetties])])
    lines = linemerge(unary_union([p.exterior.simplify(.25) for p in lot.values()]))
    fences, codes = [], sorted(lot)
    idx = STRtree([lot[k] for k in codes])
    lowveg = (chm > .9) & (chm < 4)
    for ln in getattr(lines, 'geoms', [lines]):
        rest = ln.difference(keep_out).intersection(box(*BOX))
        for part in getattr(rest, 'geoms', [rest]):
            if part.geom_type != 'LineString' or part.length < 1.2:
                continue
            m = part.interpolate(.5, normalized=True)
            sides = sorted(codes[i] for i in idx.query(m.buffer(1.0)) if lot[codes[i]].distance(m) < .6)
            n_ = int(part.length) + 1
            veg_ = np.mean([lowveg[max(0, int(q.y - Z0) - 1):int(q.y - Z0) + 2, max(0, int(q.x - X0) - 1):int(q.x - X0) + 2].any() for q in (part.interpolate(t) for t in np.linspace(0, part.length, n_))])
            front = len(sides) < 2
            r = rnd(sides[0] if sides else round(m.x), 'fence')
            if front:
                kind = 'hedge' if veg_ > .75 and r < .5 else 'mesh' if r < .42 else 'picket' if r < .62 else 'board' if r < .8 else 'sheet' if r < .92 else 'mesh'
            else:
                kind = 'none' if rnd(round(m.x), round(m.y), 'gap') < .16 else 'hedge' if veg_ > .85 and r < .3 else 'mesh'
            for (sx, sz), rad, kd in SEEN:
                if front and part.distance(Point(sx, sz)) < rad:
                    kind = kd if kd not in ('steel', 'slat') else 'mesh'
            if kind == 'none':
                continue
            d = dict(kind=kind, pts=[[round(x, 2), round(z, 2)] for x, z in part.coords], seed=int(r * 1e6))
            # one gate in the longest front of each lot, at the street
            if front and sides and part.length > 7 and street.distance(m) < 7:
                d['lot'] = sides[0]
            fences.append(d)
    best = {}
    for f in fences:
        if 'lot' in f:
            L = LineString(f['pts']).length
            if L > best.get(f['lot'], (0,))[0]:
                best[f['lot']] = (L, f)
    for k, (L, f) in best.items():
        q = LineString(f['pts']).interpolate(L * (.25 + .5 * rnd(k, 'gate')))
        style = 'steel' if rnd(k, 'gs') < .45 else 'slat'
        for (sx, sz), rad, kd in SEEN:
            if kd in ('steel', 'slat') and q.distance(Point(sx, sz)) < rad + 12:
                style = kd
        f['gate'] = dict(s=round(L * (.25 + .5 * rnd(k, 'gate')), 2), w=3.2 if L > 14 else 1.1, style=style)
    for f in fences:
        f.pop('lot', None)

    # ---- the invisible wall on the shore (owner: the water cannot be entered), open at the jetties and along their edges
    def deck(p, q, w):                           # from 1.5 m on the bank (build_lake.py: the deck starts 1 m on it)
        L = math.dist(p, q)
        return LineString([(p[0] - (q[0] - p[0]) / L * 1.5, p[1] - (q[1] - p[1]) / L * 1.5), q]).buffer(w / 2 - .06, cap_style='flat')
    decks = unary_union([deck(*j) for j in jetties])
    wall = [ring(p) for p in polys(lake.simplify(.15).difference(decks).buffer(0)) if p.area > 60]
    out = dict(
        about='tools/extract_lake.py', name='Mičurinieša ezers', box=list(BOX), id=23738147, level=level, ring=ring(lake),
        pond=dict(ring=ring(pond), level=round(float(np.median([ground[int(z - Z0), int(x - X0)] for x, z in POND])) - .55, 2)),
        sand=SAND, land=LAND, beds=beds_, reedKinds=KINDS, reeds=reeds, trees=trees, roofs=roofs, green=green, more=[dict(b, pts=[[round(x, 2), round(z, 2)] for x, z in b['pts']]) for b in more], fences=fences,
        jetties=[dict(a=list(p), b=list(q), w=w) for p, q, w in jetties], lots=[ring(p.simplify(.3)) for p in lot.values()], boats=BOATS, buoy=BUOY, floats=FLOATS,
        logs=[dict(a=list(p), b=list(q), r=r) for p, q, r in LOGS], lines=STREET_LINES, pylons=PYLONS, sags=SAGS, wall=wall)
    path = os.path.join(ROOT, 'data', 'lake.json')
    json.dump(out, open(path, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    from collections import Counter
    print(f'{os.path.getsize(path) // 1024} KiB: {len(reeds)} reeds {Counter(KINDS[r[3]] for r in reeds)}, {len(trees)} trees {Counter(t[3] for t in trees)}')
    print('buildings outside the cadastre', len(more))
    print('roofs', len(roofs), Counter(r.get('roof') for r in roofs.values()), Counter(r.get('tone') for r in roofs.values()))
    fl = Counter()
    for f in fences:
        fl[f['kind']] += round(LineString(f['pts']).length)
    print(f'lots {len(lot)}, fences (m) {dict(fl)}, gates {sum("gate" in f for f in fences)}, greenhouses {len(green)}, beds {len(beds_)}')
    if o.check:
        im = Image.fromarray((np.clip(spring.astype(float) * 1.3, 0, 255)).astype(np.uint8)).resize((W * 4, H * 4))
        d = ImageDraw.Draw(im, 'RGBA')
        q = lambda p: [((x - X0) * 4, (z - Z0) * 4) for x, z in p]
        d.polygon(q(ring(lake)), fill=(40, 120, 200, 90), outline=(90, 200, 255, 255))
        d.polygon(q(ring(pond)), fill=(40, 120, 200, 90), outline=(90, 200, 255, 255))
        for p in SAND: d.polygon(q(p), fill=(255, 220, 120, 90), outline=(255, 220, 120))
        for p in beds_: d.polygon(q(p), fill=(110, 60, 20, 170))
        for x, z, h, k in reeds: d.point(q([(x, z)]), fill=((255, 215, 60), (255, 140, 40), (190, 255, 90))[k])
        TC = dict(spruce=(0, 255, 120), pine=(0, 200, 90), willow=(200, 255, 120), birch=(255, 255, 255), linden=(120, 220, 60), maple=(255, 170, 60), rowan=(255, 90, 90), lilac=(220, 120, 255))
        for x, z, h, k in trees:
            (u, v), r = q([(x, z)])[0], h * .5
            d.ellipse((u - r, v - r, u + r, v + r), outline=TC[k])
        FC = dict(mesh=(190, 190, 255), picket=(255, 160, 60), board=(255, 90, 40), sheet=(255, 60, 160), hedge=(60, 255, 60))
        for f in fences: d.line(q(f['pts']), fill=FC[f['kind']], width=2)
        for b in T['buildings']:
            if b['id'] in roofs: d.polygon(q(b['pts']), outline=(0, 255, 255))
        for cx, cz, ang, lo, sh in green: d.polygon(q(turned(cx, cz, ang, lo, sh)), fill=(255, 255, 255, 220), outline=(255, 0, 255))
        for p, r, w in jetties: d.line(q([p, r]), fill=(255, 0, 0), width=4)
        im.save(o.check)


if __name__ == '__main__':
    main()

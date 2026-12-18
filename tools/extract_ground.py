#!/usr/bin/env python3
"""Reads the airborne laser scan of the site and writes the ground of the site in the game frame.

Source: the laser scan of Latvia by LĢIA (2013–2019, at least 4 points per m², classified, licence CC BY 4.0). The
tile list is https://s3.storage.pub.lvdc.gov.lv/lgia-opendata/las/LGIA_OpenData_las_saites.txt. A tile is 1 × 1 km
in LKS-92 (EPSG:3059). The heights are normal heights of LAS-2000.5, in metres. The script downloads the tiles of
TILES to data/lidar/ (not in git) on the first run.

The frame of the game (AGENTS.md, section 1): x along house 16 from the end of section A, z = plan y from the entrance
facade. The script finds it from the scan itself. The building points (class 6) of house 16 (the footprint of
OpenStreetMap, 4 m wider) give the smallest rectangle round the roof and the balconies: its long axis is the game x,
its centre is the game point (32, 4.9). The balconies on the two long facades are about equal, thus the centre of the
rectangle is the middle of the house depth. +x points to the south end (section D), +z points west (the entrance
facade looks east, AGENTS.md, section 2b).

Output:
  data/ground.json   the grid (x0, z0, cell, nx, nz), `base`, the frame, the sources
  data/ground.bin    nx × nz heights, int16 little-endian, mm above `base`, one row of nx values for each z
A grid node has the mean of the ground points (class 2) within 0.5 m. Nodes without points (houses, dense bushes)
get a smooth fill from the nodes round them. Then a binomial filter (1 4 6 4 1) removes the noise of the scan.
The build (blender/build_site.py) makes the ground of the game from these heights and puts the houses on it.

Run:  python3 tools/extract_ground.py
"""
import json, math, os, struct, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIDAR = os.path.join(ROOT, 'data', 'lidar')
OSM = os.path.join(ROOT, 'data', 'k18', 'osm_buildings.json')
OUT_JSON = os.path.join(ROOT, 'data', 'ground.json')
OUT_BIN = os.path.join(ROOT, 'data', 'ground.bin')
URL = 'https://s3.storage.pub.lvdc.gov.lv/lgia-opendata/las/{sheet}/{name}.las'
# The tiles under the site: 655000..656000 E with 191000..192000 N (the houses) and 192000..193000 N.
TILES = ['2443-42-21', '2443-42-31']

# The grid: the ground of the site (build_site.py GROUND: -240..304, -240..240) and 4 m round it.
X0, Z0, CELL, NX, NZ = -244.0, -244.0, 1.0, 553, 489
CENTRE = (32.0, 4.9)          # the game point of the centre of the roof rectangle of house 16
GROUND, BUILDING = 2, 6       # LAS classes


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


def fetch(name):
    path = os.path.join(LIDAR, name + '.las')
    if not os.path.exists(path):
        os.makedirs(LIDAR, exist_ok=True)
        url = URL.format(sheet=name.split('-')[0], name=name)
        print('download', url)
        urllib.request.urlretrieve(url, path + '.part')
        os.replace(path + '.part', path)
    return path


def points(path, classes, box):
    """(E, N, height, class) of the points of these classes inside box (E0, N0, E1, N1). LAS point formats 0..5."""
    with open(path, 'rb') as fh:
        data = fh.read()
    offset = struct.unpack_from('<I', data, 96)[0]
    fmt, size = data[104] & 0x3f, struct.unpack_from('<H', data, 105)[0]
    count = struct.unpack_from('<I', data, 107)[0] or struct.unpack_from('<Q', data, 247)[0]
    sx, sy, sz, ox, oy, oz = struct.unpack_from('<6d', data, 131)
    if fmt > 5:
        sys.exit(f'{path}: point format {fmt} is not supported')
    E0, N0, E1, N1 = box
    out = []
    for x, y, z, c in struct.iter_unpack(f'<3i3xB{size - 16}x', memoryview(data)[offset:offset + count * size]):
        c &= 0x1f
        if c in classes:
            E, N = x * sx + ox, y * sy + oy
            if E0 <= E <= E1 and N0 <= N <= N1:
                out.append((E, N, z * sz + oz, c))
    return out


def inside(poly, x, y):
    hit = False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) / (by - ay) * (bx - ax):
            hit = not hit
    return hit


def frame(pts):
    """The game frame from the building points of house 16: (centre E, N), unit vectors of +x and +z in (E, N)."""
    osm = json.load(open(OSM, encoding='utf-8'))
    way = next(e for e in osm['elements'] if e.get('tags', {}).get('addr:housenumber') == '16' and e.get('geometry'))
    poly = [lks(q['lat'], q['lon']) for q in way['geometry']]
    if poly[0] == poly[-1]:
        poly = poly[:-1]
    cx, cy = sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)
    grow = lambda p: (cx + (p[0] - cx) * (1 + 4 / math.hypot(p[0] - cx, p[1] - cy)), cy + (p[1] - cy) * (1 + 4 / math.hypot(p[0] - cx, p[1] - cy)))
    poly = [grow(p) for p in poly]
    roof = [p for p in pts if p[3] == BUILDING and inside(poly, p[0], p[1])]
    tops = sorted(p[2] for p in roof)
    roof = [p for p in roof if p[2] > tops[len(tops) // 2] - 3.0]      # the roof and the balconies, not a shed

    def rect(deg):
        t = math.radians(deg)
        c, s = math.cos(t), math.sin(t)
        u = [p[0] * c + p[1] * s for p in roof]
        v = [-p[0] * s + p[1] * c for p in roof]
        return (max(u) - min(u)) * (max(v) - min(v)), deg, min(u), max(u), min(v), max(v)

    best = min(rect(d * 0.5) for d in range(360))
    best = min(rect(best[1] + d * 0.02) for d in range(-50, 51))
    _, deg, u0, u1, v0, v1 = best
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    cu, cv = (u0 + u1) / 2, (v0 + v1) / 2
    centre = (cu * c - cv * s, cu * s + cv * c)
    long_axis = (-s, c) if v1 - v0 > u1 - u0 else (c, s)
    ex = long_axis if long_axis[1] < 0 else (-long_axis[0], -long_axis[1])      # to the south end
    ez = (ex[1], -ex[0])                                                          # 90° clockwise seen from above
    assert ez[0] < 0, 'the entrance facade of house 16 must look east'
    size = sorted((u1 - u0, v1 - v0))
    print(f'house 16: roof rectangle {size[1]:.2f} x {size[0]:.2f} m, centre E {centre[0]:.2f} N {centre[1]:.2f}, '
          f'+x bearing {math.degrees(math.atan2(ex[0], ex[1])) % 360:.2f}°, roof (median) {tops[len(tops) // 2]:.2f} m')
    return centre, ex, ez


def main():
    paths = [fetch(n) for n in TILES]
    # house 16 first, from a box round the site
    E0, N0, E1, N1 = 655200.0, 191350.0, 656000.0, 192150.0
    pts = []
    for p in paths:
        pts += points(p, (GROUND, BUILDING), (E0, N0, E1, N1))
    centre, ex, ez = frame(pts)
    world = lambda x, z: (centre[0] + (x - CENTRE[0]) * ex[0] + (z - CENTRE[1]) * ez[0],
                          centre[1] + (x - CENTRE[0]) * ex[1] + (z - CENTRE[1]) * ez[1])
    corners = [world(x, z) for x in (X0, X0 + (NX - 1) * CELL) for z in (Z0, Z0 + (NZ - 1) * CELL)]
    if min(c[0] for c in corners) < E0 or max(c[0] for c in corners) > E1 or min(c[1] for c in corners) < N0 or max(c[1] for c in corners) > N1:
        sys.exit('the grid is larger than the box of the tiles: add tiles and widen the box')

    n = NX * NZ
    total, count = [0.0] * n, [0] * n
    for E, N, h, c in pts:
        if c != GROUND:
            continue
        dE, dN = E - centre[0], N - centre[1]
        i = round((CENTRE[0] + dE * ex[0] + dN * ex[1] - X0) / CELL)
        k = round((CENTRE[1] + dE * ez[0] + dN * ez[1] - Z0) / CELL)
        if 0 <= i < NX and 0 <= k < NZ:
            total[k * NX + i] += h
            count[k * NX + i] += 1
    known = [c > 0 for c in count]
    hs = [t / c if c else 0.0 for t, c in zip(total, count)]
    print(f'ground points {sum(count)}, grid nodes with points {sum(known)} of {n}')

    # fill: the mean of the known nodes of the smallest block (2, 4, 8 ... nodes) round the node, then smooth
    # (Gauss-Seidel on the filled nodes only)
    holes = [a for a in range(n) if not known[a]]
    left = set(holes)
    size = 2
    while left:
        blocks = {}
        for a in range(n):
            if known[a]:
                key = (a % NX // size, a // NX // size)
                s = blocks.setdefault(key, [0.0, 0])
                s[0] += hs[a]
                s[1] += 1
        for a in list(left):
            s = blocks.get((a % NX // size, a // NX // size))
            if s:
                hs[a] = s[0] / s[1]
                left.discard(a)
        size *= 2
    for _ in range(150):
        for a in holes:
            i, k = a % NX, a // NX
            s = w = 0
            for b, ok in ((a - 1, i > 0), (a + 1, i < NX - 1), (a - NX, k > 0), (a + NX, k < NZ - 1)):
                if ok:
                    s += hs[b]
                    w += 1
            hs[a] = s / w
    print(f'filled nodes {len(holes)}')

    # binomial filter along x, then along z
    taps = (1 / 16, 4 / 16, 6 / 16, 4 / 16, 1 / 16)
    for step, length, stride in ((1, NX, NX), (NX, NZ, 1)):
        out = hs[:]
        for a in range(n):
            j = a % NX if step == 1 else a // NX
            s = 0.0
            for d, wt in zip(range(-2, 3), taps):
                s += wt * hs[a + step * min(length - 1 - j, max(-j, d))]
            out[a] = s
        hs = out

    base = math.floor(min(hs))
    mm = [round((h - base) * 1000) for h in hs]
    assert max(mm) < 32768, 'the site is too high for int16 mm above base'
    with open(OUT_BIN, 'wb') as fh:
        fh.write(struct.pack(f'<{n}h', *mm))
    meta = dict(
        source='LĢIA airborne laser scan 2013–2019 (CC BY 4.0), ground points (class 2); tiles ' + ', '.join(TILES),
        heights='normal heights LAS-2000.5 (m) = base + value / 1000',
        file='ground.bin', x0=X0, z0=Z0, cell=CELL, nx=NX, nz=NZ, base=base,
        frame=dict(E=round(centre[0], 3), N=round(centre[1], 3), x=CENTRE[0], z=CENTRE[1],
                   ex=[round(v, 6) for v in ex], ez=[round(v, 6) for v in ez]),
    )
    with open(OUT_JSON, 'w', encoding='utf-8') as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print(f'heights {min(hs):.2f} .. {max(hs):.2f} m, wrote {OUT_JSON} and {OUT_BIN}')


if __name__ == '__main__':
    main()

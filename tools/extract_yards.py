#!/usr/bin/env python3
"""The trees of the yards between the houses 10, 12, 14, 16, 17 and 19 (AGENTS.md section 2r) from the laser scan: writes
`data/yards.json`: {"clear": [ring, ...], "trees": [[x, z, height, class], ...]} in the game frame.

`clear` = the places where no random tree of the site stands; the trees of the scan stand there. The class is `w` (a pale
crown on the satellite image: a willow), `d` (another deciduous tree), `s` (a bush or a young tree, lower than 4.5 m), and for the
trees of the photos also `b` (birch), `m` (maple), `e` (spruce).

Run: uv run --with numpy --with pillow tools/extract_yards.py [--check out.png]
Sources: the LAS tiles 2443-42-21 and 2443-42-31 (data/lidar/, tools/extract_ground.py downloads them) and Esri World
Imagery, zoom 20 (only for the class; no pixel goes into the game).
"""
import io, json, math, os, sys, urllib.request

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from extract_ground import fetch  # noqa: E402
from geo import Frame  # noqa: E402

F = Frame()
BOX = (-62, -166, 206, -8)                        # game x0, z0, x1, z1
# The farmstead with the street trees and the gardens; the substation. Not the basin of the pond with its willows (meshes),
# not the garages (build_garages.py KEEP), not the quarter at Jubilejas iela.
CLEAR = [[(12, -66), (44, -56), (45, -20), (70, -20.5), (125, -20.5), (150, -11), (170, -36), (204, -36), (204, -110), (150, -164), (108, -158), (90, -138),
          (62, -166), (36, -160), (4, -118), (-14, -92), (-16, -78), (12, -78)],
         [(-60, -74), (-28, -74), (-28, -14), (-60, -14)]]
# the buildings of build_yards.py: centre x, z, turn in degrees, half sizes along and across (with the eaves)
HOUSES = [(99.4, -27.9, 101.3, 9.7, 4.2), (76.6, -40.4, 11.3, 15.2, 4.8), (77.5, -60, 12.4, 12.2, 8.7), (103.4, -55.9, 101.8, 5, 4.4), (14.5, -92.3, 140, 17.6, 8),
          (-35.9, -32.1, 1.3, 4.1, 3.6), (171.1, -87, 49.6, 19.3, 6), (173.5, -60.6, 51.8, 5, 3), (135.8, -131.8, 48.1, 12, 7.5), (136.1, -113.7, 40.1, 4, 3), (58.5, -50.5, 11.3, 6.5, 2.6)]
# the garden with rows, the ways and the parking places: no tree
OPEN = [(107, -59, 145, -21), (44, -23, 66, -9), (71, -20.5, 123, -9)]
# the ways (points, clear distance from the axis): Kalkūnes iela, the drive of house 12, the drive of the farmstead, the junction road
WAYS = [([(56.4, -184.9), (94.1, -139.7), (173.4, -45.0), (204, -9)], 4.3), ([(-21.3, -81.6), (-2.4, -113.0), (29.3, -158.1), (55.9, -185.2)], 3.6), ([(-17, -75), (7, -71.6), (12, -70.8), (33.9, -87)], 3.0),
        ([(93.7, -140), (92.7, -83.5), (93, -55.9), (90, -49.1)], 2.2), ([(145.2, -9.1), (173.4, -45)], 3.6), ([(173.4, -45), (190, -62)], 4.5)]
# Trees of the photos of September 2011 that are gone in the scan (2013 and later): the birch between the parking places, the
# young maple and the willow at the wooden barn, the bushes at the long barn, the 2 spruces in front of house 12
PHOTO = [[67, -17.6, 9.0, 'b'], [101.6, -17.6, 5.2, 'm'], [106.6, -20.4, 11.5, 'w'], [69.5, -34.6, 2.6, 's'], [73.4, -33.2, 3.4, 's'], [77.8, -32.7, 2.6, 's'], [81.3, -31.9, 3.0, 's'],
         [9.7, -102.7, 5.6, 'e'], [-7.0, -87.7, 5.2, 'e']]
TOP_MIN, BUSH_MIN = 4.5, 2.2


def inside(ring, x, z):
    hit = False
    for (ax, az), (bx, bz) in zip(ring, ring[1:] + ring[:1]):
        if (az > z) != (bz > z) and x < ax + (z - az) / (bz - az) * (bx - ax):
            hit = not hit
    return hit


def canopy():
    x0, z0, x1, z1 = BOX
    g = json.load(open(os.path.join(ROOT, 'data', 'ground.json')))
    G = np.fromfile(os.path.join(ROOT, 'data', g['file']), '<i2').reshape(g['nz'], g['nx']) / 1000 + g['base']
    chm = np.zeros((z1 - z0, x1 - x0))
    for name in ('2443-42-21', '2443-42-31'):
        path = fetch(name)
        with open(path, 'rb') as fh:
            head = fh.read(375)
        off, size = np.frombuffer(head, '<u4', 1, 96)[0], np.frombuffer(head, '<u2', 1, 105)[0]
        count, scale, shift = np.frombuffer(head, '<u4', 1, 107)[0], np.frombuffer(head, '<f8', 3, 131), np.frombuffer(head, '<f8', 3, 155)
        dt = np.dtype({'names': ['x', 'y', 'z', 'c'], 'formats': ['<i4', '<i4', '<i4', 'u1'], 'offsets': [0, 4, 8, 15], 'itemsize': int(size)})
        p = np.fromfile(path, dt, int(count), offset=int(off))
        p = p[np.isin(p['c'] & 0x1f, (3, 4, 5))]
        dE, dN, h = p['x'] * scale[0] + shift[0] - F.E, p['y'] * scale[1] + shift[1] - F.N, p['z'] * scale[2] + shift[2]
        x, z = F.x + dE * F.ex[0] + dN * F.ex[1], F.z + dE * F.ez[0] + dN * F.ez[1]
        k = (x > x0) & (x < x1) & (z > z0) & (z < z1)
        x, z, h = x[k], z[k], h[k]
        hh = h - G[np.rint(z - g['z0']).astype(int), np.rint(x - g['x0']).astype(int)]
        np.maximum.at(chm, ((z - z0).astype(int), (x - x0).astype(int)), hh)
    q = np.pad(chm, 1, mode='edge')
    n, m = chm.shape
    return sum(q[a:a + n, b:b + m] for a in range(3) for b in range(3)) / 9


def picture():
    """colour(x, z) = the mean colour of 9 x 9 px of the satellite image."""
    from PIL import Image
    Z, tiles = 20, {}

    def colour(x, z):
        lat, lon = F.game_to_wgs(x, z)
        n = 2 ** Z * 256
        s = math.sin(math.radians(lat))
        px, py = (lon + 180) / 360 * n, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
        out = []
        for i in range(-4, 5):
            for j in range(-4, 5):
                a, b = int(px) + i, int(py) + j
                t = (a // 256, b // 256)
                if t not in tiles:
                    u = f'https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{Z}/{t[1]}/{t[0]}'
                    tiles[t] = Image.open(io.BytesIO(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'k16-yards/1.0'}), timeout=60).read())).convert('RGB')
                out.append(tiles[t].getpixel((a % 256, b % 256)))
        return np.mean(out, axis=0)
    return colour


def main():
    s = canopy()
    x0, z0 = BOX[:2]
    n, m = s.shape

    def free(x, z, tall):
        if not any(inside(r, x, z) for r in CLEAR) or any(a < x < c and b < z < d for a, b, c, d in OPEN):
            return False
        for pts, d in WAYS:
            for (ax, az), (bx, bz) in zip(pts, pts[1:]):
                t = min(1, max(0, ((x - ax) * (bx - ax) + (z - az) * (bz - az)) / ((bx - ax) ** 2 + (bz - az) ** 2)))
                if math.hypot(x - ax - t * (bx - ax), z - az - t * (bz - az)) < d:
                    return False
        for cx, cz, deg, hu, hv in HOUSES:
            c, q = math.cos(math.radians(deg)), math.sin(math.radians(deg))
            u, v = (x - cx) * c + (z - cz) * q, -(x - cx) * q + (z - cz) * c
            if math.hypot(max(abs(u) - hu, 0), max(abs(v) - hv, 0)) < (1.6 if tall else 0.9):
                return False
        return True

    def pick(lo, hi, gap_of, taken, cap):
        cand = []
        for j in range(n):
            for i in range(m):
                h = s[j, i]
                if lo <= h < hi and h >= s[max(0, j - 1):j + 2, max(0, i - 1):i + 2].max() - 1e-9:
                    cand.append((h, x0 + i + .5, z0 + j + .5))
        out = []
        for h, x, z in sorted(cand, reverse=True):
            if len(out) < cap and free(x, z, lo >= TOP_MIN) and all((x - q[0]) ** 2 + (z - q[1]) ** 2 >= max(gap_of(h), gap_of(q[2]) * .8) ** 2 for q in taken + out):
                out.append((x, z, float(h)))
        return out

    trees = pick(TOP_MIN, 99, lambda h: max(3.0, .27 * h), [], 170)
    bushes = pick(BUSH_MIN, TOP_MIN, lambda h: 3.2, trees, 70)
    colour = picture()
    rows = []
    for x, z, h in trees:
        r, g, b = colour(x, z)
        rows.append([x, z, round(h, 1), 'w' if (r + g + b) / 3 > 98 and g > r + 5 else 'd'])
    rows += [[x, z, round(h, 1), 's'] for x, z, h in bushes]
    rows = [r for r in rows if all(math.hypot(r[0] - p[0], r[1] - p[1]) > 3 for p in PHOTO)] + PHOTO
    json.dump(dict(clear=CLEAR, trees=rows), open(os.path.join(ROOT, 'data', 'yards.json'), 'w'), separators=(',', ':'))
    print(f'yards: {len(trees)} trees ({sum(r[3] == "w" for r in rows)} willows), {len(bushes)} bushes, highest {max(r[2] for r in rows)} m')
    if '--check' in sys.argv:
        from PIL import Image, ImageDraw
        im = Image.fromarray((np.clip(s / 22, 0, 1) * 255).astype(np.uint8)).convert('RGB').resize((m * 5, n * 5))
        d = ImageDraw.Draw(im)
        for x, z, h, c in rows:
            q = ((x - x0) * 5, (z - z0) * 5)
            d.ellipse((q[0] - 4, q[1] - 4, q[0] + 4, q[1] + 4), outline={'w': (160, 255, 120), 'd': (255, 140, 40), 's': (120, 160, 255)}.get(c, (255, 255, 255)), width=2)
        for cx, cz, deg, hu, hv in HOUSES:
            c, q = math.cos(math.radians(deg)), math.sin(math.radians(deg))
            d.polygon([((cx + a * hu * c - b * hv * q - x0) * 5, (cz + a * hu * q + b * hv * c - z0) * 5) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))], outline=(255, 0, 0))
        for r in CLEAR:
            d.polygon([((x - x0) * 5, (z - z0) * 5) for x, z in r], outline=(255, 255, 0))
        im.save(sys.argv[sys.argv.index('--check') + 1])


if __name__ == '__main__':
    main()

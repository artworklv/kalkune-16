# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "scipy", "shapely>=2", "laspy", "pillow"]
# ///
"""The sands (Пески, AGENTS.md section 2p): the embankment and the piers of a road bridge over the railway that was
never finished, and the sand pit in its end. Writes data/sands.json.

    uv run tools/extract_sands.py [--lidar DIR] [--check out.png]

Sources: the airborne laser scan (LĢIA, CC BY 4.0: the relief, the tops of the piers, each tree top and the scrub),
Esri World Imagery (reference for the tables below: the sand, the bare top of the embankment, the west piers, the
debris; and for the colour of the crowns), Google Street View of September 2011, May 2012 and May 2023 (reference:
the number and the form of the piers, the reinforcement, the masts, the cabinets, the plants). The images are not in
git. Game frame (x, z) of tools/geo.py; heights are absolute (LAS-2000.5) if the name does not say another thing.
"""
import argparse, json, math, os, sys, zlib

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import geo  # noqa: E402
import extract_lake as lake  # noqa: E402

F = geo.Frame()
POINT = (55.83682685116155, 26.495719960140306)  # the owner's point
BOX = (1090.0, -470.0, 1290.0, -250.0)           # x0, z0, x1, z1: the plants of this rectangle come from the scan
FINE = (1186.0, -400.0, 1248.0, -334.0)          # the relief of 0.5 m
STEP = 0.5
S = lake.S                                       # px per metre of the rectified image
rnd = lambda *p: zlib.crc32(':'.join(str(v) for v in p).encode()) / 2 ** 32

# ---- read from the scan (the 3 piers of the east row, the 6 frames of the abutment: the returns of their tops)
EAST = [(1223.80, -411.12), (1228.25, -408.95), (1232.72, -406.82)]
FRAMES = dict(a=(1230.55, -427.45), b=(1241.45, -422.15), n=6)       # the tops of the first and of the last frame
MASTS = [(1259.62, -370.62), (1262.72, -376.95)]
# ---- read from the image and from the panoramas
WEST = [(1221.10, -384.85), (1216.70, -387.00), (1212.30, -389.15)]  # the south one is in the image; the row is parallel to the east row
CABINETS = [(1258.6, -366.6, 1), (1256.6, -363.6, 0)]                # x, z, on a plinth
POSTS = [(1260.1, -366.3), (1169.8, -415.0)]                         # the small posts of the railway with a number
DEBRIS = [(1220.7, -377.1, 1.5), (1221.9, -376.2, 1.0), (1223.6, -376.5, 1.2), (1226.4, -377.0, .7), (1227.2, -374.1, .6), (1236.1, -370.6, .8)]
SAND = [[(1210.4, -371.8), (1212.4, -375.4), (1214.4, -378.2), (1216.8, -380.1), (1219.2, -379.2), (1220.6, -377.6), (1223.6, -377.8), (1224.2, -375.6), (1219.6, -374.3), (1217.2, -372.8), (1216.2, -370.2), (1212.0, -369.6)],
        [(1207.3, -371.0), (1210.4, -371.8), (1212.0, -369.6), (1215.0, -369.3), (1219.5, -369.8), (1225.0, -370.5), (1229.0, -372.6), (1231.4, -374.8), (1233.2, -373.2), (1232.8, -369.6), (1229.0, -369.6), (1224.0, -367.8),
         (1218.0, -367.0), (1214.0, -365.6), (1210.8, -363.4), (1209.4, -360.0), (1206.3, -360.8), (1207.2, -364.2), (1206.5, -368.0)]]
TRAILS = [([(1231.8, -374.0), (1231.6, -378.0), (1230.6, -381.6), (1229.2, -384.6)], 2.4),      # from the track into the sand
          ([(1197.8, -411.1), (1199.8, -412.8), (1202.5, -414.9)], .9),                          # over the bank between the railway and the road
          ([(1232.5, -369.5), (1229.5, -360.0), (1226.5, -345.0), (1224.0, -330.0), (1226.0, -316.0), (1233.0, -304.0), (1241.0, -291.0), (1247.0, -278.0), (1248.5, -262.0)], 1.0)]
RUTS = [(1229.6, -383.6), (1231.4, -379.0), (1231.9, -374.5), (1230.6, -371.6), (1227.0, -370.4), (1220.0, -368.4), (1214.5, -367.4), (1210.0, -366.0), (1207.8, -362.0), (1204.0, -353.0)]
# no tall bush here: in front of the sand, of the frames and round the east row
OPEN = [[(1221, -384), (1232, -388), (1240, -374), (1236, -366), (1224, -367), (1220, -376)], [(1218, -424), (1229, -431), (1243, -423), (1240, -404), (1218, -404)]]
PYLON = (1282.0, -258.0, 9.0)                    # a tower of the 110 kV line: x, z, radius (not a tree)
# the bare top of the embankment, in the frame of the image of zoom 17: a flat heath of moss and thin grass
TURF = [(1207.0, -365.5), (1211.0, -358.5), (1208.5, -346.0), (1202.0, -334.0), (1194.0, -318.0), (1184.0, -298.0), (1174.0, -278.0), (1165.5, -254.0), (1157.0, -232.0), (1149.0, -210.0),
        (1138.0, -212.0), (1133.0, -238.0), (1140.0, -258.0), (1150.0, -286.0), (1164.0, -312.0), (1178.0, -338.0), (1194.0, -358.0), (1202.0, -364.0)]


def terrain(a, box, step):
    """The heights of the ground returns on the nodes of a grid: the mean of the returns near each node."""
    nx, nz = int((box[2] - box[0]) / step) + 1, int((box[3] - box[1]) / step) + 1
    g = a[a[:, 3] == 2]
    i, k = np.rint((g[:, 0] - box[0]) / step).astype(int), np.rint((g[:, 1] - box[1]) / step).astype(int)
    m = (i >= 0) & (k >= 0) & (i < nx) & (k < nz)
    n, s = np.zeros((nz, nx)), np.zeros((nz, nx))
    np.add.at(n, (k[m], i[m]), 1)
    np.add.at(s, (k[m], i[m]), g[m, 2])
    w = nd.gaussian_filter(n, .55)                         # a node without a return takes its neighbours
    near = nd.gaussian_filter(s, .55) / np.maximum(w, 1e-9)
    bad = w < .02
    return near[tuple(nd.distance_transform_edt(bad, return_distances=False, return_indices=True))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--lidar', default=os.path.join(ROOT, 'data', 'lidar'))
    ap.add_argument('--check')
    o = ap.parse_args()
    lake.X0, lake.Z0, lake.X1, lake.Z1 = (int(v) + d for v, d in zip(BOX, (-10, -10, 10, 10)))
    lake.W, lake.H = lake.X1 - lake.X0, lake.Z1 - lake.Z0
    X0, Z0, W, H = lake.X0, lake.Z0, lake.W, lake.H
    a = lake.lidar(o.lidar)
    img = lake.image(20, os.path.join(ROOT, 'data', 'lake', 'esri'))
    T = json.load(open(os.path.join(ROOT, 'data', 'town', 'town.json'), encoding='utf-8'))
    fine = terrain(a, FINE, STEP)
    wide = terrain(a, (X0, Z0, lake.X1, lake.Z1), 1.0)
    at = lambda x, z: float(nd.map_coordinates(wide, [[z - Z0], [x - X0]], order=1)[0])
    top = lambda x, z, r, lo: float(np.percentile(a[(np.hypot(a[:, 0] - x, a[:, 1] - z) < r) & (a[:, 2] > at(x, z) + lo), 2], 90))

    # ---- the concrete
    east = [dict(x=x, z=z, top=round(top(x, z, .7, 7.5), 2)) for x, z in EAST]
    mean = sum(p['top'] for p in east) / 3
    # the crowns hide the tops of the west row from the scan: the panorama shows the height of the east row
    west = [dict(x=x, z=z, top=round(mean + (k - 1) * .1, 2)) for k, (x, z) in enumerate(WEST)]
    (ax, az), (bx, bz), n = FRAMES['a'], FRAMES['b'], FRAMES['n']
    frames = []
    for k in range(n):
        x, z = ax + (bx - ax) * k / (n - 1), az + (bz - az) * k / (n - 1)
        q = a[(np.hypot(a[:, 0] - x, a[:, 1] - z) < .75) & (a[:, 2] > 106.2) & (a[:, 2] < 107.0), 2]
        frames.append(dict(x=round(x, 2), z=round(z, 2), top=round(float(q.max()) if len(q) else 106.75, 2)))
    masts = [dict(x=x, z=z, top=round(max(top(x, z, .6, 4.5), 108.1), 2)) for x, z in MASTS]

    # ---- the plants: the tops of the canopy, then the scrub in its cells
    i, k = (a[:, 0] - X0).astype(int), (a[:, 1] - Z0).astype(int)
    m = (a[:, 3] >= 3) & (a[:, 3] <= 5) & (i >= 0) & (k >= 0) & (i < W) & (k < H)
    chm = np.zeros((H, W))
    gz = nd.map_coordinates(wide, [a[m, 1] - Z0, a[m, 0] - X0], order=1)
    np.maximum.at(chm, (k[m], i[m]), a[m, 2] - gz)
    chm[nd.grey_opening(chm, (3, 3)) < .35 * chm] = 0      # a wire is one cell wide, a crown is not
    piers = [(p['x'], p['z']) for p in east + west + frames + masts]
    zz, xx = np.mgrid[0:H, 0:W]
    for x, z, r in [(p['x'], p['z'], 1.3) for p in east + frames + masts] + [PYLON]:
        chm[np.hypot(X0 + xx + .5 - x, Z0 + zz + .5 - z) < r] = 0
    hard = unary_union([Polygon(p).buffer(.3) for p in SAND] + [LineString(p).buffer(w / 2 + .2) for p, w in TRAILS]
                       + [LineString(r['pts']).buffer(r['width'] / 2 + .8) for q in ('roads', 'rails') for r in T[q] if len(r['pts']) > 1]
                       + [Point(p).buffer(.75) for p in piers] + [Point(x, z).buffer(1.2) for x, z, _ in CABINETS] + [Point(x, z).buffer(s) for x, z, s in DEBRIS])
    turf = Polygon(TURF).buffer(-1.5)
    abut = LineString([FRAMES['a'], FRAMES['b']])
    clear = [Polygon(p) for p in OPEN]
    trees, cell = [], {}

    def put(x, z, h, kind, gap, open_=False):
        if not open_ and h > 1.6 and any(q.contains(Point(x, z)) for q in clear):      # the panoramas look over these places
            return False
        if not (BOX[0] < x < BOX[2] and BOX[1] < z < BOX[3]) or hard.contains(Point(x, z)):
            return False
        c = (int(x // 3), int(z // 3))
        for di in (-1, 0, 1):
            for dk in (-1, 0, 1):
                for px, pz, g in cell.get((c[0] + di, c[1] + dk), ()):
                    if math.hypot(px - x, pz - z) < (g + gap) / 2:
                        return False
        cell.setdefault(c, []).append((x, z, gap))
        trees.append([round(x, 1), round(z, 1), round(h, 1), kind])
        return True

    def tone(x, z):
        r, c = int((z - Z0) * S), int((x - X0) * S)
        return img[max(0, r - 6):r + 7, max(0, c - 6):c + 7].reshape(-1, 3).mean(0)

    def kind(x, z, h):
        """The kind of a plant: the panoramas say what grows where, the colour of the crown picks out the yellow and
        the red ones."""
        p, r = Point(x, z), rnd(round(x, 1), round(z, 1), 'kind')
        red, green, blue = tone(x, z)
        lum = (red + green + blue) / 3
        if h >= 9:
            return 'aspen' if r < .45 else 'birch' if r < .8 else 'boxelder'
        if h >= 4:
            if red > green * 1.03 and lum > 78:
                return 'cherry'
            if green > blue * 1.42 and lum > 82:
                return 'aspen'
            if p.distance(Point(1216, -387)) < 9:          # the box elders round the west piers
                return 'boxelder'
            if p.distance(abut) < 16:                      # the young wood round the abutment
                return 'aspen' if r < .42 else 'birch' if r < .68 else 'sallow' if r < .9 else 'cherry'
            return 'boxelder' if r < .30 else 'sallow' if r < .62 else 'aspen' if r < .78 else 'cherry' if r < .9 else 'birch'
        slope = p.distance(turf) < 14 and at(x, z) > 100.5
        if slope:                                          # the sides of the embankment
            return 'buckthorn' if r < .58 else 'briar' if r < .74 else 'sallow' if r < .97 else 'pinelet'
        return 'sallow' if r < .52 else 'buckthorn' if r < .68 else 'briar' if r < .84 else 'cherry' if r < .97 else 'pinelet'

    # what the panoramas show at a place
    put(1226.0, -381.6, 6.4, 'cherry', 1.4, True)                # the copper tree in front of the south-west pier
    for x, z, h in ((1219.0, -387.9, 7.6), (1214.3, -386.3, 8.4), (1210.2, -386.6, 7.8), (1214.6, -390.0, 6.6), (1217.2, -384.2, 6.2)):
        put(x, z, h, 'boxelder', 1.8)
    for x, z, h in ((1226.6, -365.6, 3.0), (1223.4, -364.6, 2.6), (1220.2, -363.4, 2.8), (1229.4, -366.4, 2.4), (1223.0, -379.6, 2.2), (1219.8, -381.4, 2.4), (1217.6, -364.0, 2.1), (1213.6, -361.2, 2.3)):
        put(x, z, h, 'buckthorn', 1.4, True)                     # the silver bushes at the foot of the scarp
    put(1238.6, -428.4, 5.2, 'pinelet', 1.4)               # the pine behind the abutment
    for x, z, h in ((1200.5, -341.0, 2.6), (1187.5, -322.0, 3.2), (1172.0, -293.0, 2.2), (1183.0, -331.5, 1.7), (1161.0, -274.0, 2.9), (1193.5, -344.5, 1.5)):
        put(x, z, h, 'pinelet', 2.0)                       # the pines on the heath
    smooth = nd.uniform_filter(chm, 3)
    order = sorted(((chm[k, i], i, k) for k, i in zip(*np.nonzero((smooth == nd.maximum_filter(smooth, 3)) & (chm >= 3.4)))), reverse=True)
    for h, i, k in order:
        x, z = X0 + i + .5, Z0 + k + .5
        kd = kind(x, z, h)
        put(x, z, h, kd, max(1.9, .34 * h))
    rng = np.random.default_rng(55)
    low = [(k, i) for k, i in zip(*np.nonzero((chm > .55) & (chm < 4.2)))]
    rng.shuffle(low)
    for k, i in low:
        x, z, h = X0 + i + rng.random(), Z0 + k + rng.random(), chm[k, i] * 1.25      # the scan is older than the panoramas
        kd = kind(x, z, min(h, 3.9))
        put(x, z, max(h, {'briar': 1.1, 'pinelet': 1.3}.get(kd, 1.5)), kd, 2.3 if kd != 'briar' else 1.8)
    shrubs = len(trees)
    # the dry stalks: along the track, at the foot of the piers, on the slopes, in groups
    lines = [LineString(r['pts']) for r in T['roads'] if r['id'] == 520212728] + [abut, LineString(WEST), LineString(EAST), Polygon(SAND[1]).exterior, Polygon(TURF).exterior]
    group = nd.gaussian_filter(rng.random((H, W)), 3)
    group = (group - group.min()) / (group.max() - group.min())
    weeds = 0
    for _ in range(9000):
        x, z = rng.uniform(BOX[0], BOX[2]), rng.uniform(BOX[1], BOX[3])
        d = min(q.distance(Point(x, z)) for q in lines)
        p = (.9 if d < 5 else .35 if d < 12 else .10) * (group[int(z - Z0), int(x - X0)] > .5) * (.25 if turf.contains(Point(x, z)) else 1)
        if weeds < 520 and rng.random() < p and put(x, z, rng.uniform(.75, 1.45), 'wormwood', .8):
            weeds += 1
    # tall dry grass between them: the crossed planes of reeds.js (the kind 2, sedge)
    grass = []
    for _ in range(14000):
        x, z = rng.uniform(BOX[0], BOX[2]), rng.uniform(BOX[1], BOX[3])
        p = Point(x, z)
        if len(grass) < 1500 and group[int(z - Z0), int(x - X0)] < .52 and not hard.contains(p) and not turf.contains(p) and rng.random() < (.8 if abs(x - 1218) + abs(z + 385) < 90 else .25):
            grass.append([round(x, 1), round(z, 1), round(rng.uniform(.45, .95), 2), 2])

    out = dict(source='LĢIA airborne laser scan (CC BY 4.0); places read from Esri World Imagery and Google Street View', name='Пески',
               point=[round(v, 2) for v in F.wgs_to_game(*POINT)], box=BOX,
               fine=dict(box=FINE, step=STEP, nx=fine.shape[1], base=95, cm=[int(v) for v in np.rint((fine - 95) * 100).ravel()]),
               east=east, west=west, frames=frames, masts=masts, cabinets=CABINETS, posts=POSTS, debris=DEBRIS,
               sand=SAND, trails=[dict(pts=p, w=w) for p, w in TRAILS], ruts=RUTS, turf=TURF, trees=trees, grass=grass)
    json.dump(out, open(os.path.join(ROOT, 'data', 'sands.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    kinds = {}
    for t in trees:
        kinds[t[3]] = kinds.get(t[3], 0) + 1
    print(f'fine relief {fine.shape}, {fine.min():.2f}..{fine.max():.2f} m; {shrubs} trees and bushes, {weeds} stalks, {len(grass)} clumps of grass', kinds)
    print('east', east, '\nwest', west, '\nframes', frames, '\nmasts', masts)
    if o.check:
        im = Image.fromarray(img.clip(0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        P = lambda x, z: ((x - X0) * S, (z - Z0) * S)
        col = dict(sallow='#7fae5a', buckthorn='#c8d0c0', boxelder='#e6e64a', aspen='#ffb000', cherry='#ff5020', pinelet='#108040', briar='#c050c0', wormwood='#a08050', birch='#ffffff')
        for x, z, h, kd in trees:
            r = .16 * h * S if kd != 'wormwood' else 1.5
            u, v = P(x, z)
            d.ellipse([u - r, v - r, u + r, v + r], outline=col[kd])
        for q in SAND + [TURF]:
            d.polygon([P(*p) for p in q], outline='#00ffff')
        for x, z in piers:
            u, v = P(x, z)
            d.rectangle([u - 2, v - 2, u + 2, v + 2], fill='#ff0000')
        im.save(o.check)


if __name__ == '__main__':
    main()

"""Reads the laser scan of the territory (section 2j) and writes the ground grid `data/town/ground.json` + `ground.bin`
(1 m, int16 cm, not in git; the extent of the tile grid) and the heights of the buildings of `data/town/town.json` (`h`, `y0`, `ridge`).

Runs with the Python of Blender (numpy): /Applications/Blender.app/Contents/Resources/5.3/python/bin/python3.13
    .../python3.13 tools/extract_town_ground.py [--buildings data/town/town.json] [--jobs 4]
The LAS tiles come from the LĢIA index (sheet 2443 and its neighbours, probed by their header) into `data/lidar/`.
Inside the rectangle of `data/ground.json` the grid copies the old values: the two grids are the same there.
"""
import concurrent.futures, json, math, os, struct, sys, urllib.request

import numpy as np

if os.path.exists('/etc/ssl/cert.pem'):
    os.environ.setdefault('SSL_CERT_FILE', '/etc/ssl/cert.pem')      # the Python of Blender has no CA bundle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geo import Frame  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIDAR = os.path.join(ROOT, 'data', 'lidar')
TOWN = os.path.join(ROOT, 'data', 'town')
OLD_JSON = os.path.join(ROOT, 'data', 'ground.json')
OUT_JSON = os.path.join(TOWN, 'ground.json')
OUT_BIN = os.path.join(TOWN, 'ground.bin')
INDEX = 'https://s3.storage.pub.lvdc.gov.lv/lgia-opendata/las/LGIA_OpenData_las_saites.txt'
SHEETS = ('2443', '2444', '2433', '2434')
BOX = (651000.0, 187800.0, 658800.0, 196700.0)      # LKS-92: the box of the tile grid below
X0, Z0, NX, NZ = -4352, -2304, 7425, 5633            # game x -4352..3072, z -2304..3328: the tile grid of build_town.py
GROUND, BUILDING = 2, 6

F = Frame()


def las_header(data):
    fmt, size = data[104] & 0x3f, struct.unpack_from('<H', data, 105)[0]
    count = struct.unpack_from('<I', data, 107)[0]
    if not count and len(data) >= 255:
        count = struct.unpack_from('<Q', data, 247)[0]
    offset = struct.unpack_from('<I', data, 96)[0]
    scale = struct.unpack_from('<3d', data, 131)
    off = struct.unpack_from('<3d', data, 155)
    maxx, minx, maxy, miny = struct.unpack_from('<4d', data, 179)
    return dict(fmt=fmt, size=size, count=count, offset=offset, scale=scale, off=off, box=(minx, miny, maxx, maxy))


def probe(url):
    req = urllib.request.Request(url, headers={'Range': 'bytes=0-374', 'User-Agent': 'k16-town/1.0'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return url, las_header(r.read())['box']
        except Exception as e:  # noqa: BLE001
            err = e
    print(f'probe failed: {url}: {err}')
    return url, None


def tiles(jobs):
    os.makedirs(LIDAR, exist_ok=True)
    cache = os.path.join(LIDAR, 'extents.json')
    extents = json.load(open(cache)) if os.path.exists(cache) else {}
    urls = [u.strip() for u in urllib.request.urlopen(INDEX, timeout=60).read().decode().splitlines() if u.strip()]
    cand = [u for u in urls if u.rsplit('/', 1)[-1].split('-')[0] in SHEETS]
    todo = [u for u in cand if u not in extents]
    if todo:
        print(f'probing {len(todo)} tile headers')
        with concurrent.futures.ThreadPoolExecutor(16) as ex:
            for url, box in ex.map(probe, todo):
                if box is not None:
                    extents[url] = box          # a failed probe is not cached: the next run asks again
        json.dump(extents, open(cache, 'w'))
        missing = [u for u in cand if u not in extents]
        if missing:
            sys.exit(f'{len(missing)} tile headers could not be read (a tile could be missing from the ground): run again')
    hit = [u for u in cand if extents.get(u) and not (extents[u][2] < BOX[0] or extents[u][0] > BOX[2] or extents[u][3] < BOX[1] or extents[u][1] > BOX[3])]
    print(f'{len(hit)} tiles intersect the box')

    def fetch(url):
        path = os.path.join(LIDAR, url.rsplit('/', 1)[-1])
        if not os.path.exists(path):
            print('download', url, flush=True)
            for attempt in range(3):
                try:
                    urllib.request.urlretrieve(url, path + '.part')
                    break
                except Exception as e:  # noqa: BLE001
                    if attempt == 2:
                        raise
                    print(f'  retry {url}: {e}')
            os.replace(path + '.part', path)
        return path
    with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
        return list(ex.map(fetch, hit))


def read_tile(path):
    """(x, z, h, cls) of the points of the classes ground and building, in game coordinates (float64 arrays)."""
    with open(path, 'rb') as fh:
        head = las_header(fh.read(375))
    fmt, size, n, off = head['fmt'], head['size'], head['count'], head['offset']
    cbyte = 16 if fmt >= 6 else 15
    dt = np.dtype({'names': ['x', 'y', 'z', 'c'], 'formats': ['<i4', '<i4', '<i4', 'u1'], 'offsets': [0, 4, 8, cbyte], 'itemsize': size})
    raw = np.fromfile(path, dtype=dt, count=n, offset=off)
    c = raw['c'] if fmt >= 6 else (raw['c'] & 0x1f)
    keep = (c == GROUND) | (c == BUILDING)
    sx, sy, sz = head['scale']
    ox, oy, oz = head['off']
    E = raw['x'][keep] * sx + ox
    N = raw['y'][keep] * sy + oy
    h = raw['z'][keep] * sz + oz
    cls = c[keep]
    dE, dN = E - F.E, N - F.N
    x = F.x + dE * F.ex[0] + dN * F.ex[1]
    z = F.z + dE * F.ez[0] + dN * F.ez[1]
    return x, z, h, cls


def point_in_ring(ring, px, pz):
    hit = np.zeros(px.shape, dtype=bool)
    n = len(ring)
    for k in range(n):
        ax, az = ring[k]
        bx, bz = ring[(k + 1) % n]
        if az == bz:
            continue
        cond = ((az > pz) != (bz > pz)) & (px < ax + (pz - az) / (bz - az) * (bx - ax))
        hit ^= cond
    return hit


def main():
    args = sys.argv[1:]
    jobs = int(args[args.index('--jobs') + 1]) if '--jobs' in args else 4
    bpath = args[args.index('--buildings') + 1] if '--buildings' in args else os.path.join(TOWN, 'town.json')
    town = json.load(open(bpath, encoding='utf-8'))
    blds = town['buildings']
    bcells = {}
    for b in blds:
        xs = [p[0] for p in b['pts']]
        zs = [p[1] for p in b['pts']]
        b['_box'] = (min(xs), min(zs), max(xs), max(zs))
        b['_hs'] = []
        for i in range(int(b['_box'][0] // 64), int(b['_box'][2] // 64) + 1):
            for j in range(int(b['_box'][1] // 64), int(b['_box'][3] // 64) + 1):
                bcells.setdefault((i, j), []).append(b)

    paths = tiles(jobs)
    n = NX * NZ
    total = np.zeros(n, dtype=np.float64)
    count = np.zeros(n, dtype=np.int32)
    for k, path in enumerate(paths):
        x, z, h, cls = read_tile(path)
        g = cls == GROUND
        i = np.rint(x[g] - X0).astype(np.int64)
        kk = np.rint(z[g] - Z0).astype(np.int64)
        ok = (i >= 0) & (i < NX) & (kk >= 0) & (kk < NZ)
        idx = kk[ok] * NX + i[ok]
        total += np.bincount(idx, weights=h[g][ok], minlength=n)
        count += np.bincount(idx, minlength=n).astype(np.int32)
        # buildings: the class-6 points of this tile, by 64 m cells
        bm = cls == BUILDING
        bx, bz, bh = x[bm], z[bm], h[bm]
        if len(bx):
            ci = np.floor(bx / 64).astype(np.int64)
            cj = np.floor(bz / 64).astype(np.int64)
            key = (ci + 1000) * 100000 + (cj + 1000)        # offsets: a negative cell index would break the split below
            order = np.argsort(key, kind='stable')
            keys, starts = np.unique(key[order], return_index=True)
            ends = list(starts[1:]) + [len(order)]
            for ky, s, e in zip(keys, starts, ends):
                cell = (int(ky // 100000) - 1000, int(ky % 100000) - 1000)
                for b in bcells.get(cell, ()):
                    sel = order[s:e]
                    px, pz = bx[sel], bz[sel]
                    x0, z0, x1, z1 = b['_box']
                    m = (px >= x0) & (px <= x1) & (pz >= z0) & (pz <= z1)
                    if not m.any():
                        continue
                    inr = point_in_ring(b['pts'], px[m], pz[m])
                    if inr.any():
                        b['_hs'].append(bh[sel][m][inr])
        print(f'{k + 1}/{len(paths)} {os.path.basename(path)}: ground {int(g.sum())}, building {int(bm.sum())}', flush=True)

    known = count > 0
    total[known] /= count[known]
    total[~known] = 0.0
    hs = total.reshape(NZ, NX)
    known = known.reshape(NZ, NX)
    del total, count
    print(f'grid nodes with points {int(known.sum())} of {n}')

    # fill: the mean of the known nodes of the smallest block round the node (2, 4, 8 ... nodes)
    left = ~known
    size = 2
    while left.any() and size <= 4096:
        pz, px = (-NZ) % size, (-NX) % size
        s = np.pad(np.where(known, hs, 0.0), ((0, pz), (0, px))).reshape((NZ + pz) // size, size, (NX + px) // size, size).sum(axis=(1, 3))
        c = np.pad(known.astype(np.int32), ((0, pz), (0, px))).reshape((NZ + pz) // size, size, (NX + px) // size, size).sum(axis=(1, 3))
        mean = np.where(c > 0, s / np.maximum(c, 1), np.nan)
        full = np.repeat(np.repeat(mean, size, axis=0), size, axis=1)[:NZ, :NX]
        take = left & ~np.isnan(full)
        hs[take] = full[take]
        left &= ~take
        size *= 2
    holes = ~known
    print(f'filled nodes {int(holes.sum())}; smoothing')
    # only the holes change: the 4 neighbours of each hole by index (the whole grid in copies needs 2 GB more)
    hk, hi = (a.astype(np.int32) for a in np.nonzero(holes))
    near = [np.maximum(hk - 1, 0) * NX + hi, np.minimum(hk + 1, NZ - 1) * NX + hi, hk * NX + np.maximum(hi - 1, 0), hk * NX + np.minimum(hi + 1, NX - 1)]
    at, flat = hk * NX + hi, hs.ravel()
    for _ in range(150):
        flat[at] = (flat[near[0]] + flat[near[1]] + flat[near[2]] + flat[near[3]]) * 0.25
    del hk, hi, near, at

    # the binomial filter 1-4-6-4-1 along x, then along z
    taps = (1 / 16, 4 / 16, 6 / 16, 4 / 16, 1 / 16)
    for axis in (1, 0):
        side = hs if axis == 0 else hs.T                       # the filter runs along the first axis of `side`
        n = side.shape[0]
        for c0 in range(0, side.shape[1], 512):                # in strips: one copy of a strip, not of the grid
            p = np.pad(side[:, c0:c0 + 512], ((2, 2), (0, 0)), mode='edge')
            out = np.zeros((n, p.shape[1]))
            for d, w in zip(range(5), taps):
                out += w * p[d:d + n]
            side[:, c0:c0 + 512] = out

    # the old grid of the site wins over its rectangle
    old = json.load(open(OLD_JSON))
    ob = np.fromfile(os.path.join(ROOT, 'data', old['file']), dtype='<i2').reshape(old['nz'], old['nx']).astype(np.float64) / 1000 + old['base']
    oi, ok_ = int(old['x0'] - X0), int(old['z0'] - Z0)
    before = hs[ok_:ok_ + old['nz'], oi:oi + old['nx']].copy()
    hs[ok_:ok_ + old['nz'], oi:oi + old['nx']] = ob
    print(f'old grid copied over {old["nx"]} x {old["nz"]} nodes; largest change {np.abs(before - ob).max():.3f} m')

    base = int(math.floor(hs.min()))
    cm = np.rint((hs - base) * 100)
    assert cm.max() < 32767, 'the relief is too high for int16 cm above base'
    os.makedirs(TOWN, exist_ok=True)
    cm.astype('<i2').tofile(OUT_BIN)
    meta = dict(source='LĢIA airborne laser scan (CC BY 4.0), ground points (class 2)',
                heights='normal heights LAS-2000.5 (m) = base + value / 100', unit='cm',
                file='ground.bin', x0=X0, z0=Z0, cell=1, nx=NX, nz=NZ, base=base, frame=old['frame'],
                tiles=[os.path.basename(p)[:-4] for p in paths])
    json.dump(meta, open(OUT_JSON, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'heights {hs.min():.2f} .. {hs.max():.2f} m, wrote {OUT_JSON} and {OUT_BIN}')

    # building heights
    def grid_at(x, z):
        i = min(max(int(round(x - X0)), 0), NX - 1)
        k = min(max(int(round(z - Z0)), 0), NZ - 1)
        return float(hs[k, i])
    withh = 0
    for b in blds:
        ground = float(np.median([grid_at(x, z) for x, z in b['pts']]))
        b['y0'] = round(ground, 2)
        pts = np.concatenate(b['_hs']) if b['_hs'] else np.zeros(0)
        if len(pts) >= 8:
            top = float(np.percentile(pts, 90))
            b['h'] = round(max(2.2, top - ground), 2)
            b['ridge'] = bool(float(np.percentile(pts, 95)) - float(np.percentile(pts, 50)) > 1.0)
            withh += 1
        else:
            b['h'], b['ridge'] = None, None
        del b['_box'], b['_hs']
    json.dump(town, open(bpath, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'buildings with a height: {withh} of {len(blds)} ({100 * withh / max(1, len(blds)):.0f} %), wrote {bpath}')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Reads the park behind house 16 from the laser scan and the satellite image, and writes data/park.json (in git).

The park (owner, 2026-12-22: "behind house 16 there is a park", the point 55.8459075, 26.4837063 = game (34.4, 91.7))
is the OpenStreetMap wood way 1292405621 (data/randene/osm_tower.json): PARK, game (x, z). It is inside the site
rectangle: blender/build_park.py puts the trees into the site (not into the tiles of the territory).

Sources:
- The airborne laser scan of Latvia (LĢIA, CC BY 4.0; tools/extract_ground.py downloads the tiles to data/lidar/):
  the vegetation points (classes 3, 4, 5) of the tiles TILES above the ground of data/ground.json give a canopy
  height model on a 1 m grid (`chm`). Its local maxima are the tree tops (`tops`): the position and the height of
  each tree of the park come from the scan. Under the closed canopy the scan sees only the dominant tops: there
  more trees stand between them with the height of the canopy at their place (`fill`; the owner: "the park is like
  a forest, dense, the trees higher than the 5-storey house"). Low vegetation between the trees is scrub (`scrub`).
  Where the canopy is high and closed, the ground is leaf litter (`floor`: star polygons from several centres; they
  can overlap, build_site.py `ground` takes their union).
- Esri World Imagery, zoom 20 (reference only; the tiles are cached in data/park/esri/, not in git): the colour of
  the crown of each tree top. A pale, yellow-green crown is a willow ('w'; the owner: "in front of house 16 grows a
  willow, almost as high as the house"), a dark crown a deciduous tree of the wood ('d'). Without the network the
  class comes from the position only (the willows stand in the belt next to the house, z < 44), with a warning.

Output data/park.json: {source, frame: "game", poly: PARK, clear: PARK grown by CLEAR_PAD, floor: [[[x, z], ...], ...],
trees: [[x, z, h, "w" | "d"], ...] (the foot of the tree, the height of the top above the ground), fill: [[x, z, h, c], ...],
scrub: [[x, z, h], ...]}.

Run (inside Blender: its Python has numpy, and bpy reads the JPEG tiles):
  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P tools/extract_park.py
"""
import importlib.util
import json
import math
import os
import sys
import urllib.request

import numpy as np

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
from geo import Frame, grow, inside  # noqa: E402

OUT = os.path.join(ROOT, 'data', 'park.json')
ESRI_DIR = os.path.join(ROOT, 'data', 'park', 'esri')
ESRI_URL = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{ty}/{tx}'
ESRI_Z = 20
TILES = ['2443-42-21', '2443-42-31']
VEG = {3, 4, 5}

# The wood of OpenStreetMap (way 1292405621) in the game frame.
PARK = [(-0.1, 72.9), (-15.9, 49.1), (-14.0, 42.9), (-9.5, 37.5), (-1.9, 32.2), (7.1, 27.2), (54.5, 24.1), (53.3, 77.6),
        (61.0, 128.8), (57.9, 148.7), (51.9, 162.5), (51.1, 170.3), (47.7, 183.1), (11.2, 164.9), (3.8, 157.4), (-1.7, 105.8)]
CLEAR_PAD = 6.0                     # the trees of the edge stand this far outside the ring of the map
BOX = (-24, 8, 76, 192)             # the grid: game x0, z0, x1, z1 (1 m cells)
TOP_MIN = 4.0                       # a tree top is at least this high
SCRUB = (1.5, 4.5)                  # the heights of the scrub
SCRUB_GAP, SCRUB_FROM_TREE, SCRUB_MAX = 2.5, 3.0, 160
FILL_MIN, FILL_GAP, FILL_MAX = 9.0, 4.5, 200     # the trees between the tops under the closed canopy
FLOOR_RAYS, FLOOR_CANOPY, FLOOR_MIN, FLOOR_GAP = 180, 9.0, 5.0, 4.0
FLOOR_LEFT, FLOOR_MAX = 150, 8          # more star polygons while this many m² of closed canopy are not covered
# Crown colour (sRGB 0..255, the mean of 13 × 13 px): the pale willows against the dark wood.
PALE = lambda R, G, B, z: ((R + G + B) / 3 > 95 and G > R + 8) or (z < 44 and (R + G + B) / 3 > 85 and G > R + 4)
# Control points of the classes (section 2k of AGENTS.md): the scan tops behind sections C and D, and in the wood.
CONTROL = {(44.5, 38.5): 'w', (40.5, 29.5): 'w', (50.5, 29.5): 'w', (45.5, 31.5): 'w', (32.5, 39.5): 'w', (18.5, 39.5): 'w',
           (29.5, 84.5): 'd', (25.5, 73.5): 'd'}


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(TOOLS, f'{name}.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ground_grid():
    g = json.load(open(os.path.join(ROOT, 'data', 'ground.json'), encoding='utf-8'))
    raw = np.fromfile(os.path.join(ROOT, 'data', g['file']), '<i2').reshape(g['nz'], g['nx']) / 1000.0 + g['base']
    return g, raw


def canopy(frame):
    """The canopy height model: the highest vegetation point above the ground in each 1 m cell of BOX (0 without
    points), smoothed by the mean of 3 × 3 cells."""
    eg = load('extract_ground')
    g, G = ground_grid()
    x0, z0, x1, z1 = BOX
    nx, nz = x1 - x0, z1 - z0
    corners = [frame.to_lks(x, z) for x in (x0, x1) for z in (z0, z1)]
    box = (min(c[0] for c in corners), min(c[1] for c in corners), max(c[0] for c in corners), max(c[1] for c in corners))
    chm = np.zeros((nz, nx))
    n = 0
    for tile in TILES:
        for E, N, h, _ in eg.points(eg.fetch(tile), VEG, box):
            x, z = frame.to_game(E, N)
            i, j = int(math.floor(x - x0)), int(math.floor(z - z0))
            if 0 <= i < nx and 0 <= j < nz:
                gi = min(max(int(round((x - g['x0']) / g['cell'])), 0), g['nx'] - 1)
                gj = min(max(int(round((z - g['z0']) / g['cell'])), 0), g['nz'] - 1)
                hh = h - G[gj, gi]
                n += 1
                if hh > chm[j, i]:
                    chm[j, i] = hh
    p = np.pad(chm, 1, mode='edge')
    s = sum(p[a:a + nz, b:b + nx] for a in range(3) for b in range(3)) / 9
    print(f'park: {n} vegetation points, canopy max {chm.max():.1f} m')
    return s


def tops(s, clear):
    """The tree tops: local maxima of the smoothed canopy (window radius by the height) inside `clear`, taken from
    the highest down with a gap that grows with the height. [(x, z, h)]"""
    x0, z0 = BOX[0], BOX[1]
    nz, nx = s.shape
    cands = []
    for j in range(nz):
        for i in range(nx):
            h = s[j, i]
            if h < TOP_MIN:
                continue
            x, z = x0 + i + 0.5, z0 + j + 0.5
            if not inside(clear, x, z):
                continue
            r = int(round(min(3.0, max(1.5, 0.12 * h + 0.5))))
            if h >= s[max(0, j - r):j + r + 1, max(0, i - r):i + r + 1].max() - 1e-9:
                cands.append((h, x, z))
    cands.sort(reverse=True)
    out = []
    for h, x, z in cands:
        gap = max(2.5, 0.18 * h)
        if all((x - t[0]) ** 2 + (z - t[1]) ** 2 >= gap * gap for t in out):
            out.append((x, z, float(h)))
    return out


def scrub(s, clear, trees):
    """Low vegetation between the trees: cells of SCRUB height inside `clear`, SCRUB_FROM_TREE from each tree top,
    from the highest down with a gap of SCRUB_GAP; at most SCRUB_MAX. [(x, z, h)]"""
    x0, z0 = BOX[0], BOX[1]
    nz, nx = s.shape
    lo, hi = SCRUB
    cands = sorted(((s[j, i], x0 + i + 0.5, z0 + j + 0.5) for j in range(nz) for i in range(nx) if lo <= s[j, i] < hi), reverse=True)
    tx = np.array([t[0] for t in trees])
    tz = np.array([t[1] for t in trees])
    out = []
    for h, x, z in cands:
        if not inside(clear, x, z) or np.min((tx - x) ** 2 + (tz - z) ** 2) < SCRUB_FROM_TREE ** 2:
            continue
        if all((x - q[0]) ** 2 + (z - q[1]) ** 2 >= SCRUB_GAP ** 2 for q in out):
            out.append((x, z, float(h)))
            if len(out) == SCRUB_MAX:
                break
    return out


def fill(s, clear, trees):
    """The trees between the tops under the closed canopy: cells inside `clear` with a canopy of FILL_MIN and more,
    FILL_GAP from each top and from each other, the highest canopy first; at most FILL_MAX. [(x, z, h)]"""
    x0, z0 = BOX[0], BOX[1]
    nz, nx = s.shape
    cands = sorted(((s[j, i], x0 + i + 0.5, z0 + j + 0.5) for j in range(nz) for i in range(nx) if s[j, i] >= FILL_MIN), reverse=True)
    out = list(trees)
    n = 0
    for h, x, z in cands:
        if not inside(clear, x, z):
            continue
        if all((x - q[0]) ** 2 + (z - q[1]) ** 2 >= FILL_GAP ** 2 for q in out):
            out.append((x, z, float(h)))
            n += 1
            if n == FILL_MAX:
                break
    return out[len(trees):]


def canopy_mask(s, clear):
    """The cells under the closed canopy: the mean of 5 × 5 cells is FLOOR_CANOPY and more, inside `clear`."""
    x0, z0 = BOX[0], BOX[1]
    nz, nx = s.shape
    p = np.pad(s, 2, mode='edge')
    m = sum(p[a:a + nz, b:b + nx] for a in range(5) for b in range(5)) / 25
    mask = m >= FLOOR_CANOPY
    for j, i in zip(*np.nonzero(mask)):
        if not inside(clear, x0 + i + 0.5, z0 + j + 0.5):
            mask[j, i] = False
    return mask, m


def floor(s, clear):
    """The leaf litter under the closed canopy: star polygons (as the mud of the pond). The first centre is the cell
    with the highest mean canopy; while FLOOR_LEFT m² of the closed canopy are not covered, the next centre is the
    uncovered cell with the highest mean canopy (at most FLOOR_MAX polygons; they overlap). A ray of a star is
    stopped where the mean canopy of 5 × 5 cells stays under FLOOR_CANOPY for FLOOR_GAP metres (a smaller gap in the
    canopy does not end the litter) or the point leaves `clear`."""
    x0, z0 = BOX[0], BOX[1]
    mask, m = canopy_mask(s, clear)
    left = mask.copy()
    polys = []
    while left.sum() >= FLOOR_LEFT and len(polys) < FLOOR_MAX:
        j, i = np.unravel_index(np.argmax(np.where(left, m, -1.0)), m.shape)
        poly = _star(s, clear, x0 + i + 0.5, z0 + j + 0.5)
        polys.append(poly)
        for jj, ii in zip(*np.nonzero(left)):
            if inside(poly, x0 + ii + 0.5, z0 + jj + 0.5):
                left[jj, ii] = False
    print(f'park: litter {len(polys)} polygons cover {mask.sum() - left.sum()} of {mask.sum()} m² of closed canopy')
    return polys


def _star(s, clear, cx, cz):
    x0, z0 = BOX[0], BOX[1]
    nz, nx = s.shape
    angs = np.linspace(0, 2 * math.pi, FLOOR_RAYS, endpoint=False)
    radii = []
    for a in angs:
        r = last = FLOOR_MIN
        while r - last <= FLOOR_GAP:
            x, z = cx + (r + 0.5) * math.cos(a), cz + (r + 0.5) * math.sin(a)
            i, j = int(math.floor(x - x0)), int(math.floor(z - z0))
            if not inside(clear, x, z) or not (2 <= i < nx - 2 and 2 <= j < nz - 2):
                break
            r += 0.5
            if s[j - 2:j + 3, i - 2:i + 3].mean() >= FLOOR_CANOPY:
                last = r
        radii.append(last)
    radii = np.array(radii)
    for _ in range(2):
        radii = (np.roll(radii, 1) + 2 * radii + np.roll(radii, -1)) / 4
    return [(round(cx + r * math.cos(a), 1), round(cz + r * math.sin(a), 1)) for a, r in zip(angs, radii)]


# ----------------------------------------------------------------------------- the crown colour

def mercator(lat, lon):
    """WGS-84 -> Web-Mercator tile coordinates (x, y) at ESRI_Z (fractions of a tile)."""
    n = 2 ** ESRI_Z
    x = (lon + 180) / 360 * n
    y = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n
    return x, y


class Imagery:
    """The Esri tiles round `ring`: `rgb(x, z)` = the mean sRGB (0..255) of 13 × 13 px at a game point, or None
    when the tiles cannot be read."""

    def __init__(self, frame, ring):
        self.frame = frame
        self.tiles = {}
        self.ok = True
        try:
            import bpy
        except ImportError:
            print('park: no bpy: the crown colours are not read (run the script inside Blender)')
            self.ok = False
            return
        pts = [mercator(*frame.game_to_wgs(x, z)) for x, z in grow(ring, 10.0)]
        tx0, tx1 = int(min(p[0] for p in pts)), int(max(p[0] for p in pts))
        ty0, ty1 = int(min(p[1] for p in pts)), int(max(p[1] for p in pts))
        os.makedirs(ESRI_DIR, exist_ok=True)
        for ty in range(ty0, ty1 + 1):
            for tx in range(tx0, tx1 + 1):
                path = os.path.join(ESRI_DIR, f'{ESRI_Z}_{ty}_{tx}.jpg')
                if not os.path.exists(path):
                    url = ESRI_URL.format(z=ESRI_Z, ty=ty, tx=tx)
                    try:
                        urllib.request.urlretrieve(url, path + '.part')
                        os.replace(path + '.part', path)
                    except Exception as e:  # noqa: BLE001
                        print(f'park: cannot download {url}: {e}: the crown classes come from the position only')
                        self.ok = False
                        return
                img = bpy.data.images.load(path, check_existing=True)
                w, h = img.size
                a = np.empty(w * h * 4, np.float32)
                img.pixels.foreach_get(a)
                self.tiles[(tx, ty)] = a.reshape(h, w, 4)[::-1, :, :3] * 255.0      # row 0 = the top of the tile
        print(f'park: imagery tiles {tx0}..{tx1} x {ty0}..{ty1} ({len(self.tiles)})')

    def rgb(self, x, z):
        if not self.ok:
            return None
        mx, my = mercator(*self.frame.game_to_wgs(x, z))
        tx, ty = int(mx), int(my)
        px, py = int((mx - tx) * 256), int((my - ty) * 256)
        # a 13 × 13 window that can reach into the neighbour tiles
        acc, n = np.zeros(3), 0
        for dy in range(-6, 7):
            for dx in range(-6, 7):
                X, Y = px + dx, py + dy
                t = self.tiles.get((tx + (X // 256), ty + (Y // 256)))
                if t is None:
                    continue
                acc += t[Y % 256, X % 256]
                n += 1
        return acc / n if n else None


def main():
    frame = Frame()
    clear = [(round(x, 2), round(z, 2)) for x, z in grow(PARK, CLEAR_PAD)]
    s = canopy(frame)
    trees = tops(s, clear)
    imagery = Imagery(frame, PARK)

    def classify(x, z):
        c = imagery.rgb(x, z)
        if c is None:
            return 'w' if z < 44 else 'd'
        return 'w' if PALE(c[0], c[1], c[2], z) else 'd'

    rows, classes = [], {'w': 0, 'd': 0}
    for x, z, h in trees:
        cls = classify(x, z)
        classes[cls] += 1
        rows.append([x, z, round(h, 1), cls])
    bad = [(p, want, got) for p, want in CONTROL.items() for got in [next((r[3] for r in rows if (r[0], r[1]) == p), None)] if got != want]
    if bad:
        print('park: control points differ:', bad)
    fl = floor(s, clear)
    fi = [(x, z, h, classify(x, z)) for x, z, h in fill(s, clear, trees)]
    sc = scrub(s, clear, trees + [f[:3] for f in fi])
    hs = [t[2] for t in trees]
    hist = np.histogram(hs, bins=[4, 8, 12, 16, 20, 24, 40])[0].tolist()
    data = dict(
        source='LĢIA laser scan 2013–2019 (CC BY 4.0), vegetation classes 3-5 above data/ground.json; the crown colour '
               'from Esri World Imagery z20 (reference); the wood of OpenStreetMap way 1292405621. tools/extract_park.py',
        frame='game', poly=PARK, clear=clear, floor=fl,
        trees=[[round(x, 1), round(z, 1), h, c] for x, z, h, c in rows],
        fill=[[round(x, 1), round(z, 1), round(h, 1), c] for x, z, h, c in fi],
        scrub=[[round(x, 1), round(z, 1), round(h, 1)] for x, z, h in sc])
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(',', ':'))
    print(f'park: trees {len(rows)} (w {classes["w"]}, d {classes["d"]}), heights 4-8/8-12/12-16/16-20/20-24/24+ {hist}, '
          f'fill {len(fi)} (w {sum(f[3] == "w" for f in fi)}), scrub {len(sc)}, floor {len(fl)} polygons -> {os.path.relpath(OUT, ROOT)}')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Reads the drawings of Kalkūnes iela 18 and writes data/k18/plan.json.

Source: data/k18/model/linework_mm.json, the line segments of the sheets AR-2 (basement), AR-3 (1st floor) and
AR-4 (2nd floor), in millimetres. All sheets have one origin: axis 1 / axis A. +X goes from axis 1 to axis 6,
+Y from axis A to axis J. The output is in metres, in the same coordinates.

A wall on a sheet is the strip between two parallel lines. The script pairs each line with the nearest parallel
line on its right (or above it) and keeps the strips that are 0.05 to 0.70 m thick. A door is a short line (a tick)
that crosses a wall strip and sticks out of it; a short line across the strip on each side of the tick gives the
width of the door.
The stair halls, the loggias and the window symbols are not walls: the build script (blender/build_k18.py) makes
them from the numbers in BLOCKS.

Run:  python3 tools/extract_k18.py            writes data/k18/plan.json
      python3 tools/extract_k18.py --svg DIR  also writes one check drawing per level (walls red, doors green)
"""
import json, math, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'data', 'k18', 'model', 'linework_mm.json')
OUT = os.path.join(ROOT, 'data', 'k18', 'plan.json')

# level -> (sheet, layers, largest wall thickness). The basement has solid blocks of 0.78 m beside the stairs and no
# room that narrow; the floors have toilets of 0.8 m.
LEVELS = {'B0': ('B0_AR2', ('BASE', 'DETAIL'), 0.82), 'F1': ('L1_AR3', ('BASE',), 0.70), 'F2': ('L2_AR4', ('BASE',), 0.70)}

# Numbers read from sheet AR-3. A long block (B1..B4) has its street doors on the side of the smaller Y; `a` runs
# along +X and `d` (depth) along +Y. B5 has its street doors on the side of the smaller X: `a` runs along -Y and `d`
# along +X, so that in every block `a` grows from the left hand to the right hand of a person who walks in.
#   x, y     outer faces of the block (the walls inside this box are kept)
#   front    outer face of the entrance facade (d = 0). The wall with the street doors is at d = -1.05 .. -0.80: the
#            stair hall of a long block stands out of the facade. B5 has no such facade line: `front` is 1.054 m
#            behind the outer face of its door wall (x = 1.238).
#   rear     outer face of the wall behind the loggias (long blocks)
#   stair    inner faces of the two walls of the stair hall, left and right
#   inner    inner faces of the two end walls (long blocks)
#   land     inner face of the wall behind the floor landing
#   loggia   outer face of the loggia parapets (long blocks)
BLOCKS = {
    'B1': dict(x=(12.084, 28.844), inner=(12.589, 28.202), y=(0.000, 9.220), front=0.000, rear=9.220, stair=(19.102, 21.890), land=4.288, loggia=10.386),
    'B2': dict(x=(28.202, 45.405), inner=(28.743, 44.763), y=(2.410, 11.540), front=2.410, rear=11.540, stair=(35.795, 38.463), land=6.501, loggia=12.715),
    'B3': dict(x=(44.763, 61.415), inner=(45.405, 60.782), y=(4.810, 13.890), front=4.810, rear=13.890, stair=(51.681, 54.488), land=9.202, loggia=15.063),
    'B4': dict(x=(60.782, 77.495), inner=(61.415, 76.853), y=(7.190, 16.410), front=7.190, rear=16.410, stair=(67.649, 70.546), land=11.669, loggia=17.721),
    # the wing: three boxes (the part with the loggias on the end, the band of the stair hall, the part with the
    # loggias on both sides)
    'B5': dict(boxes=((0.000, 20.471, 13.180, 27.870), (1.238, 17.373, 13.180, 20.875), (2.191, 10.680, 11.260, 17.749)),
               front=2.292, stair=(20.471, 17.749), land=7.620),
}


def rois():
    out = []
    for b in BLOCKS.values():
        if 'boxes' in b:
            out += list(b['boxes'])
        else:
            out.append((b['x'][0], b['y'][0], b['x'][1], b['y'][1]))
    return out


def stair_voids(level):
    """Inside of each stair hall: the flights, the partition between them and the walls of the street doors."""
    out = []
    for name, b in BLOCKS.items():
        if name == 'B5':
            out.append((b['front'] - 1.07, b['stair'][1] + 0.01, b['land'] - 0.01, b['stair'][0] - 0.01))
        else:
            out.append((b['stair'][0] + 0.01, b['front'] - 1.3, b['stair'][1] - 0.01, b['land'] - 0.01))
    return out


def merge_lines(segs, tol=0.004):
    """Axis-aligned segments -> ({x: [(y0, y1)]}, {y: [(x0, x1)]}) with collinear pieces merged."""
    V, H = {}, {}
    for a, b, c, d in segs:
        if abs(a - c) < 0.004 and abs(b - d) > 0.004:
            V.setdefault(round((a + c) / 2, 3), []).append((min(b, d), max(b, d)))
        elif abs(b - d) < 0.004 and abs(a - c) > 0.004:
            H.setdefault(round((b + d) / 2, 3), []).append((min(a, c), max(a, c)))

    def norm(D):
        groups = []
        for k in sorted(D):
            if groups and k - groups[-1][-1] <= tol:
                groups[-1].append(k)
            else:
                groups.append([k])
        out = {}
        for g in groups:
            merged = []
            for a, b in sorted(i for k in g for i in D[k]):
                if merged and a <= merged[-1][1] + 0.003:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            out[round(sum(g) / len(g), 3)] = [tuple(m) for m in merged]
        return out
    return norm(V), norm(H)


def strips(lines, tmin=0.05, tmax=0.70, minlen=0.25):
    """Strips between each line and the nearest parallel line beside it: [(c0, c1, a, b)]."""
    keys = sorted(lines)
    out = []
    for i, c0 in enumerate(keys):
        for a, b in lines[c0]:
            rest = [(a, b)]
            for c1 in keys[i + 1:]:
                if c1 - c0 > tmax or not rest:
                    break
                if c1 - c0 < tmin:
                    continue
                left = []
                for ra, rb in rest:
                    cur = ra
                    for p, q in lines[c1]:
                        lo, hi = max(ra, p), min(rb, q)
                        if hi - lo > 1e-6:
                            if hi - lo >= minlen:
                                out.append((c0, c1, lo, hi))
                            if lo - cur > 1e-6:
                                left.append((cur, lo))
                            cur = max(cur, hi)
                    if rb - cur > 1e-6:
                        left.append((cur, rb))
                rest = left
    return out


def extend(rects, lines):
    """Makes the strips meet at corners. A strip ends where one of its two lines ends. At an L corner the other line
    runs on to the outer face of the wall across: the strip runs on with it. At a T joint the line is cut only for
    the thickness of the wall that joins: the strip runs on to the place where the line starts again."""
    def piece(c, v):
        return next(((a, b) for a, b in lines[c] if a - 0.004 <= v <= b + 0.004), None)

    out = []
    for c0, c1, a, b in rects:
        ends = [a, b]
        for side, sign in ((0, -1), (1, 1)):
            v = ends[side]
            p0, p1 = piece(c0, v), piece(c1, v)
            if not p0 or not p1:
                continue
            e0, e1 = p0[side], p1[side]
            (stop, go, cs) = (e0, e1, c0) if (e0 - e1) * sign < 0 else (e1, e0, c1)   # `cs`: the line that stops first
            if abs(go - stop) < 0.004:
                continue
            if abs(go - stop) <= 0.7:
                ends[side] = go
                continue
            nxt = [q[1 - side] for q in lines[cs] if 0.004 < (q[1 - side] - stop) * sign <= 0.7]
            if nxt:
                ends[side] = min(nxt) if sign > 0 else max(nxt)
        out.append((c0, c1, ends[0], ends[1]))
    return out


def clip(r, box):
    x0, y0, x1, y1 = max(r[0], box[0]), max(r[1], box[1]), min(r[2], box[2]), min(r[3], box[3])
    return (x0, y0, x1, y1) if x1 - x0 > 0.03 and y1 - y0 > 0.03 else None


def inside(p, box, pad=0.0):
    return box[0] - pad <= p[0] <= box[2] + pad and box[1] - pad <= p[1] <= box[3] + pad


def doors_of(raw, walls, V, H):
    """Ticks across the wall strips. Returns door boxes (x0, y0, x1, y1): the piece of the strip that the door opens."""
    def on_line(lines, c, v):
        return any(abs(k - c) < 0.006 and any(a - 0.003 <= v <= b + 0.003 for a, b in ivs) for k, ivs in lines.items())

    out = []
    # a tick can be drawn in pieces: the merged lines give it whole
    ticks = [(True, y, a, b) for y, ivs in H.items() for a, b in ivs] + [(False, x, a, b) for x, ivs in V.items() for a, b in ivs]
    for horizontal, c, t0, t1 in ticks:
        if not 0.2 <= t1 - t0 <= 1.0:
            continue
        # the tick runs along `t` (0 = x, 1 = y) at the coordinate `c` of the other axis
        t = 0 if horizontal else 1
        across = V if horizontal else H
        for w in walls:
            w0, w1, l0, l1 = (w[0], w[2], w[1], w[3]) if horizontal else (w[1], w[3], w[0], w[2])   # thickness, length
            if w1 - w0 > 0.45 or l1 - l0 < w1 - w0 or not l0 + 0.15 < c < l1 - 0.15:
                continue
            if t0 > w0 + 0.02 or t1 < w1 - 0.02 or max(w0 - t0, t1 - w1) < 0.08:
                continue
            # an end that sticks out of the strip is free: a wall line ends at a line across it
            if (w0 - t0 >= 0.08 and on_line(across, t0, c)) or (t1 - w1 >= 0.08 and on_line(across, t1, c)):
                continue
            # the ends of the door box: short lines across the strip on each side of the tick
            lo, hi = c - 0.445, c + 0.445
            for q in raw:
                if abs(q[t] - w0) < 0.02 and abs(q[t + 2] - w1) < 0.02 or abs(q[t] - w1) < 0.02 and abs(q[t + 2] - w0) < 0.02:
                    if abs(q[1 - t] - q[3 - t]) < 0.004:
                        e = q[1 - t]
                        if 0.3 < c - e < 0.7:
                            lo = max(lo, e) if lo != c - 0.445 else e
                        if 0.3 < e - c < 0.7:
                            hi = min(hi, e) if hi != c + 0.445 else e
            box = (w0, lo, w1, hi) if horizontal else (lo, w0, hi, w1)
            box = tuple(round(v, 3) for v in box)
            if not any(all(abs(box[k] - o[0][k]) < 0.05 for k in range(4)) for o in out):
                out.append((box, (horizontal, c, t0, t1)))
            break
    return out


def bays(H, b):
    """Loggia bays of a long block: the parapet line just inside the outer face, one piece per bay."""
    out = set()
    for y, ivs in H.items():
        if b['loggia'] - 0.06 <= y <= b['loggia'] - 0.02:
            for a, c in ivs:
                if 2.3 <= c - a <= 3.3 and b['x'][0] - 0.1 <= a and c <= b['x'][1] + 0.1:
                    out.add((round(a, 3), round(c, 3)))
    return sorted(out)


def windows(H, b):
    """Windows of the entrance facade of a long block: the line of the sill symbol, 0.3 to 0.4 m in front of it."""
    out = set()
    for y, ivs in H.items():
        if b['front'] - 0.40 <= y <= b['front'] - 0.30:
            for a, c in ivs:
                if 0.6 <= c - a <= 2.0 and b['x'][0] < a and c < b['x'][1] and not b['stair'][0] - 0.5 < (a + c) / 2 < b['stair'][1] + 0.5:
                    out.add((round(a, 3), round(c, 3)))
    return sorted(out)


def extract(level, data):
    sheet, layers, tmax = LEVELS[level]
    raw = [tuple(v / 1000 for v in s) for layer in layers for s in data[sheet].get(layer, [])]
    V, H = merge_lines(raw)
    voids = stair_voids(level)

    def walls_of(ticks):
        # a strip with a tick as one of its lines is not a wall
        def real(lines_horizontal, c0, c1, a, b):
            return not any(h == lines_horizontal and min(abs(c - c0), abs(c - c1)) < 0.004 and t0 < b and a < t1 for h, c, t0, t1 in ticks)
        rects = [(c0, a, c1, b) for c0, c1, a, b in extend([s for s in strips(V, tmax=tmax) if real(False, *s)], V)]
        rects += [(a, c0, b, c1) for c0, c1, a, b in extend([s for s in strips(H, tmax=tmax) if real(True, *s)], H)]
        walls = []
        for r in rects:
            centre = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
            if any(inside(centre, v) for v in voids):
                continue
            for box in rois():
                c = clip(r, box)
                if c and c not in walls:
                    walls.append(c)
        return walls

    found = doors_of(raw, walls_of([]), V, H)
    walls = walls_of([t for _, t in found])
    # not doors: the sill symbols of the windows in the entrance facades, the street doors (build_k18.py makes them)
    fronts = [(b['x'][0], b['front'] - 0.05, b['x'][1], b['front'] + 0.4) for b in BLOCKS.values() if 'x' in b]
    doors = [d for d, _ in found
             if not any(inside(((d[0] + d[2]) / 2, (d[1] + d[3]) / 2), v) for v in voids + fronts)]
    out = dict(walls=[[round(v, 3) for v in w] for w in walls], doors=[list(d) for d in doors])
    if level != 'B0':
        out['bays'] = {n: bays(H, b) for n, b in BLOCKS.items() if 'loggia' in b}
        out['windows'] = {n: windows(H, b) for n, b in BLOCKS.items() if 'loggia' in b}
    return out, raw


def svg(level, plan, raw, path):
    s, x0, y0, x1, y1 = 16, -2, -4, 79, 31
    P = lambda x, y: ((x - x0) * s, (y1 - y) * s)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{(x1 - x0) * s}" height="{(y1 - y0) * s}"><rect width="100%" height="100%" fill="white"/>']
    for a, b, c, d in raw:
        p, q = P(a, b), P(c, d)
        o.append(f'<line x1="{p[0]:.1f}" y1="{p[1]:.1f}" x2="{q[0]:.1f}" y2="{q[1]:.1f}" stroke="#999" stroke-width="0.6"/>')
    for rs, col in ((plan['walls'], '#e0303088'), (plan['doors'], '#00b050cc')):
        for a, b, c, d in rs:
            p, q = P(a, d), P(c, b)
            o.append(f'<rect x="{p[0]:.1f}" y="{p[1]:.1f}" width="{q[0] - p[0]:.1f}" height="{q[1] - p[1]:.1f}" fill="{col}"/>')
    o.append('</svg>')
    with open(path, 'w') as fh:
        fh.write('\n'.join(o))


def main():
    data = json.load(open(SRC, encoding='utf-8'))
    plan = dict(source='data/k18/model/linework_mm.json (AR-2, AR-3, AR-4)', units='m', blocks=BLOCKS, levels={})
    svg_dir = sys.argv[sys.argv.index('--svg') + 1] if '--svg' in sys.argv else None
    for level in LEVELS:
        plan['levels'][level], raw = extract(level, data)
        lv = plan['levels'][level]
        print(level, len(lv['walls']), 'walls', len(lv['doors']), 'doors',
              {n: (len(lv['bays'][n]), len(lv['windows'][n])) for n in lv.get('bays', {})})
        if svg_dir:
            svg(level, lv, raw, os.path.join(svg_dir, f'k18_{level}.svg'))
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(plan, fh, ensure_ascii=False)
    print('wrote', OUT)


if __name__ == '__main__':
    main()

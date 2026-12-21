"""Check the walls of the static model for two faults:
1. coplanar overlapping faces that face the same way and have different materials (they flicker: z-fighting);
2. gaps where a wall stops short of the wall it meets (wall_end) and no other wall fills the space (see-through).

Run with the Python of Blender:
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python tools/check_overlaps.py
The geometry is built in memory only; nothing is exported. Faces that touch other geometry and face into it are
listed too (they are hidden): check the plane and the rectangles of each pair before you change the model.
"""
import os
import types
from collections import defaultdict

P = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'blender', 'build_k16.py')
g = {'__file__': P, '__name__': 'k16_check'}
exec(open(P).read(), g)
BOXES = []      # every wall piece as built: X0, X1 (world), y0, y1 (plan), z0, z1
build_wall = g['add_wall']


def recording_add_wall(gg, lvl, t, along_x, u0, u1, line, th, za, zb):
    x0, x1, y0, y1 = (u0, u1, line - th / 2, line + th / 2) if along_x else (line - th / 2, line + th / 2, u0, u1)
    BOXES.append((*sorted((t.X(x0), t.X(x1))), y0, y1, za, zb))
    return build_wall(gg, lvl, t, along_x, u0, u1, line, th, za, zb)


g['add_wall'] = recording_add_wall
g['collect_rooms']()
for lvl in g['LEVELS']:
    g['build_level'](lvl)
for sec in g['SECTIONS']:
    g['build_stairs'](sec)
g['build_envelope']()
g['place_lights']()
g['FURN'].house16(types.SimpleNamespace(**g))     # the furniture of the flats (deco): its faces must not touch the walls

PLANE_TOL = 0.003   # faces closer than 3 mm count as coplanar
groups = defaultdict(list)
for obj in ('solid', 'deco'):
    G = g['GEO'][obj]
    for i, f in enumerate(G.F):
        pts = [G.V[k] for k in f]
        n = g['newell'](pts)
        ax = max(range(3), key=lambda a: abs(n[a]))
        if abs(n[ax]) < 0.999:
            continue
        a, b = [k for k in range(3) if k != ax]
        off = sum(p[ax] for p in pts) / len(pts)
        rect = (min(p[a] for p in pts), max(p[a] for p in pts), min(p[b] for p in pts), max(p[b] for p in pts))
        groups[(ax, n[ax] > 0, round(off / PLANE_TOL))].append((rect, f'{obj}:{G.M[i]}', off))

pairs = defaultdict(lambda: [0, 0.0, None])
for (ax, pos, _), fs in groups.items():
    fs.sort(key=lambda f: f[0][0])
    for i, (r, m, off) in enumerate(fs):
        for r2, m2, _ in fs[i + 1:]:
            if r2[0] >= r[1]:
                break
            ox, oy = min(r[1], r2[1]) - max(r[0], r2[0]), min(r[3], r2[3]) - max(r[2], r2[2])
            if ox > 1e-3 and oy > 1e-3 and m.split(':')[1] != m2.split(':')[1]:
                p = pairs[tuple(sorted((m, m2)))]
                p[0] += 1
                p[1] += ox * oy
                p[2] = p[2] or ('xyz'[ax], '+' if pos else '-', round(off, 3), [round(v, 2) for v in r], [round(v, 2) for v in r2])
print('pairs of different materials:', len(pairs))
for k, (n, area, ex) in sorted(pairs.items(), key=lambda kv: -kv[1][1]):
    print(f'{k[0]:>22} | {k[1]:<22} {n:5d} faces {area:7.2f} m2  e.g. plane {ex[0]}{ex[1]} = {ex[2]}: {ex[3]} / {ex[4]}')

# gaps: the middle of each stopped-short end, 1 m above the floor, must lie inside another wall piece
short, gaps = 0, []
for lvl in g['LEVELS']:
    for sec, (off, sign, src) in g['SECTIONS'].items():
        t = g['Tr'](off, sign)
        d = g['level_data'](lvl, sec)
        opening_ends = [p for o in d['openings'] for p in ((o['box'][0], o['box'][1]), (o['box'][2], o['box'][3]))]
        z = g['EL'][lvl] + 1.0
        for w in d['walls']:
            x0, y0, x1, y1 = w['box']
            along_x = abs(y0 - y1) < 0.02
            u0, u1, line = (x0, x1, y0) if along_x else (y0, y1, x0)
            if u1 - u0 < 0.02 or g['is_stair_front'](lvl, along_x, line, u0, u1):
                continue
            for u, side, px, py in ((u0, -1, x0, y0), (u1, 1, x1, y1)):
                if any(abs(px - a) < 0.03 and abs(py - b) < 0.03 for a, b in opening_ends):
                    continue
                e = g['wall_end'](d, along_x, line, u, side, w['t'])
                if e >= 0:
                    continue
                short += 1
                um = u + side * e / 2
                sx, sy = (um, line) if along_x else (line, um)
                X = t.X(sx)
                if not any(b[0] - 1e-4 <= X <= b[1] + 1e-4 and b[2] - 1e-4 <= sy <= b[3] + 1e-4 and b[4] <= z <= b[5] for b in BOXES):
                    gaps.append((lvl, sec, round(X, 2), round(sy, 2)))
print(f'wall ends stopped short: {short}, gaps: {len(gaps)}')
for gap in gaps:
    print('  gap at level {}, section {}: X {}, plan y {}'.format(*gap))

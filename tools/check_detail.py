"""Check the detailed houses (blender/build_detail.py) for the faults that a player sees. All lists must be empty.

    blender -b --factory-startup -P tools/check_detail.py -- --tiles i,j[;i,j...] [--houses id,...]

The houses are built in memory with the options of build_detail.py; nothing is exported. Exit code 1 with a fault.
    coplanar      two faces in one plane (3 mm, any direction, any material: the walls are drawn from both sides) that
                  share more than 1 cm2: they flicker. Decals are left out (they are checked against each other).
    degenerate    faces without an area
    normals       faces of the outer walls and roofs that look into the house
    gaps          rays from inside of a closed shell that get out between the faces
    uv            texels denser or sparser than 0.5..2 of the size of the material, or stretched more than 1.5 times
    outside       houses that meet each other, a road, a street part; things in the air or in the ground (5 cm)
    street        the checks of detail_street.py; its meshes against the houses
    doors         leaves that meet the furniture or a wall on their way
    rooms         no lamp or no switch, furniture before a window, errors of the plan (reach, daylight, heads)
"""
import math
import os
import sys
from collections import defaultdict

import bpy
import numpy as np
from types import SimpleNamespace

from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'blender'))
import build_detail as bd  # noqa: E402

TOL = 0.003
AREA = 1e-4
FIT = {'dt_in_carpet', 'dt_in_carpet_wall', 'dt_in_props', 'dt_ex_props', 'dt_glass', 'dt_st_shrub', 'dt_decal'}      # their uvs are not in metres


def clip(poly, a, b):
    """The part of a convex polygon on the left of the line a -> b."""
    out = []
    f = lambda p: (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    for p, q in zip(poly, poly[1:] + poly[:1]):
        s, t = f(p), f(q)
        if s >= 0:
            out.append(p)
        if (s > 0 > t) or (s < 0 < t):
            w = s / (s - t)
            out.append((p[0] + (q[0] - p[0]) * w, p[1] + (q[1] - p[1]) * w))
    return out


def area2(p):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2


def convex(p):
    s = [(b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) for a, b, c in zip(p, p[1:] + p[:1], p[2:] + p[:2])]
    return min(s) >= -1e-9 or max(s) <= 1e-9


def coplanar(geos, where):
    """Overlaps of any two faces in one plane, for planes of any direction."""
    groups = defaultdict(list)
    for label, g in geos:
        for fi, f in enumerate(g.F):
            pts = [g.V[i] for i in f]
            n = np.array(bd.k16.newell(pts))
            i = int(np.argmax(np.abs(n) > 0.3))
            if n[i] < 0:
                n = -n
            d = float(np.mean([np.dot(n, p) for p in pts]))
            key = tuple(np.round(n, 2))
            groups[key].append((d, n, pts, f'{label}:{g.M[fi]}', fi))
    out = {}
    for fs in groups.values():
        fs.sort(key=lambda f: f[0])
        n = fs[0][1]
        ax = Vector(n).orthogonal().normalized()
        ay = Vector(n).cross(ax)
        P2 = [[(Vector(p).dot(ax), Vector(p).dot(ay)) for p in f[2]] for f in fs]
        P2 = [p if area2(p) > 0 else p[::-1] for p in P2]
        bb = [(min(p[0] for p in q), max(p[0] for p in q), min(p[1] for p in q), max(p[1] for p in q)) for q in P2]
        for i, f in enumerate(fs):
            for j in range(i + 1, len(fs)):
                if fs[j][0] - f[0] >= TOL + 0.02:       # a tilt within the group moves the offset: measured below
                    break
                if bb[i][0] >= bb[j][1] or bb[j][0] >= bb[i][1] or bb[i][2] >= bb[j][3] or bb[j][2] >= bb[i][3]:
                    continue
                if np.dot(f[1], fs[j][1]) < 0.99999:
                    continue
                c = P2[i]
                for a, b in zip(P2[j], P2[j][1:] + P2[j][:1]):
                    c = clip(c, a, b)
                    if not c:
                        break
                s = area2(c) if len(c) > 2 else 0
                if s > AREA:
                    # the distance of the two planes in the middle of the shared part
                    q = Vector(n) * f[0] + ax * (sum(p[0] for p in c) / len(c)) + ay * (sum(p[1] for p in c) / len(c))
                    if abs(np.dot(f[1], np.subtract(q, f[2][0])) - np.dot(fs[j][1], np.subtract(q, fs[j][2][0]))) >= TOL:
                        continue
                    k = tuple(sorted((f[3], fs[j][3])))
                    r = out.setdefault(k, [0, 0.0, None])
                    r[0] += 1
                    r[1] += s
                    r[2] = r[2] or ([round(float(v), 2) for v in f[1]], round(f[0], 3), [round(sum(p[q] for p in f[2]) / len(f[2]), 2) for q in range(3)])
    return [f'{where}: {a} | {b}: {n} pairs, {s:.4f} m2, e.g. normal {e[0]} at {e[1]}, near {e[2]}' for (a, b), (n, s, e) in out.items()]


def degenerate(geos, where):
    out = []
    for label, g in geos:
        n = 0
        for f in g.F:
            p = [Vector(g.V[i]) for i in f]
            a = sum(((q - p[0]).cross(r - p[0]).length for q, r in zip(p[1:], p[2:])), 0.0) / 2
            if a < 1e-7:
                n += 1
        if n:
            out.append(f'{where}: {label}: {n} faces')
    return out


def uv_density(geos, where):
    out = defaultdict(int)
    for label, g in geos:
        k = 0
        for f, m in zip(g.F, g.M):
            uv = g.UV[k:k + len(f)]
            k += len(f)
            mat = bd.tex.COLOURS[m][0]
            tile = bd.tex.MATS[mat[3:]][0]
            if mat in FIT or not isinstance(tile, tuple):
                continue
            p = [Vector(g.V[i]) for i in f]
            # the longest pair of edges at a corner gives the map uv -> metres
            best = None
            for i in range(len(p)):
                a, b = p[i - 1] - p[i], p[(i + 1) % len(p)] - p[i]
                s = a.cross(b).length
                if best is None or s > best[0]:
                    best = (s, i, a, b)
            s, i, a, b = best
            if s < 1e-5:
                continue
            e = (np.subtract(uv[i - 1], uv[i]) * tile, np.subtract(uv[(i + 1) % len(p)], uv[i]) * tile)
            x = a.normalized()
            y = (b - x * b.dot(x)).normalized()
            M = np.array([[a.dot(x), b.dot(x)], [a.dot(y), b.dot(y)]])
            sv = np.linalg.svd(np.array(e).T @ np.linalg.inv(M), compute_uv=False)
            if sv[1] < 0.5 or sv[0] > 2.0 or sv[0] / max(sv[1], 1e-9) > 1.5:
                out[(label, mat, round(float(sv[0]), 1), round(float(sv[1]), 1))] += 1
    return [f'{where}: {a} {m}: {n} faces, scale {s0} x {s1}' for (a, m, s0, s1), n in out.items()]


def bvh(gs, tris=None):
    V, F = [], []
    for g in gs:
        b = len(V)
        V += [Vector(p) for p in g.V]
        F += [[b + i for i in f] for f in g.F]
    return BVHTree.FromPolygons(V, F) if F else None


def sphere(n):
    for i in range(n):
        z = 1 - 2 * (i + 0.5) / n
        r, a = math.sqrt(1 - z * z), i * 2.399963
        yield Vector((r * math.cos(a), r * math.sin(a), z))


def gaps(h):
    """Rays from the middle of each room: they must meet the chunk or a pane or a door, and never the back of the outer
    shell first. The outer shell alone (with panes and leaves) must hold all rays from the middle of each storey."""
    out = []
    leaves = bd.DGeo()
    for d in h.doors:
        w, t, ht = d['w'], d['t'], d['h']
        c, s = math.cos(d['yaw']), math.sin(d['yaw'])
        x0, y0, z0 = d['at']
        pts = [(x0 + a * w * c, y0 + b * ht, z0 - a * w * s) for a, b in ((-0.2, -0.05), (1.2, -0.05), (1.2, 1.05), (-0.2, 1.05))]
        loc = []
        for x, y, z in pts:
            dx, dz = x - h.O[0], z - h.O[1]
            loc.append((dx * h.U[0] + dz * h.U[1], dx * h.Vd[0] + dz * h.Vd[1], y - h.y0))
        leaves.poly(loc, 'dt_ex_trim')
    shell = bvh([h.geo['solid'], h.geo['deco'], h.geo['glass'], leaves])
    floor = bd.DGeo()
    floor.poly([(-1, -1, bd.PLINTH_TOP - 0.02), (h.L + 1, -1, bd.PLINTH_TOP - 0.02), (h.L + 1, h.W + 1, bd.PLINTH_TOP - 0.02), (-1, h.W + 1, bd.PLINTH_TOP - 0.02)], 'dt_ex_trim')
    base = bvh([floor])
    for s in range(h.storeys):
        for u in (0.3, 0.7):
            o = Vector((h.L * u, h.W / 2, s * h.sh + 1.3))
            for v in sphere(1500):
                if shell.ray_cast(o, v, 200)[0] is None and base.ray_cast(o, v, 200)[0] is None:
                    e = o + v * (h.L + h.W)
                    out.append(f'house {h.bid}: shell open from storey {s} toward {[round(q, 2) for q in v]}')
                    break
    if not h.plan:
        return out
    inner = [g for c in h.chunks.values() for g in (c['solid'], c['deco'])]
    room = bvh(inner)
    opening = bvh([h.geo['glass'], h.geo['deco'], leaves])
    solid = h.geo['solid']
    reveal = bd.DGeo()
    for f, m, a in zip(solid.F, solid.M, solid.A):
        if not any(all(abs(solid.V[i][q] - line) < 0.004 for i in f) for q, line in ((0, 0.0), (0, h.L), (1, 0.0), (1, h.W))):      # not the outer face of a wall
            reveal.poly([solid.V[i] for i in f], m)
    rev = bvh([reveal])
    for i, q in enumerate(h.rooms):
        if q['c'] < 0:
            continue
        u, v, y = q['lamp']
        bad = 0
        for z in (y - 0.4, y - 1.5):
            o = Vector((u, v, z))
            for d in sphere(1200):
                hit = [t.ray_cast(o, d, 100)[3] for t in (room, opening, rev) if t]
                if all(t is None for t in hit):
                    # a ray through the common edge of two faces can miss both: a gap also lets its neighbours out
                    bad += all(t is None for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)) for t in
                               [t.ray_cast(o, d + d.orthogonal() * a * 2e-4 + d.cross(d.orthogonal()) * b * 2e-4, 100)[3] for t in (room, opening, rev) if t])
        if bad:
            out.append(f'house {h.bid}: room {i} {q["name"]}: {bad} rays of 2400 leave it')
    return out


def normals(h):
    """The outer walls look outward: from 0.4 m before each wall face the face is seen from its front."""
    n = 0
    g = h.geo['solid']
    for f in g.F:
        p = [g.V[i] for i in f]
        nn = bd.k16.newell(p)
        c = [sum(q[a] for q in p) / len(p) for a in range(3)]
        for ax, line, want in ((0, 0.0, -1), (0, h.L, 1), (1, 0.0, -1), (1, h.W, 1)):
            if abs(nn[ax]) > 0.99 and all(abs(q[ax] - line) < 1e-4 for q in p) and nn[ax] * want < 0:
                n += 1
    return [f'house {h.bid}: {n} faces of the outer walls look inside'] if n else []


def doors(h):
    """The sweep of each inner leaf against the hulls of the furniture and the walls of its chunk."""
    out = []
    for i, d in enumerate(h.doors):
        if d['ext']:
            continue
        g = h.chunks.get(d['c'])
        if not g:
            continue
        cols = bvh([g['col']])
        walls = bvh([g['solid']])
        for step in range(1, 13):
            a = d['open'] * step / 12
            th = d['yaw'] + a
            c, s = math.cos(th), math.sin(th)
            x, y, z = d['at']
            for r in (0.12, 0.5, 0.97):
                for up in (0.12, 0.6, 1.2, 1.85):
                    px, pz = x + c * d['w'] * r, z - s * d['w'] * r
                    dx, dz = px - h.O[0], pz - h.O[1]
                    p = Vector((dx * h.U[0] + dz * h.U[1], dx * h.Vd[0] + dz * h.Vd[1], y + up - h.y0))
                    for t, what in ((cols, 'furniture'), (walls, 'a wall')):
                        if t is None:
                            continue
                        near = t.find_nearest(p, d['t'] / 2 - 0.001)
                        if near[0] is not None and not (what == 'a wall' and (r < 0.2 or step < 3)):
                            out.append(f'house {h.bid}: door {i} ({d["style"]}, rooms {d["rooms"]}) meets {what} at {round(math.degrees(a))} deg, u {p.x:.2f}, v {p.y:.2f}, height {up}')
                            break
                    else:
                        continue
                    break
                else:
                    continue
                break
            else:
                continue
            break
    return out


def rooms(h):
    out = [f'house {h.bid}: {n}' for n in h.notes if 'dropped' not in n and 'annex' not in n]
    if not h.plan:
        return out
    F = bd.k16.FURN
    for i, q in enumerate(h.rooms):
        if q['c'] < 0:
            continue
        if not q.get('lamp'):
            out.append(f'house {h.bid}: room {i} {q["name"]} has no lamp')
        if not q.get('sw'):
            out.append(f'house {h.bid}: room {i} {q["name"]} has no switch')
        R = q['furn']
        for e in q.get('pieces') or []:
            for r, z0, z1 in e.get('ext', []):
                for w in R.windows:
                    s = F._strip(w['axis'], w['sign'], w['line'], w['lo'] + 0.02, w['hi'] - 0.02, 0.5)
                    if F._overlap(s, r) and z1 > w['sill'] + 0.35 and w['sill'] > 0.3:
                        out.append(f'house {h.bid}: room {i} {q["name"]}: {e["piece"]} before a window')
    return out


def outside(i, j, ground, houses):
    """Houses against houses, roads and street parts; props on the ground."""
    out = []
    from geo import inside
    rings = [(h.bid, r) for h in houses for r in h.outline()]
    drop = {h.bid for h in houses}
    for b in bd.TOWN['buildings']:
        if b['id'] not in drop and b.get('rect') and bd.tile_of(b) in {(i + a, j + c) for a in (-1, 0, 1) for c in (-1, 0, 1)}:
            rings.append((b['id'], b['pts']))
    pts = lambda r: [(a[0] + (b[0] - a[0]) * t / 8, a[1] + (b[1] - a[1]) * t / 8) for a, b in zip(r, r[1:] + r[:1]) for t in range(8)]
    for a in range(len(rings)):
        for b in range(a + 1, len(rings)):
            if rings[a][0] == rings[b][0] or not (rings[a][0] in drop or rings[b][0] in drop):
                continue
            ra, rb = rings[a][1], rings[b][1]
            ca, cb = [sum(p[q] for p in ra) / len(ra) for q in (0, 1)], [sum(p[q] for p in rb) / len(rb) for q in (0, 1)]
            if math.dist(ca, cb) > 90:
                continue
            # the walls may move 0.35 m against the cadastre; outlines that meet in the cadastre stay as they are there
            deep = [p for p in pts(ra) if inside(rb, *p) and min_dist(rb, p) > 0.35] + [p for p in pts(rb) if inside(ra, *p) and min_dist(ra, p) > 0.35]
            oa, ob = [bd.TOWN['buildings'][rings[q][0]]['pts'] for q in (a, b)]
            if deep and not any(inside(ob, *p) for p in pts(oa)) and not any(inside(oa, *p) for p in pts(ob)):
                out.append(f'house {rings[a][0]} meets house {rings[b][0]} at {[round(v, 1) for v in deep[0]]}')
    for m in ground.data['meshes']:
        if 'asphalt' not in m['material']:
            continue
        P = np.array(m['pos']).reshape(-1, 3)[np.array(m['idx']).reshape(-1, 3)].mean(1)
        for h in houses:
            for r in h.outline():
                x0, z0, x1, z1 = min(p[0] for p in r), min(p[1] for p in r), max(p[0] for p in r), max(p[1] for p in r)
                q = P[(P[:, 0] > x0) & (P[:, 0] < x1) & (P[:, 2] > z0) & (P[:, 2] < z1)]
                own = h.b['pts']            # asphalt under the outline of the cadastre is a yard: the floor hides it
                n = sum(inside(r, p[0], p[2]) and not inside(own, p[0], p[2]) and min_dist(own, (p[0], p[2])) > 0.35 for p in q)
                if n:
                    out.append(f'house {h.bid} stands on the asphalt ({n} triangles)')
    for h in houses:
        for name, rows in h.inst.items():
            for x, y, z, *_ in rows:
                g = h.g(x, z)
                if g is not None and abs(g - y) > 0.05:
                    out.append(f'house {h.bid}: {name} is {y - g:+.2f} m from the ground')
        low = min(v[2] for v in h.geo['solid'].V) + h.y0
        if low > h.gmin - 0.3:
            out.append(f'house {h.bid}: its plinth ends {low - h.gmin:+.2f} m from the ground')
        for v in h.rooms:
            if v.get('y') == 0:
                q = v['room']
                for u in np.linspace(q.u0, q.u1, 5):
                    for w in np.linspace(q.v0, q.v1, 5):
                        if h.ground_at(u, w) > -0.05:
                            out.append(f'house {h.bid}: the ground comes through the floor of {v["name"]} at {u:.1f}, {w:.1f}')
    return sorted(set(out))


def street(i, j, ground, houses):
    """The checks of detail_street.py on the street that the build makes, and its meshes against the houses."""
    import detail_street
    meshes, rep = [], {}
    ex = bd.street_of(i, j, ground, houses, lambda name, mat, v, f, uv, c, keep=1, normals=None: meshes.append((name, mat, v, f, uv, c, normals)), rep)
    if not meshes:
        return []
    out = [f'tile {i} {j}: {e}' for e in detail_street.check((i, j), ground.data, bd.keep_clear(i, j, houses), meshes, ex, rep)]
    x0, z0, _, _ = ground.rect
    near = [r for h in houses for r in h.outline()]
    box = [(min(p[0] for p in r) - 2, min(p[1] for p in r) - 2, max(p[0] for p in r) + 2, max(p[1] for p in r) + 2) for r in near]
    G = []
    for name, mat, v, f, *_ in meshes:
        if name.startswith('col__') or mat == 'k16_dt_decal':       # not drawn; decals lie on the ground (polygon offset)
            continue
        g = SimpleNamespace(V=[(p[0] - x0, -(p[2] - z0), p[1]) for p in v], F=[], M=[])
        for q in f:
            c = v[q[0]]
            if any(b[0] < c[0] < b[2] and b[1] < c[2] < b[3] for b in box) or not name.startswith(('solid__rd_', 'deco__dec')):
                g.F.append(q)
                g.M.append(mat)
        G.append((name, g))
    for h in houses:
        for n in ('solid', 'deco'):
            s = h.geo[n]
            G.append((f'house {h.bid}', SimpleNamespace(V=[(p[0] - x0, -(p[2] - z0), p[1]) for p in map(h.world, s.V)], F=s.F, M=s.M)))
    return out + [e for e in coplanar(G, f'tile {i} {j}') if not e.split(': ', 1)[1].startswith('house') or '| house' not in e]


def min_dist(ring, p):
    return min(bd.seg_dist(p[0], p[1], *a, *b)[0] for a, b in zip(ring, ring[1:] + ring[:1]))


def main():
    opt = bd.parse_args()
    faults = defaultdict(list)
    for i, j in opt.tiles:
        ground, houses = bd.build_houses(i, j, opt.houses)
        for h in houses:
            w = f'house {h.bid}'
            ext = [(n, g) for n, g in h.geo.items() if n != 'col']
            sets = [(w, ext)] + [(f'{w} chunk {c}', [(n, g[n]) for n in ('solid', 'deco')]) for c, g in h.chunks.items()]
            for where, geos in sets:
                faults['coplanar'] += coplanar(geos, where)
                faults['degenerate'] += degenerate(geos, where)
                faults['uv'] += uv_density(geos, where)
            # the chunk against the outer shell (seen together) and against the chunks beside it
            allg = [(f'outside {n}', g) for n, g in ext] + [(f'chunk {c} {n}', g[n]) for c, g in h.chunks.items() for n in ('solid', 'deco')]
            faults['coplanar'] += [x for x in coplanar(allg, f'{w} all') if x.count('chunk') + x.count('outside') == 2 and len({p.split()[0] + p.split()[1] for p in x.split(': ', 1)[1].split(' | ')}) == 2]
            faults['normals'] += normals(h)
            faults['gaps'] += gaps(h)
            faults['doors'] += doors(h)
            faults['rooms'] += rooms(h)
        faults['outside'] += outside(i, j, ground, houses)
        faults['street'] += street(i, j, ground, houses)
    n = 0
    for name in ('coplanar', 'degenerate', 'normals', 'gaps', 'uv', 'outside', 'street', 'doors', 'rooms'):
        rows = faults[name]
        n += len(rows)
        print(f'{name}: {rows if not rows else ""}{len(rows) or ""}')
        for r in rows[:60]:
            print('   ', r)
    print(f'check_detail: {n} faults')
    sys.stdout.flush()
    os._exit(1 if n else 0)          # Blender itself always leaves with 0


if __name__ == '__main__':
    main()

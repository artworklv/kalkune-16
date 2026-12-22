"""The geometry tools of the detail layer (build_detail.py, detail_forms.py): the toolkit of build_k16.py, faces with
numbers, facades, the union of boxes, and the cut of coplanar faces."""
import importlib.util
import math
import os
from collections import defaultdict

import numpy as np
from geo import inside

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('build_k16', os.path.join(ROOT, 'blender', 'build_k16.py'))
k16 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(k16)

SIDES = ('street', 'back', 'left', 'right')
PLINTH_TOP = -0.05          # the top of the plinth under the floor of the first storey
PLINTH_OUT = 0.04
PARAPET = 0.45
EAVE_OUT = 0.40
ROOF_T = 0.12               # vertical thickness of a pitched roof
TUCK = 0.02                 # floors and ceilings run this far under the walls: no crack of light at the edges


class DGeo(k16.Geo):
    """A Geo with the numbers of each face: `part` (room, pane) and `keep` (1: a wall hole does not cut it)."""

    def __init__(self):
        super().__init__()
        self.part, self.keep, self.map = 0, 0, {}
        self.A = []

    def poly(self, pts, mat, nh=None, uv=None, ln=None):
        super().poly(pts, self.map.get(mat, mat), nh, uv, ln)
        self.A.append((self.part, self.keep))


class Side:
    """A facade of the rectangle (u0, v0, u1, v1): a = the coordinate along it (u or v), d = the depth into the wall."""

    def __init__(self, name, rect):
        u0, v0, u1, v1 = rect
        self.name, self.rect = name, rect
        self.along_u = name in ('street', 'back')
        self.lo, self.hi = (u0, u1) if self.along_u else (v0, v1)
        self.len = self.hi - self.lo
        self.line, self.inw = {'street': (v0, 1), 'back': (v1, -1), 'left': (u0, 1), 'right': (u1, -1)}[name]
        self.n = (0, -self.inw, 0) if self.along_u else (-self.inw, 0, 0)
        ax, dp = ('x', 'y') if self.along_u else ('y', 'x')
        self.keys = {'lo': '-' + ax, 'hi': '+' + ax, 'out': ('-' if self.inw > 0 else '+') + dp, 'in': ('+' if self.inw > 0 else '-') + dp, '+z': '+z', '-z': '-z'}

    def P(self, a, d, y):
        q = self.line + self.inw * d
        return (a, q, y) if self.along_u else (q, a, y)

    def box(self, g, a0, a1, d0, d1, y0, y1, mat, skip=()):
        p, q = self.P(a0, d0, y0), self.P(a1, d1, y1)
        k16.box(g, min(p[0], q[0]), max(p[0], q[0]), min(p[1], q[1]), max(p[1], q[1]), y0, y1, mat, skip=tuple(self.keys[s] for s in skip))

    def b6(self, a0, a1, d0, d1, y0, y1):
        """The box in the order of `union`."""
        p, q = self.P(a0, d0, y0), self.P(a1, d1, y1)
        return (min(p[0], q[0]), max(p[0], q[0]), min(p[1], q[1]), max(p[1], q[1]), y0, y1)

    def quad(self, g, a0, a1, d, y0, y1, mat, out=True, uv=None):
        s = 1 if out else -1
        g.poly([self.P(a0, d, y0), self.P(a1, d, y0), self.P(a1, d, y1), self.P(a0, d, y1)], mat, tuple(s * q for q in self.n), uv)

    def left_first(self):
        """True when a grows to the right for a person outside."""
        return self.name in ('street', 'right')

    def at(self, u01):
        """The coordinate a of a place given as 0..1 from the left end, seen from outside."""
        return self.lo + (u01 if self.left_first() else 1 - u01) * self.len


def union(g, boxes, solids=()):
    """The outer faces of the union of axis-aligned boxes (x0, x1, y0, y1, z0, z1, material[, axes]): no face inside,
    no face twice, none against `solids` (boxes without a material). `axes`: the directions of the faces drawn."""
    cs = [sorted({round(b[i + e], 5) for b in list(boxes) + list(solids) for e in (0, 1)}) for i in (0, 2, 4)]
    ix = [{c: i for i, c in enumerate(c_)} for c_ in cs]
    occ = np.zeros([len(c) - 1 for c in cs], int)
    span = lambda b: tuple(slice(ix[i][round(b[2 * i], 5)], ix[i][round(b[2 * i + 1], 5)]) for i in range(3))
    for n, b in enumerate(boxes):
        occ[span(b)] = n + 1
    for b in solids:
        occ[span(b)] = -1
    mats = [None] + [b[6] for b in boxes]
    axes = [''] + [b[7] if len(b) > 7 else 'xyz' for b in boxes]
    for ax in range(3):
        o = np.moveaxis(occ, ax, 0)
        p, q = [i for i in range(3) if i != ax]
        for sgn in (1, -1):
            nb = np.zeros_like(o)
            if sgn > 0:
                nb[:-1] = o[1:]
            else:
                nb[1:] = o[:-1]
            for i in range(o.shape[0]):
                m = np.where((o[i] > 0) & (nb[i] == 0), o[i], 0)
                todo = m > 0
                for a in range(m.shape[0]):
                    for b in range(m.shape[1]):
                        if not todo[a, b]:
                            continue
                        mt = mats[m[a, b]]
                        if 'xyz'[ax] not in axes[m[a, b]]:
                            todo[a, b] = False
                            continue
                        same = lambda x, y: todo[x, y] and mats[m[x, y]] == mt and 'xyz'[ax] in axes[m[x, y]]
                        b1 = b + 1
                        while b1 < m.shape[1] and same(a, b1):
                            b1 += 1
                        a1 = a + 1
                        while a1 < m.shape[0] and all(same(a1, y) for y in range(b, b1)):
                            a1 += 1
                        todo[a:a1, b:b1] = False
                        c = cs[ax][i + (sgn > 0)]
                        pts = []
                        for x, y in ((a, b), (a1, b), (a1, b1), (a, b1)):
                            v = [0, 0, 0]
                            v[ax], v[p], v[q] = c, cs[p][x], cs[q][y]
                            pts.append(tuple(v))
                        n = [0, 0, 0]
                        n[ax] = sgn
                        g.poly(pts, mt, n)


def minus(rects, cut):
    """The rectangles (a0, a1, b0, b1) without the rectangle `cut`."""
    out = []
    c0, c1, e0, e1 = cut
    for a0, a1, b0, b1 in rects:
        if c1 <= a0 + 1e-6 or c0 >= a1 - 1e-6 or e1 <= b0 + 1e-6 or e0 >= b1 - 1e-6:
            out.append((a0, a1, b0, b1))
            continue
        x0, x1 = max(a0, c0), min(a1, c1)
        out += [q for q in ((a0, x0, b0, b1), (x1, a1, b0, b1), (x0, x1, b0, max(b0, e0)), (x0, x1, min(b1, e1), b1)) if q[1] - q[0] > 1e-5 and q[3] - q[2] > 1e-5]
    return out


def clean(geos, tol=0.003):
    """Cuts the coplanar overlaps of the axis-aligned rectangles of `geos` (one house or one chunk). Two faces that look
    at each other in one plane are the contact of two solids: both lose the shared part. Of two faces that look the same
    way the earlier one stays. The furniture stands on, against and in other pieces, so this is done for all at once."""
    planes, odd, gone = defaultdict(list), [], set()
    for gi, g in enumerate(geos):
        for fi, f in enumerate(g.F):
            if any(i in g.N for i in f):
                continue
            p = [g.V[i] for i in f]
            if len(f) != 4:
                n = k16.newell(p)
                ax = max(range(3), key=lambda i: abs(n[i]))
                if abs(n[ax]) > 0.9999:
                    a, b = [i for i in range(3) if i != ax]
                    odd.append((ax, p[0][ax], n[ax] > 0, [(q[a], q[b]) for q in p], gi, fi))
                continue
            for ax in range(3):
                if max(q[ax] for q in p) - min(q[ax] for q in p) < 1e-6:
                    a, b = [i for i in range(3) if i != ax]
                    r = (min(q[a] for q in p), max(q[a] for q in p), min(q[b] for q in p), max(q[b] for q in p))
                    if all(min(abs(q[a] - r[0]), abs(q[a] - r[1])) < 1e-6 and min(abs(q[b] - r[2]), abs(q[b] - r[3])) < 1e-6 for q in p):
                        planes[ax].append((p[0][ax], k16.newell(p)[ax] > 0, r, gi, fi))
                    break
    # the end of a cylinder on a face that looks at it is hidden
    for ax, o1, s1, p1, gi, fi in odd:
        for ax2, o2, s2, p2, gj, fj in odd:
            if ax2 == ax and s1 != s2 and abs(o1 - o2) < tol and len(p1) and all(inside(p2, *q) for q in p1):
                gone.add((gi, fi))
        for o2, s2, r, _, _ in planes[ax]:
            if s1 != s2 and abs(o1 - o2) < tol and all(r[0] - 1e-6 < q[0] < r[1] + 1e-6 and r[2] - 1e-6 < q[1] < r[3] + 1e-6 for q in p1):
                gone.add((gi, fi))
    cuts = defaultdict(list)
    for ax, fs in planes.items():
        fs.sort(key=lambda f: f[0])
        for i, (o1, s1, r1, g1, f1) in enumerate(fs):
            for o2, s2, r2, g2, f2 in fs[i + 1:]:
                if o2 - o1 >= tol:
                    break
                w, h = min(r1[1], r2[1]) - max(r1[0], r2[0]), min(r1[3], r2[3]) - max(r1[2], r2[2])
                if w < 1e-4 or h < 1e-4:
                    continue
                box = (max(r1[0], r2[0]), min(r1[1], r2[1]), max(r1[2], r2[2]), min(r1[3], r2[3]))
                if s1 == s2:
                    k1, k2 = (g1, f1), (g2, f2)
                    cuts[max(k1, k2)].append((ax, r1 if max(k1, k2) == k1 else r2, box))
                elif o2 - o1 < 1e-4 or s1:          # + below -: a contact
                    cuts[(g1, f1)].append((ax, r1, box))
                    cuts[(g2, f2)].append((ax, r2, box))
                else:                               # one end stands 1..3 mm out of the other body: the later one goes
                    k1, k2 = (g1, f1), (g2, f2)
                    cuts[max(k1, k2)].append((ax, r1 if max(k1, k2) == k1 else r2, box))
    by_geo = defaultdict(dict)
    for (gi, fi), cs in cuts.items():
        ax, r, _ = cs[0]
        left = [r]
        for _, _, c in cs:
            left = minus(left, c)
        by_geo[gi][fi] = (ax, r, left)
    for gi, _ in gone:
        by_geo[gi]
    for gi, fd in by_geo.items():
        g = geos[gi]
        n = DGeo()
        n.map = {}
        for fi, f in enumerate(g.F):
            pts, uv = [g.V[i] for i in f], [g.UV[i] for i in f]
            n.part, n.keep = g.A[fi]
            if (gi, fi) in gone:
                continue
            if fi not in fd:
                n.poly(pts, g.M[fi], None, uv, [g.N[i] for i in f] if f[0] in g.N else None)
                continue
            ax, r, left = fd[fi]
            a, b = [i for i in range(3) if i != ax]
            corner = {(abs(p[a] - r[0]) < 1e-6, abs(p[b] - r[2]) < 1e-6): q for p, q in zip(pts, uv)}
            o, ea, eb = corner[(True, True)], corner[(False, True)], corner[(True, False)]
            for q in left:
                if min(q[1] - q[0], q[3] - q[2]) < 1e-3:
                    continue
                qp, qu = [], []
                for p in pts:
                    s = q[0] if abs(p[a] - r[0]) < 1e-6 else q[1]
                    t = q[2] if abs(p[b] - r[2]) < 1e-6 else q[3]
                    v = [0, 0, 0]
                    v[ax], v[a], v[b] = p[ax], s, t
                    qp.append(tuple(v))
                    fs, ft = (s - r[0]) / (r[1] - r[0]), (t - r[2]) / (r[3] - r[2])
                    qu.append(tuple(o[i] + (ea[i] - o[i]) * fs + (eb[i] - o[i]) * ft for i in (0, 1)))
                n.poly(qp, g.M[fi], None, qu)
        g.V, g.F, g.UV, g.M, g.N, g.A = n.V, n.F, n.UV, n.M, n.N, n.A


def clip_half(ring, c, a, b):
    """The part of the polygon with c + a u + b v >= 0."""
    out = []
    f = lambda p: c + a * p[0] + b * p[1]
    for p, q in zip(ring, ring[1:] + ring[:1]):
        fp, fq = f(p), f(q)
        if fp >= -1e-9:
            out.append(p)
        if (fp > 1e-9 and fq < -1e-9) or (fp < -1e-9 and fq > 1e-9):
            t = fp / (fp - fq)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return [p for i, p in enumerate(out) if math.dist(p, out[i - 1]) > 1e-6]

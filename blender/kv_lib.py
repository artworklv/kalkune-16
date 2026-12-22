"""Geometry tools of build_kvartal.py: buildings in their own frames, walls with openings, windows, doors, lamps, roofs.

A `Frame(cx, cz, deg, g)` has its origin at the game point (cx, cz) on the ground height `g` (m, LAS-2000.5). Its x axis
is (cos deg, sin deg) in (game x, game z), its y axis is (-sin deg, cos deg), z goes up from the ground. Blender gets
(game x, -game z, height - BASE).
"""
import math
from collections import defaultdict

BASE = 110.0          # absolute height of the Blender z = 0
GAME = False          # the export for the game (export_kvartal.py): no lamp fixtures and switches (lights.glb has them)
# what a player and a bullet do not touch: small and thin things
DECO = {'goods1', 'goods2', 'goods3', 'goods4', 'paper', 'casing', 'ivy', 'letters', 'sill', 'gutter', 'metal', 'black', 'white', 'screen',
        'opal', 'opal_off', 'bulb', 'lampshade', 'carpet', 'carpet_wall', 'mesh_deco'}


class Frame:
    def __init__(self, cx, cz, deg, g):
        t = math.radians(deg)
        self.cx, self.cz, self.c, self.s, self.g = cx, cz, math.cos(t), math.sin(t), g

    def game(self, x, y):
        return self.cx + x * self.c - y * self.s, self.cz + x * self.s + y * self.c

    def P(self, x, y, z):
        gx, gz = self.game(x, y)
        return gx, -gz, self.g + z - BASE

    def V(self, n):
        return n[0] * self.c - n[1] * self.s, -(n[0] * self.s + n[1] * self.c), n[2]


def newell(p):
    n = [0.0, 0.0, 0.0]
    for a, b in zip(p, p[1:] + p[:1]):
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    return n


class Mesh:
    """Faces by material. `tile` gives the size in metres of one repeat of the texture of a material."""

    def __init__(self, tile):
        self.tile, self.faces = tile, defaultdict(list)

    def add(self, fr, pts, mat, hint, uv=None, smooth=False):
        w = [fr.P(*p) for p in pts]
        n, h = newell(w), fr.V(hint)
        if uv is None:
            uv = self.uv(pts, mat, hint)
        if n[0] * h[0] + n[1] * h[1] + n[2] * h[2] < 0:
            w, uv = w[::-1], uv[::-1]
        if math.sqrt(sum(c * c for c in n)) < 1e-9:
            return                                       # a face without an area
        self.faces[mat].append((w, uv, smooth))

    def uv(self, pts, mat, n):
        tu, tv, v0 = (*self.tile.get(mat, (1.0, 1.0)), 0.0)[:3]      # v0: the height of v = 0 (the paint of a stair hall)
        ax, ay, az = abs(n[0]), abs(n[1]), abs(n[2])
        if len(self.tile.get(mat, ())) == 4 and az < 0.5:            # a 4th number: the texture lies on its side (boards along the wall)
            h = math.hypot(n[0], n[1])
            return [(p[2] / tu, (-p[0] * n[1] + p[1] * n[0]) / h / tv) for p in pts]
        if az > 0.95 * math.sqrt(ax * ax + ay * ay + az * az):
            return [(p[0] / tu, p[1] / tv) for p in pts]
        h = math.hypot(n[0], n[1])
        tx, ty = -n[1] / h, n[0] / h                      # the horizontal tangent
        k = math.sqrt(h * h + az * az) / h                # metres along the slope for each metre of height
        return [((p[0] * tx + p[1] * ty) / tu, (p[2] * k - v0) / tv) for p in pts]


class Side:
    """The material of a wall side by place: rectangles (a0, a1, z0, z1, material) over a default."""

    def __init__(self, default, *rects):
        self.default, self.rects = default, rects
        self.acuts = {v for r in rects for v in r[:2]}
        self.cuts = {v for r in rects for v in r[2:4]}

    def __call__(self, a, z):
        for a0, a1, z0, z1, m in self.rects:
            if a0 < a < a1 and z0 < z < z1:
                return m
        return self.default


class Building:
    def __init__(self, name, frame, tile, title=''):
        self.name, self.f, self.m, self.title = name, frame, Mesh(tile), title
        self.d, self.col = Mesh(tile), Mesh(tile)      # deco: no collision; col: collision only
        self.doors, self.lamps, self.rooms, self.switches, self.ladders, self.panes, self.walls = [], [], [], [], [], [], []
        self.soft = 0                                   # > 0: inside `deco()`
        # the game: `rects` = (x0, y0, x1, y1, height below which no rain falls); `zones` = (x0, y0, x1, y1, cuts, cell):
        # the lamp grids, `cuts` = the heights between their storeys; `floors` = the storeys of the plan (key M)
        self.rects, self.zones, self.floors = [], [], [0.0]
        self.extent = None                              # the plan of key M: (x0, y0, x1, y1)
        # wall holes (build_yards.py): `cut` = the height below which nothing is cut (None: the building does not break)
        self.cut, self.keep, self.slabs, self.wood, self.kinds = None, [], [], False, []
        self.yard, self.near, self.signs = False, None, []       # a yard without rooms; the reach of its name in the HUD; boards with text

    def deco(self):
        b = self
        class _D:
            def __enter__(self): b.soft += 1
            def __exit__(self, *a): b.soft -= 1
        return _D()

    def ramp(self, along, w0, w1, a0, z0, a1, z1):
        """The collision of a flight: a slope from (a0, z0) to (a1, z1) over the noses, w0..w1 wide."""
        P = (lambda w, a, z: (w, a, z)) if along == 'y' else (lambda w, a, z: (a, w, z))
        self.col.add(self.f, [P(w0, a0, z0), P(w1, a0, z0), P(w1, a1, z1), P(w0, a1, z1)], 'col', (0, 0, 1))
        for w, s in ((w0, -1), (w1, 1)):
            self.col.add(self.f, [P(w, a0, z0 - .16), P(w, a0, z0), P(w, a1, z1), P(w, a1, z1 - .16)], 'col', (s, 0, 0) if along == 'y' else (0, s, 0))

    def apron(self, along, w0, w1, edge, s, z, drop=0.55):
        """The way from the ground up to a threshold: the ground of the laser scan is up to 0.5 m lower. `edge` = the line
        of the threshold across the way, `s` = +1/-1 the way out."""
        self.ramp('y' if along == 'x' else 'x', w0, w1, edge + s * 2.1 * drop, z - drop, edge, z)

    def block(self, x0, x1, y0, y1, z0, z1):
        """A collision box."""
        keep, self.soft = self.soft, 0
        self.box(x0, x1, y0, y1, z0, z1, 'col', m=self.col)
        self.soft = keep

    # ---- primitives
    def poly(self, pts, mat, n, uv=None, smooth=False):
        (self.d if self.soft or mat in DECO else self.m).add(self.f, list(pts), mat, n, uv, smooth)

    def box(self, x0, x1, y0, y1, z0, z1, mat, skip='', m=None):
        """`skip`: letters of the faces that are not made: e/w (+x/-x), n/s (+y/-y), t/b."""
        m = m or (self.d if self.soft or mat in DECO else self.m)
        q = lambda p, n: m.add(self.f, p, mat, n)
        if 'w' not in skip: q([(x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)], (-1, 0, 0))
        if 'e' not in skip: q([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], (1, 0, 0))
        if 's' not in skip: q([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], (0, -1, 0))
        if 'n' not in skip: q([(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)], (0, 1, 0))
        if 't' not in skip: q([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], (0, 0, 1))
        if 'b' not in skip: q([(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)], (0, 0, -1))

    def rod(self, a, b, r, mat, n=8, r1=None, caps=True, smooth=True):
        """A round bar, or a cone frustum with the end radius `r1`."""
        r1 = r if r1 is None else r1
        if max(r, r1) < 0.03 and not self.soft:
            with self.deco():
                self.rod(a, b, r, mat, n, r1, caps, smooth)
            return
        d = [b[i] - a[i] for i in range(3)]
        L = math.sqrt(sum(c * c for c in d))
        d = [c / L for c in d]
        e = (1, 0, 0) if abs(d[2]) > 0.9 else (0, 0, 1)
        u = [d[1] * e[2] - d[2] * e[1], d[2] * e[0] - d[0] * e[2], d[0] * e[1] - d[1] * e[0]]
        k = math.sqrt(sum(c * c for c in u))
        u = [c / k for c in u]
        v = [d[1] * u[2] - d[2] * u[1], d[2] * u[0] - d[0] * u[2], d[0] * u[1] - d[1] * u[0]]
        tu, tv = self.m.tile.get(mat, (1.0, 1.0))
        reps = max(1, round(2 * math.pi * max(r, r1) / tu))
        ring = lambda c, rr, i: tuple(c[j] + rr * (u[j] * math.cos(2 * math.pi * i / n) + v[j] * math.sin(2 * math.pi * i / n)) for j in range(3))
        for i in range(n):
            t = 2 * math.pi * (i + 0.5) / n
            nn = tuple(u[j] * math.cos(t) + v[j] * math.sin(t) for j in range(3))
            uv = [(i * reps / n, 0), ((i + 1) * reps / n, 0), ((i + 1) * reps / n, L / tv), (i * reps / n, L / tv)]
            self.poly([ring(a, r, i), ring(a, r, i + 1), ring(b, r1, i + 1), ring(b, r1, i)], mat, nn, uv, smooth)
        if caps:
            if r > 1e-3: self.poly([ring(a, r, i) for i in range(n)], mat, tuple(-c for c in d))
            if r1 > 1e-3: self.poly([ring(b, r1, i) for i in range(n)], mat, tuple(d))

    def beam(self, a, b, w, h, mat):
        """A rectangular bar from a to b: width w (horizontal), height h."""
        d = [b[i] - a[i] for i in range(3)]
        L = math.hypot(d[0], d[1])
        s = (-d[1] / L, d[0] / L) if L > 1e-6 else (1.0, 0.0)
        if L > 1e-6:
            up = (-d[0] * d[2] / L, -d[1] * d[2] / L, L)
            k = math.sqrt(sum(c * c for c in up))
            up = tuple(c / k for c in up)
        else:
            up = (0.0, 1.0, 0.0)
        c = lambda p, i, j: tuple(p[q] + (s[q] if q < 2 else 0) * w / 2 * i + up[q] * h / 2 * j for q in range(3))
        sn = (s[0], s[1], 0.0)
        for i, j, i2, j2, n in ((-1, -1, -1, 1, tuple(-q for q in sn)), (1, -1, 1, 1, sn), (-1, 1, 1, 1, up), (-1, -1, 1, -1, tuple(-q for q in up))):
            self.poly([c(a, i, j), c(a, i2, j2), c(b, i2, j2), c(b, i, j)], mat, n)
        for p, sg in ((a, -1), (b, 1)):
            self.poly([c(p, -1, -1), c(p, 1, -1), c(p, 1, 1), c(p, -1, 1)], mat, tuple(sg * q for q in d))

    # ---- walls
    def pt(self, along, a, d, z):
        return (a, d, z) if along == 'x' else (d, a, z)

    def nr(self, along, s):
        return (0, s, 0) if along == 'x' else (s, 0, 0)

    def wall(self, along, c, t, a0, a1, z0, z1, neg, pos, holes=(), edge=None, ends=True, top=True, out=0):
        """A wall along x or y with its middle line at c. `neg`/`pos`: the material of the side to -/+ (a name or a
        function of (a, z) of the middle of a cell). `holes`: (a0, a1, z0, z1).
        `out`: the outer side of a facade wall (+1/-1): the reveals of its openings are white behind the window."""
        edge = edge or (neg if isinstance(neg, str) else 'plaster')
        self.walls.append((along, c, t, a0, a1, z0, z1, tuple(holes)))
        self.kinds.append(edge if isinstance(edge, str) else edge((a0 + a1) / 2, (z0 + z1) / 2))
        A = {a0, a1, *[min(max(v, a0), a1) for h in holes for v in h[:2]]}
        for f in (neg, pos):
            A |= {v for v in getattr(f, 'acuts', ()) if a0 < v < a1}
        A = sorted(A)
        Z = {z0, z1, *[min(max(v, z0), z1) for h in holes for v in h[2:4]]}
        for f in (neg, pos):
            Z |= {v for v in getattr(f, 'cuts', ()) if z0 < v < z1}
        Z = sorted(Z)
        solid = lambda a, z: a0 < a < a1 and z0 < z < z1 and not any(h[0] < a < h[1] and h[2] < z < h[3] for h in holes)
        d0, d1 = c - t / 2, c + t / 2
        P, N = lambda a, d, z: self.pt(along, a, d, z), lambda s: self.nr(along, s)
        an = (1, 0, 0) if along == 'x' else (0, 1, 0)
        for i in range(len(A) - 1):
            for j in range(len(Z) - 1):
                l, r, b, u = A[i], A[i + 1], Z[j], Z[j + 1]
                ma, mz = (l + r) / 2, (b + u) / 2
                if not solid(ma, mz):
                    if b == z0 and not out and any(h[0] < ma < h[1] and h[2] <= z0 for h in holes):      # a threshold
                        self.poly([P(l, d0, b), P(r, d0, b), P(r, d1, b), P(l, d1, b)], 'wood', (0, 0, 1))
                    continue
                em = edge if isinstance(edge, str) else edge(ma, mz)
                dm = d1 - .2 if out > 0 else d0 + .2
                strips = lambda outer: [(d0, d1, em)] if not out or outer else [(d0, dm, em if out < 0 else 'plaster'), (dm, d1, em if out > 0 else 'plaster')]
                for d, s, m in ((d0, -1, neg), (d1, 1, pos)):
                    m = m if isinstance(m, str) else m(ma, mz)
                    if m:
                        self.poly([P(l, d, b), P(r, d, b), P(r, d, u), P(l, d, u)], m, N(s))
                for a, sg, na in ((l, -1, l - 1e-4), (r, 1, r + 1e-4)):
                    out_ = not a0 < na < a1
                    if not solid(na, mz) and (ends or not out_):
                        for e0, e1, m in strips(out_):
                            self.poly([P(a, e0, b), P(a, e1, b), P(a, e1, u), P(a, e0, u)], m, tuple(sg * q for q in an))
                for z, sg, nz in ((b, -1, b - 1e-4), (u, 1, u + 1e-4)):
                    out_ = not z0 < nz < z1
                    if not solid(ma, nz) and (not out_ or (top and sg > 0)):
                        for e0, e1, m in strips(out_):
                            self.poly([P(l, e0, z), P(r, e0, z), P(r, e1, z), P(l, e1, z)], m, (0, 0, sg))

    def window(self, along, c, t, a0, a1, z0, z1, out, sash=2, frame='frame', glass='glass', sill=True, set_back=0.14, transom=False,
               board=None):
        """A window in a hole of the wall (c, t); `out` = +1/-1: the outer side. `sash`: a number or a list of widths."""
        d = c + out * (t / 2 - set_back)
        w = 0.055
        B = lambda l, r, b, u, h=w / 2, m=frame, dd=0.0: self.box(*((l, r, d + dd - h, d + dd + h) if along == 'x' else (d + dd - h, d + dd + h, l, r)), b, u, m)
        if board:
            B(a0, a1, z0, z1, 0.012, board)
            return
        B(a0, a1, z0, z0 + w); B(a0, a1, z1 - w, z1); B(a0, a0 + w, z0 + w, z1 - w); B(a1 - w, a1, z0 + w, z1 - w)
        parts = [1.0] * sash if isinstance(sash, int) else list(sash)
        s, x = sum(parts), a0
        zt = z0 + (z1 - z0) * 0.68 if transom else None
        for i, p in enumerate(parts):
            x2 = x + (a1 - a0) * p / s
            if i:
                B(x - w * 0.6, x + w * 0.6, z0 + w, z1 - w)
            x = x2
        if zt:
            B(a0 + w, a1 - w, zt - w / 2, zt + w / 2)
        P, N = lambda a, z: self.pt(along, a, d, z), self.nr(along, out)
        quad = [P(a0 + w, z0 + w), P(a1 - w, z0 + w), P(a1 - w, z1 - w), P(a0 + w, z1 - w)]
        if GAME: self.panes.append(([self.f.P(*q) for q in quad], glass))
        else: self.poly(quad, glass, N)
        if sill:
            o0, o1 = sorted((c + out * (t / 2 - set_back), c + out * (t / 2 + 0.06)))
            r = (a0 - 0.05, a1 + 0.05, o0, o1) if along == 'x' else (o0, o1, a0 - 0.05, a1 + 0.05)
            self.box(*r, z0 - 0.045, z0, 'sill')
            i0, i1 = sorted((c - out * (t / 2 + 0.12), c + out * (t / 2 - set_back)))
            r = (a0 - 0.05, a1 + 0.05, i0, i1) if along == 'x' else (i0, i1, a0 - 0.05, a1 + 0.05)
            self.box(*r, z0 - 0.04, z0, 'frame')

    def door(self, along, c, a0, a1, z0, z1, hinge, swing, mat='door_in', kind='room', open=0.0, glass=False, t=0.045, casing=0.0):
        """A door leaf: `hinge` 'lo'/'hi' = its end on the wall line, `swing` = +1/-1 the side into which it opens,
        `open` = degrees in the renders. It becomes an object of its own with the origin at the hinge."""
        m = Mesh(self.m.tile)
        L = a1 - a0 - 0.02
        fr = Frame(0, 0, 0, BASE)
        def lb(l, r, y0, y1, b, u, mt):
            keep, self.f = self.f, fr
            self.box(l, r, y0, y1, b, u, mt, m=m)
            self.f = keep
        H = z1 - z0 - 0.015
        pane = None
        if glass:
            for l, r, b, u in ((0, 0.11, 0, H), (L - 0.11, L, 0, H), (0.11, L - 0.11, 0, 0.8), (0.11, L - 0.11, H - 0.12, H)):
                lb(l, r, -t / 2, t / 2, b, u, mat)
            if GAME: pane = [(0.11, 0, 0.8), (L - 0.11, 0, 0.8), (L - 0.11, 0, H - 0.12), (0.11, 0, H - 0.12)]
            else: lb(0.11, L - 0.11, -0.004, 0.004, 0.8, H - 0.12, 'glass')
        else:
            lb(0, L, -t / 2, t / 2, 0, H, mat)
            if kind == 'room':
                for b, u in ((0.18, 0.88), (1.05, H - 0.16)):
                    for s in (-1, 1):
                        y = sorted((s * t / 2, s * (t / 2 + 0.008)))
                        lb(0.12, L - 0.12, *y, b, u, mat)
        for s in (-1, 1):
            y = sorted((s * t / 2, s * (t / 2 + 0.05)))
            lb(L - 0.09, L - 0.06, *y, 0.98, 1.01, 'metal')
            y = sorted((s * (t / 2 + 0.035), s * (t / 2 + 0.05)))
            lb(L - 0.20, L - 0.06, *y, 0.98, 1.01, 'metal')
        self.doors.append(dict(mesh=m, along=along, c=c, a=a0 + 0.01 if hinge == 'lo' else a1 - 0.01, z=z0 + 0.008,
                               dir=1 if hinge == 'lo' else -1, swing=swing, open=open, kind=kind, w=L, pane=pane))
        if casing:                                                      # the frame round the opening, both sides
            for l, r, b, u in ((a0 - 0.07, a0, z0, z1 + 0.07), (a1, a1 + 0.07, z0, z1 + 0.07), (a0, a1, z1, z1 + 0.07)):
                for s in (-1, 1):
                    d = sorted((c + s * casing / 2, c + s * (casing / 2 + 0.015)))
                    self.box(*((l, r, *d) if along == 'x' else (*d, l, r)), b, u, 'casing')

    # ---- light
    def lamp(self, x, y, z, room, kind='shade', watts=45, sw=None):
        """`z` = the ceiling (or the wall height for `wall`)."""
        if GAME:
            if kind == 'bell':
                self.rod((x, y, z), (x, y, z - 0.5), 0.012, 'black', 5)
                self.rod((x, y, z - 0.85), (x, y, z - 0.5), 0.27, 'metal_grey', 14, r1=0.06, caps=False)
            self.lamps.append(dict(x=x, y=y, z=z, room=room, kind=kind))
            if sw: self.switches.append(dict(x=sw[0], y=sw[1], z=sw[4] + 1.5, n=[sw[2], sw[3]], room=room, lamp=len(self.lamps) - 1))
            return
        if kind == 'shade':
            self.rod((x, y, z), (x, y, z - 0.45), 0.008, 'black', 5)
            self.rod((x, y, z - 0.62), (x, y, z - 0.45), 0.21, 'lampshade', 14, r1=0.07, caps=False)
            src = z - 0.60
        elif kind == 'bulb':
            self.rod((x, y, z), (x, y, z - 0.28), 0.008, 'black', 5)
            self.rod((x, y, z - 0.33), (x, y, z - 0.27), 0.022, 'black', 8)
            src = z - 0.38
        elif kind == 'tablet':
            self.rod((x, y, z - 0.09), (x, y, z), 0.15, 'opal', 14, r1=0.17)
            src = z - 0.17
        elif kind == 'tube':
            self.box(x - 0.63, x + 0.63, y - 0.09, y + 0.09, z - 0.08, z, 'white')
            for d in (-0.04, 0.04):
                self.rod((x - 0.6, y + d, z - 0.10), (x + 0.6, y + d, z - 0.10), 0.014, 'opal', 6)
            src = z - 0.20
        elif kind == 'bell':
            self.rod((x, y, z), (x, y, z - 0.5), 0.012, 'black', 5)
            self.rod((x, y, z - 0.85), (x, y, z - 0.5), 0.27, 'metal_grey', 14, r1=0.06, caps=False)
            src = z - 0.82
        else:
            self.rod((x, y, z), (x, y, z + 0.14), 0.07, 'opal', 10)
            src = z + 0.05
        self.rod((x, y, src - 0.035), (x, y, src + 0.035), 0.035, 'bulb', 8)
        self.lamps.append(dict(x=x, y=y, z=src - 0.06, room=room, kind=kind, watts=watts))
        if sw:                                                          # (x, y, nx, ny, floor)
            sx, sy, nx, ny, fl = sw
            b = lambda h, d0, d1, u0, u1, mt: self.box(*((sorted((sx + nx * d0, sx + nx * d1)) + [sy - h, sy + h]) if nx else ([sx - h, sx + h] + sorted((sy + ny * d0, sy + ny * d1)))), fl + u0, fl + u1, mt)
            b(0.04, 0.0, 0.012, 1.46, 1.54, 'white'); b(0.012, 0.012, 0.022, 1.475, 1.525, 'opal_off')
            self.switches.append(dict(x=sx, y=sy, z=fl + 1.5, room=room))

    def room(self, name, x0, y0, x1, y1, z0, z1, floor='parquet', ceil='whitewash', flat=''):
        """The floor and the ceiling of a rectangle, with its record for the HUD."""
        if floor: self.poly([(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)], floor, (0, 0, 1))
        if ceil: self.poly([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], ceil, (0, 0, -1))
        self.rooms.append(dict(name=name, flat=flat, rect=[x0, y0, x1, y1], z=[z0, z1], area=round((x1 - x0) * (y1 - y0), 1)))

    # ---- roofs
    def hip(self, x0, x1, y0, y1, ze, zr, mat, over, fascia='eave', inset=None):
        """A hipped roof on the wall rectangle with the eave overhang `over`; the ridge runs along x."""
        X0, X1, Y0, Y1 = x0 - over, x1 + over, y0 - over, y1 + over
        half = (Y1 - Y0) / 2
        i = half if inset is None else inset
        ym, a, b = (Y0 + Y1) / 2, (X0 + i, (Y0 + Y1) / 2, zr), (X1 - i, (Y0 + Y1) / 2, zr)
        k = zr - ze
        self.poly([(X0, Y0, ze), (X1, Y0, ze), b, a], mat, (0, -k, half))
        self.poly([(X0, Y1, ze), (X1, Y1, ze), b, a], mat, (0, k, half))
        self.poly([(X0, Y0, ze), (X0, Y1, ze), a], mat, (-k, 0, i))
        self.poly([(X1, Y0, ze), (X1, Y1, ze), b], mat, (k, 0, i))
        self.poly([(X0, Y0, ze - 0.06), (X1, Y0, ze - 0.06), (X1, Y1, ze - 0.06), (X0, Y1, ze - 0.06)], fascia, (0, 0, -1))
        self.box(X0, X1, Y0, Y1, ze - 0.06, ze, fascia, skip='tb')
        for p in (a, b):
            for c in ((X0 if p is a else X1, Y0, ze), (X0 if p is a else X1, Y1, ze)):
                self.beam((*c[:2], c[2] + 0.03), (*p[:2], p[2] + 0.03), 0.22, 0.05, mat)
        self.beam((*a[:2], zr + 0.03), (*b[:2], zr + 0.03), 0.28, 0.06, mat)
        g = 0.07                                                         # gutters and downpipes
        for y, s in ((Y0, -1), (Y1, 1)):
            self.rod((X0, y + s * g, ze - 0.06), (X1, y + s * g, ze - 0.06), g, 'gutter', 8)
            for x in (x0 + 0.12, x1 - 0.12):
                yw = (y0 if s < 0 else y1) + s * 0.09
                self.rod((x, y + s * g, ze - 0.1), (x, yw, ze - 0.55), 0.05, 'gutter', 8)
                self.rod((x, yw, ze - 0.55), (x, yw, 0.25), 0.05, 'gutter', 8)

    def chimney_stack(self, x, y, z0, z1, w=0.55, d=0.9, mat='brick_red', cap='sill'):
        self.box(x - w / 2, x + w / 2, y - d / 2, y + d / 2, z0, z1, mat, skip='b')
        self.box(x - w / 2 - 0.05, x + w / 2 + 0.05, y - d / 2 - 0.05, y + d / 2 + 0.05, z1, z1 + 0.09, cap)

    def ladder(self, x, y, z0, z1, nx, ny, cage_from=None, w=0.45, off=0.18, title=''):
        """A vertical steel ladder in front of a wall at (x, y); (nx, ny) = away from the wall. A safety cage from
        the height `cage_from` up."""
        self.soft += 1
        tx, ty = -ny, nx
        at = lambda s, d, z: (x + tx * s + nx * d, y + ty * s + ny * d, z)
        for s in (-w / 2, w / 2):
            self.beam(at(s, off, z0), at(s, off, z1), 0.05, 0.012, 'steel_rust')
            z = z0 + 1.0
            while z < z1 - 0.3:
                self.rod(at(s, 0, z), at(s, off, z), 0.012, 'steel_rust', 5)
                z += 2.4
        z = z0 + 0.3
        while z < z1:
            self.rod(at(-w / 2, off, z), at(w / 2, off, z), 0.011, 'steel_rust', 5)
            z += 0.3
        if cage_from is not None:
            R, n = 0.36, 8
            arc = [(-w / 2, off)] + [(-R * math.cos(math.pi * i / n) , off + 0.32 + R * math.sin(math.pi * i / n)) for i in range(n + 1)] + [(w / 2, off)]
            z = cage_from
            while z <= z1 + 0.01:
                for p, q in zip(arc, arc[1:]):
                    self.beam(at(*p, z), at(*q, z), 0.008, 0.05, 'steel_rust')
                z += 0.9
            for p in arc[1:-1:2]:
                self.beam(at(*p, cage_from), at(*p, z - 0.9), 0.04, 0.008, 'steel_rust')
        self.soft -= 1
        self.ladders.append(dict(x=x, y=y, z0=z0, z1=z1, look=[-nx, -ny], title=title, off=off, w=w))

    def rail(self, pts, h=0.95, mat='metal_dark', n=2, step=1.2, r=0.018):
        """A railing over the points (x, y, z)."""
        for a, b in zip(pts, pts[1:]):
            t = (b[1] - a[1], a[0] - b[0], 0)
            if math.hypot(*t[:2]) > 1e-6:                                # a player does not go through its bars
                for s in (-1, 1):
                    o = [s * .02 * c / math.hypot(*t[:2]) for c in t]
                    q = [tuple(p[i] + o[i] for i in range(3)) for p in (a, b)]
                    self.col.add(self.f, [*q, (*q[1][:2], b[2] + h), (*q[0][:2], a[2] + h)], 'col', tuple(s * c for c in t))
        with self.deco():
            self._rail(pts, h, mat, n, step, r)

    def _rail(self, pts, h, mat, n, step, r):
        for a, b in zip(pts, pts[1:]):
            L = math.dist(a, b)
            for i in range(1, n + 1):
                k = h * i / n
                self.rod((a[0], a[1], a[2] + k), (b[0], b[1], b[2] + k), r, mat, 6)
            m = max(1, round(L / step))
            for i in range(m + 1):
                p = [a[q] + (b[q] - a[q]) * i / m for q in range(3)]
                self.rod(tuple(p), (p[0], p[1], p[2] + h), r, mat, 6)

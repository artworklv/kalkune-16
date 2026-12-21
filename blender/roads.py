"""Roads and railways on the relief (AGENTS.md section 2j, decision "road profiles"): the height model that the
town tiles (build_town.py) and the site (build_site.py) share. Pure Python + numpy, no bpy.

A `Way` is one road or railway. The model gives each way a smooth height profile along its axis (a 65th-percentile
sample of the terrain across the axis every STEP metres, a chord over dips such as a river bed or a culvert, a
Gaussian smoothing), makes all ways that meet at a node share the height of the node (a fixed height wins, then a
rail, then the priority-weighted mean of the roads) with ramps along the roads, builds the circular fillets of the
junction mouths and the decks of the roads over water. `height(X, Z, T)` corrects terrain heights: the carriageway is
flat across with a crown, the ground beside it blends to the terrain in a band.
"""
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from geo import GridIndex, bbox  # noqa: E402

# class -> (sigma m of the smoothing, band m of the blend beside the road, crown (fall per metre from the axis),
#           dip m (a hollow deeper than this under the profile is filled: a bridge, a culvert), ramp m (the length
#           over which a road takes the height of a node), priority at a node, fillet radius m)
PROFILE = {
    'main': (8.0, 6.0, 0.02, 1.0, 40.0, 4.0, 8.0),
    'street': (6.0, 6.0, 0.02, 1.0, 30.0, 3.0, 6.0),
    'service': (4.0, 4.0, 0.015, 1.0, 20.0, 2.0, 4.0),
    'track': (3.0, 4.0, 0.0, 1.5, 15.0, 1.0, 3.0),
    'path': (3.0, 2.5, 0.0, 1.5, 10.0, 0.5, 1.5),
    'rail': (12.0, 5.0, 0.0, 1.0, 0.0, 8.0, 0.0),
    'old': (6.0, 4.0, 0.0, 1.5, 0.0, 1.0, 0.0),
}
STEP = 2.0
MIX = 4                     # the power of the weights in the mix of two ways: the nearer way wins at its edge
RAMP_GRADE = 0.25           # the plateau at a node shrinks before the ramp to the next node gets steeper than this
DECK_TOP = 0.05             # the top of a deck slab above the profile (build_decks of build_town.py)
DECK_THICK = 0.6
SNAP_TAPER = 8.0            # a way that runs onto a higher way: the jump of its raw profile is spread over this length
WALK_W = 1.5                # the width of a sidewalk (road_polys of build_town.py)
WALK_GAP = 0.75             # the sidewalk axis is w/2 + WALK_GAP from the road axis (its inner edge at w/2)
FILLET_MIN, FILLET_MAX = math.radians(25), math.radians(160)
RAIL_CLASSES = ('rail', 'old')


def resample(pts, step):
    """Positions every `step` metres along the polyline and its end: arrays X, Z, UX, UZ (the direction), S (the
    arc length), and the cumulative length of the polyline vertices."""
    P = np.asarray(pts, np.float64)
    seg = np.hypot(np.diff(P[:, 0]), np.diff(P[:, 1]))
    S = np.concatenate([[0.0], np.cumsum(seg)])
    L = float(S[-1])
    ps = np.arange(0.0, L, step)
    if L - (ps[-1] if len(ps) else -1.0) > 1e-6:
        ps = np.append(ps, L)
    # the segment of each sample (the last segment for s == L); zero-length segments are skipped
    good = seg > 1e-9
    idx = np.searchsorted(S, ps, side='right') - 1
    idx = np.clip(idx, 0, len(seg) - 1)
    ux = np.where(good, np.diff(P[:, 0]) / np.where(good, seg, 1), 0)
    uz = np.where(good, np.diff(P[:, 1]) / np.where(good, seg, 1), 0)
    # a sample on a zero-length segment takes the direction of the next good one
    if not good.all():
        gi = np.nonzero(good)[0]
        if len(gi):
            idx = gi[np.clip(np.searchsorted(gi, idx), 0, len(gi) - 1)]
    t = ps - S[idx]
    X = P[idx, 0] + ux[idx] * t
    Z = P[idx, 1] + uz[idx] * t
    return X, Z, ux[idx], uz[idx], ps, S


def smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def poly_inside(poly, x, z):
    """Points (numpy arrays) inside the polygon."""
    hit = np.zeros(np.shape(x), bool)
    for (ax, az), (bx, bz) in zip(poly, poly[1:] + poly[:1]):
        if az == bz:
            continue
        hit ^= ((az > z) != (bz > z)) & (x < ax + (z - az) / (bz - az) * (bx - ax))
    return hit


class Way:
    """One road or railway: pts [(x, z)], width, cls (a PROFILE key), surface ('asphalt' | 'pavement' | 'dirt' |
    'ballast'), walk (the sides with a sidewalk: a tuple of +1 / -1, the sign of the cross product of the direction
    of the way and the vector to the point), curb (bool), ref (the source dict, or None). Computed by RoadModel:
    ps (sample positions 0, STEP, … L), h (the final profile at ps), S (the cumulative length of pts)."""

    def __init__(self, pts, width, cls, surface, walk=(), curb=False, ref=None, name=None):
        self.pts = [(float(x), float(z)) for x, z in pts]
        self.width = float(width)
        self.cls = cls
        self.surface = surface
        self.walk = tuple(walk)
        self.curb = bool(curb)
        self.ref = ref
        self.name = name
        self.closed = len(self.pts) > 2 and self.pts[0] == self.pts[-1]
        self.rail = cls in RAIL_CLASSES
        self.sigma, self.band, self.crown, self.dip, self.ramp, self.priority, self.fillet = PROFILE[cls]
        self.X, self.Z, self.UX, self.UZ, self.ps, self.S = resample(self.pts, STEP)
        self.L = float(self.S[-1])
        self.h0 = self.h1 = self.h = None
        self.box = bbox(self.pts)
        self.fills = []                 # (s0, s1, depth) of the filled dips
        self.snaps = []                 # (ps of the samples, higher way, s on it) of the samples on a higher way

    def at(self, s):
        return np.interp(s, self.ps, self.h)

    def insert(self, ss):
        """Adds sample positions (the nodes of the way), so that `at(s)` is exact there."""
        ps = np.unique(np.concatenate([self.ps, np.clip(np.asarray(ss, np.float64), 0.0, self.L)]))
        if len(ps) == len(self.ps):
            return
        self.h1 = np.interp(ps, self.ps, self.h1)
        self.h0 = np.interp(ps, self.ps, self.h0)
        self.ps = ps
        P = np.asarray(self.pts)
        self.X = np.interp(ps, self.S, P[:, 0])
        self.Z = np.interp(ps, self.S, P[:, 1])
        seg = np.diff(self.S)
        good = seg > 1e-9
        idx = np.clip(np.searchsorted(self.S, ps, side='right') - 1, 0, len(seg) - 1)
        if not good.all():
            gi = np.nonzero(good)[0]
            idx = gi[np.clip(np.searchsorted(gi, idx), 0, len(gi) - 1)]
        self.UX = (P[idx + 1, 0] - P[idx, 0]) / seg[idx]
        self.UZ = (P[idx + 1, 1] - P[idx, 1]) / seg[idx]

    def point(self, s):
        P = np.asarray(self.pts)
        return float(np.interp(s, self.S, P[:, 0])), float(np.interp(s, self.S, P[:, 1]))

    def project(self, x, z):
        """(s, d) of the nearest point of the axis to (x, z)."""
        best = (np.inf, 0.0)
        for k, ((ax, az), (bx, bz)) in enumerate(zip(self.pts, self.pts[1:])):
            dx, dz = bx - ax, bz - az
            l2 = dx * dx + dz * dz
            if l2 < 1e-18:
                continue
            t = max(0.0, min(1.0, ((x - ax) * dx + (z - az) * dz) / l2))
            d = math.hypot(x - ax - t * dx, z - az - t * dz)
            if d < best[0]:
                best = (d, float(self.S[k] + t * math.sqrt(l2)))
        return best[1], best[0]

    def reach(self):
        """How far from the axis the way changes the ground."""
        return self.width / 2 + (WALK_W if self.walk else 0.0) + self.band + 2.0


class RoadModel:
    def __init__(self, ways, terrain, fixed=(), rails_at=(), water=(), skip=None):
        """ways: [Way]; terrain(X, Z) -> heights (numpy arrays in, array out); fixed: [(way, s, h)] points of ways with
        a given height (the border of the site); rails_at: [(road_way, s_road, rail_way, s_rail)] level crossings;
        water: [ring] polygons whose ground the model does not change (a river bed); skip(X, Z) -> bool mask of
        sample points whose terrain is not sampled (the profile is interpolated over them)."""
        self.ways = list(ways)
        self.terrain = terrain
        self.skip = skip
        self.water = [[tuple(p) for p in ring] for ring in water]
        self.water_box = [bbox(r) for r in self.water]
        self.index = GridIndex(256)
        for w in self.ways:
            r = w.reach()
            self.index.add(w, (w.box[0] - r, w.box[1] - r, w.box[2] + r, w.box[3] + r))
        for w in self.ways:
            self._raw(w, skip)
        # the higher ways first: a way whose axis runs inside the zone of a higher way (a footway in the sidewalk
        # zone of a street, a track over a railway embankment) takes the profile of that way there
        done = []
        for w in sorted(self.ways, key=lambda w: -w.priority):
            self._snap(w, done)
            self._smooth(w)
            done.append(w)
        self._nodes(fixed, rails_at)
        self._ramps()
        # second round for the snapped ways: the samples on a higher way take its final profile (with its ramps),
        # the way is smoothed and ramped again to the same node heights
        for w in done:
            if not w.snaps:
                continue
            w.h0 = np.interp(w.ps, w.ps_raw, w.raw)
            for ps, v, sv in w.snaps:
                self._apply_snap(w, np.searchsorted(w.ps, ps), v.at(sv))
            self._smooth(w)
            self._ramp_way(w)
        self._fillets()
        self._decks()
        self.fillet_index = GridIndex(256)
        for f in self.fillets:
            self.fillet_index.add(f, bbox(f['poly']))

    # ---- the profile of one way
    def _project(self, w, px, pz):
        """(d, s, side, over) of points to the axis of a way: the distance, the arc length of the nearest point, the
        sign of the cross product of the direction of the way and the vector to the point, and the distance along the
        axis beyond an end of the way (0 beside the way)."""
        d = np.full(len(px), np.inf)
        s = np.zeros(len(px))
        side = np.zeros(len(px))
        over = np.zeros(len(px))
        P = np.asarray(w.pts)
        n = len(P) - 1
        for k in range(n):
            ax, az = P[k]
            dx, dz = P[k + 1] - P[k]
            l2 = dx * dx + dz * dz
            if l2 < 1e-18:
                continue
            ln = math.sqrt(l2)
            tr = ((px - ax) * dx + (pz - az) * dz) / l2
            t = np.clip(tr, 0, 1)
            ex, ez = px - ax - t * dx, pz - az - t * dz
            dk = np.hypot(ex, ez)
            better = dk < d
            d = np.where(better, dk, d)
            s = np.where(better, w.S[k] + t * ln, s)
            side = np.where(better, np.sign(dx * ez - dz * ex), side)
            # the overshoot along the axis beyond an end of the way
            ov = np.zeros(len(px))
            if k == 0 and not w.closed:
                ov = np.maximum(ov, -tr * ln)
            if k == n - 1 and not w.closed:
                ov = np.maximum(ov, (tr - 1) * ln)
            over = np.where(better, np.maximum(ov, 0.0), over)
        return d, s, side, over

    def _snap(self, w, higher):
        w.raw, w.ps_raw = w.h0.copy(), w.ps.copy()
        if not higher:
            return
        cand = [v for v in self.index.near(*w.box) if v in higher]
        for v in cand:
            lim = v.width / 2 + (WALK_W if v.walk else 0.0)
            pad = lim + w.width / 2 + 0.3
            sel = np.nonzero((w.X >= v.box[0] - pad) & (w.X <= v.box[2] + pad) & (w.Z >= v.box[1] - pad) & (w.Z <= v.box[3] + pad))[0]
            if not len(sel):
                continue
            d, s, side, over = self._project(v, w.X[sel], w.Z[sel])
            # the strips overlap (or nearly): the axis of the lower way within the zone of the higher way plus half
            # the width of the lower way and a margin
            on = d <= v.width / 2 + w.width / 2 + 0.3
            if v.walk:
                for sg in v.walk:
                    on |= (side == sg) & (d <= lim + w.width / 2 + 0.3)
            if on.any():
                self._apply_snap(w, sel[on], np.interp(s[on], v.ps, v.h1))
                w.snaps.append((w.ps[sel[on]], v, s[on]))

    def _apply_snap(self, w, idx, values):
        """Sets the raw profile of the samples `idx` and tapers the jump at each end of a run over SNAP_TAPER metres
        of the samples before and after it (a track that runs into an embanked road at a shallow angle)."""
        h0 = w.h0
        before = h0.copy()
        h0[idx] = values
        n = len(h0)
        m = int(round(SNAP_TAPER / STEP))
        flags = np.zeros(n, bool)
        flags[idx] = True
        k = 0
        while k < n:
            if not flags[k]:
                k += 1
                continue
            a = k
            while k < n and flags[k]:
                k += 1
            b = k - 1
            for edge, step in ((a, -1), (b, 1)):
                jump = h0[edge] - before[edge]
                for q in range(1, m + 1):
                    t = edge + step * q
                    if t < 0 or t >= n or flags[t]:
                        break
                    h0[t] = before[t] + jump * (1 - q / (m + 1))

    def _raw(self, w, skip):
        n = len(w.ps)
        o = np.linspace(-(w.width / 2 + 1.0), w.width / 2 + 1.0, 9)
        PX = w.X[:, None] - w.UZ[:, None] * o
        PZ = w.Z[:, None] + w.UX[:, None] * o
        hs = np.asarray(self.terrain(PX.ravel(), PZ.ravel()), np.float64).reshape(PX.shape)
        h0 = np.percentile(hs, 65, axis=1)
        if skip is not None:
            m = np.asarray(skip(w.X, w.Z), bool)
            if m.any() and not m.all():
                h0[m] = np.interp(w.ps[m], w.ps[~m], h0[~m])
        w.h0 = h0.copy()
        # dips: a hollow under the chord of the neighbours (bridges, culverts, the noise of the grid)
        if n >= 7:
            if w.closed:
                a = np.concatenate([h0[:-1], h0[:-1], h0[:-1]])
                off = n - 1
            else:
                a, off = h0, 0
            a = self._fill_dips(a, w.dip, w)
            h0 = np.append(a[off:off + n - 1], a[off]) if w.closed else a
        w.h0 = h0

    def _smooth(self, w):
        n = len(w.ps)
        h0 = w.h0
        sig = w.sigma / STEP
        r = max(1, int(math.ceil(3 * sig)))
        kx = np.arange(-r, r + 1)
        ker = np.exp(-0.5 * (kx / sig) ** 2)
        ker /= ker.sum()
        if w.closed and n - 1 > 0:
            core = h0[:-1]
            reps = 2 * r // max(1, len(core)) + 3
            pad = np.pad(core, r, mode='wrap') if len(core) > r else np.concatenate([core] * reps)[:len(core) + 2 * r]
            sm = np.convolve(pad, ker, mode='valid')
            h1 = np.append(sm, sm[0])
        else:
            pad = np.pad(h0, r, mode='edge')
            h1 = np.convolve(pad, ker, mode='valid')
        w.h1 = h1
        w.h = h1.copy()

    def _fill_dips(self, h, D, w):
        n = len(h)
        dip = np.zeros(n)
        for m in (3, 6, 12, 20):
            if 2 * m >= n:
                continue
            chord = np.minimum(h[:-2 * m], h[2 * m:])
            dip[m:n - m] = np.maximum(dip[m:n - m], chord - h[m:n - m])
        mark = dip > D
        if not mark.any():
            return h
        out = h.copy()
        k = 0
        while k < n:
            if not mark[k]:
                k += 1
                continue
            a = k
            while k < n and mark[k]:
                k += 1
            b = k - 1
            # extend outward while the ground still rises
            e = 0
            while a > 0 and e < 15 and h[a - 1] >= h[a] + 0.02:
                a -= 1
                e += 1
            e = 0
            while b < n - 1 and e < 15 and h[b + 1] >= h[b] + 0.02:
                b += 1
                e += 1
            # the chord from the sample before the run to the sample after it; a run that reaches an end of the
            # way (a bridge or a culvert that is a way of its own) keeps the end sample
            la, rb = max(a - 1, 0), min(b + 1, n - 1)
            if rb - la < 2:
                continue
            depth = float(min(h[la], h[rb]) - h[la:rb + 1].min())
            out[la:rb + 1] = np.linspace(h[la], h[rb], rb - la + 1)
            w.fills.append((float(w.ps[min(la, len(w.ps) - 1)]), float(w.ps[min(rb, len(w.ps) - 1)]), depth))
        return out

    # ---- nodes
    def _nodes(self, fixed, rails_at):
        key = lambda x, z: (round(x, 2), round(z, 2))
        nodes = {}
        for w in self.ways:
            for i, (x, z) in enumerate(w.pts):
                if w.closed and i == len(w.pts) - 1:
                    continue
                if self.skip is not None and bool(self.skip(np.array([x]), np.array([z]))[0]):
                    continue                # a node in the skipped region (the site): the site has its own roads
                nodes.setdefault(key(x, z), dict(entries=[], fixed=None, pos=(x, z)))['entries'].append((w, float(w.S[i]), i))
        for w, s, h in fixed:
            x, z = w.point(s)
            nd = nodes.setdefault(key(x, z), dict(entries=[], fixed=None, pos=(x, z)))
            nd['entries'].append((w, float(s), None))
            nd['fixed'] = float(h)
        for rw, sr, rl, sl in rails_at:
            x, z = rw.point(sr)
            nd = nodes.setdefault(key(x, z), dict(entries=[], fixed=None, pos=(x, z)))
            nd['entries'].append((rw, float(sr), None))
            nd['entries'].append((rl, float(sl), None))
        self.nodes = []
        fixed_at = [(nd['pos'], nd['fixed']) for nd in nodes.values() if nd['fixed'] is not None]
        for nd in nodes.values():
            ways = {}
            for w, s, i in nd['entries']:
                ways.setdefault(id(w), (w, s))
            if len(ways) < 2 and nd['fixed'] is None:
                continue
            if nd['fixed'] is None:
                # a junction next to a fixed point (a side road that leaves the main road at the border of the site)
                # takes the fixed height: two heights 0.1 m apart would be a step
                for (fx, fz), fh in fixed_at:
                    if math.hypot(fx - nd['pos'][0], fz - nd['pos'][1]) < 3 * STEP:
                        nd['fixed'] = fh
                        break
            if nd['fixed'] is not None:
                H = nd['fixed']
            else:
                rails = [(w, s) for w, s in ways.values() if w.rail]
                if rails:
                    H = float(np.mean([np.interp(s, w.ps, w.h1) for w, s in rails]))
                else:
                    num = sum(w.priority * float(np.interp(s, w.ps, w.h1)) for w, s in ways.values())
                    den = sum(w.priority for w, s in ways.values())
                    H = num / den
            nd['h'] = H
            nd['ways'] = ways
            self.nodes.append(nd)
        per = {}
        for nd in self.nodes:
            for w, s in nd['ways'].values():
                per.setdefault(id(w), (w, []))[1].append(s)
        for w, ss in per.values():
            w.insert(ss)
            w.h = w.h1.copy()

    def _ramps(self):
        """The roads take the height of their nodes (a sample position of the way, `insert`) with a linear ramp of
        `ramp` metres on each side; two nodes nearer than 2 ramp: linear between them."""
        per = {}
        for nd in self.nodes:
            through = {id(w) for w, s, i in nd['entries'] if i is None or (0 < i < len(w.pts) - 1) or w.closed}
            for w, s in nd['ways'].values():
                if w.rail:
                    continue
                # the way holds the height of the node through the carriageway of each other way that crosses it or
                # that it runs into (the mouth of a T junction, a crossing): the ramp starts at the edge. Two ways
                # that meet end to end (one road in two pieces) give each other no plateau.
                e = max([v.width / 2 for v, _ in nd['ways'].values()
                         if v is not w and (id(v) in through or id(w) in through)] or [0.0])
                per.setdefault(id(w), (w, []))[1].append((s, nd['h'], e))
        for w in self.ways:
            w.nodes = []
        for w, nodes in per.values():
            nodes.sort()
            w.nodes = nodes
            self._ramp_way(w)

    def _ramp_way(self, w):
        nodes = w.nodes
        if not nodes:
            w.h = w.h1.copy()
            return
        # the plateau takes at most a third of the way to the next node, and leaves the ramp between two nodes
        # a grade of RAMP_GRADE or less (a short stub between two roads at different heights)
        el = [min(e, (s - nodes[i - 1][0]) / 3) if i > 0 else e for i, (s, H, e) in enumerate(nodes)]
        er = [min(e, (nodes[i + 1][0] - s) / 3) if i + 1 < len(nodes) else e for i, (s, H, e) in enumerate(nodes)]
        for i in range(len(nodes) - 1):
            gap = nodes[i + 1][0] - nodes[i][0]
            need = abs(nodes[i + 1][1] - nodes[i][1]) / RAMP_GRADE
            both = er[i] + el[i + 1]
            if both > 0 and gap - both < need:
                f = max(0.0, gap - need) / both
                er[i] *= f
                el[i + 1] *= f
        knots = []
        for i, (s, H, e) in enumerate(nodes):
            knots.append((s, H - float(np.interp(s, w.ps, w.h1))))
            for q in (s - el[i], s + er[i]):
                if abs(q - s) > 1e-6 and 0 <= q <= w.L:
                    knots.append((q, H - float(np.interp(q, w.ps, w.h1))))
        knots.sort()
        merged = []
        for s, v in knots:
            if merged and abs(s - merged[-1][0]) < 1e-6:
                continue
            merged.append((s, v))
        if w.closed:
            merged = sorted([(s - w.L, v) for s, v in merged] + merged + [(s + w.L, v) for s, v in merged])
        ks, kv = [], []
        prev = None
        for s, v in merged:
            if prev is None:
                if not w.closed and s - w.ramp > 0:
                    ks.append(s - w.ramp)
                    kv.append(0.0)
            elif s - prev > 2 * w.ramp:
                ks += [prev + w.ramp, s - w.ramp]
                kv += [0.0, 0.0]
            ks.append(s)
            kv.append(v)
            prev = s
        if not w.closed and prev + w.ramp < w.L:
            ks.append(prev + w.ramp)
            kv.append(0.0)
        w.h = w.h1 + np.interp(w.ps, ks, kv)

    # ---- fillets at the junction mouths
    def _fillets(self):
        self.fillets = []
        for nd in self.nodes:
            arms = []
            nx, nz = nd['pos']
            for w, s, i in nd['entries']:
                if w.rail or i is None:
                    continue
                n = len(w.pts)
                nbrs = []
                if i > 0:
                    nbrs.append(w.pts[i - 1])
                elif w.closed:
                    nbrs.append(w.pts[n - 2])
                if i < n - 1:
                    nbrs.append(w.pts[i + 1])
                for (px, pz) in nbrs:
                    ln = math.hypot(px - nx, pz - nz)
                    if ln < 1e-6:
                        continue
                    arms.append((math.atan2((pz - nz) / ln, (px - nx) / ln), (px - nx) / ln, (pz - nz) / ln, ln, w))
            if len(arms) < 2:
                continue
            arms.sort(key=lambda a: a[0])
            m = len(arms)
            for k in range(m):
                a1, a2 = arms[k], arms[(k + 1) % m]
                if a1 is a2:
                    continue
                gap = (a2[0] - a1[0]) % (2 * math.pi)
                if not (FILLET_MIN <= gap < FILLET_MAX):
                    continue
                u1 = np.array([a1[1], a1[2]])
                u2 = np.array([a2[1], a2[2]])
                w1, w2 = a1[4], a2[4]
                # the tangent length R / tan(gap / 2) stays under 10 m: a sharp angle gets a smaller radius
                R = min(w1.fillet, w2.fillet, 0.4 * min(a1[3], a2[3]), 10.0 * math.tan(gap / 2))
                if R < 0.8:
                    continue
                n1 = np.array([-u1[1], u1[0]])          # the ccw normal of u1: toward u2
                n2 = np.array([u2[1], -u2[0]])          # the cw normal of u2: toward u1
                N = np.array(nd['pos'])
                A = N + n1 * w1.width / 2
                B = N + n2 * w2.width / 2
                M = np.array([[u1[0], -u2[0]], [u1[1], -u2[1]]])
                det = M[0, 0] * M[1, 1] - M[0, 1] * M[1, 0]
                if abs(det) < 1e-9:
                    continue
                t = np.linalg.solve(M, B - A)
                P = A + u1 * t[0]
                if np.hypot(*(P - N)) > 30:
                    continue
                phi = gap / 2
                T1 = P + u1 * (R / math.tan(phi))
                T2 = P + u2 * (R / math.tan(phi))
                bis = u1 + u2
                bis /= np.hypot(*bis)
                O = P + bis * (R / math.sin(phi))
                th1 = math.atan2(T1[1] - O[1], T1[0] - O[0])
                th2 = math.atan2(T2[1] - O[1], T2[0] - O[0])
                d = (th2 - th1 + math.pi) % (2 * math.pi) - math.pi
                arc = [(float(O[0] + R * math.cos(th1 + d * q / 9)), float(O[1] + R * math.sin(th1 + d * q / 9))) for q in range(1, 9)]
                poly = [tuple(map(float, P)), tuple(map(float, T1))] + arc + [tuple(map(float, T2))]
                # a fillet that runs into the carriageway of a third way (a small triangle of ways) is left out
                px = np.array([p[0] for p in poly])
                pz = np.array([p[1] for p in poly])
                fb = bbox(poly)
                if any(v is not w1 and v is not w2 and not v.rail and self._project(v, px, pz)[0].min() < v.width / 2
                       for v in self.index.near(*fb)):
                    continue
                low = w1 if w1.priority <= w2.priority else w2
                self.fillets.append(dict(poly=poly, surface=low.surface, curb=w1.curb and w2.curb, h=nd['h'], node=tuple(nd['pos']),
                                         ways=(w1, w2), arc=(tuple(map(float, O)), R - 0.075, th1, th1 + d)))

    # ---- decks over water
    def _decks(self):
        self.decks = []
        roads = [w for w in self.ways if not w.rail]
        for w in self.ways:
            w.decks = []
        # the samples of all roads inside a water ring: one test of each ring on all its candidate samples
        AX = np.concatenate([w.X for w in roads]) if roads else np.zeros(0)
        AZ = np.concatenate([w.Z for w in roads]) if roads else np.zeros(0)
        INS = np.zeros(len(AX), bool)
        starts = np.cumsum([0] + [len(w.ps) for w in roads])
        for ring, box in zip(self.water, self.water_box):
            sel = np.nonzero((AX >= box[0]) & (AX <= box[2]) & (AZ >= box[1]) & (AZ <= box[3]))[0]
            if len(sel):
                INS[sel] |= poly_inside(ring, AX[sel], AZ[sel])
        for wi, w in enumerate(roads):
            ins = INS[starts[wi]:starts[wi + 1]]
            if not ins.any():
                continue
            runs = []
            k = 0
            n = len(ins)
            while k < n:
                if not ins[k]:
                    k += 1
                    continue
                a = k
                while k < n and ins[k]:
                    k += 1
                runs.append([float(w.ps[a]), float(w.ps[k - 1])])
            merged = [runs[0]]
            for a, b in runs[1:]:
                if a - merged[-1][1] < 8.0:
                    merged[-1][1] = b
                else:
                    merged.append([a, b])
            for a, b in merged:
                s0, s1 = max(0.0, a - 4.0), min(w.L, b + 4.0)
                ss = np.append(np.arange(s0, s1, STEP), s1)
                axis = [w.point(float(s)) for s in ss]
                self.decks.append(dict(way=w, s0=s0, s1=s1, axis=axis, h=[float(v) for v in w.at(ss)], ss=[float(v) for v in ss],
                                       half=w.width / 2 + (WALK_W if w.walk else 0.0) + 0.3))
        # a deck whose axis runs in the zone of a deck of a higher way (a footway beside the carriageway of a
        # bridge) rides on that deck: the slab of the higher deck widens to carry it
        keep = []
        for dk in sorted(self.decks, key=lambda d: -d['way'].priority):
            w = dk['way']
            ax = np.array([p[0] for p in dk['axis']])
            az = np.array([p[1] for p in dk['axis']])
            rides = False
            for other in keep:
                v = other['way']
                if v.priority < w.priority or (v.priority == w.priority and v.width <= w.width):
                    continue
                d, s, side, over = self._project(v, ax, az)
                on = (d <= v.width / 2 + (WALK_W if v.walk else 0.0) + 0.3) & (s >= other['s0'] - 1e-6) & (s <= other['s1'] + 1e-6)
                if on.mean() >= 0.8:
                    other['half'] = max(other['half'], float(d[on].max()) + w.width / 2 + 0.3)
                    rides = True
                    break
            if not rides:
                keep.append(dk)
        for dk in keep:
            dk['way'].decks.append((dk['s0'], dk['s1'], dk['half']))
        self.decks = keep

    def deck_poly(self, deck):
        """The outline of the slab of a deck (2 × `half` wide)."""
        w = 2 * deck['half']
        axis = deck['axis']
        left, right = [], []
        for k, (x, z) in enumerate(axis):
            a = axis[max(0, k - 1)]
            b = axis[min(len(axis) - 1, k + 1)]
            ux, uz = b[0] - a[0], b[1] - a[1]
            ln = math.hypot(ux, uz) or 1.0
            nx, nz = -uz / ln * w / 2, ux / ln * w / 2
            left.append((x + nx, z + nz))
            right.append((x - nx, z - nz))
        return left + right[::-1]

    # ---- the corrected ground
    def height(self, X, Z, T, decks=False):
        """The ground heights of points (X, Z) whose terrain heights are T. With `decks`, a point on the slab of a
        deck gets the height of the deck (the top of the road), else the ground under the deck (the river bed)."""
        shape = np.shape(X)
        X = np.asarray(X, np.float64).ravel()
        Z = np.asarray(Z, np.float64).ravel()
        T = np.asarray(T, np.float64).ravel()
        n = len(X)
        if n == 0:
            return np.reshape(T, shape)
        bx0, bz0, bx1, bz1 = X.min(), Z.min(), X.max(), Z.max()
        num = np.zeros(n)
        den = np.zeros(n)
        top = np.zeros(n)
        deckh = np.full(n, np.nan)
        inwater = np.zeros(n, bool)
        for ring, box in zip(self.water, self.water_box):
            if box[2] < bx0 or box[0] > bx1 or box[3] < bz0 or box[1] > bz1:
                continue
            sel = np.nonzero((X >= box[0]) & (X <= box[2]) & (Z >= box[1]) & (Z <= box[3]))[0]
            if len(sel):
                inwater[sel] |= poly_inside(ring, X[sel], Z[sel])
        # fillets: inside one, the two ways of the fillet count as the carriageway, each with the weight of the
        # distance to the edge of the other arm (the surface goes over from one arm to the other)
        fzone = {}
        for f in self.fillet_index.near(bx0, bz0, bx1, bz1):
            box = bbox(f['poly'])
            sel = np.nonzero((X >= box[0]) & (X <= box[2]) & (Z >= box[1]) & (Z <= box[3]))[0]
            if not len(sel):
                continue
            m = poly_inside(f['poly'], X[sel], Z[sel])
            if not m.any():
                continue
            pts = sel[m]
            w1, w2 = f['ways']
            de1 = np.maximum(0.0, self._project(w1, X[pts], Z[pts])[0] - w1.width / 2)
            de2 = np.maximum(0.0, self._project(w2, X[pts], Z[pts])[0] - w2.width / 2)
            tot = np.maximum(de1 + de2, 1e-6)
            for w, fw in ((w1, de2 / tot), (w2, de1 / tot)):
                fz = fzone.setdefault(id(w), np.zeros(n))
                fz[pts] = np.maximum(fz[pts], fw)
        # pass 1: the zone weight, the band weight and the target of each way at the points it reaches
        parts = []
        for w in self.index.near(bx0, bz0, bx1, bz1):
            r = w.reach()
            sel = np.nonzero((X >= w.box[0] - r) & (X <= w.box[2] + r) & (Z >= w.box[1] - r) & (Z <= w.box[3] + r) & (~inwater | (decks and len(w.decks) > 0)))[0]
            if not len(sel):
                continue
            d, s, side, over = self._project(w, X[sel], Z[sel])
            edge = w.width / 2
            zone = d <= edge + 1e-6
            ondeck = np.zeros(len(sel), bool)
            slab = np.zeros(len(sel), bool)
            for s0_, s1_, half_ in w.decks:
                run = (s >= s0_) & (s <= s1_)
                ondeck |= run
                slab |= run & (d <= half_ + 1e-6)
            lim = np.full(len(sel), edge)
            if w.walk:
                onwalk = np.zeros(len(sel), bool)
                for sg in w.walk:
                    onwalk |= side == sg
                lim = np.where(onwalk, edge + WALK_W, edge)
                zone |= onwalk & (d <= edge + WALK_W + 1e-6)
            de = np.maximum(0.0, d - lim)
            # beyond an end of the way its influence fades along the axis: the way that goes on from the node owns
            # the ground there
            fade = 1.0 - smoothstep(over / (w.band / 2))
            zw = zone.astype(np.float64)
            fz = fzone.get(id(w))
            if fz is not None:
                fw = fz[sel]
                zw = np.where(fw > 0, fw, zw)
                zone = zone | (fw > 0)          # a fillet is paved: the full weight against the terrain
            zw *= fade
            bw = np.where(zone, 1.0, 1.0 - smoothstep(de / w.band)) * fade
            target = w.at(s) - w.crown * np.where(ondeck, 0.0, np.minimum(d, edge))
            if decks and len(w.decks):
                deckh[sel[slab]] = w.at(s[slab]) + DECK_TOP
            top[sel] = np.maximum(top[sel], np.maximum(zw, bw))
            parts.append((sel, zw, bw, target))
        # pass 2: the mix. The carriageways (and the fillets) average by their zone weights; the bands average by
        # their weights to the power MIX (the nearer way wins at its edge); a point in a carriageway takes the
        # carriageway mix, else the band mix
        zs = np.zeros(n)
        znum = np.zeros(n)
        for sel, zw, bw, target in parts:
            zs[sel] += zw
            znum[sel] += zw * target
            bm = bw ** MIX
            num[sel] += bm * target
            den[sel] += bm
        f = np.minimum(zs, 1.0)
        mix = f * znum / np.maximum(zs, 1e-12) + (1.0 - f) * num / np.maximum(den, 1e-12)
        out = T + np.where(np.maximum(zs, den) > 0, (mix - T) * top, 0.0)
        if decks:
            out = np.where(np.isfinite(deckh), deckh, out)
        return np.reshape(out, shape)

    # ---- statistics
    def check(self, region=None):
        """Per class: the cross slope between the two edges, the 2nd difference along the axis, the grade; the node
        mismatch; the counts. `region(X, Z)` -> mask limits the samples. Returns (table dict, worst list)."""
        rows = {}
        worst = []
        for w in self.ways:
            if w.rail or len(w.ps) < 3:
                continue
            # uniform samples every STEP (the node samples of `insert` are not evenly spaced)
            X, Z, UX, UZ, ps, _ = resample(w.pts, STEP)
            m = np.ones(len(ps), bool) if region is None else np.asarray(region(X, Z), bool)
            if not m.any():
                continue
            e = w.width / 2
            pts = np.concatenate([X, X - UZ * e, X + UZ * e]), np.concatenate([Z, Z + UX * e, Z - UX * e])
            T = np.asarray(self.terrain(*pts), np.float64)
            Hh = self.height(pts[0], pts[1], T, decks=True)
            n = len(ps)
            hc, hl, hr = Hh[:n], Hh[n:2 * n], Hh[2 * n:]
            cross = np.abs(hl - hr) / w.width
            bump = np.abs(np.diff(hc, 2))
            grade = np.abs(np.diff(hc)) / STEP
            st = rows.setdefault(w.cls, dict(n=0, cross=[], bump=[], grade=[]))
            st['n'] += int(m.sum())
            st['cross'].append(cross[m])
            mb = m[1:-1]
            st['bump'].append(bump[mb])
            st['grade'].append(grade[m[1:]])
            for k in np.nonzero(m)[0]:
                if cross[k] > 0.03:
                    worst.append(('cross', float(cross[k]), w.cls, w.name, round(float(X[k]), 1), round(float(Z[k]), 1)))
                if 0 < k < n - 1 and bump[k - 1] > 0.2:
                    worst.append(('bump', float(bump[k - 1]), w.cls, w.name, round(float(X[k]), 1), round(float(Z[k]), 1)))
        table = {}
        for c, st in rows.items():
            cr, bp, gr = (np.concatenate(v) if v else np.zeros(1) for v in (st['cross'], st['bump'], st['grade']))
            table[c] = dict(n=st['n'], cross_p50=float(np.median(cr)), cross_p90=float(np.percentile(cr, 90)),
                            cross_p99=float(np.percentile(cr, 99)), cross_max=float(cr.max()), bump_max=float(bp.max()),
                            bumps_over_0_3=int((bp > 0.3).sum()), grade_p90=float(np.percentile(gr, 90)), grade_max=float(gr.max()))
        mis = 0.0
        for nd in self.nodes:
            for w, s in nd['ways'].values():
                if not w.rail:
                    mis = max(mis, abs(float(w.at(s)) - nd['h']))
        table['_'] = dict(nodes=len(self.nodes), mismatch=mis, fillets=len(self.fillets), decks=len(self.decks),
                          fills=sum(len(w.fills) for w in self.ways))
        worst.sort(key=lambda t: -t[1])
        return table, worst

    def report(self, region=None, title='roads'):
        table, worst = self.check(region)
        print(f'{title}: {"class":8s} {"n":>6s} {"cross p50":>9s} {"p90":>6s} {"p99":>6s} {"max":>6s} {"bump max":>8s} {">0.3":>5s} {"grade p90":>9s} {"max":>6s}')
        for c, t in table.items():
            if c == '_':
                continue
            print(f'{title}: {c:8s} {t["n"]:6d} {t["cross_p50"] * 100:8.1f}% {t["cross_p90"] * 100:5.1f}% {t["cross_p99"] * 100:5.1f}% '
                  f'{t["cross_max"] * 100:5.1f}% {t["bump_max"]:8.2f} {t["bumps_over_0_3"]:5d} {t["grade_p90"] * 100:8.1f}% {t["grade_max"] * 100:5.1f}%')
        g = table['_']
        print(f'{title}: nodes {g["nodes"]}, mismatch {g["mismatch"]:.4f} m, fillets {g["fillets"]}, decks {g["decks"]}, filled dips {g["fills"]}')
        long_fills = [(w.name or w.cls, round(a), round(b), round(dp, 2)) for w in self.ways for a, b, dp in w.fills if b - a > 120]
        if long_fills:
            print(f'{title}: filled dips longer than 120 m: {long_fills}')
        for t in worst[:12]:
            print(f'{title}: worst {t[0]} {t[1]:.3f} {t[2]} {t[3]} at ({t[4]}, {t[5]})')
        return table, worst

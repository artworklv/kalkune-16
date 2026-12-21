"""First-person clips of the SVD (README.md in this folder). No free SVD clip pack exists: the clips are those of the
AK-74M (w_ak74m_fp.json, from `ak_anim_martinez`), moved to the SVD of w_svd.py:

- the two weapon frames are aligned at the pistol grip (the right hand): the front of the grip, and in height the
  same fraction of the way from the trigger down to the grip bottom; the right hand moves with the charging handle while it works the bolt (reload_empty);
- the left hand follows the part that it holds in the AK clip: the handguard (same fraction of its length, same
  place round its section), the magazine (moved with the magazine, which turns about its front lug as the AK
  magazine does; the hand keeps its place on the magazine, scaled to the size of the SVD magazine) or the charging
  handle. Near two parts the moves blend by distance (Gaussian weights, SIGMA);
- the magazine and the bolt move as in the AK clip, about their own places on the SVD.

    Blender -b --factory-startup -P blender/weapons/w_svd_fp.py

It also writes blender/previews/fp_w_svd_check.png: 4 frames of the reload clip on the SVD, with the palm centres
(spheres), fwd (red) and the palm normal (blue) that the file has.
"""
import bpy, json, math, os, sys
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K

AK_JSON = os.path.join(HERE, 'w_ak74m_fp.json')
OUT = os.path.join(HERE, 'w_svd_fp.json')
PREV = os.path.join(K.ROOT, 'blender', 'previews')
SIGMA = 0.05            # m, the distance scale of the blend between the parts that the left hand holds


def run_root(root):
    P = os.path.join(HERE, f'{root}.py')
    g = {'__file__': P, '__name__': f'k16weapon_{root}'}
    exec(compile(open(P).read(), P, 'exec'), g)
    return g['load']()


class Anchors:
    """The places of one rifle (weapon frame) where the hands hold it."""

    def __init__(self, m):
        body = m['parts']['body']
        tree = K.bvh(body)
        self.tree = tree
        self.hg = m['handguard']          # y range of the lower handguard
        self.trig_z = m['trigger_z']      # the centre of the trigger
        # pistol grip: its front (the finger side) at 60 % and 85 % of the way from the trigger down to the grip
        # bottom (below the trigger guard); a ray from the front along -Y
        zb = min(r[0] for r in K.under_profile(tree, np.arange(-0.16, -0.02, 0.005)) if r)
        ys = []
        for f in (0.6, 0.85):
            z = self.trig_z + (zb - self.trig_z) * f
            ys.append(tree.ray_cast(Vector((0, 0.03, z)), Vector((0, -1, 0)), 0.3)[0].y)
        self.grip = Vector((0.0, sum(ys) / 2, self.trig_z))
        self.grip_bottom = zb
        # magazine: the front lug (front of the top), the top and bottom centres
        mp = K.points(m['parts']['mag'])
        top = mp[mp[:, 2] > mp[:, 2].max() - 0.02]
        bot = mp[mp[:, 2] < mp[:, 2].min() + 0.02]
        self.lug = Vector((0.0, float(top[:, 1].max()), float(mp[:, 2].max())))
        self.mag_top = Vector(top.mean(0).tolist())
        self.mag_bot = Vector(bot.mean(0).tolist())
        self.mag_len = float(top[:, 1].max() - top[:, 1].min())
        self.mag_h = float(mp[:, 2].max() - mp[:, 2].min())
        # charging handle: the end of the bolt part on the right
        bp = K.points(m['parts']['bolt'])
        self.handle = Vector(bp[bp[:, 0] > bp[:, 0].max() - 0.006].mean(0).tolist())

    def section(self, y):
        """Bottom z, centre x and half-width of the handguard at y."""
        zb, a, b = K.under_profile(self.tree, [y])[0]
        return zb, (a + b) / 2, (b - a) / 2

    def __repr__(self):
        r = lambda v: [round(c, 4) for c in v]
        return (f'handguard {r(self.hg)} trigger z {self.trig_z:.4f} grip {r(self.grip)} lug {r(self.lug)} '
                f'mag {self.mag_len * 1000:.0f} x {self.mag_h * 1000:.0f} mm handle {r(self.handle)}')


def seg_dist(p, a, b):
    ab = b - a
    t = max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return (p - (a + ab * t)).length


def main():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    ak = run_root('w_ak74m')
    pt = K.points([o for o in ak['parts']['body'] if o.name.startswith('trigger_low')])
    ak['trigger_z'] = float((pt[:, 2].min() + pt[:, 2].max()) / 2)
    A = Anchors(ak)
    for o in ak['all']:
        o.hide_render = True
        o.hide_viewport = True
    svd = run_root('w_svd')
    pt = K.points([o for o in svd['parts']['body'] if o.name.startswith('Plane.005_')])
    svd['trigger_z'] = float((pt[:, 2].min() + pt[:, 2].max()) / 2)
    S = Anchors(svd)
    print('AK ', A, flush=True)
    print('SVD', S, flush=True)

    src = json.load(open(AK_JSON))
    l0 = Vector(src['clips']['idle']['frames'][0]['l'][0])
    r0 = Vector(src['clips']['idle']['frames'][0]['r'][0])
    # the right hand: the grip front of the SVD in y; in z the same fraction of the way from the trigger down to the
    # grip bottom (the SVD trigger sits 33 mm lower under the bore, the grip bottoms are at the same height)
    zr = S.trig_z + (r0.z - A.trig_z) * (S.grip_bottom - S.trig_z) / (A.grip_bottom - A.trig_z)
    d_grip = Vector((0.0, S.grip.y - A.grip.y, zr - r0.z))
    d_mag = S.lug - A.lug
    d_bolt = S.handle - A.handle
    D = Matrix.Diagonal((1.0, S.mag_len / A.mag_len, S.mag_h / A.mag_h, 1.0))
    print('moves: grip', K.v3(d_grip, 4), 'mag', K.v3(d_mag, 4), 'bolt', K.v3(d_bolt, 4),
          'mag scale', K.v3((D[1][1], D[2][2]), 3), flush=True)


    def hg_move(p):
        """The move of a point on the AK handguard to the same place on the SVD handguard."""
        f = (p.y - A.hg[0]) / (A.hg[1] - A.hg[0])
        y = S.hg[0] + f * (S.hg[1] - S.hg[0])
        zb_a, cx_a, w_a = A.section(p.y)
        zb_s, cx_s, w_s = S.section(y)
        q = Vector((cx_s + (p.x - cx_a) * w_s / w_a, y, zb_s + (p.z - zb_a)))
        return q - p

    d_hg = hg_move(l0)
    print('left hand at rest: AK', K.v3(l0, 4), '-> SVD', K.v3(l0 + d_hg, 4), flush=True)
    Tg = Matrix.Translation(-d_grip)
    Tm, Tmi = Matrix.Translation(d_mag), Matrix.Translation(-d_mag)
    Tb, Tbi = Matrix.Translation(d_bolt), Matrix.Translation(-d_bolt)
    clips = {}
    for name, c in src['clips'].items():
        frames = []
        wmax = []
        for fr in c['frames']:
            Mak = K.unrows(fr['mag'])
            Bak = K.unrows(fr['bolt'])
            out = dict(w=K.rows(K.unrows(fr['w']) @ Tg))
            # the right hand: on the grip, or on the charging handle (reload_empty works the bolt with it)
            r = [Vector(v) for v in fr['r']]
            wr = np.exp(-(np.array(((r[0] - r0).length, (r[0] - Bak @ A.handle).length)) / SIGMA) ** 2) + 1e-12
            wr /= wr.sum()
            out['r'] = [K.v3(r[0] + d_grip * wr[0] + d_bolt * wr[1]), K.v3(r[1]), K.v3(r[2])]
            p, f, n = (Vector(v) for v in fr['l'])
            # distances of the left palm to the 3 parts in the AK clip
            dh = (p - l0).length
            dm = seg_dist(p, Mak @ A.mag_top, Mak @ A.mag_bot)
            db = (p - Bak @ A.handle).length
            w = np.exp(-(np.array((dh, dm, db)) / SIGMA) ** 2) + 1e-12
            w /= w.sum()
            # on the magazine: the place in the magazine frame, scaled to the SVD magazine
            q = Mak.inverted() @ p
            pm = d_mag + Mak @ (A.lug + D.to_3x3() @ (q - A.lug))
            move = d_hg * w[0] + (pm - p) * w[1] + d_bolt * w[2]
            out['l'] = [K.v3(p + move), K.v3(f), K.v3(n)]
            out['lf'], out['rf'] = fr['lf'], fr['rf']
            out['mag'] = K.rows(Tm @ Mak @ Tmi)
            out['bolt'] = K.rows(Tb @ Bak @ Tbi)
            frames.append(out)
            wmax.append(w)
        wm = np.array(wmax)
        ev = c['events']
        print(f'clip {name:13s} frames {len(frames):4d} duration {(len(frames) - 1) / K.FPS:.3f} s events {ev} '
              f'left hand on handguard/mag/handle (frames with weight > 0.5): '
              f'{(wm[:, 0] > 0.5).sum()}/{(wm[:, 1] > 0.5).sum()}/{(wm[:, 2] > 0.5).sum()}', flush=True)
        clips[name] = dict(loop=c['loop'], frames=frames, events=ev)
    # the view of the pack in the same rig frame (the SVD frames are those of the AK, moved at the grip)
    data = dict(fps=src['fps'], source=src['source'] + ' (AK-74M clips moved to the SVD by w_svd_fp.py)',
                camera=src['camera'], clips=clips)
    K.camera_report(K.unrows(src['camera']), K.unrows(clips['idle']['frames'][0]['w']))
    K.write_json(OUT, data)
    check_image(svd, data, os.path.join(PREV, 'fp_w_svd_check.png'))


def check_image(m, data, path, clip='reload'):
    """4 frames of `clip` on the SVD (weapon frame, the parts moved) with the palm centres and the hand axes."""
    import rifle_check as CR
    frames = data['clips'][clip]['frames']
    n = len(frames)
    picks = [int(round(i * (n - 1) / 4 + (n - 1) / 8)) for i in range(4)]
    rest = {o: o.matrix_world.copy() for part in ('mag', 'bolt') for o in m['parts'][part]}
    tiles = []
    for i in picks:
        fr = frames[i]
        for part in ('mag', 'bolt'):
            M = K.unrows(fr[part])
            for o in m['parts'][part]:
                o.matrix_world = M @ rest[o]
        bpy.context.view_layer.update()
        marks = [tuple(Vector(v) for v in fr[s]) for s in ('l', 'r')]
        tiles.append(CR.render_marks(marks, unit=1.0, view=Vector((0.8, -0.25, 0.3)), width=1.0,
                                     label=f'{clip} {i / K.FPS:.2f} s'))
    for o, mw in rest.items():
        o.matrix_world = mw
    CR.save_grid(tiles, path)


if __name__ == '__main__':
    main()

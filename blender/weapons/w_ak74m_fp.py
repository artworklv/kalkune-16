"""First-person clips of the AK-74M (README.md in this folder): reads the clip pack `ak_anim_martinez` (LokitoBlu,
CC BY 4.0), aligns its rifle to the model of w_ak74m.py (`ak_creation`) and writes w_ak74m_fp.json.

    Blender -b --factory-startup -P blender/weapons/w_ak74m_fp.py

It also writes blender/previews/fp_w_ak74m_check.png: 4 frames of the reload clip of the source rig, with the palm
centres (spheres), fwd (red) and the palm normal (blue) that the file has.
"""
import bpy, json, math, os, sys
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K

SRC = 'ak_anim_martinez'
# game clip <- source action, loop
CLIPS = (('idle', 'Idle', True), ('fire', 'Shot', False), ('reload', 'Reload_Fast', False),
         ('reload_empty', 'Reload_Complete', False), ('draw', 'Draw', False))
OUT = os.path.join(HERE, 'w_ak74m_fp.json')
PREV = os.path.join(K.ROOT, 'blender', 'previews')


class Pack:
    """The clip pack in the scene: armature, rifle mesh, skin meshes, bones of the parts."""

    def __init__(self):
        self.new = K.import_glb(SRC)
        self.arm = next(o for o in self.new if o.type == 'ARMATURE')
        meshes = [o for o in self.new if o.type == 'MESH' and o.vertex_groups]
        def share(o, prefix):
            names = {g.index: g.name for g in o.vertex_groups}
            dom = [names[max(v.groups, key=lambda g: g.weight).group] for v in o.data.vertices if v.groups]
            return sum(d.startswith(prefix) for d in dom) / max(1, len(o.data.vertices))
        self.gun = max(meshes, key=lambda o: share(o, 'Gun_'))
        # the gloves: the mesh with the most vertices on the hand and finger bones
        self.skins = [max(meshes, key=lambda o: sum(share(o, f'{s}_{b}') for s in 'lr'
                                                     for b in ('wrist', 'index', 'middle', 'ring', 'pinky', 'thumb')))]
        print('pack: rifle', self.gun.name, 'skin', [o.name for o in self.skins], flush=True)
        self.extra = [o for o in self.new if o.type == 'MESH' and not o.vertex_groups]     # the icosphere
        self.bone = {k: K.find_bone(self.arm, k) for k in ('Gun', 'Magazine', 'Slide')}
        # the view of the pack: the node Camera_49 on the bone cam_controller (Blender camera axes: looks along -Z)
        self.cam = next(o for o in self.new if o.name.startswith('Camera') and o.parent is self.arm)
        self.hands = K.Hands(self.arm)
        assert all(abs(a - b) < 1e-6 for a, b in zip(sum(map(list, self.arm.matrix_world), []),
                                                       sum(map(list, Matrix.Identity(4)), [])))

    def rest_points(self, group_prefixes, exclude=False):
        """Rest-pose points of the rifle mesh whose dominant group starts with one of the prefixes (armature space)."""
        self.arm.data.pose_position = 'REST'
        bpy.context.view_layer.update()
        p = K.points([self.gun])
        self.arm.data.pose_position = 'POSE'
        bpy.context.view_layer.update()
        names = {g.index: g.name for g in self.gun.vertex_groups}
        dom = [names[max(v.groups, key=lambda g: g.weight).group] if v.groups else '' for v in self.gun.data.vertices]
        sel = np.array([any(d.startswith(g) for g in group_prefixes) for d in dom])
        return p[~sel] if exclude else p[sel]

    def pose(self, name):
        return self.arm.pose.bones[self.bone[name]].matrix.copy()

    def rest(self, name):
        return self.arm.data.bones[self.bone[name]].matrix_local.copy()


def align(pack, model):
    """Similarity T (pack armature space -> weapon frame of the model, metres) from the rifle meshes: start at the
    muzzle (the pack has its muzzle on -Y), then trimmed ICP with scale."""
    src = pack.rest_points(('Magazine', 'Slide', 'Bullet', 'Shot', 'Movement'), exclude=True)
    body = [o for o in model['parts']['body']]
    dst = K.points(body)
    R0 = np.array(Matrix.Rotation(math.pi, 3, 'Z'))
    q = src @ R0.T
    s0 = (model["hi"][1] - model["lo"][1]) / np.ptp(q[:, 1])
    q *= s0
    tip, bx, bz = K.bore_from_muzzle(q)
    t0 = np.array(model['muzzle']) - np.array((bx, tip, bz))
    s, R, t, med = K.icp(src, dst, s0, R0, t0, iters=40, scale=True)
    print(f'align: scale {s:.5f} (start {s0:.5f}), median distance {med * 1000:.2f} mm, turn',
          [round(math.degrees(a), 2) for a in Matrix(R.tolist()).to_euler()], flush=True)
    return K.similarity(s, Matrix(R.tolist()), t), s


def sample(pack, T, s):
    """Frames of each clip at 30 fps (README.md): w in the rig frame scaled to metres, hands and parts in the
    weapon frame of the model."""
    arm, H = pack.arm, pack.hands
    Bg, Bm, Bs = pack.rest('Gun'), pack.rest('Magazine'), pack.rest('Slide')
    S = Matrix.Scale(s, 4)
    acts = {a.name: a for a in bpy.data.actions}
    # the palm point in the hand bone space, from idle frame 0
    K.set_action(arm, acts['Idle'])
    K.scene_frame(0.0)
    palm_local = {}
    for side in ('l', 'r'):
        head, fwd, n, mid = H.frame(side)
        d = K.palm_depth(H, side, pack.skins)
        if d is None:
            d = 0.015 / s
        hb = arm.pose.bones[H.b[side]['hand']].matrix
        palm_local[side] = hb.inverted() @ (mid + n * d)
        print(f'palm depth {side}: {d * s * 1000:.1f} mm', flush=True)
    camera = pack.cam.matrix_world.copy()
    camera.translation *= s
    out = {}
    base = {}
    for clip, act, loop in CLIPS:
        a = acts[act]
        K.set_action(arm, a)
        dur = (a.frame_range[1] - a.frame_range[0]) / (bpy.context.scene.render.fps / bpy.context.scene.render.fps_base)
        ts = K.times(dur)
        frames, magd, boltd = [], [], []
        for t in ts:
            K.scene_frame(t)
            G = pack.pose('Gun')
            Wa = G @ Bg.inverted() @ T.inverted()          # weapon frame -> armature space (scale 1/s)
            Wi = Wa.inverted()
            Wm = S @ Wa                                    # weapon frame -> rig frame in metres (rigid)
            fr = dict(w=K.rows(Wm))
            for side in ('l', 'r'):
                head, fwd, n, mid = H.frame(side)
                hb = arm.pose.bones[H.b[side]['hand']].matrix
                p = Wi @ (hb @ palm_local[side])
                R3 = Wi.to_3x3()
                fr[side] = [K.v3(p), K.v3((R3 @ fwd).normalized()), K.v3((R3 @ n).normalized())]
                fr[side + 'f'] = H.bends(side, fwd, n)
            Mm = T @ Bg @ G.inverted() @ pack.pose('Magazine') @ Bm.inverted() @ T.inverted()
            Mb = T @ Bg @ G.inverted() @ pack.pose('Slide') @ Bs.inverted() @ T.inverted()
            fr['mag'], fr['bolt'] = Mm, Mb
            frames.append(fr)
        out[clip] = dict(loop=loop, frames=frames, ts=ts, act=act)
    out['idle']['camera'] = camera
    # parts at rest = their place in the first frame of idle
    M0 = out['idle']['frames'][0]['mag'].inverted()
    B0 = out['idle']['frames'][0]['bolt'].inverted()
    for clip, c in out.items():
        magd, boltd = [], []
        for fr in c['frames']:
            Mm, Mb = fr['mag'] @ M0, fr['bolt'] @ B0
            magd.append(max((Mm @ Vector(v) - Vector(v)).length for v in ((0, 0.1, -0.1), (0, 0.17, 0), (0, 0.06, 0))))
            boltd.append(max((Mb @ Vector(v) - Vector(v)).length for v in ((0.03, 0.13, 0.02), (0, 0.3, 0.03))))
            fr['mag'], fr['bolt'] = K.rows(Mm), K.rows(Mb)
        c['magd'], c['boltd'] = magd, boltd
        # fire cycles the bolt and draw has no parts: only the reloads have sound events
        c['events'] = K.events_from(magd, boltd, c['ts']) if clip.startswith('reload') else []
        print(f"clip {clip:13s} <- {c['act']:16s} frames {len(c['frames']):4d} duration {c['ts'][-1]:.3f} s "
              f"mag max {max(magd) * 1000:.0f} mm bolt max {max(boltd) * 1000:.0f} mm events {c['events']}", flush=True)
    return out


def write(out, path, source):
    clips = {k: dict(loop=c['loop'], frames=c['frames'], events=c['events']) for k, c in out.items()}
    camera = out['idle']['camera']
    data = dict(fps=K.FPS, source=source, camera=K.rows(camera), clips=clips)
    K.camera_report(camera, K.unrows(clips['idle']['frames'][0]['w']))
    K.write_json(path, data)


def check_image(pack, T, s, out, clip='reload', path=None):
    """4 frames of `clip` of the source rig with the palm centres and the hand axes of the file (spheres, red fwd,
    blue normal), seen from the right front."""
    import rifle_check as CR
    arm = pack.arm
    acts = {a.name: a for a in bpy.data.actions}
    c = out[clip]
    K.set_action(arm, acts[c['act']])
    n = len(c['frames'])
    picks = [int(round(i * (n - 1) / 4 + (n - 1) / 8)) for i in range(4)]
    tiles = []
    for o in pack.extra:
        o.hide_render = True
    for i in picks:
        K.scene_frame(c['ts'][i])
        fr = c['frames'][i]
        Wa = K.unrows(fr['w'])                                  # weapon -> rig (metres)
        Si = Matrix.Scale(1 / s, 4)
        marks = []
        for side in ('l', 'r'):
            p, f, nn = (Vector(x) for x in fr[side])
            P = Si @ Wa @ p
            R3 = Wa.to_3x3()
            marks.append((P, R3 @ f, R3 @ nn))
        tiles.append(CR.render_marks(marks, unit=1 / s, label=f'{clip} {c["ts"][i]:.2f} s'))
    CR.save_grid(tiles, path)


def main():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    P = os.path.join(HERE, 'w_ak74m.py')
    g = {'__file__': P, '__name__': 'k16weapon_w_ak74m'}
    exec(compile(open(P).read(), P, 'exec'), g)
    model = g['load']()
    pack = Pack()
    T, s = align(pack, model)
    out = sample(pack, T, s)
    write(out, OUT, SRC)
    for o in model['all']:
        o.hide_render = True
    check_image(pack, T, s, out, path=os.path.join(PREV, 'fp_w_ak74m_check.png'))


if __name__ == '__main__':
    main()

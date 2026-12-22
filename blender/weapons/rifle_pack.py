"""First-person clips from a clip pack (README.md in this folder), for w_val_fp, w_m16_fp, w_aks74u_fp, w_mp5_fp: reads the
arms and the weapon of a Sketchfab rig, puts them on the model of w_<id>.py and writes w_<id>_fp.json. The hand frame and
the palm are those of rifle_kit.py.

The rig is read in world space at the scene time. The first frame of the idle clip (or of the clip that stands for it) is
the reference: there the weapon of the pack lies on the model (`T` = rig world -> weapon frame, a similarity)."""
import bpy, json, math, os
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

import rifle_kit as K

PREV = os.path.join(K.ROOT, 'blender', 'previews')
FINGERS = K.Hands.FINGERS
# The weapon origin in the axes of the view (right, up, back), metres: the hip place of the AK-74M pack. The packs here
# have no camera, or one with another field of view.
HIP = Vector((0.122, -0.076, -0.27))
STILL = 0.0002          # m per frame: slower frames at the ends of a clip are cut


def names(hand, fingers, left='L', right='R'):
    """Bone names of a rig for rifle_kit.Hands: `hand` and `fingers` {finger: 3 names}, {S} = the side."""
    def f(s, finger=None, k=0):
        return (hand if finger is None else fingers[finger][k]).format(S=left if s == 'l' else right)
    return f


class Node:
    """A bone of the armature or an object: its matrix in world space at the present scene time."""

    def __init__(self, arm, what):
        self.arm = arm
        self.ob = what if isinstance(what, bpy.types.Object) else None
        self.bone = None if self.ob else K.find_bone(arm, what)

    def __call__(self):
        return self.ob.matrix_world.copy() if self.ob else self.arm.matrix_world @ self.arm.pose.bones[self.bone].matrix


class Pack:
    """key: sources.json; gun, mag, bolt: names for `Node`; style: `names`; skins: name parts of the meshes of the hands; base: (action, 0 first or 1 last key)
    with a full pose of the arms; ends: name of the bone after the last phalanx, if any."""

    def __init__(self, key, gun, mag, bolt, style, skins, base, ends=None):
        self.key, self.base, self.now = key, base, None
        self.new = K.import_glb(key)
        self.arm = next(o for o in self.new if o.type == 'ARMATURE')
        self.ob = {o.name: o for o in self.new}
        node = lambda n: Node(self.arm, self.ob.get(n, n))
        self.gun, self.mag, self.bolt = node(gun), node(mag), node(bolt)
        self.hands = K.Hands(self.arm, style)
        self.ends = {s: {f: K.find_bone(self.arm, ends(s, f)) for f in FINGERS} for s in 'lr'} if ends else None
        self.skins = [self.ob[n] for n in skins]
        self.fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
        self.acts = {a.name.split('|')[-1]: a for a in bpy.data.actions}

    def show(self, skins):
        """Only the meshes that are needed stay in the scene evaluation (a skinned mesh costs time at each frame): those
        that `Node` reads, and the skin of the hands when `skins`."""
        used = {n.ob for n in (self.gun, self.mag, self.bolt)}
        for o in self.new:
            if o.type == 'MESH':
                o.hide_viewport = not (o in used or (skins and o in self.skins))
        bpy.context.view_layer.update()

    def set(self, act, t=0.0):
        """Action `act` at t seconds after its first key."""
        a = self.acts[act]
        if self.now != act:
            # an action has no curves for the bones that it does not move: they keep the pose of `base`
            b = self.acts[self.base[0]]
            K.set_action(self.arm, b)
            K.scene_frame(b.frame_range[self.base[1]] / self.fps)
            K.set_action(self.arm, a)
            self.now = act
        K.scene_frame(a.frame_range[0] / self.fps + t)

    def duration(self, act):
        a = self.acts[act].frame_range
        return (a[1] - a[0]) / self.fps

    def bends(self, s, fwd, n):
        """Hands.bends with the directions from joint to joint (the bones of these packs do not all point to the next
        joint)."""
        pb = self.arm.pose.bones
        d = self.hands.b[s]
        axis = fwd.cross(n).normalized()
        out = {}
        for f in FINGERS:
            p = [pb[d['hand']].head] + [pb[b].head for b in d[f]]
            p.append(pb[self.ends[s][f]].head if self.ends else pb[d[f][2]].tail)
            v = [(b - a).normalized() for a, b in zip(p, p[1:])]
            out[f] = [round(math.degrees(math.atan2(a.cross(b).dot(axis), a.dot(b))), 2) for a, b in zip(v, v[1:])]
        return out


# ----------------------------------------------------------------------------- frames (dicts with matrices and vectors)

def mix(a, b, k):
    """The frame between a and b."""
    if k <= 0 or k >= 1:
        return a if k <= 0 else b
    out = {}
    for key in a:
        if isinstance(a[key], Matrix):
            out[key] = a[key].lerp(b[key], k)
        elif isinstance(a[key], dict):
            out[key] = {f: [x + (y - x) * k for x, y in zip(a[key][f], b[key][f])] for f in a[key]}
        else:
            p, f, n = (x.lerp(y, k) for x, y in zip(a[key], b[key]))
            f = f.normalized()
            out[key] = [p, f, (n - f * n.dot(f)).normalized()]
    return out


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def speed(a, b):
    """The largest move (m) of a hand, the weapon or a part between two frames."""
    pts = [((a['w'] @ a[s][0]) - (b['w'] @ b[s][0])).length for s in 'lr']
    for key, vs in (('w', ((0, 0, 0), (0, 0.4, 0))), ('mag', ((0, 0.1, 0), (0, 0.1, -0.15))), ('bolt', ((0, 0.1, 0),))):
        pts += [(a[key] @ Vector(v) - b[key] @ Vector(v)).length for v in vs]
    # a finger joint: 1 degree moves the finger tip by about 1 mm
    pts += [abs(x - y) * 0.001 for h in ('lf', 'rf') for f in FINGERS for x, y in zip(a[h][f], b[h][f])]
    return max(pts)


def trim(fr):
    """Cuts the still frames at both ends (one stays)."""
    v = [speed(a, b) for a, b in zip(fr, fr[1:])]
    i, j = 0, len(v)
    while i < j - 1 and v[i] < STILL:
        i += 1
    while j > i + 1 and v[j - 1] < STILL:
        j -= 1
    return fr[i:j + 1]


def join(a, b, i, j, n):
    """Clip a up to its frame i, then clip b from its frame j: n frames of blend before the join."""
    return a[:i - n + 1] + [mix(a[i - n + k], b[j - n + k], smooth(k / n)) for k in range(1, n)] + b[j:]


def rest(fr, ref, start=True, end=True, n=6):
    """The clip starts and ends in the frame `ref`: the first and the last n frames take over the difference."""
    N = len(fr)
    out = []
    for i, f in enumerate(fr):
        k = max(1 - i / n if start else 0, 1 - (N - 1 - i) / n if end else 0)
        out.append(mix(f, ref, smooth(k)))
    return out


def loop(fr, longest=6.0, shortest=2.5):
    """The best loop from frame 0: up to the frame that is most like frame 0, the last 0.5 s blended into frame 0."""
    lo, hi = int(shortest * K.FPS), min(len(fr) - 1, int(longest * K.FPS))
    k = min(range(lo, hi + 1), key=lambda i: speed(fr[i], fr[0]))
    print(f'loop: {k / K.FPS:.2f} s, step {speed(fr[k], fr[0]) * 1000:.2f} mm', flush=True)
    return rest(fr[:k + 1], fr[0], start=False, n=15)


def breath(ref, seconds=2.0, amp=0.0015):
    """An idle loop for a pack without one: the weapon with both hands goes up and down by `amp` m."""
    n = int(seconds * K.FPS)
    out = []
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        f = dict(ref)
        f['w'] = Matrix.Translation((amp * 0.3 * math.sin(a), 0, amp * math.sin(a))) @ ref['w'] @ \
            Matrix.Rotation(math.radians(0.12) * (1 - math.cos(a)), 4, 'X')
        out.append(f)
    return out


# ----------------------------------------------------------------------------- the rig on the model

def group_points(pack, parts):
    """World points of [(mesh name, group prefixes or None)] of the pack at the present time."""
    import rifle_model as M
    out = []
    for name, groups in parts:
        p = K.points([pack.ob[name]])
        out.append(p if groups is None else p[M.by_group(pack.ob[name], groups)])
    return np.concatenate(out)


def start(src_mag, dst_mag, look):
    """The first guess for `fit` from the magazines: `look` (rig world) onto +Y, the size and the centre."""
    R = Matrix.Rotation(math.atan2(look[0], look[1]), 3, 'Z')
    mid = lambda p: (p.min(0) + p.max(0)) / 2
    size = lambda p: np.linalg.norm(p - mid(p), axis=1).max()
    s = float(size(dst_mag) / size(src_mag))
    return K.similarity(s, R, Vector(mid(dst_mag)) - s * (R @ Vector(mid(src_mag))))


def fit(src, model_objs, T0, box, rounds=4):
    """Aligns the points `src` (rig world) of the weapon of the pack to the surface of the model, both inside `box`
    (lo, hi; weapon frame): ICP with scale from the start T0. Returns T (4 x 4 similarity) and its scale."""
    lo, hi = np.array(box[0]), np.array(box[1])
    inside = lambda p: ((p > lo) & (p < hi)).all(1)
    dst = K.points(model_objs)
    dst = dst[inside(dst)]
    s = T0.to_scale().x
    R = np.array(T0.to_3x3()) / s
    t = np.array(T0.translation)
    for _ in range(rounds):
        X = s * src @ R.T + t
        s, R, t, med = K.icp(src[inside(X)], dst, s, R, t, iters=15, trim=0.8)
    print(f'fit: scale {s:.5f} (start {T0.to_scale().x:.5f}), median distance {med * 1000:.2f} mm, moved '
          f'{K.v3((Vector(t) - T0.translation) * 1000, 1)} mm (start turned)', flush=True)
    return K.similarity(s, Matrix(R.tolist()), t), s


def sample(pack, act, T, ref_act):
    """The frames of the action at 30 fps. The parts are at rest in the first frame of `ref_act`."""
    s = T.to_scale().x
    Ti = T.inverted()
    H, arm = pack.hands, pack.arm
    pack.set(ref_act)
    pack.ref_gun = pack.gun()
    G0i = pack.ref_gun.inverted()
    if not hasattr(pack, 'palm'):
        # the palm point in the space of the hand bone, from the reference frame
        pack.palm = {}
        for side in 'lr':
            _, fwd, n, mid = H.frame(side)
            Aw = arm.matrix_world
            u = Aw.to_scale().x
            hit = palm_hit(pack, Aw @ mid, (Aw.to_3x3() @ n).normalized())
            d = hit if hit is not None and 0.005 < hit * s < 0.03 else 0.015 / s
            print(f'palm depth {side}: {d * s * 1000:.1f} mm' + ('' if d == hit else f' (default; ray {hit})'), flush=True)
            hb = arm.pose.bones[H.b[side]['hand']].matrix
            pack.palm[side] = hb.inverted() @ (mid + n * (d / u))
        pack.show(skins=False)
    M0i, B0i = pack.mag().inverted(), pack.bolt().inverted()
    S = Matrix.Scale(s, 4)
    out = []
    for t in K.times(pack.duration(act)):
        pack.set(act, t)
        D = pack.gun() @ G0i                    # the move of the weapon from the reference frame, world
        Wa = D @ Ti                             # weapon frame -> world
        Wi = Wa.inverted()
        Aw = arm.matrix_world
        f = dict(w=S @ Wa)
        for side in 'lr':
            _, fwd, n, _ = H.frame(side)
            p = Wi @ Aw @ arm.pose.bones[H.b[side]['hand']].matrix @ pack.palm[side]
            R3 = (Wi @ Aw).to_3x3()
            fw = (R3 @ fwd).normalized()
            nn = R3 @ n
            f[side] = [p, fw, (nn - fw * nn.dot(fw)).normalized()]
            f[side + 'f'] = pack.bends(side, fwd, n)
        # (weapon frame) <- (world, reference frame) <- D^-1 <- the move of the part
        f['mag'] = T @ D.inverted() @ pack.mag() @ M0i @ Ti
        f['bolt'] = T @ D.inverted() @ pack.bolt() @ B0i @ Ti
        out.append(f)
    return out


def palm_hit(pack, p, n):
    """Distance from p along n to the skin (world)."""
    dg = bpy.context.evaluated_depsgraph_get()
    best = None
    for o in pack.skins:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        mw = o.matrix_world
        tree = BVHTree.FromPolygons([mw @ v.co for v in me.vertices], [tuple(q.vertices) for q in me.polygons])
        ev.to_mesh_clear()
        hit = tree.ray_cast(p, n)
        if hit[0] is not None and (best is None or hit[3] < best):
            best = hit[3]
    return best


def cycle(fr, travel, frames=3):
    """The bolt of one shot: back by `travel` m in the first frame step, forward again up to frame `frames`."""
    out = []
    for i, f in enumerate(fr):
        k = min(1.0, i) * max(0.0, 1 - max(0, i - 1) / (frames - 1))
        out.append(dict(f, bolt=Matrix.Translation((0, -travel * k, 0))))
    return out


def reach(tree, p, n):
    """The distance from p along n to the surface (negative: p is under the surface), or None. n: the palm normal."""
    hit = tree.ray_cast(p - n * 0.04, n, 0.13)
    return None if hit[0] is None else hit[3] - 0.04


def ak_hand(model):
    """The right hand on the pistol grip of `model`: [palm, fwd, normal] and the bends of the resting hand of the AK-74M
    clips, moved as in rifle_move.py. It fits the hands of the characters; those of the packs have other sizes."""
    import rifle_move as RM
    ak = RM.run_root('w_ak74m')
    A, S = RM.Anchors(ak), RM.Anchors(model)
    for o in ak['all']:
        bpy.data.objects.remove(o, do_unlink=True)
    f = json.load(open(os.path.join(K.HERE, 'w_ak74m_fp.json')))['clips']['idle']['frames'][0]
    p, fwd, n = (Vector(v) for v in f['r'])
    p.y += S.grip.y - A.grip.y
    p.z = S.trig_z + (p.z - A.trig_z) * (S.grip_bottom - S.trig_z) / (A.grip_bottom - A.trig_z)
    return [p, fwd, (n - fwd * n.dot(fwd)).normalized()], f['rf']


def contact(model, clips, gap=0.004, near=6):
    """Puts the left palm `gap` m before the surface that it holds, along the palm normal: the hands of a pack have
    another size, its weapon another handguard or magazine. The palm holds the weapon where it stays within 8 mm of its
    place in the idle clip, and the magazine where it does not move against it for 4 frames or more. `near` frames
    before and after that the shift fades.
    The right hand holds the grip as in the clips of the AK-74M (`ak_hand`)."""
    body, mag = K.bvh(model['parts']['body']), K.bvh(model['parts']['mag'])

    def to_surface(tree, p, n, space):
        """The shift of the palm p (normal n) to `space` m before the surface; the palm can look past a narrow part: then
        to its nearest point."""
        d = reach(tree, p, n)
        if d is not None:
            return n * (d - space)
        c = tree.find_nearest(p)[0] - p
        return c * max(0.0, 1 - space / max(c.length, 1e-6))
    p0, _, n0 = clips['idle'][0]['l']
    base = to_surface(body, p0, n0, gap)
    r0, rf0 = clips['idle'][0]['r'], clips['idle'][0]['rf']
    grip, bend = ak_hand(model)
    print(f'left palm to the surface: {K.v3(base * 1000, 1)} mm; right hand of the pack '
          f'{[K.v3(v, 3) for v in r0]}, of the AK-74M {[K.v3(v, 3) for v in grip]}', flush=True)
    done = {}                                           # clips share frames: every frame moves once
    for name, fr in clips.items():
        q = [f['mag'].inverted() @ f['l'][0] for f in fr]
        runs = []                                       # (first, last, shift, held by the magazine)
        i = 0
        while i < len(fr):
            j = i
            while j < len(fr) and (fr[j]['l'][0] - p0).length < 0.008:
                j += 1
            if j > i:
                runs.append((i, j - 1, base, False))
                i = j
                continue
            j = i
            while j + 1 < len(fr) and (q[j + 1] - q[j]).length < 0.0015 and mag.find_nearest(q[j + 1])[3] < 0.06:
                j += 1
            if j - i >= 4:
                m = (i + j) // 2
                o = to_surface(mag, q[m], fr[m]['mag'].inverted().to_3x3() @ fr[m]['l'][2], gap)
                print(f'  {name} {i / K.FPS:.2f}..{j / K.FPS:.2f} s on the magazine: shift {o.length * 1000:.1f} mm', flush=True)
                runs.append((i, j, o, True))
            i = j + 1
        out = []
        for i, f in enumerate(fr):
            if id(f) not in done:
                total, off = 0.0, Vector()
                for a, b, o, held in runs:
                    w = smooth(1 - max(0, a - i, i - b) / near)
                    total += w
                    off += (f['mag'].to_3x3() @ o if held else o) * w
                # the right hand on the grip; it leaves it for the charging handle
                k = smooth(1 - ((f['r'][0] - r0[0]).length - 0.02) / 0.05)
                fwd = f['r'][1].lerp(grip[1], k).normalized()
                n = f['r'][2].lerp(grip[2], k)
                done[id(f)] = dict(f, l=[f['l'][0] + off / max(1.0, total), *f['l'][1:]],
                                   r=[f['r'][0] + (grip[0] - r0[0]) * k, fwd, (n - fwd * n.dot(fwd)).normalized()],
                                   rf={g: [x + (a - b) * k for x, a, b in zip(f['rf'][g], bend[g], rf0[g])]
                                       for g in FINGERS})
            out.append(done[id(f)])
        clips[name] = out


def level(clips, look):
    """Turns the rig about Z: `look` (world direction in which the arms point the weapon) becomes -Y, as in the other
    packs. The camera: level, along -Y, with the weapon origin of the first idle frame at HIP."""
    R = Matrix.Rotation(math.pi + math.atan2(look[0], look[1]), 4, 'Z')
    seen = set()                    # clips share frames
    for f in (f for fr in clips.values() for f in fr):
        if id(f) not in seen:
            seen.add(id(f))
            f['w'] = R @ f['w']
    C = Matrix(((-1, 0, 0), (0, 0, 1), (0, 1, 0))).to_4x4()      # camera axes: right -X, up +Z, back +Y
    C.translation = clips['idle'][0]['w'].translation - C.to_3x3() @ HIP
    return C


def gaps(model, clips):
    """Prints how far the left palm is from the surface it holds: the magazine while that is out, else the weapon."""
    trees = {k: K.bvh(v) for k, v in model['parts'].items() if v and k in ('body', 'mag', 'bolt')}
    for name in ('idle', 'reload', 'reload_empty'):
        line = []
        fr = clips[name]
        for i in range(0, len(fr), max(1, len(fr) // 16)):
            f = fr[i]
            d = {}
            for part, tree in trees.items():
                M = f.get(part, Matrix())
                d[part] = tree.find_nearest(M.inverted() @ f['l'][0])[3] * 1000
            k = min(d, key=d.get)
            line.append(f'{i / K.FPS:.1f}:{k}{d[k]:.0f}')
        print(f'left palm to surface, {name}:', ' '.join(line), flush=True)


def write(root, clips, camera, source, model):
    """Events, report and the file. `clips` {name: frames}, the first frame of idle has all parts at rest."""
    data = {}
    for name, fr in clips.items():
        magd = [max((f['mag'] @ Vector(v) - Vector(v)).length for v in ((0, 0.1, -0.1), (0, 0.17, 0), (0, 0.06, 0)))
                for f in fr]
        boltd = [(f['bolt'] @ Vector((0.03, 0.13, 0.02)) - Vector((0.03, 0.13, 0.02))).length for f in fr]
        ts = [i / K.FPS for i in range(len(fr))]
        ev = K.events_from(magd, boltd, ts) if name.startswith('reload') else []
        if boltd[8] > 0.03 and ev:              # the bolt stands open after the last shot: the event is its release
            shut = max(i for i, d in enumerate(boltd) if d > 0.03)
            ev = sorted([e for e in ev if e[1] != 'bolt'] + [[round(ts[shut], 3), 'bolt']])
        print(f'clip {name:13s} frames {len(fr):4d} duration {ts[-1]:.3f} s mag max {max(magd) * 1000:.0f} mm bolt max '
              f'{max(boltd) * 1000:.0f} mm, fastest step {max(speed(a, b) for a, b in zip(fr, fr[1:])) * 1000:.0f} mm, '
              f'ends off idle {speed(fr[0], clips["idle"][0]) * 1000:.1f} / {speed(fr[-1], clips["idle"][0]) * 1000:.1f} mm, '
              f'events {ev}', flush=True)
        frames = []
        for f in fr:
            g = dict(w=K.rows(f['w']))
            for s in 'lr':
                g[s] = [K.v3(v) for v in f[s]]
                g[s + 'f'] = {k: [round(a, 2) for a in v] for k, v in f[s + 'f'].items()}
            g['mag'], g['bolt'] = K.rows(f['mag']), K.rows(f['bolt'])
            frames.append(g)
        data[name] = dict(loop=name == 'idle', frames=frames, events=ev)
    gaps(model, clips)
    d = dict(fps=K.FPS, source=source, camera=K.rows(camera), clips=data)
    K.camera_report(camera, clips['idle'][0]['w'])
    K.write_json(os.path.join(K.HERE, f'{root}_fp.json'), d)
    return d


def load_model(root, **kw):
    P = os.path.join(K.HERE, f'{root}.py')
    g = {'__file__': P, '__name__': f'k16weapon_{root}'}
    exec(compile(open(P).read(), P, 'exec'), g)
    return dict(g['load'](**kw), root=root)


def clear():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)


# ----------------------------------------------------------------------------- check picture

def check(pack, model, T, clips, act, act_empty):
    """blender/previews/fp_<root>_check.png: 6 moments of each reload (2 rows each), from the right and from the left: the
    skin of the pack at the hands of the file (the wrist and the palm of the source follow the frame), on the model."""
    import rifle_check as CR
    keep = {o for v in model['parts'].values() for o in v}
    for o in bpy.context.scene.objects:
        if o.type == 'MESH':
            o.hide_render = o not in keep
    pack.times = {}
    at_rest = {o: o.matrix_world.copy() for o in keep}
    tiles = []
    for clip, a in (('reload', act), ('reload_empty', act_empty)):
        fr = clips[clip]
        for i in [round((k + 0.5) * (len(fr) - 1) / 6) for k in range(6)]:
            f = fr[i]
            # the source frame with the same weapon pose and left hand (the clip can be cut or joined)
            hands = skin(pack, T, a, f)
            for part in ('mag', 'bolt'):
                for o in model['parts'][part]:
                    o.matrix_world = f[part] @ at_rest[o]
            bpy.context.view_layer.update()
            marks = [tuple(f[s]) for s in 'lr']
            for view in (Vector((0.8, -0.25, 0.3)), Vector((-0.8, 0.1, 0.3))):
                tiles.append(CR.render_marks(marks, view=view, width=0.62, label=f'{clip} {i / K.FPS:.2f} s')[::2, ::2])
            for h in hands:
                bpy.data.objects.remove(h, do_unlink=True)
    for o, mw in at_rest.items():
        o.matrix_world = mw
    rows = [np.concatenate(tiles[i:i + 4], 1) for i in range(0, len(tiles), 4)]
    path = os.path.join(PREV, f'fp_{model["root"]}_check.png')
    K.write_png(path, np.clip(np.concatenate(rows, 0), 0, 1))
    print('wrote', path, flush=True)


def skin(pack, T, act, f):
    """The meshes of the hands of the pack at the moment of `act` whose left hand is nearest to that of the frame `f`."""
    if act not in pack.times:
        pack.show(skins=False)
        pack.times[act] = []
        for t in K.times(pack.duration(act)):
            pack.set(act, t)
            X = T @ (pack.gun() @ pack.ref_gun.inverted()).inverted()
            b = pack.hands.b['l']['hand']
            pack.times[act].append((t, X @ pack.arm.matrix_world @ pack.arm.pose.bones[b].matrix @ pack.palm['l'], X))
        pack.show(skins=True)
    t, _, X = min(pack.times[act], key=lambda q: (q[1] - f['l'][0]).length)
    pack.set(act, t)
    dg = bpy.context.evaluated_depsgraph_get()
    out = []
    for o in pack.skins:
        h = bpy.data.objects.new('hand', bpy.data.meshes.new_from_object(o.evaluated_get(dg), depsgraph=dg))
        bpy.context.scene.collection.objects.link(h)
        h.matrix_world = X @ o.matrix_world
        out.append(h)
    return out

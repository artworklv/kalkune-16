"""First-person clips of the Makarov PM (README.md, `<root>_fp.json`). Writes blender/weapons/w_pm_fp.json and the
check image blender/previews/fp_w_pm_check.png.

    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P blender/weapons/w_pm_fp.py

Sources (sources.json):
- pm_anim_ccransh: "Makarov PM FPS animations" by Cransh (CC BY 4.0). Arms and a PM on one armature (FBX in glTF,
  about 3.2 source units for 1 m), 24 fps. The clips idle, fire, reload and reload_empty come from MK_Idle, MK_Shot,
  MK_ReloadFast and MK_ReloadFull (MK_walk is not used). The bones Body, Slide and Mag move the pistol, the slide and
  the magazine. The skin of the arms does not fit the bones (broken bind matrices): only the bones are used.
- pistol_anim_martinez: "Pistol Animations (BLENDER)" by LokitoBlu (CC BY 4.0), another pistol. The clip draw comes
  from its clip Draw (see `draw_clip`).

The weapon frame of a source follows its weapon bone. At the reference frame it is: forward = the long axis of the
slide, right = the thin axis of the pistol, origin on the bore axis at MUZZLE_Y (w_pm.py) behind the front of the
slide. For the PM source the length of the pistol is 161 mm: the bore axis and the muzzle of the source and of the game
model (w_pm.py) are one line and one point.
"""
import bpy, json, math, os
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(HERE, 'w_pm_fp.json')
CHECK = os.path.join(ROOT, 'blender', 'previews', 'fp_w_pm_check.png')
_W = {'__file__': os.path.join(HERE, 'w_pm.py'), '__name__': 'w_pm_consts'}
exec(open(_W['__file__']).read(), _W)
MUZZLE_Y, REAL_LENGTH = _W['MUZZLE_Y'], _W['REAL_LENGTH']

FPS = 30
SRC_FPS = 24                 # both sources (the glTF importer gives the scene 24 fps)
PALM_DEPTH = 0.015           # m, README: no usable mesh of the source arms
NOSE_TO_BORE = 0.0016        # m: the bore axis is above the centre of the slide nose (measured on the game model)
CLIPS = (('idle', 'MK_Idle', True), ('fire', 'MK_Shot', False), ('reload', 'MK_ReloadFast', False),
         ('reload_empty', 'MK_ReloadFull', False))
FINGERS = ('index', 'middle', 'ring', 'pinky', 'thumb')

# Bone names (prefixes before the '_<number>' of the importer). {S}: R or L; {s}: r or l.
# A finger chain: the bone before the first phalanx (None: the hand direction fwd), then the 3 phalanges.
SOURCES = dict(
    pm=dict(key='pm_anim_ccransh', action='Rig|{}', gun=('Object_9',), body='Body', slide='Slide', mag='Mag',
            hand='Hand_{S}',
            chains=dict(index=('Bone_{S}.004', 'Bone_{S}.005', 'Bone_{S}.006', 'Bone_{S}.007'),
                        middle=('Bone_{S}.008', 'Bone_{S}.009', 'Bone_{S}.010', 'Bone_{S}.011'),
                        ring=('Bone_{S}.012', 'Bone_{S}.013', 'Bone_{S}.014', 'Bone_{S}.015'),
                        pinky=('Bone_{S}.016', 'Bone_{S}.017', 'Bone_{S}.018', 'Bone_{S}.019'),
                        thumb=(None, 'Bone_{S}.020', 'Bone_{S}.021', 'Bone_{S}.022'))),
    draw=dict(key='pistol_anim_martinez', action='{}', gun=('Object_70', 'Object_71'), body='Weapon', slide='Slide',
              mag='Mag', hand='{s}_wrist',
              chains={f: (None, f'{{s}}_{f}_low', f'{{s}}_{f}_mid', f'{{s}}_{f}_tip') for f in FINGERS}),
)


def unit(v):
    return [round(c, 5) for c in Vector(v).normalized()]


def r5(v):
    return [round(c, 5) for c in v]


def flat(M):
    return [round(M[i][j], 6) for i in range(4) for j in range(4)]


def rows(a):
    return Matrix((a[0:4], a[4:8], a[8:12], a[12:16]))


def frame3(a, b):
    """Rotation matrix whose columns are a, b' (b orthogonalised to a), a x b'."""
    a = Vector(a).normalized()
    b = Vector(b)
    b = (b - a * b.dot(a)).normalized()
    return Matrix((a, b, a.cross(b))).transposed()


def signed(p, c, ax):
    """Bend of direction c from its parent direction p about the hinge axis ax (p turns toward the palm for a positive
    angle), degrees."""
    p, c = p.normalized(), c.normalized()
    return math.degrees(math.atan2(p.cross(c).dot(ax), p.dot(c)))


def rigid(M):
    return Matrix.LocRotScale(M.translation, M.to_quaternion(), None)


class Rig:
    """A source scene: armature, pistol mesh, bone lookup, weapon frame and hands."""

    def __init__(self, spec):
        self.spec = spec
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=os.path.join(ROOT, 'data', 'sketchfab', spec['key'], 'model.glb'))
        self.sc = bpy.context.scene
        self.arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
        self.guns = [bpy.data.objects[n] for n in spec['gun']]
        names = [b.name for b in self.arm.data.bones]
        self.bone = lambda pre: next(n for n in names if n.startswith(pre + '_'))
        self.B = {k: self.bone(spec[k]) for k in ('body', 'slide', 'mag')}

    def name(self, pattern, side):
        return self.bone(pattern.format(S=side.upper(), s=side))

    def act(self, name):
        a = bpy.data.actions[self.spec['action'].format(name)]
        self.arm.animation_data.action = a
        self.arm.animation_data.action_slot = a.slots[0]
        return (a.frame_range[1] - a.frame_range[0]) / SRC_FPS

    def at(self, t):
        f = t * SRC_FPS
        self.sc.frame_set(int(f), subframe=f - int(f))

    def M(self, bone):
        return self.arm.matrix_world @ self.arm.pose.bones[bone].matrix

    def head(self, bone):
        return self.arm.matrix_world @ self.arm.pose.bones[bone].head

    def ydir(self, bone):
        return (self.M(bone).to_3x3() @ Vector((0, 1, 0))).normalized()

    def gun_verts(self, bone):
        dg = bpy.context.evaluated_depsgraph_get()
        out = []
        for g in self.guns:
            ev = g.evaluated_get(dg)
            me = ev.to_mesh()
            vg = g.vertex_groups.get(bone)
            if vg is not None:
                out += [g.matrix_world @ me.vertices[v.index].co for v in g.data.vertices
                        if v.groups and max(v.groups, key=lambda q: q.weight).group == vg.index]
            ev.to_mesh_clear()
        return np.array(out)

    def weapon_frame(self):
        """World matrix (rigid, source units) of the weapon frame at the current frame, the scale m / unit (from the
        real length) and the slide length in m."""
        slide = self.gun_verts(self.B['slide'])
        both = np.concatenate([slide, self.gun_verts(self.B['body'])])
        _, _, vt = np.linalg.svd(slide - slide.mean(0), full_matrices=False)
        fwd = Vector(vt[0])
        _, _, vt = np.linalg.svd(both - both.mean(0), full_matrices=False)
        right = Vector(vt[2])
        if fwd.dot(Vector((0, -1, 0))) < 0:          # the muzzle points to -Y at the reference frame
            fwd = -fwd
        if right.dot(Vector((-1, 0, 0))) < 0:        # the right of the shooter is -X
            right = -right
        right = (right - fwd * right.dot(fwd)).normalized()
        up = right.cross(fwd)
        F = np.array(fwd)
        along = both @ F
        s = REAL_LENGTH / (along.max() - along.min())
        sa = slide @ F
        nose = slide[sa > sa.max() - 0.003 / s]
        R, U = np.array(right), np.array(up)
        cx = (nose @ R).min() + (nose @ R).max()
        cz = (nose @ U).min() + (nose @ U).max()
        front = Vector(right * (cx / 2) + up * (cz / 2) + fwd * sa.max()) + up * (NOSE_TO_BORE / s)
        W = Matrix((right, fwd, up)).transposed().to_4x4()
        W.translation = front - fwd * (MUZZLE_Y / s)
        return W, s, (sa.max() - sa.min()) * s

    def chain(self, f, side):
        return [None if p is None else self.name(p, side) for p in self.spec['chains'][f]]

    def hand(self, side):
        """World hand data at the current frame (README: the hand frame of build_chars.py): hand bone, wrist, middle
        knuckle, fwd, palm normal."""
        hand = self.name(self.spec['hand'], side)
        head = self.head(hand)
        mid = self.head(self.chain('middle', side)[1])
        fwd = (mid - head).normalized()
        across = self.head(self.chain('index', side)[1]) - self.head(self.chain('pinky', side)[1])
        n = fwd.cross(across).normalized()
        dev = Vector()
        for f in ('index', 'middle', 'ring', 'pinky'):
            _, p1, p2, p3 = self.chain(f, side)
            h1 = self.head(p1)
            d1 = (self.head(p2) - h1).normalized()
            tip = self.head(p3) + self.ydir(p3) * (self.head(p3) - self.head(p2)).length - h1
            dev += tip - d1 * tip.dot(d1)
        if dev.dot(n) < 0:
            n = -n
        return hand, head, mid, fwd, n

    def fingers(self, side, fwd, n):
        """{finger: [bend of phalanx 1, 2, 3]} in degrees toward the palm."""
        hinge = fwd.cross(n).normalized()       # the knuckle hinge of the 4 fingers: fwd turns toward the palm
        out = {}
        for f in FINGERS:
            c = self.chain(f, side)
            heads = [self.head(k) for k in c[1:]]
            dirs = [heads[1] - heads[0], heads[2] - heads[1], self.ydir(c[3])]
            parent = fwd if c[0] is None else heads[0] - self.head(c[0])
            a = []
            for d in dirs:
                # the thumb hinges about its own axis: across its bone and the palm normal
                ax = parent.cross(n).normalized() if f == 'thumb' else hinge
                a.append(round(signed(parent, d, ax), 2))
                parent = d
            out[f] = a
        return out

    def palms(self, s):
        """The palm centres in the hand bones at the current frame: PALM_DEPTH from the axis along the normal."""
        out = {}
        for side in 'rl':
            hand, head, mid, fwd, n = self.hand(side)
            out[side] = self.M(hand).inverted() @ (head + (mid - head) * 0.5 + n * (PALM_DEPTH / s))
        return out

    def sample(self, Wt, s, palm):
        """One frame at the current time: {w, l, r, lf, rf} (weapon frame Wt, scale s) and the world markers."""
        Wi = Wt.inverted()
        R3i = Wi.to_3x3()
        w = Wt.copy()
        w.translation = Wt.translation * s
        fr = dict(w=flat(w))
        marks = {}
        for side in 'rl':
            hand, head, mid, fwd, nrm = self.hand(side)
            p = self.M(hand) @ palm[side]
            marks[side] = (p, fwd, nrm)
            fr[side] = [r5(Wi @ p * s), unit(R3i @ fwd), unit(R3i @ nrm)]
            fr[side + 'f'] = self.fingers(side, fwd, nrm)
        return fr, marks


def times(dur, loop):
    n = int(round(dur * FPS)) + (0 if loop else 1)
    return [min(k / FPS, dur) for k in range(n)]


def extract():
    rig = Rig(SOURCES['pm'])
    rig.act('MK_Idle')
    rig.at(0.0)
    W0, s, slide_len = rig.weapon_frame()
    K = rig.M(rig.B['body']).inverted() @ W0                   # weapon frame in the Body bone
    rest = {k: rig.M(rig.B[k]) for k in ('mag', 'slide')}      # the parts at rest (idle frame 0)
    palm = rig.palms(s)
    _, head, mid, _, _ = rig.hand('r')
    hand_len = (mid - head).length * s
    camera = source_camera(rig, s, W0)
    print(f'PM source: {1 / s:.3f} units per m, slide length {slide_len * 1000:.1f} mm, '
          f'wrist to middle knuckle {hand_len * 1000:.1f} mm')

    clips, world = {}, {}
    for name, src, loop in CLIPS:
        dur = rig.act(src)
        frames, wpos = [], []
        for t in times(dur, loop):
            rig.at(t)
            Wt = rigid(rig.M(rig.B['body']) @ K)
            fr, marks = rig.sample(Wt, s, palm)
            Wi = Wt.inverted()
            for part, key in (('mag', 'mag'), ('slide', 'bolt')):
                T = Wi @ rig.M(rig.B[part]) @ rest[part].inverted() @ W0
                T = Matrix.LocRotScale(T.translation * s, T.to_quaternion(), None)
                fr[key] = flat(T)
            frames.append(fr)
            wpos.append((Wt, marks))
        clips[name] = dict(loop=loop, frames=frames, events=[])
        world[name] = wpos
    return rig, s, clips, world, hand_len, camera


def source_camera(rig, s, W0):
    """The eye of the source rig at idle frame 0 in the frame of "w" (Blender axes, metres), Blender camera axes:
    looks along local -Z, local +Y up, local +X right. The source has an FBX camera node `Camera` on the bone Head_Cam
    (an empty after the glTF import). An FBX camera looks along its local +X; its local +Z is up in this file."""
    C = rig.sc.objects['Camera'].matrix_world
    R3 = C.to_3x3().normalized()
    look, up = R3 @ Vector((1, 0, 0)), R3 @ Vector((0, 0, 1))
    z = -look.normalized()
    y = (up - z * up.dot(z)).normalized()
    cam = Matrix((y.cross(z), y, z)).transposed().to_4x4()
    cam.translation = C.translation * s
    w = W0.copy()
    w.translation = W0.translation * s
    rel = cam.inverted() @ w
    print(f'camera: eye {r5(cam.translation)} m; weapon origin in camera space {r5(rel.translation)} m, '
          f'weapon forward in camera space {unit(rel.to_3x3() @ Vector((0, 1, 0)))}')
    return flat(cam)


def draw_clip(idle0, hand_len):
    """The clip draw from the clip Draw of pistol_anim_martinez (another pistol, another hand).

    Scale: the length wrist - middle knuckle of the PM source. Reference: the last frame of Draw, which becomes frame 0
    of our idle: w = w(idle 0) . (W_ref^-1 . W_t); the hands keep the motion of the source relative to its reference
    with a fixed correction to our idle hands (position offset and rotation, in the weapon frame); the finger bends
    blend from the source to our idle bends over the clip. The magazine and the slide do not move."""
    rig = Rig(SOURCES['draw'])
    dur = rig.act('Draw')
    rig.at(dur)
    Wref, _, _ = rig.weapon_frame()
    K = rig.M(rig.B['body']).inverted() @ Wref
    _, head, mid, _, _ = rig.hand('r')
    s = hand_len / (mid - head).length
    palm = rig.palms(s)
    ref, _ = rig.sample(Wref, s, palm)
    corr = {}
    for side in 'rl':
        (p0, f0, n0), (p1, f1, n1) = idle0[side], ref[side]
        corr[side] = (Vector(p0) - Vector(p1), frame3(f0, n0) @ frame3(f1, n1).inverted())
    w0 = rows(idle0['w'])
    Wri = Wref.inverted()
    ident = flat(Matrix.Identity(4))
    frames = []
    for t in times(dur, False):
        rig.at(t)
        Wt = rigid(rig.M(rig.B['body']) @ K)
        fr, _ = rig.sample(Wt, s, palm)
        D = Wri @ Wt
        D.translation *= s
        out = dict(w=flat(w0 @ D), mag=ident, bolt=ident)
        k = t / dur
        k = k * k * (3 - 2 * k)
        for side in 'rl':
            p, f, n = (Vector(v) for v in fr[side])
            off, R = corr[side]
            out[side] = [r5(p + off), unit(R @ f), unit(R @ n)]
            out[side + 'f'] = {g: [round(a + (b - c) * k, 2) for a, b, c in
                                   zip(fr[side + 'f'][g], idle0[side + 'f'][g], ref[side + 'f'][g])] for g in FINGERS}
        frames.append(out)
    print(f'draw source: {1 / s:.3f} units per m, {dur:.3f} s')
    return dict(loop=False, frames=frames, events=[])


def disp(fr, key):
    m = fr[key]
    return Vector((m[3], m[7], m[11])).length


def events(clips):
    """Times of mag_out, mag_in and bolt from the part motion."""
    print(f'fire: bolt {["%.3f" % disp(f, "bolt") for f in clips["fire"]["frames"]]}')
    for name in ('reload', 'reload_empty'):
        fr = clips[name]['frames']
        dm = [disp(f, 'mag') for f in fr]
        db = [disp(f, 'bolt') for f in fr]
        ev = []
        out = next(i for i, d in enumerate(dm) if d > 0.004)
        ev.append([round(out / FPS, 3), 'mag_out'])
        last = max(i for i, d in enumerate(dm) if d > 0.002)
        ev.append([round((last + 1) / FPS, 3), 'mag_in'])
        if name == 'reload_empty':
            # the left hand pulls the slide back after the new magazine is in; the event is its release (forward)
            back = [i for i, d in enumerate(db) if d > 0.01 and i > last]
            i = back[-1] + 1
            while i < len(db) and db[i] > 0.002:
                i += 1
            ev.append([round(i / FPS, 3), 'bolt'])
        clips[name]['events'] = ev
        print(f'{name}: mag {["%.3f" % d for d in dm[::3]]}')
        print(f'{name}: bolt {["%.3f" % d for d in db[::3]]}')


def check_image(rig, s, world, clip='reload', path=CHECK, hook=None):
    """4 frames of a clip (default reload): the source rig with markers at the palm centres, fwd (red), normal (blue),
    the hand bones as sticks. `hook(i, Wt)` (debug) can place other objects at frame i; it returns the meshes to render
    in place of the source pistol."""
    sc = rig.sc
    try:
        sc.render.engine = 'BLENDER_EEVEE'
    except TypeError:
        sc.render.engine = 'BLENDER_EEVEE_NEXT'
    sc.render.resolution_x, sc.render.resolution_y = 800, 600
    sc.render.film_transparent = False
    wd = sc.world or bpy.data.worlds.new('w')
    sc.world = wd
    wd.use_nodes = True
    wd.node_tree.nodes['Background'].inputs[0].default_value = (0.5, 0.52, 0.55, 1)
    wd.node_tree.nodes['Background'].inputs[1].default_value = 1.0
    gun = rig.guns[0]
    base = [o for o in bpy.data.objects if o.type == 'MESH' and o is not gun]
    mats = {}
    for nm, col in (('m_palm', (1, 0.9, 0)), ('m_fwd', (1, 0, 0)), ('m_n', (0, 0.2, 1)), ('m_bone', (0.9, 0.6, 0.5))):
        m = bpy.data.materials.new(nm)
        m.use_nodes = True
        e = m.node_tree.nodes.new('ShaderNodeEmission')
        e.inputs[0].default_value = (*col, 1)
        m.node_tree.links.new(e.outputs[0], m.node_tree.nodes['Material Output'].inputs[0])
        mats[nm] = m
    u = 1 / s

    def marker(p, d, mat, r, L):
        if d is None:
            bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=p, segments=12, ring_count=8)
        else:
            bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=L, location=p + d * (L / 2), vertices=8)
            bpy.context.object.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
        o = bpy.context.object
        o.data.materials.append(mats[mat])
        o['k16mark'] = 1
        return o

    cam = bpy.data.objects.new('ccam', bpy.data.cameras.new('ccam'))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = 'ORTHO'
    sun = bpy.data.objects.new('csun', bpy.data.lights.new('csun', 'SUN'))
    sun.data.energy = 3
    sun.rotation_euler = (0.6, 0.3, 0.8)
    sc.collection.objects.link(sun)
    fr = world[clip]
    rig.act(dict((c, src) for c, src, _ in CLIPS)[clip])
    picks = [0, len(fr) // 4, len(fr) // 2, (3 * len(fr)) // 4]
    tiles = []
    for k, i in enumerate(picks):
        rig.at(i / FPS)
        for o in [o for o in bpy.data.objects if 'k16mark' in o]:
            bpy.data.objects.remove(o, do_unlink=True)
        Wt, marks = fr[i]
        extra = hook(i, Wt) if hook else []
        for o in base:
            o.hide_render = o not in extra
        gun.hide_render = bool(extra)
        for side in 'rl':      # the hand bones as sticks (the skin of the source is broken)
            wrist = rig.head(rig.name(rig.spec['hand'], side))
            for f in FINGERS:
                c = rig.chain(f, side)
                pts = [wrist] + [rig.head(k) for k in c if k]
                pts.append(pts[-1] + rig.ydir(c[-1]) * (pts[-1] - pts[-2]).length * 0.8)
                for a, b in zip(pts, pts[1:]):
                    if (b - a).length > 1e-6:
                        marker(a, (b - a).normalized(), 'm_bone', 0.003 * u, (b - a).length)
        for side, (p, fwd, n) in marks.items():
            marker(p, None, 'm_palm', 0.006 * u, 0)
            marker(p, fwd, 'm_fwd', 0.0015 * u, 0.05 * u)
            marker(p, n, 'm_n', 0.0015 * u, 0.04 * u)
        # camera: from the right side of the shooter and above, at the grip
        c = Wt @ Vector((0, -0.035 * u, -0.06 * u))
        view = (Wt.to_3x3() @ Vector((0.8, -0.3, 0.45))).normalized()
        cam.location = c + view * (1.5 * u)
        cam.rotation_euler = (-view).to_track_quat('-Z', 'Y').to_euler()
        cam.data.ortho_scale = 0.36 * u
        sc.render.filepath = f'/tmp/fp_w_pm_{k}.png'
        bpy.ops.render.render(write_still=True)
        tiles.append(sc.render.filepath)
    H, Wd = 600, 800
    sheet = np.zeros((2 * H, 2 * Wd, 4), np.float32)
    for k, p in enumerate(tiles):
        im = bpy.data.images.load(p)
        a = np.array(im.pixels[:], np.float32).reshape(H, Wd, 4)
        r, cidx = divmod(k, 2)
        sheet[(1 - r) * H:(2 - r) * H, cidx * Wd:(cidx + 1) * Wd] = a
    img = bpy.data.images.new('fpcheck', 2 * Wd, 2 * H)
    img.pixels[:] = sheet.ravel()
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    print('check image', path, clip, 'frames', picks)


def validate(data):
    print('--- validation')
    for name, c in data['clips'].items():
        n = len(c['frames'])
        dur = (n - (0 if c['loop'] else 1)) / FPS
        print(f'{name}: {n} frames, {dur:.3f} s, loop {c["loop"]}, events {c["events"]}')
        worst = 0.0
        for fr in c['frames']:
            for side in 'rl':
                _, f, nn = (Vector(v) for v in fr[side])
                worst = max(worst, abs(f.length - 1), abs(nn.length - 1), abs(f.dot(nn)))
        print(f'  worst |fwd|-1, |n|-1, fwd.n: {worst:.2e}')
    f0 = data['clips']['idle']['frames'][0]
    for key in ('mag', 'bolt'):
        dev = max(abs(f0[key][i] - (1.0 if i in (0, 5, 10, 15) else 0.0)) for i in range(16))
        print(f'idle frame 0 {key}: max deviation from identity {dev:.2e}')
    last = data['clips']['draw']['frames'][-1]
    gap = max(abs(a - b) for a, b in zip(last['w'], f0['w']))
    hands = max((Vector(last[s][0]) - Vector(f0[s][0])).length for s in 'rl') * 1000
    print(f'draw last frame vs idle frame 0: w max diff {gap:.2e}, palms {hands:.2f} mm')
    print('idle frame 0 r', f0['r'], 'rf', f0['rf'])
    print('idle frame 0 l', f0['l'], 'lf', f0['lf'])


def main():
    rig, s, clips, world, hand_len, camera = extract()
    events(clips)
    clips['draw'] = draw_clip(clips['idle']['frames'][0], hand_len)
    data = dict(fps=FPS, source='pm_anim_ccransh', camera=camera, clips=clips)
    validate(data)
    with open(OUT, 'w') as f:
        json.dump(data, f, separators=(',', ':'))
    print('wrote', OUT)
    rig, s, clips, world, hand_len, camera = extract()      # draw_clip replaced the scene
    check_image(rig, s, world)


if __name__ == '__main__':
    main()

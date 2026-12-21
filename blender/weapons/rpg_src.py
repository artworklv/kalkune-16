"""Shared source data of the RPG-7 and the PG-7V: the Sketchfab model "RPG-7 Animations" (TheParaziT, CC BY 4.0,
key `rpg_anim_parazit` of sources.json): a UE5 mannequin arms rig with the RPG-7 and its rocket on bones
(`body_0160`, `missile_0164`) and 14 clips `MC_RPG7_*`.

Facts of the source (checked):
- Import it with `guess_original_bind_pose=False`: else the arm meshes take the wrong bind pose (100 x too large).
- The rig faces Blender -Y, Z up; units are metres. The bone `_rootJoint` is the identity in the world.
- The keys are at 60 fps; the importer converts them with the scene fps (set 30 before the import).
- The weapon is about 0.9 of the real size (tube 856 mm, real 950); the arms are of real size.
- After the shot (`MC_RPG7_shoot` from about frame 4) the rocket parks 13.8 m ahead, inside the `Viewer_Cube` of the
  Sketchfab scene (the cube hides it in the viewer). At the start of `MC_RPG7_reload` the rocket is below the view.
- The rocket (1024 triangles) is the round with its booster (the teal tube at the rear, a part of its own) and without
  fins. At the real launcher size it is 727 mm long with a warhead of 80.8 mm; its tail between the booster and the
  muzzle is 116 mm only. Real (Romarm data sheet): round 925 mm, grenade without the booster 640 mm, warhead 85 mm.

Weapon frame (README.md): +Y along the bore, +Z up, +X right; origin on the bore axis vertically above the trigger.
`T` maps world -> weapon frame of the real size (uniform scale S about the origin)."""
import bpy, math, os
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, 'data', 'sketchfab', 'rpg_anim_parazit', 'model.glb')
FPS = 30
TUBE = 0.950                    # RPG-7 length (m)
PG7V_LEN, PG7V_D = 0.640, 0.085  # PG-7V grenade without the booster, warhead diameter (Romarm data sheet)
ROUND_LEN = 0.925               # the grenade with the PG-7P booster (Romarm data sheet)
BODY, MISSILE = 'body_0160', 'missile_0164'
HANDS = dict(r='r_067', l='l_021')
FINGERS = ('thumb', 'index', 'middle', 'ring', 'pinky')


def load():
    """Imports the source into the current scene. Returns dict(arm, new, weapon, rocket, arms) (objects)."""
    sc = bpy.context.scene
    fps = sc.render.fps, sc.render.fps_base
    sc.render.fps, sc.render.fps_base = FPS, 1.0
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=SRC, guess_original_bind_pose=False)
    sc.render.fps, sc.render.fps_base = fps
    new = [o for o in bpy.data.objects if o not in before]
    arm = next(o for o in new if o.type == 'ARMATURE')
    mats = lambda o: {m.name.split('.')[0] for m in o.data.materials if m}     # a second import adds .001
    meshes = [o for o in new if o.type == 'MESH']
    weapon = next(o for o in meshes if 'rpg-7' in mats(o))
    rocket = next(o for o in meshes if 'rockets' in mats(o))
    arms = [o for o in meshes if any(n.startswith('MI_Manny') for n in mats(o))]
    arm.animation_data_create()
    return dict(arm=arm, new=new, weapon=weapon, rocket=rocket, arms=arms)


def bone_name(arm, short):
    """The full bone name of a short name (`hand_r`, `middle_01_l`, `body`): the importer adds a number."""
    for b in arm.data.bones:
        if b.name == short or b.name.rsplit('_', 1)[0] == short:
            return b.name
    raise KeyError(short)


def pose(arm, action, frame):
    a = bpy.data.actions[action]
    arm.animation_data.action = a
    if a.slots:
        arm.animation_data.action_slot = a.slots[0]
    f = int(frame // 1)
    bpy.context.scene.frame_set(f, subframe=frame - f)
    bpy.context.view_layer.update()


def bone_world(arm, name):
    return arm.matrix_world @ arm.pose.bones[name].matrix


def evaluated_points(ob, groups=None, wmin=0.5):
    """World positions of the posed vertices (only those with weight >= wmin in one of `groups`)."""
    dg = bpy.context.evaluated_depsgraph_get()
    e = ob.evaluated_get(dg)
    m = e.to_mesh()
    P = np.array([ob.matrix_world @ v.co for v in m.vertices])
    e.to_mesh_clear()
    if groups is None:
        return P
    idx = {ob.vertex_groups[g].index for g in groups}
    keep = [any(g.group in idx and g.weight >= wmin for g in v.groups) for v in ob.data.vertices]
    return P[np.array(keep)]


def weapon_frame(src):
    """The constant offset C (body bone -> weapon frame, source size) and the scale S to the real size.
    Call it with the idle pose, frame 0."""
    arm = src['arm']
    B = bone_world(arm, BODY)
    yw = B.col[2].to_3d().normalized()               # body bone z: forward along the bore
    zw = B.col[1].to_3d().normalized()               # body bone y: up
    zw = (zw - yw * zw.dot(yw)).normalized()
    xw = yw.cross(zw)
    axis = bone_world(arm, MISSILE).translation       # the rocket bone is on the bore axis
    trig = evaluated_points(src['weapon'], [bone_name(arm, 'trigger')]).mean(0)
    org = axis + yw * (Vector(trig) - axis).dot(yw)
    Tw = Matrix((xw, yw, zw)).transposed().to_4x4()
    Tw.translation = org
    C = B.inverted() @ Tw
    P = evaluated_points(src['weapon'])
    ys = (P - np.array(org)) @ np.array(yw)
    S = TUBE / (ys.max() - ys.min())
    return C, S


def to_weapon(src, C, S):
    """World -> weapon frame (real size) for the current pose."""
    return Matrix.Scale(S, 4) @ (bone_world(src['arm'], BODY) @ C).inverted()


# ----------------------------------------------------------------------------- hands

def _chain(arm, f, side):
    names = [f'{f}_0{i}_{side}' for i in (1, 2, 3)]
    if f != 'thumb':
        names.insert(0, f'{f}_metacarpal_{side}')
    return [bone_name(arm, n) for n in names]


def _axes(arm, side):
    """{bone: unit vector along the bone in its own rest space}. The importer gives the UE bones arbitrary tails, so
    the direction comes from the head of the next bone of the chain. The UE bones have their local X along the bone
    (checked: the found axes are +-X), so the last bone of a chain takes the local axis of the bone before it."""
    out = {}
    bones = arm.data.bones
    for f in FINGERS:
        ch = _chain(arm, f, side)
        for i, n in enumerate(ch):
            b = bones[n]
            if i + 1 < len(ch):
                d = bones[ch[i + 1]].head_local - b.head_local
                out[n] = (b.matrix_local.to_3x3().inverted() @ d).normalized()
            else:
                out[n] = out[ch[i - 1]]
    return out


def palm_sign(arm, side):
    """+1 or -1: the palm normal is sign * fwd x (index - pinky), toward the side where the fingers curl (rest bones,
    as `hand_frame` of build_chars.py; the tips are the heads of the third phalanges)."""
    bones = arm.data.bones
    b = lambda s: bones[bone_name(arm, s)]
    head = b(f'hand_{side}').head_local
    fwd = (b(f'middle_01_{side}').head_local - head).normalized()
    n = fwd.cross(b(f'index_01_{side}').head_local - b(f'pinky_01_{side}').head_local).normalized()
    dev = Vector()
    for f in ('index', 'middle', 'ring', 'pinky'):
        h1, h2, h3 = (b(f'{f}_0{i}_{side}').head_local for i in (1, 2, 3))
        d1 = (h2 - h1).normalized()
        tip = h3 - h1
        dev += tip - d1 * tip.dot(d1)
    return 1.0 if dev.dot(n) >= 0 else -1.0


def hand_axes(arm, side, sign):
    """World (wrist, fwd, n) of a hand in the current pose."""
    P = lambda s: (arm.matrix_world @ arm.pose.bones[bone_name(arm, s)].head)
    head = P(f'hand_{side}')
    fwd = (P(f'middle_01_{side}') - head).normalized()
    n = (fwd.cross(P(f'index_01_{side}') - P(f'pinky_01_{side}')) * sign).normalized()
    return head, fwd, n, P(f'middle_01_{side}')


def palm_offsets(src):
    """{side: (sign, offset of the palm centre in the hand bone space)}: the palm centre on the skin halfway between the
    wrist and the middle knuckle (ray along the palm normal to the posed arm mesh). Call it in the idle pose."""
    arm = src['arm']
    dg = bpy.context.evaluated_depsgraph_get()
    trees = [BVHTree.FromObject(o, dg) for o in src['arms']]
    out = {}
    for side in ('r', 'l'):
        sign = palm_sign(arm, side)
        head, fwd, n, knuckle = hand_axes(arm, side, sign)
        mid = head + (knuckle - head) * 0.5
        best = None
        for o, t in zip(src['arms'], trees):
            inv = o.matrix_world.inverted()
            hit = t.ray_cast(inv @ mid, (inv.to_3x3() @ n).normalized(), 0.1)
            if hit[0] is not None:
                d = ((o.matrix_world @ hit[0]) - mid).length
                best = d if best is None else min(best, d)
        depth = best if best is not None else 0.015
        H = bone_world(arm, bone_name(arm, f'hand_{side}'))
        out[side] = (sign, H.inverted() @ (mid + n * depth), depth)
    return out


def hand(src, side, offs, Tw):
    """(pos, fwd, palm) of a hand in the weapon frame (real size) for the current pose."""
    arm = src['arm']
    sign, off, _ = offs[side]
    head, fwd, n, _ = hand_axes(arm, side, sign)
    pos = bone_world(arm, bone_name(arm, f'hand_{side}')) @ off
    R = Tw.to_3x3().normalized()
    f = (R @ fwd).normalized()
    p = R @ n
    p = (p - f * p.dot(f)).normalized()
    return Tw @ pos, f, p


def fingers(src, side, sign, axes):
    """{finger: [a1, a2, a3]}: the bend of each phalanx toward the palm (degrees, 0 = straight): the signed angle from
    the direction of the bone before it about the hinge axis fwd x palm normal (+ = toward the palm). a1 of a finger is the bend
    at the knuckle (from the metacarpal). a1 of the thumb is the bend of thumb_01 from the hand direction minus the
    same bend in the rest pose of the source (the thumb has no metacarpal of its own). a2 and a3 of the thumb turn
    about the hinge of the joint (`thumb_hinges`): the thumb does not bend about the hinge of the fingers."""
    arm = src['arm']
    _, fwd, n, _ = hand_axes(arm, side, sign)
    R = arm.matrix_world.to_3x3()

    def d(name):
        return (R @ arm.pose.bones[name].matrix.to_3x3() @ axes[name]).normalized()

    h = fwd.cross(n).normalized()                       # the hinge axis: + turns fwd toward the palm normal

    def bend(dp, dk):
        return float(np.degrees(np.arctan2(dp.cross(dk).dot(h), dp.dot(dk))))

    out = {}
    for f in FINGERS:
        ch = _chain(arm, f, side)
        if f == 'thumb':
            a = [bend(fwd, d(ch[0])) - THUMB_REST[side]]
            for i in (0, 1):
                hh = (R @ arm.pose.bones[ch[i]].matrix.to_3x3() @ THUMB_HINGE[side][i]).normalized()
                dp, dk = d(ch[i]), d(ch[i + 1])
                a.append(float(np.degrees(np.arctan2(dp.cross(dk).dot(hh), dp.dot(dk)))))
        else:
            a = [bend(d(ch[i]), d(ch[i + 1])) for i in range(3)]
        out[f] = [round(x, 1) for x in a]
    return out


THUMB_REST = {}
THUMB_HINGE = {}


def thumb_hinges(src, offs, axes, poses):
    """THUMB_HINGE[side] = [hinge of thumb_01 -> 02, hinge of 02 -> 03], each a unit axis in the space of the first
    bone: the main axis of the turns of the second bone over the sample poses [(action, frame)], oriented so that the
    bend of the rest pose (the UE rest pose has the thumb in flexion) is + (else: + moves the bone toward the palm
    normal at the first sample pose; the opposed thumb flexes across the palm, not along its normal)."""
    arm = src['arm']
    acc = {s: [np.zeros((3, 3)), np.zeros((3, 3))] for s in ('r', 'l')}
    for action, frame in poses:
        pose(arm, action, frame)
        for side in ('r', 'l'):
            ch = _chain(arm, 'thumb', side)
            for i in (0, 1):
                bp, bc = arm.pose.bones[ch[i]], arm.pose.bones[ch[i + 1]]
                rel = bp.matrix.to_3x3().inverted() @ bc.matrix.to_3x3()
                q = rel.to_quaternion()
                v = np.array(q.axis) * q.angle
                acc[side][i] += np.outer(v, v)
    pose(arm, *poses[0])
    Rw = arm.matrix_world.to_3x3()
    for side in ('r', 'l'):
        _, fwd, n, _ = hand_axes(arm, side, offs[side][0])
        ch = _chain(arm, 'thumb', side)
        THUMB_HINGE[side] = []
        for i in (0, 1):
            w, V = np.linalg.eigh(acc[side][i])
            h = Vector(V[:, -1])
            # the rest pose of the source has the thumb joints bent in flexion: that bend is +
            bp, bc = arm.data.bones[ch[i]], arm.data.bones[ch[i + 1]]
            dp = bp.matrix_local.to_3x3() @ axes[side][ch[i]]
            dk = bc.matrix_local.to_3x3() @ axes[side][ch[i + 1]]
            rest = math.degrees(math.atan2(dp.cross(dk).dot(bp.matrix_local.to_3x3() @ h), dp.dot(dk)))
            if abs(rest) > 5:
                flip = rest < 0
            else:                                   # no rest bend: + moves the bone toward the palm normal
                pb = arm.pose.bones[ch[i]]
                hw = (Rw @ pb.matrix.to_3x3() @ h).normalized()
                flip = hw.cross((Rw @ pb.matrix.to_3x3() @ axes[side][ch[i]]).normalized()).dot(n) < 0
            THUMB_HINGE[side].append(-h if flip else h)


def thumb_rest(src, offs, axes):
    """Rest bend of thumb_01 from the hand direction (source rest pose), for `fingers`."""
    arm = src['arm']
    bones = arm.data.bones
    for side in ('r', 'l'):
        b = lambda s: bones[bone_name(arm, s)]
        head = b(f'hand_{side}').head_local
        fwd = (b(f'middle_01_{side}').head_local - head).normalized()
        n = (fwd.cross(b(f'index_01_{side}').head_local - b(f'pinky_01_{side}').head_local) * offs[side][0]).normalized()
        t = b(f'thumb_01_{side}')
        dk = (t.matrix_local.to_3x3() @ axes[side][t.name]).normalized()
        THUMB_REST[side] = float(np.degrees(np.arctan2(fwd.cross(dk).dot(fwd.cross(n).normalized()), dk.dot(fwd))))


# ----------------------------------------------------------------------------- meshes

def bake_mesh(ob, name, M):
    """A new object with the posed (evaluated) mesh of `ob`, its vertices transformed by M (world -> target)."""
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    me.transform(M @ ob.matrix_world)
    me.name = name
    new = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(new)
    return new


def islands(me):
    """[(vertex indices, min y, max y)] of the connected parts of a mesh."""
    adj = [[] for _ in me.vertices]
    for e in me.edges:
        a, b = e.vertices
        adj[a].append(b)
        adj[b].append(a)
    seen, out = set(), []
    for v0 in range(len(me.vertices)):
        if v0 in seen:
            continue
        st, comp = [v0], []
        seen.add(v0)
        while st:
            v = st.pop()
            comp.append(v)
            for w in adj[v]:
                if w not in seen:
                    seen.add(w)
                    st.append(w)
        ys = [me.vertices[i].co.y for i in comp]
        out.append((comp, min(ys), max(ys)))
    return out


def booster(me):
    """(vertex indices of the booster, y of its joint with the tail): the parts that start at the rear end of the
    round and end at the joint (the teal propellant tube of the source and its end cap)."""
    isl = islands(me)
    y0 = min(i[1] for i in isl)
    joint = max(i[2] for i in isl if i[1] < y0 + 1e-5)
    vs = [v for comp, lo, hi in isl if hi <= joint + 1e-5 for v in comp]
    return vs, joint


def fix_rocket(ob, muzzle_y, stretch):
    """PG-7V size (weapon frame of the real launcher size, the rocket in the tube). The whole rocket is scaled across
    about the axis to the warhead diameter of 85 mm. With `stretch` the part ahead of the muzzle (warhead, nozzle ring)
    keeps its length, and the tail between the booster and the muzzle and the booster are stretched along Y so that
    the grenade is 640 mm and the booster 285 mm long (Romarm: round 925 mm). Without `stretch` the lengths of the
    source stay: the reload clip moves the rocket into the tube at an angle, and a longer tail would cross the tube
    wall. Returns (tail factor, booster factor, radial factor, joint y after the change)."""
    me = ob.data
    P = np.array([v.co for v in me.vertices])
    _, joint = booster(me)
    nose, end = P[:, 1].max(), P[:, 1].min()
    ft = fb = 1.0
    new_joint = joint
    if stretch:
        tail = PG7V_LEN - (nose - muzzle_y)
        ft = tail / (muzzle_y - joint)
        fb = (ROUND_LEN - PG7V_LEN) / (joint - end)
        new_joint = muzzle_y - tail
        y = P[:, 1]
        P[:, 1] = np.where(y >= muzzle_y, y, np.where(y >= joint, muzzle_y - (muzzle_y - y) * ft,
                                                      new_joint - (joint - y) * fb))
    fr = PG7V_D / (2 * np.hypot(P[:, 0], P[:, 2]).max())
    P[:, 0] *= fr
    P[:, 2] *= fr
    me.vertices.foreach_set('co', P.ravel())
    me.update()
    return ft, fb, fr, new_joint


def remove(objs):
    for o in objs:
        if o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)

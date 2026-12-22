"""Shared tools of the pistols: `split` cuts a source mesh into the parts of the weapon by its loose pieces, `mounts` gives
the origins of the module models, `move_clips` moves the first-person clips of the Makarov (w_pm_fp.json) to a pistol
without a clip pack of its own (w_tt, w_deagle). See README.md in this folder.

The clips of the Makarov (30 fps, frames of `reload` / `reload_empty`): 0 - 18 the left hand goes to the pouch, 19 - 28 the
old magazine falls out of the grip, 30 the hand comes back with the new one, 43 - 51 it goes in, 63 - 73 the hand pulls
the slide.
"""
import bmesh, bpy, json, math, os
import numpy as np
from mathutils import Matrix, Quaternion, Vector

import rifle_kit as K

PM_FP = os.path.join(K.HERE, 'w_pm_fp.json')


# ----------------------------------------------------------------------------- model

def split(o, assign):
    """Cuts the mesh object `o` by its loose pieces (vertices at one position are one: the importer splits them at the seams
    of the UV map). `assign(lo, hi)` gets the bounds of a piece (world) and gives the name of its part (None: delete it).
    Returns {name: object}; the custom normals stay."""
    me = o.data
    p = K.points([o])
    size = float(np.ptp(p, axis=0).max())
    _, same = np.unique(np.round(p / (size * 1e-6)).astype(np.int64), axis=0, return_inverse=True)
    same = same.ravel()
    e = np.empty(len(me.edges) * 2, np.int64)
    me.edges.foreach_get('vertices', e)
    e = same[e.reshape(-1, 2)]
    lab = np.arange(same.max() + 1)
    while True:                                 # the smallest index of each connected piece
        new = lab.copy()
        np.minimum.at(new, e[:, 0], lab[e[:, 1]])
        np.minimum.at(new, e[:, 1], lab[e[:, 0]])
        new = new[new]
        if (new == lab).all():
            break
        lab = new
    lab = lab[same]
    names = {int(i): assign(p[lab == i].min(0), p[lab == i].max(0)) for i in np.unique(lab)}
    out = {}
    for name in dict.fromkeys(n for n in names.values() if n):
        q = o.copy()
        q.data = me.copy()
        bpy.context.scene.collection.objects.link(q)
        bm = bmesh.new()
        bm.from_mesh(q.data)
        bm.verts.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if names[int(lab[v.index])] != name], context='VERTS')
        bm.to_mesh(q.data)
        bm.free()
        q.name = f'{o.name}_{name}'
        out[name] = q
    bpy.data.objects.remove(o, do_unlink=True)
    bpy.context.view_layer.update()
    return out


def to_weapon(got, length, turn, side):
    """Puts the pieces `got` = {body, bolt, mag, barrel, trigger: [objects]} (no parents) into the weapon frame: `turn`
    (4 x 4) gives the axes, `length` (m) the scale; `side` = y of the side mount (weapon frame, see `mounts`).
    Returns dict(parts, all, muzzle, sight, mounts, lo, hi)."""
    keep = [o for obs in got.values() for o in obs]
    K.transform_tops(keep, turn)
    gun = [o for o in keep if o not in got['mag']]
    K.transform_tops(keep, Matrix.Scale(length / np.ptp(K.points(gun)[:, 1]), 4))
    tip, bx, bz = K.bore_from_muzzle(K.points(got['barrel']))
    pt = K.points(got['trigger'])
    K.transform_tops(keep, Matrix.Translation((-bx, -(pt[:, 1].min() + pt[:, 1].max()) / 2, -bz)))
    p = K.points(keep)
    muzzle = (0.0, float(K.points(got['barrel'])[:, 1].max()), 0.0)
    # the top of the front sight: the highest point near the bore plane in the front 30 mm
    f = p[(p[:, 1] > muzzle[1] - 0.03) & (np.abs(p[:, 0]) < 0.0025)]
    top = f[f[:, 2].argmax()]
    body = got['body'] + got['barrel'] + got['trigger']
    return dict(parts=dict(body=body, mag=got['mag'], bolt=got['bolt']), all=keep, lo=p.min(0), hi=p.max(0),
                muzzle=muzzle, sight=(0.0, float(top[1]), float(top[2])),
                mounts=mounts(got['bolt'], body + got['bolt'], side, muzzle))


def mounts(slide, gun, side, muzzle):
    """The mounts of a pistol (weapon frame): `sight` = the top of the slide 25 mm before its rear end (the usual height of
    the 16 mm around: the rear sight stands there), `side` = the underside of `gun` (all but the magazine) at y = `side`,
    ahead of the trigger guard. The clamp of a laser or a light is 32 mm long, the light reaches 44 mm back."""
    y = float(K.points(slide)[:, 1].min()) + 0.025
    tree = K.bvh(slide)
    top = [tree.ray_cast(Vector((0.0003, y + d, 0.2)), Vector((0, 0, -1)), 0.2)[0]
           for d in np.arange(-0.016, 0.017, 0.002)]
    low = [r[0] for r in K.under_profile(K.bvh(gun), np.arange(side - 0.016, side + 0.0161, 0.002)) if r]
    return dict(sight=(0.0, y, float(np.median([h.z for h in top if h]))), muzzle=muzzle,
                side=(0.0, side, float(min(low))))


def grips(fp):
    """grip_r / grip_l: the hands of the first frame of the idle clip in the file `fp`."""
    if not os.path.exists(fp):
        print('no', fp, ': no grips')
        return {}
    f0 = json.load(open(fp))['clips']['idle']['frames'][0]
    return dict(grip_r=tuple(map(tuple, f0['r'])), grip_l=tuple(map(tuple, f0['l'])))


# ----------------------------------------------------------------------------- clips

# What the clips of the Makarov hold, metres, weapon frame (measured on the parts of w_pm.py):
# web: the hollow of the backstrap under the tang (y, z) where the hand sits; half: the half width of the grip panels;
# mag: the magazine: y of its axis at z = `z0`, `lean` = dy / dz of the axis, z of its top and of its floor, half width;
# well: z of the lower end of the grip; slide: y of the rear end, z of the top, half width.
PM = dict(web=(-0.0755, -0.026), half=0.0115,
          mag=dict(y0=-0.0461, z0=-0.050, lean=0.165, top=-0.0034, floor=-0.1022, half=0.0064),
          well=-0.0955, slide=dict(rear=-0.0868, top=0.0127, half=0.0122))
PM_TRAVEL = 0.0259       # m: the slide in the reload of the Makarov
PM_ENTRY = 0.083         # m: the depth of its magazine under its seat when it stands at the mouth of the grip (frame 45)
OUT, HOLD, SEATED, OFF = 27, 31, 54, 60      # frames: the hand is at the new magazine from HOLD to SEATED, off it at OFF
GRAB, HELD, RELEASED = (58, 64), 72, 79      # frames: the hand comes to the slide, lets it go, is back at its own path


def smooth(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


def mag_frame(m, z):
    """The frame of a magazine at the height z of its axis: origin on the axis, local z up along the axis."""
    M = Matrix.Rotation(-math.atan(m['lean']), 4, 'X')
    M.translation = Vector((0, m['y0'] + m['lean'] * (z - m['z0']), z))
    return M


def move_mag(T, g):
    """The transform of the magazine of pistol `g` for the transform T of the magazine of the Makarov. Both move in the
    frame of the top of the magazine: the way along the axis is stretched to the depth of the new grip; in the grip the
    magazine cannot turn or shift."""
    a, b = PM['mag'], g['mag']
    D = mag_frame(a, a['top']).inverted() @ T @ mag_frame(a, a['top'])
    entry = (b['top'] - g['well']) * math.hypot(1, b['lean']) + 0.004
    d = -D.translation.z
    d = max(0.0, d * entry / PM_ENTRY if d < PM_ENTRY else d + entry - PM_ENTRY)
    if d < 0.0005:
        return Matrix.Identity(4)
    k = smooth(0.85 * entry, entry, d)
    t = Vector((D.translation.x * k, D.translation.y * k, -d))
    N = Matrix.LocRotScale(t, Matrix.Identity(3).to_quaternion().slerp(D.to_quaternion(), k), None)
    B = mag_frame(b, b['top'])
    return B @ N @ B.inverted()


def turned(M, hand):
    """The hand [pos, fwd, palm] moved by the rigid matrix M."""
    R = M.to_3x3()
    return [M @ hand[0], R @ hand[1], R @ hand[2]]


def mix(a, b, k):
    return [u.lerp(v, k) for u, v in zip(a, b)]


def scaled(W, k):
    """The rigid motion W made k times as large."""
    q = W.to_quaternion()
    return Matrix.LocRotScale(W.translation * k, Quaternion(q.axis, q.angle * k), None)


def bend(fingers, add):
    """The finger bends with the degrees of `add` = {finger: (a1, a2, a3)} added."""
    return {f: [round(x + d, 2) for x, d in zip(v, add.get(f, (0, 0, 0)))] for f, v in fingers.items()}


def move_clips(root, g):
    """Writes blender/weapons/<root>_fp.json: the clips of the Makarov on the pistol `g` (the keys of PM and: `travel` of
    the slide; `kick` = the size of the motion of the weapon in the clip fire; `open_r`, `open_l` = degrees added to the finger
    bends of the two hands on the grip).

    The right hand moves with the web of the grip. The left hand moves with what it holds: the grip, the floor of the
    magazine (frames HOLD to SEATED of the reloads), the rear of the slide (reload_empty)."""
    src = json.load(open(PM_FP))
    grip = Vector((0, g['web'][0] - PM['web'][0], g['web'][1] - PM['web'][1]))
    wide = g['half'] - PM['half']
    right, left = grip + Vector((wide, 0, 0)), grip + Vector((-wide, 0, 0))
    s0, s1 = PM['slide'], g['slide']
    slide = Vector((s0['half'] - s1['half'], s1['rear'] - s0['rear'], s1['top'] - s0['top']))
    a, b = PM['mag'], g['mag']
    floor = Matrix.Translation((a['half'] - b['half'], 0, 0)) @ mag_frame(b, b['floor'])
    floor = floor @ mag_frame(a, a['floor']).inverted()
    ratio = g['travel'] / PM_TRAVEL
    w0 = K.unrows(src['clips']['idle']['frames'][0]['w'])
    clips = {}
    for name, c in src['clips'].items():
        frames, depth, pull = [], [], []
        back = [-K.unrows(f['bolt']).translation.y for f in c['frames']]
        for i, f in enumerate(c['frames']):
            T = K.unrows(f['mag'])
            N = move_mag(T, g)
            r = [Vector(v) for v in f['r']]
            h = [Vector(v) for v in f['l']]
            l = [h[0] + left, h[1], h[2]]
            on = 1.0                                    # the left hand on the grip (finger bends)
            if name.startswith('reload'):
                k = smooth(OUT, HOLD, i) * (1 - smooth(SEATED, OFF, i))
                on = 1 - smooth(3, 9, i) * (1 - smooth(len(c['frames']) - 10, len(c['frames']) - 4, i))
                if k:
                    l = mix(l, turned(N @ floor @ T.inverted(), h), k)
                if name == 'reload_empty':
                    far = (ratio - 1) * (back[i] if i <= HELD else back[HELD] * (1 - smooth(HELD, RELEASED, i)))
                    k = smooth(*GRAB, i) * (1 - smooth(HELD, RELEASED, i))
                    l = mix(l, [h[0] + slide, h[1], h[2]], k)
                    l[0].y -= far
            W = K.unrows(f['w'])
            if name == 'fire':
                W = w0 @ scaled(w0.inverted() @ W, g['kick'])
            y = max(0.0, back[i]) * ratio
            y = y if y > 0.0005 else 0.0
            frames.append(dict(w=K.rows(W), l=hand(l), r=hand([r[0] + right, r[1], r[2]]),
                               lf=bend(f['lf'], {k: [x * on for x in v] for k, v in g['open_l'].items()}),
                               rf=bend(f['rf'], g['open_r']), mag=K.rows(N), bolt=K.rows(Matrix.Translation((0, -y, 0)))))
            depth.append(N.translation.length)
            pull.append(y)
        clips[name] = dict(loop=c['loop'], frames=frames, events=events(name, depth, pull))
    K.write_json(os.path.join(K.HERE, root + '_fp.json'),
                 dict(fps=src['fps'], source=src['source'], camera=src['camera'], clips=clips))


def hand(h):
    f = h[1].normalized()
    n = (h[2] - f * h[2].dot(f)).normalized()
    return [K.v3(h[0]), K.v3(f), K.v3(n)]


def events(name, depth, pull):
    """mag_out, mag_in and bolt (the release of the slide) of a reload, from the way (m) of the magazine and the slide."""
    if not name.startswith('reload'):
        return []
    out = [i for i, d in enumerate(depth) if d > 0.002]
    ev = [[round(out[0] / K.FPS, 3), 'mag_out'], [round((out[-1] + 1) / K.FPS, 3), 'mag_in']]
    if name == 'reload_empty':
        ev.append([round((max(i for i, d in enumerate(pull) if d > 0.002) + 1) / K.FPS, 3), 'bolt'])
    return ev

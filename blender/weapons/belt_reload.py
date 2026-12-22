"""The reload of the belt-fed machine guns (w_pkp_fp.py, w_m249_fp.py), keyed in code: `reload_empty` (6.0 s) and
`reload` (5.2 s, the same without the bolt). README.md in this folder.

The left hand lifts the feed cover at its latch, takes the belt box down out of the view, brings the full one, lays the
belt on the tray and shuts the cover; in `reload_empty` the right hand then pulls the charging handle. All poses are in
the weapon frame; between two keys everything runs with a smoothstep. While a hand holds a part, it is keyed in the
frame of this part and moves with it.
"""
import math
import numpy as np
from mathutils import Matrix, Quaternion, Vector

import rifle_kit as K
import heavy_kit as H

ROLL, DROP = 12.0, 0.03     # the weapon leans with its top to the left (degrees) and sinks (m) between LEAN and the end
OPEN = -75.0                # the turn of the feed cover about +X, degrees
PULL = 0.110                # the way of the charging handle, m
AWAY = Vector((-0.13, -0.10, -0.34))        # the belt box below the view
LOOSE = Vector((-0.01, 0.0, -0.035))        # the box just off its place

# the bend of the phalanges, degrees
FLAT = dict(thumb=[10, 5, 5], index=[12, 14, 8], middle=[12, 14, 8], ring=[14, 16, 8], pinky=[16, 18, 8])
HOOK = dict(thumb=[20, 10, 5], index=[28, 40, 20], middle=[30, 42, 20], ring=[32, 44, 20], pinky=[34, 44, 20])
CARRY = dict(thumb=[8, 5, 5], index=[26, 24, 12], middle=[28, 26, 12], ring=[28, 26, 12], pinky=[30, 26, 12])
PINCH = dict(thumb=[25, 15, 10], index=[45, 40, 20], middle=[48, 42, 20], ring=[55, 50, 25], pinky=[60, 55, 25])


def smooth(t, a, b):
    x = min(1.0, max(0.0, (t - a) / (b - a)))
    return x * x * (3 - 2 * x)


def frame(pos, fwd, palm):
    """The matrix of a hand: columns fwd x palm, fwd, palm; origin at the palm centre."""
    y = Vector(fwd).normalized()
    z = Vector(palm)
    z = (z - y * z.dot(y)).normalized()
    M = Matrix((y.cross(z), y, z)).transposed().to_4x4()
    M.translation = Vector(pos)
    return M


def hand(M):
    return [K.v3(M.translation), K.v3(M.to_3x3().col[1]), K.v3(M.to_3x3().col[2])]


def mix(A, B, x):
    M = A.to_quaternion().slerp(B.to_quaternion(), x).to_matrix().to_4x4()
    M.translation = A.translation.lerp(B.translation, x)
    return M


def mix_fingers(a, b, x):
    return {f: [round(p + (q - p) * x, 2) for p, q in zip(a[f], b[f])] for f in a}


class Track:
    """The keys of one hand: (time, part or None, hand matrix in the frame of the part, finger bends[, arc]). `arc`: the
    way to this key swings out by this vector at its middle (around the gun)."""

    def __init__(self, keys):
        self.keys = keys

    def at(self, t, parts):
        i = max(0, sum(k[0] <= t for k in self.keys) - 1)
        a = self.keys[i]
        A = parts[a[1]] @ a[2] if a[1] else a[2]
        if i + 1 == len(self.keys):
            return A, a[3]
        b = self.keys[i + 1]
        x = smooth(t, a[0], b[0])
        M = mix(A, parts[b[1]] @ b[2] if b[1] else b[2], x)
        if len(b) > 4:
            M.translation += Vector(b[4]) * math.sin(math.pi * x)
        return M, mix_fingers(a[3], b[3], x)


def clip(rest, gun, pull, empty):
    """One clip. `rest`: the first frame of idle; `gun`: dict(hinge, latch, lift, box, belt, handle), hands as matrices
    in the weapon frame with all parts at rest; `pull`: (hand matrix, finger bends) of the right hand on the handle."""
    end = 6.0 if empty else 5.2
    up = end - 0.4
    I = Matrix.Identity(4)
    L0, R0 = frame(*rest['l']), frame(*rest['r'])
    W = K.unrows(rest['w'])
    left = Track([(0.0, None, L0, rest['lf']),
                  (0.10, None, L0, rest['lf']),
                  (0.50, 'cover', gun['latch'], HOOK, (-0.07, 0.0, 0.03)),
                  (0.74, 'cover', gun['latch'], HOOK),
                  (1.30, 'mag', gun['box'], CARRY, (-0.15, 0.0, 0.0)),
                  (3.50, 'mag', gun['box'], CARRY),
                  (3.90, None, gun['belt'], PINCH, (-0.08, 0.0, 0.05)),
                  (4.02, None, gun['belt'], PINCH),
                  (4.30, 'cover', gun['lift'], FLAT, (-0.05, 0.0, 0.03)),
                  (4.64, 'cover', gun['lift'], FLAT),
                  (5.10, None, L0, rest['lf'], (-0.09, 0.0, 0.02))])
    right = Track([(0.0, None, R0, rest['rf'])] + ([
        (4.60, None, R0, rest['rf']),
        (4.96, 'bolt', pull[0], pull[1], (0.04, 0.0, -0.01)),
        (5.47, 'bolt', pull[0], pull[1]),
        (5.90, None, R0, rest['rf'], (0.04, 0.0, -0.01))] if empty else []))
    events = [[0.9, 'cover_open'], [1.7, 'mag_out'], [3.5, 'mag_in'], [3.9, 'belt'], [4.6, 'cover_close']]
    hits = [(1.7, 0.4), (3.5, 1.0), (4.6, 1.0)]
    if empty:
        events.append([5.45, 'bolt'])
        hits += [(5.25, 0.5), (5.5, 0.8)]
    frames = []
    for i in range(int(round(end * K.FPS)) + 1):
        t = i / K.FPS
        lean = smooth(t, 0.0, 0.4) * (1 - smooth(t, up, end))
        # a short dip of the weapon at each hit: 4 mm, gone after 0.2 s
        dip = sum(a * math.sin(math.pi * min(1.0, (t - h) / 0.2)) for h, a in hits if t > h) * 0.004
        w = Matrix.Translation((0, 0, -DROP * lean - dip)) @ W @ Matrix.Rotation(math.radians(-ROLL) * lean, 4, 'Y')
        # the box: off its place, down out of the view, and the full one the same way back
        off = LOOSE * smooth(t, 1.45, 1.75) + (AWAY - LOOSE) * smooth(t, 1.7, 2.2)
        back = smooth(t, 2.9, 3.35)
        off = off * (1 - back) + LOOSE * back * (1 - smooth(t, 3.3, 3.5))
        tip = 14.0 * smooth(t, 1.7, 2.2) * (1 - back)
        mag = Matrix.Translation(off) @ H.turn_x(gun['box'].translation, tip)
        cover = H.turn_x(gun['hinge'], OPEN * smooth(t, 0.55, 0.92) * (1 - smooth(t, 4.32, 4.62)))
        bolt = Matrix.Translation((0, -PULL * smooth(t, 5.0, 5.25) * (1 - smooth(t, 5.45, 5.53)), 0)) if empty else I
        parts = dict(mag=mag, cover=cover, bolt=bolt)
        L, lf = left.at(t, parts)
        # the right hand lets the handle go: it does not fly forward with it
        held = dict(parts, bolt=Matrix.Translation((0, -PULL * smooth(t, 5.0, 5.25), 0)))
        R, rf = right.at(t, held)
        frames.append(dict(w=K.rows(w), l=hand(L), r=hand(R), lf=lf, rf=rf, mag=K.rows(mag), bolt=K.rows(bolt),
                           cover=K.rows(cover)))
    return dict(loop=False, frames=frames, events=events)


def pull_pose(src, handle):
    """The right hand of the source rifle at its charging handle (the frame of `reload_empty` with the bolt farthest
    back), moved to `handle` (the end of the handle of this gun): (hand matrix, finger bends)."""
    fr = min(src['clips']['reload_empty']['frames'], key=lambda f: f['bolt'][7])
    M = frame(*fr['r'])
    return Matrix.Translation(handle[0] - K.unrows(fr['bolt']) @ handle[1]) @ M, fr['rf']


def add(data, src, gun, handle):
    """Adds the 2 clips to `data` (move_clips). handle = (end of the handle of this gun, of the source gun)."""
    rest = data['clips']['idle']['frames'][0]
    pull = pull_pose(src, handle)
    out = {}
    for name, c in data['clips'].items():
        out[name] = c
        if name == 'fire':
            out['reload'] = clip(rest, gun, pull, False)
            out['reload_empty'] = clip(rest, gun, pull, True)
    data['clips'] = out
    for name in ('reload', 'reload_empty'):
        f = out[name]['frames']
        far = max((Vector(a['l'][0]) - Vector(b['l'][0])).length for a, b in zip(f, f[1:])) * K.FPS
        print(f'clip {name:13s} frames {len(f)} duration {(len(f) - 1) / K.FPS:.2f} s events {out[name]["events"]} '
              f'left hand at most {far:.2f} m/s', flush=True)


def sheet(gun_model, data, path, times=(0.0, 0.5, 0.75, 0.95, 1.3, 1.7, 2.5, 3.5, 3.9, 4.3, 4.6, 5.0, 5.25, 5.5, 5.8,
                                        6.0), clip_name='reload_empty'):
    """Contact sheet of the frames at `times` in the rig frame of the clip, seen from the front left above."""
    import bpy
    import rifle_check as CR
    names = [p for p in ('mag', 'bolt', 'cover') if p in gun_model['parts']]
    rest = {o: o.matrix_world.copy() for o in gun_model['all']}
    part_of = {o: p for p in names for o in gun_model['parts'][p]}
    frames = data['clips'][clip_name]['frames']
    W0 = K.unrows(data['clips']['idle']['frames'][0]['w'])
    tiles = []
    for t in times:
        fr = frames[min(len(frames) - 1, int(round(t * K.FPS)))]
        W = W0.inverted() @ K.unrows(fr['w'])
        for o, m in rest.items():
            o.matrix_world = W @ (K.unrows(fr[part_of[o]]) if o in part_of else Matrix.Identity(4)) @ m
        bpy.context.view_layer.update()
        R = W.to_3x3()
        marks = [(W @ Vector(fr[s][0]), R @ Vector(fr[s][1]), R @ Vector(fr[s][2])) for s in ('l', 'r')]
        c = Vector((0, 0.05, 0.0))
        tiles.append(CR.render_marks(marks, view=Vector((-0.7, -0.55, 0.5)), width=1.0, label=f'{t:.2f} s'))
    for o, m in rest.items():
        o.matrix_world = m
    n = 4
    img = np.concatenate([np.concatenate(tiles[i:i + n], 1) for i in range(0, len(tiles), n)], 0)
    K.write_png(path, np.clip(img[::2, ::2], 0, 1))
    print('wrote', path, flush=True)

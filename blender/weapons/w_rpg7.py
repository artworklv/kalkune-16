"""RPG-7 with a loaded PG-7V: the model "RPG-7 Animations" by TheParaziT (CC BY 4.0, key rpg_anim_parazit of
sources.json). The same file gives the first-person clips (`w_rpg7_fp.py`) and the rocket in flight (`pg7v.py`).

prepare() (see README.md): imports the rig, poses it at frame 0 of `MC_RPG7_idle`, keeps the posed launcher (body:
tube, grips, trigger, hammer, sights) and the rocket (mag), and deletes the arms, the armature, the viewer cube and the
empties. The weapon frame comes from the weapon bone of the rig (rpg_src.py); the launcher is scaled to the real length
of 950 mm. The rocket (the round with its booster, `mag`) gets the real warhead diameter of 85 mm (rpg_src.fix_rocket without
`stretch`) and keeps its place and the lengths of the source: the part out of the muzzle is 348 mm, the round is 728 mm
(real 925 mm; the tail and the booster are in the tube; the reload clip needs the short tail).
"""
import os, sys
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rpg_src as R

# Eye: the camera of the source rig in the idle pose is 0.381 m behind the trigger and at the height of the sights.
# The distance is a body measure: it is not scaled with the launcher.
EYE_Y = -0.381


def prepare():
    src = R.load()
    arm = src['arm']
    R.pose(arm, 'MC_RPG7_idle', 0)
    C, S = R.weapon_frame(src)
    T = R.to_weapon(src, C, S)
    offs = R.palm_offsets(src)
    grips = {f'grip_{s}': R.hand(src, s, offs, T) for s in ('r', 'l')}
    body = R.bake_mesh(src['weapon'], 'w_rpg7_src_body', T)
    mag = R.bake_mesh(src['rocket'], 'w_rpg7_src_mag', T)
    R.remove(src['new'])

    P = np.array([v.co for v in body.data.vertices])
    near = np.hypot(P[:, 0], P[:, 2]) < 0.03
    muzzle_y = float(P[near, 1].max())
    _, _, fr, joint = R.fix_rocket(mag, muzzle_y, stretch=False)
    Q = np.array([v.co for v in mag.data.vertices])
    # front sight: the highest part in the front 0.08 m of the tube; its top face
    front = P[(P[:, 1] > muzzle_y - 0.08) & (P[:, 2] > 0.05)]
    top = front[front[:, 2] > front[:, 2].max() - 0.001]
    sight = (float(top[:, 0].mean()), float(top[:, 1].mean()), float(top[:, 2].max()))
    rear = P[(P[:, 1] < -0.1) & (P[:, 1] > -0.3) & (P[:, 2] > 0.07)]
    eye = (sight[0], EYE_Y, sight[2])

    tris = lambda o: sum(len(p.vertices) - 2 for p in o.data.polygons)
    length = (P[:, 1].max() - P[:, 1].min()) * 1000
    mm = lambda v: f'{v * 1000:.0f} mm'
    print(f'w_rpg7: body {tris(body)} + mag {tris(mag)} triangles, scale {S:.4f}, rocket x {fr:.3f} across; '
          f'round {mm(Q[:, 1].max() - Q[:, 1].min())} (real 925), grenade {mm(Q[:, 1].max() - joint)} (real 640), '
          f'out of the muzzle {mm(Q[:, 1].max() - muzzle_y)}')
    print(f'w_rpg7: muzzle y {muzzle_y:.4f}, front sight {tuple(round(c, 4) for c in sight)}, rear sight top z '
          f'{rear[:, 2].max():.4f} at y {rear[rear[:, 2].argmax(), 1]:.4f}, eye y {EYE_Y}')
    return dict(parts=dict(body=[body], mag=[mag]),
                muzzle=(0.0, muzzle_y, 0.0), sight=sight, eye=eye, mounts=dict(muzzle=(0.0, muzzle_y, 0.0)),
                grips={k: (tuple(p), tuple(f), tuple(n)) for k, (p, f, n) in grips.items()},
                checks=[('length', float(length), 950.0),
                        ('warhead diameter', float(2 * np.hypot(Q[:, 0], Q[:, 2]).max() * 1000), 85.0)])

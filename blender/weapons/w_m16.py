"""M16A4: the model `m16_gintoki` (sources.json, CC BY 4.0) in the weapon frame, with the hands of the clip pack
`m4_barcode` (w_m16_fp.json, written by w_m16_fp.py). See README.md in this folder. The carrying handle with the rear
sight is the part `handle`: the game hides it under another sight."""
import bpy, os, sys
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import rifle_model as M

ROOT_NAME = 'w_m16'
KEY = 'm16_gintoki'
LENGTH = 1.003          # m
EYE_BACK = 0.15         # the eye behind the origin


def load():
    """Imports the model, puts it into the weapon frame at real size."""
    new = K.import_glb(KEY)
    find = lambda name: next(o for o in new if o.type == 'MESH' and o.name.startswith(name))
    gun, handle, mag = find('Object_34'), find('Object_17'), find('M16 A4 Magazine')
    ammo = find('Magazine Ammo')
    # the rounds in the magazine: only those at its top are visible, when it is out of the weapon
    top = K.points([mag])[:, 2].max()
    low = [i for v, _, lo, hi in M.loose_parts(ammo) for i in v if hi[2] < top - 0.006]
    if low:
        bpy.data.objects.remove(M.split_off(ammo, low, 'rounds_low'), do_unlink=True)
    bolt = M.split_off(gun, M.by_group(gun, ('Bolt_015',)), 'bolt')
    # the aperture of the rear sight on its windage screw
    rear = M.split_off(handle, M.by_group(handle, ('Rear Sight_06',)), 'rear')
    trig = np.array(M.by_group(gun, ('Trigger_014',)))
    pt = K.points([gun])[trig]
    keep = [gun, handle, mag, ammo, bolt, rear]
    skinned = [gun, handle, bolt, rear]
    M.apply_pose(skinned)
    K.keep_only(new + [bolt, rear], keep)
    # the source: muzzle to +Y, up +Z, the ejection port on +X
    s = LENGTH / np.ptp(K.points([gun])[:, 1])
    K.transform_tops(keep, Matrix.Scale(s, 4))
    tip, bx, bz = K.bore_from_muzzle(K.points([gun]))
    pt = pt * s
    ty = (pt[:, 1].min() + pt[:, 1].max()) / 2
    K.transform_tops(keep, Matrix.Translation((-bx, -ty, -bz)))
    tip = float(tip - ty)
    # the front post: the loose part between the ears of the front sight block
    parts = M.loose_parts(gun)
    post = next((float(lo[1] + hi[1]) / 2, float(hi[2])) for _, t, lo, hi in parts
                if hi[0] - lo[0] < 0.006 and lo[1] > tip - 0.20 and hi[1] - lo[1] < 0.006 and hi[2] - lo[2] > 0.006
                and lo[2] > 0.03)
    q = K.points([rear])
    (ax, az), size = M.aperture(*M.silhouette([rear], q.min(0) - 0.001, q.max(0) + 0.001))
    M.shift([rear], Vector((-ax, 0, post[1] - az)))         # the line of the sights is parallel to the bore
    print(f'{ROOT_NAME}: post {K.v3((0, *post), 4)}, aperture {size[0] * 1000:.1f} x {size[1] * 1000:.1f} mm, moved x '
          f'{-ax * 1000:+.2f} z {(post[1] - az) * 1000:+.2f} mm', flush=True)
    # the round handguard: the largest part in front of the receiver
    _, _, lo, hi = max((p for p in parts if p[2][1] > 0.1), key=lambda p: p[1])
    hg = (float(lo[1]), float(hi[1]))
    pm = K.points([mag])
    p = K.points(keep)
    mounts = M.mounts(K.bvh([gun]), tip, (pm[:, 1].min() + pm[pm[:, 2] > pm[:, 2].max() - 0.02, 1].max()) / 2, hg,
                      under=True, side_z=0.0)
    M.clear_line(K.bvh([gun, handle, rear]), (0, -EYE_BACK, post[1]), (0, *post))
    return dict(parts=dict(body=[gun], mag=[mag, ammo], bolt=[bolt], handle=[handle, rear]), all=keep,
                muzzle=(0.0, tip, 0.0), sight=(0.0, *post), eye=(0.0, -EYE_BACK, post[1]), mounts=mounts,
                lo=p.min(0), hi=p.max(0), handguard=hg,
                trigger_z=float((pt[:, 2].min() + pt[:, 2].max()) / 2 - bz))


def prepare():
    m = load()
    for part in m['parts'].values():
        M.drop_hidden(part)
        M.weld(part)
    return dict(parts=m['parts'], muzzle=m['muzzle'], sight=m['sight'], eye=m['eye'], mounts=m['mounts'],
                rail='picatinny', grips=M.grips(ROOT_NAME),
                checks=[('length', (m['hi'][1] - m['lo'][1]) * 1000, LENGTH * 1000)])

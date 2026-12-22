"""AK-74M: the model `ak_creation` (creationwasteland, CC BY 4.0) in the weapon frame, with the hands of the clip pack
`ak_anim_martinez` (w_ak74m_fp.json, written by w_ak74m_fp.py). See README.md in this folder."""
import bpy, json, math, os, sys
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import rifle_model as M

KEY = 'ak_creation'
LENGTH = 0.943          # stock open, m
BARREL = 0.415
FOLDED = 0.705
EYE_BACK = 0.15         # the eye behind the origin (old value of the game)
MAG = ('mag_low', 'mag_elevator_low')
BOLT = ('boltCarrier_low', 'bolt_low')


def load():
    """Imports the model, puts it into the weapon frame at real size. Returns dict(new, parts, frame data)."""
    new = K.import_glb(KEY)
    meshes = [o for o in new if o.type == 'MESH']
    # the scene has a second copy that lies on a plank, and the plank
    drop = [o for o in meshes if o.parent is None or o.parent.name.endswith('.001') or 'platform' in o.name]
    keep = [o for o in meshes if o not in drop]
    for o in drop:
        bpy.data.objects.remove(o, do_unlink=True)
    new = [o for o in new if o not in drop]
    # the source: muzzle to -Y, up +Z; the charging handle on -X. Turn 180 degrees about Z.
    K.transform_tops(new, Matrix.Rotation(math.pi, 4, 'Z'))
    # the copy stands tilted on its stand: turn the bore (axis of the muzzle brake) onto +Y
    for _ in range(3):
        R = K.bore_turn(K.points(keep), 0.06)
        K.transform_tops(new, Matrix(R.tolist()).to_4x4())
    p = K.points(keep)
    s = LENGTH / np.ptp(p[:, 1])
    K.transform_tops(new, Matrix.Scale(s, 4))
    p = K.points(keep)
    tip, bx, bz = K.bore_from_muzzle(p)
    trig = next(o for o in keep if o.parent.name == 'trigger_low')
    pt = K.points([trig])
    ty = (pt[:, 1].min() + pt[:, 1].max()) / 2
    K.transform_tops(new, Matrix.Translation((-bx, -ty, -bz)))
    keep_parts = keep
    K.keep_only(new, keep_parts)
    part = lambda names: [o for o in keep_parts if any(o.name.startswith(n + '_ak74m') for n in names)]
    mag, bolt = part(MAG), part(BOLT)
    body = [o for o in keep_parts if o not in mag and o not in bolt]
    p = K.points(keep_parts)
    pb = K.points(body)
    print('w_ak74m: bore turn', [round(math.degrees(a), 2) for a in Matrix(R.tolist()).to_euler()])
    muzzle = (0.0, tip - ty, 0.0)
    # front sight post: the highest point within 1.2 mm of the bore plane, 4..14 cm behind the muzzle
    fs = pb[(pb[:, 1] > muzzle[1] - 0.14) & (pb[:, 1] < muzzle[1] - 0.04) & (np.abs(pb[:, 0]) < 0.0012)]
    post = fs[fs[:, 2].argmax()]
    sight = (0.0, float(post[1]), float(post[2]))
    eye = (0.0, -EYE_BACK, float(post[2]))
    # barrel: the bolt face (front of the bolt) to the rear of the muzzle brake (the end of the front sight block,
    # the last vertices within 20 mm of the bore before the gap of the brake) + 18 mm of thread inside the brake
    r = np.hypot(pb[:, 0], pb[:, 2])
    near = np.sort(pb[(r < 0.02) & (pb[:, 1] > muzzle[1] - 0.15), 1])
    gap = np.argmax(np.diff(near))
    face = K.points([o for o in bolt if o.name.startswith('bolt_low')])[:, 1].max()
    barrel = near[gap] + 0.018 - face
    hinge = K.points([o for o in body if o.name.startswith('stockHinge_low')])[:, 1].min()
    # the lower handguard (part of the body mesh): from 17 cm before the trigger (in front of the receiver and of
    # the narrow retainer), the run of the underside that is wider than 33.5 mm (the barrel is narrower)
    ys = np.arange(0.17, 0.45, 0.005)
    wide = [r is not None and r[1] is not None and r[2] is not None and r[2] - r[1] > 0.0335
            for r in K.under_profile(K.bvh(body), ys)]
    i0 = wide.index(True)
    i1 = i0 + (wide[i0:] + [False]).index(False) - 1
    pt = K.points([trig])
    pm = K.points(mag)
    pm = pm[pm[:, 2] > pm[:, 2].max() - 0.02, 1]
    hg = float(ys[i0]), float(ys[i1])
    return dict(parts=dict(body=body, mag=mag, bolt=bolt), all=keep_parts, muzzle=muzzle, sight=sight, eye=eye,
                mounts=M.mounts(K.bvh(body), muzzle[1], (pm.min() + pm.max()) / 2, hg, under=True),
                scale=s, lo=p.min(0), hi=p.max(0), barrel=barrel, folded=muzzle[1] - hinge,
                handguard=hg, trigger_z=float((pt[:, 2].min() + pt[:, 2].max()) / 2))


def grips():
    """grip_r / grip_l: the hands of the first frame of the idle clip (w_ak74m_fp.json)."""
    d = json.load(open(os.path.join(HERE, 'w_ak74m_fp.json')))
    f0 = d['clips']['idle']['frames'][0]
    return dict(grip_r=tuple(map(tuple, f0['r'])), grip_l=tuple(map(tuple, f0['l'])))


def prepare():
    m = load()
    lo, hi = m['lo'], m['hi']
    return dict(parts=m['parts'], muzzle=m['muzzle'], sight=m['sight'], eye=m['eye'], mounts=m['mounts'],
                rail='dovetail', grips=grips(),
                checks=[('length', (hi[1] - lo[1]) * 1000, LENGTH * 1000),
                        ('length, stock folded (muzzle to stock hinge)', m['folded'] * 1000, FOLDED * 1000),
                        ('barrel (bolt face to brake rear + 18 mm thread)', m['barrel'] * 1000, BARREL * 1000)])

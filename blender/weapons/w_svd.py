"""SVD with the PSO-1: the model `svd_binh` (binh6675, CC BY 4.0) in the weapon frame, with the hands of the AK-74M
clip pack moved to the SVD (w_svd_fp.json, written by w_svd_fp.py). See README.md in this folder."""
import bpy, json, math, os, sys
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import rifle_model as M

KEY = 'svd_binh'
LENGTH = 1.225          # with the flash hider, without the bayonet, m
BARREL = 0.620
EYE_RELIEF = 0.068      # the eye behind the eye lens of the PSO-1
TRIGGER = 'Plane.005_'  # mesh names of the source (material suffix after the last '_')
BOLT = ('Cube.009_',)   # the bolt carrier with its handle
HANDGUARD = 'Cube_4kwood'
SCOPE = 'Circle.017_'   # the PSO-1 with its mount (tube, inner parts, glass)
LENS = 'Circle.017_LENS'
FRONT_SIGHT = 'Cylinder.027_'
REAR_SIGHT = ('sight_high.001_', 'Plane.010_', 'Cylinder.005_')    # base, leaf, slider
RECEIVER = 'Cube.003_'  # the receiver cover
BARREL_MESH = 'Cylinder.003_'


def load():
    """Imports the model and puts it into the weapon frame at real size. Returns dict(parts, all, frame data)."""
    new = K.import_glb(KEY)
    meshes = [o for o in new if o.type == 'MESH']
    # the source: muzzle to +X, up +Z, the charging handle on -Y. Turn 90 degrees about Z.
    K.transform_tops(new, Matrix.Rotation(math.pi / 2, 4, 'Z'))
    for _ in range(3):      # the bore (the axis of the flash hider) onto +Y
        R = K.bore_turn(K.points(meshes), 0.06)
        K.transform_tops(new, Matrix(R.tolist()).to_4x4())
    p = K.points(meshes)
    s = LENGTH / np.ptp(p[:, 1])
    K.transform_tops(new, Matrix.Scale(s, 4))
    p = K.points(meshes)
    tip, bx, bz = K.bore_from_muzzle(p)
    named = lambda pre: [o for o in meshes if o.name.startswith(pre)]
    pt = K.points(named(TRIGGER))
    ty = (pt[:, 1].min() + pt[:, 1].max()) / 2
    K.transform_tops(new, Matrix.Translation((-bx, -ty, -bz)))
    K.keep_only(new, meshes)
    mag = [o for o in meshes if o.name.endswith('_2kmag_0')]
    bolt = [o for o in meshes if o.name.startswith(BOLT)]
    # The model lies 0.2 deg askew to its barrel: the rear sight comes onto the line over the front post, parallel to the
    # bore (the notch to the x of the post, its shoulders 0.4 mm above the post).
    front, rear = named(FRONT_SIGHT), named(REAR_SIGHT)
    y0 = K.points(front)[:, 1].min()
    post = M.post_top(K.bvh(front), y0 + 0.012, y0 + 0.018, 0.044)      # inside its ring
    r = K.points(rear)
    lo, hi = r.min(0), r.max(0)
    x, top, _, _ = M.notch(*M.silhouette(rear, (-0.012, lo[1], 0.026), (0.008, hi[1], hi[2] + 0.001)))
    M.shift(rear, (-x, 0.0, post[1] + 0.0004 - top))
    scope = named(SCOPE)
    body = [o for o in meshes if o not in mag and o not in bolt and o not in scope]
    p = K.points(meshes)
    muzzle = (0.0, float(tip - ty), 0.0)
    # PSO-1: the glass of the objective (front) and of the eye lens (rear) are one mesh
    g = K.points(named(LENS))
    mid = (g[:, 1].min() + g[:, 1].max()) / 2
    front, rear = g[g[:, 1] > mid], g[g[:, 1] < mid]
    cf = (front.min(0) + front.max(0)) / 2
    cr = (rear.min(0) + rear.max(0)) / 2
    eye_lens = rear[rear[:, 1] < rear[:, 1].min() + 0.004]          # the last surface toward the eye
    ce = (eye_lens.min(0) + eye_lens.max(0)) / 2
    r = float(np.max(np.hypot(eye_lens[:, 0] - ce[0], eye_lens[:, 2] - ce[2])))
    axis = Vector(cf - cr).normalized()
    print(f'w_svd: optical axis {[round(c, 5) for c in axis]} ({math.degrees(axis.angle(Vector((0, 1, 0)))):.2f} deg '
          f'to the bore), objective {np.round(cf, 4)}, eye lens {np.round(ce, 4)} r {r * 1000:.1f} mm', flush=True)
    lens = dict(pos=tuple(float(c) for c in ce), r=r)
    # the sight on the optical axis ahead of the lens (the objective), the eye on the line through the lens centre
    sight = (float(ce[0]), float(cf[1]), float(ce[2]))
    eye = (float(ce[0]), float(ce[1]) - EYE_RELIEF, float(ce[2]))
    sight_iron, eye_iron = (0.0, *post), (0.0, eye[1], post[1])
    M.clear_line(K.bvh(body), eye_iron, sight_iron)
    hg = K.points(named(HANDGUARD))
    hg = float(hg[:, 1].min()), float(hg[:, 1].max())
    pm = K.points(mag)
    pm = pm[pm[:, 2] > pm[:, 2].max() - 0.02, 1]
    mounts = M.mounts(K.bvh(body), muzzle[1], (pm.min() + pm.max()) / 2, hg, under=True)
    rc = K.points(named(RECEIVER))      # its middle is 3 mm beside the bore
    mounts['sight'] = (float(rc[:, 0].min() + rc[:, 0].max()) / 2, *mounts['sight'][1:])
    del mounts['side']                  # no laser or light on the SVD
    pt = K.points(named(TRIGGER))
    # barrel: the barrel mesh from its rear end (the breech) to the rear of the flash hider (its radius > 12 mm)
    # + 12 mm of thread inside the flash hider
    b = K.points(named(BARREL_MESH))
    rb = np.hypot(b[:, 0], b[:, 2])
    hider = b[(b[:, 1] > muzzle[1] - 0.15) & (rb > 0.012), 1].min()
    barrel = hider + 0.012 - b[:, 1].min()
    return dict(parts=dict(body=body, mag=mag, bolt=bolt, scope=scope), all=meshes, muzzle=muzzle, sight=sight, eye=eye,
                lens=lens, sight_iron=sight_iron, eye_iron=eye_iron, mounts=mounts, scale=s, lo=p.min(0),
                hi=p.max(0), handguard=hg,
                trigger_z=float((pt[:, 2].min() + pt[:, 2].max()) / 2), barrel=float(barrel))


def grips():
    """grip_r / grip_l: the hands of the first frame of the idle clip (w_svd_fp.json)."""
    d = json.load(open(os.path.join(HERE, 'w_svd_fp.json')))
    f0 = d['clips']['idle']['frames'][0]
    return dict(grip_r=tuple(map(tuple, f0['r'])), grip_l=tuple(map(tuple, f0['l'])))


def prepare():
    m = load()
    lo, hi = m['lo'], m['hi']
    return dict(parts=m['parts'], muzzle=m['muzzle'], sight=m['sight'], eye=m['eye'], lens=m['lens'],
                sight_iron=m['sight_iron'], eye_iron=m['eye_iron'], mounts=m['mounts'], rail='dovetail', grips=grips(),
                checks=[('length', (hi[1] - lo[1]) * 1000, LENGTH * 1000),
                        ('barrel (breech to flash hider rear + 12 mm thread)', m['barrel'] * 1000, BARREL * 1000)])

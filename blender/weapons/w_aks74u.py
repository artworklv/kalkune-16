"""АКС-74У: the rifle of the clip pack `arms_ovelar` (sources.json, CC BY 4.0) in the weapon frame, with the hands of the
same pack (w_aks74u_fp.json, written by w_aks74u_fp.py). See README.md in this folder. The stock is open."""
import bpy, os, sys
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import rifle_model as M

ROOT_NAME = 'w_aks74u'
KEY = 'arms_ovelar'
LENGTH = 0.730          # stock open, m
EYE_BACK = 0.15         # the eye behind the origin
FRONT_Z, FRONT_K = 0.030, 1.28     # m; the stretch of the front sight in height


def load(new=None):
    """Imports the model (or takes the imported objects `new`, which stay), puts the rifle of the first frame of IDLE into
    the weapon frame at real size. The key `place` = the matrix from the armature space of that frame."""
    own = new is None
    new = new or K.import_glb(KEY)
    arm = next(o for o in new if o.type == 'ARMATURE')
    K.set_action(arm, bpy.data.actions['IDLE'])
    K.scene_frame(0.0)
    mesh = {n: next(o for o in new if o.name == n) for n in ('Object_61', 'Object_62', 'Object_63')}
    if not own:
        for n, o in list(mesh.items()):
            c = o.copy()
            c.data = o.data.copy()
            bpy.context.scene.collection.objects.link(c)
            mesh[n] = c
        bpy.context.view_layer.update()
    gun, inner, mags = mesh['Object_61'], mesh['Object_62'], mesh['Object_63']
    mag = M.split_off(mags, M.by_group(mags, ('carg_',)), 'mag')         # the other one is the spare of RELOAD2
    bolt = M.split_off(gun, M.by_group(gun, ('recam',)), 'bolt')
    pt = K.points([gun])[M.by_group(gun, ('gatillo',))]
    keep = [gun, inner, mag, bolt]
    M.apply_pose(keep)
    K.keep_only(new if own else [mags], keep)
    # in the first frame of IDLE: muzzle to +Y, up +Z, the charging handle on +X
    p = K.points([gun])
    s = LENGTH / np.ptp(p[:, 1])
    tip, bx, bz = K.bore_from_muzzle(p)
    place = Matrix.Scale(s, 4) @ Matrix.Translation((-bx, -(pt[:, 1].min() + pt[:, 1].max()) / 2, -bz))
    K.transform_tops(keep, place)
    p = K.points([gun])
    tip = float(p[:, 1].max())
    parts = M.loose_parts(gun)
    # the source has the front post 7 mm below the rear notch, and below the hinge of the cover: the front sight above
    # FRONT_Z gets taller, the leaf of the rear sight goes down onto the line of the post
    inv = gun.matrix_world.inverted()
    for v in {i for q in parts if q[2][1] > tip - 0.105 and q[3][1] < tip - 0.065 for i in q[0]}:
        c = gun.matrix_world @ gun.data.vertices[v].co
        if c.z > FRONT_Z:
            c.z = FRONT_Z + (c.z - FRONT_Z) * FRONT_K
            gun.data.vertices[v].co = inv @ c
    gun.data.update()
    bpy.context.view_layer.update()
    post = M.post_top(K.bvh([gun]), tip - 0.13, tip - 0.05, 0.2)
    box = lambda q: (q[2][1] > 0.07 and q[3][1] < 0.10 and q[2][2] > 0.04 and q[3][0] - q[2][0] > 0.01)
    leaf = M.split_off(gun, max((q for q in parts if box(q)), key=lambda q: q[1])[0], 'leaf')
    q = K.points([leaf])
    nx, shoulder, bottom, width = M.notch(*M.silhouette(
        [leaf], (-0.012, q[:, 1].min() - 0.01, q[:, 2].min()), (0.012, q[:, 1].max() + 0.01, q[:, 2].max() + 0.002)))
    M.shift([leaf], Vector((-nx, 0, post[1] - shoulder)))
    print(f'{ROOT_NAME}: post {K.v3((0, *post), 4)}, rear notch x {nx * 1000:.2f} mm, width {width * 1000:.1f}, depth '
          f'{(shoulder - bottom) * 1000:.1f} mm, moved {(post[1] - shoulder) * 1000:+.2f} mm', flush=True)
    keep.append(leaf)
    guard = max((q for q in parts if q[2][1] > 0.15 and q[3][1] < 0.31 and q[2][2] < -0.015), key=lambda q: q[1])
    hg = (float(guard[2][1]), float(guard[3][1]))
    # the sight stands behind the protector of the rear sight, on the ribs of the cover
    mounts = M.mounts(K.bvh([gun]), tip, 0.0, hg, span=0.05)
    p = K.points(keep)
    M.clear_line(K.bvh([gun, inner, leaf]), (0, -EYE_BACK, post[1]), (0, *post))
    return dict(parts=dict(body=[gun, inner, leaf], mag=[mag], bolt=[bolt]), all=keep, muzzle=(0.0, tip, 0.0),
                sight=(0.0, *post), eye=(0.0, -EYE_BACK, post[1]), lo=p.min(0), hi=p.max(0), mounts=mounts,
                handguard=hg, trigger_z=float(((pt[:, 2].min() + pt[:, 2].max()) / 2 - bz) * s), place=place)


def prepare():
    m = load()
    for part in m['parts'].values():
        M.drop_hidden(part)
        M.weld(part)
    return dict(parts=m['parts'], muzzle=m['muzzle'], sight=m['sight'], eye=m['eye'], mounts=m['mounts'], rail='dovetail',
                grips=M.grips(ROOT_NAME),
                checks=[('length', (m['hi'][1] - m['lo'][1]) * 1000, LENGTH * 1000)])

"""АС ВАЛ: the model `val_koziol` (sources.json, CC BY 4.0) in the weapon frame, with the hands of the clip pack
`val_snedlee` (w_val_fp.json, written by w_val_fp.py). See README.md in this folder. The suppressor is a part of the
weapon: the muzzle is its front end."""
import bpy, os, sys
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import rifle_model as M

ROOT_NAME = 'w_val'
KEY = 'val_koziol'
LENGTH = 0.875          # stock open, m
EYE_BACK = 0.15         # the eye behind the origin
BOLT = ('bolt_carrier', 'bolt_low', 'extractor', 'firing_pin')
# the insides that no opening shows (springs, hammer, sears), and the loose round
HIDDEN = ('bullet', 'action_spring', 'recoill_spring_base01_low_M_internals', 'recoill_spring_base02', 'recoill_spring_M',
          'hammer', 'sear', 'trigger02', 'trigger03', 'trigger_spring', 'separator02', 'swirl', 'ejector', 'gas_piston')
REAR = ('rear_sight_leaf', 'elevating_slide')


def load():
    """Imports the model, puts it into the weapon frame at real size."""
    new = K.import_glb(KEY)
    K.scene_frame(0.0)                  # the first frame of `disassembly`: the weapon is complete
    meshes = [o for o in new if o.type == 'MESH' and not o.name.startswith('Icosphere')]
    keep = [o for o in meshes if not o.name.startswith(HIDDEN)]
    K.keep_only(new, keep)
    part = lambda names: [o for o in keep if o.name.startswith(names)]
    # the source: muzzle to +X, up +Z, the charging handle on -Y
    K.transform_tops(keep, Matrix.Rotation(np.pi / 2, 4, 'Z'))
    p = K.points(keep)
    K.transform_tops(keep, Matrix.Scale(LENGTH / np.ptp(p[:, 1]), 4))
    b = K.points(part(('barrel_low',)))                                 # a tube round the bore
    bx, bz = (b[:, 0].min() + b[:, 0].max()) / 2, (b[:, 2].min() + b[:, 2].max()) / 2
    pt = K.points(part(('trigger01',)))
    ty = (pt[:, 1].min() + pt[:, 1].max()) / 2
    K.transform_tops(keep, Matrix.Translation((-bx, -ty, -bz)))
    tip = float(K.points(part(('silencer', 'separator01')))[:, 1].max())
    mag, bolt = part(('magazine_low',)), part(BOLT)
    body = [o for o in keep if o not in mag and o not in bolt]
    # the front post: between its ears on the suppressor; the rear notch: the rear end of the leaf, moved in height
    # onto the line of the post (the line of the sights is parallel to the bore)
    post = M.post_top(K.bvh(part(('silencer',))), tip - 0.03, tip, 0.2)
    leaf = part(REAR)
    q = K.points(part(('rear_sight_leaf_low',)))
    y0 = q[:, 1].min()
    nx, shoulder, bottom, width = M.notch(*M.silhouette(
        part(('rear_sight_leaf_low',)), (-0.012, y0 - 0.01, q[:, 2].min()), (0.012, y0 + 0.008, q[:, 2].max() + 0.002)))
    M.shift(leaf, Vector((0, 0, post[1] - shoulder)))
    print(f'{ROOT_NAME}: post {K.v3((0, *post), 4)}, rear notch x {nx * 1000:.2f} mm, width {width * 1000:.1f}, depth '
          f'{(shoulder - bottom) * 1000:.1f} mm, moved {(post[1] - shoulder) * 1000:+.2f} mm', flush=True)
    hg = K.points(part(('handguard',)))[:, 1]
    hg = (float(hg.min()), float(hg.max()))
    p, pt, pm = K.points(keep), K.points(part(('trigger01',))), K.points(mag)
    top = pm[pm[:, 2] > pm[:, 2].max() - 0.02]
    # the sight stands on the cover above the magazine, behind the leaf
    mounts = M.mounts(K.bvh(body), tip, top[:, 1].mean(), hg, under=True)
    M.clear_line(K.bvh(body), (0, -EYE_BACK, post[1]), (0, *post))
    return dict(parts=dict(body=body, mag=mag, bolt=bolt), all=keep, muzzle=(0.0, tip, 0.0),
                sight=(0.0, *post), eye=(0.0, -EYE_BACK, post[1]), mounts=mounts, lo=p.min(0), hi=p.max(0), handguard=hg,
                trigger_z=float((pt[:, 2].min() + pt[:, 2].max()) / 2))


def prepare():
    m = load()
    for part in m['parts'].values():
        M.drop_hidden(part)
        M.weld(part)
    return dict(parts=m['parts'], muzzle=m['muzzle'], sight=m['sight'], eye=m['eye'], mounts=m['mounts'], rail='dovetail',
                grips=M.grips(ROOT_NAME),
                checks=[('length', (m['hi'][1] - m['lo'][1]) * 1000, LENGTH * 1000)])

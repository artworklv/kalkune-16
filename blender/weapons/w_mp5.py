"""MP5A3: the model `mp5_steingames` (sources.json, CC BY 4.0) in the weapon frame, with the hands of the clip pack
`mp5_ccransh` (w_mp5_fp.json, written by w_mp5_fp.py). See README.md in this folder. The claw mount of the source is left
out: it stands in the line of the irons, and the game puts its own rail under a sight."""
import bpy, os, sys
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import rifle_model as M

ROOT_NAME = 'w_mp5'
KEY = 'mp5_steingames'
LENGTH = 0.680          # stock open, m
EYE_BACK = 0.17         # the eye behind the origin


def load():
    """Imports the model, puts it into the weapon frame at real size."""
    new = K.import_glb(KEY)
    find = lambda name: next(o for o in new if o.type == 'MESH' and o.name.startswith(name))
    gun, rounds = find('SM_MP5_M_MP5_0'), find('SM_MP5_M_MP5_1_0')
    K.keep_only(new, [gun, rounds])
    # the source: muzzle to +Y, up +Z, the ejection port on +X. One mesh: the parts by their boxes (source metres)
    parts = M.loose_parts(gun)

    def pick(name, x, y, z):
        """The loose parts inside the box x, y, z (min, max)."""
        box = np.array((x, y, z))
        hit = [p for p in parts if (p[2] >= box[:, 0]).all() and (p[3] <= box[:, 1]).all()]
        assert hit, name
        return hit
    mag = pick('mag', (-0.02, 0.02), (0.13, 0.255), (-0.1, 0.09))
    mag = [max(mag, key=lambda p: p[1])]
    handle = pick('cocking handle', (-0.035, 0), (0.27, 0.295), (0.14, 0.16))
    drum = pick('rear drum', (-0.0135, 0.0135), (-0.016, 0.026), (0.158, 0.185))
    trig = pick('trigger', (-0.005, 0.005), (0.045, 0.08), (0.01, 0.07))[0]
    front = max(pick('front sight', (-0.014, 0.014), (0.355, 0.385), (0.1, 0.195)), key=lambda p: p[1])
    guard = max(pick('handguard', (-0.031, 0.031), (0.17, 0.36), (0.08, 0.145)), key=lambda p: p[1])
    barrel = max(pick('barrel', (-0.012, 0.012), (0.37, 0.42), (0.1, 0.135)), key=lambda p: p[1])
    ty = (trig[2][1] + trig[3][1]) / 2
    tz = (trig[2][2] + trig[3][2]) / 2
    bz = (barrel[2][2] + barrel[3][2]) / 2
    lo, hi = np.min([p[2] for p in parts], 0), np.max([p[3] for p in parts], 0)
    s = LENGTH / (hi[1] - lo[1])
    verts = lambda ps: [i for p in ps for i in p[0]]
    # split from the largest index set down: split_off changes the indices of `gun`, so mark the parts first
    sets = dict(mag=verts(mag), bolt=verts(handle), drum=verts(drum))
    marks = {}
    for name, v in sets.items():
        marks[name] = gun.vertex_groups.new(name=name)
        marks[name].add(v, 1.0, 'REPLACE')
    ob = {name: M.split_off(gun, M.by_group(gun, (name,)), name) for name in sets}
    keep = [gun, rounds, *ob.values()]
    for o in keep:
        o.vertex_groups.clear()
    K.transform_tops(keep, Matrix.Scale(s, 4) @ Matrix.Translation((0, -ty, -bz)))
    tip = float((hi[1] - ty) * s)
    # the front post stands inside the hood of the front sight: from the middle of the hood down to the post
    fy = ((front[2][1] - ty) * s, (front[3][1] - ty) * s)
    ftop = (front[3][2] - bz) * s
    post = M.post_top(K.bvh([gun]), fy[0], fy[1], ftop - 0.0075)
    # the drum: its open V notch looks to the shooter
    q = K.points([ob['drum']])
    nx, shoulder, bottom, width = M.notch(*M.silhouette(
        [ob['drum']], (-0.012, q[:, 1].min() - 0.01, q[:, 2].min()), (0.012, q[:, 1].max() + 0.01, q[:, 2].max() + 0.002)),
        reach=0.003)
    M.shift([ob['drum']], Vector((-nx, 0, post[1] - shoulder)))
    print(f'{ROOT_NAME}: post {K.v3((0, *post), 4)}, rear notch x {nx * 1000:.2f} mm, width {width * 1000:.1f}, depth '
          f'{(shoulder - bottom) * 1000:.1f} mm, moved {(post[1] - shoulder) * 1000:+.2f} mm', flush=True)
    hg = tuple(float((c[1] - ty) * s) for c in guard[2:4])
    pm, p = K.points([ob['mag']]), K.points(keep)
    top = pm[pm[:, 2] > pm[:, 2].max() - 0.02]
    mounts = M.mounts(K.bvh([gun]), tip, top[:, 1].mean(), hg, under=True)
    M.clear_line(K.bvh([gun, ob['drum']]), (0, -EYE_BACK, post[1]), (0, *post))
    return dict(parts=dict(body=[gun, ob['drum']], mag=[ob['mag'], rounds], bolt=[ob['bolt']]), all=keep,
                muzzle=(0.0, tip, 0.0), sight=(0.0, *post), eye=(0.0, -EYE_BACK, post[1]), mounts=mounts,
                lo=p.min(0), hi=p.max(0), handguard=hg, trigger_z=float((tz - bz) * s))


def prepare():
    m = load()
    for part in m['parts'].values():
        M.drop_hidden(part)
        M.weld(part)
    return dict(parts=m['parts'], muzzle=m['muzzle'], sight=m['sight'], eye=m['eye'], mounts=m['mounts'],
                rail='picatinny', grips=M.grips(ROOT_NAME),
                checks=[('length', (m['hi'][1] - m['lo'][1]) * 1000, LENGTH * 1000)])

"""Makarov PM: the model "Pistol Makarov PM" by Sir Erdees (sirerdees, CC BY 4.0, key pm_sirerdees of sources.json).

prepare() (see README.md): the source is a static FBX scene with the parts as separate meshes. It deletes the loose
rounds, the loose clip and the silencer, puts the pistol into the weapon frame at the real length of 161 mm and
gives the parts body, mag (the magazine in the grip) and bolt (the slide with its sights and the safety lever).
The grips are the hands of frame 0 of the clip `idle` in `w_pm_fp.json` (written by `w_pm_fp.py`).
"""
import bpy, json, os, sys
import numpy as np
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import pistol_move as P

ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, 'data', 'sketchfab', 'pm_sirerdees', 'model.glb')
FP = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'w_pm_fp.json')

REAL_LENGTH = 0.161          # m, muzzle to the rear of the frame
REAL_HEIGHT = 0.12675        # m
SIDE = 0.066                 # y of the side mount, m (the front of the trigger guard is at 0.028)
EYE_Y = -0.58                # m behind the origin: the pistol is held at arm's length
# The muzzle in the weapon frame, metres (prepare() measures it and checks it). w_pm_fp.py aligns the source rig
# with these numbers: the bore axis and the muzzle of the two models are the same line and point.
MUZZLE_Y = 0.0723

# Mesh names of the source (prefix before '_makarov_txtr_0'); the others are deleted.
BODY = ('base_low.002', 'back_kn_low.002', 'bolt_low.002', 'bot_spring_low.002', 'check_low.002',
        'fire_tube_low.002', 'kurock_low.002', 'pick_low.002', 'ring_low.002')
SLIDE = ('head_base_low.002', 'head_base_hols_low.002', 'mark_back_low.002', 'mark_front_low.002', 'tubm_low.002')
MAG = ('oboima_low.003',)


def verts(obs):
    """World positions of all vertices of the objects (N x 3)."""
    return np.concatenate([np.array([o.matrix_world @ v.co for v in o.data.vertices]) for o in obs])


def prepare():
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=SRC)
    new = [o for o in bpy.data.objects if o not in before]
    bpy.context.view_layer.update()
    meshes = {o.name.split('_makarov_txtr')[0]: o for o in new if o.type == 'MESH'}
    parts = dict(body=[meshes[n] for n in BODY], bolt=[meshes[n] for n in SLIDE], mag=[meshes[n] for n in MAG])
    keep = {o for obs in parts.values() for o in obs}
    for o in new:
        if o.type == 'MESH' and o not in keep:
            bpy.data.objects.remove(o, do_unlink=True)
    new = [o for o in bpy.data.objects if o not in before]

    # Source frame: muzzle to -Y, right of the shooter -X, up +Z. Bore axis = the axis of the barrel tube.
    allv = verts(keep)
    lo, hi = allv.min(0), allv.max(0)
    s = REAL_LENGTH / (hi[1] - lo[1])
    tube = verts([meshes['fire_tube_low.002']])
    bx, bz = (tube[:, 0].min() + tube[:, 0].max()) / 2, (tube[:, 2].min() + tube[:, 2].max()) / 2
    trig = verts([meshes['kurock_low.002']])
    ty = (trig[:, 1].min() + trig[:, 1].max()) / 2
    # weapon frame = R_z(180 deg) . scale s . translate(-origin)
    M = Matrix.Rotation(np.pi, 4, 'Z') @ Matrix.Scale(s, 4) @ Matrix.Translation((-bx, -ty, -bz))
    for o in new:
        if o.parent is None:
            o.matrix_world = M @ o.matrix_world
    bpy.context.view_layer.update()

    allv = verts(keep)
    lo, hi = allv.min(0), allv.max(0)
    muzzle_y = float(verts([meshes['fire_tube_low.002']])[:, 1].max())
    fs = verts([meshes['mark_front_low.002']])
    sight = (0.0, float((fs[:, 1].min() + fs[:, 1].max()) / 2), float(fs[:, 2].max()))
    assert abs(muzzle_y - MUZZLE_Y) < 0.0005, f'muzzle {muzzle_y:.4f} != MUZZLE_Y {MUZZLE_Y}'

    grips = {}
    if os.path.exists(FP):
        f0 = json.load(open(FP))['clips']['idle']['frames'][0]
        grips = dict(grip_r=tuple(map(tuple, f0['r'])), grip_l=tuple(map(tuple, f0['l'])))
    else:
        print('w_pm: no w_pm_fp.json, no grips')

    tris = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in keep)
    print(f'w_pm: {tris} triangles, size {((hi - lo) * 1000).round(1)} mm, muzzle y {muzzle_y:.4f}, sight {sight}')
    return dict(parts=parts,
                muzzle=(0.0, float(muzzle_y), 0.0),
                sight=sight,
                eye=(0.0, EYE_Y, sight[2]),
                mounts=P.mounts(parts['bolt'], parts['body'] + parts['bolt'], SIDE, (0.0, float(muzzle_y), 0.0)),
                rail='picatinny',
                grips=grips,
                checks=[('length', float(hi[1] - lo[1]) * 1000, REAL_LENGTH * 1000),
                        ('height', float(hi[2] - lo[2]) * 1000, REAL_HEIGHT * 1000),
                        ('width', float(hi[0] - lo[0]) * 1000, 30.5)])

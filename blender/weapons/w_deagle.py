"""Desert Eagle: the model "Desert Eagle" by Minte Elseviers (Minte_Elseviers, CC BY 4.0, key deagle_elseviers of
sources.json) in the weapon frame, with the clips of the Makarov moved to it (w_deagle_fp.json, written by w_deagle_fp.py).
See README.md in this folder.

The source is a static scene, turned a little about all axes. The barrel, the frame and the slide are in two meshes:
their loose pieces give the parts (the barrel with the front sight and the gas piston stands still, the slide has the
safety levers and the rear sight). The loose round is deleted.
"""
import bpy, math, os, sys
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import pistol_move as P

KEY = 'deagle_elseviers'
FP = os.path.join(HERE, 'w_deagle_fp.json')
LENGTH = 0.269          # m, muzzle to the tang of the frame
HEIGHT = 0.159
SIDE = 0.084            # y of the side mount (the front of the trigger guard is at 0.038)
EYE_Y = -0.58           # m behind the origin: the pistol is held at arm's length


def part_of(mesh, lo, hi):
    """The part of a loose piece of the mesh `mesh` (source axes: muzzle to -Y, up +Z; about 4.2 units for 1 m)."""
    if mesh.startswith('Magazine'):
        return 'mag'
    if mesh.startswith('Barrel'):                       # the slide with its parts; the gas piston under the muzzle
        return 'body' if hi[1] < -0.3 else 'bolt'
    if hi[1] - lo[1] > 0.6 and lo[2] > 0.35:
        return 'barrel'
    if lo[2] < 0.32 and hi[2] > 0.42 and hi[1] - lo[1] < 0.08:
        return 'trigger'
    return 'body'


def load():
    """Imports the model and puts it into the weapon frame at real size. Returns dict(parts, all, frame data)."""
    new = K.import_glb(KEY)
    rest = [o for o in new if o.type != 'MESH' or 'Bullet' in o.name]
    meshes = [o for o in new if o not in rest]
    level = meshes[0].matrix_world.to_quaternion().inverted().to_matrix().to_4x4()      # the source stands askew
    got = {}
    for o in meshes:
        for name, q in P.split(o, lambda lo, hi, n=o.name: part_of(n, lo, hi)).items():
            got.setdefault(name, []).append(q)
    keep = [o for obs in got.values() for o in obs]
    K.keep_only(rest + keep, keep)
    return P.to_weapon(got, LENGTH, Matrix.Rotation(math.pi, 4, 'Z') @ level, SIDE)


def prepare():
    m = load()
    lo, hi = m['lo'], m['hi']
    return dict(parts=m['parts'], muzzle=m['muzzle'], sight=m['sight'], eye=(0.0, EYE_Y, m['sight'][2]),
                mounts=m['mounts'], rail='picatinny', grips=P.grips(FP),
                checks=[('length', float(hi[1] - lo[1]) * 1000, LENGTH * 1000),
                        ('height', float(hi[2] - lo[2]) * 1000, HEIGHT * 1000)])

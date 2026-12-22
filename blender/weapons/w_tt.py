"""TT (Tokarev): the model "Tulsky Tokarev(TT)" by e.belous (egorbelous, CC BY 4.0, key tt_egorbelous of sources.json)
in the weapon frame, with the clips of the Makarov moved to it (w_tt_fp.json, written by w_tt_fp.py). See README.md in
this folder.

The source is a static display: the pistol without a magazine and three magazines below it (one with rounds). The loose
pieces of its two meshes give the parts: the loaded magazine goes into the grip, the other two are deleted.
"""
import bpy, math, os, sys
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import pistol_move as P

KEY = 'tt_egorbelous'
FP = os.path.join(HERE, 'w_tt_fp.json')
LENGTH = 0.194          # m, muzzle to the rear of the slide
HEIGHT = 0.130          # with the sights and the ring of the magazine
SIDE = 0.080            # y of the side mount (the front of the trigger guard is at 0.040)
TOP = 0.0093            # z of the top of the slide
FRONT, REAR = 1.56, 0.8     # the heights of the sights above the slide, factors to the source
EYE_Y = -0.58           # m behind the origin: the pistol is held at arm's length
MAG_SHIFT = (0.0, 0.1050, 0.1215)    # the loaded magazine from its place on the display into the grip (source units)


def part_of(lo, hi):
    """The part of a loose piece (source axes, metres: muzzle to -Y, up +Z)."""
    if hi[2] < -0.0725:                                 # the magazines on the display: the loaded one is the first
        return 'mag' if hi[1] < -0.01 else None
    if abs(lo[2]) < 0.002 and hi[1] < 0.04 and hi[0] < 0.003:
        return 'trigger'
    if lo[2] > 0.044 or (lo[2] > 0.029 and hi[1] - lo[1] > 0.15):       # the extractor and the firing pin; the slide
        return 'bolt'
    if lo[2] > 0.038 and lo[1] < -0.09:
        return 'barrel'
    return 'body'


def stretch(objs, y0, y1, k):
    """The vertices above the slide between y0 and y1 get k times their height above it (weapon frame)."""
    for o in objs:
        inv = o.matrix_world.inverted()
        for v in o.data.vertices:
            c = o.matrix_world @ v.co
            if y0 < c.y < y1 and c.z > TOP:
                c.z = TOP + (c.z - TOP) * k
                v.co = inv @ c


def load():
    """Imports the model and puts it into the weapon frame at real size. Returns dict(parts, all, frame data)."""
    new = K.import_glb(KEY)
    rest = [o for o in new if o.type != 'MESH']
    got = {}
    for o in [o for o in new if o.type == 'MESH']:
        for name, q in P.split(o, part_of).items():
            got.setdefault(name, []).append(q)
    keep = [o for obs in got.values() for o in obs]
    K.keep_only(rest + keep, keep)
    K.transform_tops(got['mag'], Matrix.Translation(MAG_SHIFT))
    m = P.to_weapon(got, LENGTH, Matrix.Rotation(math.pi, 4, 'Z'), SIDE)
    # The front sight of the source is 3.7 mm lower than the rear one: the shooter would see only the rear one. With these
    # heights a level line goes over the front sight through the notch.
    x, y, z = m['sight']
    stretch(got['bolt'], y - 0.008, y + 0.008, FRONT)
    stretch(got['bolt'], -0.056, -0.042, REAR)
    return dict(m, sight=(x, y, TOP + (z - TOP) * FRONT))


def prepare():
    m = load()
    lo, hi = m['lo'], m['hi']
    return dict(parts=m['parts'], muzzle=m['muzzle'], sight=m['sight'], eye=(0.0, EYE_Y, m['sight'][2]),
                mounts=m['mounts'], rail='picatinny', grips=P.grips(FP),
                checks=[('length', float(hi[1] - lo[1]) * 1000, LENGTH * 1000),
                        ('height', float(hi[2] - lo[2]) * 1000, HEIGHT * 1000)])

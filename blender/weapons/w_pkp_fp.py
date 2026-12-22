"""First-person clips of the PKP Pecheneg (README.md in this folder): idle, fire and draw are those of the AK-74M,
moved by rifle_move.py; reload and reload_empty are keyed in belt_reload.py.

    Blender -b --factory-startup -P blender/weapons/w_pkp_fp.py

It also writes blender/previews/fp_w_pkp_check.png: frames of reload_empty (left to right, top to bottom) with the palm
centres (spheres), fwd (red) and the palm normal (blue).
"""
import json, os, sys
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import rifle_move as RM
import belt_reload as B

AK = os.path.join(HERE, 'w_ak74m_fp.json')


def main():
    data, gun, ak = RM.move_clips(AK, 'w_ak74m', 'w_pkp', None, 'PKP', ('idle', 'fire', 'draw'), ('fire',))
    S = RM.Anchors(gun)
    hinge = Vector(gun['cover_hinge'])
    cv = K.points(gun['parts']['cover'])
    lo, hi = K.points(gun['parts']['mag']).min(0), K.points(gun['parts']['mag']).max(0)
    rear = float(cv[:, 1].min())
    mid = float(lo[1] + hi[1]) / 2
    B.add(data, json.load(open(AK)), dict(
        hinge=hinge,
        # over the rear end of the cover, the fingers across it to the right
        latch=B.frame((-0.018, rear + 0.030, 0.038), (0.93, 0.30, -0.20), (0.15, 0.10, -0.98)),
        # on the top of the cover in front of the rear sight, to push it shut
        lift=B.frame((-0.020, hinge.y - 0.100, 0.052), (0.96, 0.10, -0.15), (0.12, 0.0, -0.99)),
        # the lower left edge of the box lies in the palm
        box=B.frame((float(lo[0]) + 0.012, mid - 0.010, float(lo[2]) + 0.012), (0.50, 0.80, 0.10), (0.62, -0.42, 0.66)),
        # the belt comes from the right: the hand lays it over the tray
        belt=B.frame((-0.005, mid - 0.030, 0.055), (0.90, 0.35, -0.26), (0.22, 0.10, -0.97))),
        (S.handle, ak.handle))
    K.write_json(os.path.join(HERE, 'w_pkp_fp.json'), data)
    B.sheet(gun, data, os.path.join(RM.PREV, 'fp_w_pkp_check.png'))


if __name__ == '__main__':
    main()

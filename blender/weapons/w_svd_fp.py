"""First-person clips of the SVD (README.md in this folder). No free SVD clip pack exists: the clips are those of the
AK-74M (w_ak74m_fp.json, from `ak_anim_martinez`), moved to the SVD of w_svd.py by rifle_move.py.

    Blender -b --factory-startup -P blender/weapons/w_svd_fp.py

It also writes blender/previews/fp_w_svd_check.png: 4 frames of the reload clip on the SVD, with the palm centres
(spheres), fwd (red) and the palm normal (blue) that the file has.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_move as RM

if __name__ == '__main__':
    RM.move_clips(os.path.join(HERE, 'w_ak74m_fp.json'), 'w_ak74m', 'w_svd', os.path.join(HERE, 'w_svd_fp.json'), 'SVD')

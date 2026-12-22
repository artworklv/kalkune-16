"""First-person clips of the RPK-74M (README.md in this folder). No free RPK clip pack exists: the clips are those of the
AK-74M (w_ak74m_fp.json, from `ak_anim_martinez`), moved to the RPK-74M of w_rpk74m.py by rifle_move.py.

    Blender -b --factory-startup -P blender/weapons/w_rpk74m_fp.py

It also writes blender/previews/fp_w_rpk74m_check.png: 4 frames of the reload clip on the RPK, with the palm centres
(spheres), fwd (red) and the palm normal (blue) that the file has.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_move as RM

if __name__ == '__main__':
    RM.move_clips(os.path.join(HERE, 'w_ak74m_fp.json'), 'w_ak74m', 'w_rpk74m',
                  os.path.join(HERE, 'w_rpk74m_fp.json'), 'RPK-74M')

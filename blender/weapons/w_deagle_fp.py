"""First-person clips of the Desert Eagle (README.md, `<root>_fp.json`): the clips of the Makarov moved to it
(pistol_move.py).

    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P blender/weapons/w_deagle_fp.py
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import pistol_move as P

# measured on the parts of w_deagle.py, metres (the keys: PM and move_clips in pistol_move.py)
DEAGLE = dict(web=(-0.0680, -0.037), half=0.0185,
              mag=dict(y0=-0.0412, z0=-0.080, lean=0.178, top=-0.0082, floor=-0.1327, half=0.0084),
              well=-0.1287, slide=dict(rear=-0.0803, top=0.0149, half=0.0168),
              travel=0.045, kick=1.4,
              # the grip is 14 mm wider and 9 mm deeper than the one of the Makarov: the fingers open
              open_r={f: (-10, -6, 0) for f in ('middle', 'ring', 'pinky')},
              open_l={f: (-8, -4, 0) for f in ('index', 'middle', 'ring', 'pinky')})

if __name__ == '__main__':
    P.move_clips('w_deagle', DEAGLE)

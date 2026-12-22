"""First-person clips of the TT (README.md, `<root>_fp.json`): the clips of the Makarov moved to it (pistol_move.py).

    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P blender/weapons/w_tt_fp.py
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import pistol_move as P

# measured on the parts of w_tt.py, metres (the keys: PM and move_clips in pistol_move.py)
TT = dict(web=(-0.0585, -0.034), half=0.0123,
          mag=dict(y0=-0.0355, z0=-0.060, lean=0.202, top=-0.0013, floor=-0.1062, half=0.0060),
          well=-0.1059, slide=dict(rear=-0.0745, top=0.0093, half=0.0085),
          travel=0.040, kick=1.0, open_r={}, open_l={})

if __name__ == '__main__':
    P.move_clips('w_tt', TT)

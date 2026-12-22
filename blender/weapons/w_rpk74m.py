"""RPK-74M: the model `rpk_petresco` (CC BY 4.0) in the weapon frame, with the hands of the AK-74M clip pack moved to it
(w_rpk74m_fp.json, written by w_rpk74m_fp.py). See README.md in this folder."""
import bpy, math, os, sys
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import heavy_kit as H

KEY = 'rpk_petresco'
LENGTH = 1.060
EYE_BACK = 0.15         # the eye behind the origin
SPLAY, RAKE = 14, 4     # the opened legs, degrees


def load():
    """Imports the model and puts it into the weapon frame at real size. The boxes below have the muzzle at y = 0."""
    trigger = lambda o, lo, hi: o.name.startswith('polySurface') and -0.770 < lo[1] and hi[1] < -0.748 and hi[2] < -0.03
    meshes, my, trigger_z = H.place(KEY, 90, LENGTH, trigger)
    named = lambda n: next(o for o in meshes if o.name.startswith(n))
    mag, bolt, body = named('Magazine1'), named('Slide1'), named('polySurface636')
    button = H.cut_pieces(body, lambda lo, hi: hi[2] < -0.220)     # the catch of the magazine floor plate
    # the legs lie folded under the barrel in the source
    leg = lambda lo, hi: hi[1] - lo[1] > 0.3 and lo[1] > my - 0.42 and lo[2] < -0.03
    legs = [H.cut_pieces(body, lambda lo, hi, s=s: leg(lo, hi) and (lo[0] + hi[0]) * s > 0) for s in (-1, 1)]
    tops = [H.open_leg(o, s, SPLAY, RAKE, True) for o, s in zip(legs, (-1, 1))]
    hinge = (tops[0] + tops[1]) / 2
    # the front post of the source is lower than the notch: raise the tower to the top of the rear sight
    p = K.points([body])
    rear = p[(p[:, 1] < my - 0.600) & (p[:, 1] > my - 0.608) & (np.abs(p[:, 0]) < 0.008), 2].max()
    at = (p[:, 1] > my - 0.056) & (p[:, 1] < my - 0.036) & (np.abs(p[:, 0]) < 0.0012)
    H.stretch_up(body, my - 0.075, my - 0.035, 0.018, float(p[at, 2].max()), float(rear))
    everything = [body, mag, button, bolt] + legs
    p = K.points(everything)
    tree = K.bvh([body])
    # the lower handguard: its ribs
    hg = (my - 0.577, my - 0.431)
    y_side = hg[0] + 0.75 * (hg[1] - hg[0])
    y_sight = my - 0.665        # behind the rear sight, over the rear of the magazine
    return dict(parts=dict(body=[body], mag=[mag, button], bolt=[bolt], bipod=legs), all=everything, muzzle=(0.0, my, 0.0),
                sight=(0.0, my - 0.046, float(rear)), eye=(0.0, -EYE_BACK, float(rear)), lo=p.min(0), hi=p.max(0),
                handguard=hg, trigger_z=trigger_z,
                mounts=dict(sight=(0.0, y_sight, H.top_at(tree, y_sight)), muzzle=(0.0, my, 0.0),
                            side=(H.left_at(tree, y_side, -0.004), y_side, -0.004)),
                hinge=[0.0, round(hinge.y, 5), round(hinge.z, 5)])


def prepare():
    m = load()
    return dict(parts=m['parts'], muzzle=m['muzzle'], sight=m['sight'], eye=m['eye'], mounts=m['mounts'],
                rail='dovetail', extras=dict(bipod=dict(hinge=m['hinge'], fold=-(90.0 + RAKE))),
                grips=H.grips('w_rpk74m'),
                checks=[('length', (m['hi'][1] - m['lo'][1]) * 1000, LENGTH * 1000)])

"""M249: the model `m249_notnathan` (CC BY 4.0) in the weapon frame, with the hands of w_m249_fp.json (written by
w_m249_fp.py). See README.md in this folder."""
import bpy, math, os, sys
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import heavy_kit as H

KEY = 'm249_notnathan'
LENGTH = 1.038
EYE_BACK = 0.26         # the eye behind the origin: the ring of the rear aperture does not fill the view
SPLAY, RAKE = 14, 5     # the opened legs, degrees (the source has 26 degrees of splay)
DIP = 5                 # the folded legs hang so much below the horizontal: they clear the handguard
COVER = (-0.459, 0.0285)    # the hinge pin of the feed cover: y from the muzzle, z


def load():
    """Imports the model and puts it into the weapon frame at real size."""
    meshes, my, trigger_z = H.place(KEY, -90, LENGTH, lambda o, lo, hi: o.name == 'defaultMaterial')
    named = lambda n: next(o for o in meshes if o.name == f'defaultMaterial.{n:03d}')
    mag = [named(11), named(13)]
    bolt = [named(23)]
    # the bipod: 2 legs and the knob that they hang on
    knob = named(1)
    left = H.cut_pieces(knob, lambda lo, hi: hi[2] - lo[2] > 0.2 and lo[0] + hi[0] < 0)
    right = H.cut_pieces(knob, lambda lo, hi: hi[2] - lo[2] > 0.2)
    for o, s in ((left, -1), (right, 1)):
        H.open_leg(o, s, SPLAY, RAKE, False)
    legs = [left, right, knob]
    k = K.points([knob])
    hinge = (k.min(0) + k.max(0)) / 2
    # the feed cover: its shell with the rail, the rear sight and the pins that are above the receiver
    pins = H.cut_pieces(named(2), lambda lo, hi: (lo[1] + hi[1]) / 2 < my - 0.5)
    roll = H.cut_pieces(named(16), lambda lo, hi: lo[2] > 0.02)
    cover = [named(3), named(10), named(20), named(21), named(22), pins, roll]
    moving = mag + bolt + legs + cover
    body = [o for o in meshes if o not in moving]
    everything = body + moving
    # the tip of the front post inside its ring; the ring of the rear sight has its centre 1 mm lower
    f = K.points([named(19)])
    f = f[(f[:, 1] > my - 0.153) & (f[:, 1] < my - 0.131) & (np.abs(f[:, 0]) < 0.002) & (f[:, 2] < 0.0625)]
    post = f[f[:, 2].argmax()]
    p = K.points(everything)
    tree = K.bvh(body)
    g = K.points([named(18)])
    hg = (float(g[:, 1].min()), float(g[:, 1].max()))
    y_side, y_under = (hg[0] + t * (hg[1] - hg[0]) for t in (0.75, 0.6))
    y_sight = my - 0.545        # the rail over the belt box
    return dict(parts=dict(body=body, mag=mag, bolt=bolt, bipod=legs, cover=cover), all=everything,
                muzzle=(0.0, my, 0.0), sight=(0.0, float(post[1]), float(post[2])),
                eye=(0.0, -EYE_BACK, float(post[2])), lo=p.min(0), hi=p.max(0), handguard=hg, trigger_z=trigger_z,
                mounts=dict(sight=(-0.0025, y_sight, H.top_at(K.bvh(cover), y_sight)), muzzle=(0.0, my, 0.0),
                            under=(0.0, y_under, K.under_profile(tree, [y_under])[0][0]),
                            side=(H.left_at(tree, y_side, -0.020), y_side, -0.020)),
                hinge=[0.0] + [round(float(c), 5) for c in hinge[1:]],
                cover_hinge=[0.0, round(my + COVER[0], 5), COVER[1]])


def prepare():
    m = load()
    return dict(parts=m['parts'], muzzle=m['muzzle'], sight=m['sight'], eye=m['eye'], mounts=m['mounts'],
                rail='picatinny', extras=dict(bipod=dict(hinge=m['hinge'], fold=-(90.0 + RAKE - DIP)),
                                              cover=dict(hinge=m['cover_hinge'])),
                grips=H.grips('w_m249'),
                checks=[('length', (m['hi'][1] - m['lo'][1]) * 1000, LENGTH * 1000)])

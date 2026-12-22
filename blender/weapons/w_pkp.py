"""PKP Pecheneg: the model `pkp_chipmunkman` (CC BY 4.0) without its scope, in the weapon frame, with the hands of
w_pkp_fp.json (written by w_pkp_fp.py). See README.md in this folder."""
import bpy, math, os, sys
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import heavy_kit as H

KEY = 'pkp_chipmunkman'
LENGTH = 1.164
EYE_BACK = 0.15         # the eye behind the origin
SPLAY, RAKE = 14, 0     # the opened legs, degrees (the source has 22 degrees of splay)
COVER = (-0.566, 0.030)     # the hinge of the feed cover: y from the muzzle, z


def in_cover(lo, hi):
    """The pieces of the feed cover (boxes with the muzzle at y = 0): the shell, the rear sight with its leaf, the
    latch, and the flaps over the feed openings that hang on the shell."""
    y0, y1, z0, z1 = lo[1], hi[1], lo[2], hi[2]
    if y0 > -0.885 and y1 < -0.555 and z0 > 0 and z1 - z0 > 0.04 and hi[0] - lo[0] > 0.05:
        return True                                     # shell
    if y0 > -0.815 and y1 < -0.715 and z0 > 0.036:
        return True                                     # rear sight
    if y1 < -0.860 and y0 > -0.880 and z0 > 0.015 and lo[0] > -0.01:
        return True                                     # latch
    if y0 > -0.67 and y1 < -0.57 and (z0 > 0.036 or (z1 > 0.04 and z0 > 0.012)):
        return True                                     # flaps and their pins
    return y0 > -0.755 and y1 < -0.572 and hi[0] < -0.015 and z0 > 0.005 and z1 > 0.03     # left inner plate


def load():
    """Imports the model and puts it into the weapon frame at real size."""
    meshes, my, trigger_z = H.place(KEY, 180, LENGTH, lambda o, lo, hi: o.name.startswith('polySurface30_'))
    named = lambda n: next(o for o in meshes if o.name.startswith(f'polySurface{n}_'))
    # the scope, and 2 splinters of it in the mesh of the gun
    bits = H.cut_pieces(named(42), lambda lo, hi: lo[2] > 0.080)
    for o in (named(38), bits):
        if o in meshes:
            meshes.remove(o)
        bpy.data.objects.remove(o, do_unlink=True)
    mag, bolt, bipod, body = named(16), named(32), named(40), named(42)
    off = np.array((0.0, my, 0.0))
    cover = H.cut_pieces(body, lambda lo, hi: in_cover(lo - off, hi - off))
    left = H.cut_pieces(bipod, lambda lo, hi: lo[0] + hi[0] < -0.03)
    right = H.cut_pieces(bipod, lambda lo, hi: lo[0] + hi[0] > 0.03)
    tops = [H.open_leg(o, s, SPLAY, RAKE, False) for o, s in ((left, -1), (right, 1))]
    legs = [left, right, bipod]         # bipod: the clamp that both legs hang on
    hinge = (tops[0] + tops[1]) / 2
    # the front post of the source is lower than the notch: raise the tower to the top of the rear sight
    c = K.points([cover])
    rear = float(c[(c[:, 1] < my - 0.721) & (c[:, 1] > my - 0.726) & (np.abs(c[:, 0]) < 0.008), 2].max())
    p = K.points([body])
    at = (p[:, 1] > my - 0.056) & (p[:, 1] < my - 0.044) & (np.abs(p[:, 0]) < 0.0025)
    H.stretch_up(body, my - 0.080, my - 0.038, 0.018, float(p[at, 2].max()), rear)
    body_parts = [body, named(30)]
    everything = body_parts + [mag, bolt, cover] + legs
    p = K.points(everything)
    tree = K.bvh(body_parts)
    # no handguard: the left hand holds the fore end of the receiver and the gas tube in front of the belt box
    hg = (my - 0.520, my - 0.330)
    y_side = hg[0] + 0.75 * (hg[1] - hg[0])
    y_sight = my - 0.660        # the cover in front of the rear sight, over the box
    return dict(parts=dict(body=body_parts, mag=[mag], bolt=[bolt], bipod=legs, cover=[cover]), all=everything,
                muzzle=(0.0, my, 0.0), sight=(0.0, my - 0.0506, rear), eye=(0.0, -EYE_BACK, rear),
                lo=p.min(0), hi=p.max(0), handguard=hg, trigger_z=trigger_z,
                mounts=dict(sight=(0.0, y_sight, H.top_at(K.bvh([cover]), y_sight)), muzzle=(0.0, my, 0.0),
                            side=(H.left_at(tree, y_side, -0.030), y_side, -0.030)),
                hinge=[0.0, round(hinge.y, 5), round(hinge.z, 5)],
                cover_hinge=[0.0, round(my + COVER[0], 5), COVER[1]])


def prepare():
    m = load()
    return dict(parts=m['parts'], muzzle=m['muzzle'], sight=m['sight'], eye=m['eye'], mounts=m['mounts'],
                rail='dovetail', extras=dict(bipod=dict(hinge=m['hinge'], fold=-(90.0 + RAKE)),
                                             cover=dict(hinge=m['cover_hinge'])),
                grips=H.grips('w_pkp'),
                checks=[('length', (m['hi'][1] - m['lo'][1]) * 1000, LENGTH * 1000)])

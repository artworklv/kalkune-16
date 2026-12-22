"""The ground of the quarter (build_kvartal.py) for the site (build_site.py), for the tiles (build_town.py) and for the
export (export_kvartal.py): the holes under the floors, the roads and yards, the places without trees, the placeholder
houses of the territory that the models replace. Plain Python; all points are game points (x, z)."""
import json, math, os
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
F1 = 114.495                    # the absolute height of game y 0 (build_site.py LEVELS['f1'])
SITE_Z0 = -240.0                # the border between the site and the tiles
# the buildings with a floor: origin x, z, turn in degrees, rectangle x0, x1, y0, y1 of the outer walls
PADS = [(87.15, -178.7, 50, (-8, 8, -5.4, 5.4)), (61.37, -209.22, 50, (-8, 8, -5.4, 5.4)), (34.24, -241.15, 50, (-8, 8, -5.4, 5.4)),
        (93.45, -237.6, -40, (-11.2, 11.2, -5.95, 5.95)), (26.11, -196.91, 230, (-16.7, 16.7, -6.85, 6.85)),
        (234.13, -227.28, 50, (-18.19, 18.19, -9.28, 9.28)), (234.13, -227.28, 50, (-27.1, -18.0, -3.9, 9.05)),
        (234.13, -227.28, 50, (18.0, 32, -46.1, 9)), (234.13, -227.28, 50, (-32.35, -27.15, 3.0, 8.2)),
        (234.13, -227.28, 50, (5, 11.2, -33.5, -27.95)), (234.13, -227.28, 50, (-5.55, .95, -59.35, -46.45)),
        (166.43, -230.75, -15.25, (-16.6, 9.57, -3.84, 3.84)), (166.43, -230.75, -15.25, (-9.0, 18.8, -14.7, -3.5)),
        (77.88, -223.39, 50, (-9.75, 9.75, -4, 4)), (111.37, -185.31, 140, (-9.7, 9.7, -3, 3)),
        (45.81, -264.39, 140, (-10.75, 10.75, -3.05, 3.05)), (1.2, -399.3, 15, (-1.45, 1.45, -2.0, 2.0)),
        (53.5, -351.0, 0, (-15.62, -13.38, 2.75, 8.75))]                          # the stair of the shelter
# more places without trees: the hangar, the round tower, the chimney, the smoke extractors, the mound of the shelter, the court
CLEAR = [(284.1, -208.5, 50, (-7.2, 7.2, -20.4, 15.3)), (8.73, -403.1, 0, (-3, 3, -3, 3)), (234.13, -227.28, 50, (-9, 12.5, -23, -9)),
         (53.5, -351.0, 0, (-16.5, 16.5, -5, 10))]
REMOVED = {4924, 4937, 4545}    # town.json: the shed of house 7, the pump house, the small store
A, D = 'asphalt', 'dirt'
JUB = [(55.9, -185.2), (58.3, -182.4), (85, -203.7), (107, -221.3), (119, -230.8), (126.2, -240.1)]
# (points, width, class of roads.py, surface): the ways inside the site
SITE_WAYS = [(JUB[1:], 5.0, 'street', A),
             ([(202.0, -240.1), (214, -226), (235.6, -204.3), (254.8, -190.3), (272.3, -169.2), (270.3, -144), (265.1, -131.4), (177.8, -50.4), (173, -45.2)], 4.0, 'service', A),
             ([(85, -203.7), (64.2, -227.7), (53.6, -240.1)], 4.0, 'service', A),
             ([(97.9, -232.3), (107, -221.3)], 1.8, 'path', A), ([(67.4, -214.4), (66, -225.5)], 2.6, 'path', A), ([(91.5, -184), (97, -190), (85, -203.7)], 2.0, 'path', A),
             ([(101, -141), (71, -178), (58.3, -182.4)], 1.8, 'path', A), ([(45.5, -187.0), (21.0, -216.4)], 4.6, 'service', A),
             ([(31, -174), (40, -181), (45.5, -187)], 5.0, 'service', A)]
# the asphalt of the tiles: the court at the shelter, the paths to house 7 and to the yard door of the youth centre
COURT = [(37.0, -338.8), (56.6, -345.2), (81.8, -308.6), (69.0, -298.0)]
TOWN_PATHS = [([(38.2, -246.3), (44.5, -250.4)], 2.0), ([(88.3, -243), (84.5, -247.5), (102, -262)], 2.0)]
YARD = [(262, -200), (250, -190), (262, -168), (300, -160), (303, -214), (300, -236), (287, -222)]      # the yard of the hangar: dirt (site)


def corners(pad, grow=0.0):
    cx, cz, deg, (x0, x1, y0, y1) = pad
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(cx + x * c - y * s, cz + x * s + y * c) for x, y in ((x0 - grow, y0 - grow), (x1 + grow, y0 - grow), (x1 + grow, y1 + grow), (x0 - grow, y1 + grow))]


def holes():
    """The ground is open under the floors: 8 cm inside the outer faces of the walls."""
    return [corners(p, -0.08) for p in PADS]


def keep_out(x, z, d, homes=0.0):
    """True where a tree (arrays x, z) is nearer than `d` m to a building of the quarter (`homes` m more at the houses,
    the youth centre and the shop: no tree stands in front of their windows)."""
    x, z = np.asarray(x, float), np.asarray(z, float)
    hit = np.zeros(np.shape(x), bool)
    for i, (cx, cz, deg, (x0, x1, y0, y1)) in enumerate(PADS + CLEAR):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        u, v = (x - cx) * c + (z - cz) * s, -(x - cx) * s + (z - cz) * c
        hit |= np.hypot(np.maximum(np.maximum(x0 - u, u - x1), 0), np.maximum(np.maximum(y0 - v, v - y1), 0)) < d + (homes if i < 5 else 0)
    return hit


_G = None


def ground(x, z):
    """The absolute height of the laser scan (data/town/ground.bin)."""
    global _G
    if _G is None:
        j = json.load(open(os.path.join(ROOT, 'data/town/ground.json')))
        _G = j, np.fromfile(os.path.join(ROOT, 'data/town', j['file']), '<i2').reshape(j['nz'], j['nx'])
    j, g = _G
    fx, fz = (x - j['x0']) / j['cell'], (z - j['z0']) / j['cell']
    i, k = int(fx), int(fz)
    u, v = fx - i, fz - k
    q = g[k:k + 2, i:i + 2] / 100.0 + j['base']
    return float((q[0, 0] * (1 - u) + q[0, 1] * u) * (1 - v) + (q[1, 0] * (1 - u) + q[1, 1] * u) * v)

"""The site of Kalkūnes iela 16, 18 and 20 for build_k16.py: the ground, the roads and house 20.

Coordinates: the game frame of AGENTS.md (x along house 16, z = plan depth). Blender X = x, Blender Y = -z.

Sources: OpenStreetMap (data/k18/osm_buildings.json, osm_site.json) and the Esri World Imagery tiles of zoom 20
(the satellite image). The numbers of the roads are read from the satellite image, in metres.

House 20 has the project of house 16 (owner). The build makes no new mesh for it: each object of house 16 gets a
linked copy (the same mesh, thus no more data in k16.glb) with the transform of house 20 (`matrix`). The static cells
of the copy have the block names K6..K9 for the sections A..D (solid__K6_F2, ...): the game handles them as the cells
of house 18 (no holes, no collapse).
"""
import math
import re

import bpy
from mathutils import Matrix, Vector
from mathutils.geometry import delaunay_2d_cdt

# House 20. A point of house 16 (x_w along the house from the end of section A, plan y from the entrance facade) is
# at the game point (K20_X, K20_Z) + the same vector turned by K20_YAW about the vertical axis (three.js rotation.y,
# Blender rotation about Z).
# The satellite image shows the 4 entrance canopies of house 20 on its north-east side, 16 m apart. Their centres
# (x_w 8, 24, 40, 56; 1.3 m in front of the facade) give the place and the angle. The footprint of OpenStreetMap has
# the same angle (41.1°), 2 to 3 m from this place: it follows the roof, and the image shows a roof displaced.
K20_X, K20_Z = 100.6, 115.5
K20_YAW = math.radians(41.0)
K20_BLOCK = {'A': 'K6', 'B': 'K7', 'C': 'K8', 'D': 'K9'}

GROUND = (-240.0, -240.0, 304.0, 240.0)      # game x0, z0, x1, z1
HOUSE = (-0.3, -0.3, 64.3, 10.1)             # the ground is open over the basement of house 16 (and of house 20)

# The parking place in front of house 20 and the track from its north-west end, in the frame of house 20
# (x along the house, plan depth z; z < 0 is in front of the entrance facade).
LOT = [(-1.0, -10.0), (-1.0, -16.0), (3.0, -17.2), (11.0, -18.5), (19.0, -19.8), (24.5, -22.0), (33.3, -23.8), (41.4, -27.2),
       (51.2, -30.8), (55.8, -27.6), (63.8, -26.9), (64.5, -19.5), (65.5, -10.0)]
TRACK = [(-37.0, -13.0), (-24.0, -13.0), (-24.0, -10.75), (0.0, -10.75), (0.0, -5.75), (-24.0, -5.75), (-24.0, -2.5), (-37.0, -2.5)]


def matrix():
    """House 16 -> house 20, in Blender coordinates."""
    return Matrix.Translation((K20_X, -K20_Z, 0.0)) @ Matrix.Rotation(K20_YAW, 4, 'Z')


def at20(x, z):
    """A point of the frame of house 20 -> game (x, z)."""
    c, s = math.cos(K20_YAW), math.sin(K20_YAW)
    return (K20_X + x * c + z * s, K20_Z - x * s + z * c)


def rect(x0, z0, x1, z1):
    return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]


def strip(points, width):
    """A road of this width along a line: one quad for each part of the line and a 12-sided disc at each bend."""
    h = width / 2
    out = []
    for (ax, az), (bx, bz) in zip(points, points[1:]):
        l = math.hypot(bx - ax, bz - az)
        nx, nz = (az - bz) / l * h, (bx - ax) / l * h
        out.append([(ax + nx, az + nz), (bx + nx, bz + nz), (bx - nx, bz - nz), (ax - nx, az - nz)])
    r = h / math.cos(math.pi / 12)
    for x, z in points[1:-1]:
        out.append([(x + r * math.cos(i * math.pi / 6), z + r * math.sin(i * math.pi / 6)) for i in range(12)])
    return out


def roads(k18):
    """The asphalt of the site: polygons of game (x, z). They can overlap."""
    z0, z1 = -k18.DRIVE[1], -k18.DRIVE[0]
    r0, r1 = k18.ROAD
    out = [
        rect(-12.0, z0, 148.0, z1),                 # the drive in front of house 16, on to the junction (way 716932374)
        rect(r0, z1 - 0.5, r1, 86.0),               # the road between houses 16 and 18 (way 716932375)
        rect(64.5, 59.0, r0 + 0.5, 86.0),           # the parking place at the end of this road
        rect(r1 - 0.5, 82.0, 107.0, 85.0),          # the path past the end of house 18 to the parking place of house 20
        [at20(*p) for p in rect(-1.0, -11.75, 65.5, -5.75)],     # the drive in front of house 20, as at house 16
        [at20(*p) for p in LOT],
        [at20(*p) for p in TRACK],
    ]
    out += strip([at20(53.0, -28.0), (145.2, -9.1)], 4.5)        # from the parking place to the junction (way 716932375)
    out += strip([(145.2, -9.1), (173.4, -45.0)], 5.0)           # from the junction to the street (way 716932374)
    # Kalkūnes iela (way 1298791183)
    out += strip([(12.8, -236.9), (56.4, -184.9), (94.1, -139.7), (173.4, -45.0), (265.0, 62.8), (318.6, 128.4)], 6.5)
    return out


def _inside(poly, x, y):
    hit = False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) / (by - ay) * (bx - ax):
            hit = not hit
    return hit


def ground(k, k18):
    """The ground of the site as one object: grass and asphalt in one plane, without overlaps (two faces in one plane
    flicker), open over the basements of the 3 houses. The curbs of the two drives stand on it."""
    G = k.EL['ground']
    blender = lambda poly: [(x, -z) for x, z in poly]
    holes = [rect(*HOUSE)] + [rect(X0, -Y1, X1, -Y0) for X0, X1, Y0, Y1 in k18.ground_holes()] + [[at20(*p) for p in rect(*HOUSE)]]
    holes = [blender(p) for p in holes]
    paved = [blender(p) for p in roads(k18)]
    outer = blender(rect(*GROUND))
    verts, faces = [], []
    for poly in [outer] + holes + paved:
        pts = [Vector(p) for p in poly]
        if sum(a.x * b.y - b.x * a.y for a, b in zip(pts, pts[1:] + pts[:1])) < 0:
            pts.reverse()
        faces.append(list(range(len(verts), len(verts) + len(pts))))
        verts += pts
    out_verts, _, out_faces, *_ = delaunay_2d_cdt(verts, [], faces, 0, 1e-4)
    g = k.Geo()
    for f in out_faces:
        x = sum(out_verts[i].x for i in f) / len(f)
        y = sum(out_verts[i].y for i in f) / len(f)
        if not _inside(outer, x, y) or any(_inside(h, x, y) for h in holes):
            continue
        mat = 'asphalt' if any(_inside(p, x, y) for p in paved) else 'grass'
        g.poly([(out_verts[i].x, out_verts[i].y, G) for i in f], mat, (0, 0, 1))
    # the curbs between the pads of the entrances and the drives
    d = k18.DRIVE[0]
    k.box(g, -12.0, k18.ROAD[0], d - 0.15, d, G, G + 0.05, 'curb')
    M = matrix()
    k.hexa(g, [tuple(M @ Vector((x, y, z))) for z in (G, G + 0.05) for x, y in ((-1.0, d - 0.15), (65.5, d - 0.15), (65.5, d), (-1.0, d))], 'curb')
    return [('solid__K0_site', g)]


def copy_house(k, coll, cells, doors, panes, props):
    """House 20: a linked copy of each object of house 16. `cells` = its static objects, `doors` = its door objects,
    `panes` = the number of its panes (the first entries of k.PANES; their objects are pane__<i>), `props` = its
    Poly Haven models. The panes of the copy go to the end of k.PANES."""
    M = matrix()
    door_name = lambda name: 'door_K20_' + name[len('door_'):]

    def copy(src, name, parent=None):
        ob = bpy.data.objects.new(name, src.data)
        for key in src.keys():
            ob[key] = src[key]
        if parent is None:
            ob.matrix_world = M @ src.matrix_basis
        else:
            ob.parent = parent      # the pane of a door leaf: at the hinge, as in house 16
        ob.hide_render = src.hide_render
        coll.objects.link(ob)
        return ob

    for ob in cells:
        copy(ob, 'col__K20' if ob.name == 'col' else re.sub(r'__([A-D])_', lambda m: f'__{K20_BLOCK[m.group(1)]}_', ob.name))
    twin = {ob.name: copy(ob, door_name(ob.name)) for ob in doors}
    for i in range(panes):
        pane = k.PANES[i]
        src = bpy.data.objects[f'pane__{i}']
        name = f'pane__{len(k.PANES)}'
        if pane['door']:
            k.DOOR_HINGE[door_name(pane['door'])] = k.DOOR_HINGE[pane['door']]      # pane_meta: the pane in the frame of its door
            k.PANES.append(dict(pane, door=door_name(pane['door'])))
            copy(src, name, twin[pane['door']])
        else:
            k.PANES.append(dict(pane, pts=[tuple(M @ Vector(p)) for p in pane['pts']]))
            copy(src, name)
    for ob in props:
        copy(ob, 'prop_K20_' + ob.name[len('prop_'):])


def meta():
    """Data of house 20 for the game (k16_meta.json, key `k20`): the game point of the corner (x_w 0, plan y 0) of
    section A and the turn about the vertical axis. All other data of the house are the data of house 16."""
    return dict(name='Kalkūnes iela 20', x=K20_X, z=K20_Z, yaw=round(K20_YAW, 5))

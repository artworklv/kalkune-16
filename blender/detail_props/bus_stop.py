"""A Soviet village bus stop: three walls of white silicate brick, a concrete roof slab, a bench of two boards on concrete feet, open to the road (written by tools/street/prop.py, 288 triangles)"""
import math


def prism(g, pts, z0, z1, mat):
    n = len(pts)
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    g.poly([(x, y, z1) for x, y in pts], mat, nh=(0, 0, 1))
    g.poly([(x, y, z0) for x, y in reversed(pts)], mat, nh=(0, 0, -1))
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        nx, ny = b[1] - a[1], a[0] - b[0]
        if nx * (a[0] - cx) + ny * (a[1] - cy) < 0:
            nx, ny = -nx, -ny
        g.poly([(a[0], a[1], z0), (b[0], b[1], z0), (b[0], b[1], z1), (a[0], a[1], z1)], mat, nh=(nx, ny, 0))


def open_bin(g, cx, cy, h, r, mat, n=10):
    ri = r - 0.025
    c = [(math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)) for i in range(n)]
    for i in range(n):
        a = c[i]
        b = c[(i + 1) % n]
        mx, my = a[0] + b[0], a[1] + b[1]
        def p(q, rad, z):
            return (cx + q[0] * rad, cy + q[1] * rad, z)
        g.poly([p(a, r * 0.82, 0), p(b, r * 0.82, 0), p(b, r, h), p(a, r, h)], mat, nh=(mx, my, 0))
        g.poly([p(a, ri * 0.85, 0.08), p(b, ri * 0.85, 0.08), p(b, ri, h), p(a, ri, h)], mat, nh=(-mx, -my, 0))
        g.poly([p(a, ri, h), p(b, ri, h), p(b, r, h), p(a, r, h)], mat, nh=(0, 0, 1))
    g.poly([(cx + q[0] * ri * 0.85, cy + q[1] * ri * 0.85, 0.08) for q in c], mat, nh=(0, 0, 1))


def build(g, k):
    br = 'ex_brick_silicate'
    # floor slab and a sunken step towards the road
    k.box(g, -2.15, 2.15, -1.3, 1.15, 0, 0.12, 'ex_concrete', skip=('-z',))
    k.box(g, -0.75, 0.6, -1.62, -1.29, -0.05, 0.06, 'st_concrete', skip=('-z', '+y'))

    # back wall
    k.box(g, -2.0, 2.0, 0.75, 1.0, 0.11, 2.31, br, skip=('-z', '+z'))

    # left wall, one brick has fallen out of the front edge
    k.box(g, -2.0, -1.75, -1.0, 0.75, 0.11, 1.4, br, skip=('-z', '+y'))
    k.box(g, -2.0, -1.75, -0.88, 0.75, 1.4, 1.48, br, skip=('-z', '+z', '+y'))
    k.box(g, -2.0, -1.75, -1.0, 0.75, 1.48, 2.31, br, skip=('+z', '+y'))

    # right wall with a lookout opening towards the coming bus
    k.box(g, 1.75, 2.0, -1.0, 0.75, 0.11, 1.15, br, skip=('-z', '+y'))
    k.box(g, 1.75, 2.0, -1.0, -0.5, 1.15, 1.75, br, skip=('-z', '+z'))
    k.box(g, 1.75, 2.0, 0.1, 0.75, 1.15, 1.75, br, skip=('-z', '+z', '+y'))
    k.box(g, 1.75, 2.0, -1.0, 0.75, 1.75, 2.31, br, skip=('+z', '+y'))

    # worn plaster on the lower back wall, inside
    k.box(g, -1.75, 1.75, 0.735, 0.76, 0.11, 1.1, 'ex_plaster_worn', skip=('-z', '+y', '-x', '+x'))

    # roof slab with a broken corner and a bare reinforcement bar
    prism(g, [(-2.25, -1.45), (2.02, -1.45), (2.25, -1.27), (2.25, 1.2), (-2.25, 1.2)], 2.3, 2.46, 'ex_concrete')
    k.box(g, -2.17, 2.12, -1.2, 1.13, 2.45, 2.48, 'ex_roof_felt', skip=('-z',))
    k.beam(g, (2.05, -1.3, 2.38), (2.21, -1.43, 2.365), 0.014, 0.014, 'st_wire')

    # bench: concrete feet, two boards, the front one has slipped
    for x in (-1.1, 0.0, 1.1):
        k.box(g, x - 0.07, x + 0.07, 0.26, 0.62, 0.11, 0.5, 'st_concrete', skip=('-z',))
    k.box(g, -1.45, 1.45, 0.46, 0.635, 0.49, 0.535, 'st_wood')
    k.beam(g, (-1.36, 0.315, 0.513), (1.5, 0.345, 0.517), 0.17, 0.045, 'st_wood')

    # empty notice board
    k.box(g, -0.95, -0.35, 0.725, 0.76, 1.35, 1.8, 'st_wood', skip=('+y',))

    # litter bin beside the shelter
    open_bin(g, 2.45, -0.8, 0.55, 0.19, 'st_metal')

    # bent stop post: the thinner upper tube sits 1 cm inside the lower one on each side
    k.beam(g, (-2.6, -1.42, -0.2), (-2.6, -1.42, 1.3), 0.064, 0.064, 'st_metal')
    k.beam(g, (-2.6, -1.42, 1.27), (-2.7, -1.42, 2.5), 0.04, 0.04, 'st_metal')
    # blank plate, its back ends 1 cm inside the tube
    k.box(g, -2.92, -2.46, -1.465, -1.43, 2.08, 2.42, 'ex_metal')

"""The place of the driver of the Moskvich-2140 SL after the factory photo of its dashboard and the drawing of its
instrument cluster: the steering wheel (380 mm, one broad spoke with a pad), the column with its stalks, the hood of the
cluster, the instruments. The source model has only blocks there. blender/build_car.py loads this file (exec).

The real SL has no tachometer: its left dial shows fuel and temperature round an empty middle. The owner wants one
(2026-12-22): it stands in that dial.

Car frame (Blender): metres; forward +Y, up +Z, right +X. `high` = the version for the bake (bevels, stitches).
"""
import bpy, bmesh, math
from mathutils import Vector, Matrix

HUB = Vector((-0.31, 0.300, 0.912))              # the middle of the rim
COLUMN = Vector((0.0, -0.822, 0.570))            # from the dash to the driver (of the source)
FACE = Vector((-0.31, 0.482, 0.957))             # the middle of the instruments
FACE_TILT = math.radians(14)
FACE_W, FACE_H = 0.372, 0.130
DIAL_X, DIAL_R = 0.120, 0.056                    # the two dials: beside the middle, radius
LIVE = (0.086, 0.108)                            # the lamps and the clock between the dials: width, height

# the pictures of the parts in one canvas of 2048 x 1024 px that web/src/dash.js draws: x, y, width, height
ATLAS = (2048, 1024)
RECTS = {'cluster': (0, 0, 1536, 537), 'switches': (1600, 0, 320, 160), 'vents': (0, 560, 790, 160),
         'heater': (820, 560, 620, 166), 'radio': (0, 740, 600, 190), 'tray': (620, 740, 600, 127),
         'plain': (1960, 940, 80, 80), 'needle': (1960, 840, 80, 80)}
# the plates on the dash: middle x, z; width, height (m), measured in the photo against the wheel
PLATES = {'switches': (-0.512, 0.884, 0.096, 0.048), 'vents': (0.0, 0.884, 0.232, 0.047), 'heater': (0.0, 0.775, 0.205, 0.055),
          'radio': (0.0, 0.690, 0.180, 0.057), 'tray': (0.0, 0.630, 0.180, 0.038)}


def frame(origin, normal):
    """(u, w, n) -> car frame: u = right for the driver, w = up in the plane, n = towards the driver."""
    n = normal.normalized()
    u = Vector((1, 0, 0))
    return Matrix.Translation(origin) @ Matrix((u, n.cross(u), n)).transposed().to_4x4()


WHEEL = frame(HUB, COLUMN)
DIALS = frame(FACE, Vector((0, -math.cos(FACE_TILT), math.sin(FACE_TILT))))


def mesh_object(name, bm, mats, link):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    if not me.uv_layers:
        me.uv_layers.new(name='UVMap')
    me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
    me.set_sharp_from_angle(angle=math.radians(35))
    return link(bpy.data.objects.new(name, me))


def solid(bm, M, front, back, mat, bevel=0.0, seg=2):
    """A closed body between two rings of the same number of points (u, w, n)."""
    a = [bm.verts.new(M @ Vector(p)) for p in front]
    b = [bm.verts.new(M @ Vector(p)) for p in back]
    n = len(a)
    fs = [bm.faces.new(a), bm.faces.new(b[::-1])]
    fs += [bm.faces.new((a[i], b[i], b[(i + 1) % n], a[(i + 1) % n])) for i in range(n)]
    for f in fs:
        f.material_index = mat
    if bevel:
        r = bmesh.ops.bevel(bm, geom=list({e for f in fs for e in f.edges}), offset=bevel, segments=seg, profile=0.5, affect='EDGES')
        for f in r['faces']:
            f.material_index = mat


def box(bm, M, u, w, n, mat, bevel=0.0):
    ring = [(u[0], w[0]), (u[1], w[0]), (u[1], w[1]), (u[0], w[1])]
    solid(bm, M, [(*p, n[1]) for p in ring], [(*p, n[0]) for p in ring], mat, bevel)


def tube(bm, M, a, b, r0, r1, mat, seg):
    a, b = Vector(a), Vector(b)
    d = (b - a).normalized()
    x = d.orthogonal().normalized()
    y = d.cross(x)
    ring = lambda c, r: [c + (x * math.cos(t) + y * math.sin(t)) * r for t in (2 * math.pi * i / seg for i in range(seg))]
    solid(bm, M, ring(b, r1), ring(a, r0), mat)


def wheel(high, mats, link):
    """The steering wheel. Materials: 0 the foam of the rim, 1 the spoke, 2 the pad, 3 the thread."""
    bm = bmesh.new()
    R, segs, sides = 0.1775, 96 if high else 40, 16 if high else 8
    rings = []
    for i in range(segs):
        t = 2 * math.pi * i / segs
        row = []
        for k in range(sides):
            p = 2 * math.pi * k / sides
            r = R + 0.0125 * math.cos(p)
            row.append(bm.verts.new(WHEEL @ Vector((r * math.sin(t), r * math.cos(t), 0.0145 * math.sin(p)))))
        rings.append(row)
    for i in range(segs):
        for k in range(sides):
            a, b = rings[i], rings[(i + 1) % segs]
            bm.faces.new((a[k], b[k], b[(k + 1) % sides], a[(k + 1) % sides]))
    # the broad spoke: low at the rim, up to the pad: (u, w top, w bottom, n)
    half = [(0.171, -0.016, -0.056, 0.002), (0.125, 0.004, -0.062, -0.012), (0.074, 0.046, -0.065, -0.026)]
    cols = [(-u, a, b, n) for u, a, b, n in half] + half[::-1]
    grid = [[[bm.verts.new(WHEEL @ Vector((u, w, n - d))) for w in (a, b)] for u, a, b, n in cols] for d in (0, 0.017)]
    fs = []
    for i in range(len(cols) - 1):
        f, k = grid
        fs += [bm.faces.new((f[i][0], f[i][1], f[i + 1][1], f[i + 1][0])), bm.faces.new((k[i][0], k[i + 1][0], k[i + 1][1], k[i][1])),
               bm.faces.new((f[i][0], f[i + 1][0], k[i + 1][0], k[i][0])), bm.faces.new((f[i][1], k[i][1], k[i + 1][1], f[i + 1][1]))]
    for i in (0, -1):
        fs.append(bm.faces.new((grid[0][i][0], grid[1][i][0], grid[1][i][1], grid[0][i][1])))
    if high:
        long = list({e for f in fs for e in f.edges if abs((WHEEL.inverted() @ e.verts[0].co - WHEEL.inverted() @ e.verts[1].co).x) > 0.02 and
                     sum(1 for g in e.link_faces if g in fs) == 2})
        fs += bmesh.ops.bevel(bm, geom=long, offset=0.004, segments=3, profile=0.5, affect='EDGES')['faces']
    for f in bm.faces:
        if f in set(fs):
            f.material_index = 1
    # the pad of the horn
    ring = lambda k: [(-0.052 * k, 0.041 * k), (-0.066 * k, -0.047 * k), (0.066 * k, -0.047 * k), (0.052 * k, 0.041 * k)]
    solid(bm, WHEEL, [(*p, -0.006) for p in ring(0.93)], [(*p, -0.030) for p in ring(1.0)], 2, 0.005 if high else 0.0, 3)
    if high:                                            # the seam round the pad
        pts = [Vector(p) for p in ring(0.80)]
        for i in range(4):
            a, b = pts[i], pts[(i + 1) % 4]
            n = int((b - a).length / 0.0062)
            d = (b - a).normalized()
            for k in range(n):
                p = a + (b - a) * (k + 0.5) / n
                M = WHEEL @ Matrix.Translation((p.x, p.y, -0.0058)) @ Matrix.Rotation(math.atan2(d.y, d.x), 4, 'Z')
                box(bm, M, (-0.0021, 0.0021), (-0.0007, 0.0007), (-0.001, 0.0007), 3)
    tube(bm, WHEEL, (0, -0.008, -0.095), (0, -0.008, -0.040), 0.036, 0.030, 1, 24 if high else 10)
    return mesh_object('high_steering' if high else 'light_steering', bm, mats, link)


def fixed(high, mats, link):
    """The column with its stalks and the hood of the cluster. Materials: 0 plastic, 1 the edge of the hood."""
    bm = bmesh.new()
    b = 0.004 if high else 0.0
    # the column goes down into the dash
    top = [(-0.040, 0.022), (-0.040, -0.052), (0.040, -0.052), (0.040, 0.022)]
    solid(bm, WHEEL, [(*p, -0.085) for p in top], [(p[0] * 1.15, p[1] * 1.15, -0.330) for p in top], 0, 0.010 if high else 0.0, 3)
    seg = 12 if high else 5
    for a, c in (((-0.036, 0.0, -0.105), (-0.150, 0.022, -0.082)), ((0.036, 0.0, -0.105), (0.150, 0.030, -0.082)), ((-0.036, -0.02, -0.118), (-0.118, -0.045, -0.100))):
        tube(bm, WHEEL, a, c, 0.0045, 0.0065, 0, seg)
    # the hood: a frame round the instruments, deep to the dash, open to the driver
    U, V, fw, fh, deep, out = FACE_W / 2, FACE_H / 2, 0.013, 0.012, 0.085, 0.024
    chamfer = 0.012
    def ring(du, dw, n):
        a, c = U + du, V + dw
        k = chamfer if du > 0 else chamfer * 0.6
        return [bm.verts.new(DIALS @ Vector((x, y, n))) for x, y in ((-a + k, c), (-a, c - k), (-a, -c + k), (-a + k, -c), (a - k, -c), (a, -c + k), (a, c - k), (a - k, c))]
    rows = [ring(fw, fh, -deep), ring(fw, fh, out - 0.004), ring(fw - 0.004, fh - 0.004, out), ring(0.002, 0.002, out), ring(0.0, 0.0, -0.001)]
    for r, (a, c) in enumerate(zip(rows, rows[1:])):
        for i in range(8):
            j = (i + 1) % 8
            bm.faces.new((a[i], a[j], c[j], c[i])).material_index = 1 if r in (1, 2) else 0
    o = mesh_object('high_column' if high else 'light_column', bm, mats, link)
    return o


def quad(bm, uvl, M, u, w, n, rect):
    vs = [bm.verts.new(M @ Vector((x, y, n))) for x, y in ((u[0], w[0]), (u[1], w[0]), (u[1], w[1]), (u[0], w[1]))]
    f = bm.faces.new(vs)
    x, y, rw, rh = rect
    for l, (a, b) in zip(f.loops, ((0, 1), (1, 1), (1, 0), (0, 0))):
        l[uvl].uv = ((x + a * rw) / ATLAS[0], 1 - (y + b * rh) / ATLAS[1])
    return f


def instruments(tree, material, link):
    """dash_face (the instruments and the plates of the dash), dash_live (the lamps and the clock), the 2 needles."""
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new('UVMap')
    quad(bm, uvl, DIALS, (-FACE_W / 2, FACE_W / 2), (-FACE_H / 2, FACE_H / 2), 0.0, RECTS['cluster'])
    px, py, pw, ph = RECTS['plain']
    for name, (x, z, w, h) in PLATES.items():
        hits = [tree.ray_cast(Vector((x + a * w / 2, 0.2, z + b * h / 2)), Vector((0, 1, 0)), 0.6) for a in (-1, 0, 1) for b in (-1, 0, 1)]
        assert all(q[0] for q in hits), name
        lo, hi = [min(q[0].y for q in hits if abs(q[0].z - (z + b * h / 2)) < 1e-3) for b in (-1, 1)]
        up = Vector((0, hi - lo, h)).normalized()
        n = Vector((1, 0, 0)).cross(up)                 # towards the driver
        c = Vector((x, (lo + hi) / 2, z))
        bulge = max((q[0] - c).dot(n) for q in hits)
        M = frame(c, n)
        t = max(0.0, bulge) + 0.005
        quad(bm, uvl, M, (-w / 2, w / 2), (-h / 2, h / 2), t, RECTS[name])
        cs = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
        for i in range(4):
            a, b = cs[i], cs[(i + 1) % 4]
            f = bm.faces.new([bm.verts.new(M @ Vector((*p, d))) for p, d in ((a, t), (a, t - 0.02), (b, t - 0.02), (b, t))])
            for l in f.loops:
                l[uvl].uv = ((px + pw / 2) / ATLAS[0], 1 - (py + ph / 2) / ATLAS[1])
            f.normal_update()
            if f.normal.dot(M.to_3x3() @ Vector((a[0] + b[0], a[1] + b[1], 0))) < 0:
                f.normal_flip()

    def finish(name, bm):
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(material)
        return link(bpy.data.objects.new(name, me))
    face = finish('dash_face', bm)
    face['rects'] = {k: list(v) for k, v in RECTS.items()}
    face['face'] = [FACE_W, FACE_H, DIAL_X, DIAL_R, *LIVE]
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new('UVMap')
    quad(bm, uvl, DIALS, (-LIVE[0] / 2, LIVE[0] / 2), (-LIVE[1] / 2, LIVE[1] / 2), 0.0012, (0, 0, *ATLAS))
    out = [face, finish('dash_live', bm)]
    axis = DIALS.to_3x3() @ Vector((0, 0, 1))
    for name, x in (('needle_tach', -DIAL_X), ('needle_speed', DIAL_X)):
        bm = bmesh.new()
        uvl = bm.loops.layers.uv.new('UVMap')
        spin = DIALS.to_3x3().to_4x4()
        k = 0.0018
        pts = [(-k, -0.013), (k, -0.013), (k * 0.5, 0.046), (-k * 0.5, 0.046)]
        f = [bm.faces.new([bm.verts.new(spin @ Vector((*p, 0.0045))) for p in pts])]
        cap = [(0.0062 * math.cos(math.pi * i / 5), 0.0062 * math.sin(math.pi * i / 5)) for i in range(10)]
        f.append(bm.faces.new([bm.verts.new(spin @ Vector((*p, 0.0060))) for p in cap]))
        for g, rect in zip(f, ('needle', 'plain')):
            rx, ry, rw, rh = RECTS[rect]
            for l in g.loops:
                l[uvl].uv = ((rx + rw / 2) / ATLAS[0], 1 - (ry + rh / 2) / ATLAS[1])
        o = finish(name, bm)
        o.location = DIALS @ Vector((x, 0, 0))
        o['axis'] = [axis.x, axis.z, -axis.y]
        out.append(o)
    return out


# ----------------------------------------------------------------------------- the colours of the cabin

CLOTH, TRIM, DARK, ROOF, RUBBER = (0.205, 0.180, 0.145), (0.225, 0.200, 0.163), (0.030, 0.030, 0.029), (0.36, 0.345, 0.31), (0.022, 0.022, 0.022)


def colour_cabin(m):
    """The material of the cabin gets the colours of the parts by their place (the source is grey everywhere): trim, cloth,
    black footwell and floor, a light roof lining. Less colour than the paint: the paint of a car leaves it alone."""
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    b = next(n for n in N if n.type == 'BSDF_PRINCIPLED')
    g = N.new('ShaderNodeNewGeometry')
    s = N.new('ShaderNodeSeparateXYZ')
    L.new(g.outputs['Position'], s.inputs[0])
    ax = N.new('ShaderNodeMath')
    ax.operation = 'ABSOLUTE'
    L.new(s.outputs['X'], ax.inputs[0])
    axis = {'x': ax.outputs[0], 'y': s.outputs['Y'], 'z': s.outputs['Z']}

    def inside(**lim):
        out = None
        for k, (lo, hi) in lim.items():
            for op, v in (('GREATER_THAN', lo), ('LESS_THAN', hi)):
                n = N.new('ShaderNodeMath')
                n.operation = op
                L.new(axis[k], n.inputs[0])
                n.inputs[1].default_value = v
                if out is None:
                    out = n.outputs[0]
                else:
                    p = N.new('ShaderNodeMath')
                    p.operation = 'MULTIPLY'
                    L.new(out, p.inputs[0])
                    L.new(n.outputs[0], p.inputs[1])
                    out = p.outputs[0]
        return out
    base = N.new('ShaderNodeRGB')
    base.outputs[0].default_value = (*DARK, 1)
    col = base.outputs[0]
    for c, lim in ((TRIM, dict(x=(0.56, 0.80), y=(-1.6, 0.62), z=(0.42, 0.98))),      # the doors
                   (CLOTH, dict(x=(0, 0.60), y=(-1.45, 0.22), z=(0.32, 1.02))),        # the seats
                   (TRIM, dict(x=(0, 0.80), y=(0.24, 0.90), z=(0.845, 1.12))),        # the dash
                   (TRIM, dict(x=(0, 0.135), y=(0.24, 0.55), z=(0.585, 0.85))),        # the console
                   (ROOF, dict(x=(0.50, 0.80), y=(-1.7, 0.90), z=(0.98, 1.5))),       # the pillars
                   (ROOF, dict(x=(0, 0.80), y=(-1.7, 0.62), z=(1.22, 1.5))),
                   (RUBBER, dict(x=(0, 0.80), y=(-1.6, 0.9), z=(0.0, 0.32)))):
        mx = N.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        L.new(inside(**lim), mx.inputs['Factor'])
        L.new(col, mx.inputs['A'])
        mx.inputs['B'].default_value = (*c, 1)
        col = mx.outputs['Result']
    for l in list(b.inputs['Base Color'].links):
        L.remove(l)
    L.new(col, b.inputs['Base Color'])
    for name, v in (('Roughness', 0.82), ('Metallic', 0.0)):
        for l in list(b.inputs[name].links):
            L.remove(l)
        b.inputs[name].default_value = v

"""Build the light fixtures, the wall switch and the stair panel (web/public/lights.glb).

Run headless (does not touch the house scene or the Blender preferences):
    /Applications/Blender.app/Contents/MacOS/Blender -b -P blender/build_lights.py

Environment switches for iteration:
    LIGHTS_FAST=1               256 px bakes with few samples
    LIGHTS_ONLY=chandelier,...  build and preview only these roots (comma list, with or without l_); no glb

Conventions (Blender, metres; the modelling code works in millimetres):
    ceiling fixtures   origin at the ceiling contact point, body toward -Z
    wall fixtures      (bulb_wall, switch, panel) origin on the wall plane, outward normal -Y, up +Z
                       (glTF: normal +Z, local +X = the viewer's right)
    street             origin at the pole base, arm toward -Y

Each root empty l_<kind> has the mesh children
    l_<kind>_body    opaque parts, one baked material l_<kind> (colour, ORM, normal)
    l_<kind>_glow    luminous parts, material l_<kind>_glow: Base Color = baked "off" map, Emission Color = baked
                     "on" map, Emission Strength 1, double sided (the two bulbs also have alpha, see glow_bulb)
    l_<kind>_glass   clear glass, shared material k16l_glass
    l_switch_key     (switch only) the rocker, material l_switch, origin on the rocking axis (local X)
    l_panel_door     (panel only) the two leaves, closed, material l_panel, origin on the hinge axis (local Z); baked
                     open (the closed leaves would shade the meters, the breakers and their own inner face)
    l_panel_mglass<n> (panel only) the glass of meter n (0..3), material k16l_glass

Outputs:
    blender/tex/lights/l_<kind>_color.jpg, _orm.png, _normal.png, _glow_color.jpg|png, _glow_emit.jpg
    web/public/lights.glb
    blender/previews/lights_<kind>.png (800 x 600, emission on)
"""
import bpy, bmesh, json, math, os, struct, time
import numpy as np
from mathutils import Vector, Matrix, geometry

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_P = os.path.join(ROOT, 'blender', 'build_props.py')
P = {'__file__': _P, '__name__': 'propsmod'}
exec(open(_P).read(), P)                      # bake pipeline and modelling helpers of the weapons

FAST = os.environ.get('LIGHTS_FAST') == '1'
ONLY = {s if s.startswith('l_') else 'l_' + s for s in filter(None, os.environ.get('LIGHTS_ONLY', '').split(','))}
TEX = os.path.join(ROOT, 'blender', 'tex', 'lights')
PREV, PUB, RAW = P['PREV'], P['PUB'], P['RAW']
os.makedirs(TEX, exist_ok=True)
P['FAST'], P['TEX'] = FAST, TEX               # bake() of the weapons reads both from its module

clear_scene, link, CLS, src_material, M, PARTS = (P[k] for k in ('clear_scene', 'link', 'CLS', 'src_material', 'M',
                                                                 'PARTS'))
box, ext = P['box'], P['ext']
join_parts, unwrap, bake, export_material, select_only, write_png, MM = (
    P[k] for k in ('join_parts', 'unwrap', 'bake', 'export_material', 'select_only', 'write_png', 'MM'))
hexlin, fillet, pixels, cycles_device = P['hexlin'], P['fillet'], P['pixels'], P['cycles_device']

CLS.update({
    'brass_aged':       dict(kind='metal', col='#8a6a2c', rough=0.42, metal=1.0),
    'enamel_white':     dict(kind='paint', col='#e9e4d4', rough=0.45),
    'enamel_ivory':     dict(kind='paint', col='#e3d9b8', rough=0.5),
    'carbolite':        dict(kind='polymer', col='#141312', rough=0.45, bump=0.08),
    'ceramic_red':      dict(kind='polymer', col='#7a2f22', rough=0.5, bump=0.05),
    'plastic_ivory':    dict(kind='polymer', col='#e2d9c2', rough=0.4, bump=0.04),
    'cord':             dict(kind='rubber', col='#3a342c', rough=0.9),
    'paint_panel':      dict(kind='paint', col='#7e8286', rough=0.55),
    'paint_panel_in':   dict(kind='paint', col='#b9b7a8', rough=0.6),
    'board_brown':      dict(kind='polymer', col='#6b4a2e', rough=0.7, bump=0.1),
    'dial_white':       dict(kind='paint', col='#e8e6dc', rough=0.5),
    'alu_cast':         dict(kind='metal', col='#9a9c98', rough=0.6, metal=0.8),
    'concrete_pole':    dict(kind='paint', col='#9b9a94', rough=0.9),
    'paint_grey':       dict(kind='paint', col='#8d9092', rough=0.5),
    # helpers of this file
    'plastic_key':      dict(kind='polymer', col='#e2d9c2', rough=0.4, bump=0.04),   # rocker: own slot, split off
    'paint_panel_back': dict(kind='paint', col='#8f9a86', rough=0.6),               # rear wall of the upper bay
    'paper_white':      dict(kind='rubber', col='#e6e3d6', rough=0.8),              # circuit sticker (on a leaf)
    'mark_red':         dict(kind='rubber', col='#b3261e', rough=0.6),              # mark on the meter disk
    'paint_leaf':       dict(kind='paint', col='#7e8286', rough=0.55),              # panel leaves: own slots, split off
    'paint_leaf_in':    dict(kind='paint', col='#b9b7a8', rough=0.6),
})
USED = ('brass_aged', 'enamel_white', 'enamel_ivory', 'carbolite', 'ceramic_red', 'plastic_ivory', 'cord',
        'paint_panel', 'paint_panel_in', 'board_brown', 'dial_white', 'alu_cast', 'concrete_pole', 'paint_grey',
        'plastic_key', 'paint_panel_back', 'paper_white', 'mark_red', 'wood_laminate', 'rubber', 'paint_leaf',
        'paint_leaf_in')
LEAF_SLOTS = ('src_paint_leaf', 'src_paint_leaf_in', 'src_paper_white')
BR, EW, CB, AL, PI = 'brass_aged', 'enamel_white', 'carbolite', 'alu_cast', 'plastic_ivory'
TMP = 'enamel_white'          # placeholder class of glow and glass parts (their material is replaced)
DN = (0, 0, -1)               # axis of the ceiling fixtures
OUT = (0, -1, 0)              # outward normal of the wall fixtures


def C(h):
    return hexlin(h)


# ----------------------------------------------------------------------------- node builder (object space, mm)

class NB:
    """Small expression builder over a shader node tree. x, y, z: object coordinates in millimetres."""

    def __init__(self, nt):
        self.nt, self.N = nt, nt.nodes
        tc = self.N.new('ShaderNodeTexCoord')
        sc = self.N.new('ShaderNodeVectorMath')
        sc.operation = 'SCALE'
        sc.inputs['Scale'].default_value = 1000.0
        nt.links.new(tc.outputs['Object'], sc.inputs[0])
        sep = self.N.new('ShaderNodeSeparateXYZ')
        nt.links.new(sc.outputs[0], sep.inputs[0])
        self.obj = tc.outputs['Object']
        self.x, self.y, self.z = sep.outputs[0], sep.outputs[1], sep.outputs[2]

    def put(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.nt.links.new(v, sock)
        else:
            sock.default_value = v

    def f(self, op, a, b=0.0, c=0.0, clamp=False):
        n = self.N.new('ShaderNodeMath')
        n.operation = op
        n.use_clamp = clamp
        for s, v in zip(n.inputs, (a, b, c)):
            self.put(s, v)
        return n.outputs[0]

    def add(self, a, b):
        return self.f('ADD', a, b)

    def sub(self, a, b):
        return self.f('SUBTRACT', a, b)

    def mul(self, a, b):
        return self.f('MULTIPLY', a, b)

    def div(self, a, b):
        return self.f('DIVIDE', a, b)

    def lt(self, a, b):
        return self.f('LESS_THAN', a, b)

    def gt(self, a, b):
        return self.f('GREATER_THAN', a, b)

    def inv(self, a):
        return self.f('SUBTRACT', 1.0, a)

    def ab(self, a):
        return self.f('ABSOLUTE', a)

    def hyp(self, a, b):
        return self.f('SQRT', self.add(self.mul(a, a), self.mul(b, b)))

    def ss(self, x, e0, e1):
        """smoothstep from e0 to e1 (e0 > e1 gives the falling edge)."""
        n = self.N.new('ShaderNodeMapRange')
        n.interpolation_type = 'SMOOTHSTEP'
        self.put(n.inputs[0], x)
        n.inputs[1].default_value = min(e0, e1)
        n.inputs[2].default_value = max(e0, e1)
        return n.outputs[0] if e0 < e1 else self.inv(n.outputs[0])

    def gauss(self, x, c, w):
        t = self.div(self.sub(x, c), w)
        return self.f('EXPONENT', self.mul(self.mul(t, t), -1.0))

    def mix(self, t, a, b, blend='MIX'):
        n = self.N.new('ShaderNodeMix')
        n.data_type = 'RGBA'
        n.blend_type = blend
        ins = [s for s in n.inputs if s.enabled]
        for s, v in zip(ins, (t, a, b)):
            self.put(s, v)
        return [s for s in n.outputs if s.enabled][0]

    def scale(self, col, k):
        return self.mix(1.0, col, k, 'MULTIPLY')

    def noise(self, scale, detail=2.0):
        n = self.N.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value = scale
        n.inputs['Detail'].default_value = detail
        self.nt.links.new(self.obj, n.inputs['Vector'])
        return n.outputs[0]

    def tri(self, u, period):
        return self.mul(self.ab(self.sub(self.f('FRACT', self.div(u, period)), 0.5)), 2.0)

    def prisms(self, u, v, period, depth):
        """Pressed prism grid of an acrylic diffuser: factor 1 - depth ... 1."""
        return self.f('MULTIPLY_ADD', self.f('MINIMUM', self.tri(u, period), self.tri(v, period)), depth, 1.0 - depth)


def patch_col(cls, fn):
    """Paint detail into the colour of a bake source class: fn(nb, col) -> col."""
    d = M[cls]
    d['col'] = fn(NB(d['mat'].node_tree), d['col'])


def paint_vents(g, col):
    """fluor_flat: six ventilation slots 4 x 25 mm in the left bar of the frame (pitch 35 mm)."""
    inx = g.mul(g.gt(g.x, -631.0), g.lt(g.x, -627.0))
    t = g.f('FRACT', g.div(g.add(g.y, 105.0), 35.0))
    iny = g.mul(g.lt(g.ab(g.sub(t, 0.5)), 12.5 / 35.0), g.lt(g.ab(g.y), 105.0))
    return g.mix(g.mul(g.mul(inx, iny), g.lt(g.z, -69.0)), col, C('#0b0b0a'))


def paint_schema(g, col):
    """panel: ruled circuit table of the sticker (the leaves are baked open: the sticker lies close to the YZ plane)."""
    m = g.f('MAXIMUM', g.lt(g.f('FRACT', g.div(g.z, 24.0)), 0.08), g.lt(g.f('FRACT', g.div(g.y, 37.0)), 0.06))
    return g.mix(g.mul(m, 0.8), col, C('#26262c'))


# ----------------------------------------------------------------------------- modelling helpers (mm)

def take():
    obs = list(PARTS)
    PARTS.clear()
    return obs


def mesh(name, verts, faces, cls, bev=0.0):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(v[0] * MM, v[1] * MM, v[2] * MM) for v in verts], [], faces)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-7)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(M[cls]['mat'])
    ob = link(bpy.data.objects.new(name, me))
    ob['bev'] = bev
    PARTS.append(ob)
    return ob


def rev(name, prof, cls, org=(0, 0, 0), axis=(0, 0, 1), seg=12, sx=1.0, sy=1.0, mod=None, a0=0.0):
    """Open profile [(t, r), ...] swept about `axis` through org; r = 0 gives a pole vertex.
    Angle 0 = local u (world X for the Z and Y axes). mod(i, k) -> (radius factor, dt) per profile point, segment."""
    w = Vector(axis).normalized()
    u = Vector((1, 0, 0)) if abs(w.x) < 0.9 else Vector((0, 1, 0))
    u = (u - w * u.dot(w)).normalized()
    v = w.cross(u)
    o = Vector(org)
    verts, rings = [], []
    for i, (t, r) in enumerate(prof):
        if r <= 1e-9:
            rings.append([len(verts)])
            verts.append(tuple(o + w * t))
            continue
        rg = []
        for k in range(seg):
            a = math.radians(a0) + 2 * math.pi * k / seg
            f, dt = mod(i, k) if mod else (1.0, 0.0)
            rg.append(len(verts))
            verts.append(tuple(o + w * (t + dt) + (u * (math.cos(a) * sx) + v * (math.sin(a) * sy)) * (r * f)))
        rings.append(rg)
    faces = []
    for A, B in zip(rings, rings[1:]):
        for k in range(seg):
            k2 = (k + 1) % seg
            if len(A) == 1 and len(B) > 1:
                faces.append((A[0], B[k], B[k2]))
            elif len(B) == 1 and len(A) > 1:
                faces.append((A[k], B[0], A[k2]))
            elif len(A) > 1:
                faces.append((A[k], B[k], B[k2], A[k2]))
    return mesh(name, verts, faces, cls)


def tube(name, path, r, cls, sides=6, caps=False, twist=0.0):
    """Polygon of `sides` swept along a 3D polyline (parallel transport frame)."""
    Q = [Vector(p) for p in path]
    n = len(Q)
    T = [(Q[min(i + 1, n - 1)] - Q[max(i - 1, 0)]).normalized() for i in range(n)]
    ref = Vector((0, 0, 1)) if abs(T[0].z) < 0.9 else Vector((1, 0, 0))
    nrm = (ref - T[0] * ref.dot(T[0])).normalized()
    verts, faces = [], []
    for i in range(n):
        nrm = (nrm - T[i] * nrm.dot(T[i])).normalized()
        bn = T[i].cross(nrm)
        for k in range(sides):
            a = 2 * math.pi * k / sides + twist * i / max(1, n - 1)
            verts.append(tuple(Q[i] + (nrm * math.cos(a) + bn * math.sin(a)) * r))
    for i in range(n - 1):
        for k in range(sides):
            k2 = (k + 1) % sides
            faces.append((i * sides + k, i * sides + k2, (i + 1) * sides + k2, (i + 1) * sides + k))
    if caps:
        faces.append(tuple(range(sides)))
        faces.append(tuple((n - 1) * sides + k for k in reversed(range(sides))))
    return mesh(name, verts, faces, cls)


def prism(name, pts, e0, e1, cls, plane='xz', holes=(), bev=0.0, r=0, seg=3):
    """Polygon (with holes) in a coordinate plane, extruded from e0 to e1 along the third axis."""
    loops = [fillet(pts, r, seg) if r else list(pts)] + [list(h) for h in holes]
    tris = geometry.tessellate_polygon([[(p[0], p[1], 0.0) for p in L] for L in loops])
    allp = [p for L in loops for p in L]
    n = len(allp)
    put = {'xz': lambda p, e: (p[0], e, p[1]), 'xy': lambda p, e: (p[0], p[1], e),
           'yz': lambda p, e: (e, p[0], p[1])}[plane]
    verts = [put(p, e0) for p in allp] + [put(p, e1) for p in allp]
    faces = [tuple(t) for t in tris] + [tuple(i + n for i in t) for t in tris]
    off = 0
    for L in loops:
        m = len(L)
        for i in range(m):
            a, b = off + i, off + (i + 1) % m
            faces.append((a, b, b + n, a + n))
        off += m
    return mesh(name, verts, faces, cls, bev)


def rect(x0, x1, z0, z1):
    return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]


def sheet(name, prof, x0, x1, cls):
    """Open (y, z) profile extruded along X: one-sided skin for the double-sided glow material."""
    n = len(prof)
    verts = [(x0, y, z) for y, z in prof] + [(x1, y, z) for y, z in prof]
    return mesh(name, verts, [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)], cls)


def quad(name, x0, x1, z0, z1, y, cls):
    """Rectangle in the plane y (faces the viewer of a wall fixture)."""
    return mesh(name, [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)], [(0, 1, 2, 3)], cls)


def xf(obs, mat):
    """mat: 4 x 4 in millimetres."""
    m = mat.copy()
    m.translation = m.translation * MM
    for ob in obs:
        ob.data.transform(m)


def spin_z(obs, pivot, deg):
    p = Vector(pivot)
    xf(obs, Matrix.Translation(p) @ Matrix.Rotation(math.radians(deg), 4, 'Z') @ Matrix.Translation(-p))


def cut(ob, n):
    """Delete the faces that look along n (hidden against a wall, a ceiling or another part)."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.normal_update()
    nv = Vector(n)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.normal.dot(nv) > 0.99], context='FACES')
    bm.to_mesh(ob.data)
    bm.free()
    return ob


def spline(pts, n):
    """Catmull-Rom curve through pts, n segments."""
    Q = [Vector(p) for p in pts]
    m = len(Q) - 1
    out = []
    for j in range(n + 1):
        t = j / n * m
        i = min(int(t), m - 1)
        u = t - i
        p0, p1, p2, p3 = Q[max(i - 1, 0)], Q[i], Q[i + 1], Q[min(i + 2, m)]
        out.append(tuple(0.5 * (2 * p1 + (p2 - p0) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u
                                + (3 * p1 - p0 - 3 * p2 + p3) * u ** 3)))
    return out


def fit_uv(ob, pad=0.006):
    """Stretch the packed islands to the whole texture (long fixtures leave most of a square map empty)."""
    uv = ob.data.uv_layers.active.data
    a = np.empty(len(uv) * 2, np.float32)
    uv.foreach_get('uv', a)
    a = a.reshape(-1, 2)
    lo, hi = a.min(0), a.max(0)
    a = pad + (a - lo) / np.maximum(hi - lo, 1e-6) * (1 - 2 * pad)
    uv.foreach_set('uv', a.astype(np.float32).ravel())


def unwrap_fit(ob, warp=None):
    """warp(x, y, z in mm) -> position used for the unwrap only (shrinks a part that would starve the others)."""
    me = ob.data
    if warp:
        keep = [v.co.copy() for v in me.vertices]
        for v in me.vertices:
            v.co = Vector(warp(*(v.co / MM))) * MM
    unwrap(ob)
    if warp:
        for v, c in zip(me.vertices, keep):
            v.co = c
    fit_uv(ob)


def reshade(ob, deg):
    """Sharp edges above `deg` (join_parts uses 35 degrees, too tight for 8 to 10 sided low-poly rounds).
    N-gons are split first: the glTF exporter cannot compute tangents for them."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    ngons = [f for f in bm.faces if len(f.verts) > 4]
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons)
    lim = math.radians(deg)
    for e in bm.edges:
        e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0) <= lim
    bm.to_mesh(ob.data)
    bm.free()
    wn = ob.modifiers.new('wn', 'WEIGHTED_NORMAL')
    wn.keep_sharp = True
    wn.mode = 'FACE_AREA'
    select_only([ob], ob)
    bpy.ops.object.convert(target='MESH')


# ----------------------------------------------------------------------------- incandescent bulb (shared)

def ribs(idx, k_in=0.93):
    """rev() modifier: every second segment of the listed profile points is drawn in (ribbed skirt)."""
    return lambda i, k: ((k_in if (i in idx and k % 2) else 1.0), 0.0)


BULB = [(0, 13), (11, 14.5), (27, 18.5), (44, 26), (59, 29.7), (71, 30), (84, 27), (94.5, 20), (102, 11), (105, 0)]
BULB_C = 69.0                 # centre of the globe and of the halo, measured from the socket mouth


def bulb_glass(mouth, axis, seg=12):
    """A60: diameter 60, length 105, neck diameter 28. Part of the glass group."""
    rev('bulb', BULB, TMP, mouth, axis, seg=seg)


def bulb_glow(mouth, axis, filament=True):
    """Glow group: glass stem 6 x 30, filament arc (wire 1.5, radius 9, 300 degrees), two supports, halo 40 x 55."""
    w = Vector(axis).normalized()
    u = Vector((1, 0, 0))
    v = w.cross(u)
    o = Vector(mouth)
    if filament:
        rev('stem', [(2, 3), (32, 3), (32, 0)], TMP, mouth, axis, seg=5)
        arc = [o + w * 37 + (u * math.cos(a) + v * math.sin(a)) * 9
               for a in (math.radians(30 + 300 * i / 8) for i in range(9))]
        tube('filament', arc, 0.75, TMP, sides=3)
        for e in (arc[0], arc[-1]):
            tube('support', [o + w * 31 + (e - o - w * 37).normalized() * 2, e], 0.6, TMP, sides=3)
    rev('halo', [(BULB_C - 27.5, 0), (BULB_C - 22, 12), (BULB_C - 11, 18.5), (BULB_C, 20), (BULB_C + 11, 18.5),
                 (BULB_C + 22, 12), (BULB_C + 27.5, 0)], TMP, mouth, axis, seg=8)


def glow_bulb(mouth, axis):
    """Off/on/alpha maps of a bare bulb. The halo is emission only, which an opaque surface cannot be: the maps
    carry alpha (halo 0.15, glass stem 0.5, wires 1) and the material is alpha blended."""
    a, m = Vector(axis).normalized(), Vector(mouth)

    def fn(g):
        dx, dy, dz = g.sub(g.x, m.x), g.sub(g.y, m.y), g.sub(g.z, m.z)
        s = g.add(g.add(g.mul(dx, a.x), g.mul(dy, a.y)), g.mul(dz, a.z))
        d2 = g.add(g.add(g.mul(dx, dx), g.mul(dy, dy)), g.mul(dz, dz))
        rho = g.f('SQRT', g.f('MAXIMUM', g.sub(d2, g.mul(s, s)), 0.0))
        es = g.div(g.sub(s, BULB_C), 27.5)
        er = g.div(rho, 20.0)
        halo = g.lt(g.add(g.mul(es, es), g.mul(er, er)), 1.15)
        stem = g.mul(g.lt(rho, 3.6), g.lt(s, 32.5))
        arc = g.gt(s, 36.0)
        off = g.mix(arc, C('#5c5a55'), C('#77736a'))
        off = g.mix(stem, off, C('#c9d2cf'))
        off = g.mix(halo, off, C('#dcdcd4'))
        on = g.mix(arc, C('#c97a2a'), C('#ffffff'))
        on = g.mix(stem, on, C('#8a5520'))
        on = g.mix(halo, on, g.mix(g.gauss(s, BULB_C, 24.0), C('#ff9a3c'), C('#ffd9a0')))
        alpha = g.f('MULTIPLY_ADD', stem, -0.5, 1.0)
        alpha = g.add(g.mul(alpha, g.inv(halo)), g.mul(halo, 0.15))
        return off, on, alpha
    return fn


def socket(org, axis, seg=12, dome=True):
    """Carbolite lamp holder 40 x 55 with a ribbed skirt; returns the mouth point. The red insulator closes it."""
    if dome:
        prof, idx = [(0, 5), (8, 19), (38, 20), (40, 24), (56, 24), (58, 15)], (3, 4)
    else:
        prof, idx = [(10, 0), (10, 21), (44, 21), (46, 24.5), (56, 24.5), (58, 15)], (3, 4)
    rev('socket', prof, CB, org, axis, seg=seg, mod=ribs(idx))
    rev('insulator', [(58.5, 15), (60, 11), (60, 0)], 'ceramic_red', org, axis, seg=8)
    return tuple(Vector(org) + Vector(axis).normalized() * 60)


# ----------------------------------------------------------------------------- fixtures

def build_chandelier():
    """Five-arm brass chandelier with tulip shades, pressed glass bowl and crystal drops (ref chandelier.png)."""
    rev('canopy', [(0, 55), (-14, 55), (-40, 42), (-55, 13), (-62, 6)], BR, seg=12)
    rev('stem', [(-60, 6), (-336, 6)], BR, seg=6)
    rev('hub', [(-334, 6), (-337, 30), (-353, 30), (-357, 8)], BR, seg=10)
    rev('stem_low', [(-356, 6), (-440, 6)], BR, seg=6)
    rev('finial', [(-438, 6), (-443, 15), (-457, 15), (-465, 5), (-470, 9), (-477, 7), (-481, 0)], BR, seg=8)
    arm = spline([(28, -345), (90, -346), (128, -382), (152, -419), (190, -416), (235, -388), (264, -345),
                  (270, -326)], 12)
    scroll = [(24, -338), (46, -318), (60, -290), (62, -262), (52, -244), (40, -248), (40, -258)]
    arms = [math.radians(90 + 72 * k) for k in range(5)]
    rims = [math.radians(round((90 + 72 * k + 36) / 22.5) * 22.5) for k in range(5)]     # on a petal of the bowl
    for k, a in enumerate(arms):
        c, s = math.cos(a), math.sin(a)
        tube(f'arm{k}', [(r * c, r * s, z) for r, z in arm], 7, BR, sides=6)
        org = (270 * c, 270 * s, 0)
        rev(f'cup{k}', [(-331, 8), (-323, 28), (-306, 35), (-301, 30)], BR, org, seg=8)
        rev(f'sleeve{k}', [(-302, 16), (-262, 16), (-262, 0)], BR, org, seg=8)
        tube(f'link{k}', [(165 * c, 165 * s, -427), (165 * c, 165 * s, -449)], 0.9, BR, sides=3)
        c, s = math.cos(rims[k]), math.sin(rims[k])
        tube(f'rimlink{k}', [(121 * c, 121 * s, -361), (121 * c, 121 * s, -383)], 0.9, BR, sides=3)
    for k in range(4):
        c, s = math.cos(math.radians(45 + 90 * k)), math.sin(math.radians(45 + 90 * k))
        tube(f'scroll{k}', [(r * c, r * s, z) for r, z in scroll], 3, BR, sides=4)
    body = take()
    shade = [(-300, 32), (-287, 44), (-265, 55), (-240, 59), (-214, 55), (-192, 46), (-178, 48), (-165, 56)]
    for k, a in enumerate(arms):
        rev(f'shade{k}', shade, TMP, (270 * math.cos(a), 270 * math.sin(a), 0), seg=12)
    glow = take()
    rev('baluster', [(-168, 7), (-180, 28), (-198, 35), (-216, 26), (-230, 11), (-250, 32), (-282, 45), (-310, 34),
                     (-330, 9)], TMP, seg=8)

    def scallop(i, k):          # 16 petals: every second of 32 segments is a valley
        return (1.0 - (0.0, 0.03, 0.05, 0.075)[i] * (k % 2), (0.0, 0.0, -2.0, -8.0)[i] * (k % 2))
    rev('bowl', [(-442, 12), (-425, 85), (-388, 113), (-360, 120)], TMP, seg=32, mod=scallop)
    for k, a in enumerate(arms):
        rev(f'drop{k}', [(0, 0), (-22, 6), (-70, 0)], TMP, (165 * math.cos(a), 165 * math.sin(a), -449), seg=6)
        rev(f'rimdrop{k}', [(0, 0), (-22, 6), (-70, 0)], TMP,
            (121 * math.cos(rims[k]), 121 * math.sin(rims[k]), -383), seg=6)
    glass = take()

    def glow_fn(g):
        low = g.ss(g.z, -255.0, -298.0)                      # 0 at the belly, 1 at the foot of the shade
        dust = g.mul(g.ss(g.noise(650.0, 3.0), 0.60, 0.68), g.f('MULTIPLY_ADD', low, 0.85, 0.15))
        off = g.mix(low, C('#d8cda6'), C('#a39062'))
        off = g.mix(g.mul(dust, 0.7), off, C('#3d3324'))
        core = g.gauss(g.z, -245.0, 46.0)
        on = g.scale(g.mix(core, C('#d2832a'), C('#fff1c6')), g.f('MULTIPLY_ADD', core, 0.5, 0.5))
        on = g.mix(g.mul(dust, 0.65), on, C('#3a2408'))
        return off, on
    return dict(body=body, glow=glow, glass=glass, glow_fn=glow_fn, smooth=dict(glass=30))


def build_fluor_wood():
    """Twin-tube fluorescent fixture with veneered end boards and an amber prismatic diffuser (ref fluor_wood.png)."""
    box('end_l', -625, -607, -117.5, 117.5, -115, 0, 'wood_laminate', bev=1.5)
    box('end_r', 607, 625, -117.5, 117.5, -115, 0, 'wood_laminate', bev=1.5)
    for s in (-1, 1):            # tray 1210 x 200 x 30: only its two rails show beside the diffuser
        mesh('tray', [(-607, s * 100, 0), (607, s * 100, 0), (607, s * 100, -30), (-607, s * 100, -30),
                      (607, s * 92, -30), (-607, s * 92, -30)], [(0, 1, 2, 3), (3, 2, 4, 5)], EW)
    body = take()
    prof = [(-95, -30), (-95, -75)]
    prof += [(-60 - 35 * math.cos(a), -75 - 35 * math.sin(a)) for a in (math.radians(22.5 * i) for i in (1, 2, 3))]
    prof += [(-60, -110), (60, -110)]
    prof += [(60 + 35 * math.sin(a), -75 - 35 * math.cos(a)) for a in (math.radians(22.5 * i) for i in (1, 2, 3))]
    prof += [(95, -75), (95, -30)]
    sheet('diffuser', prof, -607, 607, TMP)
    glow = take()

    def glow_fn(g):
        wall = g.ss(g.z, -104.0, -45.0)                      # 0 on the bottom, 1 at the top of the side walls
        grid = g.prisms(g.x, g.add(g.y, g.z), 11.0, 0.22)
        tubes = g.f('MINIMUM', g.add(g.gauss(g.y, -32.0, 30.0), g.gauss(g.y, 32.0, 30.0)), 1.0)
        lit = g.mul(g.mul(tubes, g.f('MULTIPLY_ADD', wall, -0.55, 1.0)), g.ss(g.ab(g.x), 640.0, 520.0))
        on = g.scale(g.mix(lit, C('#d9780c'), C('#ffe08a')), g.mul(g.f('MULTIPLY_ADD', lit, 0.45, 0.55), grid))
        off = g.scale(C('#bda56c'), g.mul(grid, g.f('MULTIPLY_ADD', g.noise(9.0, 3.0), 0.2, 0.86)))
        return off, on
    return dict(body=body, glow=glow, glow_fn=glow_fn)


def build_fluor_flat():
    """Flat fluorescent fixture: ivory tray, 12 mm frame, flat prismatic diffuser (ref fluor_flat.png)."""
    EI = 'enamel_ivory'
    cut(cut(box('tray', -635, 635, -150, 150, -58, 0, EI, bev=1.5), (0, 0, 1)), (0, 0, -1))
    prism('frame', [(-635, -150), (635, -150), (635, 150), (-635, 150)], -70, -58, EI, plane='xy',
          holes=[[(-623, -138), (623, -138), (623, 138), (-623, 138)]])
    body = take()
    mesh('diffuser', [(-620, -135, -68), (620, -135, -68), (620, 135, -68), (-620, 135, -68)], [(0, 1, 2, 3)], TMP)
    glow = take()

    def glow_fn(g):
        grid = g.prisms(g.x, g.y, 10.0, 0.2)
        strips = g.ss(g.ab(g.sub(g.ab(g.y), 55.0)), 27.0, 11.0)              # two strips 36 wide at y = +-55
        ends = g.ss(g.ab(g.x), 620.0, 560.0)                                # 60 mm of shade at both ends
        st = g.ss(g.hyp(g.sub(g.x, 250.0), g.sub(g.ab(g.y), 16.0)), 9.5, 12.0)   # starters, diameter 22
        lit = g.mul(strips, ends)
        on = g.scale(g.mix(lit, C('#aab08a'), C('#f8fae4')),
                     g.mul(g.mul(g.f('MULTIPLY_ADD', ends, 0.5, 0.5), g.f('MULTIPLY_ADD', st, 0.82, 0.18)), grid))
        off = g.scale(C('#cbccbd'), g.mul(grid, g.f('MULTIPLY_ADD', st, 0.3, 0.7)))
        return off, on
    return dict(body=body, glow=glow, glow_fn=glow_fn)


def build_bulb_wall():
    """Bare bulb in an angled carbolite wall holder (ref bulb.png). Globe centre 100 mm out, 75 mm up."""
    a = Vector((0, -1, 1)).normalized()
    org = Vector((0, -100, 75)) - a * (60 + BULB_C)          # rear of the holder
    rev('base', [(0, 43), (9, 43), (14, 39), (22, 30), (26, 0)], CB, axis=OUT, seg=16)
    mouth = socket(org, a, dome=False)
    body = take()
    bulb_glow(mouth, a)
    glow = take()
    bulb_glass(mouth, a)
    glass = take()
    return dict(body=body, glow=glow, glass=glass, glow_fn=glow_bulb(mouth, a))


def cord(z1, n=8):
    tube('cord', [(0, 0, -20 + (z1 + 20) * i / n) for i in range(n + 1)], 3.2, 'cord', sides=4, twist=5 * math.pi)


def build_bulb_ceiling():
    """Bare bulb on a twisted cord under a carbolite rose. Globe centre at z = -380."""
    rev('rose', [(0, 35), (9, 35), (18, 26), (22, 5)], CB, axis=DN, seg=10)
    z0 = -380 + BULB_C + 60                                  # top of the holder
    cord(z0 - 2)
    mouth = socket((0, 0, z0), DN)
    body = take()
    bulb_glow(mouth, DN)
    glow = take()
    bulb_glass(mouth, DN)
    glass = take()
    return dict(body=body, glow=glow, glass=glass, glow_fn=glow_bulb(mouth, DN))


def build_plafond():
    """'Tabletka': milk glass dome on a white ring, brass cap nut."""
    rev('ring', [(0, 142.5), (25, 142.5), (25, 128)], EW, axis=DN, seg=24)
    rev('nut', [(117, 9), (127, 9), (131, 5), (131, 0)], BR, axis=DN, seg=8)
    body = take()
    rev('dome', [(25, 130), (45, 126), (70, 112), (92, 88), (108, 56), (118, 22), (120, 0)], TMP, axis=DN, seg=24)
    glow = take()

    def glow_fn(g):
        r = g.hyp(g.x, g.y)
        dust = g.mul(g.gauss(r, 62.0, 16.0), g.f('MULTIPLY_ADD', g.noise(40.0, 3.0), 0.6, 0.4))    # ring of dust
        flies = g.mul(g.ss(g.noise(300.0, 2.0), 0.68, 0.72), g.ss(r, 80.0, 20.0))
        dirt = g.f('MAXIMUM', g.mul(dust, 0.45), g.mul(flies, 0.8))
        core = g.ss(r, 128.0, 18.0)
        on = g.scale(g.mix(core, C('#e79a3c'), C('#fff2d0')), g.f('MULTIPLY_ADD', core, 0.5, 0.5))
        on = g.mix(dirt, on, C('#4a3212'))
        off = g.mix(dirt, C('#e6e2d4'), C('#6e6450'))
        return off, on
    return dict(body=body, glow=glow, glow_fn=glow_fn)


def build_abazhur():
    """Silk lampshade with a fringe on eight brass ribs; bulb centre at z = -470."""
    rev('rose', [(0, 35), (9, 35), (18, 26), (22, 5)], CB, axis=DN, seg=10)
    z0 = -470 + BULB_C + 60
    cord(z0 - 2, 10)
    mouth = socket((0, 0, z0), DN, seg=10)
    sh = [(-300, 80), (-365, 107), (-430, 141), (-495, 180), (-560, 225)]
    for nm, (z, r) in (('ring_top', sh[0]), ('ring_low', sh[-1])):
        rev(nm, [(z + 2.5, r - 1), (z - 1.5, r - 3), (z - 1.5, r + 1), (z + 2.5, r - 1)], BR, seg=8)
    for k in range(8):
        c, s = math.cos(math.radians(45 * k)), math.sin(math.radians(45 * k))
        tube(f'rib{k}', [((r - 2.5) * c, (r - 2.5) * s, z) for z, r in sh], 2.0, BR, sides=3)
    for k in range(3):
        c, s = math.cos(math.radians(120 * k)), math.sin(math.radians(120 * k))
        tube(f'spoke{k}', [(6 * c, 6 * s, -300), (78 * c, 78 * s, -300)], 1.8, BR, sides=3)
    rev('gimbal', [(-292, 7), (-308, 7)], BR, seg=6)
    body = take()
    rev('shade', sh, TMP, seg=8)
    verts, faces = [], []
    for k in range(8):                                       # fringe 60 mm, two teeth per side (16 in all)
        A = Vector((225 * math.cos(math.radians(45 * k)), 225 * math.sin(math.radians(45 * k)), 0))
        B = Vector((225 * math.cos(math.radians(45 * k + 45)), 225 * math.sin(math.radians(45 * k + 45)), 0))
        Mid = (A + B) / 2
        n = len(verts)
        for q in (A, Mid, B):
            verts += [(q.x, q.y, -560), (q.x, q.y, -592)]
        for q in ((A + Mid) / 2, (Mid + B) / 2):
            verts.append((q.x, q.y, -620))
        faces += [(n, n + 2, n + 3, n + 1), (n + 2, n + 4, n + 5, n + 3), (n + 1, n + 3, n + 6), (n + 3, n + 5, n + 7)]
    mesh('fringe', verts, faces, TMP)
    bulb_glow(mouth, DN, filament=False)
    glow = take()
    bulb_glass(mouth, DN, seg=10)
    glass = take()

    def glow_fn(g):
        r = g.hyp(g.x, g.y)
        halo = g.lt(r, 45.0)
        pleat = g.f('MULTIPLY_ADD', g.ab(g.f('SINE', g.mul(g.f('ARCTAN2', g.y, g.x), 36.0))), 0.16, 0.84)
        weave = g.mul(pleat, g.f('MULTIPLY_ADD', g.noise(120.0, 3.0), 0.25, 0.87))
        fringe = g.ss(g.z, -556.0, -566.0)
        off = g.scale(g.mix(fringe, C('#c8662a'), C('#b8862e')), weave)
        belt = g.gauss(g.z, -470.0, 70.0)
        on = g.scale(g.mix(belt, C('#a8300a'), C('#ffb44e')), g.mul(g.f('MULTIPLY_ADD', belt, 0.55, 0.45), weave))
        on = g.scale(on, g.f('MULTIPLY_ADD', fringe, -0.45, 1.0))
        return g.mix(halo, off, C('#d8d8d0')), g.mix(halo, on, C('#fff1c8'))
    return dict(body=body, glow=glow, glass=glass, glow_fn=glow_fn, smooth=dict(glow=30))


def build_bulkhead():
    """Oval cast bulkhead light with a wire guard, for the soffit of the entrance canopy."""
    k = 120.0 / 220.0
    rev('base', [(0, 110), (26, 110), (35, 101), (35, 92)], AL, axis=DN, seg=20, sy=k)
    for sx in (-1, 1):
        rev('screw', [(35, 5), (38, 5), (38, 0)], AL, (sx * 101, 0, 0), DN, seg=6)

    def arc(along_x, off):
        """Guard rod 3 mm above the cap: the ellipse section at y = off (along X) or x = off (along Y)."""
        f = math.sqrt(max(0.0, 1 - (off / (47.5 if along_x else 95.0)) ** 2))
        h, t = (95.0 if along_x else 47.5) * f + 3, 60.0 * f + 3
        pts = [(h * math.cos(a), -35 - t * math.sin(a)) for a in (math.pi * i / 6 for i in range(7))]
        return [(p, off, z) if along_x else (off, p, z) for p, z in pts]
    for i, y in enumerate((-17, 17)):
        tube(f'rod_x{i}', arc(True, y), 2.0, AL, sides=3)
    for i, x in enumerate((-48, 0, 48)):
        tube(f'rod_y{i}', arc(False, x), 2.0, AL, sides=3)
    body = take()
    rev('cap', [(35, 95), (53, 90), (73, 73), (88, 44), (95, 0)], TMP, axis=DN, seg=16, sy=0.5)
    glow = take()

    def glow_fn(g):
        e = g.hyp(g.div(g.x, 95.0), g.div(g.y, 47.5))
        core = g.ss(e, 1.0, 0.15)
        dirt = g.mul(g.ss(g.noise(160.0, 3.0), 0.55, 0.7), g.ss(g.z, -80.0, -40.0))
        on = g.scale(g.mix(core, C('#e59a3e'), C('#fff0cc')), g.f('MULTIPLY_ADD', core, 0.5, 0.5))
        return g.mix(g.mul(dirt, 0.5), C('#dcd8c8'), C('#5e5646')), g.mix(g.mul(dirt, 0.5), on, C('#4a3212'))
    return dict(body=body, glow=glow, glow_fn=glow_fn)


def build_street():
    """RKU street light on an octagonal concrete pole. Bowl centre 1.45 m out, 7.15 m up."""
    PG = 'paint_grey'
    rev('pole', [(0, 130), (7000, 85), (7000, 0)], 'concrete_pole', seg=8, a0=22.5)
    rev('clamp', [(6845, 86), (6845, 97), (6955, 96), (6955, 85)], PG, seg=8, a0=22.5)
    t = math.radians(15)
    d = Vector((0, -math.cos(t), math.sin(t)))               # arm: 15 degrees above the horizontal
    p0 = Vector((0, 0, 6900))
    tube('arm', [p0, p0 + d * 1085], 24, PG, sides=8)
    tube('strut', [(0, -80, 6560), tuple(p0 + d * 560)], 13, PG, sides=6)
    fixed = take()
    side = [(0, -52), (0, 52), (-70, 84), (-340, 90), (-540, 66), (-620, 20), (-620, -64), (-300, -76), (-40, -76)]

    def taper(v):
        x, y, z = v
        f = 0.42 + 0.58 * (-y / 180.0) if y > -180 else (1.0 if y > -470 else 1.0 - 0.3 * (-(y + 470) / 150.0))
        return (x * f, y, z)
    ext('housing', side, -150, 150, PG, bev=5, taper=taper)                       # 620 x 300 x 180 with the hump
    ell = dict(axis=DN, seg=12, sy=190.0 / 120.0)
    rev('bezel', [(-4, 129), (8, 129), (8, 119)], AL, (0, -420, -76), **ell)
    head = take()
    rev('bowl', [(0, 120), (50, 110), (90, 72), (110, 0)], TMP, (0, -420, -76), **ell)   # 380 x 240 x 110
    bowl = take()
    place = Matrix.Translation(p0 + d * (1010 / math.cos(t))) @ Matrix.Rotation(-t, 4, 'X')
    xf(head + bowl, place)
    c = place @ Vector((0, -420, -126))

    def glow_fn(g):
        dist = g.f('SQRT', g.add(g.add(g.mul(g.x, g.x), g.f('POWER', g.sub(g.y, c.y), 2.0)),
                                 g.f('POWER', g.sub(g.z, c.z), 2.0)))
        core = g.ss(dist, 215.0, 70.0)
        ribs_ = g.f('MULTIPLY_ADD', g.tri(g.x, 16.0), 0.22, 0.78)
        on = g.scale(g.mix(core, C('#f08a1c'), C('#fff1c8')), g.mul(g.f('MULTIPLY_ADD', core, 0.5, 0.5), ribs_))
        return g.scale(C('#b9bdb5'), ribs_), on
    return dict(body=fixed + head, glow=bowl, glow_fn=glow_fn, smooth=dict(body=40),
                uv_warp=lambda x, y, z: (x, y, 6800 - (6800 - z) * 0.12) if z < 6800 else (x, y, z))


def build_switch():
    """Surface rocker switch: plate 82 x 82 x 9, frame 58 x 58 x 13, rocker 34 x 50 x 8 on the axis y = -13, z = 0."""
    prism('plate', rect(-41, 41, -41, 41), -9, 0, PI, r=6)
    prism('frame', rect(-29, 29, -29, 29), -13, -9, PI, holes=[rect(-18, 18, -26, 26)])
    body = take()
    box('key', -17, 17, -17, -9, -25, 25, 'plastic_key', bev=1.0)
    key = take()
    return dict(body=body, key=key, pivot=(0, -13, 0))


def build_panel():
    """Stair landing distribution panel 740 x 920 x 110 (ref panel.png): left part with breakers above and four
    meters below behind two leaves on the left edge (baked open 100 degrees, exported closed; the game swings them),
    closed right door, cable upward."""
    PP, PIN, DW = 'paint_panel', 'paint_panel_in', 'dial_white'
    W, H, D = 370, 460, 110
    box('top', -W, W, -D, 0, H - 3, H, PP, bev=0)
    box('bottom', -W, W, -D, 0, -H, -H + 3, PP, bev=0)
    box('left', -W, -W + 3, -D, 0, -H, H, PP, bev=0)
    box('right', W - 3, W, -D, 0, -H, H, PP, bev=0)
    box('divider', 78, 81, -D + 2, -3, -H + 3, H - 3, PP, bev=0)
    box('shelf', -W + 3, 78, -D + 2, -3, 88.5, 91.5, PP, bev=0)
    box('flange_l', -W, -W + 30, -D, -D + 3, -H, H, PP, bev=0)                   # 30 mm flange of the open part
    box('flange_t', -W + 30, 81, -D, -D + 3, H - 30, H, PP, bev=0)
    box('flange_b', -W + 30, 81, -D, -D + 3, -H, -H + 30, PP, bev=0)
    box('flange_m', -W + 30, 81, -D, -D + 3, 75, 105, PP, bev=0)
    cut(box('door', 82, W - 4, -D, -D + 3, -H + 4, H - 4, PP, bev=0.8), (0, 1, 0))   # closed right part
    rev('lock', [(0, 9), (3, 9), (3, 0)], AL, (108, -D, 0), OUT, seg=8)
    box('keyhole', 106.5, 109.5, -D - 3.4, -D - 2.6, -5, 5, CB, bev=0)
    for z in (-300, 300):
        tube('door_hinge', [(W + 1, -D - 2, z - 25), (W + 1, -D - 2, z + 25)], 5, PP, sides=6, caps=True)

    # upper bay (z 90 ... 430): grey-green rear wall, fuse block, three breakers, three packet switches
    quad('bay_back', -W + 3, 78, 91.5, H - 3, -6, 'paint_panel_back')
    box('fuse', -300, -235, -46, -6, 322, 408, PI, bev=0)
    for z in (345, 385):
        rev('fuse_cap', [(0, 13), (12, 12), (12, 0)], CB, (-267.5, -46, z), OUT, seg=8)
    BX = (-160, -90, -20)
    for i, x in enumerate(BX):                                                   # breakers 45 x 80 x 60
        box(f'breaker{i}', x - 22.5, x + 22.5, -66, -6, 325, 405, CB, bev=1.5)
        box(f'lever{i}', x - 5, x + 5, -78, -66, 356, 374, PI, bev=0)
        quad(f'label{i}', x - 16, x + 16, 384, 398, -66.4, DW)
    SX = (-265, -140, -15)
    for i, x in enumerate(SX):                                                   # packet switches, knob 45
        org = (x, -6, 205)
        rev(f'packet{i}', [(0, 35), (22, 35), (26, 31), (26, 22.5)], CB, org, OUT, seg=10)
        rev(f'knob{i}', [(26, 22.5), (44, 20.5), (46, 0)], CB, org, OUT, seg=10)
        box(f'handle{i}', x - 6, x + 36, -60, -52, 199, 211, CB, bev=0)
        xf([PARTS[-1]], Matrix.Translation((x, 0, 205)) @ Matrix.Rotation(math.radians(35 + 50 * i), 4, 'Y')
           @ Matrix.Translation((-x, 0, -205)))

    def wire(name, pts, cls):
        tube(name, pts, 2.5, cls, sides=4)
    # harness of eight 5 mm wires: from the devices to a column at the divider, down through the shelf
    src = [(BX[0], 322), (BX[1], 322), (BX[2], 322), (-282, 320), (-253, 320), (SX[0], 168), (SX[1], 168), (SX[2], 168)]
    for k, (x, z) in enumerate(src):
        xb, zr = 26 + 6.2 * k, (296 - 5.5 * k if z > 300 else 150 - 5.5 * k)
        wire(f'harness{k}', [(x, -24, z), (x, -12, zr), (xb, -10 - 5 * (k % 2), zr),
                             (xb, -10 - 5 * (k % 2), -40 - 44 * k)], PI if k % 3 else 'cord')

    # lower bay (z -430 ... 90): brown board, four meters 2 x 2
    quad('board', -W + 3, 78, -H + 3, 88.5, -12, 'board_brown')
    box('strip', 20, 70, -22, -12, -400, -330, 'paint_panel_back', bev=0)
    meters = []

    def meter(n, cx, zt):
        box(f'm{n}_base', cx - 65, cx + 65, -57, -12, zt - 160, zt, CB, bev=2.0)        # 130 x 160 x 45
        zc = zt - 72
        org = (cx, -45, zc)
        rev(f'm{n}_head', [(0, 62.5), (40, 62.5)], CB, org, OUT, seg=16)                # head 125 x 55
        rev(f'm{n}_rim', [(40, 63.5), (50, 62), (55, 56), (53, 51.5)], AL, org, OUT, seg=16)
        rev(f'm{n}_dial', [(47, 51.5), (47, 0)], DW, org, OUT, seg=16)
        y = -45 - 47.5
        quad(f'm{n}_window', cx - 24, cx + 24, zc + 13, zc + 28, y, CB)                 # register window
        quad(f'm{n}_slot', cx - 31, cx + 31, zc - 23, zc - 15, y, AL)                   # edge of the disk
        quad(f'm{n}_mark', cx - 5, cx + 5, zc - 23, zc - 15, y - 0.3, 'mark_red')
        quad(f'm{n}_plate', cx - 20, cx + 20, zc - 44, zc - 33, y, CB)                  # rating plate
        box(f'm{n}_term', cx - 55, cx + 55, -47, -12, zt - 205, zt - 160, CB, bev=0)    # terminal cover 110 x 45 x 35
        for sx in (-36, 36):
            rev(f'm{n}_screw', [(0, 5), (2.5, 5), (2.5, 0)], AL, (cx + sx, -47, zt - 182), OUT, seg=6)
        for j in range(3):                                                             # wires to the column
            xw, zw, xb = cx - 30 + 30 * j, zt - 205, 30 + 9 * (n % 2) + 6 * j
            wire(f'm{n}_wire{j}', [(xw, -30, zw + 4), (xw, -18, zw - 10 - 5 * j), (xb, -16, zw - 10 - 5 * j),
                                   (xb, -15, zw + 70)], PI if (j + n) % 3 else 'cord')
        meters.append(org)
    for n, (cx, zt) in enumerate(((-255, 52), (-110, 52), (-255, -178), (-110, -178))):
        meter(n, cx, zt)

    # two leaves on the hinge line x = -370, built closed and swung 100 degrees out for the bake (the knuckles of the
    # hinges stay with the body)
    leaves = []
    for nm, z0, z1, holes in (('leaf_up', 93, 428, []),                                 # 440 x 335
                              ('leaf_low', -428, 87, [rect(-160, -70, -52, 8), rect(-160, -70, -282, -222)])):
        n0 = len(PARTS)
        prism(nm + '_out', rect(-W, -W + 440, z0, z1), -D - 3, -D - 1.5, 'paint_leaf', holes=holes)
        prism(nm + '_in', rect(-W, -W + 440, z0, z1), -D - 1.5, -D, 'paint_leaf_in', holes=holes)
        if not holes:
            box('sticker', -270, -100, -D, -D + 0.6, 190, 400, 'paper_white', bev=0)
        leaves += PARTS[n0:]
        for z in (z0 + 60, z1 - 60):
            tube(nm + '_hinge', [(-W - 2, -D - 3, z - 22), (-W - 2, -D - 3, z + 22)], 5, PP, sides=6, caps=True)
    spin_z(leaves, (-W, -D - 1.5, 0), -100)

    # feed cable 8 mm up the wall with two clips
    tube('cable', [(-200, -5, H - 2), (-200, -5, 800)], 4, 'rubber', sides=6, caps=True)
    for z in (560, 720):
        box('clip', -214, -186, -10.5, 0, z - 6, z + 6, AL, bev=0)
    body = take()
    glasses = {}
    for i, org in enumerate(meters):           # one object for each meter: a shot breaks one glass
        rev(f'm{i}_glass', [(53, 51.5), (57, 38), (58.5, 0)], TMP, org, OUT, seg=16)
        glasses[f'mglass{i}'] = take()
    return dict(body=body, door_slots=LEAF_SLOTS, door_pivot=(-W, -D - 1.5, 0), door_open=-100, glasses=glasses)


#            kind            builder             bake px  triangle budget
FIXTURES = [('chandelier',   build_chandelier,   1024,    3000),
            ('fluor_wood',   build_fluor_wood,   512,     350),
            ('fluor_flat',   build_fluor_flat,   512,     300),
            ('bulb_wall',    build_bulb_wall,    256,     700),
            ('bulb_ceiling', build_bulb_ceiling, 256,     700),
            ('plafond',      build_plafond,      256,     500),
            ('abazhur',      build_abazhur,      512,     1200),
            ('bulkhead',     build_bulkhead,     256,     600),
            ('street',       build_street,       512,     900),
            ('switch',       build_switch,       256,     250),
            ('panel',        build_panel,        1024,    3500)]


# ----------------------------------------------------------------------------- bake and materials

def glass_material():
    m = bpy.data.materials.get('k16l_glass')
    if m:
        return m
    m = bpy.data.materials.new('k16l_glass')
    m.use_nodes = True
    bsdf = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    bsdf.inputs['Base Color'].default_value = hexlin('#dfe6e4')
    bsdf.inputs['Roughness'].default_value = 0.05
    bsdf.inputs['Alpha'].default_value = 0.3
    blended(m)
    return m


def blended(m):
    m.use_backface_culling = False
    for attr, val in (('surface_render_method', 'BLENDED'), ('blend_method', 'BLEND')):
        try:
            setattr(m, attr, val)
        except (AttributeError, TypeError):
            pass


def bake_glow(ob, root, fn, res):
    """EMIT bakes of the procedural off / on (/ alpha) maps of a glow mesh; returns the image paths."""
    m = bpy.data.materials.new('src_' + root + '_glow')
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    emit = nt.nodes.new('ShaderNodeEmission')
    emit.inputs['Strength'].default_value = 1.0
    nt.links.new(emit.outputs[0], out.inputs['Surface'])
    tgt = nt.nodes.new('ShaderNodeTexImage')
    socks = fn(NB(nt))
    ob.data.materials.clear()
    ob.data.materials.append(m)
    for p in ob.data.polygons:
        p.material_index = 0
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = cycles_device()
    sc.cycles.samples = 4 if FAST else 16
    sc.render.bake.margin = max(4, res // 256)
    sc.render.bake.margin_type = 'EXTEND'
    sc.render.bake.use_clear = True
    sc.render.bake.target = 'IMAGE_TEXTURES'
    for o in sc.objects:
        o.hide_render = o is not ob
    select_only([ob], ob)
    imgs = []
    for i, sock in enumerate(socks):
        for l in list(emit.inputs['Color'].links):
            nt.links.remove(l)
        nt.links.new(sock, emit.inputs['Color'])
        img = bpy.data.images.new(f'{root}_glow{i}', res, res, alpha=False)
        if i == 2:
            img.colorspace_settings.name = 'Non-Color'
        tgt.image = img
        nt.nodes.active = tgt
        bpy.ops.object.bake(type='EMIT')
        imgs.append(img)
    for o in sc.objects:
        o.hide_render = False
    paths = dict(emit=os.path.join(TEX, f'{root}_glow_emit.jpg'))
    if len(imgs) == 3:          # colour with alpha: PNG (the glTF exporter keeps images with alpha as PNG)
        paths['col'] = os.path.join(TEX, f'{root}_glow_color.png')
        write_png(paths['col'], np.dstack([pixels(imgs[0])[..., :3], pixels(imgs[2])[..., 0]]), noncolor=False)
    else:
        paths['col'] = os.path.join(TEX, f'{root}_glow_color.jpg')
    for img, key in zip(imgs, ('col', 'emit')):
        if paths[key].endswith('.jpg'):
            img.filepath_raw = paths[key]
            img.file_format = 'JPEG'
            img.save(quality=90)
    for img in imgs:
        bpy.data.images.remove(img)
    bpy.data.materials.remove(m)
    print(f'  bake {root} glow {res}px', flush=True)
    return paths


def glow_material(root, paths):
    m = bpy.data.materials.new(root + '_glow')
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    col = nt.nodes.new('ShaderNodeTexImage')
    col.image = bpy.data.images.load(paths['col'])
    col.location = (-700, 300)
    em = nt.nodes.new('ShaderNodeTexImage')
    em.image = bpy.data.images.load(paths['emit'])
    em.location = (-700, 0)
    nt.links.new(col.outputs['Color'], bsdf.inputs['Base Color'])
    nt.links.new(em.outputs['Color'], bsdf.inputs['Emission Color'])
    bsdf.inputs['Emission Strength'].default_value = 1.0
    bsdf.inputs['Roughness'].default_value = 0.35
    m.use_backface_culling = False
    if paths['col'].endswith('.png'):
        nt.links.new(col.outputs['Alpha'], bsdf.inputs['Alpha'])
        blended(m)
    return m


def split_faces(ob, slot_names, name):
    """Move the faces of the material slots `slot_names` into a new object."""
    idx = {i for i, m in enumerate(ob.data.materials) if m.name in slot_names}
    select_only([ob], ob)
    bpy.context.tool_settings.mesh_select_mode = (False, False, True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='DESELECT')
    bpy.ops.object.mode_set(mode='OBJECT')
    for p in ob.data.polygons:
        p.select = p.material_index in idx
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.separate(type='SELECTED')
    bpy.ops.object.mode_set(mode='OBJECT')
    new = next(o for o in bpy.context.selected_objects if o is not ob)
    new.name = name
    new.data.name = name
    return new


def set_material(ob, mat):
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    for p in ob.data.polygons:
        p.material_index = 0


def group(name, parts, deg):
    PARTS[:] = parts
    ob = join_parts(name)
    reshade(ob, deg)
    return ob


def make_fixture(root, fn, res):
    t0 = time.time()
    spec = fn()
    res = 256 if FAST else res
    smooth = spec.get('smooth', {})
    rob = link(bpy.data.objects.new(root, None))
    rob.empty_display_size = 0.05
    body = group(root + '_body', spec['body'] + spec.get('key', []), smooth.get('body', 62))
    unwrap_fit(body, spec.get('uv_warp'))
    mat = export_material(root, bake(body, root, res))
    obs = dict(body=body)
    if 'key' in spec:                # the rocker shares the texture of the body; its origin is the rocking axis
        key = split_faces(body, ('src_plastic_key',), root + '_key')
        piv = Vector(spec['pivot']) * MM
        key.data.transform(Matrix.Translation(-piv))
        key.location = piv
        set_material(key, mat)
        obs['key'] = key
    if 'door_slots' in spec:         # the leaves of the panel share the texture of the body; origin on the hinge axis
        door = split_faces(body, spec['door_slots'], root + '_door')
        piv = Vector(spec['door_pivot']) * MM
        door.data.transform(Matrix.Rotation(math.radians(-spec['door_open']), 4, 'Z') @ Matrix.Translation(-piv))
        door.location = piv
        set_material(door, mat)
        obs['door'] = door
    set_material(body, mat)
    if spec.get('glow'):
        glow = group(root + '_glow', spec['glow'], smooth.get('glow', 62))
        unwrap_fit(glow)
        set_material(glow, glow_material(root, bake_glow(glow, root, spec['glow_fn'], res)))
        obs['glow'] = glow
    if spec.get('glass'):
        glass = group(root + '_glass', spec['glass'], smooth.get('glass', 62))
        unwrap(glass)
        set_material(glass, glass_material())
        obs['glass'] = glass
    for nm, parts in spec.get('glasses', {}).items():
        glass = group(f'{root}_{nm}', parts, smooth.get('glass', 62))
        unwrap(glass)
        set_material(glass, glass_material())
        obs[nm] = glass
    for ob in obs.values():
        ob.parent = rob
    tris = {k: sum(len(p.vertices) - 2 for p in ob.data.polygons) for k, ob in obs.items()}
    return dict(root=rob, obs=obs, tris=tris, spec=spec, time=time.time() - t0)


# ----------------------------------------------------------------------------- previews

#        kind: (view direction centre -> camera, backdrop, colour of the backdrop, lamp (position m, colour, power W))
VIEWS = {
    'chandelier':   ((0.42, -0.83, -0.36), 'ceiling', '#d9d4c6', ((0, 0, -0.25), '#ffb469', 9)),
    'fluor_wood':   ((0.50, -0.62, -0.60), 'ceiling', '#d9d4c6', ((0, 0, -0.13), '#ffc266', 8)),
    'fluor_flat':   ((0.50, -0.62, -0.60), 'ceiling', '#d9d4c6', ((0, 0, -0.09), '#f2f3d6', 8)),
    'bulb_wall':    ((0.55, -0.75, -0.25), 'wall', '#9a8f7c', ((0, -0.10, 0.075), '#ffb469', 1)),
    'bulb_ceiling': ((0.62, -0.70, -0.30), 'ceiling', '#d9d4c6', ((0, 0, -0.38), '#ffb469', 4)),
    'plafond':      ((0.62, -0.70, -0.45), 'ceiling', '#d9d4c6', ((0, 0, -0.10), '#ffc98a', 3)),
    'abazhur':      ((0.62, -0.70, -0.28), 'ceiling', '#d9d4c6', ((0, 0, -0.47), '#ff9a4d', 5)),
    'bulkhead':     ((0.55, -0.65, -0.50), 'ceiling', '#a8a69e', ((0, 0, -0.06), '#ffc98a', 2)),
    'street':       ((0.80, -0.55, 0.06), 'ground', '#4a4a48', ((0, -1.45, 7.15), '#ffb057', 400)),
    'switch':       ((0.45, -0.85, 0.20), 'wall', '#8fae98', None),
    'panel':        ((0.42, -0.90, 0.10), 'wall', '#8fae98', None),
}


def render_previews(results):
    sc = bpy.context.scene
    try:
        sc.render.engine = 'BLENDER_EEVEE'
    except TypeError:
        sc.render.engine = 'BLENDER_EEVEE_NEXT'
    sc.eevee.taa_render_samples = 32
    sc.render.resolution_x, sc.render.resolution_y = 800, 600
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'PNG'
    sc.render.film_transparent = False
    sc.view_settings.view_transform = 'Standard'
    w = sc.world
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == 'BACKGROUND')
    bg.inputs['Color'].default_value = (0.08, 0.085, 0.1, 1)
    bg.inputs['Strength'].default_value = 1.0
    cam = link(bpy.data.objects.new('cam', bpy.data.cameras.new('cam')))
    cam.data.lens, cam.data.sensor_width, cam.data.sensor_fit = 50, 36, 'HORIZONTAL'
    sc.camera = cam
    tx, ty = 18 / 50, 18 / 50 * 600 / 800
    wall = bpy.data.materials.new('preview_backdrop')
    wall.use_nodes = True
    wbsdf = next(n for n in wall.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    wbsdf.inputs['Roughness'].default_value = 0.9
    for r in results:
        kind = r['root'].name[2:]
        view, backdrop, bcol, lamp = VIEWS[kind]
        mine = set(r['obs'].values())
        for o in sc.objects:
            if o.type == 'MESH':
                o.hide_render = o not in mine
        pts = [o.matrix_world @ Vector(c) for o in mine for c in o.bound_box]
        lo = Vector([min(p[i] for p in pts) for i in range(3)])
        hi = Vector([max(p[i] for p in pts) for i in range(3)])
        c = (lo + hi) / 2
        d = Vector(view).normalized()
        q = (-d).to_track_quat('-Z', 'Y')
        right, up = q @ Vector((1, 0, 0)), q @ Vector((0, 1, 0))
        dist = 1.08 * max(max(abs((p - c).dot(right)) / tx, abs((p - c).dot(up)) / ty) + (p - c).dot(d) for p in pts)
        cam.location = c + d * dist
        cam.rotation_euler = q.to_euler()
        cam.data.clip_start, cam.data.clip_end = 0.01, 100
        size = max(hi - lo)
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=max(3.0, 4 * size))
        me = bpy.data.meshes.new('preview_backdrop')
        bm.to_mesh(me)
        bm.free()
        plane = link(bpy.data.objects.new('preview_backdrop', me))
        me.materials.append(wall)
        wbsdf.inputs['Base Color'].default_value = hexlin(bcol)
        if backdrop == 'wall':
            plane.rotation_euler = (math.pi / 2, 0, 0)
            plane.location = (0, 0.002, 0)
        else:
            plane.location = (0, 0, 0.002 if backdrop == 'ceiling' else -0.002)
        tmp = [plane]
        for nm, off, pw in (('key', right * 0.7 + up * 0.5 + d * 0.9, 22),
                            ('fill', right * -0.9 + up * -0.2 + d * 0.7, 7)):
            ld = bpy.data.lights.new(nm, 'AREA')
            ld.size = dist * 0.5
            ld.energy = pw * dist * dist
            lo_ = link(bpy.data.objects.new(nm, ld))
            lo_.location = c + off * dist
            lo_.rotation_euler = (c - lo_.location).to_track_quat('-Z', 'Y').to_euler()
            tmp.append(lo_)
        if lamp:                 # the light of the lit fixture on its surroundings (no shadow: it sits inside)
            ld = bpy.data.lights.new('lamp', 'POINT')
            ld.energy, ld.color, ld.use_shadow, ld.specular_factor = lamp[2], hexlin(lamp[1])[:3], False, 0.0
            lo_ = link(bpy.data.objects.new('lamp', ld))
            lo_.location = lamp[0]
            only = bpy.data.collections.new('preview_lit')     # it lights the backdrop only
            only.objects.link(plane)
            lo_.light_linking.receiver_collection = only
            tmp.append(lo_)
        sc.render.filepath = os.path.join(PREV, f'lights_{kind}.png')
        bpy.ops.render.render(write_still=True)
        print('  preview', sc.render.filepath, flush=True)
        for o in tmp:
            data = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            (bpy.data.meshes if isinstance(data, bpy.types.Mesh) else bpy.data.lights).remove(data)
        for coll in [c_ for c_ in bpy.data.collections if c_.name.startswith('preview_lit')]:
            bpy.data.collections.remove(coll)
    for o in sc.objects:
        o.hide_render = False
    bpy.data.objects.remove(cam, do_unlink=True)


# ----------------------------------------------------------------------------- glTF export

def export_glb(results):
    os.makedirs(RAW, exist_ok=True)
    path = os.path.join(RAW, 'lights.glb')
    obs = []
    for r in results:
        obs += [r['root']] + list(r['obs'].values())
    select_only(obs, obs[0])
    op = bpy.ops.export_scene.gltf
    valid = set(op.get_rna_type().properties.keys())
    kw = dict(filepath=path, export_format='GLB', use_selection=True, export_extras=True, export_yup=True,
              export_apply=True, export_tangents=False, export_animations=False,
              export_image_format='AUTO',
              export_cameras=False, export_lights=False, export_texcoords=True, export_normals=True,
              export_materials='EXPORT', export_morph=False, export_skins=False)
    op(**{k: v for k, v in kw.items() if k in valid})
    return path


def check_glb(path):
    """List the roots, children, materials and bounds (glTF axes, metres) read back from the written file."""
    data = open(path, 'rb').read()
    jlen = struct.unpack_from('<I', data, 12)[0]
    js = json.loads(data[20:20 + jlen])
    nodes, meshes, acc, mats = js['nodes'], js['meshes'], js['accessors'], js['materials']
    for i in js['scenes'][js.get('scene', 0)]['nodes']:
        n = nodes[i]
        lo, hi, kids = [1e9] * 3, [-1e9] * 3, []
        for ci in n.get('children', []):
            ch = nodes[ci]
            t = ch.get('translation', [0, 0, 0])
            names = []
            for pr in meshes[ch['mesh']]['primitives']:
                a = acc[pr['attributes']['POSITION']]
                lo = [min(lo[k], a['min'][k] + t[k]) for k in range(3)]
                hi = [max(hi[k], a['max'][k] + t[k]) for k in range(3)]
                names.append(mats[pr['material']]['name'])
            kids.append(f'{ch["name"]} [{", ".join(names)}]' + (f' at {[round(v, 4) for v in t]}' if any(t) else ''))
        print(f'{n["name"]}: ' + '; '.join(kids))
        print('    x %.3f ... %.3f   y %.3f ... %.3f   z %.3f ... %.3f   size %.3f x %.3f x %.3f' % (
            lo[0], hi[0], lo[1], hi[1], lo[2], hi[2], hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]))
    for m in mats:
        if m.get('alphaMode') or m.get('doubleSided') is False:
            print(f'material {m["name"]}: alphaMode {m.get("alphaMode", "OPAQUE")}, '
                  f'doubleSided {m.get("doubleSided")}')
    imgs = js.get('images', [])
    print(f'{len(imgs)} images: ' + ', '.join(sorted({im.get("mimeType", "?") for im in imgs})))


def main():
    t0 = time.time()
    clear_scene()
    sc = bpy.context.scene
    if sc.world is None:
        sc.world = bpy.data.worlds.new('World')
    for cls in USED:
        src_material(cls)
    patch_col('enamel_ivory', paint_vents)
    patch_col('paper_white', paint_schema)
    results, over = [], []
    for kind, fn, res, budget in FIXTURES:
        root = 'l_' + kind
        if ONLY and root not in ONLY:
            continue
        r = make_fixture(root, fn, res)
        r['budget'] = budget
        results.append(r)
        print(f'{root}: built in {r["time"]:.0f}s', flush=True)
    path = None
    if not ONLY:
        path = export_glb(results)
    render_previews(results)
    print('\nroot             triangles  budget   parts')
    for r in results:
        n = sum(r['tris'].values())
        if n > r['budget']:
            over.append(r['root'].name)
        print(f'{r["root"].name:16s} {n:9d} {r["budget"]:7d}   ' + ', '.join(f'{k} {v}' for k, v in r['tris'].items())
              + ('   OVER BUDGET' if n > r['budget'] else ''))
    if path:
        print(f'\n{path}: {os.path.getsize(path)} bytes')
        check_glb(path)
    print(f'done in {time.time() - t0:.0f}s', flush=True)
    if over:
        raise SystemExit('over the triangle budget: ' + ', '.join(over))


if __name__ == '__main__':
    main()

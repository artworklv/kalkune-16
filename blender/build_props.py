"""Build the weapon models (web/public/weapons.glb) and the FX atlases (web/public/fx/*.png).

Run headless (does not touch the house scene or the Blender preferences):
    /Applications/Blender.app/Contents/MacOS/Blender -b -P blender/build_props.py

Environment switches for iteration:
    PROPS_FAST=1          256 px bakes with few samples
    PROPS_ONLY=w_ak74m    build and preview only these roots (comma list); no glb, no FX atlases
    PROPS_FX_ONLY=1       write the FX atlases only

Conventions (Blender): metres; weapon forward +Y, up +Z, right +X; origin on the bore axis vertically above the
trigger. Each root empty (w_pm, w_ak74m, w_svd, w_rpg7, pg7v) has one mesh child <root>_body with one material
<root>; the weapons also have the empties muzzle, grip_r, grip_l (extras: role, fwd, palm in the weapon frame).
The modelling code works in millimetres (MM converts).

Outputs:
    blender/tex/props/<root>_color.jpg, <root>_orm.png (R AO, G roughness, B metallic), <root>_normal.png
    web/public/weapons.glb
    web/public/fx/decals.png, decals_n.png (4 x 4 tiles of 256 px), particles.png (4 x 2 tiles of 128 px);
        tile index = row * 4 + col, row 0 at the top of the image
    blender/previews/weapons_<root>.png (side view above, 3/4 view below)
"""
import bpy, bmesh, json, math, os, re, struct, time
import numpy as np
from mathutils import Vector, Matrix, geometry

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_K = os.path.join(ROOT, 'blender', 'build_k16.py')
K = {'__file__': _K, '__name__': 'k16mod'}
exec(open(_K).read(), K)                      # numpy helpers only (AGENTS.md 5.3)
fbm, height_to_normal = K['fbm'], K['height_to_normal']

PH = os.path.join(ROOT, 'data', 'polyhaven', 'textures')
TEX = os.path.join(ROOT, 'blender', 'tex', 'props')
PREV = os.path.join(ROOT, 'blender', 'previews')
PUB = os.path.join(ROOT, 'web', 'public')
RAW = os.path.join(ROOT, 'data', 'glb')      # raw GLBs (not in git); tools/pack_glb.sh writes the game GLBs
FXD = os.path.join(PUB, 'fx')
for d in (TEX, PREV, FXD):
    os.makedirs(d, exist_ok=True)

FAST = os.environ.get('PROPS_FAST') == '1'
ONLY = set(filter(None, os.environ.get('PROPS_ONLY', '').split(',')))
FX_ONLY = os.environ.get('PROPS_FX_ONLY') == '1'
MM = 0.001

# ----------------------------------------------------------------------------- scene


def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.node_groups,
                 bpy.data.cameras, bpy.data.lights, bpy.data.worlds):
        for d in list(coll):
            coll.remove(d)


def link(ob):
    bpy.context.scene.collection.objects.link(ob)
    return ob


# ----------------------------------------------------------------------------- materials (bake sources)

def hexlin(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1.0,)


CLS = {
    'steel_blued':      dict(kind='metal', col='#1d1e20', rough=0.34, metal=0.9),
    'steel_parkerized': dict(kind='metal', col='#2b2c2b', rough=0.62, metal=0.5),
    'polymer_black':    dict(kind='polymer', col='#1a1a1a', rough=0.6, bump=0.25),
    'bakelite_plum':    dict(kind='polymer', col='#5a2a1c', rough=0.35, bump=0.06),
    'bakelite_brown':   dict(kind='polymer', col='#3a2418', rough=0.35, bump=0.06, ribs=True),
    'wood_laminate':    dict(kind='wood'),
    'rubber':           dict(kind='rubber', col='#151515', rough=0.9),
    'lens':             dict(kind='lens', col='#0b0f12', rough=0.05),
    'bore':             dict(kind='rubber', col='#070707', rough=0.85),
    'paint_olive':      dict(kind='paint', col='#4a5130', rough=0.55),
    'paint_black':      dict(kind='paint', col='#161718', rough=0.5),
}
M = {}


def ph_image(name, noncolor):
    img = bpy.data.images.load(os.path.join(PH, name), check_existing=True)
    if noncolor:
        img.colorspace_settings.name = 'Non-Color'
    return img


def src_material(cls):
    sp = CLS[cls]
    kind = sp['kind']
    m = bpy.data.materials.new('src_' + cls)
    m.use_nodes = True
    nt = m.node_tree
    N = nt.nodes
    N.clear()

    def nd(t, **kw):
        n = N.new(t)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def L(a, b):
        nt.links.new(a, b)

    def put(sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            L(v, sock)
        else:
            sock.default_value = v

    def math_(op, a, b=0.0, clamp=False):
        n = nd('ShaderNodeMath', operation=op, use_clamp=clamp)
        put(n.inputs[0], a)
        put(n.inputs[1], b)
        return n.outputs[0]

    def value(v):
        n = nd('ShaderNodeValue')
        n.outputs[0].default_value = v
        return n.outputs[0]

    def mixf(f, a, b):
        return math_('ADD', math_('MULTIPLY', a, math_('SUBTRACT', 1.0, f)), math_('MULTIPLY', b, f))

    def mixc(f, a, b):
        n = nd('ShaderNodeMix', data_type='RGBA')
        ins = [s for s in n.inputs if s.enabled]
        put(ins[0], f)
        put(ins[1], a)
        put(ins[2], b)
        return [s for s in n.outputs if s.enabled][0]

    def mulc(a, f):
        n = nd('ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY')
        ins = [s for s in n.inputs if s.enabled]
        ins[0].default_value = 1.0
        put(ins[1], a)
        put(ins[2], f)
        return [s for s in n.outputs if s.enabled][0]

    def ramp(fac, a, b):
        r = nd('ShaderNodeValToRGB')
        r.color_ramp.elements[0].position = a
        r.color_ramp.elements[1].position = b
        L(fac, r.inputs['Fac'])
        return r.outputs['Color']

    def noise(scale, detail=3.0, vec=None):
        n = nd('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value = scale
        n.inputs['Detail'].default_value = detail
        L(vec or tc.outputs['Object'], n.inputs['Vector'])
        return n.outputs['Fac']

    def bump(height, strength, dist=0.0004):
        b = nd('ShaderNodeBump')
        b.inputs['Strength'].default_value = strength
        b.inputs['Distance'].default_value = dist
        L(height, b.inputs['Height'])
        return b.outputs['Normal']

    out = nd('ShaderNodeOutputMaterial')
    bsdf = nd('ShaderNodeBsdfPrincipled')
    emit = nd('ShaderNodeEmission')
    emit.inputs['Strength'].default_value = 1.0
    tc = nd('ShaderNodeTexCoord')
    geo = nd('ShaderNodeNewGeometry')

    # edge wear: edges found by the Bevel node (its normal leaves the true face normal near an edge); Pointiness
    # is a vertex value and spreads over the long flat faces of these meshes. Broken up by noise.
    bvn = nd('ShaderNodeBevel', samples=8)
    bvn.inputs['Radius'].default_value = 0.003
    dot = nd('ShaderNodeVectorMath', operation='DOT_PRODUCT')
    L(bvn.outputs['Normal'], dot.inputs[0])
    L(geo.outputs['True Normal'], dot.inputs[1])
    edge = math_('SUBTRACT', 1.0, dot.outputs['Value'])
    wear = math_('MULTIPLY', math_('MULTIPLY', ramp(edge, 0.02, 0.07), ramp(noise(40.0, 4.0), 0.42, 0.62)), 0.7,
                 clamp=True)
    # cavity grime: short-range AO darkens 25 %
    ao = nd('ShaderNodeAmbientOcclusion', only_local=True, samples=16)
    ao.inputs['Distance'].default_value = 0.01
    grime = math_('ADD', 0.75, math_('MULTIPLY', ao.outputs['AO'], 0.25))
    mott = noise(18.0, 6.0)                          # large-scale mottling (roughness variation)
    nrm = None
    if kind in ('metal', 'paint'):
        bare = hexlin('#8a8d90')
        base = hexlin(sp['col'])
        col = mixc(wear, base, bare)
        r0 = math_('ADD', sp['rough'], math_('MULTIPLY', math_('SUBTRACT', mott, 0.5), 0.35), clamp=True)
        rough = mixf(wear, r0, 0.3)
        metal = mixf(wear, sp.get('metal', 0.0), 1.0)
        # micro detail: fine grain + faint machining/pitting
        h = math_('ADD', math_('MULTIPLY', noise(2600.0, 2.0), 0.6), math_('MULTIPLY', noise(300.0, 4.0), 0.4))
        nrm = bump(h, 0.12 if kind == 'metal' else 0.05, 0.0002)
    elif kind == 'polymer':
        base = hexlin(sp['col'])
        lite = tuple(min(1.0, c * 1.38) for c in base[:3]) + (1.0,)   # +15 % value (sRGB) ~ x1.38 linear
        col = mixc(wear, base, lite)
        r0 = math_('ADD', sp['rough'], math_('MULTIPLY', math_('SUBTRACT', mott, 0.5), 0.15), clamp=True)
        rough = mixf(wear, r0, max(0.15, sp['rough'] - 0.12))
        metal = value(0.0)
        h = noise(900.0, 2.0)
        if sp.get('ribs'):     # vertical grip ribs of the PM grip
            w = nd('ShaderNodeTexWave', wave_type='BANDS', bands_direction='Y')
            w.inputs['Scale'].default_value = 210.0
            L(tc.outputs['Object'], w.inputs['Vector'])
            h = math_('ADD', math_('MULTIPLY', h, 0.3), w.outputs['Fac'])
            nrm = bump(h, 0.35, 0.0004)
        else:
            nrm = bump(h, sp['bump'], 0.0003)
    elif kind == 'wood':
        sep = nd('ShaderNodeSeparateXYZ')
        L(tc.outputs['Object'], sep.inputs[0])
        comb = nd('ShaderNodeCombineXYZ')
        L(sep.outputs['Y'], comb.inputs['X'])                       # grain along the weapon (Y)
        L(math_('ADD', sep.outputs['X'], sep.outputs['Z']), comb.inputs['Y'])
        mp = nd('ShaderNodeMapping')
        mp.inputs['Scale'].default_value = (1.6, 1.6, 1.6)
        L(comb.outputs[0], mp.inputs['Vector'])
        di = nd('ShaderNodeTexImage', image=ph_image('ash_veneer_diff_2k.jpg', False))
        ni = nd('ShaderNodeTexImage', image=ph_image('ash_veneer_nor_gl_2k.jpg', True))
        for t in (di, ni):
            L(mp.outputs[0], t.inputs['Vector'])
        wood = mulc(di.outputs['Color'], (0.55, 0.28, 0.15, 1.0))
        lite = mulc(wood, (1.35, 1.35, 1.35, 1.0))
        col = mixc(wear, wood, lite)
        rough = mixf(wear, 0.35, 0.6)
        metal = value(0.0)
        nm = nd('ShaderNodeNormalMap')
        nm.inputs['Strength'].default_value = 0.6
        L(ni.outputs['Color'], nm.inputs['Color'])
        nrm = nm.outputs['Normal']
    else:                     # rubber, lens
        base = hexlin(sp['col'])
        col = mixc(math_('MULTIPLY', wear, 0.3), base, tuple(min(1, c * 1.5) for c in base[:3]) + (1,))
        rough = value(sp['rough'])
        metal = value(0.0)
        if kind == 'rubber':
            nrm = bump(noise(600.0, 2.0), 0.3, 0.0003)
    col = mulc(col, grime) if kind != 'lens' else col
    L(col, bsdf.inputs['Base Color'])
    L(rough, bsdf.inputs['Roughness'])
    L(metal, bsdf.inputs['Metallic'])
    if nrm is not None:
        L(nrm, bsdf.inputs['Normal'])
    L(bsdf.outputs[0], out.inputs['Surface'])
    tgt = nd('ShaderNodeTexImage')
    N.active = tgt
    M[cls] = dict(mat=m, col=col, rough=rough, metal=metal, bsdf=bsdf, emit=emit, out=out, tgt=tgt)


def set_pass(p, img):
    for d in M.values():
        nt = d['mat'].node_tree
        for l in list(d['out'].inputs['Surface'].links) + list(d['emit'].inputs['Color'].links):
            nt.links.remove(l)
        if p in ('col', 'rough', 'metal'):
            nt.links.new(d[p], d['emit'].inputs['Color'])
            nt.links.new(d['emit'].outputs[0], d['out'].inputs['Surface'])
        else:
            nt.links.new(d['bsdf'].outputs[0], d['out'].inputs['Surface'])
        d['tgt'].image = img
        nt.nodes.active = d['tgt']


# ----------------------------------------------------------------------------- modelling helpers (mm)

PARTS = []
SEGK = [1.0]        # lathe segment factor of the weapon being built (WEAPONS)


def _obj(name, verts, faces, cls, bev):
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


def fillet(pts, r, seg=5):
    n = len(pts)
    rs = list(r) if isinstance(r, (list, tuple)) else [r] * n
    out = []
    for i in range(n):
        p, a, b = Vector(pts[i]), Vector(pts[i - 1]), Vector(pts[(i + 1) % n])
        u, v = a - p, b - p
        lu, lv = u.length, v.length
        if rs[i] <= 0 or lu < 1e-6 or lv < 1e-6:
            out.append((p.x, p.y))
            continue
        u /= lu
        v /= lv
        th = math.acos(max(-1.0, min(1.0, u.dot(v))))
        if th > math.pi - 0.02 or th < 1e-3:
            out.append((p.x, p.y))
            continue
        t = min(rs[i] / math.tan(th / 2), 0.48 * lu, 0.48 * lv)
        p1, p2 = p + u * t, p + v * t
        for k in range(seg + 1):
            s = k / seg
            q = (1 - s) ** 2 * p1 + 2 * s * (1 - s) * p + s * s * p2
            out.append((q.x, q.y))
    return out


def smooth(path, it=2, closed=False):
    """Chaikin corner cutting."""
    P = [tuple(p) for p in path]
    for _ in range(it):
        Q = [] if closed else [P[0]]
        n = len(P)
        for i in range(n if closed else n - 1):
            a, b = P[i], P[(i + 1) % n]
            Q.append((0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]))
            Q.append((0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]))
        if not closed:
            Q.append(P[-1])
        P = Q
    return P


def ext(name, pts, x0, x1, cls, holes=(), bev=0.8, r=0, taper=None):
    """Side profile (y, z) extruded along X from x0 to x1. holes: inner loops."""
    loops = [fillet(pts, r) if r else list(pts)] + [list(h) for h in holes]
    tris = geometry.tessellate_polygon([[(p[0], p[1], 0.0) for p in L] for L in loops])
    allp = [p for L in loops for p in L]
    n = len(allp)
    verts = [(x0, p[0], p[1]) for p in allp] + [(x1, p[0], p[1]) for p in allp]
    faces = [tuple(t) for t in tris] + [tuple(i + n for i in t) for t in tris]
    off = 0
    for L in loops:
        m = len(L)
        for i in range(m):
            a, b = off + i, off + (i + 1) % m
            faces.append((a, b, b + n, a + n))
        off += m
    if taper:
        verts = [taper(v) for v in verts]
    return _obj(name, verts, faces, cls, bev)


def box(name, x0, x1, y0, y1, z0, z1, cls, bev=0.6, r=0):
    return ext(name, [(y0, z0), (y1, z0), (y1, z1), (y0, z1)], x0, x1, cls, bev=bev, r=r)


def lathe(name, prof, cls, org=(0, 0, 0), axis=(0, 1, 0), seg=32, a0=0.0, a1=360.0, bev=0.6, sx=1.0, sz=1.0):
    """Closed (t, r) polygon swept about an axis (t along the axis). Angle 0 = +Z, 90 = +X (axis Y)."""
    full = abs(a1 - a0) >= 359.999
    seg = max(3, round(seg * SEGK[0]))
    ns = seg if full else seg + 1
    m = len(prof)
    verts, faces = [], []
    for k in range(ns):
        a = math.radians(a0 + (a1 - a0) * k / seg)
        s, c = math.sin(a), math.cos(a)
        for t, r in prof:
            verts.append((r * s * sx, t, r * c * sz))
    for k in range(seg):
        k2 = (k + 1) % ns
        for i in range(m):
            j = (i + 1) % m
            faces.append((k * m + i, k * m + j, k2 * m + j, k2 * m + i))
    if not full:
        for tri in geometry.tessellate_polygon([[(t, r, 0.0) for t, r in prof]]):
            faces.append(tuple(tri))
            faces.append(tuple(seg * m + i for i in reversed(tri)))
    R = Vector((0, 1, 0)).rotation_difference(Vector(axis).normalized()).to_matrix()
    o = Vector(org)
    verts = [tuple(R @ Vector(v) + o) for v in verts]
    return _obj(name, verts, faces, cls, bev)


def cyl(name, p0, p1, r, cls, seg=16, bev=0.4, r1=None):
    d = Vector(p1) - Vector(p0)
    return lathe(name, [(0, 0), (0, r), (d.length, r if r1 is None else r1), (d.length, 0)], cls, p0, d, seg, bev=bev)


def ring(name, org, axis, R, r, cls, seg=24, rseg=8):
    prof = [(r * math.cos(2 * math.pi * i / rseg), R + r * math.sin(2 * math.pi * i / rseg)) for i in range(rseg)]
    return lathe(name, prof, cls, org, axis, seg, bev=0)


def _offset(path, d, closed):
    P = [Vector(p) for p in path]
    n = len(P)
    out = []
    for i in range(n):
        if closed or 0 < i < n - 1:
            t1, t2 = (P[i] - P[i - 1]).normalized(), (P[(i + 1) % n] - P[i]).normalized()
        elif i == 0:
            t1 = t2 = (P[1] - P[0]).normalized()
        else:
            t1 = t2 = (P[-1] - P[-2]).normalized()
        n1, n2 = Vector((-t1.y, t1.x)), Vector((-t2.y, t2.x))
        mm = n1 + n2
        mm = mm.normalized() if mm.length > 1e-6 else n1
        q = P[i] + mm * (d / max(0.35, mm.dot(n1)))
        out.append((q.x, q.y))
    return out


def _area(L):
    return 0.5 * sum(L[i - 1][0] * L[i][1] - L[i][0] * L[i - 1][1] for i in range(len(L)))


def band(name, path, w, x0, x1, cls, closed=False, bev=0.5):
    a, b = _offset(path, w / 2, closed), _offset(path, -w / 2, closed)
    if closed:
        outer, hole = (a, b) if abs(_area(a)) > abs(_area(b)) else (b, a)
        return ext(name, outer, x0, x1, cls, holes=[hole], bev=bev)
    return ext(name, a + b[::-1], x0, x1, cls, bev=bev)


def star(cy, cz, ro, ri, n=5, rot=90.0):
    return [(cy + (ro if i % 2 == 0 else ri) * math.cos(math.radians(rot + 180.0 * i / n)),
             cz + (ro if i % 2 == 0 else ri) * math.sin(math.radians(rot + 180.0 * i / n))) for i in range(2 * n)]


def ellipse(cy, cz, ay, az, n=20):
    return [(cy + ay * math.cos(2 * math.pi * i / n), cz + az * math.sin(2 * math.pi * i / n)) for i in range(n)]


def xform(ob, mat):
    ob.data.transform(mat)


def rot_y(ob, deg):
    xform(ob, Matrix.Rotation(math.radians(deg), 4, 'Y'))


def bbox_mm(obs):
    lo, hi = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for ob in obs:
        for v in ob.data.vertices:
            c = ob.matrix_world @ v.co
            lo = Vector(map(min, lo, c))
            hi = Vector(map(max, hi, c))
    return lo / MM, hi / MM


def taper_x(y0, y1, s0, s1):
    def f(v):
        t = min(1.0, max(0.0, (v[1] - y0) / (y1 - y0)))
        return (v[0] * (s0 + (s1 - s0) * t), v[1], v[2])
    return f


def mag_arc(C, R0, R1, a0, a1, top_up, n=10):
    """Curved magazine: front edge radius R0, rear edge radius R1 about centre C (y, z); angles in degrees."""
    fr = [(C[0] - R0 * math.cos(math.radians(a)), C[1] - R0 * math.sin(math.radians(a)))
          for a in np.linspace(a0, a1, n)]
    rr = [(C[0] - R1 * math.cos(math.radians(a)), C[1] - R1 * math.sin(math.radians(a)))
          for a in np.linspace(a0, a1, n)]
    pts = [(fr[0][0], top_up)] + fr + rr[::-1] + [(rr[0][0], top_up)]
    return pts, fr, rr


def norm(v):
    return list(Vector(v).normalized())


# ----------------------------------------------------------------------------- weapons

SB, SP, PB = 'steel_blued', 'steel_parkerized', 'polymer_black'


def build_pm():
    """Makarov PM: length 161, height 126.75, width 30.5, barrel 93.5 (mm). Muzzle at Y +88.4."""
    ext('slide', [(-70, -12.5), (-70, 8), (-68, 11), (80, 11), (88, 4), (88, -6), (84, -12.5)],
        -12.5, 12.5, SB, r=[1, 2, 1, 9, 2, 2, 3], bev=1.2)
    for i in range(12):                                   # rear slide serrations
        y = -66.5 + i * 1.9
        for s in (-1, 1):
            box('serr', min(s * 12.2, s * 13.0), max(s * 12.2, s * 13.0), y, y + 0.95, -9, 8.5, SB, bev=0.25)
    box('port', 12.2, 12.7, 8, 30, -2, 8.5, 'bore', bev=0.3)
    lathe('barrel', [(85, 4.6), (85, 6), (88.1, 6), (88.4, 5.6), (88.4, 4.6)], SB, seg=28, bev=0)
    lathe('bore', [(80, 0), (80, 4.65), (88.2, 4.65), (88.2, 0)], 'bore', seg=20, bev=0)
    ext('fsight', [(78, 10), (79, 15.5), (84, 15.5), (86, 10)], -1.4, 1.4, SB, bev=0.4)
    box('rsight', -6.5, 6.5, -62, -55, 10, 13.5, SB, bev=0.4)
    for s in (-1, 1):
        box('rsight_p', min(s * 1.7, s * 6.5), max(s * 1.7, s * 6.5), -62, -55, 13, 17, SB, bev=0.4)
    ext('frame', [(74, -12.5), (74, -17), (70, -21.5), (-11, -21.5), (-25, -98), (-28, -101), (-67, -101),
                  (-70, -98), (-67, -60), (-60, -28), (-63, -12.5)], -11.5, 11.5, SB,
        r=[1, 2, 3, 3, 2, 2, 2, 2, 30, 6, 1], bev=1.0)
    ext('grip', [(-13.5, -24), (-27.5, -94.5), (-71.5, -96), (-69.5, -60), (-62.5, -23)], -13.9, 13.9,
        'bakelite_brown', r=[3, 6, 12, 30, 6], bev=1.5)
    for s in (-1, 1):                                     # star in a circle
        lathe('medal', [(0, 0), (0, 8.5), (0.6, 8.5), (0.9, 7.6), (0.9, 6.6), (0.6, 6.6), (0.6, 0)], 'bakelite_brown',
              org=(s * 13.7, -38, -36), axis=(s, 0, 0), seg=32, bev=0)
        x0, x1 = sorted((s * 14.2, s * 15.25))
        ext('star', star(-38, -36, 5.8, 2.4), x0, x1, 'bakelite_brown', bev=0.2)
    ext('magbase', [(-27, -100), (-26.5, -104), (-28, -109.75), (-70.5, -109.75), (-72.4, -107), (-70, -100)],
        -11, 11, SB, r=[0, 1, 1, 1, 1, 0], bev=0.8)
    box('heel', -4, 4, -72.5, -67, -104, -96, SB, bev=0.5)
    ext('hammer', [(-62, -6), (-67, -8.5), (-72.6, -3), (-72.6, 5), (-70, 9.5), (-66, 8), (-63, 3)], -4, 4, SB, r=1.8)
    ext('safety', [(-61, 3), (-58, 7), (-52, 7), (-43, -2), (-41, -7), (-44, -9), (-52, -3), (-59, -2)],
        -14.0, -12.3, SB, r=1.5, bev=0.4)
    ext('slidestop', [(-8, -14), (22, -14.5), (22, -18), (-8, -19.5)], -12.6, -11.2, SB, r=1, bev=0.3)
    band('trigger', smooth([(4, -20), (5, -29), (3, -36), (-1, -41)]), 4.5, -3, 3, SB, bev=0.6)
    band('guard', smooth([(46, -20), (50, -30), (47, -42), (38, -50), (20, -53), (0, -52), (-10, -48), (-15, -42)]),
         4.5, -4.5, 4.5, SB, bev=0.8)
    ring('lanyard', (-12.6, -64, -97), (1, 0, 0), 4.5, 1.0, SB)
    return dict(muzzle=(0, 88.4, 0),
                grips=dict(grip_r=((22, -40, -55), norm((0, 0.6, -0.8)), [-1, 0, 0]),
                           grip_l=((-30, -10, -70), norm((0.3, 0.6, -0.74)), norm((1, 0, 0.3)))),
                checks=[('length', 'body_y', 161.0), ('height', 'body_z', 126.75), ('width', 'body_x', 30.5)])


def rivets(ys_zs, x, r=2.2):
    for y, z in ys_zs:
        for s in (-1, 1):
            cyl('rivet', (s * (x - 0.4), y, z), (s * (x + 0.7), y, z), r, SP, seg=10, bev=0.3)


def ak_lower_group(y_mag_rear, guard_end, cls_guard=SB):
    """Trigger, trigger guard, magazine catch (AK pattern)."""
    band('trigger', smooth([(3, -31), (4, -40), (2, -47), (-2, -51)]), 4.5, -3, 3, SB, bev=0.6)
    band('guard', smooth([(y_mag_rear - 2, -31), (y_mag_rear - 4, -48), (y_mag_rear - 10, -56), (y_mag_rear - 22, -58),
                          (-18, -58)] + guard_end), 4, -6, 6, cls_guard, bev=0.6)
    ext('magcatch', [(y_mag_rear - 4, -31), (y_mag_rear - 2, -46), (y_mag_rear - 6, -49), (y_mag_rear - 8, -31)],
        -5.5, 5.5, SB, r=1, bev=0.4)


def build_ak74m():
    """AK-74M: length 943 (stock open), barrel 415. Bolt face Y +95, muzzle Y +510, brake tip +570, butt -373."""
    ext('receiver', [(-150, -32), (118, -32), (118, 13), (-150, 13)], -13, 13, SP, r=1.5, bev=1.0)
    lathe('cover', [(-152, 0), (-152, 12.5), (-149, 13.5), (108, 13.5), (112, 10), (112, 0)], SP, org=(0, 0, 12),
          seg=24, a0=-90, a1=90, bev=0.8)
    for i in range(7):
        y = -128 + i * 30
        lathe('rib', [(y, 12), (y, 14.3), (y + 3, 14.3), (y + 3, 12)], SP, org=(0, 0, 12), seg=24, a0=-88, a1=88, bev=0.3)
    box('springbtn', -5, 5, -157, -150, 14, 21, SB, r=2, bev=0.4)
    box('port', 12.9, 13.3, 25, 100, -2, 11, 'bore', bev=0.3)
    box('carrier', 9, 12.95, 30, 98, 0, 9, SB, bev=0.4)
    cyl('handle', (13, 96, 5), (27, 96, 5), 3.2, SB, seg=12)
    lathe('knob', [(-5, 0), (-5, 4), (-2, 6.3), (2, 6.3), (5, 4), (5, 0)], SB, org=(31, 96, 5), axis=(1, 0, 0), seg=20, bev=0)
    ext('selector', [(-130, 0), (-127, 6), (-120, 8), (28, 8), (32, 4), (32, -6), (26, -14), (20, -12), (20, -2),
                     (-120, -4), (-127, -4)], 13.2, 14.7, SB, r=[2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2], bev=0.4)
    cyl('selpivot', (13, -122, 2), (15.6, -122, 2), 5, SB, seg=16)
    ext('siderail', [(-45, -15), (85, -15), (85, 6), (-45, 6)], -16.0, -12.5, SP, r=1, bev=0.6)
    rivets([(52, -24), (70, -24), (88, -24), (106, -24), (-92, -24), (-118, -24), (-105, -6), (-140, -6)], 13)
    # rear sight, barrel, gas system, handguards
    ext('rsblock', [(116, -14), (165, -14), (172, -6), (172, 20), (150, 25), (116, 20)], -12, 12, SB, r=2, bev=0.8)
    ext('rsleaf', [(130, 24), (192, 31), (192, 34.5), (132, 28)], -7, 7, SB, r=1, bev=0.4)
    box('rsslide', -9, 9, 160, 171, 29, 36, SB, bev=0.5)
    lathe('barrel', [(116, 0), (116, 9), (505, 8.6), (505, 0)], SB, seg=28, bev=0)
    lathe('gastube', [(165, 0), (165, 10), (378, 10), (378, 0)], SB, org=(0, 0, 24), seg=24, bev=0.5)
    lathe('uhandguard', [(170, 0), (170, 12), (176, 15.5), (338, 15.5), (345, 12), (345, 0)], PB, org=(0, 0, 24),
          seg=24, a0=-98, a1=98, bev=1.0)
    ext('gasblock', [(372, -11), (402, -11), (404, -6), (404, 30), (398, 36), (380, 36), (372, 30)], -11, 11, SB,
        r=2, bev=0.8)
    ring('sling_f', (-13, 388, 8), (1, 0, 0), 6, 1.3, SB)
    ext('lhandguard', [(172, 13), (172, -22), (178, -30), (334, -30), (342, -22), (342, 13)], -24, 24, PB,
        r=[2, 5, 5, 5, 5, 2], bev=1.5)
    for z in (-23, -15, -7, 1):
        for s in (-1, 1):
            box('hgrib', min(s * 23.5, s * 25.3), max(s * 23.5, s * 25.3), 184, 330, z, z + 3, PB, bev=0.6)
    ext('retainer', [(340, -24), (354, -24), (354, 14), (340, 14)], -21, 21, SB, r=3, bev=0.8)
    box('retlever', 20, 23.5, 342, 352, -6, 10, SB, bev=0.5)
    # front sight, bayonet lug, cleaning rod
    ext('fsbase', [(466, -14), (506, -14), (506, 12), (500, 18), (486, 18), (472, 12), (466, 8)], -10, 10, SB,
        r=2, bev=0.8)
    for s in (-1, 1):
        x0, x1 = sorted((s * 4.5, s * 7.5))
        ext('fsear', [(482, 16), (500, 16), (500, 40), (495, 42), (487, 42), (482, 38)], x0, x1, SB, r=1, bev=0.4)
    box('fspost', -1.2, 1.2, 489, 493, 16, 38, SB, bev=0.3)
    cyl('fsdrum', (-5, 491, 21), (5, 491, 21), 4.5, SB, seg=16)
    ext('baylug', [(466, -14), (500, -14), (500, -22), (470, -22)], -6, 6, SB, r=1, bev=0.5)
    cyl('crod', (0, 345, -17), (0, 503, -17), 3, SB, seg=12)
    # AK-74 muzzle brake: rear collar, two side windows, front ring
    lathe('brake_r', [(503, 0), (503, 11.5), (524, 11.5), (524, 0)], SB, seg=32, bev=0.8)
    for a0, a1 in ((-52, 52), (128, 232)):
        lathe('brake_b', [(523, 8.5), (523, 11.5), (554, 11.5), (554, 8.5)], SB, seg=12, a0=a0, a1=a1, bev=0.6)
    lathe('brake_core', [(523, 0), (523, 5.5), (554, 5.5), (554, 0)], 'bore', seg=16, bev=0)
    lathe('brake_f', [(553, 3.5), (553, 12), (567, 12), (570, 10), (570, 3.5)], SB, seg=32, bev=0.6)
    lathe('brake_hole', [(560, 0), (560, 3.6), (569.8, 3.6), (569.8, 0)], 'bore', seg=12, bev=0)
    # magazine (5.45 bakelite, 30 rounds)
    pts, fr, rr = mag_arc((370, -32), 266, 330, 0, 35, -25)
    ext('mag', pts, -12.5, 12.5, 'bakelite_plum', r=[0] + [2] * (len(pts) - 2) + [0], bev=1.2)
    band('magfloor', [fr[-1], rr[-1]], 6, -14, 14, 'bakelite_plum', bev=1.0)
    rib = [(370 - 318 * math.cos(math.radians(a)), -32 - 318 * math.sin(math.radians(a))) for a in np.linspace(2, 32, 8)]
    for s in (-1, 1):
        x0, x1 = sorted((s * 12.3, s * 13.4))
        band('magrib', rib, 3.5, x0, x1, 'bakelite_plum', bev=0.5)
    box('maglug', -6, 6, 102, 109, -33, -26, 'bakelite_plum', bev=0.5)
    ak_lower_group(40, [(-24, -52), (-26, -44)])
    ext('pgrip', [(-20, -30), (-24, -50), (-40, -122), (-48, -138), (-62, -142), (-86, -136), (-92, -126), (-72, -46),
                  (-74, -30)], -14, 14, PB, r=[0, 8, 8, 6, 8, 6, 8, 10, 0], bev=1.5)
    # side-folding solid stock
    box('stocktrun', -14, 14, -162, -149, -32, 12, SP, r=2, bev=0.8)
    box('hinge', -19, -12, -168, -150, -20, 6, SP, r=2, bev=0.6)
    cyl('hingepin', (-15.5, -159, -22), (-15.5, -159, 8), 3.5, SB, seg=14)
    ext('stock', [(-160, 10), (-200, 7), (-364, -8), (-364, -122), (-300, -104), (-240, -78), (-200, -58),
                  (-175, -42), (-160, -32)], -14, 14, PB, r=[0, 30, 6, 6, 40, 40, 30, 20, 0], bev=1.5,
        taper=taper_x(-160, -364, 1.0, 1.35))
    ext('buttpad', [(-373, -8), (-364, -8), (-364, -122), (-373, -122)], -19, 19, 'rubber', r=[4, 0, 0, 4], bev=1.0)
    return dict(muzzle=(0, 570, 0),
                grips=dict(grip_r=((20, -60, -75), norm((0, 0.5, -0.87)), [-1, 0, 0]),
                           grip_l=((-10, 300, -45), norm((0.55, 0.8, 0.2)), norm((0.3, 0, 1)))),
                checks=[('length', 'body_y', 943.0)])


def build_svd():
    """SVD: length 1225, barrel 620. Bolt face Y +110, muzzle Y +730, flash hider tip +805, butt -420."""
    ext('receiver', [(-170, -34), (145, -34), (145, 15), (-170, 15)], -14, 14, SP, r=1.5, bev=1.0)
    lathe('cover', [(-174, 0), (-174, 12.5), (-171, 14), (118, 14), (122, 10), (122, 0)], SB, org=(0, 0, 13),
          seg=24, a0=-90, a1=90, bev=0.8)
    box('springbtn', -5, 5, -179, -172, 15, 22, SB, r=2, bev=0.4)
    box('port', 13.9, 14.3, 25, 115, -2, 12, 'bore', bev=0.3)
    box('carrier', 10, 13.95, 30, 112, 0, 10, SB, bev=0.4)
    cyl('handle', (14, 110, 5), (28, 110, 5), 3.4, SB, seg=12)
    lathe('knob', [(-5, 0), (-5, 4), (-2, 6.5), (2, 6.5), (5, 4), (5, 0)], SB, org=(32, 110, 5), axis=(1, 0, 0), seg=20, bev=0)
    ext('selector', [(-150, 0), (-147, 6), (-140, 8), (30, 8), (34, 4), (34, -6), (28, -14), (22, -12), (22, -2),
                     (-140, -4), (-147, -4)], 14.2, 15.7, SB, r=2, bev=0.4)
    cyl('selpivot', (14, -142, 2), (16.6, -142, 2), 5, SB, seg=16)
    rivets([(60, -25), (80, -25), (-120, -25), (-150, -6)], 14)
    ext('rsblock', [(143, -15), (195, -15), (202, -6), (202, 22), (178, 27), (143, 22)], -12, 12, SB, r=2, bev=0.8)
    ext('rsleaf', [(155, 26), (225, 33), (225, 36.5), (157, 30)], -7, 7, SB, r=1, bev=0.4)
    box('rsslide', -9, 9, 190, 201, 31, 38, SB, bev=0.5)
    lathe('barrel', [(143, 0), (143, 10.5), (460, 10), (730, 8.5), (730, 0)], SB, seg=28, bev=0)
    # vented wooden handguard (two halves) with steel caps
    lathe('handguard', [(204, 0), (204, 21), (212, 25), (440, 25), (447, 21), (447, 0)], 'wood_laminate',
          org=(0, 0, 3), seg=36, sx=0.9, bev=1.2)
    for s in (-1, 1):
        x0, x1 = sorted((s * 21.2, s * 22.8))
        for i in range(6):
            ext('vent', ellipse(232 + i * 37, 9, 13, 4.5), x0, x1, 'bore', bev=0)
    for y0, y1 in ((197, 205), (446, 456)):
        lathe('hgcap', [(y0, 18), (y0, 23.5), (y1, 23.5), (y1, 18)], SB, org=(0, 0, 3), seg=32, sx=0.9, bev=0.6)
    ext('seam', [(205, 1.5), (446, 1.5), (446, 4.5), (205, 4.5)], -23.2, 23.2, 'wood_laminate', bev=0.2)
    ext('gasblock', [(456, -12), (496, -12), (498, -6), (498, 26), (490, 34), (462, 34), (456, 26)], -11, 11, SB,
        r=2, bev=0.8)
    cyl('gasreg', (-14, 476, 22), (14, 476, 22), 6.5, SB, seg=16)
    ring('sling_f', (-12, 470, -18), (1, 0, 0), 6, 1.3, SB)
    ext('fsbase', [(688, -12), (724, -12), (724, 10), (718, 16), (694, 16), (688, 10)], -10, 10, SB, r=2, bev=0.8)
    lathe('fshood', [(696, 10.5), (696, 13), (716, 13), (716, 10.5)], SB, org=(0, 0, 27), seg=24, a0=35, a1=325, bev=0.4)
    box('fspost', -1.2, 1.2, 703, 708, 14, 31, SB, bev=0.3)
    ext('baylug', [(688, -12), (722, -12), (722, -22), (694, -22)], -6, 6, SB, r=1, bev=0.5)
    # slotted flash hider (5 slots)
    lathe('fh_base', [(726, 0), (726, 11), (742, 11), (742, 0)], SB, seg=32, bev=0.8)
    for k in range(5):
        a = 36 + 72 * k
        lathe('fh_prong', [(741, 7.5), (741, 11), (796, 11), (796, 7.5)], SB, seg=8, a0=a - 27, a1=a + 27, bev=0.5)
    lathe('fh_front', [(795, 7.5), (795, 11), (803, 11), (805, 9.5), (805, 7.5)], SB, seg=32, bev=0.5)
    lathe('fh_core', [(741, 0), (741, 7.4), (800, 7.4), (800, 0)], 'bore', seg=16, bev=0)
    # 10-round magazine
    pts, fr, rr = mag_arc((600, -34), 460, 545, 0, 10, -27)
    ext('mag', pts, -13.5, 13.5, SP, r=[0] + [2] * (len(pts) - 2) + [0], bev=1.0)
    band('magfloor', [fr[-1], rr[-1]], 6, -15, 15, SP, bev=1.0)
    rib = [(600 - 502 * math.cos(math.radians(a)), -34 - 502 * math.sin(math.radians(a))) for a in np.linspace(1, 8.5, 6)]
    for s in (-1, 1):
        x0, x1 = sorted((s * 13.3, s * 14.4))
        band('magrib', rib, 6, x0, x1, SP, bev=0.6)
    ak_lower_group(55, [(-30, -60), (-38, -55), (-45, -46)])
    # laminated thumbhole skeleton stock
    outer = fillet([(-36, -34), (-172, -34), (-172, 14), (-185, 13), (-404, 3), (-410, -2), (-410, -152),
                    (-401, -159), (-120, -146), (-104, -152), (-70, -154), (-62, -147), (-42, -40)],
                   [0, 0, 0, 6, 6, 3, 3, 6, 10, 8, 6, 6, 4])
    hole = fillet([(-95, -44), (-108, -26), (-300, -24), (-315, -36), (-315, -112), (-302, -126), (-120, -119),
                   (-105, -113)], 10)
    ext('stock', outer, -17, 17, 'wood_laminate', holes=[hole], bev=1.5, taper=taper_x(-172, -410, 0.95, 1.15))
    ext('cheek', [(-205, 11), (-212, 33), (-352, 25), (-360, 1)], -19, 5, 'rubber', r=[0, 8, 8, 0], bev=1.5)
    ext('buttpad', [(-420, 1), (-409, 1), (-409, -155), (-420, -155)], -19.5, 19.5, 'rubber', r=[5, 0, 0, 5], bev=1.0)
    # PSO-1 scope on the left side mount
    so = (-4, 0, 72)
    lathe('eyecup', [(-165, 14), (-165, 19), (-160, 20), (-110, 20), (-106, 18), (-106, 14)], 'rubber', org=so,
          seg=32, bev=0.8)
    lathe('eyelens', [(-150, 0), (-150, 14.2), (-149, 14.2), (-149, 0)], 'lens', org=so, seg=24, bev=0)
    lathe('eyepiece', [(-108, 0), (-108, 18), (-72, 18), (-62, 14), (-52, 13), (-52, 0)], 'paint_black', org=so,
          seg=32, bev=0.6)
    lathe('tube', [(-54, 0), (-54, 13), (104, 13), (104, 0)], 'paint_black', org=so, seg=32, bev=0)
    lathe('objective', [(100, 0), (100, 13), (134, 18), (208, 18), (210, 16.5), (210, 15), (203, 15), (203, 0)],
          'paint_black', org=so, seg=32, bev=0.6)
    lathe('objlens', [(202, 0), (202, 15.1), (203.3, 15.1), (203.3, 0)], 'lens', org=so, seg=24, bev=0)
    ext('turret', [(-16, 54), (54, 54), (54, 90), (-16, 90)], -19, 11, 'paint_black', r=6, bev=1.2)
    lathe('elev', [(89, 0), (89, 12), (98, 12), (98, 13.5), (106, 13.5), (108, 12), (108, 0)], 'paint_black',
          org=(-4, 19, 0), axis=(0, 0, 1), seg=32, bev=0.4)
    lathe('wind', [(18, 0), (18, 11), (26, 11), (26, 12.5), (33, 12.5), (35, 11), (35, 0)], 'paint_black',
          org=(0, 19, 76), axis=(-1, 0, 0), seg=32, bev=0.4)
    cyl('battery', (-14, 47, 58), (-26, 47, 58), 6, 'paint_black', seg=16)
    box('mount_rail', -30, -14, -45, 55, -12, 12, SB, r=2, bev=0.8)
    box('mount_web', -30, -20, -40, 48, 8, 58, SB, r=3, bev=0.8)
    for y0 in (-42, 36):
        lathe('mring', [(y0, 12.8), (y0, 17), (y0 + 12, 17), (y0 + 12, 12.8)], SB, org=so, seg=32, bev=0.5)
    ext('mlever', [(-30, -4), (14, -8), (16, -3), (-30, 2)], -34, -30, SB, r=2, bev=0.4)
    box('siderail', -16.5, -13.5, -70, 70, -9, 9, SP, bev=0.5)
    return dict(muzzle=(0, 805, 0),
                grips=dict(grip_r=((20, -90, -70), norm((0, 0.5, -0.87)), [-1, 0, 0]),
                           grip_l=((0, 320, -40), norm((0.55, 0.8, 0.2)), norm((0.3, 0, 1)))),
                checks=[('length', 'body_y', 1225.0)])


def pg7v_parts(T, tmax=None, fins=True):
    """PG-7V grenade; t = distance from the nose tip (mm); T(t) -> Y."""
    def prof(p):
        q = [(T(t), r) for t, r in p]
        return q if q[0][0] < q[-1][0] else q[::-1]

    def clip(p):
        return [(min(t, tmax), r) for t, r in p] if tmax else p

    lathe('probe', prof([(0, 0), (0, 5), (2, 6.5), (36, 7.5), (42, 8.5), (42, 0)]), SB, seg=24, bev=0.4)
    lathe('warhead', prof([(41, 0), (41, 9.5), (186, 42.5), (256, 42.5), (330, 22), (339, 22), (339, 0)]),
          'paint_olive', seg=48, bev=0.8)
    lathe('whband', prof([(184, 41.5), (184, 43.2), (192, 43.2), (192, 41.5)]), SP, seg=48, bev=0.3)
    lathe('motor', prof(clip([(337, 0), (337, 17.5), (655, 17.5), (655, 0)])), 'paint_black', seg=32, bev=0.5)
    for k in range(6):                                      # sustainer nozzles (front of the motor)
        a = math.radians(30 + 60 * k)
        d = Vector((math.sin(a), 0, math.cos(a)))
        p0 = Vector((0, T(350), 0)) + d * 14
        p1 = Vector((0, T(356), 0)) + d * 20.5
        cyl('nozzle', tuple(p0), tuple(p1), 3.6, SP, seg=10, bev=0.2)
    if tmax:
        return
    lathe('finhub', prof([(652, 0), (652, 19), (700, 19), (700, 0)]), SP, seg=32, bev=0.5)
    lathe('booster', prof([(698, 0), (698, 17), (938, 17), (950, 12), (950, 0)]), 'paint_olive', seg=32, bev=0.6)
    if fins:
        for k in range(4):
            fin = [(T(658), 18), (T(690), 18), (T(752), 82), (T(744), 86), (T(676), 26)]
            ob = ext('fin', [(y, z) for y, z in fin], -0.8, 0.8, SP, bev=0.3)
            rot_y(ob, 45 + 90 * k)


def build_rpg7():
    """RPG-7 with a loaded PG-7V: tube 950 x 40 (mm). Muzzle Y +360, venturi end -590, grenade tip +740."""
    tube = lathe('tube', [(360, 20), (-80, 20), (-84, 25), (-430, 25), (-434, 21), (-505, 21), (-580, 41), (-590, 42),
                          (-590, 39), (-585, 37.5), (-505, 18), (360, 18)][::-1], SP, seg=40, bev=0.8)
    for a0, a1 in ((-87, 87), (93, 267)):                 # wooden heat shield, two halves
        lathe('shield', [(-95, 24.5), (-95, 30), (-106, 35), (-405, 35), (-415, 30), (-415, 24.5)], 'wood_laminate',
              seg=24, a0=a0, a1=a1, bev=1.2)
    for y0 in (-120, -390):
        lathe('clamp', [(y0, 34), (y0, 36.5), (y0 + 9, 36.5), (y0 + 9, 34)], SB, seg=40, bev=0.5)
        box('clampscrew', -3, 3, y0, y0 + 9, -42, -35, SB, bev=0.5)
    lathe('vring', [(-500, 20.5), (-500, 23), (-490, 23), (-490, 20.5)], SB, seg=40, bev=0.5)
    # trigger housing, guard, pistol grip
    ext('housing', [(55, -17), (55, -30), (45, -38), (-50, -38), (-58, -30), (-58, -17)], -10, 10, SB, r=3, bev=0.8)
    band('trigger', smooth([(4, -37), (5, -44), (3, -51), (-1, -55)]), 4.5, -3, 3, SB, bev=0.6)
    band('guard', smooth([(32, -37), (31, -50), (24, -59), (4, -61), (-7, -58), (-10, -52)]), 4, -6, 6, SB, bev=0.6)
    ext('pgrip', [(-8, -36), (-14, -142), (-20, -150), (-48, -150), (-54, -142), (-46, -36)], -14, 14, PB,
        r=[0, 6, 4, 4, 6, 0], bev=1.5)
    box('hammerbox', 10, 15, -50, -10, -34, -20, SB, r=2, bev=0.5)
    # front grip with clamp
    lathe('fgclamp', [(160, 19.5), (160, 23.5), (206, 23.5), (206, 19.5)], SB, seg=32, bev=0.6)
    ext('fgrip', [(166, -20), (200, -20), (198, -132), (191, -140), (175, -140), (168, -132)], -13, 13, PB,
        r=[0, 0, 5, 4, 4, 5], bev=1.5)
    # folding iron sights (raised), PGO-7 mount
    box('fsbase', -8, 8, 125, 152, 17, 26, SB, r=2, bev=0.6)
    for s in (-1, 1):
        x0, x1 = sorted((s * 6.5, s * 8.5))
        ext('fsframe', [(130, 25), (146, 25), (143, 64), (133, 64)], x0, x1, SB, r=1, bev=0.3)
    box('fstop', -8.5, 8.5, 132, 144, 61, 64, SB, bev=0.3)
    box('fspost', -1, 1, 136, 140, 25, 58, SB, bev=0.2)
    box('rsbase', -8, 8, -48, -14, 17, 26, SB, r=2, bev=0.6)
    for s in (-1, 1):
        x0, x1 = sorted((s * 1.8, s * 6.5))
        ext('rsleaf', [(-40, 25), (-24, 25), (-26, 58), (-38, 58)], x0, x1, SB, r=1, bev=0.3)
    box('rsbar', -6.5, 6.5, -40, -24, 25, 40, SB, bev=0.3)
    box('pgomount', -28, -18, -95, 15, -12, 14, SB, r=2, bev=0.8)
    ext('pgorail', [(-90, 10), (10, 10), (10, 20), (-90, 20)], -31, -26, SB, r=1, bev=0.4)
    ring('sling_f', (0, 300, -26), (1, 0, 0), 7, 1.5, SB)
    ring('sling_r', (0, -470, -27), (1, 0, 0), 7, 1.5, SB)
    pg7v_parts(lambda t: 740 - t, tmax=400)
    return dict(muzzle=(0, 360, 0),
                grips=dict(grip_r=((20, -25, -100), norm((0, 0.5, -0.87)), [-1, 0, 0]),
                           grip_l=((-20, 183, -105), norm((0, 0.5, -0.87)), [1, 0, 0])),
                checks=[('tube length', tube, 950.0), ('tube diameter', 'tube_d', 40.0)])


def build_pg7v():
    """PG-7V in flight (fins open), length 950, origin at mid-length."""
    pg7v_parts(lambda t: 475 - t)
    return dict(checks=[('length', 'body_y', 950.0)])


WEAPONS = [('w_pm', build_pm, 1024, 1.0), ('w_ak74m', build_ak74m, 2048, 1.0), ('w_svd', build_svd, 2048, 1.6),
           ('w_rpg7', build_rpg7, 2048, 1.75), ('pg7v', build_pg7v, 1024, 1.5)]


# ----------------------------------------------------------------------------- assembly, bake, export material

def select_only(obs, active):
    bpy.ops.object.select_all(action='DESELECT')
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active


def join_parts(name):
    for ob in PARTS:
        if ob['bev'] > 0:
            bv = ob.modifiers.new('bevel', 'BEVEL')
            bv.width = ob['bev'] * MM
            bv.segments = 2
            bv.limit_method = 'ANGLE'
            bv.angle_limit = math.radians(30)
            bv.use_clamp_overlap = True
    select_only(PARTS, PARTS[0])
    bpy.ops.object.convert(target='MESH')
    bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.name = name
    ob.data.name = name
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    lim = math.radians(35)
    for e in bm.edges:
        e.smooth = not (len(e.link_faces) != 2 or e.calc_face_angle(0) > lim)
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(ob.data)
    bm.free()
    wn = ob.modifiers.new('wn', 'WEIGHTED_NORMAL')
    wn.keep_sharp = True
    wn.mode = 'FACE_AREA'
    select_only([ob], ob)
    bpy.ops.object.convert(target='MESH')
    PARTS.clear()
    return ob


def unwrap(ob):
    select_only([ob], ob)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.004)
    bpy.ops.object.mode_set(mode='OBJECT')


def pixels(img):
    w, h = img.size
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    return a.reshape(h, w, 4)


def write_png(path, arr, noncolor=True):
    """arr: (h, w, 3|4) floats, row 0 = BOTTOM (Blender order). Writes 8-bit PNG (RGBA if 4 channels)."""
    h, w, c = arr.shape
    if c == 3:
        arr = np.concatenate([arr, np.ones((h, w, 1), np.float32)], 2)
    img = bpy.data.images.new('_w', w, h, alpha=(c == 4))
    if noncolor:
        img.colorspace_settings.name = 'Non-Color'
    img.pixels.foreach_set(np.clip(arr, 0, 1).astype(np.float32).ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)


def cycles_device():
    """Metal GPU when present (session only: a background run does not save the preferences)."""
    try:
        p = bpy.context.preferences.addons['cycles'].preferences
        p.compute_device_type = 'METAL'
        p.get_devices()
        gpus = [d for d in p.devices if d.type == 'METAL']
        for d in p.devices:
            d.use = d.type == 'METAL'
        return 'GPU' if gpus else 'CPU'
    except (KeyError, TypeError, AttributeError):
        return 'CPU'


def bake(ob, root, res):
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = cycles_device()
    sc.render.bake.margin = max(4, res // 256)
    sc.render.bake.margin_type = 'EXTEND'
    sc.render.bake.use_clear = True
    sc.render.bake.target = 'IMAGE_TEXTURES'
    sc.world.light_settings.distance = 0.08
    for o in sc.objects:
        o.hide_render = o is not ob
    select_only([ob], ob)
    spp = dict(col=64, rough=32, metal=16, normal=32, ao=128)
    if FAST:
        spp = {k: 8 for k in spp}
    imgs = {}
    for p in ('col', 'rough', 'metal', 'normal', 'ao'):
        t = time.time()
        size = res if p in ('col', 'normal') else res // 2      # the AO/roughness/metal map at half size
        img = bpy.data.images.new(f'{root}_{p}', size, size, alpha=False)
        if p != 'col':
            img.colorspace_settings.name = 'Non-Color'
        set_pass(p, img)
        sc.cycles.samples = spp[p]
        if p in ('col', 'rough', 'metal'):
            bpy.ops.object.bake(type='EMIT')
        elif p == 'normal':
            bpy.ops.object.bake(type='NORMAL', normal_space='TANGENT')
        else:
            bpy.ops.object.bake(type='AO')
        imgs[p] = img
        print(f'  bake {root} {p} {res}px {spp[p]} spp {time.time() - t:.1f}s', flush=True)
    set_pass('normal', None)
    for o in sc.objects:
        o.hide_render = False
    paths = dict(col=os.path.join(TEX, f'{root}_color.jpg'), orm=os.path.join(TEX, f'{root}_orm.png'),
                 nrm=os.path.join(TEX, f'{root}_normal.png'))
    c = imgs['col']
    c.filepath_raw = paths['col']
    c.file_format = 'JPEG'
    c.save(quality=90)
    ao = pixels(imgs['ao'])[..., 0]
    for _ in range(2):       # light denoise of the 128-sample AO (3 x 3 box)
        ao = sum(np.roll(np.roll(ao, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9
    orm = np.dstack([ao, pixels(imgs['rough'])[..., 0], pixels(imgs['metal'])[..., 0]])
    write_png(paths['orm'], orm)
    write_png(paths['nrm'], pixels(imgs['normal'])[..., :3])
    for img in imgs.values():
        bpy.data.images.remove(img)
    return paths


def gltf_output_group():
    ng = bpy.data.node_groups.get('glTF Material Output')
    if ng is None:
        ng = bpy.data.node_groups.new('glTF Material Output', 'ShaderNodeTree')
        ng.interface.new_socket('Occlusion', in_out='INPUT', socket_type='NodeSocketFloat')
    return ng


def export_material(root, paths):
    m = bpy.data.materials.new(root)
    m.use_nodes = True
    nt = m.node_tree
    N = nt.nodes
    bsdf = next(n for n in N if n.type == 'BSDF_PRINCIPLED')

    def tex(path, noncolor, y):
        n = N.new('ShaderNodeTexImage')
        n.image = bpy.data.images.load(path)
        if noncolor:
            n.image.colorspace_settings.name = 'Non-Color'
        n.location = (-700, y)
        return n

    col = tex(paths['col'], False, 300)
    nt.links.new(col.outputs['Color'], bsdf.inputs['Base Color'])
    orm = tex(paths['orm'], True, 0)
    sep = N.new('ShaderNodeSeparateColor')
    nt.links.new(orm.outputs['Color'], sep.inputs['Color'])
    nt.links.new(sep.outputs['Green'], bsdf.inputs['Roughness'])
    nt.links.new(sep.outputs['Blue'], bsdf.inputs['Metallic'])
    g = N.new('ShaderNodeGroup')
    g.node_tree = gltf_output_group()
    nt.links.new(sep.outputs['Red'], g.inputs['Occlusion'])
    nrm = tex(paths['nrm'], True, -300)
    nm = N.new('ShaderNodeNormalMap')
    nt.links.new(nrm.outputs['Color'], nm.inputs['Color'])
    nt.links.new(nm.outputs['Normal'], bsdf.inputs['Normal'])
    return m


def make_weapon(root, fn, res, segk):
    t0 = time.time()
    SEGK[0] = segk
    info = fn()
    tube_d = None
    checks = []
    for label, src, target in info['checks']:
        if isinstance(src, bpy.types.Object):          # measured on one part before the join
            lo, hi = bbox_mm([src])
            checks.append((label, hi.y - lo.y, target))
            tube_d = 2 * max(abs(v.co.x) for v in src.data.vertices if v.co.y > 0.1) / MM   # front part
        else:
            checks.append((label, src, target))
    body = join_parts(root + '_body')
    lo, hi = bbox_mm([body])
    meas = dict(body_x=hi.x - lo.x, body_y=hi.y - lo.y, body_z=hi.z - lo.z, tube_d=tube_d)
    checks = [(l, meas[s] if isinstance(s, str) else s, t) for l, s, t in checks]
    rob = link(bpy.data.objects.new(root, None))
    rob.empty_display_size = 0.05
    body.parent = rob
    if 'muzzle' in info:
        e = link(bpy.data.objects.new('muzzle', None))
        e.location = Vector(info['muzzle']) * MM
        e['role'] = 'muzzle'
        e.empty_display_size = 0.02
        e.parent = rob
        for gname, (pos, fwd, palm) in info['grips'].items():
            e = link(bpy.data.objects.new(gname, None))
            y = Vector(fwd).normalized()
            z = Vector(palm)
            z = (z - y * z.dot(y)).normalized()
            x = y.cross(z)
            e.matrix_world = Matrix.Translation(Vector(pos) * MM) @ Matrix((x, y, z)).transposed().to_4x4()
            e['role'] = gname
            e['fwd'] = [round(c, 4) for c in fwd]
            e['palm'] = [round(c, 4) for c in palm]
            e.empty_display_size = 0.02
            e.parent = rob
    unwrap(body)
    paths = bake(body, root, 512 if FAST else res)
    mat = export_material(root, paths)
    body.data.materials.clear()
    body.data.materials.append(mat)
    for p in body.data.polygons:
        p.material_index = 0
    tris = sum(len(p.vertices) - 2 for p in body.data.polygons)
    return dict(root=rob, body=body, tris=tris, checks=checks, info=info, time=time.time() - t0)


# ----------------------------------------------------------------------------- previews

def setup_preview_world():
    sc = bpy.context.scene
    w = sc.world
    w.use_nodes = True
    nt = w.node_tree
    N = nt.nodes
    N.clear()
    out = N.new('ShaderNodeOutputWorld')
    bg = N.new('ShaderNodeBackground')
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    nt.links.new(tc.outputs['Generated'], sep.inputs[0])
    rp = N.new('ShaderNodeValToRGB')
    rp.color_ramp.elements[0].position = 0.35
    rp.color_ramp.elements[0].color = (0.03, 0.03, 0.032, 1)
    rp.color_ramp.elements[1].position = 0.8
    rp.color_ramp.elements[1].color = (0.75, 0.78, 0.82, 1)
    mr = N.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = -1
    nt.links.new(sep.outputs['Z'], mr.inputs['Value'])
    nt.links.new(mr.outputs[0], rp.inputs['Fac'])
    nt.links.new(rp.outputs['Color'], bg.inputs['Color'])
    bg.inputs['Strength'].default_value = 0.4
    nt.links.new(bg.outputs[0], out.inputs['Surface'])


def render_previews(res):
    sc = bpy.context.scene
    try:
        sc.render.engine = 'BLENDER_EEVEE'
    except TypeError:
        sc.render.engine = 'BLENDER_EEVEE_NEXT'
    sc.eevee.taa_render_samples = 32
    sc.render.resolution_x, sc.render.resolution_y = 1600, 450
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'PNG'
    sc.render.film_transparent = False
    setup_preview_world()
    cam = link(bpy.data.objects.new('cam', bpy.data.cameras.new('cam')))
    sc.camera = cam
    lights = []
    for nm, loc, pw, sz in (('key', (1.2, -1.0, 1.6), 400, 1.2), ('fill', (-1.4, 0.6, 0.6), 120, 2.0),
                            ('rim', (0.3, 1.8, 1.2), 250, 0.8), ('under', (0.8, 0, -1.2), 50, 2.0)):
        ld = bpy.data.lights.new(nm, 'AREA')
        ld.energy = pw
        ld.size = sz
        lo = link(bpy.data.objects.new(nm, ld))
        lights.append((lo, Vector(loc)))
    for r in res:
        rob = r['root']
        for o in sc.objects:
            if o.type == 'MESH':
                o.hide_render = o is not r['body']
        lo, hi = bbox_mm([r['body']])
        lo, hi = lo * MM, hi * MM
        c = (lo + hi) / 2
        L = max(hi.y - lo.y, 0.2)
        for lo_, rel in lights:
            lo_.location = c + rel * max(L, 0.4)
            lo_.rotation_euler = (c - lo_.location).to_track_quat('-Z', 'Y').to_euler()
            lo_.data.energy = {'key': 180, 'fill': 45, 'rim': 120, 'under': 15}[lo_.name] * max(L, 0.4) ** 2
        shots = []
        for view in ('side', 'q34'):
            if view == 'side':
                cam.data.type = 'ORTHO'
                cam.data.ortho_scale = max(L * 1.08, (hi.z - lo.z) * 1.08 * 1600 / 450)
                cam.location = c + Vector((2.0, 0, 0))
                cam.rotation_euler = Vector((-1, 0, 0)).to_track_quat('-Z', 'Y').to_euler()
            else:
                cam.data.type = 'PERSP'
                cam.data.lens = 50
                cam.data.sensor_fit = 'HORIZONTAL'
                d = Vector((0.8, 0.4, 0.45)).normalized()
                dist = max(L * 1.15, (hi.z - lo.z) * 1.5 * 1600 / 450) / (36 / 50)
                cam.location = c + d * dist
                cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
            cam.data.clip_start = 0.01
            cam.data.clip_end = 20
            path = os.path.join(PREV, f'_tmp_{view}.png')
            sc.render.filepath = path
            bpy.ops.render.render(write_still=True)
            img = bpy.data.images.load(path)
            shots.append(pixels(img).copy())
            bpy.data.images.remove(img)
            os.remove(path)
        # rows are bottom-up: the 3/4 view first gives it the lower half
        out = np.concatenate([shots[1], shots[0]], 0)
        p = os.path.join(PREV, f'weapons_{rob.name}.png')
        write_png(p, out[..., :3], noncolor=True)
        print('  preview', p, flush=True)
    for o in sc.objects:
        o.hide_render = False
    for lo_, _ in lights:
        bpy.data.objects.remove(lo_, do_unlink=True)
    bpy.data.objects.remove(cam, do_unlink=True)


# ----------------------------------------------------------------------------- glTF export

def export_glb(results):
    os.makedirs(RAW, exist_ok=True)
    path = os.path.join(RAW, 'weapons.glb')
    obs = []
    for r in results:
        obs += [r['root']] + list(r['root'].children)
    select_only(obs, obs[0])
    op = bpy.ops.export_scene.gltf
    valid = set(op.get_rna_type().properties.keys())
    kw = dict(filepath=path, export_format='GLB', use_selection=True, export_extras=True, export_yup=True,
              export_apply=True, export_tangents=False, export_animations=False,
              export_image_format='AUTO',
              export_cameras=False, export_lights=False, export_texcoords=True, export_normals=True,
              export_materials='EXPORT', export_morph=False, export_skins=False)
    op(**{k: v for k, v in kw.items() if k in valid})
    # Blender object names must be unique (muzzle.001 ...): give every empty its plain role name in the glTF
    data = open(path, 'rb').read()
    jlen = struct.unpack_from('<I', data, 12)[0]
    js = json.loads(data[20:20 + jlen])
    for n in js.get('nodes', []):
        n['name'] = re.sub(r'\.\d{3}$', '', n.get('name', ''))
    jb = json.dumps(js, separators=(',', ':')).encode()
    jb += b' ' * (-len(jb) % 4)
    rest = data[20 + jlen:]
    out = struct.pack('<4sII', b'glTF', 2, 12 + 8 + len(jb) + len(rest)) + struct.pack('<I4s', len(jb), b'JSON') + jb + rest
    open(path, 'wb').write(out)
    return path


# ----------------------------------------------------------------------------- FX atlases (numpy)

def rgbh(h):
    return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)


def sstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def seed(s):
    K['RNG'] = np.random.default_rng(s)
    return K['RNG']


def grid(n):
    c = (np.arange(n) + 0.5) / n * 2 - 1
    v, u = np.meshgrid(-c, c, indexing='ij')   # row 0 = top: v = +1 at the top
    return u, v


def seg_dist(u, v, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = np.clip(((u - ax) * dx + (v - ay) * dy) / max(dx * dx + dy * dy, 1e-9), 0, 1)
    return np.hypot(u - ax - t * dx, v - ay - t * dy)


def cracks(u, v, rng, n, r0, r1, width, jag=0.25):
    """Radial jagged crack lines; returns intensity 0..1."""
    out = np.zeros_like(u)
    for _ in range(n):
        a = rng.uniform(0, 2 * np.pi)
        L = rng.uniform(r1 * 0.5, r1)
        r = r0
        p = (r * np.cos(a), r * np.sin(a))
        w = width
        while r < L:
            r += rng.uniform(0.04, 0.09)
            a += rng.normal(0, jag * 0.3)
            q = (r * np.cos(a), r * np.sin(a))
            out = np.maximum(out, 1 - sstep(w * 0.4, w, seg_dist(u, v, p, q)))
            p = q
            w *= 0.93
            if rng.random() < 0.15 and r < L * 0.8:     # branch
                b = a + rng.choice([-1, 1]) * rng.uniform(0.3, 0.7)
                q2 = ((r + 0.12) * np.cos(b), (r + 0.12) * np.sin(b))
                out = np.maximum(out, 0.8 * (1 - sstep(w * 0.3, w * 0.8, seg_dist(u, v, p, q2))))
    return out


def tile_crater(s, core, rim, chip_r=0.55, hole_r=0.12, irr=0.35, ncr=6, crl=0.85, aniso=1.0, soft=False, dust=None):
    rng = seed(s)
    u, v = grid(256)
    uu = u / aniso
    r = np.hypot(uu, v)
    n1, n2, n3 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 8, 4, seed=f'decal_{s}:1'), fbm(256, 256, 16, 3, seed=f'decal_{s}:2')
    edge = chip_r * (1 + irr * (n1 - 0.5) * 2)
    chip = 1 - sstep(edge - 0.02, edge + (0.12 if soft else 0.01), r)
    hedge = hole_r * (1 + 0.6 * (n2 - 0.5))
    hole = 1 - sstep(hedge * 0.75, hedge * 1.15, r)
    depth = np.clip(1 - r / np.maximum(edge, 1e-3), 0, 1)
    terr = np.floor((depth + 0.25 * n3) * 4) / 4                 # stepped chipped layers
    h = -chip * (0.35 * depth ** 0.7 + 0.12 * terr) - hole * 0.6 + 0.06 * np.exp(-((r - edge) / 0.03) ** 2)
    h += chip * 0.06 * (n3 - 0.5)
    cr = cracks(u, v, rng, ncr, hole_r * 0.8, crl, 0.009) * 0.7 if ncr else np.zeros_like(u)
    shade = np.clip(1 - 0.35 * depth - 0.25 * terr + 0.15 * (n3 - 0.5), 0.3, 1.1)
    col = rim[None, None, :] * shade[..., None]
    col = col * (1 - hole[..., None]) + core[None, None, :] * hole[..., None] * (0.8 + 0.3 * n2[..., None])
    col = col * (1 - 0.7 * cr[..., None])
    a = np.maximum(np.maximum(chip, hole), cr * 0.9)
    if dust is not None:                                          # faint powder/dirt halo
        halo = (1 - sstep(edge * 0.9, edge * 1.9, r)) * (0.5 + 0.5 * n2) * 0.35
        col = col * (1 - (halo * (1 - a))[..., None]) + dust * (halo * (1 - a))[..., None]
        a = np.maximum(a, halo)
    h -= cr * 0.08
    return col, a, h


def tile_wood(s, core, light, hole_r=0.11):
    rng = seed(s)
    u, v = grid(256)
    n1, n2 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 8, 4, aniso=(4, 1), seed=f'decal_{s}:1')
    r = np.hypot(u, v)
    ang = np.arctan2(v, u)
    # splintered area: long along the grain (u), short across it
    reach = 0.2 + 0.55 * np.abs(np.cos(ang)) ** 6 + 0.12 * (n1 - 0.5)
    spl = np.zeros_like(u)
    for _ in range(14):
        sgn = rng.choice([-1, 1])
        a = rng.normal(0, 0.22) + (0 if sgn > 0 else np.pi)
        L = rng.uniform(0.3, 0.85)
        w = rng.uniform(0.015, 0.04)
        p0 = (hole_r * np.cos(a), hole_r * np.sin(a))
        p1 = (L * np.cos(a), L * np.sin(a))
        d = seg_dist(u, v, p0, p1)
        t = np.clip(r / L, 0, 1)
        spl = np.maximum(spl, (1 - sstep(w * (1 - t) * 0.5, w * (1 - t) + 1e-3, d)))
    chip = 1 - sstep(reach * 0.75, reach, r)
    hole = 1 - sstep(hole_r * (0.8 + 0.4 * (n1 - 0.5)), hole_r * 1.2, r)
    a = np.clip(np.maximum(np.maximum(chip * 0.95, spl), hole), 0, 1)
    grain = 0.75 + 0.35 * n2
    col = light[None, None, :] * grain[..., None]
    col = col * (1 - 0.3 * (chip * (1 - spl))[..., None])
    col = col * (1 - hole[..., None]) + core[None, None, :] * hole[..., None]
    h = 0.25 * spl - 0.3 * chip * (1 - r / 0.8) - 0.7 * hole + 0.05 * n2
    return col, a, h


def tile_metal(s):
    seed(s)
    u, v = grid(256)
    n1 = fbm(256, 256, 6, 4, seed=f'decal_{s}:0')
    r = np.hypot(u, v) * (1 + 0.15 * (n1 - 0.5))
    dent = np.exp(-(r / 0.2) ** 2)
    ring = np.exp(-((r - 0.23) / 0.06) ** 2)
    scuff = 1 - sstep(0.3, 0.5, r)
    col = rgbh('#9a9ea2')[None, None, :] * (0.75 + 0.5 * ring[..., None]) * (1 - 0.45 * dent[..., None])
    col = col + rgbh('#4a4a48')[None, None, :] * 0.3 * dent[..., None]
    a = np.clip(np.maximum(ring * 1.1, dent) * 0.95 + 0.4 * scuff * n1, 0, 1)
    h = -0.6 * dent + 0.15 * ring
    return col, a, h


def tile_blood(s, kind):
    rng = seed(s)
    u, v = grid(256)
    n1, n2 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 12, 3, seed=f'decal_{s}:1')
    c0, c1 = rgbh('#5a0a0a'), rgbh('#2a0303')
    m = np.zeros_like(u)
    if kind == 'splat':
        r = np.hypot(u, v)
        m = 1 - sstep(0.32 + 0.22 * (n1 - 0.5) * 2 - 0.01, 0.34 + 0.22 * (n1 - 0.5) * 2, r)
        for _ in range(26):
            a = rng.uniform(0, 2 * np.pi)
            d = rng.uniform(0.38, 0.88)
            rr = rng.uniform(0.012, 0.045) * (1.1 - d * 0.6)
            cx, cy = d * np.cos(a), d * np.sin(a)
            m = np.maximum(m, 1 - sstep(rr * 0.85, rr, np.hypot(u - cx, v - cy)))
            t0 = (cx - 0.12 * np.cos(a), cy - 0.12 * np.sin(a))           # streak toward the centre
            m = np.maximum(m, 1 - sstep(rr * 0.25, rr * 0.5, seg_dist(u, v, t0, (cx, cy))))
    elif kind == 'spray':
        for _ in range(60):
            a = rng.normal(0, 0.28)
            d = rng.uniform(-0.75, 0.85)
            cx, cy = d, d * np.tan(a) * 0.7 + rng.normal(0, 0.05)
            rr = rng.uniform(0.01, 0.05) * (1.15 - 0.5 * abs(d))
            el = 1 + 2.5 * rng.random()
            m = np.maximum(m, 1 - sstep(rr * 0.85, rr, np.hypot((u - cx) / el, v - cy)))
        m = np.maximum(m, (1 - sstep(0.2, 0.32, np.hypot((u + 0.55) / 1.3, v))) * (n1 > 0.42))
    else:   # drops
        for _ in range(6):
            cx, cy = rng.uniform(-0.55, 0.55, 2)
            rr = rng.uniform(0.06, 0.16)
            ang = np.arctan2(v - cy, u - cx)
            crown = rr * (1 + 0.18 * np.maximum(0, np.sin(ang * rng.integers(7, 12) + rng.uniform(0, 6))) ** 3)
            d = np.hypot(u - cx, v - cy)
            m = np.maximum(m, 1 - sstep(crown * 0.92, crown, d))
            for _ in range(5):
                b = rng.uniform(0, 2 * np.pi)
                q = (cx + rr * 1.6 * np.cos(b), cy + rr * 1.6 * np.sin(b))
                m = np.maximum(m, 1 - sstep(0.006, 0.012, np.hypot(u - q[0], v - q[1])))
    from_edge = np.clip(m * 2.2 - 0.1, 0, 1)
    t = np.clip(0.55 + 0.6 * (n2 - 0.5) - 0.4 * from_edge, 0, 1)        # darker (dried) at the edges
    col = c0[None, None, :] * (1 - t[..., None]) + c1[None, None, :] * t[..., None]
    a = m * 0.94
    h = 0.15 * m + 0.05 * n2 * m
    return col, a, h


def tile_scorch(s):
    seed(s)
    u, v = grid(256)
    n1 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0')
    r = np.hypot(u, v)
    ang = np.arctan2(v, u)
    n2 = fbm(256, 256, 8, 4, seed=f'decal_{s}:1')
    streak = 0.5 + 0.5 * np.sin(ang * 17 + 9 * n1) * np.sin(ang * 7 + 5 * n2)
    a = np.clip((1 - sstep(0.1, 0.95, r + 0.35 * (n1 - 0.5))) * (0.8 + 0.2 * streak) * (0.8 + 0.4 * n2), 0, 1) * 0.95
    col = rgbh('#141210')[None, None, :] * (0.8 + 0.5 * n1[..., None])
    return col, a, 0.03 * n1


def tile_wound_cloth(s):
    rng = seed(s)
    u, v = grid(256)
    n1, n2 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 24, 3, seed=f'decal_{s}:1')
    r = np.hypot(u, v)
    ang = np.arctan2(v, u)
    fray = 0.12 * (1 + 0.35 * np.sin(ang * 13 + 4 * n1) + 0.3 * (n2 - 0.5))
    hole = 1 - sstep(fray * 0.85, fray, r)
    fib = np.zeros_like(u)
    for _ in range(40):
        a = rng.uniform(0, 2 * np.pi)
        p0 = (0.1 * np.cos(a), 0.1 * np.sin(a))
        L = rng.uniform(0.13, 0.22)
        b = a + rng.normal(0, 0.3)
        fib = np.maximum(fib, 1 - sstep(0.003, 0.008, seg_dist(u, v, p0, (L * np.cos(b), L * np.sin(b)))))
    soak_r = 0.68 * (1 + 0.25 * (n1 - 0.5) * 2)
    soak = (1 - sstep(soak_r * 0.6, soak_r, r))
    col = rgbh('#4a0808')[None, None, :] * (0.7 + 0.5 * n2[..., None]) * (1 - 0.3 * sstep(0.3, 0.8, r)[..., None])
    col = col * (1 - hole[..., None]) + rgbh('#120202')[None, None, :] * hole[..., None]
    col = col * (1 - 0.4 * fib[..., None])
    a = np.clip(np.maximum(soak * 0.85, np.maximum(hole, fib * 0.9)), 0, 1)
    h = -0.6 * hole + 0.1 * fib - 0.05 * soak
    return col, a, h


def tile_wound_skin(s):
    seed(s)
    u, v = grid(256)
    n1, n2 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 16, 3, seed=f'decal_{s}:1')
    r = np.hypot(u, v) * (1 + 0.2 * (n1 - 0.5))
    hole = 1 - sstep(0.07, 0.1, r)
    raw = 1 - sstep(0.14, 0.2, r)
    bruise = 1 - sstep(0.25, 0.8, r)
    col = rgbh('#5a2030')[None, None, :] * (0.8 + 0.4 * n2[..., None])
    col = col * (1 - raw[..., None]) + rgbh('#7a1010')[None, None, :] * raw[..., None]
    col = col * (1 - hole[..., None]) + rgbh('#2a0202')[None, None, :] * hole[..., None]
    a = np.clip(np.maximum(bruise * 0.55, np.maximum(raw * 0.95, hole)), 0, 1)
    h = -0.7 * hole + 0.1 * (raw - hole)
    return col, a, h


def tile_scuff(s):
    rng = seed(s)
    u, v = grid(256)
    n1, n2 = fbm(256, 256, 4, 5, seed=f'decal_{s}:0'), fbm(256, 256, 20, 3, seed=f'decal_{s}:1')
    r = np.hypot(u, v)
    area = 1 - sstep(0.3 + 0.2 * (n1 - 0.5), 0.6 + 0.2 * (n1 - 0.5), r)
    tear = 1 - sstep(0.06 + 0.04 * n2, 0.1 + 0.04 * n2, r)
    fib = np.zeros_like(u)
    for _ in range(50):
        a = rng.uniform(0, 2 * np.pi)
        d = rng.uniform(0.05, 0.4)
        p0 = (d * np.cos(a), d * np.sin(a))
        b = rng.uniform(0, 2 * np.pi)
        L = rng.uniform(0.04, 0.12)
        fib = np.maximum(fib, 1 - sstep(0.003, 0.007, seg_dist(u, v, p0, (p0[0] + L * np.cos(b), p0[1] + L * np.sin(b)))))
    col = rgbh('#7a7c68')[None, None, :] * (0.85 + 0.3 * n2[..., None])
    col = col * (1 - tear[..., None]) + rgbh('#2a2c22')[None, None, :] * tear[..., None]
    col = col * (1 - fib[..., None]) + rgbh('#9a9c86')[None, None, :] * fib[..., None]
    a = np.clip(np.maximum(area * 0.7, np.maximum(tear, fib * 0.9)), 0, 1)
    h = -0.3 * tear + 0.15 * fib + 0.05 * n2 * area
    return col, a, h


def make_decals():
    pl_core, pl_rim, pl_dust = rgbh('#3a3836'), rgbh('#d8d4cc'), rgbh('#8a857c')
    tiles = [
        tile_crater(101, pl_core, pl_rim, 0.55, 0.12, 0.35, 6, 0.85, dust=pl_dust),
        tile_crater(102, pl_core, pl_rim, 0.62, 0.13, 0.5, 8, 0.9, aniso=1.25, dust=pl_dust),
        tile_crater(103, rgbh('#1e1c1a'), rgbh('#5a544c'), 0.32, 0.16, 0.25, 0, 0, soft=True),
        tile_crater(104, rgbh('#7a3a26'), rgbh('#c06a4a'), 0.7, 0.14, 0.45, 4, 0.8, dust=rgbh('#8a4a36')),
        tile_wood(105, rgbh('#2a1a10'), rgbh('#a07850')),
        tile_wood(106, rgbh('#2a1a10'), rgbh('#a07850'), 0.09),
        tile_metal(107),
        tile_crater(108, rgbh('#4a4844'), rgbh('#c8c0b0'), 0.3, 0.1, 0.3, 11, 0.98),
        tile_crater(109, rgbh('#2a2a28'), rgbh('#6a6a66'), 0.5, 0.15, 0.45, 0, 0, soft=True, dust=rgbh('#3a3a38')),
        tile_blood(110, 'splat'),
        tile_blood(111, 'spray'),
        tile_blood(112, 'drops'),
        tile_scorch(113),
        tile_wound_cloth(114),
        tile_wound_skin(115),
        tile_scuff(116),
    ]
    # ceramic chip (tile 7): white glaze rim around the chipped biscuit, long star cracks
    col, a, h = tiles[7]
    tiles[7] = (col, a, h)
    T = 256
    C = np.zeros((4 * T, 4 * T, 4), np.float32)
    H = np.zeros((4 * T, 4 * T), np.float32)
    for i, (col, a, h) in enumerate(tiles):
        rr, cc = divmod(i, 4)
        # fade every tile to 0 at its border (no bleeding between tiles)
        u, v = grid(T)
        fade = 1 - sstep(0.9, 0.99, np.maximum(np.abs(u), np.abs(v)))
        C[rr * T:(rr + 1) * T, cc * T:(cc + 1) * T, :3] = np.clip(col, 0, 1)
        C[rr * T:(rr + 1) * T, cc * T:(cc + 1) * T, 3] = np.clip(a * fade, 0, 1)
        H[rr * T:(rr + 1) * T, cc * T:(cc + 1) * T] = h * fade
    flip = C[::-1]                       # Blender rows are bottom-up
    write_png(os.path.join(FXD, 'decals.png'), flip, noncolor=False)
    n = height_to_normal(H[::-1].astype(np.float64), 12.0)
    write_png(os.path.join(FXD, 'decals_n.png'), n.astype(np.float32))
    return C, n


def make_particles():
    T = 128
    u, v = grid(T)
    r = np.hypot(u, v)
    ang = np.arctan2(v, u)
    out = np.zeros((2 * T, 4 * T, 4), np.float32)

    def put(i, rgb, a):
        rr, cc = divmod(i, 4)
        fade = 1 - sstep(0.92, 1.0, np.maximum(np.abs(u), np.abs(v)))
        out[rr * T:(rr + 1) * T, cc * T:(cc + 1) * T, :3] = np.clip(rgb, 0, 1)
        out[rr * T:(rr + 1) * T, cc * T:(cc + 1) * T, 3] = np.clip(a * fade, 0, 1)

    white = np.ones((T, T, 3), np.float32)
    seed(201)
    n1, n2 = fbm(T, T, 3, 5, seed='particle_201:0'), fbm(T, T, 6, 4, seed='particle_201:1')
    put(0, white * (0.85 + 0.15 * n2[..., None]), (1 - sstep(0.15, 0.95, r)) ** 1.5 * (0.55 + 0.45 * n1))
    seed(202)
    n1, n2 = fbm(T, T, 4, 5, seed='particle_202:0'), fbm(T, T, 10, 3, seed='particle_202:1')
    put(1, white * (0.8 + 0.2 * n2[..., None]), (1 - sstep(0.1, 0.9, r)) * sstep(0.3, 0.7, n1 + 0.25 * (1 - r)))
    # spark streak along the tile X axis (stretch the quad along the velocity)
    put(2, white, np.exp(-(v / 0.07) ** 2) * (1 - sstep(0.4, 0.95, np.abs(u))) + 0.6 * np.exp(-(r / 0.08) ** 2))
    shade = 0.75 + 0.25 * np.clip(-(u + v) * 0.6 + 0.4, 0, 1) + 0.6 * np.exp(-(np.hypot(u + 0.25, v - 0.25) / 0.12) ** 2)
    put(3, white * shade[..., None], 1 - sstep(0.55, 0.65, r))
    rng = seed(204)
    poly = [(np.cos(t) * rng.uniform(0.35, 0.8), np.sin(t) * rng.uniform(0.25, 0.6))
            for t in np.sort(rng.uniform(0, 2 * np.pi, 7))]
    inside = np.ones_like(u, bool)
    for i in range(len(poly)):
        (ax, ay), (bx, by) = poly[i], poly[(i + 1) % len(poly)]
        inside &= (bx - ax) * (v - ay) - (by - ay) * (u - ax) >= 0
    facet = 0.7 + 0.3 * (np.sin(ang * 3) * 0.5 + 0.5)
    put(4, white * facet[..., None], inside.astype(np.float32))
    glit = np.exp(-(r / 0.07) ** 2) + 0.8 * np.exp(-(u / 0.02) ** 2) * np.exp(-(v / 0.6) ** 2) \
        + 0.8 * np.exp(-(v / 0.02) ** 2) * np.exp(-(u / 0.6) ** 2)
    put(5, white, np.clip(glit, 0, 1))
    # muzzle flash, side view: plume from the left edge (muzzle) toward +X
    seed(206)
    n1 = fbm(T, T, 4, 4, seed='particle_206:0')
    x = (u + 1) / 2
    width = 0.12 + 0.35 * np.sin(np.clip(x, 0, 1) * np.pi) ** 0.8 * (0.8 + 0.4 * n1)
    lobes = 0.75 + 0.25 * np.cos(x * 18)
    core = np.clip(1 - np.abs(v) / np.maximum(width * lobes, 1e-3), 0, 1) * (1 - sstep(0.75, 1.0, x))
    heat = core ** 0.6
    col = np.stack([np.ones_like(u), 0.35 + 0.65 * heat, 0.08 + 0.9 * heat ** 3], -1)
    put(6, col, np.clip(core * 1.4, 0, 1))
    # muzzle flash, front: 5-point star
    k = 0.5 + 0.5 * np.cos(5 * ang + 0.3)
    rad = 0.25 + 0.65 * k ** 3
    core = np.clip(1 - r / rad, 0, 1)
    heat = core ** 0.6
    col = np.stack([np.ones_like(u), 0.35 + 0.65 * heat, 0.08 + 0.9 * heat ** 3], -1)
    put(7, col, np.clip(core * 1.5 + 0.8 * np.exp(-(r / 0.15) ** 2), 0, 1))
    write_png(os.path.join(FXD, 'particles.png'), out[::-1], noncolor=False)


# ----------------------------------------------------------------------------- main

def main():
    t0 = time.time()
    clear_scene()
    sc = bpy.context.scene
    if sc.world is None:
        sc.world = bpy.data.worlds.new('World')
    if FX_ONLY:
        make_decals()
        make_particles()
        print(f'fx atlases written to {FXD}', flush=True)
        return
    for cls in CLS:
        src_material(cls)
    results = []
    for root, fn, res, segk in WEAPONS:
        if ONLY and root not in ONLY:
            continue
        r = make_weapon(root, fn, res, segk)
        r['root'].hide_set(False)
        results.append(r)
        # park each finished weapon so the next one bakes alone (bake hides every other object)
        print(f'{root}: {r["tris"]} triangles ({r["time"]:.0f}s)', flush=True)
    render_previews(results)
    print('\nroot        triangles   check')
    for r in results:
        cs = '; '.join(f'{l} {m:.1f} mm vs {t:.2f} ({(m / t - 1) * 100:+.1f} %)' for l, m, t in r['checks'])
        print(f'{r["root"].name:10s} {r["tris"]:9d}   {cs}')
        g = r['info'].get('grips', {})
        for k, (pos, fwd, palm) in g.items():
            print(f'    {k}: pos {tuple(round(c / 1000, 3) for c in pos)} fwd {[round(c, 3) for c in fwd]} '
                  f'palm {[round(c, 3) for c in palm]}')
    if not ONLY:
        p = export_glb(results)
        print(f'\n{p}: {os.path.getsize(p) / 1e6:.2f} MB')
        make_decals()
        make_particles()
        for f in ('decals.png', 'decals_n.png', 'particles.png'):
            print(f'  fx/{f}: {os.path.getsize(os.path.join(FXD, f)) / 1e3:.0f} kB')
    print(f'done in {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    main()

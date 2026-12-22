"""Builds the Blender scene of build_kvartal.py and renders its views (Cycles).

A view: (kind, …). `sv` = the pose of a Google Street View panorama (lat, lon, heading, pitch, vertical fov), for the
comparison with the photo; `cam` = eye and target in game x, z and the height above the ground there; `in` = eye and
target in the frame of a building; `cut` = a plan: an orthographic view from above, cut at a height.
"""
import json, math, os, sys
import bpy
import numpy as np
from geo import Frame as Geo
from kv_lib import BASE, Frame

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN = '/Users/meinart/Development/gamedev/kalkune-16' if not os.path.exists(os.path.join(ROOT, 'data/town/ground.bin')) else ROOT
TEX = os.path.join(ROOT, 'blender', 'tex')
if not os.path.exists(os.path.join(TEX, 'grass.jpg')):
    TEX = os.path.join(MAIN, 'blender', 'tex')
GEO = Geo(os.path.join(MAIN, 'data', 'ground.json'))
GJ = json.load(open(os.path.join(MAIN, 'data/town/ground.json')))
GRID = np.fromfile(os.path.join(MAIN, 'data/town/ground.bin'), '<i2').reshape(GJ['nz'], GJ['nx'])
UNIT = .01
AREA = (-30, 320, -440, -140)                                 # game x0, x1, z0, z1


def ground(x, z):
    fx, fz = (x - GJ['x0']) / GJ['cell'], (z - GJ['z0']) / GJ['cell']
    i, j = int(fx), int(fz); u, v = fx - i, fz - j
    g = GRID[j:j + 2, i:i + 2] * UNIT + GJ['base']
    return float((g[0, 0] * (1 - u) + g[0, 1] * u) * (1 - v) + (g[1, 0] * (1 - u) + g[1, 1] * u) * v)


def lin(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c] + [1]


def boulder_image():
    """Field stones in mortar: round cells of a warped Voronoi pattern, tileable."""
    n, k = 1024, 60
    rng = np.random.default_rng(1890); g = 8
    p = np.array([[(i + .5 + rng.uniform(-.38, .38) + .5 * (j % 2)) / 8, (j + .5 + rng.uniform(-.3, .3)) / 8] for i in range(8) for j in range(8)]) * n % n; k = len(p); col = rng.random((k, 3)); size = rng.uniform(-14, 14, k)
    y, x = np.mgrid[0:n, 0:n]; t = 2 * np.pi / n
    wx = x + 9 * np.sin(3 * y * t + 1) + 5 * np.sin(7 * y * t + 2 * x * t); wy = y + 9 * np.sin(4 * x * t) + 5 * np.sin(6 * x * t + 3 * y * t)
    best = np.full((n, n), 1e9); sec = best.copy(); idx = np.zeros((n, n), int)
    for i, (a, b) in enumerate(p):
        dx, dy = np.abs(wx - a) % n, np.abs(wy - b) % n; d = np.hypot(np.minimum(dx, n - dx), np.minimum(dy, n - dy) * 1.2) + size[i]
        m = d < best; sec = np.where(m, best, np.minimum(sec, d)); idx = np.where(m, i, idx); best = np.where(m, d, best)
    e = (sec - best) / 26; pal = np.array([[.56, .53, .50], [.62, .54, .47], [.50, .49, .49], [.66, .61, .54], [.58, .46, .41], [.47, .45, .42]])
    f = sum(np.sin((a * x + b * y) * t + c) / q for a, b, c, q in ((13, 7, 0, 2), (-19, 23, 1, 3), (41, -29, 2, 4), (67, 53, 3, 5)))
    c = pal[(col[:, 0] * 6).astype(int)][idx] * (.82 + .36 * col[idx][..., 1:2]) + (f * .025)[..., None] + (rng.random((n, n, 1)) - .5) * .09
    r = np.clip(e, 0, 1) ** .5; c = c * (.62 + .42 * r)[..., None]; w = np.clip(e * 7 - .9, 0, 1)[..., None]; c = c * w + (np.array([.60, .55, .47]) + (rng.random((n, n, 1)) - .5) * .1) * (1 - w)
    im = bpy.data.images.new('boulder', n, n); im.pixels.foreach_set(np.dstack([np.clip(c, 0, 1), np.ones((n, n))]).astype(np.float32).ravel()); im.pack()
    return im


def material(name, d):
    tex, _, tint, rough, metal = d
    m = bpy.data.materials.new('kv_' + name); m.use_nodes = True
    nt = m.node_tree; N, L = nt.nodes, nt.links; bs = N['Principled BSDF']; out = N['Material Output']
    if tex in ('@glass', '@glass_dirty'):
        g, t, mix = N.new('ShaderNodeBsdfGlossy'), N.new('ShaderNodeBsdfTransparent'), N.new('ShaderNodeMixShader')
        g.inputs['Roughness'].default_value = .02 if tex == '@glass' else .25; g.inputs['Color'].default_value = (.75, .8, .85, 1)
        t.inputs['Color'].default_value = (.72, .78, .8, 1) if tex == '@glass' else (.55, .54, .48, 1); mix.inputs[0].default_value = .22 if tex == '@glass' else .3
        L.new(t.outputs[0], mix.inputs[1]); L.new(g.outputs[0], mix.inputs[2]); L.new(mix.outputs[0], out.inputs['Surface']); return m
    if tex == '@bulb':
        e = N.new('ShaderNodeEmission'); e.inputs['Color'].default_value = (1, .78, .5, 1); e.inputs['Strength'].default_value = 14; L.new(e.outputs[0], out.inputs['Surface']); return m
    bs.inputs['Roughness'].default_value = rough; bs.inputs['Metallic'].default_value = metal
    if name in ('opal', 'lampshade'):
        bs.inputs['Emission Color'].default_value = lin('#ffdfae'); bs.inputs['Emission Strength'].default_value = 1.6 if name == 'opal' else .5
    if tex:
        im = N.new('ShaderNodeTexImage'); im.image = boulder_image() if tex == '@boulder' else bpy.data.images.load(os.path.join(TEX, tex), check_existing=True); c = im.outputs['Color']
        if tint:
            # the tint keeps the contrast of the texture: colour = texture / its mean x tint
            px = np.empty(len(im.image.pixels), np.float32); im.image.pixels.foreach_get(px); px = px.reshape(-1, 4)[::37, :3]
            mean = np.where(px <= .04045, px / 12.92, ((px + .055) / 1.055) ** 2.4).mean(0); mx = N.new('ShaderNodeMix'); mx.data_type = 'RGBA'; mx.blend_type = 'MULTIPLY'; mx.inputs[0].default_value = 1; mx.clamp_result = False
            a, b = [s for s in mx.inputs if s.type == 'RGBA'][:2]; L.new(c, a); b.default_value = [min(t / max(q, .02), 6) for t, q in zip(lin(tint), mean)] + [1]; c = [s for s in mx.outputs if s.type == 'RGBA'][0]
        L.new(c, bs.inputs['Base Color'])
        if tex == 'wt_mesh.png': L.new(im.outputs['Alpha'], bs.inputs['Alpha'])
        base = os.path.splitext(tex)[0]
        for s in ('_normal.png', '_normal.jpg', '_n.jpg'):
            if os.path.exists(os.path.join(TEX, base + s)):
                ni = N.new('ShaderNodeTexImage'); ni.image = bpy.data.images.load(os.path.join(TEX, base + s), check_existing=True); ni.image.colorspace_settings.name = 'Non-Color'
                nm = N.new('ShaderNodeNormalMap'); nm.inputs['Strength'].default_value = .8; L.new(ni.outputs[0], nm.inputs['Color']); L.new(nm.outputs[0], bs.inputs['Normal']); break
    else:
        bs.inputs['Base Color'].default_value = lin(tint)
    return m


def mesh_object(name, faces, mats, loc=None, origin=None):
    v, f, uv, mi, sm, slots = [], [], [], [], [], []
    for m, fs in faces.items():
        k = len(slots); slots.append(m)
        for pts, u, smooth in fs:
            f.append(list(range(len(v), len(v) + len(pts)))); v += pts; uv += u; mi.append(k); sm.append(smooth)
    me = bpy.data.meshes.new(name); me.from_pydata(v, [], f)
    lay = me.uv_layers.new(name='UVMap'); lay.data.foreach_set('uv', np.array(uv, np.float32).ravel())
    me.polygons.foreach_set('material_index', mi); me.polygons.foreach_set('use_smooth', sm)
    for m in slots: me.materials.append(mats[m])
    me.validate(); o = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(o)
    if any(sm):
        import bmesh
        b = bmesh.new(); b.from_mesh(me); bmesh.ops.remove_doubles(b, verts=b.verts, dist=2e-4); b.to_mesh(me); b.free()
        try: me.set_sharp_from_angle(angle=math.radians(40))
        except AttributeError: pass
    return o


def rot(fr):
    """The matrix of a building frame: its x, y, z axes in Blender."""
    from mathutils import Matrix
    a, b, c = fr.V((1, 0, 0)), fr.V((0, 1, 0)), (0, 0, 1)
    return Matrix(((a[0], b[0], c[0]), (a[1], b[1], c[1]), (a[2], b[2], c[2])))


def doors(b, mats):
    from mathutils import Matrix, Vector
    M = rot(b.f)
    for i, d in enumerate(b.doors):
        if not d['mesh']: continue
        x, y = (d['a'], d['c']) if d['along'] == 'x' else (d['c'], d['a'])
        o = mesh_object(f'door_{b.name}_{i}_{d["kind"]}', d['mesh'].faces, mats)
        ax = Vector((d['dir'], 0, 0)) if d['along'] == 'x' else Vector((0, d['dir'], 0)); sw = Vector((0, d['swing'], 0)) if d['along'] == 'x' else Vector((d['swing'], 0, 0))
        t = math.radians(d['open']); u = ax * math.cos(t) + sw * math.sin(t); n = Vector((-u.y, u.x, 0))
        # the leaf is modelled along Blender +x with its face normal on -y (Frame(0, 0, 0) turns y)
        W = M @ Matrix(((u.x, -n.x, 0), (u.y, -n.y, 0), (0, 0, 1)))
        o.matrix_world = Matrix.Translation(b.f.P(x, y, d['z'])) @ W.to_4x4()


def seg(px, pz, a, b):
    dx, dz = b[0] - a[0], b[1] - a[1]; t = np.clip(((px - a[0]) * dx + (pz - a[1]) * dz) / (dx * dx + dz * dz), 0, 1)
    return np.hypot(px - a[0] - t * dx, pz - a[1] - t * dz)


def inpoly(px, pz, r):
    h = np.zeros(px.shape, bool)
    for (ax, az), (bx, bz) in zip(r, r[1:] + r[:1]):
        with np.errstate(divide='ignore', invalid='ignore'): h ^= ((az > pz) != (bz > pz)) & (px < ax + (pz - az) / (bz - az) * (bx - ax))
    return h


KALK = [(130, -90), (107.5, -118.5), (55.9, -185.2), (12, -240), (-30, -292)]
JUB = [(55.9, -185.2), (85, -203.7), (107, -221.3), (119, -230.8), (141.7, -262.4), (155, -270.2), (168.9, -285.9), (198.7, -338.6)]
SERV = [(155, -270.2), (174.3, -257.2), (194.8, -248.5), (214, -226), (235.6, -204.3), (254.8, -190.3), (300, -160)]
ROADS = [(KALK, 4.0, 'asphalt'), (JUB, 2.9, 'asphalt'), (SERV, 2.6, 'asphalt_old'), ([(55.9, -185.2), (37.3, -167.4), (-2.4, -113)], 4.5, 'asphalt'),
         ([(85, -203.7), (64.2, -227.7), (44.5, -250.4), (45.5, -257.1), (61, -270.8), (66.8, -272.4), (72, -266), (68, -244)], 2.6, 'asphalt_old'),
         ([(-20, -290), (20, -322), (36, -335), (34.2, -342.9), (28.5, -371.5), (24.8, -404), (18.6, -427.5)], 1.9, 'dirt'), ([(107, -221.3), (98, -228)], 1.2, 'asphalt_old')]
COURT = [(37.0, -338.8), (56.6, -345.2), (81.8, -308.6), (69.0, -298.0)]
YARDS = [([(212, -262), (232, -240), (262, -268), (290, -250), (300, -238), (287, -240), (255, -262), (246, -224), (236, -236), (221, -251)], 'dirt'), ([(250, -190), (262, -200), (310, -240), (330, -215), (330, -160), (262, -150)], 'dirt')]


def make_ground(mats, area=AREA, holes=()):
    x0, x1, z0, z1 = area
    nx, nz = x1 - x0, z1 - z0
    xs, zs = np.arange(x0, x1 + 1), np.arange(z0, z1 + 1)
    Z = np.array([[ground(float(x), float(z)) - BASE for x in xs] for z in zs])
    cx, cz = np.meshgrid(xs[:-1] + .5, zs[:-1] + .5)
    names = ['grass']; mi = np.zeros(cx.shape, int)
    def put(mask, n):
        if n not in names: names.append(n)
        mi[mask] = names.index(n)
    for r, n in YARDS: put(inpoly(cx, cz, r), n)
    X, Q = np.meshgrid(xs.astype(float), zs.astype(float))
    for cx0, cz0, deg, r, d in PADS:                          # the floor of a building is above the lowered ground
        t = math.radians(deg); u, w = (X - cx0) * math.cos(t) + (Q - cz0) * math.sin(t), -(X - cx0) * math.sin(t) + (Q - cz0) * math.cos(t)
        Z[(u > r[0] + .05) & (u < r[1] - .05) & (w > r[2] + .05) & (w < r[3] - .05)] -= d
    keep = np.ones(cx.shape, bool)
    for r in holes: keep &= ~((cx > r[0]) & (cx < r[1]) & (cz > r[2]) & (cz < r[3]))
    v = [(float(x), -float(z), float(Z[j, i])) for j, z in enumerate(zs) for i, x in enumerate(xs)]
    f, m = [], []
    for j in range(nz):
        for i in range(nx):
            if keep[j, i]: a = j * (nx + 1) + i; f.append((a, a + nx + 1, a + nx + 2, a + 1)); m.append(int(mi[j, i]))
    me = bpy.data.meshes.new('ground'); me.from_pydata(v, [], f); uv = me.uv_layers.new(name='UVMap')
    co = np.array([v[i] for q in f for i in q], np.float32); t = np.array([mats.TILE.get(names[k], (2, 2))[0] for k in m for _ in range(4)], np.float32)
    uv.data.foreach_set('uv', (co[:, :2] / t[:, None]).ravel()); me.polygons.foreach_set('material_index', m); me.polygons.foreach_set('use_smooth', [True] * len(f))
    for n in names: me.materials.append(mats.made[n])
    bpy.context.scene.collection.objects.link(bpy.data.objects.new('ground', me))


PADS = [(87.15, -178.7, 50, (-8, 8, -5.4, 5.4), .8), (61.37, -209.22, 50, (-8, 8, -5.4, 5.4), .8), (34.24, -241.15, 50, (-8, 8, -5.4, 5.4), .8), (93.45, -237.6, -40, (-11.2, 11.2, -5.95, 5.95), .8),
        (26.11, -196.91, 230, (-16.7, 16.7, -6.85, 6.85), .8), (234.13, -227.28, 50, (-18.2, 18.2, -9.3, 9.3), .8), (234.13, -227.28, 50, (-27.1, -18.2, -3.9, 9.05), .8), (234.13, -227.28, 50, (18.2, 32, -46.1, 9), .8),
        (234.13, -227.28, 50, (-32.3, -27.2, 3.1, 8.1), .8), (234.13, -227.28, 50, (5, 11.2, -33.5, -28), .8), (234.13, -227.28, 50, (-5.5, .9, -59.3, -46.5), .8), (166.43, -230.75, -15.25, (-16.6, 9.6, -3.84, 3.84), .8),
        (166.43, -230.75, -15.25, (-9.3, 19.1, -15, -4), 1.0), (77.88, -223.39, 50, (-9.75, 9.75, -4, 4), .6), (111.37, -185.31, 140, (-9.7, 9.7, -3, 3), .6), (45.81, -264.39, 140, (-10.7, 10.7, -3, 3), .6), (1.2, -399.3, 15, (-1.6, 1.6, -2.1, 2.1), .5)]
PATHS = [([(97.9, -232.3), (107.5, -223.5)], .8, 'asphalt_old'), ([(88.3, -243), (84.5, -247.5), (118, -276)], 1.1, 'asphalt_old'),
         ([(67.6, -214.0), (66, -224.5)], 1.6, 'asphalt_old'), ([(38.2, -246.3), (46, -251)], 1.1, 'asphalt_old'), ([(91.5, -184), (97, -190), (90, -204)], 1.0, 'asphalt_old'),
         ([(47, -206), (33, -222), (12, -247)], .8, 'asphalt_old'), ([(101, -141), (71, -178), (60, -192)], .8, 'asphalt_old'),
         ([(45.5, -187.0), (21.0, -216.4)], 2.3, 'asphalt_old'), ([(31, -174), (40, -181), (47, -186.5)], 4.0, 'asphalt_old')]


def make_roads(K):
    for i, (pts, w, n) in enumerate(ROADS + PATHS):
        P = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            m = max(1, round(math.dist(a, b))); P += [(a[0] + (b[0] - a[0]) * q / m, a[1] + (b[1] - a[1]) * q / m) for q in range(1, m + 1)]
        for _ in range(3): P = [P[0]] + [((a[0] + 2 * b[0] + c[0]) / 4, (a[1] + 2 * b[1] + c[1]) / 4) for a, b, c in zip(P, P[1:], P[2:])] + [P[-1]]
        v, f = [], []; m = 6; dz = .035 + .004 * ((len(ROADS + PATHS) - i) % 9)
        for q, p in enumerate(P):
            a, b = P[max(q - 1, 0)], P[min(q + 1, len(P) - 1)]; L = math.dist(a, b); nx, nz = -(b[1] - a[1]) / L, (b[0] - a[0]) / L
            for k in range(m + 1): s = w * (2 * k / m - 1); x, z = p[0] + nx * s, p[1] + nz * s; v.append((x, -z, ground(x, z) - BASE + dz))
            if q: o = q * (m + 1); f += [(o + k, o + k + 1, o + k - m, o + k - m - 1) for k in range(m)]
        sheet(K, f'road{i}', v, f, n)
    c = COURT; v, f = [], []; a, b = 46, 24
    for i in range(a + 1):
        for j in range(b + 1):
            s, t = i / a, j / b; x, z = [(c[0][k] * (1 - t) + c[1][k] * t) * (1 - s) + (c[3][k] * (1 - t) + c[2][k] * t) * s for k in (0, 1)]; v.append((x, -z, ground(x, z) - BASE + .06))
            if i and j: o = i * (b + 1) + j; f.append((o, o - 1, o - b - 2, o - b - 1))
    sheet(K, 'court', v, f, 'asphalt_old')


def sheet(K, name, v, f, n):
    f = [q if sum((v[q[i]][0] * v[q[(i + 1) % 4]][1] - v[q[(i + 1) % 4]][0] * v[q[i]][1]) for i in range(4)) > 0 else q[::-1] for q in f]
    me = bpy.data.meshes.new(name); me.from_pydata(v, [], f); uv = me.uv_layers.new(name='UVMap'); t = K.TILE[n][0]
    uv.data.foreach_set('uv', np.array([[v[i][0] / t, v[i][1] / t] for q in f for i in q], np.float32).ravel()); me.polygons.foreach_set('use_smooth', [True] * len(f)); me.materials.append(K.made[n])
    bpy.context.scene.collection.objects.link(bpy.data.objects.new(name, me))


def camera(eye, target, fov=None, ortho=None, clip=.05):
    from mathutils import Vector
    c = bpy.data.objects.get('cam') or bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
    if c.name not in bpy.context.scene.collection.objects: bpy.context.scene.collection.objects.link(c)
    d = Vector(target) - Vector(eye); c.location = eye
    c.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler(); c.data.clip_start, c.data.clip_end = clip, 900
    if ortho: c.data.type, c.data.sensor_fit, c.data.ortho_scale = 'ORTHO', 'VERTICAL', ortho
    else: c.data.type, c.data.sensor_fit, c.data.angle = 'PERSP', 'VERTICAL', math.radians(fov)
    bpy.context.scene.camera = c
    return c


def main(K):
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else ['/tmp/kv_out']
    out, want = argv[0], argv[1:]; os.makedirs(out, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    K.made = {n: material(n, d) for n, d in K.MAT.items()}
    made = K.build_all(ground); by = {b.name: b for b in made}
    tri = 0
    for b in made:
        o = mesh_object(b.name, b.m.faces, K.made); tri += sum(len(p.vertices) - 2 for p in o.data.polygons); doors(b, K.made)
        for i, l in enumerate(b.lamps):
            L = bpy.data.lights.new(f'lamp_{b.name}_{i}', 'POINT'); L.energy = l['watts'] * 1.1; L.color = (1, .82, .6) if l['kind'] not in ('tube',) else (1, .95, .86); L.shadow_soft_size = .09
            p = bpy.data.objects.new(L.name, L); p.location = b.f.P(l['x'], l['y'], l['z']); sc.collection.objects.link(p)
        for t, x, y, z, s, m in getattr(b, 'texts', []):
            cu = bpy.data.curves.new('text', 'FONT'); cu.body, cu.size, cu.align_x, cu.align_y, cu.extrude = t, s, 'CENTER', 'CENTER', .01; cu.materials.append(K.made[m])
            f = '/System/Library/Fonts/Supplemental/Arial Bold.ttf'
            if os.path.exists(f): cu.font = bpy.data.fonts.load(f)
            from mathutils import Matrix
            o = bpy.data.objects.new('text', cu); sc.collection.objects.link(o); a = b.f.V((1, 0, 0)); n = b.f.V((0, 1, 0)); o.matrix_world = Matrix.Translation(b.f.P(x, y, z)) @ Matrix(((a[0], 0, n[0]), (a[1], 0, n[1]), (0, 1, 0))).to_4x4()
    make_ground(K, holes=[(38, 40, -348, -342)]); make_roads(K)
    print(f'KV objects {len(made)} triangles {tri} doors {sum(len(b.doors) for b in made)} lamps {sum(len(b.lamps) for b in made)}')
    json.dump({b.name: dict(title=b.title, at=[b.f.cx, b.f.cz], ground=b.f.g, rooms=b.rooms, doors=[{k: v for k, v in d.items() if k != 'mesh'} for d in b.doors], lamps=b.lamps, switches=b.switches, ladders=b.ladders) for b in made}, open(os.path.join(out, 'kvartal.json'), 'w'), ensure_ascii=False, indent=0)
    # sky and sun
    w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; bg = w.node_tree.nodes['Background']; bg.inputs[0].default_value = (.42, .56, .80, 1); bg.inputs[1].default_value = .9
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN')); sun.data.energy, sun.data.angle, sun.data.color = 3.6, .02, (1, .94, .85); sc.collection.objects.link(sun)
    def sun_at(bearing, el):
        from mathutils import Vector
        la, lo = GEO.game_to_wgs(100, -230); a = math.radians(bearing); p = GEO.wgs_to_game(la + .001 * math.cos(a), lo + .001 * math.sin(a) / math.cos(math.radians(la))); q = GEO.wgs_to_game(la, lo)
        d = Vector((p[0] - q[0], -(p[1] - q[1]), 0)).normalized() * math.cos(math.radians(el)); d.z = math.sin(math.radians(el)); sun.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
    sc.render.engine = 'CYCLES'
    pr = bpy.context.preferences.addons['cycles'].preferences
    try:
        pr.compute_device_type = 'METAL'; pr.get_devices(); [setattr(d, 'use', True) for d in pr.devices]; sc.cycles.device = 'GPU'
    except Exception as e: print('KV cpu', e)
    sc.cycles.samples = 48; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 6; sc.cycles.transparent_max_bounces = 16
    sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - Medium High Contrast'; sc.view_settings.exposure = .55; sc.render.resolution_x, sc.render.resolution_y = 1280, 720; sc.render.image_settings.file_format = 'JPEG'; sc.render.image_settings.quality = 90
    from kv_views import VIEWS
    for n, v in VIEWS.items():
        if want and n not in want: continue
        kind, a = v[0], v[1:]; sun.data.energy = 3.6; bg.inputs[1].default_value = .9; sc.view_settings.exposure = .55; sc.render.resolution_x, sc.render.resolution_y = 1280, 720; sc.cycles.samples = 48
        sun_at(205, 38)
        for o in sc.objects:                                 # only the lamps that count in this view
            if o.type == 'LIGHT' and o.name.startswith('lamp_'): o.hide_render = kind not in ('in', 'cut') or not o.name.startswith(f'lamp_{a[0]}_')
        if kind == 'sv':
            la, lo, h, p, fov = a[:5]
            if len(a) > 5: sun_at(*a[5])
            q = GEO.wgs_to_game(la, lo); t = math.radians(h); e = GEO.wgs_to_game(la + .0005 * math.cos(t), lo + .0005 * math.sin(t) / math.cos(math.radians(la))); dx, dz = e[0] - q[0], e[1] - q[1]; L = math.hypot(dx, dz)
            z = ground(*q) - BASE + 2.5; camera((q[0], -q[1], z), (q[0] + dx / L * 10, -q[1] - dz / L * 10, z + 10 * math.tan(math.radians(p))), 2 * math.degrees(math.atan(1.27 * math.tan(math.radians(fov / 2)))))   # 1.27: measured on the photos
        elif kind == 'cam':
            (x, z, h), (tx, tz, th), fov = a[:3]
            if len(a) > 3: sun_at(*a[3])
            camera((x, -z, ground(x, z) - BASE + h), (tx, -tz, ground(tx, tz) - BASE + th), fov)
        elif kind == 'in':
            b, e, t, fov = by[a[0]], *a[1:4]; sc.view_settings.exposure = a[4] if len(a) > 4 else 1.3; sc.cycles.samples = 64; camera(b.f.P(*e), b.f.P(*t), fov, clip=.02)
        elif kind == 'cut':
            b, (cx, cy), z, size, up, asp = by[a[0]], *a[1:6]
            from mathutils import Matrix, Vector
            sun.data.energy = 0; bg.inputs[1].default_value = 1.6; sc.view_settings.exposure = .9; sc.render.resolution_x, sc.render.resolution_y = 1280, int(1280 / asp)
            c = camera(b.f.P(cx, cy, z), b.f.P(cx, cy, z - 1), ortho=size, clip=.001); r = Vector(b.f.V(up[0])); u = Vector(b.f.V(up[1])); k = Vector((0, 0, 1)); c.matrix_world = Matrix.Translation(b.f.P(cx, cy, z)) @ Matrix(((r.x, u.x, 0), (r.y, u.y, 0), (0, 0, 1))).to_4x4()
        sc.render.filepath = os.path.join(out, n + '.jpg'); bpy.ops.render.render(write_still=True); print('KV view', n)

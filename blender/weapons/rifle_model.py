"""Shared tools of the imported rifles w_val, w_m16, w_aks74u, w_mp5: loose parts of one mesh, posed skins, the sights and
the mounts in the weapon frame (README.md in this folder; rifle_kit.py has the older tools)."""
import json, os
import bmesh, bpy
import numpy as np
from mathutils import Matrix, Vector

import rifle_kit as K


def loose_parts(o):
    """The parts of the mesh object `o` that are not connected (vertices at one place count as one): list of
    (vertex indices, triangles, lo, hi), world space."""
    co = K.points([o])
    n = len(o.data.vertices)
    first = {}
    rep = [first.setdefault(tuple(c), i) for i, c in enumerate(np.round(co, 5).tolist())]
    par = list(range(n))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    for p in o.data.polygons:
        r = find(rep[p.vertices[0]])
        for v in p.vertices[1:]:
            par[find(rep[v])] = r
    groups, tris = {}, {}
    for i in range(n):
        groups.setdefault(find(rep[i]), []).append(i)
    for p in o.data.polygons:
        r = find(rep[p.vertices[0]])
        tris[r] = tris.get(r, 0) + len(p.vertices) - 2
    return [(v, tris.get(r, 0), co[v].min(0), co[v].max(0)) for r, v in groups.items()]


def by_group(o, prefixes):
    """The vertices of `o` whose strongest vertex group has a name that starts with one of `prefixes`."""
    names = {g.index: g.name for g in o.vertex_groups}
    return [v.index for v in o.data.vertices
            if v.groups and names[max(v.groups, key=lambda g: g.weight).group].startswith(prefixes)]


def split_off(o, verts, name):
    """Moves the vertices `verts` (whole loose parts) of `o` into a new object with the same transform, parent, vertex
    groups and modifiers. Returns it."""
    new = o.copy()
    new.data = o.data.copy()
    new.name = new.data.name = name
    bpy.context.scene.collection.objects.link(new)
    sel = set(verts)
    for ob, inside in ((o, True), (new, False)):
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if (v.index in sel) == inside], context='VERTS')
        bm.to_mesh(ob.data)
        bm.free()
    bpy.context.view_layer.update()
    return new


def apply_pose(objs):
    """Bakes the present pose of the armature into the mesh objects `objs`."""
    dg = bpy.context.evaluated_depsgraph_get()
    baked = [(o, bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg))
             for o in objs]
    for o, me in baked:
        o.modifiers.clear()
        o.vertex_groups.clear()
        o.data = me
    bpy.context.view_layer.update()


def weld(objs):
    """Joins the vertices at one place (a glTF has one per normal and UV): then the new UV atlas of build_props.py gets
    whole faces of the weapon as islands, not hundreds of slivers of a few pixels that take colour from each other. The
    normals and the source UVs stay."""
    for o in objs:
        me = o.data
        if not me.polygons:
            continue
        n = np.empty(len(me.loops) * 3, np.float32)
        me.corner_normals.foreach_get('vector', n)
        me.attributes.new('keep_n', 'FLOAT_VECTOR', 'CORNER').data.foreach_set('vector', n)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6 / max(o.matrix_world.to_scale()))
        bm.to_mesh(me)
        bm.free()
        n = np.empty(len(me.loops) * 3, np.float32)
        me.attributes['keep_n'].data.foreach_get('vector', n)
        me.attributes.remove(me.attributes['keep_n'])
        me.normals_split_custom_set(n.reshape(-1, 3).tolist())
    bpy.context.view_layer.update()


def drop_hidden(objs, rays=48, seed=1):
    """Deletes the triangles of `objs` (one rigid part) that nothing outside of it can see: from 4 points of the triangle,
    on both sides, every ray of `rays` directions hits the part. The room in the UV atlas goes to the visible faces."""
    tree = K.bvh(objs)
    rng = np.random.default_rng(seed)
    d = rng.normal(size=(rays, 3))
    dirs = [Vector(v) for v in (d / np.linalg.norm(d, axis=1)[:, None]).tolist()]
    before = K.tris(objs)
    for o in objs:
        mw = o.matrix_world
        co = [mw @ v.co for v in o.data.vertices]
        hidden = []
        for p in o.data.polygons:
            v = [co[i] for i in p.vertices]
            c = sum(v, Vector()) / len(v)
            n = (v[1] - v[0]).cross(v[2] - v[0])
            if n.length < 1e-12:
                continue
            n = n.normalized() * 2e-5
            pts = [c] + [c.lerp(q, 0.85) for q in v[:3]]
            if all(tree.ray_cast(q + (n if r.dot(n) > 0 else -n), r, 2.0)[0] is not None for q in pts for r in dirs):
                hidden.append(p.index)
        if hidden:
            bm = bmesh.new()
            bm.from_mesh(o.data)
            bm.faces.ensure_lookup_table()
            bmesh.ops.delete(bm, geom=[bm.faces[i] for i in hidden], context='FACES')
            bm.to_mesh(o.data)
            bm.free()
    print(f'hidden faces: {before} -> {K.tris(objs)} triangles', flush=True)


def shift(objs, d):
    """Moves the (unparented) objects by d, world space."""
    for o in objs:
        o.matrix_world = Matrix.Translation(d) @ o.matrix_world
    bpy.context.view_layer.update()


def silhouette(objs, lo, hi, step=0.0001):
    """The rear view (along +Y) of `objs` in the window lo..hi = (x, y0, z), (x, y1, z): xs, zs and a boolean picture
    [z, x], True where a ray hits."""
    tree = K.bvh(objs)
    xs = np.arange(lo[0], hi[0] + step / 2, step)
    zs = np.arange(lo[2], hi[2] + step / 2, step)
    L = hi[1] - lo[1]
    pic = np.array([[tree.ray_cast(Vector((x, lo[1], z)), Vector((0, 1, 0)), L)[0] is not None for x in xs]
                    for z in zs])
    return xs, zs, pic


def aperture(xs, zs, pic):
    """Centre (x, z) and size (w, h) of the largest hole of a silhouette that does not touch its border."""
    seen = pic.copy()
    best = []
    for i0, j0 in zip(*np.where(~pic)):
        if seen[i0, j0]:
            continue
        stack, cells, edge = [(i0, j0)], [], False
        seen[i0, j0] = True
        while stack:
            i, j = stack.pop()
            cells.append((i, j))
            for a, b in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if not (0 <= a < pic.shape[0] and 0 <= b < pic.shape[1]):
                    edge = True
                elif not seen[a, b]:
                    seen[a, b] = True
                    stack.append((a, b))
        if not edge and len(cells) > len(best):
            best = cells
    assert best, 'no hole in the rear sight'
    c = np.array(best)
    x, z = xs[c[:, 1]], zs[c[:, 0]]
    return (float(x.min() + x.max()) / 2, float(z.min() + z.max()) / 2), (float(np.ptp(x)), float(np.ptp(z)))


def post_top(tree, y0, y1, z_from):
    """The top (y, z) of the front post: the highest surface below z_from on the plane of the bore, y0..y1 (the middle of
    the flat top)."""
    ys = np.arange(y0, y1, 0.0002)
    hit = [tree.ray_cast(Vector((0, y, z_from)), Vector((0, 0, -1)), z_from) for y in ys]
    z = np.array([h[0].z if h[0] is not None else -1.0 for h in hit])
    top = ys[z > z.max() - 0.0001]
    return float(top.min() + top.max()) / 2, float(z.max())


def notch(xs, zs, pic, reach=0.006):
    """The rear notch of a silhouette: x of its centre, z of its shoulders (within `reach` of x = 0), z of its bottom,
    width at half height."""
    top = np.array([zs[c].max() if c.any() else zs[0] for c in pic.T])
    mid = np.abs(xs) < min(0.0025, reach)
    bottom = top[mid].min()
    # the shoulders: the lower one of the two highest places beside the notch
    near = np.abs(xs) < reach
    j = np.where(mid & (top == bottom))[0]
    jc = j[len(j) // 2]
    left, right = top[near & (np.arange(len(xs)) < jc)].max(), top[near & (np.arange(len(xs)) > jc)].max()
    shoulder = min(left, right)
    half = (shoulder + bottom) / 2
    a = b = jc
    while top[a - 1] < half:
        a -= 1
    while top[b + 1] < half:
        b += 1
    return float(xs[a] + xs[b]) / 2, float(shoulder), float(bottom), float(xs[b] - xs[a])


def clear_line(tree, eye, sight):
    """Fails when something of the body stands in the line of the sights (0.3 mm above it, to the front post)."""
    a, b = Vector(eye) + Vector((0, 0, 3e-4)), Vector(sight) + Vector((0, -2e-3, 3e-4))
    hit = tree.ray_cast(a, (b - a).normalized(), (b - a).length)
    assert hit[0] is None, f'the line of the sights is blocked at {hit[0]}'


def mounts(tree, muzzle_y, sight_y, hg, under=False, side_z=None, span=0.01):
    """The mounts (README.md): `tree` = bvh of the body without the parts that a sight replaces, `sight_y` = the y of the
    sight mount (its height: the top of the body within `span`), `hg` = the y range of the handguard, `side_z` = the height of the side mount (default: half way
    between the bore and the underside)."""
    down = lambda y: tree.ray_cast(Vector((0, y, 0.3)), Vector((0, 0, -1)), 0.6)[0].z
    out = dict(sight=(0.0, float(sight_y), float(max(down(sight_y + d) for d in np.linspace(-span, span, 11)))),
               muzzle=(0.0, float(muzzle_y), 0.0))
    if under:
        y = hg[0] + 0.6 * (hg[1] - hg[0])
        out['under'] = (0.0, float(y), float(K.under_profile(tree, [y])[0][0]))
    y = hg[0] + 0.75 * (hg[1] - hg[0])
    z = side_z if side_z is not None else K.under_profile(tree, [y])[0][0] / 2
    out['side'] = (float(tree.ray_cast(Vector((-0.2, y, z)), Vector((1, 0, 0)), 0.4)[0].x), float(y), float(z))
    return out


def grips(root):
    """grip_r / grip_l: the hands of the first frame of the idle clip (<root>_fp.json)."""
    path = os.path.join(K.HERE, f'{root}_fp.json')
    if not os.path.exists(path):        # the clip script loads the model before it writes the clips
        return {}
    f0 = json.load(open(path))['clips']['idle']['frames'][0]
    return dict(grip_r=tuple(map(tuple, f0['r'])), grip_l=tuple(map(tuple, f0['l'])))

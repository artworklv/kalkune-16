"""Shared tools of the rifle slices (w_ak74m, w_svd): import of the sources, the weapon frames, the alignment of two
models of one rifle, the hand frames and the sampling of the first-person clips (README.md in this folder).

The weapon frame: metres, +Y forward along the bore, +Z up, +X to the right of the shooter, origin on the bore axis
vertically above the trigger.
"""
import bpy, json, math, os
import numpy as np
from mathutils import Matrix, Vector, Quaternion, kdtree
from mathutils.bvhtree import BVHTree

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SF = os.path.join(ROOT, 'data', 'sketchfab')
FPS = 30


# ----------------------------------------------------------------------------- scene helpers

def import_glb(key):
    """Imports data/sketchfab/<key>/model.glb. Returns the new objects."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(SF, key, 'model.glb'))
    bpy.context.view_layer.update()
    return [o for o in bpy.data.objects if o not in before]


def points(objs):
    """World positions of the evaluated vertices of the mesh objects `objs` (N x 3)."""
    dg = bpy.context.evaluated_depsgraph_get()
    out = []
    for o in objs:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        co = np.empty(len(me.vertices) * 3, np.float64)
        me.vertices.foreach_get('co', co)
        ev.to_mesh_clear()
        mw = np.array(o.matrix_world)
        out.append(co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3])
    return np.concatenate(out) if out else np.zeros((0, 3))


def transform_tops(objs, M):
    """Pre-multiplies the world matrix of each object of `objs` that has no parent by M."""
    for o in objs:
        if o.parent is None:
            o.matrix_world = M @ o.matrix_world
    bpy.context.view_layer.update()


def keep_only(new, parts):
    """Unparents the mesh objects `parts` (world transform kept) and deletes the other objects of `new`."""
    bpy.context.view_layer.update()
    for o in parts:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    for o in new:
        if o not in parts:
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.context.view_layer.update()


def tris(objs):
    return sum(len(p.vertices) - 2 for o in objs for p in o.data.polygons)


def similarity(s, R, t):
    """4 x 4 matrix x -> s R x + t."""
    M = (Matrix(R).to_4x4() if len(R) == 3 else Matrix(R)) @ Matrix.Scale(s, 4)
    M.translation = Vector(t)
    return M


def rows(M):
    return [round(M[i][j], 6) for i in range(4) for j in range(4)]


def unrows(a):
    return Matrix((a[0:4], a[4:8], a[8:12], a[12:16]))


def v3(v, nd=5):
    return [round(float(c), nd) for c in v]


# ----------------------------------------------------------------------------- geometry of a rifle (weapon frame)

def bore_from_muzzle(p, depth=0.004):
    """The muzzle tip (largest y) and the bore axis (x, z): the centre of the cross-section of the last `depth` m."""
    tip = p[:, 1].max()
    ring = p[p[:, 1] > tip - depth]
    cx = (ring[:, 0].min() + ring[:, 0].max()) / 2
    cz = (ring[:, 2].min() + ring[:, 2].max()) / 2
    return tip, cx, cz


def bore_turn(p, depth):
    """Rotation (3 x 3) that turns the axis of the muzzle part (the points within `depth` of the largest y, principal
    axis) onto +Y, by the smallest turn."""
    tip = p[:, 1].max()
    q = p[p[:, 1] > tip - depth]
    c = q - q.mean(0)
    w, v = np.linalg.eigh(c.T @ c)
    a = Vector(v[:, -1])
    if a.y < 0:
        a = -a
    return np.array(a.rotation_difference(Vector((0, 1, 0))).to_matrix())


def section(p, y, half=0.004):
    """Vertices of `p` within `half` of the plane y."""
    return p[np.abs(p[:, 1] - y) < half]


def bvh(objs):
    """One BVH tree of the evaluated mesh objects `objs` in world space."""
    dg = bpy.context.evaluated_depsgraph_get()
    verts, polys = [], []
    for o in objs:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        mw = o.matrix_world
        n = len(verts)
        verts += [mw @ v.co for v in me.vertices]
        polys += [tuple(i + n for i in p.vertices) for p in me.polygons]
        ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys)


def under_profile(tree, ys, x=0.0, z_from=-0.4, z_to=0.2):
    """For each y: the lowest surface (ray up at x from z_from) and the half-width at 8 mm above it (rays from
    both sides). None where nothing is hit."""
    out = []
    for y in ys:
        hit = tree.ray_cast(Vector((x, y, z_from)), Vector((0, 0, 1)), z_to - z_from)
        if hit[0] is None:
            out.append(None)
            continue
        zb = hit[0].z
        zz = zb + 0.008
        a = tree.ray_cast(Vector((-0.2, y, zz)), Vector((1, 0, 0)), 0.4)
        b = tree.ray_cast(Vector((0.2, y, zz)), Vector((-1, 0, 0)), 0.4)
        out.append((zb, a[0].x if a[0] else None, b[0].x if b[0] else None))
    return out


def umeyama(src, dst, scale=True):
    """Similarity (s, R, t) with dst ~ s R src + t (least squares)."""
    ms, md = src.mean(0), dst.mean(0)
    a, b = src - ms, dst - md
    U, S, Vt = np.linalg.svd(b.T @ a / len(src))
    D = np.eye(3)
    if np.linalg.det(U @ Vt) < 0:
        D[2, 2] = -1
    R = U @ D @ Vt
    s = (S * np.diag(D)).sum() / (a ** 2).sum(1).mean() if scale else 1.0
    return s, R, md - s * R @ ms


def icp(src, dst, s, R, t, iters=40, scale=True, trim=0.85, n=6000, seed=1):
    """Aligns the point cloud src to dst (start: dst ~ s R src + t), trimmed nearest-neighbour ICP in both
    directions. Returns s, R, t and the median distance (m)."""
    rng = np.random.default_rng(seed)
    A = src[rng.choice(len(src), min(n, len(src)), replace=False)]
    B = dst[rng.choice(len(dst), min(n, len(dst)), replace=False)]
    kb = kdtree.KDTree(len(B))
    for i, q in enumerate(B):
        kb.insert(q, i)
    kb.balance()
    med = 0.0
    for _ in range(iters):
        X = (s * (R @ A.T)).T + t
        ka = kdtree.KDTree(len(X))
        for i, q in enumerate(X):
            ka.insert(q, i)
        ka.balance()
        f = [kb.find(q) for q in X]
        g = [ka.find(q) for q in B]
        da = np.array([d for _, _, d in f])
        db = np.array([d for _, _, d in g])
        ia = da <= np.quantile(da, trim)
        ib = db <= np.quantile(db, trim)
        S1 = np.concatenate([A[ia], A[[j for (_, j, _), k in zip(g, ib) if k]]])
        D1 = np.concatenate([B[[j for (_, j, _), k in zip(f, ia) if k]], B[ib]])
        s, R, t = umeyama(S1, D1, scale)
        med = float(np.median(np.concatenate([da, db])))
    return s, R, t, med


# ----------------------------------------------------------------------------- source hands (first-person rigs)

def find_bone(arm, prefix):
    for b in arm.data.bones:
        if b.name == prefix or b.name.startswith(prefix + '_'):
            return b.name
    raise KeyError(prefix)


class Hands:
    """The hand bones of a source rig. `names(side)` gives hand, middle_01, index_01, pinky_01 and the 3 phalanges
    of each finger. Rig names: martinez (`l_wrist`, `l_middle_low`, ...), or a function (side, finger or None for the
    hand, 0..2) -> bone name (rifle_pack.names)."""

    FINGERS = ('thumb', 'index', 'middle', 'ring', 'pinky')

    def __init__(self, arm, style='martinez'):
        self.arm = arm
        self.b = {}
        if style == 'martinez':
            style = lambda s, f=None, k=0: f'{s}_wrist' if f is None else f'{s}_{f}_{("low", "mid", "tip")[k]}'
        for s in ('l', 'r'):
            d = dict(hand=find_bone(arm, style(s)))
            for f in self.FINGERS:
                d[f] = [find_bone(arm, style(s, f, k)) for k in range(3)]
            self.b[s] = d
        # curl side of each hand from the rest pose (as hand_frame of build_chars.py)
        self.curl = {}
        for s in ('l', 'r'):
            bones = arm.data.bones
            d = self.b[s]
            head = bones[d['hand']].head_local
            fwd = (bones[d['middle'][0]].head_local - head).normalized()
            across = bones[d['index'][0]].head_local - bones[d['pinky'][0]].head_local
            n = fwd.cross(across).normalized()
            dev = Vector()
            for f in ('index', 'middle', 'ring', 'pinky'):
                b1, b3 = bones[d[f][0]], bones[d[f][2]]
                d1 = (b1.tail_local - b1.head_local).normalized()
                tip = b3.tail_local - b1.head_local
                dev += tip - d1 * tip.dot(d1)
            self.curl[s] = 1.0 if dev.dot(n) >= 0 else -1.0

    def frame(self, s):
        """Posed hand in armature space: head, fwd, palm normal, mid point (halfway wrist -> middle knuckle)."""
        pb = self.arm.pose.bones
        d = self.b[s]
        head = pb[d['hand']].head.copy()
        mid1 = pb[d['middle'][0]].head
        fwd = (mid1 - head).normalized()
        across = pb[d['index'][0]].head - pb[d['pinky'][0]].head
        n = fwd.cross(across).normalized() * self.curl[s]
        return head, fwd, n, head + (mid1 - head) * 0.5

    def bends(self, s, fwd, n):
        """Bend of each phalanx toward the palm (degrees): phalanx 1 against the line hand head -> its head,
        phalanx 2 against 1, 3 against 2; the part of the turn about the knuckle axis fwd x palm normal `n` (as
        flex_basis of build_chars.py bends a straight finger). Positive toward the palm."""
        pb = self.arm.pose.bones
        d = self.b[s]
        head = pb[d['hand']].head
        axis = fwd.cross(n).normalized()
        out = {}
        for f in self.FINGERS:
            prev = (pb[d[f][0]].head - head).normalized()
            a = []
            for bn in d[f]:
                b = pb[bn]
                cur = (b.tail - b.head).normalized()
                ang = math.degrees(math.atan2(prev.cross(cur).dot(axis), prev.dot(cur)))
                a.append(round(ang, 2))
                prev = cur
            out[f] = a
        return out


def palm_depth(hands, s, skin_objs):
    """Distance from the mid point of the hand axis to the palm surface (ray along the palm normal to the skin of
    the evaluated source meshes; 0.015 m in rig units of 1 m when nothing is hit)."""
    head, fwd, n, mid = hands.frame(s)
    dg = bpy.context.evaluated_depsgraph_get()
    best = None
    for o in skin_objs:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        mw = o.matrix_world
        tree = BVHTree.FromPolygons([mw @ v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons])
        ev.to_mesh_clear()
        hit = tree.ray_cast(mid, n, 100.0)
        if hit[0] is not None and (best is None or hit[3] < best):
            best = hit[3]
    return best


def set_action(arm, act):
    ad = arm.animation_data or arm.animation_data_create()
    ad.action = act
    if hasattr(ad, 'action_slot') and len(getattr(act, 'slots', [])):
        ad.action_slot = act.slots[0]


def scene_frame(t):
    """Sets the scene to the time t (seconds) of the active actions."""
    sc = bpy.context.scene
    f = t * sc.render.fps / sc.render.fps_base
    sc.frame_set(int(math.floor(f)), subframe=f - math.floor(f))


def times(duration):
    n = max(1, int(round(duration * FPS)))
    return [min(i / FPS, duration) for i in range(n + 1)]


def events_from(mag_d, bolt_d, ts):
    """Events of a clip from the displacement (m) of the mag and of the bolt in each frame."""
    ev = []
    out = next((i for i, d in enumerate(mag_d) if d > 0.008), None)
    if out is not None:
        ev.append([round(ts[out], 3), 'mag_out'])
        # the last time the mag comes back into the well
        back = None
        for i in range(out + 1, len(mag_d)):
            if mag_d[i] < 0.002 and mag_d[i - 1] >= 0.002:
                back = i
        if back is not None:
            ev.append([round(ts[back], 3), 'mag_in'])
    if bolt_d is not None and max(bolt_d) > 0.03:
        pull = next(i for i, d in enumerate(bolt_d) if d > 0.01)
        ev.append([round(ts[pull], 3), 'bolt'])
    return sorted(ev)


def write_json(path, data):
    """Writes `data` compactly; the file is replaced in one step (a reader never sees half a file)."""
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(data, f, separators=(',', ':'))
    os.replace(tmp, path)
    print('wrote', path, os.path.getsize(path) // 1024, 'KiB', flush=True)


def camera_report(camera, w0):
    """Prints the weapon origin and its forward axis in the camera space (Blender camera: -Z ahead, +Y up)."""
    C = camera.inverted() @ w0
    print('camera: weapon origin in camera space', v3(C.translation, 4), 'weapon forward (+Y) in camera space',
          v3(C.to_3x3().col[1], 4), flush=True)


def write_png(path, img):
    """img: H x W x 3 float (0..1), row 0 at the top."""
    h, w = img.shape[:2]
    im = bpy.data.images.new('_png', w, h, alpha=True)
    px = np.ones((h, w, 4), np.float32)
    px[..., :3] = img[::-1]
    im.pixels.foreach_set(px.ravel())
    im.filepath_raw = path
    im.file_format = 'PNG'
    im.save()
    bpy.data.images.remove(im)


def read_png(path):
    im = bpy.data.images.load(path)
    w, h = im.size
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)
    bpy.data.images.remove(im)
    return px.reshape(h, w, 4)[::-1, :, :3]

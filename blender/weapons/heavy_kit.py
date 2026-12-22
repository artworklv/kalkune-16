"""Tools of the machine guns (w_rpk74m, w_pkp, w_m249): meshes that hold several parts are cut into their loose
pieces, and the pieces go to the parts by their place in the weapon frame (README.md in this folder)."""
import bpy, bmesh, json, math, os
import numpy as np
from mathutils import Matrix, Vector

import rifle_kit as K


def pieces(ob, weld=2e-5):
    """The loose pieces of the mesh object `ob` (vertices at one place count as one: the glTF importer splits them at
    the seams). Returns (piece number of each polygon, lo, hi), lo and hi (pieces x 3) in world space."""
    p = K.points([ob])
    _, at = np.unique(np.round(p / weld).astype(np.int64), axis=0, return_inverse=True)
    at = at.ravel()
    up = np.arange(at.max() + 1)

    def find(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    for f in ob.data.polygons:
        a = find(at[f.vertices[0]])
        for v in f.vertices[1:]:
            up[find(at[v])] = a
    root = np.array([find(i) for i in range(len(up))])[at]
    ids, of_vert = np.unique(root, return_inverse=True)
    lo = np.full((len(ids), 3), np.inf)
    hi = np.full((len(ids), 3), -np.inf)
    np.minimum.at(lo, of_vert, p)
    np.maximum.at(hi, of_vert, p)
    return np.array([of_vert[f.vertices[0]] for f in ob.data.polygons]), lo, hi


def cut(ob, polys):
    """Moves the polygons `polys` (a mask) of `ob` into a new object. Returns it (None: no polygon)."""
    if not polys.any():
        return None
    new = ob.copy()
    new.data = ob.data.copy()
    bpy.context.scene.collection.objects.link(new)
    for o, drop in ((ob, polys), (new, ~polys)):
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[i] for i in np.nonzero(drop)[0]], context='FACES')
        bm.to_mesh(o.data)
        bm.free()
    bpy.context.view_layer.update()
    return new


def cut_pieces(ob, test):
    """Moves the pieces with test(lo, hi) (world space) out of `ob` into a new object."""
    of, lo, hi = pieces(ob)
    take = np.array([bool(test(a, b)) for a, b in zip(lo, hi)])
    return cut(ob, take[of])


def turn_x(at, degrees):
    """The turn of `degrees` about the axis through `at` that is parallel to X."""
    t = Matrix.Translation(at)
    return t @ Matrix.Rotation(math.radians(degrees), 4, 'X') @ t.inverted()


# ----------------------------------------------------------------------------- one gun in the weapon frame

def place(key, turn, length, trigger):
    """Imports the model `key` and puts it into the weapon frame: turned by `turn` degrees about Z (muzzle to +Y),
    scaled to `length` metres, origin on the bore above the trigger. `trigger(ob, lo, hi)` tells the trigger piece (its
    box with the muzzle at the origin). Returns (mesh objects, y of the muzzle,
    height of the trigger)."""
    new = K.import_glb(key)
    meshes = [o for o in new if o.type == 'MESH']
    K.transform_tops(new, Matrix.Rotation(math.radians(turn), 4, 'Z'))
    p = K.points(meshes)
    K.transform_tops(new, Matrix.Scale(length / np.ptp(p[:, 1]), 4))
    p = K.points(meshes)
    tip, bx, bz = K.bore_from_muzzle(p)
    K.transform_tops(new, Matrix.Translation((-bx, -tip, -bz)))
    box = next((a, b) for o in meshes for a, b in zip(*pieces(o)[1:]) if trigger(o, a, b))
    ty = float(box[0][1] + box[1][1]) / 2
    K.transform_tops(new, Matrix.Translation((0, -ty, 0)))
    K.keep_only(new, meshes)
    return meshes, -ty, (float(box[0][2]) + float(box[1][2])) / 2


def open_leg(ob, side, splay, rake, folded):
    """Opens one bipod leg about its upper end: down, `splay` degrees to the side (side -1 left, 1 right) and `rake`
    degrees forward. `folded`: the leg lies back along the barrel in the source, otherwise it already stands.
    Returns the upper end (the hinge)."""
    p = K.points([ob])
    along = -p[:, 1] if folded else -p[:, 2]
    top = Vector(p[along < along.min() + 0.012].mean(0).tolist())
    foot = Vector(p[along > along.max() - 0.012].mean(0).tolist())
    R = Matrix.Rotation(math.radians(90 if folded else 0), 3, 'X')
    s, r = math.radians(splay), math.radians(rake)
    to = Vector((side * math.sin(s), math.cos(s) * math.sin(r), -math.cos(s) * math.cos(r)))
    R = (R @ (foot - top)).rotation_difference(to).to_matrix() @ R
    ob.matrix_world = Matrix.Translation(top) @ R.to_4x4() @ Matrix.Translation(-top) @ ob.matrix_world
    bpy.context.view_layer.update()
    return top


def stretch_up(ob, y0, y1, z0, z_from, z_to):
    """Stretches the vertices of `ob` in y0..y1 above the height z0 so that the height z_from comes to z_to."""
    p = K.points([ob])
    sel = (p[:, 1] > y0) & (p[:, 1] < y1) & (p[:, 2] > z0)
    p[sel, 2] = z0 + (p[sel, 2] - z0) * (z_to - z0) / (z_from - z0)
    inv = np.array(ob.matrix_world.inverted())
    q = p @ inv[:3, :3].T + inv[:3, 3]
    ob.data.vertices.foreach_set('co', q.astype(np.float32).ravel())
    ob.data.update()
    bpy.context.view_layer.update()


def top_at(tree, y):
    """The highest surface over the bore at y."""
    return float(tree.ray_cast(Vector((0, y, 0.4)), Vector((0, 0, -1)), 0.6)[0].z)


def left_at(tree, y, z):
    """The left surface at (y, z)."""
    return float(tree.ray_cast(Vector((-0.3, y, z)), Vector((1, 0, 0)), 0.4)[0].x)


def grips(root):
    """grip_r / grip_l: the hands of the first frame of the idle clip (<root>_fp.json)."""
    f0 = json.load(open(os.path.join(K.HERE, f'{root}_fp.json')))['clips']['idle']['frames'][0]
    return dict(grip_r=tuple(map(tuple, f0['r'])), grip_l=tuple(map(tuple, f0['l'])))

"""PG-7V in flight: the rocket of "RPG-7 Animations" by TheParaziT (CC BY 4.0, key rpg_anim_parazit of sources.json),
of the real size (rpg_src.fix_rocket with `stretch`): 640 mm, warhead 85 mm. The grenade in the launcher (w_rpg7.py)
has the same warhead and nozzle ring; its tail behind them has the shorter length of the source.

prepare() (see README.md): the booster (the teal tube at the rear) burns in the launcher, so it is removed; the open
tail end gets a cap. The source has no tail fins: prepare() adds 4 open fins (swept back, as on the PG-7V; the old
procedural model gave their shape). Forward +Y, origin at mid-length of the grenade (nose to the tail end, without the
fins), part body only, no empties.
"""
import bpy, bmesh, math, os, sys
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rpg_src as R

# A fin in (d, r): d = metres behind the tail end, r = metres from the axis (shape of the old procedural PG-7V)
FIN = ((-0.032, 0.0), (0.0, 0.0), (0.062, 0.064), (0.054, 0.068), (-0.014, 0.008))
FIN_T = 0.0016


def add_fins(bm, y_end, r0, uv):
    """4 fins at 45 + 90 k degrees round the axis; r of FIN counts from the tail surface r0."""
    layer = bm.loops.layers.uv.active
    for k in range(4):
        a = math.radians(45 + 90 * k)
        rad = Vector((math.sin(a), 0, math.cos(a)))
        side = Vector((math.cos(a), 0, -math.sin(a)))
        ring = []
        for s in (-1, 1):
            ring.append([bm.verts.new(Vector((0, y_end - d, 0)) + rad * (r0 - 0.002 + r) + side * s * FIN_T / 2)
                         for d, r in FIN])
        n = len(FIN)
        faces = [bm.faces.new(ring[0][::-1]), bm.faces.new(ring[1])]
        for i in range(n):
            j = (i + 1) % n
            faces.append(bm.faces.new((ring[0][i], ring[0][j], ring[1][j], ring[1][i])))
        bmesh.ops.recalc_face_normals(bm, faces=faces)
        for f in faces:
            for lp in f.loops:
                lp[layer].uv = uv


def prepare():
    src = R.load()
    R.pose(src['arm'], 'MC_RPG7_idle', 0)
    C, S = R.weapon_frame(src)
    T = R.to_weapon(src, C, S)
    body = R.bake_mesh(src['weapon'], 'pg7v_src_tube', T)
    rocket = R.bake_mesh(src['rocket'], 'pg7v_src_body', T)
    R.remove(src['new'])
    P = np.array([v.co for v in body.data.vertices])
    muzzle_y = float(P[np.hypot(P[:, 0], P[:, 2]) < 0.03, 1].max())
    bpy.data.objects.remove(body, do_unlink=True)
    _, _, _, joint = R.fix_rocket(rocket, muzzle_y, stretch=True)

    me = rocket.data
    drop, _ = R.booster(me)
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.verts[i] for i in drop], context='VERTS')
    layer = bm.loops.layers.uv.active
    # the colour of the tail: the uv of a face just ahead of the joint
    tail = [f for f in bm.faces if joint < f.calc_center_median().y < joint + 0.05]
    uv = tail[0].loops[0][layer].uv.copy()
    # cap the open rear end of the tail
    edges = [e for e in bm.edges if e.is_boundary and all(v.co.y < joint + 0.002 for v in e.verts)]
    if edges:
        r = bmesh.ops.holes_fill(bm, edges=edges, sides=0)
        for f in r['faces']:
            for lp in f.loops:
                lp[layer].uv = uv
    r0 = max(math.hypot(v.co.x, v.co.z) for v in bm.verts if v.co.y < joint + 0.01)
    add_fins(bm, joint, r0, uv)
    bm.to_mesh(me)
    bm.free()

    P = np.array([v.co for v in me.vertices])
    nose = P[:, 1].max()
    mid = (nose + joint) / 2
    me.transform(Matrix.Translation((0, -mid, 0)))
    me.update()
    tris = sum(len(p.vertices) - 2 for p in me.polygons)
    length = (nose - joint) * 1000
    war = P[P[:, 1] > joint + 0.1]
    dia = 2 * np.hypot(war[:, 0], war[:, 2]).max() * 1000
    print(f'pg7v: {tris} triangles, grenade {length:.1f} mm (with the fins {(nose - P[:, 1].min()) * 1000:.1f}), '
          f'diameter {dia:.1f} mm, open tail end {"capped" if edges else "closed"}, fin span {(r0 + 0.068) * 2000:.0f} mm')
    return dict(parts=dict(body=[rocket]),
                checks=[('length', float(length), 640.0), ('diameter', float(dia), 85.0)])

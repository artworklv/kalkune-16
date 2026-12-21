"""First-person clips of the RPG-7 from "RPG-7 Animations" by TheParaziT (CC BY 4.0, key rpg_anim_parazit of
sources.json). Writes blender/weapons/w_rpg7_fp.json (format: README.md) and the check image
blender/previews/fp_w_rpg7_check.png (4 frames of the reload clip with the palm centres and the hand axes).

    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P blender/weapons/w_rpg7_fp.py

Clips (30 fps):
    idle          MC_RPG7_idle (loop)
    fire          MC_RPG7_shoot. The rocket leaves the tube at frame 1 of the source; the game hides the `mag` part at
                  the shot (actors.js `setRound`), so the clip keeps `mag` at rest (the source parks the rocket 15 m
                  ahead, inside its viewer cube).
    reload        MC_RPG7_reload: the left hand takes the grenade from below the view, puts it into the tube, turns it
                  into its notch and goes back to the rear grip. Events: `round_in` when the grenade first comes in
                  front of the source camera (the game shows `mag` from then), `mag_in` when it is home in the tube.
    reload_empty  the same as reload.
    draw          MC_RPG7_show.
`w` is the weapon root in the frame of the root bone of the rig (`_rootJoint`; the rig faces Blender -Y, Z up), in
metres of the source (the arms have the real size). `camera` (top level) is the source camera at idle frame 0 in the
same frame and units, Blender camera convention (looks along local -Z, +Y up, +X right). The hands and `mag` are in
the weapon frame of the real size (the launcher is scaled by S, see rpg_src.py).
"""
import bpy, json, math, os, sys
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rpg_src as R

OUT = os.path.join(HERE, 'w_rpg7_fp.json')
PREV = os.path.join(R.ROOT, 'blender', 'previews', 'fp_w_rpg7_check.png')
CLIPS = [('idle', 'MC_RPG7_idle', True), ('fire', 'MC_RPG7_shoot', False), ('reload', 'MC_RPG7_reload', False),
         ('draw', 'MC_RPG7_show', False)]
CHECK_FRAMES = (8, 24, 52, 80)          # frames of MC_RPG7_reload in the check image
CAM_FOV = math.radians(90)              # field of view for the "in front of the camera" test of round_in
VIEW_AXIS = Vector((0, 0, -1))


def flat(M):
    return [round(M[i][j], 6) for i in range(4) for j in range(4)]


def vec(v, n=5):
    return [round(c, n) for c in v]


def eye_matrix(arm, cam):
    """The source camera at the current pose (idle frame 0) in the frame of the root bone, Blender camera convention:
    local -Z = view axis (VIEW_AXIS of the camera empty), +Y = up (the local axis of the empty nearest to the world up,
    made orthogonal), +X = right. Metres of the source, as `w`."""
    R3 = cam.to_3x3().normalized()
    view = (R3 @ VIEW_AXIS).normalized()
    cands = [R3 @ (Vector(v) * s) for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1)) for s in (1, -1)]
    up = max(cands, key=lambda a: a.dot(Vector((0, 0, 1))) - 2 * abs(a.dot(view)))
    up = (up - view * up.dot(view)).normalized()
    right = view.cross(up)
    M = Matrix((right, up, -view)).transposed().to_4x4()
    M.translation = cam.translation
    return R.bone_world(arm, R.bone_name(arm, '_rootJoint')).inverted() @ M


def clip_frames(src, action, C, S, offs, axes, ref):
    arm = src['arm']
    a = bpy.data.actions[action]
    end = a.frame_range[1]
    n = math.ceil(end - 1e-3)
    out, extra = [], []
    root = R.bone_name(arm, '_rootJoint')
    for i in range(n + 1):
        R.pose(arm, action, min(i, end))
        T = R.to_weapon(src, C, S)
        W = R.bone_world(arm, root).inverted() @ R.bone_world(arm, R.BODY) @ C
        fr = dict(w=flat(W))
        for s in ('l', 'r'):
            p, f, nn = R.hand(src, s, offs, T)
            fr[s] = [vec(p), vec(f), vec(nn)]
            fr[s + 'f'] = R.fingers(src, s, offs[s][0], axes[s])
        Mrel = T @ R.bone_world(arm, R.MISSILE) @ ref
        Mrel = Matrix.LocRotScale(Mrel.translation, Mrel.to_quaternion(), None)
        fr['mag'] = flat(Mrel)
        out.append(fr)
        # for the events: the distance of the rocket from its rest place, a vertex of it in front of the camera
        cam = bpy.data.objects['Camera'].matrix_world
        extra.append(dict(mag_d=Mrel.translation.length, mag_a=math.degrees(Mrel.to_quaternion().angle),
                          see=_in_view(src, T, cam)))
    return out, extra


def _in_view(src, T, cam):
    """True when a vertex of the posed rocket is in a cone of CAM_FOV round the view axis of the source camera (the
    camera follows the head bone; VIEW_AXIS is its local axis that is the forward axis of the weapon at idle)."""
    P = R.evaluated_points(src['rocket'])
    c = cam.translation
    fwd = (cam.to_3x3() @ VIEW_AXIS).normalized()
    d = P - np.array(c)
    ln = np.linalg.norm(d, axis=1)
    cosang = (d @ np.array(fwd)) / np.maximum(ln, 1e-9)
    return bool((cosang > math.cos(CAM_FOV / 2)).any())


def main():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    src = R.load()
    arm = src['arm']
    R.pose(arm, 'MC_RPG7_idle', 0)
    C, S = R.weapon_frame(src)
    T0 = R.to_weapon(src, C, S)
    offs = R.palm_offsets(src)
    axes = {s: R._axes(arm, s) for s in ('r', 'l')}
    R.thumb_rest(src, offs, axes)
    samples = [(a, f) for _, a, _ in CLIPS for f in range(0, int(bpy.data.actions[a].frame_range[1]), 3)]
    R.thumb_hinges(src, offs, axes, samples)
    R.pose(arm, 'MC_RPG7_idle', 0)
    ref = (T0 @ R.bone_world(arm, R.MISSILE)).inverted()
    # the view axis of the source camera: the local axis of the camera empty nearest to the weapon forward at idle
    global VIEW_AXIS
    cam = bpy.data.objects['Camera'].matrix_world
    fwd = T0.to_3x3().normalized().inverted() @ Vector((0, 1, 0))
    cands = [Vector(v) * s for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1)) for s in (1, -1)]
    VIEW_AXIS = max(cands, key=lambda a: (cam.to_3x3().normalized() @ a).dot(fwd))
    print(f'camera view axis: local {tuple(VIEW_AXIS)}, '
          f'{math.degrees((cam.to_3x3().normalized() @ VIEW_AXIS).angle(fwd)):.1f} deg from the weapon forward at idle')
    camera = eye_matrix(arm, cam)

    clips, info = {}, {}
    for name, action, loop in CLIPS:
        frames, extra = clip_frames(src, action, C, S, offs, axes, ref)
        ev = []
        if name == 'fire':
            for fr in frames:
                fr['mag'] = flat(Matrix.Identity(4))
        if name == 'reload':
            see = next(i for i, e in enumerate(extra) if e['see'])
            home = next(i for i, e in enumerate(extra) if i > see and e['mag_d'] < 0.002)
            ev = [[round(max(see - 1, 0) / R.FPS, 3), 'round_in'], [round(home / R.FPS, 3), 'mag_in']]
        clips[name] = dict(loop=loop, frames=frames, events=ev)
        info[name] = (action, frames, extra)
    clips['reload_empty'] = dict(loop=False, frames=clips['reload']['frames'], events=clips['reload']['events'])
    data = dict(fps=R.FPS, source='rpg_anim_parazit', camera=flat(camera), clips=clips)
    w0 = Matrix([clips['idle']['frames'][0]['w'][i * 4:i * 4 + 4] for i in range(4)])
    wc = camera.inverted() @ w0
    axis = lambda v: vec((wc.to_3x3() @ Vector(v)).normalized(), 4)
    print(f'idle frame 0 in camera space: weapon origin {vec(wc.translation, 4)}, weapon forward {axis((0, 1, 0))}, '
          f'weapon up {axis((0, 0, 1))}')
    with open(OUT, 'w') as f:
        json.dump(data, f, separators=(',', ':'))
    print(f'wrote {OUT}: {os.path.getsize(OUT) / 1e3:.0f} kB')

    validate(data, info)
    check_image(src)


def validate(data, info):
    """Prints per clip: frames, duration, the worst unit and orthogonality errors of the hand axes, the travel of the
    right hand from grip_r, the left hand from grip_l, the mag at rest; and the grips of w_rpg7.prepare()."""
    f0 = data['clips']['idle']['frames'][0]
    g = {'r': [Vector(v) for v in f0['r']], 'l': [Vector(v) for v in f0['l']]}
    for name, clip in data['clips'].items():
        frs = clip['frames']
        unit = orth = 0.0
        dr = dl = 0.0
        magd = 0.0
        for fr in frs:
            for s in ('l', 'r'):
                p, f, n = (Vector(v) for v in fr[s])
                unit = max(unit, abs(f.length - 1), abs(n.length - 1))
                orth = max(orth, abs(f.dot(n)))
            dr = max(dr, (Vector(fr['r'][0]) - g['r'][0]).length)
            dl = max(dl, (Vector(fr['l'][0]) - g['l'][0]).length)
            M = Matrix([fr['mag'][i * 4:i * 4 + 4] for i in range(4)])
            magd = max(magd, max(abs(M[i][j] - (1 if i == j else 0)) for i in range(4) for j in range(4)))
        print(f'  {name:12s} {len(frs):4d} frames {(len(frs) - 1) / data["fps"]:5.2f} s  unit err {unit:.1e}  '
              f'fwd.palm {orth:.1e}  right hand off grip_r max {dr * 1000:6.1f} mm  left off grip_l max '
              f'{dl * 1000:6.1f} mm  mag off rest max {magd:.3f}  events {clip["events"]}')
    # w_rpg7.prepare() in a clean scene: its grips must be the hands of idle frame 0 (1 mm)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    g_ = {'__file__': os.path.join(HERE, 'w_rpg7.py'), '__name__': 'k16weapon_w_rpg7'}
    exec(compile(open(g_['__file__']).read(), g_['__file__'], 'exec'), g_)
    info = g_['prepare']()
    for s in ('r', 'l'):
        p, f, n = info['grips'][f'grip_{s}']
        q, fq, nq = g[s]
        print(f'  grip_{s}: prepare vs idle frame 0: {(Vector(p) - q).length * 1000:.3f} mm, fwd '
              f'{math.degrees(Vector(f).angle(fq)):.3f} deg, palm {math.degrees(Vector(n).angle(nq)):.3f} deg')
    i0 = data['clips']['idle']['frames'][0]['mag']
    print(f'  idle frame 0 mag is the identity: {all(abs(i0[i] - (1 if i % 5 == 0 else 0)) < 1e-5 for i in range(16))}')
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)


def check_image(_src):
    """4 frames of MC_RPG7_reload of the source rig (workbench with x-ray, view from the right of the shooter):
    yellow spheres at the palm centres, red arrows along fwd, blue arrows along the palm normal (0.1 m)."""
    src = R.load()
    arm = src['arm']
    R.pose(arm, 'MC_RPG7_idle', 0)
    offs = R.palm_offsets(src)
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_WORKBENCH'
    sc.display.shading.color_type = 'TEXTURE'
    sc.display.shading.light = 'STUDIO'
    sc.render.resolution_x, sc.render.resolution_y = 800, 600
    for o in src['new']:
        if o.type == 'MESH' and o not in src['arms'] and o not in (src['weapon'], src['rocket']):
            o.hide_render = True
    mat = {}
    for nm, col in (('red', (1, 0.1, 0.05, 1)), ('blue', (0.1, 0.3, 1, 1)), ('yellow', (1, 0.9, 0, 1))):
        m = bpy.data.materials.new('chk_' + nm)
        m.diffuse_color = col
        mat[nm] = m
    sc.display.shading.color_type = 'MATERIAL'
    sc.display.shading.show_xray = True          # the markers show through the hands
    sc.display.shading.xray_alpha = 0.6
    for o in src['arms'] + [src['weapon'], src['rocket']]:
        for m in o.data.materials:
            if m:
                img = next((n.image for n in m.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image), None)
                m.diffuse_color = (0.55, 0.55, 0.55, 1) if o in src['arms'] else ((0.35, 0.3, 0.25, 1) if o is src['weapon'] else (0.45, 0.5, 0.3, 1))
    cam = bpy.data.objects.new('chk_cam', bpy.data.cameras.new('chk_cam'))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.type = 'ORTHO'
    tiles = []
    marks = []
    for f in CHECK_FRAMES:
        R.pose(arm, 'MC_RPG7_reload', f)
        for o in marks:
            bpy.data.objects.remove(o, do_unlink=True)
        marks = []
        for s in ('r', 'l'):
            sign, off, _ = offs[s]
            _, fwd, n, _ = R.hand_axes(arm, s, sign)
            p = R.bone_world(arm, R.bone_name(arm, f'hand_{s}')) @ off
            bpy.ops.mesh.primitive_uv_sphere_add(radius=0.01, location=p)
            marks.append(bpy.context.object)
            marks[-1].data.materials.append(mat['yellow'])
            for d, m in ((fwd, 'red'), (n, 'blue')):
                bpy.ops.mesh.primitive_cylinder_add(radius=0.003, depth=0.08, location=p + d * 0.04)
                o = bpy.context.object
                o.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
                o.data.materials.append(mat[m])
                bpy.ops.mesh.primitive_cone_add(radius1=0.008, depth=0.02, location=p + d * 0.09)
                c = bpy.context.object
                c.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
                c.data.materials.append(mat[m])
                marks += [o, c]
        # view from the right of the shooter (world -X), a little from above and behind, aimed at the hands
        hr = R.bone_world(arm, R.bone_name(arm, 'hand_r')).translation
        hl = R.bone_world(arm, R.bone_name(arm, 'hand_l')).translation
        tgt = (hr + hl) / 2
        cam.data.ortho_scale = max(0.45, (hr - hl).length * 1.8)
        d = Vector((-1, 0.2, 0.35)).normalized()
        cam.location = tgt + d * 2
        cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
        p = f'/tmp/fp_w_rpg7_{f}.png'
        sc.render.filepath = p
        bpy.ops.render.render(write_still=True)
        img = bpy.data.images.load(p)
        tiles.append(np.array(img.pixels[:]).reshape(600, 800, 4))
    top = np.concatenate(tiles[:2], axis=1)
    bot = np.concatenate(tiles[2:], axis=1)
    big = np.concatenate([bot, top], axis=0)          # Blender images start at the bottom row
    out = bpy.data.images.new('fp_check', big.shape[1], big.shape[0])
    out.pixels = big.ravel()
    out.filepath_raw = PREV
    out.file_format = 'PNG'
    out.save()
    print(f'wrote {PREV} (frames {CHECK_FRAMES} of MC_RPG7_reload)')


if __name__ == '__main__':
    main()

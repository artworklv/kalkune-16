"""Build the textures of the shot and blast effects: web/public/fx/volumes.png and web/public/fx/particles.png.

Run headless (does not touch the house scene or the Blender preferences):
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup -P blender/build_fx.py

Environment switches for iteration:
    FX_FAST=1      tiles of 128 px, low simulation resolution, few samples (a check of the pipeline in about 1 min)
    FX_ONLY=...    comma list of parts: volumes, particles (default: both)
    FX_REUSE=1     no simulation and no render: use the renders of the last run in /tmp/k16fx (same FX_FAST)

volumes.png (2048 x 2048, data, not colour): flipbooks of 3 Mantaflow simulations, rendered with Cycles.
    Each texel has 3 channels, each stored as sqrt(value) (the shader squares them):
        R heat     the light of the flame, seen through the smoke: the level of the frame x (the heat / the hottest
                   of the frame) cubed (0..1; the shader maps it to a colour and a strength)
        G light    the light of white smoke from the sun above and from the sky, times the opacity (premultiplied)
        B opacity  the cover of the smoke (alpha)
    Books (frame 0 at the top left, rows from the top, each frame a tile of 256 px with a free border):
        0 fireball  8 x 4 frames, the top half: a ball of fire that burns out into dark smoke (1.4 s of simulation)
        1 smoke     4 x 4 frames, the bottom left quarter: a puff of smoke that rolls and opens (2.5 s)
        2 dust      4 x 4 frames, the bottom right quarter: a burst of dust that spreads low and settles (1.6 s)
particles.png (1024 x 1024, sRGB colour + alpha): 4 x 4 tiles of 256 px; tile index = row * 4 + col, row 0 at the top:
        0 smoke (one frame of book 1), 1 dust (one frame of book 2), 2 spark streak (along u), 3 drop,
        4 chip, 5 glitter, 6 shard (a second chip), 7 glow,
        8..11 muzzle flash from the side (flame from the left edge to +u, 4 variants),
        12..15 muzzle flash from the front (star, 4 variants)
    The flashes are emission volumes of 3D value noise, projected along the view (numpy, no simulation).

All random numbers have fixed seeds. Mantaflow runs on the CPU; the renders use the Metal GPU when present.
"""
import bpy, math, os, shutil, time
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FXD = os.path.join(ROOT, 'web', 'public', 'fx')
TMP = '/tmp/k16fx'
FAST = os.environ.get('FX_FAST') == '1'
REUSE = os.environ.get('FX_REUSE') == '1'       # use the renders of the last run in /tmp/k16fx (no simulation)
ONLY = set(filter(None, os.environ.get('FX_ONLY', '').split(','))) or {'volumes', 'particles'}
T = 128 if FAST else 256             # tile size of volumes.png (px)
TP = 256                             # tile size of particles.png (px)
SAMPLES = 16 if FAST else 96
os.makedirs(FXD, exist_ok=True)
os.makedirs(TMP, exist_ok=True)


# ----------------------------------------------------------------------------- numpy helpers

def sstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def grid2(n):
    """u, v in -1..1 at the texel centres; row 0 = top (v = +1)."""
    c = (np.arange(n) + 0.5) / n * 2 - 1
    v, u = np.meshgrid(-c, c, indexing='ij')
    return u, v


def value_noise(shape, cells, rng):
    """Smooth value noise on a grid of `shape` (2 or 3 axes) with `cells` lattice cells along each axis (0..1)."""
    lat = rng.random(tuple(c + 2 for c in cells))
    axes = []
    for n, c in zip(shape, cells):
        x = np.arange(n) / n * c
        i = np.floor(x).astype(int)
        f = x - i
        axes.append((i, f * f * (3 - 2 * f)))
    out = 0
    for corner in range(1 << len(shape)):
        w, idx = 1.0, []
        for k, (i, f) in enumerate(axes):
            b = (corner >> k) & 1
            sh = [1] * len(shape)
            sh[k] = -1
            w = w * (f if b else 1 - f).reshape(sh)
            idx.append((i + b).reshape(sh))
        out = out + w * lat[tuple(idx)]
    return out


def fractal(shape, base, octaves, rng):
    out, amp, tot = 0, 1.0, 0.0
    for o in range(octaves):
        c = base * 2 ** o
        out = out + amp * value_noise(shape, tuple(c for _ in shape), rng)
        tot += amp
        amp *= 0.5
    return out / tot


def border(n, inner=0.86):
    """1 inside, 0 at the edge of a tile (no bleeding between tiles and no hard cut of a sprite)."""
    u, v = grid2(n)
    return 1 - sstep(inner, 0.985, np.maximum(np.abs(u), np.abs(v)))


def save_png(path, arr, noncolor):
    """arr: (h, w, 3|4) floats, row 0 = TOP. Writes an 8-bit PNG."""
    h, w, c = arr.shape
    img = bpy.data.images.new('_fx', w, h, alpha=(c == 4))
    if noncolor:
        img.colorspace_settings.name = 'Non-Color'
    if c == 3:
        arr = np.concatenate([arr, np.ones((h, w, 1), np.float32)], 2)
    img.pixels.foreach_set(np.clip(arr[::-1], 0, 1).astype(np.float32).ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)
    print(f'  {os.path.relpath(path, ROOT)}: {w} x {h}, {os.path.getsize(path) / 1e6:.2f} MB', flush=True)


def resize(a, n):
    """Box-filter resize of a (h, w, c) array with h = w = k * n."""
    k = a.shape[0] // n
    return a.reshape(n, k, n, k, -1).mean((1, 3)) if k > 1 else a


# ----------------------------------------------------------------------------- scene, renderer

def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.cameras, bpy.data.lights,
                 bpy.data.worlds, bpy.data.textures):
        for d in list(coll):
            coll.remove(d)


def link(ob):
    bpy.context.scene.collection.objects.link(ob)
    return ob


def setup_render():
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    try:
        p = bpy.context.preferences.addons['cycles'].preferences
        p.compute_device_type = 'METAL'
        p.get_devices()
        metal = False
        for d in p.devices:
            d.use = d.type == 'METAL'
            metal |= d.use
        sc.cycles.device = 'GPU' if metal else 'CPU'
    except Exception as e:      # no GPU: the CPU renders the same picture, slower
        print('cycles: CPU', e)
    sc.cycles.samples = SAMPLES
    sc.cycles.use_adaptive_sampling = False
    sc.cycles.use_denoising = True
    sc.cycles.seed = 7
    sc.cycles.max_bounces = 4
    sc.cycles.volume_bounces = 2
    sc.cycles.transparent_max_bounces = 8
    sc.cycles.volume_step_rate = 0.5
    sc.render.resolution_x = sc.render.resolution_y = T
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = 'OPEN_EXR'
    sc.render.image_settings.color_depth = '32'
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'None'
    sc.view_settings.exposure = 0
    sc.view_settings.gamma = 1
    sc.render.fps = 24
    if sc.world is None:
        sc.world = bpy.data.worlds.new('World')
    sc.world.use_nodes = True


def set_world(strength):
    w = bpy.context.scene.world
    bg = w.node_tree.nodes.get('Background')
    bg.inputs['Color'].default_value = (0.55, 0.58, 0.62, 1)
    bg.inputs['Strength'].default_value = strength


def render_exr(name):
    """Renders the current frame to TMP/<name>.exr."""
    sc = bpy.context.scene
    sc.render.filepath = os.path.join(TMP, name + '.exr')
    bpy.ops.render.render(write_still=True)


def load_exr(name):
    """TMP/<name>.exr as (h, w, 4) floats, row 0 = TOP, colour NOT premultiplied."""
    img = bpy.data.images.load(os.path.join(TMP, name + '.exr'))
    w, h = img.size
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    bpy.data.images.remove(img)
    a = a.reshape(h, w, 4)[::-1].copy()
    al = a[..., 3:4]
    a[..., :3] = np.where(al > 1e-4, a[..., :3] / np.maximum(al, 1e-4), 0)      # float images are premultiplied
    return a


# ----------------------------------------------------------------------------- simulations

def blob(name, centre, radius, n, squash, rng):
    """A cluster of `n` spheres round `centre` (an irregular start of the gas)."""
    import bmesh
    bm = bmesh.new()
    for i in range(n):
        d = rng.normal(size=3)
        d /= np.linalg.norm(d)
        r = radius * rng.uniform(0.45, 0.8)
        off = d * radius * rng.uniform(0.0, 0.4) * np.array([1, 1, squash])
        m = bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=r)
        for v in m['verts']:
            v.co.x += off[0]
            v.co.y += off[1]
            v.co.z = v.co.z * squash + off[2]
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = link(bpy.data.objects.new(name, me))
    ob.location = centre
    return ob


def simulate(name, size, centre, res, frames, gas, flow, grow=None):
    """A gas domain (cube of `size` m, bottom at z 0) and a flow blob; bakes `frames` frames. Without `grow` the blob
    gives its gas once (one shot). `grow` = (scale at frame 1, scale at the last inflow frame, last inflow frame): the
    blob grows and gives gas until that frame (a burst that expands)."""
    bpy.ops.mesh.primitive_cube_add(size=size, location=(0, 0, size / 2))
    dom = bpy.context.object
    dom.name = name + '_domain'
    m = dom.modifiers.new('Fluid', 'FLUID')
    m.fluid_type = 'DOMAIN'
    d = m.domain_settings
    d.domain_type = 'GAS'
    d.resolution_max = res
    d.cache_directory = os.path.join(TMP, 'cache', name)
    shutil.rmtree(d.cache_directory, ignore_errors=True)
    d.cache_type = 'ALL'
    d.cache_frame_start, d.cache_frame_end = 1, frames
    d.use_adaptive_domain = False
    for k, v in gas.items():
        setattr(d, k, v)
    if not FAST:
        d.use_noise = True
        d.noise_scale = 2
        d.noise_strength = gas.get('noise_strength', 1.0)
    rng = np.random.default_rng(flow.pop('seed'))
    src = blob(name + '_flow', centre, flow.pop('radius'), flow.pop('n', 7), flow.pop('squash', 1.0), rng)
    f = src.modifiers.new('Fluid', 'FLUID')
    f.fluid_type = 'FLOW'
    fs = f.flow_settings
    fs.flow_behavior = 'INFLOW' if grow else 'GEOMETRY'
    fs.flow_source = 'MESH'
    fs.use_initial_velocity = True
    fs.subframes = 2
    for k, v in flow.items():
        setattr(fs, k, v)
    if grow:
        s0, s1, last = grow
        for f, s, on in ((1, s0, True), (last, s1, True), (last + 1, s1, False)):
            src.scale = (s, s, s)
            src.keyframe_insert('scale', frame=f)
            fs.use_inflow = on
            fs.keyframe_insert('use_inflow', frame=f)
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 1, frames
    t0 = time.time()
    with bpy.context.temp_override(object=dom, active_object=dom, scene=sc):
        bpy.ops.fluid.bake_all()
    print(f'{name}: baked {frames} frames at {res} in {time.time() - t0:.0f}s', flush=True)
    src.hide_render = True
    return dom


def volume_material(name, dom, mode, density):
    """mode 'lit': white smoke lit by the scene; 'heat': the flame as emission behind black absorbing smoke."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    dens = nt.nodes.new('ShaderNodeAttribute')
    dens.attribute_name = 'density'
    mul = nt.nodes.new('ShaderNodeMath')
    mul.operation = 'MULTIPLY'
    mul.inputs[1].default_value = density
    nt.links.new(dens.outputs['Fac'], mul.inputs[0])
    if mode == 'lit':
        pv = nt.nodes.new('ShaderNodeVolumePrincipled')
        pv.inputs['Color'].default_value = (0.82, 0.82, 0.82, 1)
        pv.inputs['Anisotropy'].default_value = 0.25
        pv.inputs['Emission Strength'].default_value = 0
        pv.inputs['Blackbody Intensity'].default_value = 0
        nt.links.new(mul.outputs[0], pv.inputs['Density'])
        nt.links.new(pv.outputs[0], out.inputs['Volume'])
    else:
        flame = nt.nodes.new('ShaderNodeAttribute')
        flame.attribute_name = 'flame'
        ramp = nt.nodes.new('ShaderNodeValToRGB')
        cr = ramp.color_ramp
        cr.elements[0].position, cr.elements[0].color = 0.0, (0, 0, 0, 1)
        cr.elements[1].position, cr.elements[1].color = 1.0, (1, 1, 1, 1)
        nt.links.new(flame.outputs['Fac'], ramp.inputs['Fac'])
        em = nt.nodes.new('ShaderNodeEmission')
        em.inputs['Color'].default_value = (1, 1, 1, 1)
        nt.links.new(ramp.outputs['Color'], em.inputs['Strength'])
        ab = nt.nodes.new('ShaderNodeVolumeAbsorption')
        ab.inputs['Color'].default_value = (0, 0, 0, 1)
        nt.links.new(mul.outputs[0], ab.inputs['Density'])
        add = nt.nodes.new('ShaderNodeAddShader')
        nt.links.new(em.outputs[0], add.inputs[0])
        nt.links.new(ab.outputs[0], add.inputs[1])
        nt.links.new(add.outputs[0], out.inputs['Volume'])
    return mat


def camera_and_sun(view_size, centre_z):
    cam = link(bpy.data.objects.new('cam', bpy.data.cameras.new('cam')))
    cam.data.type = 'ORTHO'
    cam.data.ortho_scale = view_size
    cam.location = (0, -20, centre_z)
    cam.rotation_euler = (math.pi / 2, 0, 0)
    cam.data.clip_end = 60
    bpy.context.scene.camera = cam
    sun = link(bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN')))
    sun.data.energy = 4.0
    sun.data.angle = math.radians(8)
    # from above, a little from the camera side and from the left: the top of the smoke is bright, the bottom dark
    sun.rotation_euler = (math.radians(28), math.radians(-14), 0)
    return cam, sun


def render_book(name, dom, frames, heat, density, view_size, centre_z):
    """Renders the frames of one simulation to TMP/<name>_lit_<i>.exr (and _heat_<i>.exr)."""
    cam, sun = camera_and_sun(view_size, centre_z)
    lit = volume_material(name + '_lit', dom, 'lit', density)
    hot = volume_material(name + '_heat', dom, 'heat', density) if heat else None
    dom.data.materials.clear()
    dom.data.materials.append(lit)
    sc = bpy.context.scene
    t0 = time.time()
    for i, f in enumerate(frames):
        sc.frame_set(f)
        dom.data.materials[0] = lit
        sun.hide_render = False
        set_world(1.0)
        sc.render.film_transparent = True
        render_exr(f'{name}_lit_{i:02d}')
        if hot:
            dom.data.materials[0] = hot
            sun.hide_render = True
            set_world(0.0)
            sc.render.film_transparent = False
            render_exr(f'{name}_heat_{i:02d}')
    print(f'{name}: rendered {len(frames)} frames in {time.time() - t0:.0f}s', flush=True)
    for ob in (cam, sun):
        bpy.data.objects.remove(ob, do_unlink=True)


def read_book(name, n, heat):
    """The renders of a book as (n, T, T, 3): heat, light x opacity, opacity (linear, 0..1)."""
    out = np.zeros((n, T, T, 3), np.float32)
    for i in range(n):
        a = load_exr(f'{name}_lit_{i:02d}')
        lum = a[..., :3] @ np.array([0.2126, 0.7152, 0.0722], np.float32)
        out[i, ..., 1] = lum * a[..., 3]
        out[i, ..., 2] = a[..., 3]
        if heat:
            out[i, ..., 0] = load_exr(f'{name}_heat_{i:02d}')[..., :3].max(-1)
    op = out[..., 2]
    if heat:
        # the flame is nearly even inside a young ball: the heat of a texel is the level of its frame (the hottest of
        # the frame / the hottest of the book) x (its heat / the hottest of the frame) cubed. The cube gives the flame
        # its structure: hot clumps and cooler gaps.
        h = out[..., 0]
        top = np.array([np.percentile(f[f > 1e-4], 99) if (f > 1e-4).any() else 0.0 for f in h], np.float32)
        level = top / max(top.max(), 1e-6)
        rel = np.clip(h / np.maximum(top, 1e-6)[:, None, None], 0, 1)
        out[..., 0] = level[:, None, None] * rel ** 3
    # normalise the light: the bright top of dense smoke is 1
    dense = op > 0.5
    sel = out[..., 1][dense] / op[dense]
    out[..., 1] /= max(np.percentile(sel, 99.5) if sel.size else 1, 1e-4)
    out[..., 1] = np.minimum(out[..., 1], op)
    out *= border(T)[None, ..., None]
    return np.clip(out, 0, 1)


def sim_frames(first, last, n):
    return [int(round(first + (last - first) * i / (n - 1))) for i in range(n)]


def simulate_and_render(res):
    """The 3 simulations; their renders go to TMP (read_book reads them)."""
    # 0 fireball: one burst of fuel that burns out into dark smoke
    clear_scene()
    setup_render()
    dom = simulate('fireball', 4.0, (0, 0, 1.5), res, 40, dict(
        alpha=0.3, beta=1.6, vorticity=0.3, burning_rate=0.9, flame_smoke=3.0, flame_vorticity=1.4,
        flame_ignition=1.2, flame_max_temp=2.4, use_dissolve_smoke=True, dissolve_speed=60, noise_strength=1.5,
        flame_smoke_color=(0.25, 0.24, 0.23)),
        dict(seed=11, radius=0.5, n=9, flow_type='BOTH', fuel_amount=2.5, temperature=2.2, density=0.7,
             velocity_normal=4.0), grow=(0.35, 1.6, 6))
    render_book('fireball', dom, sim_frames(2, 40, 32), True, 30.0, 4.0, 2.0)
    # 1 smoke: a slow puff that rises a little and rolls
    clear_scene()
    setup_render()
    dom = simulate('smoke', 3.0, (0, 0, 1.2), res, 60, dict(
        alpha=0.15, beta=0.8, vorticity=0.5, use_dissolve_smoke=True, dissolve_speed=120, noise_strength=0.8),
        dict(seed=12, radius=0.6, n=5, flow_type='SMOKE', density=1.0, temperature=0.6, velocity_normal=0.8),
        grow=(0.6, 1.3, 4))
    render_book('smoke', dom, sim_frames(2, 58, 16), False, 24.0, 3.0, 1.5)
    # 2 dust: a fast flat burst that spreads low and settles
    clear_scene()
    setup_render()
    dom = simulate('dust', 2.5, (0, 0, 0.8), res, 32, dict(
        alpha=-0.6, beta=0.0, vorticity=0.45, use_dissolve_smoke=True, dissolve_speed=45, noise_strength=0.9),
        dict(seed=13, radius=0.4, n=12, squash=0.65, flow_type='SMOKE', density=1.0, temperature=0.0,
             velocity_normal=6.0), grow=(0.5, 1.4, 3))
    render_book('dust', dom, sim_frames(2, 31, 16), False, 20.0, 2.5, 1.25)


def make_volumes():
    res = 40 if FAST else 72
    if not REUSE:
        simulate_and_render(res)
    books = {'fireball': read_book('fireball', 32, True), 'smoke': read_book('smoke', 16, False),
             'dust': read_book('dust', 16, False)}
    # the fine detail of the noise looks hard at the small size of a puff in the game: a light blur
    for k in ('smoke', 'dust'):
        b = books[k]
        books[k] = (4 * b + np.roll(b, 1, 1) + np.roll(b, -1, 1) + np.roll(b, 1, 2) + np.roll(b, -1, 2)) / 8

    atlas = np.zeros((8 * T, 8 * T, 3), np.float32)
    for i, fr in enumerate(books['fireball']):
        r, c = divmod(i, 8)
        atlas[r * T:(r + 1) * T, c * T:(c + 1) * T] = fr
    for k, name in enumerate(('smoke', 'dust')):
        for i, fr in enumerate(books[name]):
            r, c = divmod(i, 4)
            atlas[(4 + r) * T:(5 + r) * T, (4 * k + c) * T:(4 * k + c + 1) * T] = fr
    if FAST:        # the game expects 2048 px; a fast build doubles the texels
        atlas = atlas.repeat(2, 0).repeat(2, 1)
    save_png(os.path.join(FXD, 'volumes.png'), np.sqrt(atlas), noncolor=True)
    # preview: the books over a grey sky, as the game draws them (blender/previews/fx_volumes.png, half size)
    h, l, o = (resize(atlas, atlas.shape[0] // 2)[..., k] for k in range(3))
    sky = np.array([0.45, 0.5, 0.56], np.float32)
    smoke = np.where(np.arange(h.shape[0])[:, None, None] < h.shape[0] // 2, 0.35, 0.8)
    pic = sky * (1 - o[..., None]) + smoke * l[..., None] + hot_colour(h) * (h * 3)[..., None]
    save_png(os.path.join(ROOT, 'blender', 'previews', 'fx_volumes.png'), np.clip(pic, 0, 1) ** (1 / 2.2), noncolor=True)
    np.save(os.path.join(TMP, 'books.npy'), np.stack([books['smoke'][6], books['dust'][5]]))
    return books


# ----------------------------------------------------------------------------- particle atlas

HOT = np.array([[0.0, (0.55, 0.06, 0.01)], [0.25, (0.95, 0.28, 0.04)], [0.55, (1.0, 0.62, 0.2)],
                [0.85, (1.0, 0.9, 0.66)], [1.0, (1.0, 0.98, 0.92)]], dtype=object)


def hot_colour(t):
    """Colour of a flame of intensity t (0..1): dark red at the edge, yellow white in the core."""
    xs = np.array([float(p[0]) for p in HOT])
    cs = np.array([p[1] for p in HOT], np.float32)
    return np.stack([np.interp(t, xs, cs[:, k]) for k in range(3)], -1)


def flash_side(rng, n=TP, ports=True):
    """A muzzle flash seen from the side: emission of a 3D noise volume, summed along the view. The muzzle is at
    the left edge, the flame goes to +u (to the right)."""
    N = 96
    x = (np.arange(n) + 0.5) / n                    # 0 (muzzle) .. 1
    y = ((np.arange(n) + 0.5) / n * 2 - 1)[:, None]  # across, image rows
    z = (np.arange(N) + 0.5) / N * 2 - 1            # along the view
    Y, Z = y.reshape(1, n, 1), z.reshape(1, 1, N)
    noise = fractal((n // 2, n // 4, N // 2), 3, 4, rng)
    noise = noise.repeat(2, 0).repeat(4, 1).repeat(2, 2)[:n, :n, :N]         # (x, y, z)
    length = rng.uniform(0.78, 0.95)
    neck = rng.uniform(0.12, 0.22)                  # the narrow part after the muzzle
    bulb = rng.uniform(0.38, 0.6)                   # the widest part
    xs = x[:, None, None]
    r = np.sqrt(Y ** 2 + Z ** 2)
    width = (0.05 + 0.27 * np.exp(-((xs - bulb) / 0.22) ** 2) + 0.06 * sstep(0, neck, xs) * (1 - xs)) \
        * (0.75 + 0.5 * noise)
    em = np.clip(1 - r / np.maximum(width, 1e-3), 0, 1) ** 1.6 * (1 - sstep(length * 0.6, length, xs))
    em *= 0.35 + 0.9 * noise ** 2
    if ports:        # 2 side jets of the muzzle brake, a little forward
        for sgn in (1, -1):
            ang = math.radians(rng.uniform(55, 75))
            px = rng.uniform(0.03, 0.08)
            dx, dy = math.cos(ang), math.sin(ang) * sgn
            t = (xs - px) * dx + Y * dy
            q = np.sqrt(((xs - px) * dy - Y * dx) ** 2 + Z ** 2)
            jl = rng.uniform(0.3, 0.45)
            w = (0.025 + 0.09 * np.clip(t / jl, 0, 1)) * (0.7 + 0.6 * noise)
            em += 0.7 * np.clip(1 - q / w, 0, 1) ** 1.5 * (t > 0) * (1 - sstep(jl * 0.5, jl, t))
    img = em.sum(2).T / N * 6                       # rows = y, cols = x
    core = np.exp(-((x[None] - 0.02) / 0.08) ** 2 - (y / 0.07) ** 2)
    img = img + 0.8 * core
    return img


def flash_front(rng, n=TP):
    """A muzzle flash seen from the front: a hot core and 4 to 6 prongs of flame (the gas from the brake ports)."""
    u, v = grid2(n)
    r = np.hypot(u, v)
    ang = np.arctan2(v, u)
    nz = fractal((n, n), 4, 4, rng)
    k = int(rng.integers(4, 7))
    em = np.zeros_like(u)
    base = rng.uniform(0, 2 * np.pi)
    for i in range(k):
        a = base + 2 * np.pi * i / k + rng.uniform(-0.25, 0.25)
        L = rng.uniform(0.55, 0.95)
        da = np.angle(np.exp(1j * (ang - a)))
        w = 0.05 + 0.22 * r * (1 - r / L)
        prong = np.clip(1 - np.abs(da) * r / np.maximum(w, 1e-3), 0, 1) * (1 - sstep(L * 0.55, L, r))
        em = np.maximum(em, prong ** 1.3 * (0.6 + 0.6 * nz))
    em += np.exp(-(r / 0.16) ** 2) * 1.3 + 0.35 * np.exp(-(r / 0.42) ** 2) * nz
    return em


def emissive_tile(em, gain=1.0):
    """Colour and alpha of an additive sprite from its emission: colour x alpha = the light."""
    e = np.clip(em * gain, 0, None)
    a = np.clip(e * 2.0, 0, 1)
    col = hot_colour(np.clip(0.3 + e * 0.75, 0, 1))
    return np.concatenate([col, a[..., None]], -1)


def make_particles(books):
    n = TP
    u, v = grid2(n)
    r = np.hypot(u, v)
    ang = np.arctan2(v, u)
    out = np.zeros((4 * n, 4 * n, 4), np.float32)
    white = np.ones((n, n, 3), np.float32)

    def put(i, rgb, a):
        rr, cc = divmod(i, 4)
        out[rr * n:(rr + 1) * n, cc * n:(cc + 1) * n, :3] = np.clip(rgb, 0, 1)
        out[rr * n:(rr + 1) * n, cc * n:(cc + 1) * n, 3] = np.clip(a * border(n, 0.9), 0, 1)

    # 0, 1: one frame of the smoke and the dust books (white, lit from above)
    if books is None:
        books = np.load(os.path.join(TMP, 'books.npy'))
    for i in (0, 1):
        fr = books[i]
        if fr.shape[0] != n:
            fr = fr.repeat(n // fr.shape[0], 0).repeat(n // fr.shape[0], 1)
        light = 0.35 + 0.65 * fr[..., 1] / np.maximum(fr[..., 2], 1e-3)
        put(i, white * np.clip(light, 0, 1)[..., None] ** (1 / 2.2), fr[..., 2])
    # 2: spark streak along u (the quad stretches along the velocity), a white core, yellow edges
    au = np.abs(u)
    streak = np.exp(-(v / (0.012 + 0.05 * (1 - au))) ** 2) * (1 - sstep(0.55, 0.95, au))
    core = np.exp(-(v / 0.022) ** 2) * (1 - sstep(0.3, 0.8, au))
    put(2, np.stack([np.ones_like(u), 0.78 + 0.22 * core, 0.42 + 0.58 * core], -1), np.clip(streak + 0.5 * core, 0, 1))
    # 3: a drop, lit from the upper left
    shade = 0.75 + 0.25 * np.clip(-(u + v) * 0.6 + 0.4, 0, 1) + 0.6 * np.exp(-(np.hypot(u + 0.25, v - 0.25) / 0.12) ** 2)
    put(3, white * shade[..., None], 1 - sstep(0.55, 0.65, r))

    def chip(seed_, k):
        g = np.random.default_rng(seed_)
        poly = [(np.cos(t) * g.uniform(0.35, 0.85), np.sin(t) * g.uniform(0.25, 0.65))
                for t in np.sort(g.uniform(0, 2 * np.pi, k))]
        inside = np.ones_like(u, bool)
        for i in range(len(poly)):
            (ax, ay), (bx, by) = poly[i], poly[(i + 1) % len(poly)]
            inside &= (bx - ax) * (v - ay) - (by - ay) * (u - ax) >= 0
        facet = 0.62 + 0.38 * (np.sin(ang * 3 + g.uniform(0, 6)) * 0.5 + 0.5)
        grain = 0.85 + 0.3 * fractal((n, n), 16, 3, g)
        edge = 1 - 0.25 * sstep(0.5, 0.85, r)
        return white * (facet * grain * edge)[..., None], inside.astype(np.float32)

    put(4, *chip(304, 7))
    glit = np.exp(-(r / 0.07) ** 2) + 0.8 * np.exp(-(u / 0.02) ** 2) * np.exp(-(v / 0.6) ** 2) \
        + 0.8 * np.exp(-(v / 0.02) ** 2) * np.exp(-(u / 0.6) ** 2)
    put(5, white, np.clip(glit, 0, 1))
    put(6, *chip(306, 5))
    # 7: a soft glow
    put(7, white, np.exp(-(r / 0.38) ** 2) * (1 - sstep(0.8, 1.0, r)))
    # 8..11: side flashes, 12..15: front flashes
    for i in range(4):
        em = flash_side(np.random.default_rng(310 + i), n, ports=i != 3)
        t = emissive_tile(em / max(np.percentile(em, 99.7), 1e-4))
        put(8 + i, t[..., :3], t[..., 3])
        em = flash_front(np.random.default_rng(320 + i), n)
        t = emissive_tile(em / max(np.percentile(em, 99.8), 1e-4))
        put(12 + i, t[..., :3], t[..., 3])
    save_png(os.path.join(FXD, 'particles.png'), out, noncolor=False)


def main():
    t0 = time.time()
    books = None
    if 'volumes' in ONLY:
        b = make_volumes()
        books = np.stack([b['smoke'][6], b['dust'][5]])
    if 'particles' in ONLY:
        make_particles(books)
    print(f'done in {time.time() - t0:.0f}s', flush=True)


if __name__ == '__main__':
    main()

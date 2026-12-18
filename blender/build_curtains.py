"""The fabrics of the curtains (web/src/curtains.js): Soviet flats of the 1970s and 1980s. All textures are drawn here
with numpy (no downloaded images): 3 tulle laces, 7 drape fabrics, 3 kitchen fabrics.

  /Applications/Blender.app/Contents/MacOS/Blender -b -P blender/build_curtains.py [-- SHEET.png]

Writes web/public/curtains/: tulle_<n>.png and kitchen_<n>.png (RGBA), drape_<n>.jpg. With a path after `--` it also
writes one image with all the fabrics, for a check by eye.

Each texture is SIZE x SIZE pixels and repeats along u. The tulle and the drapes repeat along v too. A kitchen
texture is the whole height of the curtain: the hem with the string at the top, the lace edge at the bottom.
One texture is FOLDS folds wide (curtains.js: `FABRIC`). The shading of the folds is in the texture: the crest of a
fold (toward the room) is at 1/4 of its width, the valley at 3/4, as in the panels of curtains.js."""
import math, os, struct, sys, zlib
import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'web', 'public', 'curtains')
SIZE = 512
FOLDS = dict(tulle=4, drape=4, kitchen=8)
TAU = 2 * math.pi
AA = 1.5 / SIZE     # soft edge of a figure

# row 0 = the bottom of the image (Blender order): v goes up
U, V = np.meshgrid((np.arange(SIZE) + 0.5) / SIZE, (np.arange(SIZE) + 0.5) / SIZE)


def rgb(text):
    """'#rrggbb' -> sRGB floats."""
    return np.array([int(text[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)


def wrap(d):
    """Distance on the repeating texture: -0.5..0.5."""
    return (d + 0.5) % 1.0 - 0.5


def step(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def noise(fu, fv, seed):
    """Value noise that repeats: fu x fv cells in the texture."""
    r = np.random.default_rng(seed).random((fv, fu)).astype(np.float32)
    x, y = U * fu, V * fv
    xi, yi = np.floor(x).astype(int), np.floor(y).astype(int)
    xf, yf = x - xi, y - yi
    xf, yf = xf * xf * (3 - 2 * xf), yf * yf * (3 - 2 * yf)
    x0, x1, y0, y1 = xi % fu, (xi + 1) % fu, yi % fv, (yi + 1) % fv
    return (r[y0, x0] * (1 - xf) + r[y0, x1] * xf) * (1 - yf) + (r[y1, x0] * (1 - xf) + r[y1, x1] * xf) * yf


def fbm(freq, seed, octaves=4):
    out, amp, total = 0, 1.0, 0.0
    for o in range(octaves):
        out = out + amp * noise(freq << o, freq << o, seed + o)
        total += amp
        amp *= 0.5
    return out / total


def folds(count, depth, seed):
    """Brightness of `count` vertical folds: 1 on the crest of a fold, 1 - depth in its valley. Long soft creases
    make the folds differ a little."""
    valley = 0.5 - 0.5 * np.sin(TAU * U * count)
    crease = noise(count * 2, 2, seed) - 0.5
    return 1 - depth * np.clip(valley ** 1.3 + 0.35 * crease, 0, 1.2)


def weave(threads, strength, seed, slub=0.5, cross=0.6):
    """Plain weave: `threads` threads in the texture each way (`cross` = how much each crossing shows), with thick
    and thin threads (`slub`)."""
    a = np.sin(TAU * U * threads / 2) * np.sin(TAU * V * threads / 2)
    warp = noise(threads // 2, 3, seed) - 0.5         # a thread keeps its thickness along its length
    weft = noise(3, threads // 2, seed + 1) - 0.5
    return 1 + strength * (cross * a + slub * (warp + weft))


def local(cu, cv, angle=0.0):
    """Coordinates about the point (cu, cv), turned by `angle`."""
    du, dv = wrap(U - cu), wrap(V - cv)
    c, s = math.cos(angle), math.sin(angle)
    return du * c + dv * s, -du * s + dv * c


def disc(cu, cv, r):
    x, y = local(cu, cv)
    return step(r + AA, r - AA, np.hypot(x, y))


def ring(cu, cv, r, width):
    x, y = local(cu, cv)
    return step(width + AA, width - AA, np.abs(np.hypot(x, y) - r))


def flower(cu, cv, r, petals, angle=0.0, waist=0.45, power=0.8):
    """A flower of round petals."""
    x, y = local(cu, cv, angle)
    edge = r * (waist + (1 - waist) * np.abs(np.cos(petals / 2 * np.arctan2(y, x))) ** power)
    return step(edge + AA, edge - AA, np.hypot(x, y))


def leaf(cu, cv, length, width, angle):
    """A pointed leaf that starts at (cu, cv) and goes along `angle`; with its middle vein."""
    x, y = local(cu, cv, angle)
    t = np.clip(x / length, 0, 1)
    half = width * np.sin(math.pi * t) ** 0.8
    body = step(AA, -AA, np.abs(y) - half) * (x > 0) * (x < length)
    return body, body * step(0.004, 0.002, np.abs(y))


def line(u0, v0, u1, v1, width):
    """A straight line (not across the edge of the texture)."""
    du, dv = u1 - u0, v1 - v0
    t = np.clip(((U - u0) * du + (V - v0) * dv) / (du * du + dv * dv), 0, 1)
    return step(width + AA, width - AA, np.hypot(U - u0 - t * du, V - v0 - t * dv))


def over(base, colour, mask):
    return base * (1 - mask[..., None]) + np.asarray(colour, np.float32) * mask[..., None]


def write_png(path, px):
    """px: (h, w, 4) uint8, row 0 = top. Each row gets the filter (none, left, up) with the smallest sum, and the
    data the strongest compression: the fabrics have long runs along a row or a column."""
    h, w, _ = px.shape
    raw = px.reshape(h, w * 4).astype(np.int16)
    left = raw - np.concatenate([np.zeros((h, 4), np.int16), raw[:, :-4]], 1)
    up = raw - np.concatenate([np.zeros((1, w * 4), np.int16), raw[:-1]], 0)
    rows = np.stack([raw, left, up]).astype(np.uint8)                       # the filter types 0, 1, 2 of PNG
    cost = np.abs(rows.astype(np.int8).astype(np.int16)).sum(2)
    best = cost.argmin(0)
    data = b''.join(bytes([f]) + rows[f, y].tobytes() for y, f in enumerate(best.tolist()))

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))

    with open(path, 'wb') as fh:
        fh.write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
                 + chunk(b'IDAT', zlib.compress(data, 9)) + chunk(b'IEND', b''))


def save(name, colour, alpha=None, quality=92):
    """colour: (SIZE, SIZE, 3) sRGB floats, row 0 = bottom; alpha: (SIZE, SIZE) -> PNG (the opacity in 32 steps),
    else JPEG."""
    px = np.concatenate([np.clip(colour, 0, 1), np.ones((SIZE, SIZE, 1)) if alpha is None else np.round(np.clip(alpha, 0, 1) * 31)[..., None] / 31], 2)
    if alpha is None:
        img = bpy.data.images.new('_fabric', SIZE, SIZE)
        img.pixels.foreach_set(px.astype(np.float32).ravel())
        img.filepath_raw = os.path.join(OUT, name + '.jpg')
        img.file_format = 'JPEG'
        img.save(quality=quality)
        bpy.data.images.remove(img)
    else:
        write_png(os.path.join(OUT, name + '.png'), np.round(px[::-1] * 255).astype(np.uint8))
    SHEET.append((name, px))


SHEET = []


# ----------------------------------------------------------------------------- tulle: cotton lace net with figures

def net(cells, thread=0.82, hole=0.3):
    """The net between the figures: diamond cells; opacity of a thread and of a hole."""
    a = np.abs(np.sin(math.pi * (U + V) * cells))
    b = np.abs(np.sin(math.pi * (U - V) * cells))
    return hole + (thread - hole) * step(0.5, 0.25, np.minimum(a, b))


def tulle(name, colour, figures, veins, seed):
    """`figures`: mask of the dense figures; `veins`: thin open lines in them."""
    f = folds(FOLDS['tulle'], 0.16, seed)
    slope = np.abs(np.cos(TAU * U * FOLDS['tulle']))         # the cloth is seen at an angle between crest and valley
    alpha = np.maximum(net(88), 0.93 * figures)
    alpha = alpha - 0.45 * veins * figures
    alpha = alpha + (1 - alpha) * 0.3 * slope
    shade = (1 - 0.05 * figures) * f
    save(name, rgb(colour)[None, None] * shade[..., None], alpha)


def tulle_flowers():
    """Large flowers in a half-drop repeat, leaves between them, a small flower in each gap."""
    fig, vein = np.zeros_like(U), np.zeros_like(U)
    for cu, cv, turn in ((0.25, 0.25, 0.0), (0.75, 0.75, 0.39)):
        fig = np.maximum(fig, flower(cu, cv, 0.17, 8, turn))
        vein = np.maximum(vein, ring(cu, cv, 0.075, 0.006))
        vein = np.maximum(vein, flower(cu, cv, 0.045, 8, turn + 0.39))
        for k in range(8):
            a = turn + TAU * k / 8
            vein = np.maximum(vein, line(cu + 0.085 * math.cos(a), cv + 0.085 * math.sin(a), cu + 0.15 * math.cos(a), cv + 0.15 * math.sin(a), 0.003))
        for k in range(4):
            a = TAU * (k + 0.5) / 4
            body, mid = leaf(cu + 0.17 * math.cos(a), cv + 0.17 * math.sin(a), 0.13, 0.036, a)
            fig, vein = np.maximum(fig, body), np.maximum(vein, mid)
    for cu, cv in ((0.75, 0.25), (0.25, 0.75)):
        fig = np.maximum(fig, flower(cu, cv, 0.06, 5, 0.3))
        vein = np.maximum(vein, disc(cu, cv, 0.016))
        for k in range(4):
            a = TAU * k / 4
            fig = np.maximum(fig, disc(cu + 0.1 * math.cos(a), cv + 0.1 * math.sin(a), 0.012))
    tulle('tulle_1', '#f6f4ee', fig, vein, 11)


def tulle_leaves():
    """Wavy stems with leaves on both sides and berries; small spots in the net."""
    fig, vein = np.zeros_like(U), np.zeros_like(U)
    for cu, phase in ((0.25, 0.0), (0.75, 0.5)):
        stem = cu + 0.05 * np.sin(TAU * (V + phase))
        fig = np.maximum(fig, step(0.009 + AA, 0.009 - AA, np.abs(wrap(U - stem))))
        for k in range(8):
            v = (k + 0.5) / 8
            u = cu + 0.05 * math.sin(TAU * (v + phase))
            side = 1 if k % 2 else -1
            a = math.pi / 2 - side * 1.05
            body, mid = leaf(u, v, 0.16, 0.042, a)
            fig, vein = np.maximum(fig, body), np.maximum(vein, mid)
            for j in range(3):
                bu, bv = u - side * (0.045 + 0.022 * j), v + 0.035 - 0.03 * j
                fig = np.maximum(fig, disc(bu, bv, 0.011))
    for k in range(8):
        for j in range(8):
            fig = np.maximum(fig, disc((k + 0.5 * (j % 2)) / 8 + 0.03, (j + 0.5) / 8, 0.006))
    tulle('tulle_2', '#f1ead8', fig, vein, 23)


def tulle_ornament():
    """Rosettes in a diamond grid, joined by rings: a geometric lace."""
    fig, vein = np.zeros_like(U), np.zeros_like(U)
    for k in range(4):
        for j in range(4):
            cu, cv = (k + 0.5 * (j % 2) + 0.25) / 4, (j + 0.5) / 4
            fig = np.maximum(fig, flower(cu, cv, 0.062, 6, 0.52 * (j % 2), waist=0.35, power=1.2))
            vein = np.maximum(vein, disc(cu, cv, 0.014))
            fig = np.maximum(fig, ring(cu, cv, 0.105, 0.0065))
            fig = np.maximum(fig, ring(cu, cv, 0.125, 0.003))
    tulle('tulle_3', '#f7f6f2', fig, vein, 37)


# ----------------------------------------------------------------------------- drapes: heavy cotton and jacquard

def drape(name, colour, threads=170, relief=0.10, seed=1):
    """Fold shading and weave on a colour image."""
    c = colour * (folds(FOLDS['drape'], 0.34, seed) * weave(threads, relief, seed + 3) * (0.96 + 0.08 * fbm(4, seed + 7)))[..., None]
    save(name, c)


def plain(colour):
    return np.broadcast_to(rgb(colour)[None, None], (SIZE, SIZE, 3)).copy()


def drape_mustard():
    """Plain mustard cloth with a coarse weave."""
    drape('drape_1', plain('#b98a2c'), threads=128, relief=0.2, seed=101)


def drape_damask():
    """Gold jacquard, tone on tone: pointed medallions in a half-drop repeat."""
    fig = np.zeros_like(U)
    for cu, cv in ((0.25, 0.25), (0.75, 0.75)):
        x, y = local(cu, cv)
        ogee = np.abs(x) / 0.2 + (np.abs(y) / 0.24) ** 1.6          # the pointed oval
        fig = np.maximum(fig, step(1.0, 0.94, ogee) - step(0.84, 0.78, ogee))
        fig = np.maximum(fig, flower(cu, cv, 0.085, 6, math.pi / 6, waist=0.3))
        for a in (math.pi / 2, -math.pi / 2):
            fig = np.maximum(fig, leaf(cu, cv + 0.07 * math.sin(a), 0.11, 0.03, a)[0])
        for s in (-1, 1):
            fig = np.maximum(fig, disc(cu + s * 0.25, cv, 0.022))
    # the figure is satin on a matt ground: lighter, and its threads go the other way
    c = over(plain('#a8792b'), rgb('#d0a44a'), fig * (0.85 + 0.15 * np.sin(TAU * V * 85)))
    drape('drape_2', c, threads=200, relief=0.07, seed=202)


def drape_olive():
    """Olive green with small cream flowers."""
    c = plain('#6b6d35')
    r = np.random.default_rng(5)
    for k in range(6):
        for j in range(6):
            cu, cv = (k + 0.5 * (j % 2) + 0.25) / 6, (j + 0.5) / 6
            turn = r.random() * TAU
            body, _ = leaf(cu, cv, 0.05, 0.013, turn + 2.2)
            c = over(c, rgb('#434a22'), body)
            body, _ = leaf(cu, cv, 0.05, 0.013, turn + 4.0)
            c = over(c, rgb('#434a22'), body)
            c = over(c, rgb('#e8dcae'), flower(cu, cv, 0.026, 5, turn))
            c = over(c, rgb('#c98a2a'), disc(cu, cv, 0.008))
    drape('drape_3', c, threads=170, relief=0.1, seed=303)


def drape_red():
    """Dark red with a geometric ornament in gold: a diamond grid with small diamonds in the crossings."""
    c = plain('#6f1f22')
    a, b = wrap((U + V) * 4) / 4, wrap((U - V) * 4) / 4
    grid = step(0.006 + AA, 0.006 - AA, np.minimum(np.abs(a), np.abs(b)))
    c = over(c, rgb('#b58a3a'), grid * 0.9)
    cross = step(0.03 + AA, 0.03 - AA, np.abs(a) + np.abs(b))
    c = over(c, rgb('#c9a24a'), cross)
    inner = step(0.014 + AA, 0.014 - AA, np.abs(a) + np.abs(b))
    c = over(c, rgb('#4a1216'), inner)
    # a small cross in the middle of each diamond
    a2, b2 = wrap((U + V) * 4 + 0.5) / 4, wrap((U - V) * 4 + 0.5) / 4
    star = step(0.02 + AA, 0.02 - AA, np.maximum(np.abs(a2), np.abs(b2))) * step(0.005 + AA, 0.005 - AA, np.minimum(np.abs(a2), np.abs(b2)))
    c = over(c, rgb('#b58a3a'), star)
    drape('drape_4', c, threads=190, relief=0.08, seed=404)


def drape_dots():
    """Beige with brown dots."""
    c = plain('#c9b48e')
    for k in range(8):
        for j in range(8):
            cu, cv = (k + 0.5 * (j % 2) + 0.25) / 8, (j + 0.5) / 8
            c = over(c, rgb('#6e4a2b'), disc(cu, cv, 0.018))
            c = over(c, rgb('#e6d7b6'), disc(cu + 0.004, cv + 0.004, 0.006) * 0.6)
    drape('drape_5', c, threads=150, relief=0.14, seed=505)


def drape_stripes():
    """Brown with stripes: a broad gold stripe, thin cream and dark lines. A stripe is not at the same place in
    each fold, so the folds do not hide it."""
    c = plain('#6a4426')
    x = (U * 3) % 1.0
    c = over(c, rgb('#b98b3a'), step(0.10, 0.11, x) * step(0.40, 0.39, x))
    c = over(c, rgb('#e2cf9f'), step(0.46, 0.465, x) * step(0.50, 0.495, x))
    c = over(c, rgb('#e2cf9f'), step(0.02, 0.025, x) * step(0.055, 0.05, x))
    c = over(c, rgb('#3b2414'), step(0.70, 0.705, x) * step(0.76, 0.755, x))
    c = over(c, rgb('#8a5a2c'), step(0.84, 0.845, x) * step(0.88, 0.875, x))
    # a woven herringbone in the gold stripe
    herring = 0.5 + 0.5 * np.sin(TAU * (V * 60 + np.abs(((U * 3) % 1.0) - 0.25) * 90))
    c = c * (1 - 0.1 * (herring * step(0.10, 0.11, x) * step(0.40, 0.39, x)))[..., None]
    drape('drape_6', c, threads=170, relief=0.1, seed=606)


def drape_leaves():
    """Brown jacquard with leaves in dull gold: branches that go up."""
    c = plain('#59391f')
    fig = np.zeros_like(U)
    for cu, phase in ((0.25, 0.0), (0.75, 0.5)):
        stem = cu + 0.04 * np.sin(TAU * (V + phase) * 2)
        fig = np.maximum(fig, step(0.006 + AA, 0.006 - AA, np.abs(wrap(U - stem))))
        for k in range(6):
            v = (k + 0.5) / 6
            u = cu + 0.04 * math.sin(TAU * (v + phase) * 2)
            side = 1 if k % 2 else -1
            body, mid = leaf(u, v, 0.15, 0.04, math.pi / 2 - side * 0.9)
            fig = np.maximum(fig, body - 0.8 * mid)
    c = over(c, rgb('#a88442'), fig * (0.8 + 0.2 * np.sin(TAU * U * 90)))
    drape('drape_7', c, threads=200, relief=0.07, seed=707)


# ----------------------------------------------------------------------------- kitchen: short white cotton curtains

def kitchen(name, pattern, seed):
    """`pattern(c)` draws the print on the white cloth. The top 2.5% is the hem with the string, the bottom 10% is the
    lace edge with scallops and holes. The lowest rows are empty: the texture repeats along v in the game, and the
    hem must not show below the lace."""
    count = FOLDS['kitchen']
    c = pattern(plain('#f3f0e8'))
    low = 0.012
    lace_top = low + 0.085
    scallops = count * 2
    arc = np.abs(np.sin(math.pi * U * scallops))             # 0 between two scallops, 1 in the middle of one
    edge = low + 0.05 * (1 - arc ** 0.6)                     # the lower outline of the cloth
    alpha = step(edge - AA, edge + AA, V)
    lace = V < lace_top
    c = np.where(lace[..., None], rgb('#f6f4ee')[None, None], c)
    # the holes of the lace: a fan of holes in each scallop, a row of holes above, a seam line
    hole = np.zeros_like(U)
    for k in range(scallops):
        cu = (k + 0.5) / scallops
        hole = np.maximum(hole, disc(cu, low + 0.03, 0.0085))
        for s in (-1, 1):
            hole = np.maximum(hole, disc(cu + s * 0.017, low + 0.042, 0.006))
            hole = np.maximum(hole, disc(cu + s * 0.031, low + 0.066, 0.0045))
        hole = np.maximum(hole, disc(cu, low + 0.066, 0.0045))
    alpha = alpha * (1 - hole)
    seam = step(0.004, 0.002, np.abs(V - lace_top))
    c = c * (1 - 0.12 * seam)[..., None]
    hem = step(0.972, 0.976, V)
    c = c * (1 - 0.07 * hem * (0.6 + 0.4 * np.sin(TAU * U * 90)))[..., None]
    c = c * (folds(count, 0.2, seed) * weave(220, 0.05, seed + 3, slub=0.3, cross=0))[..., None]
    save(name, c, alpha * 0.97)


def kitchen_check():
    """Small blue check (gingham)."""
    def pattern(c):
        n = 24
        a, b = ((U * n) % 1.0) < 0.5, ((V * n) % 1.0) < 0.5
        c = over(c, rgb('#5f86b8'), (a & b).astype(np.float32) * 0.95)
        return over(c, rgb('#a9c0dc'), (a ^ b).astype(np.float32) * 0.9)
    kitchen('kitchen_1', pattern, 11)


def kitchen_dots():
    """Red dots."""
    def pattern(c):
        for k in range(12):
            for j in range(12):
                c = over(c, rgb('#b8322c'), disc((k + 0.5 * (j % 2) + 0.25) / 12, (j + 0.5) / 12 + 0.02, 0.0125))
        return c
    kitchen('kitchen_2', pattern, 22)


def kitchen_flowers():
    """Small flowers: cornflower blue and yellow, with green leaves."""
    def pattern(c):
        r = np.random.default_rng(9)
        for k in range(8):
            for j in range(8):
                cu, cv = (k + 0.5 * (j % 2) + 0.25) / 8, (j + 0.5) / 8 + 0.02
                turn = r.random() * TAU
                for a in (turn + 2.4, turn + 4.2):
                    c = over(c, rgb('#5d8a45'), leaf(cu, cv, 0.03, 0.008, a)[0])
                petal = '#4f6fb5' if (k + j) % 2 else '#d8a62a'
                c = over(c, rgb(petal), flower(cu, cv, 0.019, 5, turn, waist=0.4))
                c = over(c, rgb('#f2e6b0' if (k + j) % 2 else '#8a4a1c'), disc(cu, cv, 0.005))
        return c
    kitchen('kitchen_3', pattern, 33)


def sheet(path):
    """All fabrics in one image; the fabrics with holes over a window: sky above, the dark room below."""
    cols = 5
    rows = math.ceil(len(SHEET) / cols)
    out = np.zeros((rows * SIZE, cols * SIZE, 4), np.float32)
    back = np.where((V > 0.5)[..., None], rgb('#8fa9c4')[None, None], rgb('#2a2622')[None, None])
    for i, (name, px) in enumerate(SHEET):
        r, c = rows - 1 - i // cols, i % cols
        a = px[..., 3:4]
        out[r * SIZE:(r + 1) * SIZE, c * SIZE:(c + 1) * SIZE, :3] = px[..., :3] * a + back * (1 - a)
    out[..., 3] = 1
    img = bpy.data.images.new('_sheet', cols * SIZE, rows * SIZE)
    img.pixels.foreach_set(out.ravel())
    img.filepath_raw = path
    img.file_format = 'JPEG'
    img.save(quality=85)
    bpy.data.images.remove(img)


def main():
    os.makedirs(OUT, exist_ok=True)
    for draw in (tulle_flowers, tulle_leaves, tulle_ornament,
                 drape_mustard, drape_damask, drape_olive, drape_red, drape_dots, drape_stripes, drape_leaves,
                 kitchen_check, kitchen_dots, kitchen_flowers):
        draw()
    if '--' in sys.argv and len(sys.argv) > sys.argv.index('--') + 1:
        sheet(sys.argv[sys.argv.index('--') + 1])
    total = 0
    for f in sorted(os.listdir(OUT)):
        size = os.path.getsize(os.path.join(OUT, f))
        total += size
        print(f'{f:16s} {size // 1024:5d} KiB')
    print(f'curtain textures: {total / 1048576:.2f} MiB')


if __name__ == '__main__':
    main()

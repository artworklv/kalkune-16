"""The wall of field stones of the ruin (Augustplatz), drawn: 512 px for 2.8 m."""
import numpy as np


def boulder():
    """Field stones in mortar: round cells of a warped Voronoi pattern, tileable."""
    n = 1024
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
    c = np.clip(c, 0, 1)
    return (c[::2, ::2] + c[1::2, ::2] + c[::2, 1::2] + c[1::2, 1::2]) / 4

"""Two Soviet carpets as pixel art (own drawings, after the kind of the owner's photos): `red()` lies on the floor of
the living rooms, `burgundy()` hangs on the wall of the bedrooms. 128 x 64 pixels for 2.0 x 1.4 m, 7 colours, mirrored
about both axes; build_furniture.py scales the pixels up (nearest), so that they stay sharp near the eye."""
import numpy as np

W, H, HW, HH = 128, 64, 1.0, 0.7
h2 = lambda s: np.array([int(s[i:i + 2], 16) / 255 for i in (1, 3, 5)])


class Canvas:
    def __init__(self, field):
        x = (np.arange(W // 2) + .5) / (W // 2) * HW
        y = (np.arange(H // 2) + .5) / (H // 2) * HH
        self.x, self.y = np.meshgrid(x, y)                # the quarter x > 0, y > 0; the rest is its mirror
        self.p = np.empty((H // 2, W // 2, 3))
        self.p[:] = h2(field)

    def put(self, mask, c):
        self.p[mask] = h2(c)

    def scallop(self, a, b, n, k, c, cx=0.0, cy=0.0, ph=0.0):
        """A filled oval with the half axes a, b and n lobes of the relative depth k."""
        x, y = (self.x - cx) / a, (self.y - cy) / b
        t = np.arctan2(y, x)
        self.put(np.hypot(x, y) < 1 - k * (1 - np.abs(np.cos(n * t / 2 + ph))), c)

    def flower(self, cx, cy, r, petal, heart, leaf=None):
        d, t = np.hypot(self.x - cx, self.y - cy), np.arctan2(self.y - cy, self.x - cx)
        if leaf:
            self.put((d < r * 1.55) & (np.abs(np.cos(2 * t)) > .80), leaf)
        self.put(d < r * (.72 + .28 * np.cos(5 * t)), petal)
        self.put(d < r * .36, heart)

    def frame(self, d0, d1, c, wave=0.0, pitch=.2):
        """A band from d0 to d1 m inside the edge; `wave` = the depth of the scallops of its inner edge."""
        ex, ey = HW - self.x, HH - self.y
        d = np.minimum(ex, ey)
        s = np.where(ex < ey, self.y, self.x)
        self.put((d >= d0) & (d < d1 + wave * np.abs(np.sin(np.pi * s / pitch))), c)

    def image(self):
        q = np.concatenate([self.p[:, ::-1], self.p], 1)
        return np.concatenate([q[::-1], q], 0)


def red():
    R, D, C, O, K, P, G = '#c3171c', '#8d0f16', '#f0dcae', '#e0761f', '#231417', '#e58a83', '#6f7a34'
    c = Canvas(R)
    for x, y in ((.60, .10), (.52, .28), (.18, .50), (.36, .43)):
        c.flower(x, y, .042, O, C, G)
    # the corner pieces
    for r, m in ((.50, K), (.47, C), (.41, O), (.375, D)):
        c.scallop(r * 1.12, r, 14, .16, m, HW - .16, HH - .14)
    c.flower(.70, .43, .075, C, O, G)
    # the border: dark, a cream band with scallops, flowers
    c.frame(0, .185, K, .035, .105); c.frame(0, .17, C, .035, .105); c.frame(0, .135, R); c.frame(0, .03, K); c.frame(.03, .045, O)
    for i in range(6):
        c.flower(.09 + .155 * i, HH - .088, .062, O if i % 2 else C, D if i % 2 else O)
    for i in range(4):
        c.flower(HW - .088, .08 + .155 * i, .062, C if i % 2 else O, O if i % 2 else D)
    # the medallion
    for a, m, n in ((.50, K, 12), (.475, C, 12), (.405, O, 12), (.375, D, 12), (.285, C, 8), (.25, R, 8)):
        c.scallop(a, a * .80, n, .17, m)
    for t in (0, 1, 2, 3):
        t = np.pi / 6 * t
        c.flower(.325 * np.cos(t), .26 * np.sin(t), .040, P, C)
    c.flower(0, 0, .15, C, O, K); c.scallop(.035, .035, 6, 0, K)
    return c.image()


def burgundy():
    B, D, C, O, K, G, P = '#6d1420', '#3f0b14', '#e6d2a4', '#c08a45', '#1c1214', '#5b6a49', '#b4544f'
    c = Canvas(B)
    for x, y in ((.50, .06), (.44, .24), (.30, .36), (.12, .40)):
        c.flower(x, y, .035, P, C, G)
    for r, m in ((.42, C), (.385, K), (.35, G), (.27, C), (.235, B)):
        c.scallop(r * 1.15, r, 12, .14, m, HW - .27, HH - .24)
    # the wide dark border with rosettes between two cream lines
    c.frame(0, .285, C, .02, .09); c.frame(0, .265, K); c.frame(.045, .062, O); c.frame(0, .018, B)
    for i in range(5):
        x = .10 + .185 * i
        c.flower(x, HH - .163, .072, C if i % 2 else P, O, G)
    for i in range(3):
        c.flower(HW - .163, .10 + .185 * i, .072, P if i % 2 else C, O, G)
    for i in range(10):
        c.put(np.hypot(c.x - .0075 - .1 * i, c.y - (HH - .085)) < .014, O)
    # the medallion
    for a, m, n in ((.43, K, 16), (.41, C, 16), (.34, B, 16), (.31, O, 8), (.285, C, 8), (.20, G, 8), (.17, B, 8)):
        c.scallop(a, a * .82, n, .15, m)
    for t in range(5):
        t = np.pi / 8 * t
        c.flower(.245 * np.cos(t), .20 * np.sin(t), .030, P, D)
    c.flower(0, 0, .11, C, O, K)
    return c.image()


if __name__ == '__main__':
    import sys
    from PIL import Image
    a = np.concatenate([red(), burgundy()], 0)
    Image.fromarray((a * 255).astype(np.uint8)).resize((1000, 1400), 0).save(sys.argv[1])

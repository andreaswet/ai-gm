"""What the pictures of a head tell beyond its landmarks: wrinkles and folds, and the colours of the skin.

An artist shows a wrinkle as a thin dark line and a fold as a light bank beside it. So the fine changes of light
and dark in the picture, without the broad light that falls over the whole face, are a good map of heights. The
colours are read with that broad light taken out as well, so that the game's own light can do its work.
"""

import numpy as np
from PIL import Image
from scipy import ndimage as nd
from scipy.interpolate import RBFInterpolator

from .paint import signed


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


class View:
    """One picture of the head. see: points of the fitted head -> places in the picture. marks: [(place where the head
    has a landmark, place where the picture has it)]. bare: outlines of what is not skin, such as the eyes."""

    def __init__(self, file, see, marks, bare=(), fine=2.4, broad=24.0, skin=(0.32, 0.10)):
        im = np.asarray(Image.open(file).convert("RGBA")).astype(np.float32)
        c, high = im[..., :3], im[..., :3].max(2)
        full = (high - c.min(2)) / np.maximum(high, 1)  # grey hair has little colour, skin has much
        warm = (c[..., 0] - c[..., 2]) / 255
        ok = (im[..., 3] > 250) & (nd.gaussian_filter(full, 2) > skin[0]) & (nd.gaussian_filter(warm, 2) > skin[1]) & (high > 70)
        ok &= c[..., 1] - c[..., 2] < 1.2 * (c[..., 0] - c[..., 1]) + 14  # gold is yellow, skin is red
        y, x = np.mgrid[: ok.shape[0], : ok.shape[1]]
        for line in bare:
            q = np.asarray(line, float)
            (x0, y0), (x1, y1) = q.min(0).astype(int) - 14, q.max(0).astype(int) + 14
            part = (slice(max(y0, 0), y1), slice(max(x0, 0), x1))
            ok[part] &= signed(q, x[part].ravel(), y[part].ravel()).reshape(x[part].shape) < -3
        ok = nd.binary_opening(ok, iterations=3)
        name, many = nd.label(ok)
        size = nd.sum(ok, name, np.arange(many + 1))
        ok = (size > 1500)[name] & ok
        ok = nd.binary_erosion(ok, iterations=3)
        light = np.log(np.maximum(c @ np.array([0.30, 0.59, 0.11], np.float32), 8))
        blur = lambda a, s: nd.gaussian_filter(a * ok, s) / np.maximum(nd.gaussian_filter(ok.astype(np.float32), s), 1e-3)
        base = blur(light, broad)
        self.sure = nd.gaussian_filter(np.where(ok, 1.0, 0.0), 5) ** 2
        self.fine = (blur(light, fine) - base) * self.sure
        self.colour = np.stack([blur(c[..., k], 4.0) for k in range(3)], 2) * np.exp(-0.75 * (base - np.median(base[ok])))[..., None]
        self.see = see
        a, b = np.array(marks, float).transpose(1, 0, 2)
        self.warp = RBFInterpolator(a, b - a, smoothing=2.0, kernel="linear")

    def _at(self, q):
        at = self.see(q)
        at = at + self.warp(at) * np.exp(-((np.maximum(np.abs(at - self.warp.y.mean(0)) / (np.ptp(self.warp.y, axis=0) * 0.6) - 1, 0) * 2) ** 2)).min(1, keepdims=True)
        return at[:, ::-1].T

    def read(self, q):
        """(height from -1 to 1 or so, how sure) at points of the fitted head."""
        at = self._at(q)
        return nd.map_coordinates(self.fine, at, order=1), nd.map_coordinates(self.sure, at, order=1)

    def tone(self, q):
        at = self._at(q)
        return np.stack([nd.map_coordinates(self.colour[..., k], at, order=1, mode="nearest") for k in range(3)], 1), nd.map_coordinates(self.sure, at, order=1)


class Likeness:
    """The front and the side of the head together. The side counts for both sides of the face."""

    def __init__(self, front, side):
        self.front, self.side = front, side
        self.plain = np.median(front.colour[front.sure > 0.9], axis=0)  # for skin that no picture shows

    def _both(self, q, n, ask, seen):
        a = seen * smoothstep(0.25, 0.70, -n[:, 1])
        right = np.where(q[:, :1] > 0, -1.0, 1.0) * [[1, 0, 0]] + [[0, 1, 1]]  # mirrored onto the side that was drawn
        b = smoothstep(0.35, 0.85, np.abs(n[:, 0]))
        (x, u), (y, v) = getattr(self.front, ask)(q), getattr(self.side, ask)(q * right)
        a, b = a * u, b * v
        return x, y, a, b

    def height(self, q, n, seen=1.0):
        x, y, a, b = self._both(q, n, "read", seen)
        return (x * a + y * b) / np.maximum(a + b, 1.0)

    def colour(self, q, n, other):
        """Colours of the skin as painted, and the given ones where no picture shows any."""
        x, y, a, b = self._both(q, n, "tone", 1.0)
        k = np.clip(a + b, 0, 1)[:, None]
        return (x * a[:, None] + y * b[:, None]) / np.maximum(a + b, 1e-6)[:, None] * k + other * (1 - k)


class Hairs:
    """Which way the hairs run in a picture, and lines drawn along them: every lock follows the artist's own.

    The direction comes from the picture itself: across a hair the light changes, along it hardly at all."""

    def __init__(self, file, fine=1.2, broad=7.0):
        c = np.asarray(Image.open(file).convert("RGBA")).astype(np.float32)
        light = c[..., :3] @ np.array([0.30, 0.59, 0.11], np.float32)
        gy, gx = nd.gaussian_filter(light, fine, order=(1, 0)), nd.gaussian_filter(light, fine, order=(0, 1))
        a, b, d = (nd.gaussian_filter(q, broad) for q in (gx * gx, gy * gy, gx * gy))
        turn = 0.5 * np.arctan2(2 * d, a - b) + np.pi / 2
        self.way = np.stack([np.cos(turn), np.sin(turn)], 2)
        self.clear = np.sqrt((a - b) ** 2 + 4 * d * d) / np.maximum(a + b, 1e-3)  # 1 where all hairs run one way, 0 where they cross
        high = c[..., :3].max(2)
        self.hair = (c[..., 3] > 200) & (nd.gaussian_filter((high - c[..., :3].min(2)) / np.maximum(high, 1), 2) < 0.36)
        self.light = nd.gaussian_filter(light, 2.0) / 255

    def inside(self, region, q):
        x, y = q.T
        i, j = np.clip(y, 0, self.hair.shape[0] - 1).astype(int), np.clip(x, 0, self.hair.shape[1] - 1).astype(int)
        return signed(region, x, y) > 0, self.hair[i, j]

    def at(self, q):
        """At places in the picture: which way hairs run there, how clearly it shows hair, 0 to 1, and how light it is."""
        i = np.clip(np.asarray(q)[:, ::-1].round().astype(int), 0, np.array(self.way.shape[:2]) - 1)
        i = i[:, 0], i[:, 1]
        return self.way[i], self.hair[i] * np.clip(self.clear[i] / 0.5, 0, 1) ** 2, self.light[i]

    def seeds(self, region, gap, rng, bare=False):
        """Roots spread evenly over a region, where the picture shows hair."""
        r = np.array(region, float)
        lo, hi = r.min(0), r.max(0)
        x, y = np.meshgrid(np.arange(lo[0], hi[0], gap), np.arange(lo[1], hi[1], gap))
        q = np.c_[x.ravel(), y.ravel()] + rng.uniform(-0.45, 0.45, (x.size, 2)) * gap
        a, b = self.inside(region, q)
        return q[a & (b | bare)]

    def lines(self, roots, long, towards, n=9, step=2.0, within=None):
        """From each root along the hairs: (lines x n x 2). long: length of each in picture points. towards: which way is
        out from the root, one direction per root; the line never turns back. within: an outline it stops at."""
        long, way = np.broadcast_to(long, len(roots)), unit2(np.broadcast_to(towards, (len(roots), 2)).astype(float))
        many = int(np.ceil(long.max() / step))
        q, out = roots.astype(float).copy(), [roots.astype(float).copy()]
        for _ in range(many):
            i = np.clip(q[:, ::-1].round().astype(int), 0, np.array(self.way.shape[:2]) - 1)
            w = self.way[i[:, 0], i[:, 1]]
            w = w * np.sign((w * way).sum(1) + 1e-9)[:, None]
            way = unit2(way * 0.6 + w * 0.4)
            q = q + way * step
            out.append(q.copy())
        out = np.stack(out, 1)
        if within is not None:
            off = signed(within, *out.reshape(-1, 2).T).reshape(out.shape[:2]) < -6
            long = np.minimum(long, np.where(off.any(1), off.argmax(1), out.shape[1]) * step)
        at = np.linspace(0, 1, n)[None] * long[:, None] / step
        i = np.minimum(at.astype(int), out.shape[1] - 2)
        k, r = (at - i)[..., None], np.arange(len(roots))[:, None]
        return out[r, i] * (1 - k) + out[r, i + 1] * k

    def tone(self, lines):
        """How light the artist painted the hair along each line."""
        return nd.map_coordinates(self.light, lines[:, 1:-1, ::-1].reshape(-1, 2).T, order=1, mode="nearest").reshape(len(lines), -1).mean(1)


def unit2(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


def onto(view, lines, field, off):
    """Lay lines of a picture on a surface, all at once: (lines x n x 3). off: metres above it, one per point.

    Beyond the outline a point hangs free at the depth where its line of sight passes closest."""
    a, q = view.pose, np.asarray(lines, float).reshape(-1, 2)
    r = np.arange(len(q))

    def along(d):  # the field at these depths of every line of sight, and where it is first inside
        k = (1 + d / a[6]) / (a[3] * 1000)
        ray = np.stack([(q[:, :1] - a[4]) * k, d, -(q[:, 1:] - a[5]) * k], 2) @ view.turned + view.centre
        f = field(ray.reshape(-1, 3)).reshape(d.shape) - np.broadcast_to(off, np.shape(lines)[:2]).reshape(-1, 1)
        hit = f < 0
        return f, hit, np.where(hit.any(1), hit.argmax(1), f.argmin(1))

    d = np.broadcast_to(np.linspace(-0.26, 0.12, 50), (len(q), 50))
    i = along(d)[2]
    d = d[r, np.maximum(i - 1, 0)][:, None] + (d[0, 1] - d[0, 0]) * np.linspace(0, 2, 9)  # closer, around that place
    f, hit, i = along(d)
    j = np.maximum(i - 1, 0)
    t = np.where(hit.any(1) & (i > 0), f[r, j] / np.where(f[r, j] - f[r, i] == 0, 1, f[r, j] - f[r, i]), 1.0)
    deep = (d[r, j] * (1 - t) + d[r, i] * t).reshape(np.shape(lines)[:2])
    for c in range(1, deep.shape[1]):  # where the outline ends the line of sight falls through: the hair goes on as it went
        was = deep[:, c - 1] - deep[:, c - 2] if c > 1 else 0 * deep[:, 0]
        long = np.linalg.norm(np.diff(np.asarray(lines, float)[:, c - 1 : c + 1], axis=1)[:, 0], axis=1) / (a[3] * 1000)
        deep[:, c] = np.where(np.abs(deep[:, c] - deep[:, c - 1]) > 0.004 + 1.6 * long, deep[:, c - 1] + np.clip(was, -long, long), deep[:, c])
    deep = deep.reshape(-1, 1)
    k = (1 + deep / a[6]) / (a[3] * 1000)
    return (np.c_[(q[:, :1] - a[4]) * k, deep, -(q[:, 1:] - a[5]) * k] @ view.turned + view.centre).reshape(*np.shape(lines)[:2], 3)

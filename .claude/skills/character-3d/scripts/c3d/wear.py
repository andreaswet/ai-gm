"""What a surface is made of up close, and what years of use did to it: weave, seams, cracked leather, old brass, skin.

These go over the brushwork as the `grain` of a part: (points, normals, colours, guide) -> (colours, fine height in metres,
roughness). From the game's camera they melt into the colour under them. Close up they tell wool from linen and leather from
brass, which brush strokes alone cannot. All of it is drawn with a hand's irregularity and none of it is light or shadow.
A chart gives flat coordinates in metres, across and along, for any place on a part.
"""

import numpy as np
from scipy.spatial import cKDTree

from .paint import _noise
from .pictures import rgb
from .strokes import unit

STEP = 400_000  # points worked on at once


def _some(i, seed=0.0):
    """0 to 1, another value for every whole number."""
    return np.modf(np.abs(np.sin(i * 12.9898 + seed * 78.233) * 43758.5453))[0]


def patches(u, v, seed=0.0):
    """Soft irregular patches, 0 to 1, one about every whole number. Stretch u or v for streaks."""
    i, j = np.floor(u), np.floor(v)
    a, b = u - i, v - j
    a, b = a * a * (3 - 2 * a), b * b * (3 - 2 * b)
    at = lambda x, y: _some(x + y * 57.31, seed)
    return (at(i, j) * (1 - a) + at(i + 1, j) * a) * (1 - b) + (at(i, j + 1) * (1 - a) + at(i + 1, j + 1) * a) * b


def cloudy(p, seed=0.0):
    """Soft noise in space without a pattern, -1 to 1, one lump about every whole number."""
    i = np.floor(p)
    t = p - i
    t = t * t * (3 - 2 * t)
    out = 0
    for a in (0, 1):
        for b in (0, 1):
            for c in (0, 1):
                w = np.prod(np.where([a, b, c], t, 1 - t), 1)
                out = out + w * _some((i[:, 0] + a) + (i[:, 1] + b) * 57.31 + (i[:, 2] + c) * 113.97, seed)
    return out * 2 - 1


def ramped(x, low, high):
    x = np.clip((x - low) / (high - low), 0, 1)
    return x * x * (3 - 2 * x)


def round_trunk(q, middle=(0.0, -0.03), radius=0.19):
    """Across: round the body. Along: height."""
    return np.arctan2(q[:, 0] - middle[0], -(q[:, 1] - middle[1])) * radius, q[:, 2]


class Along:
    """A chart for braids and bands: across is the distance from a line, along is the way along it."""

    def __init__(self, *lines):
        at, how, start = [], [], 0.0
        for line in lines:
            line = np.asarray(line, float)
            s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
            many = max(int(s[-1] / 0.001), 2)
            t = np.linspace(0, s[-1], many)
            at.append(np.stack([np.interp(t, s, line[:, k]) for k in range(3)], 1))
            how.append(t + start)
            start += s[-1] + 1.0
        self.at, self.how = np.concatenate(at), np.concatenate(how)
        self.tree = cKDTree(self.at)

    def __call__(self, q):
        d, i = self.tree.query(q, workers=-1)
        return d, self.how[i]

    def field(self, q, n):
        """The same for a Seam."""
        return self(q)


def limb(line, radius, front=(0.0, -1.0, 0.0)):
    """A chart for a sleeve or a leg: round it and along it, by the bones it covers. line: joints from top to bottom."""
    line = np.asarray(line, float)
    way = unit(np.diff(line, axis=0))
    size = np.linalg.norm(np.diff(line, axis=0), axis=1)
    start = np.r_[0, np.cumsum(size)]
    x = unit(np.asarray(front) - way * (way @ np.asarray(front))[:, None])
    y = np.cross(way, x)

    def chart(q):
        own = np.zeros(len(q), int)
        for k in range(1, len(way)):  # the plane that halves a joint decides
            own[(q - line[k]) @ unit(way[k - 1] + way[k]) > 0] = k
        e = q - line[own]
        return np.arctan2((e * y[own]).sum(1), (e * x[own]).sum(1)) * radius, start[own] + (e * way[own]).sum(1)

    return chart


def either(where, one, other):
    """One chart where this holds, another elsewhere."""

    def chart(q):
        m = where(q)
        return tuple(np.where(m, a, b) for a, b in zip(one(q), other(q)))

    return chart


def traced(line, behind=True, both=True):
    """The way of a seam drawn as places (x, height) on the front or the back: (points, normals) -> how far from it, how far along, where it is."""
    lines = [np.array(line, float)]
    if both:
        lines.append(lines[0] * [-1, 1])

    def field(q, n):
        out, along = np.full(len(q), 9.0), np.zeros(len(q))
        there = np.flatnonzero((n[:, 1] if behind else -n[:, 1]) > 0.2)
        p, slant = q[there][:, [0, 2]], np.maximum(np.abs(n[there, 1]), 0.35)
        near, how = out[there], along[there]
        for k in lines:
            a, b = k[:-1], np.diff(k, axis=0)
            size = np.linalg.norm(b, axis=1)
            start = np.r_[0, np.cumsum(size)][:-1]
            for i in range(len(a)):
                e = p - a[i]
                t = np.clip((e @ b[i]) / size[i] ** 2, 0, 1)
                off = e - t[:, None] * b[i]
                far = np.hypot(off[:, 0] / slant, off[:, 1]) * np.where((b[i][0] * off[:, 1] - b[i][1] * off[:, 0]) * (k[-1][0] + 1e-9) < 0, -1, 1)
                on = np.abs(far) < np.abs(near)
                near, how = np.where(on, far, near), np.where(on, start[i] + t * size[i], how)
        out[there], along[there] = near, how
        return out, along

    return field


class Seam:
    """A seam with its stitches. field: see traced(), or any (points, normals) -> how far from it, how far along.

    rows: how far the rows of stitches lie from it, in metres. wide: half the width of the dark line, 0 for stitches alone."""

    def __init__(self, field, rows=(0.0045,), wide=0.0011, dash=0.0066):
        self.field, self.rows, self.wide, self.dash = field, rows, wide, dash

    def __call__(self, q, n):
        near, along = self.field(q, n)
        cut = np.exp(-((near / self.wide) ** 2)) if self.wide else np.zeros(len(q))
        thread = np.zeros(len(q))
        beat = np.modf(np.abs(along) / self.dash)[0]
        for row in self.rows:
            thread = np.maximum(thread, np.exp(-(((near - row) / 0.0008) ** 2)) * ramped(np.abs(beat - 0.5), 0.42, 0.30))
        return cut, thread


class Scratches:
    """Lines that wander over a surface: cracks, scuffs, wrinkles. Made once for all the points of a part.

    many: how many per square metre. long: shortest and longest, wide: likewise half their width, in metres. bend: how much
    they curve on their way, sharp: and how much they turn at a corner. fork: share of them that start on another one. way: a direction they keep to, or None.
    where: (points) -> 0 to 1, how likely one starts there."""

    def __init__(self, q, n, rng, many, long, wide, bend=0.12, fork=0.4, way=None, where=None, step=0.0007, sharp=1.0):
        some = rng.permutation(len(q))[: max(min(len(q) // 4, 1_000_000), 1)]
        p, m = q[some], n[some]
        tree = cKDTree(p)
        near = tree.query(p[:2000], k=2, workers=-1)[0][:, 1]
        area = len(p) * (2 * near.mean()) ** 2  # points spread by chance lie half a grid step from the next one
        count = max(int(area * many), 1)
        at = rng.integers(0, len(p), count * 3)
        if where is not None:
            at = at[rng.random(len(at)) < where(p[at])]
        at = at[:count]
        self.tree = None
        if not len(at):
            return
        x, up = p[at].copy(), m[at]
        go = np.cross(up, rng.normal(size=(len(at), 3))) if way is None else np.broadcast_to(np.asarray(way, float), x.shape) + 0.35 * rng.normal(size=x.shape)
        length = np.exp(rng.uniform(*np.log(long), len(at)))
        thick = np.exp(rng.uniform(*np.log(wide), len(at)))
        steps = int(max(long) / step) + 1
        path, turn = np.empty((steps, len(at), 3)), rng.normal(0, 1, len(at))
        child = rng.random(len(at)) < fork
        parent = np.concatenate([[0], (rng.random(len(at) - 1) * np.arange(1, len(at))).astype(int)]) if len(at) > 1 else np.zeros(1, int)
        for i in range(steps):
            path[i] = x
            d, j = tree.query(x, workers=-1)
            up = m[j]
            x = x - up * ((x - p[j]) * up).sum(1)[:, None]
            go = unit(go - up * (go * up).sum(1)[:, None])
            turn = 0.93 * turn + 0.37 * rng.normal(0, 1, len(at))
            kink = (rng.random(len(at)) < 0.06) * rng.normal(0, 0.7, len(at))  # a crack also turns sharply now and then
            angle = bend * turn * step / 0.004 + kink * sharp
            go = go * np.cos(angle)[:, None] + np.cross(up, go) * np.sin(angle)[:, None]
            x = x + go * step
        for k in np.flatnonzero(child):  # carry a branch over to a place on an earlier line close by
            line = path[: max(int(length[parent[k]] / step), 1), parent[k]]
            path[:, k] += line[rng.integers(0, len(line))] - path[0, k]
        t = np.arange(steps)[:, None] * step / length
        on = t < 1
        self.at, self.wide = path[on], (thick * (0.35 + 0.65 * np.sin(np.pi * np.clip(t, 0, 1)) ** 0.6))[on]
        self.how = np.broadcast_to(rng.uniform(0.45, 1.0, len(at)), t.shape)[on]
        self.tree = cKDTree(self.at)

    def __call__(self, q):
        """0 to 1, how much of a line lies at these places."""
        if self.tree is None:
            return np.zeros(len(q))
        d, i = self.tree.query(q, workers=-1)
        return self.how[i] * np.exp(-((d / self.wide[i]) ** 2))


class Woven:
    """Cloth. size: width of a thread in metres. show: how much the threads stand out in colour. deep: and in height.

    slub: how uneven the threads are. faded: the colour of worn places, worn: how much of it shows, on ridges, in rubbed
    streaks and on single threads. seams: Seams on it, thread: the colour of their stitches. warp: how much the threads
    along it stand out over those across. cross: how much crumpled lines show, as in thin crinkled cloth."""

    def __init__(self, chart, size=0.0019, show=0.20, deep=0.00012, slub=0.5, faded="#7a705a", worn=0.3, rough=0.92, seams=(), thread="#8a7a56", warp=0.6, streaks=90, seed=1):
        self.chart, self.size, self.show, self.deep, self.slub, self.warp, self.seed = chart, size, show, deep, slub, warp, seed
        self.faded, self.worn, self.rough, self.streaks = np.array(rgb(faded), float), worn, rough, streaks
        self.seams, self.thread = seams, np.array(rgb(thread), float)

    def __call__(self, q, n, c, guide):
        rub = Scratches(q, n, np.random.default_rng(self.seed), self.streaks, (0.02, 0.09), (0.0015, 0.007), fork=0.0, step=0.002, sharp=0.0)
        parts = [self._some(q[i : i + STEP], n[i : i + STEP], c[i : i + STEP], guide, rub) for i in range(0, len(q), STEP)]
        return tuple(np.concatenate(k) for k in zip(*parts))

    def _some(self, q, n, c, guide, rub):
        u, v = self.chart(q)
        s, a = self.size, self.seed
        # no thread runs quite straight or is equally thick everywhere
        x = u / s + self.slub * (1.6 * patches(u / s / 9, v / s / 26, a) + 1.2 * patches(u / s / 21, v / s / 47, a + 1))
        y = v / s + self.slub * (1.6 * patches(u / s / 26, v / s / 9, a + 2) + 1.2 * patches(u / s / 47, v / s / 21, a + 3))
        i, j = np.floor(x), np.floor(y)
        # a painter's weave: dashes along both threads that come and go, never a full grid
        ends, runs = patches(i, y / 3.1, a + 4), patches(j, x / 3.1, a + 5)
        h = self.warp * np.sin(np.pi * (x - i)) * ends**1.5 + (1 - self.warp) * np.sin(np.pi * (y - j)) * runs**1.5
        h = h / 0.27  # about 1 on average
        clear = 0.35 + 0.65 * patches(u / 0.021, v / 0.027, a + 6)  # in places the brush went over it
        long = 0.5 * (patches(i, v / s / 40, a + 7) + patches(j, u / s / 40, a + 8)) - 0.5
        c = c * (1 + clear * self.show * (0.75 * (h - 1) + 0.9 * long))[:, None]
        bulge, open_, *_ = guide(q)
        top = np.clip(h * 0.8, 0, 1)  # what rubs a cloth only reaches its raised threads
        zone = patches(u / 0.045, v / 0.07, a + 9)
        fleck = ramped(np.maximum(ends, 0.93 * runs), 0.74, 0.97) * ramped(zone, 0.45, 0.85)
        worn = 1.2 * ramped(bulge, 0.006, 0.05) * (0.3 + 0.7 * zone) + 1.1 * rub(q) * (0.4 + 0.6 * ends) + 0.7 * fleck
        c = c + (self.faded - c) * np.clip(self.worn * worn * (0.25 + 0.75 * top), 0, 0.75)[:, None]
        high = self.deep * h * clear
        for seam in self.seams:
            cut, thread = seam(q, n)
            c = c * (1 - 0.55 * cut)[:, None]
            c = c + (self.thread - c) * (0.75 * thread)[:, None]
            high = high - 0.0011 * cut + 0.0004 * thread
        return c, high, np.full(len(q), self.rough)


class Leather:
    """Old leather. crack: the colour under the dye. much: how cracked, worn: how rubbed its ridges are. size: 1 for large pieces."""

    def __init__(self, crack="#9a5f3a", scuff="#7d4c33", dark="#24140f", much=1.0, worn=0.6, size=1.0, rough=0.60, seed=1):
        self.much, self.worn, self.size, self.rough, self.seed = much, worn, size, rough, seed
        self.crack, self.scuff, self.dark = (np.array(rgb(k), float) for k in (crack, scuff, dark))

    def __call__(self, q, n, c, guide):
        rng, s = np.random.default_rng(self.seed), self.size
        zone = lambda p: 0.12 + 0.88 * ramped(_noise(p / (0.031 * s) + self.seed)[:, 0] + 0.5 * _noise(p / (0.013 * s))[:, 1], -0.1, 0.75)
        lines = [
            Scratches(q, n, rng, 5200 * self.much / s**2, (0.008 * s, 0.040 * s), (0.00026, 0.00065), fork=0.6, where=zone),
            Scratches(q, n, rng, 22000 * self.much / s**2, (0.002 * s, 0.009 * s), (0.00020, 0.00048), fork=0.6, where=zone, step=0.0005),
        ]
        rub = Scratches(q, n, rng, 420 * self.worn / s**2, (0.010, 0.045), (0.0012, 0.0050), fork=0.0, step=0.0015, sharp=0.0)
        parts = [self._some(q[i : i + STEP], c[i : i + STEP], guide, lines, rub, zone) for i in range(0, len(q), STEP)]
        return tuple(np.concatenate(k) for k in zip(*parts))

    def _some(self, q, c, guide, lines, rub, zone):
        bulge, open_, *_ = guide(q)
        fine, close = np.stack([cloudy(q / 0.0021, k) for k in (1, 2, 3)], 1), cloudy(q / 0.0009, 4)
        bent = q + 0.010 * _noise(q / 0.019 + 5) + 0.0035 * _noise(q / 0.0061)  # so that no pattern shows
        cloud = _noise(bent / 0.016 + 3)[:, 0] + 0.5 * _noise(bent / 0.0057)[:, 1] + 0.3 * fine[:, 0]
        c = c + (self.dark - c) * (0.42 * ramped(cloud, -0.2, 0.9))[:, None]  # grease and dirt
        raw = zone(q) * ramped(0.6 * fine[:, 1] + 0.5 * close - 0.5 * cloud, 0.15, 0.8)
        raw = 0.45 * raw + 0.9 * rub(q) * ramped(fine[:, 2] + 0.7 * close, -0.35, 0.5) + 0.9 * ramped(bulge, 0.010, 0.06) * ramped(cloud, 0.9, -0.6)
        c = c + (self.scuff - c) * np.clip(self.worn * raw, 0, 0.7)[:, None]
        long, short = (k(q) for k in lines)
        cut = np.maximum(long, 0.75 * short)
        c = c + (self.crack - c) * (0.80 * cut)[:, None]
        return c, -0.00016 * cut + 0.00004 * close + 0.00005 * fine[:, 0], np.clip(self.rough - 0.14 * ramped(bulge, 0.0, 0.05) + 0.18 * cut + 0.10 * raw + 0.05 * cloud, 0.25, 1)


class Brass:
    """Brass that nobody polishes: dark in its corners, spotted, bright where hands and cloth rub it."""

    def __init__(self, dark="#4e3315", bright="#e8bd68", old=0.6, rough=0.36):
        self.dark, self.bright, self.old, self.rough = np.array(rgb(dark), float), np.array(rgb(bright), float), old, rough

    def __call__(self, q, n, c, guide):
        bulge, open_, *_ = guide(q)
        spot = ramped(cloudy(q / 0.0016) * 0.6 + cloudy(q / 0.0045, 1) * 0.7, 0.20, 0.70)
        dirt = np.clip(self.old * (ramped(-bulge, 0.004, 0.05) + ramped(0.85 - open_, 0, 0.5) + 0.45 * spot), 0, 0.85)
        c = c + (self.dark - c) * dirt[:, None]
        c = c + (self.bright - c) * (0.45 * ramped(bulge, 0.01, 0.06) * (1 - spot))[:, None]
        return c, -0.00008 * spot, np.clip(self.rough + 0.35 * dirt, 0, 1)


class Braid:
    """Gold braid: two rows of slanted threads that meet in the middle, worn thin in places. chart: see Along."""

    def __init__(self, chart, middle=0.0095, step=0.0042, bare="#7c4c22", worn=0.5, rough=0.62):
        self.chart, self.middle, self.step, self.bare, self.worn, self.rough = chart, middle, step, np.array(rgb(bare), float), worn, rough

    def __call__(self, q, n, c, guide):
        x, s = self.chart(q)
        k = (s + 0.9 * np.abs(x - self.middle)) / self.step + 0.35 * patches(s / 0.02, x / 0.02)
        h = np.abs(np.sin(np.pi * k)) ** 0.7
        tone = patches(np.floor(k), x / 0.02, 3) * 2 - 1
        gone = self.worn * ramped(patches(s / 0.016, x / 0.006, 5) * 0.6 + patches(s / 0.004, x / 0.0025, 6) * 0.5, 0.58, 0.85)
        c = c * (0.80 + 0.28 * h + 0.07 * tone)[:, None]
        c = c + (self.bare - c) * np.clip(gone + 0.35 * (1 - h) ** 2, 0, 0.8)[:, None]
        return c, 0.00035 * h - 0.0002 * gone, np.full(len(q), self.rough) + 0.2 * gone


class Weathered:
    """Skin of hands that hauled ropes. veins, tendons: lines of points; joints: (place, way of the finger, radius) of its knuckles.

    back: which way the back of the hand faces. Lines and creases only show there."""

    def __init__(self, veins, tendons, joints, back, vein="#7d6a58", crease="#7c3f28"):
        self.veins, self.tendons = Along(*veins), Along(*tendons)
        self.joints, self.back, self.vein, self.crease = joints, unit(np.asarray(back, float)), np.array(rgb(vein), float), np.array(rgb(crease), float)

    def __call__(self, q, n, c, guide):
        on = ramped(n @ self.back, 0.0, 0.5)
        flat = lambda lines, p: np.linalg.norm((lambda e: e - np.outer(e @ self.back, self.back))(p - lines.at[lines.tree.query(p, workers=-1)[1]]), axis=1)
        blue = np.exp(-((flat(self.veins, q + 0.0012 * _noise(q / 0.006)) / 0.0017) ** 2)) * on
        cord = np.exp(-((flat(self.tendons, q) / 0.0030) ** 2)) * on
        lines = np.zeros(len(q))
        for at, way, r in self.joints:  # rings of fine folds over each joint, closest in its middle
            e = q - at
            t, off = e @ way, np.linalg.norm(e - np.outer(e @ way, way), axis=1)
            near = np.exp(-((t / (0.75 * r)) ** 2)) * (off < 1.8 * r)
            wave = t + 0.0009 * _noise(q / 0.004)[:, 0]
            lines = np.maximum(lines, near * ramped(np.abs(np.sin(np.pi * wave / (0.30 * r))), 0.45, 0.05))
        lines = lines * on
        web = ramped(np.abs(cloudy(q / 0.0024) + 0.5 * cloudy(q / 0.0012, 1)), 0.14, 0.0)  # the fine net of old skin
        spot = ramped(cloudy(q / 0.0052, 2) + 0.5 * cloudy(q / 0.0021, 3), 0.62, 0.95) * on  # and the spots of the sun
        c = c + (self.vein - c) * (0.30 * blue)[:, None]
        c = c * (1 + 0.10 * cord)[:, None]
        c = c + (self.crease - c) * np.clip(0.42 * lines + 0.09 * web + 0.24 * spot, 0, 0.7)[:, None]
        return c, 0.0011 * blue + 0.0016 * cord - 0.0006 * lines - 0.00007 * web, np.full(len(q), 0.62) - 0.06 * cord

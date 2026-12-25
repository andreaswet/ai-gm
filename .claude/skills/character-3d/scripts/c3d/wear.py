"""What a surface is made of up close, and what years of use did to it: weave, seams, cracked leather, old brass, skin.

These go over the brushwork as the `grain` of a part: (points, normals, colours, guide) -> (colours, fine height in metres,
roughness). From the game's camera they melt into the colour under them. Close up they tell wool from linen and leather from
brass, which brush strokes alone cannot. All of it is drawn with a hand's irregularity and none of it is light or shadow.
A chart gives flat coordinates in metres, across and along, for any place on a part.
"""

import numpy as np
from scipy.spatial import cKDTree

from .paint import LIGHT, _noise
from .pictures import rgb
from .strokes import Painted, unit

STEP = 400_000  # points worked on at once
TURNED = np.array([[0.36, 0.48, -0.8], [-0.8, 0.6, 0.0], [0.48, 0.64, 0.6]])  # noise lies on a grid: turned, its edges never run along a thing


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


def beside(tree, at, way, step, q):
    """The nearest place on lines that are stored as points `step` apart: (which point, place). Measured to the points
    themselves, every line would turn into a row of beads."""
    i = tree.query(q, workers=-1)[1]
    t = np.clip(((q - at[i]) * way[i]).sum(1), -0.55 * step, 0.55 * step)
    return i, at[i] + way[i] * t[:, None]


class Along:
    """A chart for braids and bands: across is the distance from a line, along is the way along it."""

    def __init__(self, *lines):
        at, way, how, start = [], [], [], 0.0
        for line in lines:
            line = np.asarray(line, float)
            s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
            many = max(int(s[-1] / 0.001), 2)
            t = np.linspace(0, s[-1], many)
            at.append(np.stack([np.interp(t, s, line[:, k]) for k in range(3)], 1))
            way.append(unit(np.gradient(at[-1], axis=0)))
            how.append(t + start)
            start += s[-1] + 1.0
        self.at, self.way, self.how = np.concatenate(at), np.concatenate(way), np.concatenate(how)
        self.tree = cKDTree(self.at)

    def on(self, q):
        """The nearest places on the lines, and which of their points these belong to."""
        return beside(self.tree, self.at, self.way, 0.001, q)

    def __call__(self, q):
        i, foot = self.on(q)
        return np.linalg.norm(q - foot, axis=1), self.how[i] + ((foot - self.at[i]) * self.way[i]).sum(1)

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
        self.way, self.step = unit(np.gradient(path, axis=0))[on], step
        self.at, self.wide = path[on], (thick * (0.35 + 0.65 * np.sin(np.pi * np.clip(t, 0, 1)) ** 0.6))[on]
        self.how = np.broadcast_to(rng.uniform(0.45, 1.0, len(at)), t.shape)[on]
        self.tree = cKDTree(self.at)

    def __call__(self, q):
        """0 to 1, how much of a line lies at these places."""
        if self.tree is None:
            return np.zeros(len(q))
        i, foot = beside(self.tree, self.at, self.way, self.step, q)
        return self.how[i] * np.exp(-(((q - foot) ** 2).sum(1) / self.wide[i] ** 2))


def large(q, seed=0.0, wide=0.13):
    """0 to 1: a few large patches with a ragged edge, where years of use rubbed a thing."""
    return ramped(cloudy(q / wide, seed) + 0.35 * cloudy(q / (0.3 * wide), seed + 1) + 0.12 * cloudy(q / (0.08 * wide), seed + 2), 0.18, 0.50)


class Woven:
    """Cloth. size: width of a thread in metres. show: how much the threads stand out in colour. deep: and in height.

    Keep the threads faint: a painter leaves them out, and a regular grid over the strokes looks like a printed pattern.
    slub: how uneven the threads are. faded: the colour of worn places, worn: how much of it shows, on ridges and in a few
    large patches. seams: Seams on it, thread: the colour of their stitches. warp: how much the threads along it stand out
    over those across."""

    def __init__(self, chart, size=0.0019, show=0.03, deep=0.00004, slub=0.5, faded="#7a705a", worn=0.3, rough=0.92, seams=(), thread="#8a7a56", warp=0.6, seed=1):
        self.chart, self.size, self.show, self.deep, self.slub, self.warp, self.seed = chart, size, show, deep, slub, warp, seed
        self.faded, self.worn, self.rough = np.array(rgb(faded), float), worn, rough
        self.seams, self.thread = seams, np.array(rgb(thread), float)

    def __call__(self, q, n, c, guide):
        parts = [self._some(q[i : i + STEP], n[i : i + STEP], c[i : i + STEP], guide) for i in range(0, len(q), STEP)]
        return tuple(np.concatenate(k) for k in zip(*parts))

    def _some(self, q, n, c, guide):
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
        area = large(q, a)
        c = c + (self.faded - c) * np.clip(self.worn * (area + ramped(bulge, 0.006, 0.05) * (0.3 + 0.7 * area)), 0, 0.75)[:, None]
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
            Scratches(q, n, rng, 1600 * self.much / s**2, (0.012 * s, 0.055 * s), (0.00040, 0.00095), fork=0.6, where=zone),
            Scratches(q, n, rng, 4000 * self.much / s**2, (0.004 * s, 0.014 * s), (0.00030, 0.00060), fork=0.6, where=zone, step=0.0005),
        ]
        parts = [self._some(q[i : i + STEP], c[i : i + STEP], guide, lines) for i in range(0, len(q), STEP)]
        return tuple(np.concatenate(k) for k in zip(*parts))

    def _some(self, q, c, guide, lines):
        bulge, open_, *_ = guide(q)
        close, wide = cloudy(q / 0.0009, 4), 0.09 * self.size
        c = c + (self.dark - c) * (0.35 * large(q, self.seed + 5, wide))[:, None]  # grease and dirt
        raw = 0.55 * large(q, self.seed + 9, wide) + 0.9 * ramped(bulge, 0.010, 0.06)
        c = c + (self.scuff - c) * np.clip(self.worn * raw, 0, 0.7)[:, None]
        long, short = (k(q) for k in lines)
        cut = np.maximum(long, 0.75 * short)
        c = c + (self.crack - c) * (0.45 * cut)[:, None]
        return c, -0.00016 * cut + 0.00003 * close, np.clip(self.rough - 0.14 * ramped(bulge, 0.0, 0.05) + 0.18 * cut + 0.10 * raw, 0.25, 1)


class Brass:
    """Brass that nobody polishes: dark and a little green in its corners, spotted, bright where hands and cloth rub it."""

    def __init__(self, dark="#4e3315", bright="#e8bd68", green="#4d5a3a", old=0.6, rough=0.36):
        self.dark, self.bright, self.green, self.old, self.rough = *(np.array(rgb(k), float) for k in (dark, bright, green)), old, rough

    def __call__(self, q, n, c, guide):
        bulge, open_, *_ = guide(q)
        spot = ramped(cloudy(q / 0.0016) * 0.6 + cloudy(q / 0.0045, 1) * 0.7, 0.20, 0.70)
        dirt = np.clip(self.old * (ramped(-bulge, 0.004, 0.05) + ramped(0.85 - open_, 0, 0.5) + 0.45 * spot), 0, 0.85)
        c = c + (self.dark - c) * dirt[:, None]
        c = c + (self.green - c) * (0.45 * self.old * ramped(0.80 - open_, 0, 0.45))[:, None]
        c = c + (self.bright - c) * (0.45 * ramped(bulge, 0.01, 0.06) * (1 - spot))[:, None]
        return c, -0.00008 * spot, np.clip(self.rough + 0.35 * dirt, 0, 1)


class Calm(Painted):
    """One calm tone that follows the form, and a few large soft patches along it: iron, steel, brass, cord, and the wood of small things.
    Metal laid on in strokes looks like wood, and wood on a handle like a jigsaw: a stroke is as long as the handle.

    ramp, form, middle, tint, value: as for Painted. size: of a patch in metres, stretch: how much longer it is along `way`.
    worn: how much patches differ."""

    def __init__(self, ramp, form=1.6, middle=0.5, tint=("#2c1a12", 0.35), value=None, size=0.030, stretch=4, worn=0.14, way=(0.0, 0.0, 1.0), seed=1):
        super().__init__(ramp, long=3 * size, form=form, middle=middle, tint=tint, value=value, seed=seed)
        self.size, self.stretch, self.worn, self.axis = size, stretch, worn, unit(np.asarray(way, float))

    def __call__(self, p, n, guide):
        p = np.asarray(p, float)
        t, _, open_, *_ = self.seen(p, n, guide)
        q = (p - (1 - 1 / self.stretch) * np.outer(p @ self.axis, self.axis)) @ TURNED / self.size
        t = t + self.worn * (ramped(cloudy(q, self.seed) + 0.3 * cloudy(q / 0.3, self.seed + 1), -0.10, 0.40) - 0.5)
        c, low = self.ramp(t), np.clip((0.80 - open_) / 0.6, 0, 1)[:, None] * self.lean
        return np.clip(c * (1 - low) + self.tint * low, 0, 255), np.zeros(len(p), np.float32), LIGHT["front"], np.c_[np.zeros(len(p)), np.full(len(p), 0.5)]


class Iron:
    """Iron and steel that lived at sea: a few large dark patches where water stood, bright where it is held or struck.
    rust: 0 to 1, how much. clean(points): 0 to 1, where it is sharpened or polished again and again."""

    def __init__(self, rust=0.5, rough=0.45, brown="#3a2a20", bright="#c4c6c0", clean=None, seed=1):
        self.rust, self.rough, self.clean, self.seed = rust, rough, clean, seed
        self.brown, self.bright = np.array(rgb(brown), float), np.array(rgb(bright), float)

    def __call__(self, q, n, c, guide):
        bulge, open_, *_ = guide(q)
        e = q @ TURNED
        stain = ramped(cloudy(e / 0.030, self.seed) + 0.35 * cloudy(e / 0.010, self.seed + 1) + 0.15 * cloudy(e / 0.004, self.seed + 2), 0.30, 0.65)
        low = ramped(0.80 - open_, 0.0, 0.6) + 0.5 * ramped(-bulge, 0.004, 0.09)
        eaten = np.clip(self.rust * (0.60 * stain + 0.50 * low), 0, 0.75)
        if self.clean is not None:
            eaten = eaten * (1 - np.clip(self.clean(q), 0, 1))
        c = c + (self.brown - c) * eaten[:, None]
        rub = ramped(bulge, 0.012, 0.07) * (1 - eaten)
        c = c + (self.bright - c) * (0.40 * rub)[:, None]
        return c, 0 * bulge, np.clip(self.rough + 0.30 * eaten - 0.06 * rub, 0.2, 1)


class Timber:
    """Worked wood: long quiet grain, a few dark pores, grease where the hand lies, and rings where it is cut across.
    way: how the grain runs. oil: how dark the greasy patches are. held(points): 0 to 1, where the hand holds it."""

    def __init__(self, way=(0.0, 0.0, 1.0), oil=0.4, pores=0.6, rough=0.58, pore="#1c0e07", light=1.0, held=None, seed=1):
        way = unit(np.asarray(way, float))
        side = unit(np.cross(way, (0.31, 0.95, 0.05) if abs(way[1]) < 0.9 else (1, 0, 0)))
        self.axes = np.stack([side, np.cross(way, side), way])
        self.oil, self.pores, self.rough, self.pore, self.light, self.held, self.seed = oil, pores, rough, np.array(rgb(pore), float), light, held, seed

    def __call__(self, q, n, c, guide):
        bulge, open_, *_ = guide(q)
        across = ramped(np.abs(n @ self.axes[2]), 0.75, 0.92)  # an end, cut across
        e = q @ self.axes.T
        e = e + 0.0016 * _noise(q / 0.05)  # the grain wanders
        band = cloudy(e / [0.0042, 0.0042, 0.16], self.seed)
        line = ramped(cloudy(e / [0.0012, 0.0012, 0.045], self.seed + 1), 0.35, 0.80) * self.pores * (1 - across)
        rings = np.sin(np.hypot(e[:, 0] - 0.006, e[:, 1] + 0.004) / 0.00055 + 1.5 * cloudy(e / 0.006, self.seed + 5))
        c = c * (1 + self.light * (0.16 * band * (1 - across) + (0.10 * rings - 0.18) * across))[:, None]
        c = c + (self.pore - c) * (0.36 * line)[:, None]
        grease = self.oil * (0.55 * large(q, self.seed + 3, 0.06) + 0.5 * ramped(0.75 - open_, 0, 0.5) + (0 if self.held is None else 0.9 * self.held(q)))
        c = c * (1 - 0.45 * np.clip(grease, 0, 1))[:, None]
        rub = ramped(bulge, 0.012, 0.06)
        c = c * (1 + 0.16 * rub)[:, None]
        return c, -0.00005 * line, np.clip(self.rough - 0.14 * grease - 0.08 * rub + 0.15 * line, 0.25, 1)


class Twisted:
    """Cord laid from three strands: a slanting groove runs round it, again and again.
    way(points): (metres along the cord, angle round it). lay: metres along the cord from one strand to the next."""

    def __init__(self, way, lay=0.0036, dark="#1d1510", deep=0.00045):
        self.way, self.lay, self.dark, self.deep = way, lay, np.array(rgb(dark), float), deep

    def __call__(self, q, n, c, guide):
        s, a = self.way(q)
        groove = np.abs(np.sin(np.pi * (s / self.lay + a / (2 * np.pi)))) ** 0.6  # 0 in the groove
        return c + (self.dark - c) * (0.60 * (1 - groove))[:, None], self.deep * (groove - 1), np.full(len(q), 0.92)


class Braid:
    """Gold braid as a painter sees it: a flat band in dabs of close tones, rubbed down to the thread in a few places.
    No pattern of threads: it would turn into a zigzag that breaks at every corner."""

    def __init__(self, bare="#7c4c22", worn=0.5, rough=0.62):
        self.bare, self.worn, self.rough = np.array(rgb(bare), float), worn, rough

    def __call__(self, q, n, c, guide):
        gone = self.worn * large(q, 5, 0.07)
        c = c * (1 + 0.07 * cloudy(q / 0.016, 3))[:, None]
        c = c + (self.bare - c) * (0.8 * gone)[:, None]
        return c, -0.0002 * gone, self.rough + 0.2 * gone


class Weathered:
    """Skin of hands that hauled ropes. veins, tendons, folds: lines of points; joints: (place, way of the finger, radius, way its back
    faces) of its knuckles; nails: from human.nails().

    back: which way the back of the hand faces. Veins and tendons only show there, the folds only in the palm."""

    def __init__(self, veins, tendons, joints, back, folds=(), nails=(), vein="#7d6a58", crease="#7c3f28"):
        self.folds, self.nails = Along(*folds) if len(folds) else None, nails
        self.veins, self.tendons = Along(*veins), Along(*tendons)
        self.joints, self.back, self.vein, self.crease = joints, unit(np.asarray(back, float)), np.array(rgb(vein), float), np.array(rgb(crease), float)

    def __call__(self, q, n, c, guide):
        on = ramped(n @ self.back, 0.0, 0.5)
        flat = lambda lines, p: np.linalg.norm((lambda e: e - np.outer(e @ self.back, self.back))(p - lines.on(p)[1]), axis=1)
        blue = np.exp(-((flat(self.veins, q + 0.0012 * _noise(q / 0.006)) / 0.0017) ** 2)) * on
        cord = np.exp(-((flat(self.tendons, q) / 0.0044) ** 2)) * on
        lines, rng = np.zeros(len(q)), np.random.default_rng(int(abs(self.back[0]) * 1e6) + (self.back[0] > 0))
        for at, way, r, out in self.joints:  # rings of fine folds over each joint, closest in its middle, no two joints alike
            much, wide, step, shift = rng.uniform(0.45, 1.0), rng.uniform(0.55, 0.90), rng.uniform(0.26, 0.44), rng.uniform(-0.2, 0.2)
            e = q - at
            t, off = e @ way, np.linalg.norm(e - np.outer(e @ way, way), axis=1)
            near = np.exp(-((t / (wide * r)) ** 2)) * (off < 1.8 * r) * ramped(n @ out, 0.05, 0.6) * much
            wave = t + (0.0014 * _noise(q / 0.004 + 9 * shift)[:, 0] + shift * r)
            lines = np.maximum(lines, near * ramped(np.abs(np.sin(np.pi * wave / (step * r))), 0.45, 0.05))
        fold = np.zeros(len(q))
        if self.folds is not None:
            fold = np.exp(-((flat(self.folds, q + 0.0010 * _noise(q / 0.007)) / 0.0011) ** 2)) * ramped(-(n @ self.back), 0.2, 0.6)
        web = ramped(np.abs(cloudy(q / 0.0024) + 0.5 * cloudy(q / 0.0012, 1)), 0.14, 0.0)  # the fine net of old skin
        spot = ramped(cloudy(q / 0.0052, 2) + 0.5 * cloudy(q / 0.0021, 3), 0.62, 0.95) * on  # and the spots of the sun
        c = c + (self.vein - c) * (0.30 * blue)[:, None]
        c = c * (1 + 0.10 * cord)[:, None]
        c = c + (self.crease - c) * np.clip(0.36 * lines + 0.09 * web + 0.24 * spot + 0.45 * fold, 0, 0.7)[:, None]
        high, rough = 0.0010 * blue + 0.0009 * cord - 0.0004 * lines - 0.00007 * web - 0.0007 * fold, 0.62 - 0.06 * cord
        for at, out, way, wide in self.nails:  # rounded across, set into the skin, paler at its free edge
            e = q - at
            a, b = e @ way / 0.0082, e @ np.cross(way, out) / wide
            near = (n @ out > 0.1) & (np.abs(e @ out) < 0.010) & (np.abs(a) < 1.6) & (np.abs(b) < 1.6)
            r = (np.abs(a[near]) ** 3 + np.abs(b[near]) ** 3) ** (1 / 3)
            plate = ramped(-r, -1.02, -0.92)
            high[near] += plate * 0.0011 * (1 - 0.8 * np.minimum(np.abs(b[near]), 1) ** 2) - 0.0008 * np.exp(-(((r - 1.05) / 0.09) ** 2))
            c[near] = c[near] * (1 + plate * (0.10 * ramped(a[near], 0.55, 0.9) - 0.10 * np.abs(b[near])))[:, None]
            rough[near] -= 0.18 * plate
        return c, high, rough

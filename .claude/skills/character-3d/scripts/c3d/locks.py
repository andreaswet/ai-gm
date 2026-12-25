"""Drawn hair: a few big locks, each a clean solid of its own, laid over a dark cap.

An artist draws hair as large curved shapes with a point. Each of them becomes one lock here: a
middle line with a width, a rounded top with a soft ridge, a flat underside and a sharp tip. Nothing
is fused, so every lock keeps its clean edge and light splits it into a lit and a shaded side.
"""

import numpy as np
from scipy.interpolate import CubicSpline

from .clumps import gradient, unit
from .paint import LIGHT, edge
from .shapes import curve


def through(points, n=22):
    """An even, round line through a few points: two columns of places, then any others."""
    p = np.asarray(points, float)
    far = np.r_[0, np.cumsum(np.sqrt(np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1)) + 1e-6)]
    t = np.linspace(0, far[-1], 160)
    fine = np.c_[CubicSpline(far, p[:, :2])(t), curve(far, p[:, 2:])(t)]
    step = np.r_[0, np.cumsum(np.linalg.norm(np.diff(fine[:, :2], axis=0), axis=1))]
    return resampled(fine, step / step[-1], np.linspace(0, 1, n))


def resampled(a, have, want):
    return np.array([np.interp(want, have, c) for c in np.asarray(a, float).reshape(len(a), -1).T]).T


class Locks:
    def __init__(self, around=10, along=12, ridge=0.35, bend=0.10):
        """bend: radius of the head in metres. Wide locks curve round it instead of standing off like boards."""
        self.around, self.along, self.ridge, self.bend, self.all, self.given = around, along, ridge, bend, [], []

    def add(self, line, half, thick, up, tone=0, grooves=(0, 0.0, 0.0), around=None, along=None):
        """line: points along the middle. half: half width at each. thick: height in the middle at each.
        grooves: (how many, how deep, where they start), so that a big lock reads as a few strands that run together.
        around, along: points round it and down it, where it needs fewer than the others."""
        self.given.append((line, half, thick, up))
        t, p, n, k = np.linspace(0, 1, len(line)), np.asarray(line, float), along or self.along, around or self.around
        s = np.linspace(0, 1, n) ** 0.92
        p, half, thick, up = (resampled(a, t, s) for a in (p, half, thick, up))
        half, thick, up = half[:, 0], thick[:, 0], unit(up)
        tan = unit(np.gradient(p, axis=0))
        side = unit(np.cross(tan, up))
        up = np.cross(side, tan)
        # the outline of a slice: a ridge on top, sharp edges at the sides, nearly flat below
        a = np.linspace(0, 2 * np.pi, k, endpoint=False)
        x = np.sign(np.cos(a)) * np.abs(np.cos(a)) ** 0.9
        top = np.where(np.sin(a) > 0, 1, 0.45)
        z = np.sin(a) * top * (1 + self.ridge * np.where(np.sin(a) > 0, np.maximum(1 - np.abs(x) * 1.7, 0), 0))
        z = z * (1 + grooves[1] * np.where(np.sin(a) > 0, np.cos(np.pi * grooves[0] * (x + grooves[2])) - 0.5, 0))
        v = p[:, None] + side[:, None] * (half[:, None] * x)[..., None] + up[:, None] * (thick[:, None] * z - (half[:, None] * x) ** 2 / (2 * self.bend))[..., None]
        if grooves[1] > 0.15:  # deep enough to catch the light
            z_ = v - p[:, None]
            across = np.roll(v, -1, 1) - np.roll(v, 1, 1)
            own_ = np.cross(across, np.broadcast_to(tan[:, None], v.shape))
            own_ = unit(own_ * np.sign((own_ * z_).sum(2, keepdims=True) + 1e-12))
        # the slope of that outline gives the light, softer than the ridge itself
        nx, nz = np.cos(a), np.sin(a) * np.where(np.sin(a) > 0, 1.15, 1.6)
        out = unit(side[:, None] * (nx[None] * thick[:, None])[..., None] + up[:, None] * (nz[None] * np.maximum(half, 1e-4)[:, None])[..., None])
        if grooves[1] > 0.15:
            out = unit(out * 0.45 + own_ * 0.55)
        m = n
        i = np.arange(m * k).reshape(m, k)
        j = np.roll(i, -1, 1)
        f = np.stack([i[:-1], j[:-1], j[1:], i[1:]], -1).reshape(-1, 4)
        z0 = np.zeros(k, int)
        v = np.vstack([v.reshape(-1, 3), p[:1] - tan[:1] * 1e-4])
        f = np.vstack([f, np.c_[z0 + m * k, j[0], i[0], i[0]]])
        if np.cross(v[f[0, 1]] - v[f[0, 0]], v[f[0, 2]] - v[f[0, 0]]) @ out[0, 0] < 0:
            f = f[:, ::-1]
        out = np.vstack([out.reshape(-1, 3), -tan[:1]])
        own = len(self.all) * 0.6180339 % 1 * 97
        marks = np.c_[np.repeat(s, k), np.tile(x, m), np.tile(np.sin(a), m), np.full(m * k, tone), np.full(m * k, own), np.repeat(half, k), np.full(m * k, half.max())]
        self.all.append((v, f, out, np.vstack([marks, [0, 0, 0, tone, own, half[0], half.max()]])))

    def family(self, line, half, thick, up, tone, rng, many=5, curl=0.004, stray=0, thin=(0.40, 0.70), flat=0.16):
        """One drawn lock as a painter sees it: a broad one, with thinner ones on top that run along with it, part from it
        near the end and stop at different lengths. No two are alike. Each lies a little higher than the one before, so
        that none cuts through another.
        thin: how wide those are, as a share of the broad one, and flat how thick they are, as a share of their own width. stray: how many single hairs fly off it. The broad one is
        the darkest, as the hair underneath always is."""
        t = np.linspace(0, 1, len(line))
        line, up = np.asarray(line, float), unit(np.asarray(up, float))
        side = unit(np.cross(unit(np.gradient(line, axis=0)), up))
        full = max(float(np.max(half)), 1e-4)
        self.add(line, half, thick * 0.75, up, tone - 0.05)
        places = (np.arange(many) + rng.uniform(0.2, 0.8, many)) / max(many, 1) * 1.7 - 0.85  # side by side, in any order from below to above
        for level, a in enumerate(rng.permutation(places)):
            b = np.clip(a + rng.uniform(-0.35, 0.35), -1.1, 1.1)
            start, stop = rng.uniform(0, 0.22), rng.uniform(0.80, 1.0)
            s = np.linspace(start, stop, len(line))
            q, w, u = (resampled(x, t, s) for x in (line, side, up))
            r = np.linspace(0, 1, len(s))
            across = (a + (b - a) * r) * np.maximum(np.interp(s, t, half), full * 0.30 * s)
            lift = np.interp(s, t, thick) * 0.75 * (1 - 0.6 * (a + (b - a) * r) ** 2) + (level + 1) * 0.0006 + 0.0003
            lift = lift * np.interp(r, [0, 0.12, 1], [0.3, 1, 1])
            q = q + w * across[:, None] + u * lift[:, None] + u * curl * (r**3)[:, None] * rng.uniform(0, 1.0)
            wide = full * rng.uniform(*thin) * np.interp(r, [0, 0.15, 0.45, 0.8, 1], [0.35, 0.85, 1, 0.70, 0.15])
            self.add(q, wide, flat * wide + 0.0003, unit(u + w * (0.5 * across / full)[:, None]), tone + rng.normal(0.02, 0.05), around=8, along=max(10, self.along * 2 // 3))
        for _ in range(stray):
            start, stop = rng.uniform(0.15, 0.6), rng.uniform(0.85, 1.05)
            s = np.linspace(start, stop, len(line))
            q, w, u = (resampled(x, t, s) for x in (line, side, up))
            q = q + np.maximum(s - 1, 0)[:, None] * (line[-1] - line[-3]) * len(line) / 2
            r = np.linspace(0, 1, len(s))
            off = rng.uniform(-1.0, 1.0) * full + rng.normal(0, 0.6) * full * r**1.5
            q = q + w * off[:, None] + u * (np.interp(s, t, thick) * 0.75 + many * 0.0006 + rng.uniform(0.0005, 0.004) * np.sin(np.pi * np.minimum(r * 0.8, 1)))[:, None]
            self.add(q, 0.00035 * np.interp(r, [0, 0.2, 0.7, 1], [0.6, 1, 0.8, 0.1]), np.full(len(s), 0.00035), u, tone + rng.uniform(0.0, 0.12), around=4, along=18)

    def coat(self, field, middle, around, rows, half, long, tone, rng, top=None, lift=(0.0, 0.006), wave=0.006):
        """An undercoat of short locks that hang down over the head, in rows like tiles, so that no bare place shows between
        the drawn ones. around: from which to which degree, 0 in front and 90 on his left. rows: metres above the middle where
        a row begins, the lowest first, or, with top(places), how far below the edge of a hat or a cloth. half, long: metres.
        field, middle: as for `round`."""
        for z in rows:
            step = np.degrees(half * 1.15 / 0.09)
            for a in np.arange(around[0], around[1], step) + rng.uniform(-0.3, 0.3) * step:
                s, n = np.linspace(0, 1, 12), rng.uniform(0.8, 1.2) * long
                turn = np.radians(a) + (rng.uniform(-0.5, 0.5) * wave + wave * np.sin(s * rng.uniform(3, 5) + rng.uniform(0, 6)) * s) / 0.09
                way = np.c_[np.sin(turn), -np.cos(turn), 0 * s]
                high = middle[2] + z if top is None else top(middle + way[:1] * 0.10)[0] - z
                start = np.c_[0 * s + middle[0], 0 * s + middle[1], high - n * s]
                r = np.linspace(0, 0.3, 300)
                f = field((start[:, None] + way[:, None] * r[:, None]).reshape(-1, 3)).reshape(len(s), -1)
                far = np.array([r[np.flatnonzero(k < 0)[-1]] if (k < 0).any() else np.nan for k in f])
                if np.isnan(far[0]):
                    continue
                far = np.interp(s, s[~np.isnan(far)], far[~np.isnan(far)])
                far = np.maximum(far, np.maximum.accumulate(far) - 0.25 * n * s)  # below the widest place it hangs free
                at = start + way * far[:, None]
                g = unit(gradient(field, at) * [1, 1, 0.3] + way * 0.3)
                at = at + g * (lift[0] + (lift[1] - lift[0]) * s)[:, None]
                wide = half * rng.uniform(0.8, 1.2) * np.interp(s, [0, 0.2, 0.6, 1], [0.8, 1, 0.8, 0.12])
                self.add(at, wide, 0.16 * wide + 0.0004, g, tone + rng.normal(0, 0.05), around=8, along=12)

    def drawn(self, face, field, middle, points, tone=0, deep=0.55, back=None, near=None):
        """A lock traced from the picture: (x, y, half width, millimetres above the skull) from root to tip.

        It lies on the head where the head is, and floats beside it where it sticks out of the outline.
        back: how far behind the middle of the head it has to stay, in metres, for locks that hang behind an ear.
        near: how far on the artist's side of the middle it has to stay, for hair that hangs free beside the neck.
        """
        q = through(points)
        scale = face.pose[3] * 1000
        ahead = face.turned[1]
        far = np.array([face.place(w[None, :2], field, w[3] / 1000)[0] for w in q])
        # the depth along the ray jumps where the ray leaves the head: smooth it, the picture stays the same
        was = d = (far - middle) @ ahead
        d = d.copy() if back is None else np.maximum(d, back)
        d = d if near is None else np.minimum(d, -np.asarray(near))
        for _ in range(16):
            d[1:-1] = (d[:-2] + 2 * d[1:-1] + d[2:]) / 4
        far = far + ahead * (d - was)[:, None]
        g = gradient(field, far)
        up = unit(g - ahead * 1.0)
        half = np.maximum(q[:, 2], 0) / scale
        tan = unit(np.gradient(far, axis=0))
        flat = unit(np.cross(tan, -ahead))
        half = half / np.clip(np.abs((unit(np.cross(tan, up)) * flat).sum(1)), 0.6, 1)
        self.add(far, half, deep * half + 0.0015 * np.clip(half / 0.003, 0, 1), up, tone)

    def round(self, field, middle, points, tone=0, deep=0.4):
        """A lock no picture shows: (degrees round the head, mm above the middle, half width in mm, mm above the skull)."""
        q = through(np.asarray(points, float) * [1.5, 1, 1, 1])  # a degree is about 1.5 mm
        a = np.radians(q[:, 0] / 1.5)
        self._lay(field, np.c_[a * 0, a * 0, q[:, 1] / 1000] + middle, np.c_[np.sin(a), -np.cos(a), a * 0], q, tone, deep)

    def over(self, field, middle, points, tone=0, deep=0.4):
        """A lock on top of the head as seen from above: (mm to its left, mm to the back, half width, mm above the skull)."""
        q = through(points)
        start = np.c_[q[:, :2] / 1000, np.zeros(len(q))] + middle
        self._lay(field, start, np.broadcast_to([0.0, 0.0, 1.0], start.shape), q, tone, deep)

    def _lay(self, field, start, way, q, tone, deep):
        r = np.linspace(0, 0.3, 400)
        at = []
        for o, w, off in zip(np.broadcast_to(start, way.shape), way, q[:, 3] / 1000):
            inside = np.flatnonzero(field(o + w * r[:, None]) < 0)
            at.append(o + w * r[inside[-1] if len(inside) else 0])
            at[-1] = at[-1] + gradient(field, at[-1][None])[0] * off
        at = np.array(at)
        half = np.maximum(q[:, 2], 0) / 1000
        self.add(at, half, deep * half + 0.0015 * np.clip(half / 0.003, 0, 1), gradient(field, at), tone)

    def mesh(self):
        """Points, faces, normals and marks: (along, across, top, tone) of each point."""
        k = np.cumsum([0] + [len(a[0]) for a in self.all])
        return np.concatenate([a[0] for a in self.all]), np.concatenate([a[1] + i for a, i in zip(self.all, k)]), *(np.concatenate([a[j] for a in self.all]) for j in (2, 3))

    def strips(self, dense=1.0, under=True, light=False):
        """The locks cut open, for a texture of their own: (points, faces, normals, marks, places, sizes). Each has a strip for
        its upper side and, with `under`, broad ones have a narrow one for the side nobody looks at. Places: metres on the
        strip and its number. Single hairs take turns on a few strips, or thousands of them would fill the page.
        dense: how much of the page they get. It takes a real page to show single hairs, and thousands of round
        pieces leave most of it empty; strips fill it.
        light: for web browsers, every second row and column, plain under sides, thin tufts as flat ribbons and only every
        third single hair."""
        out = [[] for _ in range(6)]
        count, single, turns, thin = 0, [], 0, 0
        broad = max(a[3][:, 5].max() for a in self.all) > 0.002
        for v, f, n, marks in self.all:
            if light and marks[:, 5].max() < 0.0007:
                thin += 1
                if thin % 3 or (broad and marks[:, 5].max() < 0.00045):  # beside broad locks the finest hairs break up into floating specks
                    continue
            k = int((marks[:-1, 0] == 0).sum())
            h, m, wide = k // 2, (len(v) - 1) // k, marks[:, 5].max()
            grid = np.arange(m * k).reshape(m, k)
            flip = f[0, 0] != grid[0, 0]
            for columns, share in ((np.arange(h + 1), 1.0), (np.r_[np.arange(h, k), 0], 0.4))[: 2 if under and wide > (0.006 if light else 0.004) else 1]:
                i = grid[:, columns] if share == 1 else grid[half(m)][:, [h, (h + k) // 2, 0]]  # nobody looks at the under side
                if light:
                    i = i[half(len(i))][:, half(i.shape[1])]
                p = v[i]
                if light and wide < 0.0018 and i.shape[1] == 3:  # so thin that a flat ribbon will do, a little higher than its edges lay
                    i, p = i[:, [0, 2]], p[:, [0, 2]] + 0.6 * (p[:, 1:2] - p[:, [0, 2]].mean(1, keepdims=True))
                across = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=1), axis=2).max(0))] * dense * share
                along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p[:, p.shape[1] // 2], axis=0), axis=1))] * dense * share
                g = np.arange(i.size).reshape(i.shape) + count
                face = np.stack([g[:-1, :-1], g[:-1, 1:], g[1:, 1:], g[1:, :-1]], -1).reshape(-1, 4)
                number = len(out[5])
                if wide < 0.0007:
                    if len(single) < 24:
                        single.append((number, across[-1], along[-1]))
                    else:
                        number, a, b = single[turns % 24]
                        across, along, turns = across * a / across[-1], along * b / along[-1], turns + 1
                x, y = np.meshgrid(across, along)
                for a, b in zip(
                    out,
                    (
                        p.reshape(-1, 3),
                        face[:, ::-1] if flip else face,
                        n[i].reshape(-1, 3),
                        marks[i].reshape(i.size, -1),
                        np.c_[x.ravel(), y.ravel(), np.full(i.size, number)],
                        [[across[-1], along[-1]]] if number == len(out[5]) else None,
                    ),
                ):
                    if b is not None:
                        a.append(b)
                count += i.size
        return tuple(np.concatenate(a) for a in out)


def half(n):
    """Every second of n places in a row, always with the first and the last."""
    return np.unique(np.r_[np.arange(0, n, 2), n - 1])


def on_page(sets, gap=0.0012):
    """Lay the strips of several sets of locks out on one square page, side by side on shelves, as large as they fit.
    sets: [(places, sizes)] from Locks.strips(). Gives back the places on the page, 0 to 1, for each set."""
    size = np.concatenate([s for _, s in sets])
    order = np.argsort(-size[:, 1])

    def shelves(scale):
        at, x, y, high = np.zeros_like(size), gap, gap, 0.0
        for i in order:
            w, h = size[i] * scale
            if x + w + gap > 1:
                x, y, high = gap, y + high + gap, 0.0
            at[i] = x, y
            x, high = x + w + gap, max(high, h)
        return at, y + high + gap

    small, large = 0.0, 1 / size.max()
    for _ in range(24):
        middle = (small + large) / 2
        small, large = (middle, large) if shelves(middle)[1] <= 1 and size[:, 0].max() * middle < 1 - 2 * gap else (small, middle)
    at, first, out = shelves(small)[0], 0, []
    for places, sizes in sets:
        out.append(places[:, :2] * small + at[places[:, 2].astype(int) + first])
        first += len(sizes)
    return out


class Combed:
    """Hair painted lock by lock: long strokes that run with the lock, light where it bulges, dark at the root, under other
    locks and between the strands. ramp: a strokes.Ramp from the deepest shadow to the lightest hair. The tone of a lock is
    a place on that ramp. deep: a Lying, or nothing. loose: how much of a lock comes apart into strands at its sides and
    towards its end, for a sheet in `Figure.cut`. 0 keeps every lock whole."""

    def __init__(self, ramp, deep=None, strands=0.0016, clear=1.0, loose=0.0):
        self.ramp, self.deep, self.strands, self.clear, self.loose = ramp, deep, strands, clear, loose

    def __call__(self, p, n, guide, k):
        s, x, top, tone, own, half, widest = k.T
        own = np.round(np.asarray(own, float), 2)  # one number for the whole lock: the smallest rounding error would turn the strands into noise
        lie = np.zeros(len(p)) if self.deep is None else self.deep(p)
        place = x * np.maximum(widest, 0.0008) / self.strands + 0.35 * np.sin(s * 4 + own) + own  # towards the end the strands run together with the lock
        t = tone + 0.17 * np.clip(top, -0.5, 1) - 0.05

        def hairs(at, seed):  # 0 to 1 for every strand, blended into the next, and each begins and ends somewhere else
            i = np.floor(at)
            r = lambda j, z: np.modf(np.abs(np.sin(j * 12.9898 + z * 4.1 + own * 7.7) * 43758.5453))[0]
            f = at - i
            f = f * f * (3 - 2 * f)
            one = lambda j: (r(j, seed) - 0.5) * np.clip((s - 0.55 * r(j, seed + 1)) / 0.10, 0.25, 1) * np.clip((0.55 + 0.45 * r(j, seed + 2) - s) / 0.10, 0.25, 1)
            return one(i) * (1 - f) + one(i + 1) * f

        t = t + self.clear * (0.34 * hairs(place * 0.45, 1) + 0.36 * hairs(place, 5) + 0.15 * hairs(place * 2.0, 9))
        open_ = getattr(guide, "own", None)
        open_ = guide(p)[1] if open_ is None else open_
        t = t - 0.20 * np.clip(1 - s / 0.18, 0, 1) - 0.24 * lie - 0.18 * np.clip(0.8 - open_, 0, 1)
        mark = np.clip(0.5 + 0.5 * hairs(place, 5), 0, 1) if not self.loose else self.there(place, s, x, own, widest)
        return self.ramp(t), np.zeros(len(p), np.float32), LIGHT["front"], np.c_[0.00020 * hairs(place, 5) + 0.00016 * hairs(place * 0.45, 1), mark]

    def there(self, place, s, x, own, widest):
        """Where there is hair, 0 to 1: every strand begins and ends somewhere else, those at the sides sooner, and thins out to a point."""
        i = np.floor(place)
        r = lambda z: np.modf(np.abs(np.sin(i * 78.233 + z * 3.7 + own * 5.3) * 24634.6345))[0]
        out = np.clip((np.abs(x) - 1 + 0.55 * self.loose) / (0.55 * self.loose), 0, 1)  # 0 inside the lock, 1 at its sides
        last = 1 - self.loose * (0.42 * r(1) ** 1.5 + 0.45 * out * r(2))
        first = 0.35 * out * r(3) - 0.02
        wide = np.clip(np.minimum((last - s) / 0.22, (s - first) / 0.12), 0, 1) * (1 - 0.45 * out * r(4))
        far = (0.62 * wide**0.8 - np.abs(place - i - 0.5)) * self.strands  # metres to the edge of the strand
        return np.where(widest < 0.0007, 1, edge(far, 0.00022))


class Lying:
    """How deep in the hair a point lies: 1 where other locks cover it from outside or close above.

    Artists paint hair darker there, and that is what separates the locks.
    """

    def __init__(self, v, f, centre, start=0.004, reach=0.036, above=(0.6, 1.2, 2.4)):
        from mathutils.bvhtree import BVHTree

        self.tree, self.centre, self.start, self.reach, self.above = BVHTree.FromPolygons(v.tolist(), f.tolist()), centre, start, reach, above

    def __call__(self, q):
        from mathutils import Vector

        out = q - self.centre
        out /= np.linalg.norm(out, axis=1, keepdims=True)
        deep = np.zeros(len(q))
        for up in (0.0, *self.above):
            way = out + np.array([0, 0, up])
            way /= np.linalg.norm(way, axis=1, keepdims=True)
            left = np.flatnonzero(deep == 0)
            at = q[left] + out[left] * self.start
            deep[left] = [self.tree.ray_cast(Vector(a), Vector(d), self.reach)[0] is not None for a, d in zip(at, way[left])]
        return deep

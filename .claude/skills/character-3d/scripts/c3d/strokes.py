"""Paint laid on in strokes, the way an artist covers a form: broad ones first, then smaller ones that follow
the form, then a few crisp accents on ridges and in hollows.

Every stroke has one colour. It comes from a ramp from dark to light, at the value the painter sees at that
place: lighter where the form bulges, darker and warmer where it is hollow. That is true from every side, so it
never fights with the light in the game. Which way a stroke runs comes from the form as well: along a fold, not across.
"""

import numpy as np
from scipy.spatial import cKDTree

from .paint import LIGHT, _noise, _spots
from .pictures import rgb

DRY = np.array([1.35, 1.10, 0.75])  # the ridge of a stroke catches the warm light and dust
WARM = np.array([0.80, 1.08, 1.22])  # skin gets redder where it is dark
LIT = np.array([1.05, 1.0, 0.90])  # and golden, never pink, where it is light


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


class Guide:
    """What a painter sees in a form: where it bulges or is hollow, which way it runs and how open it is.

    Made from the points of the texture themselves. It is handed to every paint of a figure with real light."""

    def __init__(self, p, n, open_=None, reach=0.012, seed=1):
        rng = np.random.default_rng(seed)
        cell = np.floor(p / (reach / 3.5) + rng.random(3)).astype(np.int64)
        i = np.unique(cell, axis=0, return_index=True)[1]
        v, m = p[i], unit(n[i])
        self.p, self.tree, self.reach = v, cKDTree(v), reach
        self.open = np.ones(len(v)) if open_ is None else open_[i]
        d, j = self.tree.query(v, k=min(40, len(v)), distance_upper_bound=reach * 1.8, workers=-1)
        none = ~np.isfinite(d)
        j = np.where(none, np.arange(len(v))[:, None], j)
        e, dn = v[j] - v[:, None], m[j] - m[:, None]
        w = np.exp(-((np.where(none, 0, d) / reach) ** 2) * 1.5) * ~none * ((m[j] * m[:, None]).sum(2) > 0.1)
        many = np.maximum(w.sum(1), 1e-9)
        self.bulge = -(w * (e * m[:, None]).sum(2)).sum(1) / many / reach  # about 0.1 on a clear ridge
        # the way the form runs: along it, the normals change least
        a = unit(np.cross(m, np.where(np.abs(m[:, 2:]) < 0.9, [[0, 0, 1.0]], [[1.0, 0, 0]])))
        b = np.cross(m, a)
        x, y = (dn * a[:, None]).sum(2), (dn * b[:, None]).sum(2)
        xx, yy, xy = ((w * q).sum(1) / many for q in (x * x, y * y, x * y))
        turn = 0.5 * np.arctan2(2 * xy, xx - yy) + np.pi / 2
        self.along = np.cos(turn)[:, None] * a + np.sin(turn)[:, None] * b
        apart = np.sqrt((xx - yy) ** 2 + 4 * xy**2)
        self.sure = np.clip(apart / np.maximum(xx + yy, 1e-6) * 1.6 - 0.4, 0, 1) * np.clip(np.sqrt(xx + yy) / 0.10, 0, 1)
        far, k = self.tree.query(v, k=min(12, len(v)), workers=-1)
        self.bulge = self.bulge[k].mean(1)

    def __call__(self, q):
        """(bulge, how open, way of the form, how clear that way is) at any places."""
        d, j = self.tree.query(q, k=4, workers=-1)
        w = 1 / (d + 1e-4)
        w /= w.sum(1, keepdims=True)
        way = self.along[j] * np.sign((self.along[j] * self.along[j[:, :1]]).sum(2) + 1e-9)[..., None]
        return (self.bulge[j] * w).sum(1), (self.open[j] * w).sum(1), unit((way * w[..., None]).sum(1)), (self.sure[j] * w).sum(1)


class Ramp:
    """Colours from dark to light, blended evenly in between."""

    def __init__(self, colours):
        self.c = np.array([rgb(c) if isinstance(c, str) else c for c in colours], float)

    def __call__(self, t):
        t = np.clip(t, 0, 1) * (len(self.c) - 1)
        i = np.minimum(t.astype(int), len(self.c) - 2)
        k = (t - i)[:, None]
        return self.c[i] * (1 - k) + self.c[i + 1] * k


class Painted:
    """One material laid on in strokes.

    ramp: colours from the darkest to the lightest. long, wide: size of a middle stroke in metres.
    way: direction where the form gives none, one or several to take turns with. follow: how much strokes keep to the form.
    patch: size in metres of an area that is painted in one direction. planes: how much such areas differ in value.
    loose: how far single strokes stray from that direction. bend: how much they curve.
    form: how much lighter ridges and darker hollows are. vary: how much the strokes differ from each other.
    accents: share of places with a crisp thin stroke. tint: colour that hollows lean to, and how much.
    crisp: how much the accents stand out.
    value: a function of (points, normals) that adds to the value, for zones the artist kept light or dark.
    colour: a function of (points, normals) -> colours, instead of the ramp, for skin.
    drift: (colour, share): single strokes lean towards this other colour, up to that share.
    ridge: how much lighter the paint is where it gathers along the side of a stroke.
    torn: how much the edge of a shadow breaks up along the strokes; little on skin, or a nose gets dark dabs.
    bristles: how much the single hairs of the brush show. thick: height of the paint in metres.
    """

    def __init__(
        self,
        ramp,
        long=0.07,
        wide=0.014,
        way=((-0.3, 0, -1),),
        follow=0.8,
        form=1.0,
        vary=0.16,
        accents=0.25,
        bristles=0.10,
        thick=0.00010,
        tint=("#3a1f16", 0.25),
        value=None,
        colour=None,
        middle=0.52,
        soft=0.0006,
        crisp=1.0,
        seed=1,
        drift=None,
        patch=None,
        planes=0.08,
        loose=0.07,
        bend=0.03,
        ridge=0.0,
        torn=1.0,
    ):
        self.ramp, self.long, self.wide, self.way, self.follow, self.form, self.vary = Ramp(ramp), long, wide, way, follow, form, vary
        self.accents, self.bristles, self.thick, self.value, self.colour, self.middle, self.soft, self.crisp, self.seed = accents, bristles, thick, value, colour, middle, soft, crisp, seed
        self.tint, self.lean = np.array(rgb(tint[0]), float), tint[1]
        self.patch, self.planes, self.loose, self.bend, self.ridge = patch or long * 1.6, planes, loose, bend, ridge
        self.torn = torn
        self.drift = drift and (np.array(rgb(drift[0]), float), drift[1])

    def seen(self, q, n, guide):
        """The value a painter gives to these places, 0 dark to 1 light, and the way of the form there."""
        bulge, open_, along, sure = guide(q)
        t = self.middle + self.form * (2.6 * np.clip(bulge, -0.10, 0.10) + 0.30 * (open_ - 0.85)) + 0.10 * _noise(q / (self.long * 2.2))[:, 0]
        if self.value is not None:
            t = t + self.value(q, n)
        return t, bulge, open_, along, sure

    def __call__(self, p, n, guide):
        rng = np.random.default_rng(self.seed)
        p = np.asarray(p, float)
        self.pitch = float(np.median(np.linalg.norm(np.diff(p[:200_000], axis=0), axis=1))) if len(p) > 1 else 0.0  # from one point of the page to the next: a finer line would break into dots
        c = np.zeros((len(p), 3))
        mark, high = np.zeros(len(p)), np.zeros(len(p))
        layers = [  # spacing, length, width (shares of the middle stroke), opacity, share of the places used, kind
            (1.00, 1.30, 2.2, 1.0, 1.0, "ground"),
            (0.95, 1.15, 1.6, 0.90, 1.0, "body"),
            (0.90, 0.95, 1.0, 0.85, 0.55, "body"),
            (0.85, 0.70, 0.70, 0.90, self.accents, "accent"),
            (0.85, 0.60, 0.18, 0.60, self.accents * 0.3, "line"),
        ]
        some = p[:: max(len(p) // 1_500_000, 1)]  # places for strokes snap to points of the page: some of them are enough
        whole, near = np.arange(len(p))[:: max(len(p) // 1_500_000, 1)], cKDTree(some)
        spots = _spots(p, self.patch, rng)  # areas painted in one go
        areas, level = cKDTree(spots), rng.normal(0, self.planes, len(spots))
        turn = rng.integers(0, 1000, len(spots))
        for gap, long, wide, cover, share, kind in layers:
            at = _spots(p, self.wide * gap * (1.6 if kind == "ground" else 1.3), rng)
            at = at[rng.random(len(at)) < share]
            if not len(at):
                continue
            i = whole[near.query(at, workers=-1)[1]]
            at, up = p[i], unit(n[i])
            t, bulge, open_, along, sure = self.seen(at, up, guide)
            area = areas.query(at + rng.normal(0, 0.12 * self.patch, at.shape))[1]
            t = t + level[area]
            if callable(self.way):
                way = self.way(at, up)
            else:
                w = np.atleast_2d(np.array(self.way, float))
                way = w[turn[area] % len(w)]
            way = unit(way - up * (way * up).sum(1, keepdims=True))
            along = along * np.sign((along * way).sum(1) + 1e-9)[:, None]
            m = (sure * self.follow)[:, None]
            way = unit(way * (1 - m) + along * m + rng.normal(0, self.loose, (len(at), 3)))
            way = unit(way - up * (way * up).sum(1, keepdims=True))
            jitter = rng.normal(0, 1, len(at))
            t = t + self.vary * jitter * (0.5 if kind == "ground" else 1.0)
            if kind == "accent":  # light ones on ridges, dark ones in hollows, a few anywhere
                keep = (np.abs(bulge) > 0.018) | (rng.random(len(at)) < 0.12)
                t = t + self.crisp * np.where(bulge > 0.018, 0.26, np.where(bulge < -0.018, -0.24, np.where(jitter > 0, 0.13, -0.08)))
                at, up, t, way, open_ = at[keep], up[keep], t[keep], way[keep], open_[keep]
                if not len(at):
                    continue
            elif kind == "line":
                t = t + self.crisp * np.where(jitter > -0.4, 0.22, -0.20)
            tone = self.ramp(t) if self.colour is None else self.colour(at, up) * np.maximum(1 + (t - self.middle), 0.05)[:, None] ** np.where((t > self.middle)[:, None], LIT, WARM)
            if self.drift:  # another hue of the same lightness
                other = self.drift[0] * (tone.sum(1) / self.drift[0].sum())[:, None]
                tone = tone + (other - tone) * (rng.random(len(at)) ** 1.5 * self.drift[1])[:, None]
            low = np.clip((0.80 - open_) / 0.6, 0, 1)[:, None] * self.lean
            tone = tone * (1 - low) + self.tint * low
            size = np.exp(rng.normal(0, 0.28, (len(at), 2))) * [long * self.long, wide * self.wide]
            self._lay(p, n, at, up, way, tone, size, cover, kind == "ground", c, mark, high, rng)
        return np.clip(c, 0, 255), np.zeros(len(p), np.float32), LIGHT["front"], np.c_[high, np.clip(0.5 + self.torn * mark, 0, 1)]

    def _lay(self, p, n, at, up, way, tone, size, cover, solid, c, mark, high, rng):
        """Lay strokes over what is there. Later numbers lie on top."""
        side = np.cross(up, way)
        skew = rng.uniform(-0.45, 0.45, len(at))  # the brush lands and leaves at an angle
        bend, own, lift = rng.normal(0, self.bend, len(at)) / np.maximum(size[:, 0], 1e-6), rng.random(len(at)) * 97, rng.normal(0, 0.22, len(at))
        tree = cKDTree(at)
        k = min(26, len(at))
        reach = np.quantile(size[:, 0], 0.98) * 0.62
        hair = max(self.wide * 0.085, 0.00055, self.pitch)  # width of one bristle
        blurred = self.pitch > 0.7 * max(self.wide * 0.085, 0.00055)  # one bristle would be one point of the page: a row of teeth
        soft, band = max(self.soft, (1.0 if blurred else 0.5) * self.pitch), max(0.0011, 0.8 * self.pitch)
        size = np.maximum(size, 1.5 * self.pitch)
        for s in range(0, len(p), 150_000):
            q, m = p[s : s + 150_000], n[s : s + 150_000]
            d, j = tree.query(q, k=k, distance_upper_bound=reach, workers=-1)
            d, j = d.reshape(len(q), -1), j.reshape(len(q), -1)
            if solid:  # nothing stays bare
                far = ~np.isfinite(d[:, 0])
                j0 = np.where(far, tree.query(q, workers=-1)[1], np.minimum(j[:, 0], len(at) - 1))
                c[s : s + 150_000] = tone[j0]
            j = np.sort(np.where(np.isfinite(d), j, len(at)), 1)
            for col in range(j.shape[1]):
                on = np.flatnonzero(j[:, col] < len(at))
                if not len(on):
                    break
                i = j[on, col]
                e = q[on] - at[i]
                u, x, off = (e * way[i]).sum(1), (e * side[i]).sum(1), (e * up[i]).sum(1)
                x = x - bend[i] * u * u * 2
                half = size[i, 0] / 2
                lane = np.floor(x / hair)
                r = np.full(len(on), 0.5) if blurred else np.modf(np.abs(np.sin(lane * 12.9898 + own[i] * 7.7) * 43758.5453))[0]
                # every bristle starts and stops a little elsewhere
                a = u / half + (r - 0.5) * 0.12 + skew[i] * x / np.maximum(size[i, 1], 1e-6)
                wide = size[i, 1] / 2 * np.interp(a, [-1, -0.85, -0.3, 0.5, 1], [0.70, 0.95, 1.0, 0.90, 0.45])
                cut = np.clip(0.5 + (wide - np.abs(x)) / (2 * soft), 0, 1) * np.clip((1 - np.abs(a)) / 0.10, 0, 1)
                cut *= ((m[on] * up[i]).sum(1) > 0.25) * (np.abs(off) < half * 0.7)
                dry = np.clip((a - 0.25) / 0.75, 0, 1)  # it runs dry towards its end
                cut = cut * np.where(r < dry * 0.75, 0.30, 1.0) * cover
                hit = cut > 0.004
                if not hit.any():
                    continue
                g, i, r, cut, x, wide = on[hit] + s, i[hit], r[hit], cut[hit], x[hit], wide[hit]
                left = np.clip(1 - (wide - x) / (hair * 1.6), 0, 1)  # paint gathers along one side
                gathered = 0.0 if solid else self.ridge * np.clip(own[i] / 48.5 - 1, 0, 1) * np.clip(1 - np.abs(wide - x - 0.8 * band) / band, 0, 1) * (r > 0.12)  # on half of the strokes
                rim = np.clip(1 - (wide - np.abs(x)) / (hair * 2.2), 0, 1)
                col_ = tone[i] * (1 + self.bristles * (r - 0.5 + 0.9 * left))[:, None] * (1 + np.multiply.outer(gathered * np.ones(len(r)), DRY))
                c[g] += (col_ - c[g]) * cut[:, None]
                mark[g] += (lift[i] + 0.25 * (r - 0.5) - mark[g]) * cut
                high[g] += (self.thick * (0.45 + 0.8 * (r - 0.5) + 0.8 * rim) - high[g]) * cut

"""Paints: each gives colour (0-255) and painted shade for points on a part.

A paint is called with points, normals and the pictures. It returns (rgb, dark, light):
dark is 0..1 where the painter drew a shadow, light is where the painter's sun stood.
"""

import numpy as np
from scipy.spatial import cKDTree

from .pictures import rgb

# the painter's light: upper left of the picture, in front of the figure
LIGHT = {"front": np.array([-0.45, -0.55, 0.70]), "back": np.array([0.45, 0.55, 0.70])}


class Flat:
    def __init__(self, colour, vary=0.0):
        self.colour, self.vary = np.array(rgb(colour), np.float32), vary

    def __call__(self, p, n, pics):
        return np.repeat(self.colour[None], len(p), 0), np.zeros(len(p), np.float32), LIGHT["front"]


class FromPictures:
    """Colour straight from the front and back pictures.

    limit: how far towards the outline the picture is read (0..1). Past that the last colour
    carries on round the side instead of smearing. half: half width at a height, from spread().
    where(p, n) can force the view (1 front, 0 back). at(p) can move the reading point.
    """

    def __init__(self, layer, half=None, centre=0.0, limit=0.93, where=None, at=None, fold=1.0):
        self.layer, self.half, self.centre, self.limit = layer, half, centre, limit
        self.where, self.at, self.fold = where, at, fold

    def __call__(self, p, n, pics):
        front = n[:, 1] < 0 if self.where is None else np.asarray(self.where(p, n)) > 0.5
        x, z = p[:, 0], p[:, 2]
        if self.half is not None:
            c = self.centre(z) if callable(self.centre) else self.centre
            h = self.half(z) * self.limit
            x = c + np.clip(x - c, -h, h)
        if self.at is not None:
            x, z = self.at(p, n, x, z)
        out = np.zeros((len(p), 3), np.float32)
        dark = np.zeros(len(p), np.float32)
        for view, m in (("front", front), ("back", ~front)):
            if m.any():
                px, py = pics.px(x[m], view), pics.py(z[m])
                out[m] = pics.colour(self.layer, view, px, py)
                side = np.clip(np.abs(n[m, 1]) * 2.2 - 0.25, 0, 1)
                dark[m] = pics.dark(self.layer, view, px, py) * side * self.fold
        light = np.where(front[:, None], LIGHT["front"], LIGHT["back"])
        return out, dark, light


class Folds:
    """One colour with drawn folds. The strokes do not darken the colour: they tilt the surface, so they
    show as shadow only where the light would make them so, and move with it.

    where(p) gives two flat coordinates in figure units (for a cloak: along the hem, and down from the
    neck). strokes: ([(a, b), ...], half widths along the line: at the start, any between, at the end).
    depth: how far the surface tilts; 1.5 turns full light into the half tone.
    """

    def __init__(self, colour, where, strokes, depth=1.5, light=(-0.45, -0.3, 0.85)):
        self.colour, self.where, self.strokes, self.depth = np.array(rgb(colour), np.float32), where, strokes, depth
        self.light = np.array(light) / np.linalg.norm(light)

    def __call__(self, p, n, pics):
        a, b = self.where(p)
        dark = np.zeros(len(p), np.float32)
        for line, *wide in self.strokes:
            c = np.asarray(line, float)
            e = np.diff(c, axis=0)
            q = np.c_[a, b][:, None] - c[:-1]
            t = np.clip((q * e).sum(2) / np.maximum((e * e).sum(1), 1e-12), 0, 1)
            d = np.sqrt(((q - e * t[..., None]) ** 2).sum(2))
            k = d.argmin(1)
            along = (k + t[np.arange(len(p)), k]) / len(e)
            half = np.interp(along, np.linspace(0, 1, len(wide)), wide)
            dark = np.maximum(dark, edge(half - d.min(1), 0.0015))
        return np.repeat(self.colour[None], len(p), 0), dark * self.depth, self.light


class ByClump:
    """Every clump gets one clean tone; what lies between them gets the base paint.

    skin: vertices and faces of the fused shape. The tone of each spot is settled there by a vote
    among neighbours, so the borders between tones are smooth and follow the grooves.
    """

    def __init__(self, mass, tones, skin, base=None, reach=0.007):
        v, f = skin
        points, info = mass.lookup()
        seen = cKDTree(v).query(points, workers=-1)[0] < reach  # clump surface that is not buried
        d, i = cKDTree(points[seen]).query(v, workers=-1)
        tone = np.where(d < reach * 1.6, info[seen][i, 3].astype(int) + 1, 0 if base else 1)
        vote = np.eye(len(tones) + 1, dtype=np.float32)[tone]
        k = f.shape[1]
        e = np.concatenate([f[:, [j, (j + 1) % k]] for j in range(k)])
        n = np.maximum(np.bincount(e[:, 0], minlength=len(v)), 1)[:, None]
        for _ in range(16):
            near = np.stack([np.bincount(e[:, 0], vote[e[:, 1], c], len(v)) for c in range(vote.shape[1])], 1)
            vote = 0.5 * vote + 0.5 * near / n
        self.vote, self.tree, self.base = vote, cKDTree(v), base
        self.tones = np.array([(0, 0, 0)] + [rgb(c) for c in tones], np.float32)

    def __call__(self, p, n, pics):
        d, i = self.tree.query(p, k=4, workers=-1)
        w = 1 / (d + 1e-4)
        tone = (self.vote[i] * w[..., None]).sum(1).argmax(1)
        out = self.tones[tone].copy()
        dark = np.zeros(len(p), np.float32)
        light = np.repeat(LIGHT["front"][None], len(p), 0)
        bare = tone == 0
        if self.base is not None and bare.any():
            out[bare], dark[bare], light[bare] = self.base(p[bare], n[bare], pics)
        return out, dark, light


class Over:
    """Lay other paints on top: Over(base, (mask function, paint), ...). mask(p, n) gives 0..1."""

    def __init__(self, base, *layers):
        self.base, self.layers = base, layers

    def __call__(self, p, n, pics):
        c, d, sun, *thick = self.base(p, n, pics)
        sun = np.broadcast_to(sun, p.shape).copy()
        for mask, paint in self.layers:
            m = np.asarray(mask(p, n), np.float32)
            on = m > 0.002
            if on.any():
                c2, d2, l2, *thick2 = paint(p[on], n[on], pics)
                k = m[on][:, None]
                c[on] = c[on] * (1 - k) + c2 * k
                d[on] = d[on] * (1 - k[:, 0]) + d2 * k[:, 0]
                sun[on] = np.where(k > 0.5, l2, sun[on])
                if thick and thick2:
                    thick[0][on] = thick[0][on] * (1 - k) + thick2[0] * k
        return c, d, sun, *thick


def edge(distance, width=0.0007):
    """0..1 from a signed distance (positive inside), with an edge about one texture point wide."""
    return np.clip(0.5 + distance / (2 * width), 0, 1)


def signed(outline, a, b):
    """How far inside a closed outline drawn on any two axes a point lies; negative outside."""
    c = np.asarray(outline, float)
    d = np.roll(c, -1, 0)
    q = np.c_[a, b][:, None]
    e = d - c
    t = np.clip(((q - c) * e).sum(2) / np.maximum((e * e).sum(1), 1e-12), 0, 1)
    far = np.sqrt((((q - c) - e * t[..., None]) ** 2).sum(2)).min(1)
    y = q[..., 1]
    cross = ((c[:, 1] > y) != (d[:, 1] > y)) & (q[..., 0] < e[:, 0] * (y - c[:, 1]) / np.where(e[:, 1] == 0, 1e-12, e[:, 1]) + c[:, 0])
    return np.where(cross.sum(1) % 2 == 1, far, -far)


def inside(outline, a, b, width=0.0007):
    """0..1 for points inside a closed outline, with a crisp edge."""
    return edge(signed(outline, a, b), width)


def stroke(line, a, b, half, width=0.0007):
    """0..1 for points on a drawn line of the given half width, on any two axes."""
    c = np.asarray(line, float)
    e = np.diff(c, axis=0)
    q = np.c_[a, b][:, None] - c[:-1]
    t = np.clip((q * e).sum(2) / np.maximum((e * e).sum(1), 1e-12), 0, 1)
    return edge(half - np.sqrt(((q - e * t[..., None]) ** 2).sum(2)).min(1), width)


class Brushed:
    """One material painted with visible strokes: small changes of colour, never of light.

    tones: colours of the strokes; how often each one is used, with share. long, wide: size of a stroke in
    metres. way: direction of the strokes, one or several to take turns with, or a function of (points, normals).
    patch: size of the places that share a direction. bristle: how ragged the ends of a stroke are, in metres.
    edge: how strongly the rim of a stroke catches a lighter tone, as dry paint does. hairs: how much the
    single hairs of the brush show.
    """

    def __init__(self, tones, long=0.09, wide=0.020, way=((-0.55, 0, -1),), share=None, patch=0.16, bristle=0.012, edge=0.18, hairs=0.05, seed=1):
        from .pictures import rgb

        self.tones = np.array([rgb(c) for c in tones], np.float32)
        self.share = np.cumsum(np.array(share or [1] * len(tones), float) / np.sum(share or [1] * len(tones)))
        self.long, self.wide, self.way, self.patch, self.bristle, self.edge, self.hairs, self.seed = long, wide, way, patch, bristle, edge, hairs, seed

    def __call__(self, p, n, pics=None):
        from scipy.spatial import cKDTree

        rng = np.random.default_rng(self.seed)
        p = np.asarray(p, float)
        # patches: a place with one direction, laid flat round its own middle
        spots = _spots(p, self.patch, rng)
        near = cKDTree(spots).query(p + _noise(p / self.patch * 2) * self.patch * 0.25, workers=-1)[1]
        q = p - spots[near]
        if callable(self.way):
            way = self.way(p, n)
        else:
            ways = np.atleast_2d(np.array(self.way, float))
            way = ways[rng.integers(0, len(ways), len(spots))][near]
        way = way - n * (way * n).sum(1, keepdims=True)
        way /= np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-9)
        side = np.cross(n, way)
        # squeeze space along the stroke: round cells there are long ones here
        along, across = (q * way).sum(1), (q * side).sum(1)
        along = along + self.bristle * (_lines(across / 0.0045, self.seed) - 0.5) + self.long * 0.35 * _noise(p / self.long)[:, 0]
        flat = np.c_[along * self.wide / self.long, across + 0.25 * self.wide * _noise(p / self.long * 1.3)[:, 1], near * 9.0 * self.wide]
        at = _spots(flat, self.wide, rng)
        d, i = cKDTree(at).query(flat, k=2, workers=-1)
        tone = np.searchsorted(self.share, rng.random(len(at)))
        c = self.tones[np.clip(tone, 0, len(self.tones) - 1)][i]
        apart = np.linalg.norm(at[i[:, 0]] - at[i[:, 1]], axis=1)
        k = 0.5 + 0.5 * np.clip((d[:, 1] ** 2 - d[:, 0] ** 2) / (2 * apart) / 0.0010, 0, 1)  # two millimetres from one tone to the next, or the edge turns to steps
        c = c[:, 0] * k[:, None] + c[:, 1] * (1 - k)[:, None]
        rim = np.clip(1 - (d[:, 1] - d[:, 0]) / (0.10 * self.wide), 0, 1) * (rng.random(len(at)) < 0.35)[i[:, 0]] * self.edge
        c = c * (1 + self.hairs * (_lines(across / (0.10 * self.wide) + i[:, 0] * 0.37, self.seed) - 0.5)[:, None] * 2)
        return np.clip(c + (self.tones.max(0) - c) * rim[:, None], 0, 255), np.zeros(len(p), np.float32), LIGHT["front"]


def _spots(p, size, rng):
    """Places scattered evenly over a cloud of points, about one every `size`."""
    cell = np.floor(p / size + rng.random(p.shape[1])).astype(np.int64)
    _, first = np.unique(cell, axis=0, return_index=True)
    return p[first] + (rng.random((len(first), p.shape[1])) - 0.5) * size * 0.9


def _lines(x, seed):
    """0 to 1, another value for every whole number, blended between them."""
    k = np.floor(x)
    r = lambda i: np.modf(np.abs(np.sin(i * 12.9898 + seed * 4.1) * 43758.5453))[0]
    t = x - k
    return r(k) * (1 - t) + r(k + 1) * t


def _noise(p):
    """Soft wobble from -1 to 1 in three directions, from a few waves."""
    x, y, z = np.asarray(p, float).T
    a = np.sin(2.1 * x + 1.3 * y + 0.7) + np.sin(1.7 * y - 2.3 * z + 1.9) + np.sin(2.9 * z + 1.1 * x + 4.2)
    b = np.sin(1.9 * y + 1.5 * z + 2.7) + np.sin(2.3 * x - 1.2 * y + 0.3) + np.sin(2.7 * z - 1.6 * x + 5.1)
    c = np.sin(2.2 * z + 1.4 * x + 3.3) + np.sin(1.8 * y + 2.6 * x + 1.1) + np.sin(2.4 * y - 1.9 * z + 0.2)
    return np.c_[a, b, c] / 3

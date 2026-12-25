"""Shapes worked into a head or a body like clay, so that brow, cheekbone, jaw and nose are really there.

Every stroke is given in millimetres from a middle point: x to either side (both sides alike), y backwards, z up.
Work on the finer version (`finer`), then use the same strokes on the light one.
"""

import bpy
import numpy as np
from scipy.ndimage import map_coordinates
from scipy.spatial import cKDTree

from .clumps import unit
from .shapes import edges, evenly, normals


def finer(v, f, times=2, plain=False):
    """The same shape with four times as many faces, rounded, for every round. The old points come first.
    plain: nothing is rounded, new points lie halfway between old ones. That also spreads other numbers of the points."""
    from .figure import new_object, read

    o = new_object("finer", v, f)
    m = o.modifiers.new("s", "SUBSURF")
    m.levels = m.render_levels = times
    m.subdivision_type = "SIMPLE" if plain else "CATMULL_CLARK"
    m.boundary_smooth = "PRESERVE_CORNERS"
    me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(o)
    o = bpy.data.objects.new("t", me)
    out = read(o)
    bpy.data.objects.remove(o)
    return out


def ease(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


class Clay:
    def __init__(self, middle):
        self.middle, self.strokes = np.asarray(middle, float), []

    def local(self, v):
        """Millimetres from the middle, with x always positive, and which side each point is on."""
        q = (np.asarray(v, float) - self.middle) * 1000
        return np.c_[np.abs(q[:, 0]), q[:, 1:]], np.where(q[:, 0] < 0, -1.0, 1.0)

    def push(self, at, wide, move):
        """Move a soft round spot. move: (outwards, back, up)."""
        at, wide, move = np.array(at, float), np.broadcast_to(np.array(wide, float), 3), np.array(move, float)

        def go(q, n):
            w = np.exp(-(((q - at) / wide) ** 2).sum(1))[:, None]
            return q + w * move * np.c_[np.clip(q[:, 0] / 4, 0, 1), np.ones(len(q)), np.ones(len(q))]

        self.strokes.append(go)
        return self

    def plane(self, at, out, wide, how=0.6, soft=0.6):
        """Flatten towards the plane through `at` that looks `out`: clear planes with an edge where they end."""
        at, out, wide = np.array(at, float), unit(out), np.broadcast_to(np.array(wide, float), 3)

        def go(q, n):
            d = (q - at) @ out
            r = np.sqrt((((q - at - d[:, None] * out) / wide) ** 2).sum(1))
            w = ease((1 - r) / soft) * np.exp(-((d / 18) ** 4))
            return q - (w * how * d)[:, None] * out

        self.strokes.append(go)
        return self

    def ball(self, at, radii, how=1.0, soft=0.25):
        """Fill out towards a ball or an egg: the tip of a nose, a chin."""
        at, radii = np.array(at, float), np.broadcast_to(np.array(radii, float), 3)

        def go(q, n):
            d = (q - at) / radii
            far = np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6)
            x = 1 - far
            lift = np.where(x > soft, x, np.where(x > -soft, (x + soft) ** 2 / (4 * soft), 0))  # it runs softly into the skin around
            return q + d / far * radii * np.minimum(lift, 0.7) * how

        self.strokes.append(go)
        return self

    def ridge(self, line, wide, high, out=None, sharp=0.5):
        """Raise a line, or cut it with a negative height. high: one number or one per point. out: which way, or straight out of the skin."""
        line = np.array(line, float)
        high, out = np.broadcast_to(np.array(high, float), len(line)), None if out is None else unit(out)

        def go(q, n):
            e = np.diff(line, axis=0)
            r = q[:, None] - line[:-1]
            t = np.clip((r * e).sum(2) / (e * e).sum(1), 0, 1)
            d = np.linalg.norm(r - e * t[..., None], axis=2)
            i, a = d.argmin(1), np.arange(len(q))
            x = np.clip(1 - d[a, i] / wide, 0, 1)
            h = (sharp * x + (1 - sharp) * ease(x)) * (high[i] + (high[i + 1] - high[i]) * t[a, i])
            return q + h[:, None] * (n if out is None else out)

        self.strokes.append(go)
        return self

    def __call__(self, v, f):
        q, side = self.local(v)
        n = normals(np.asarray(v, float), f) * np.c_[side, np.ones(len(side)), np.ones(len(side))]
        middle = q[:, 0] < 1e-3
        for go in self.strokes:
            q = go(q, n)
        q[middle, 0] = 0
        return np.c_[q[:, 0] * side, q[:, 1:]] / 1000 + self.middle

    def iron(self, v, f, spots, rounds=30):
        """Smooth only round these places: (at, how wide)."""
        e = edges(f)
        e = np.concatenate([e, e[:, ::-1]])
        many = np.maximum(np.bincount(e[:, 0], minlength=len(v)), 1)[:, None]
        q = self.local(v)[0]
        w = np.max([ease((1 - np.sqrt((((q - at) / np.array(wide, float)) ** 2).sum(1))) / 0.4) for at, wide in spots], axis=0)[:, None] * 0.5
        for _ in range(rounds):
            v = v + (np.stack([np.bincount(e[:, 0], v[e[:, 1], k], len(v)) for k in range(3)], 1) / many - v) * w
        return v


def raised(outline, onto, thick, deep=0.0012, step=2.0, soft=0.45, crown=(0.0, 0.0)):
    """A solid piece with a drawn outline that lies on a surface: eyebrows, lashes, scars, patches, badges.

    outline: points in the picture. onto(points) -> (place on the surface, its normal). thick: how far it
    stands out in the middle. step: distance of the points in the picture. Returns vertices, faces.
    """
    from scipy.spatial import Delaunay

    from .paint import signed

    c = np.asarray(outline, float)
    ring = []
    for a, b in zip(c, np.roll(c, -1, 0)):
        k = max(int(round(np.linalg.norm(b - a) / step)), 1)
        ring += [a + (b - a) * t for t in np.arange(k) / k]
    ring = np.array(ring)
    lo, hi = ring.min(0), ring.max(0)
    x, y = np.meshgrid(np.arange(lo[0], hi[0], step), np.arange(lo[1], hi[1], step))
    x = x + (np.arange(len(x)) % 2)[:, None] * step / 2
    q = np.c_[x.ravel(), y.ravel()]
    q = np.concatenate([ring, q[signed(c, *q.T) > step * 0.55]])
    t = Delaunay(q).simplices
    t = t[signed(c, *q[t].mean(1).T) > 0]
    e1, e2 = q[t[:, 1]] - q[t[:, 0]], q[t[:, 2]] - q[t[:, 0]]
    turn = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
    t = t[np.abs(turn) > 1e-6]
    turn = turn[np.abs(turn) > 1e-6]
    t = np.where(turn[:, None] > 0, t[:, ::-1], t)  # the picture's y runs down: this way round the faces look at the artist
    at, n = onto(q)
    inside = np.maximum(signed(c, *q.T), 0)
    h = thick * (soft + (1 - soft) * np.sqrt(np.clip(inside / max(inside.max(), 1e-9), 0, 1)))
    k, r = len(q), len(ring)
    v = np.concatenate([at + n * h[:, None], at - n * deep])
    i, j = np.arange(r), (np.arange(r) + 1) % r
    tri = np.concatenate([t, t[:, ::-1] + k, np.c_[i, j, j + k], np.c_[i, j + k, i + k]])
    side = tri[2 * len(t) :]
    m = v[side].mean(1) - np.repeat([at.mean(0)], len(side), 0)
    out = np.cross(v[side[:, 1]] - v[side[:, 0]], v[side[:, 2]] - v[side[:, 0]])
    if (out * m).sum() < 0:
        tri[2 * len(t) :] = side[:, ::-1]
    return v, np.c_[tri, tri[:, 2]]


class Relief:
    """Real folds from drawn shadow shapes.

    An artist shows a fold as a dark shape: the side of the fold that turns away from the light. Here
    every such shape becomes a slope that falls away from the light, and the cloth around it rises
    back gently. The result is a height for every place, so light from any side finds real folds.

    shapes: outlines in metres on the flattened cloth as seen from outside, (to the right, up). A shape
    may be (outline, steepness) or (outline, steepness, (right, up)) to say which way it falls.
    steep: 1 is a slope of 45 degrees. reach: how far around a fold the cloth takes to come back to its
    place. most, least: how far it may stand out or sink in. clear: light sees the planes this much
    steeper than the cloth is, so that folds read from afar without bulky cloth.
    """

    def __init__(self, shapes, steep=1.0, reach=0.07, step=0.002, away=(0.75, -0.66), most=0.022, least=None, clear=1.5):
        from .paint import signed

        shapes = [(q, steep, None) if np.ndim(q[0][0]) == 0 else (*q, None)[:3] for q in shapes]
        every = np.concatenate([np.asarray(q[0], float) for q in shapes])
        self.lo, self.step = every.min(0) - 2 * reach, step
        n = np.ceil((every.max(0) + 2 * reach - self.lo) / step).astype(int)
        u, v = self.lo[0] + np.arange(n[0]) * step, self.lo[1] + np.arange(n[1]) * step
        full, cover, owner, way_ = np.zeros(n), np.zeros(n), np.zeros(n, int), np.zeros((len(shapes) + 1, 2))
        away = np.array(away) / np.hypot(*away)
        for k, (outline, how, way) in enumerate(shapes, 1):
            q = np.asarray(outline, float)
            if way is None:  # across the long side of the shape, on the side away from the light
                axis = np.linalg.svd(q - q.mean(0))[2][1]
                way = axis * (np.sign(axis @ away) or 1) * 0.75 + away * 0.25
            way_[k] = np.asarray(way, float) / np.hypot(*way)
            i, j = (np.clip(((q[:, k2].min() - self.lo[k2]) / step - 3, (q[:, k2].max() - self.lo[k2]) / step + 4), 0, n[k2]).astype(int) for k2 in (0, 1))
            here = (slice(*i), slice(*j))
            a, b = np.meshgrid(u[here[0]], v[here[1]], indexing="ij")
            m = np.clip(signed(q, a.ravel(), b.ravel()).reshape(a.shape) / step + 0.5, 0, 1) * how
            wins = m > full[here]
            full[here], owner[here] = np.where(wins, m, full[here]), np.where(wins, k, owner[here])
            cover[here] = np.maximum(cover[here], m / how)
        ku, kv = np.meshgrid(2 * np.pi * np.fft.fftfreq(n[0], step), 2 * np.pi * np.fft.fftfreq(n[1], step), indexing="ij")
        gain, size = np.ones(len(way_)), np.maximum(np.bincount(owner.ravel(), minlength=len(way_)), 1)
        want = np.bincount(owner.ravel(), full.ravel(), len(way_)) / size
        for _ in range(4):  # the cloth around a fold pulls it flat again: press harder until the slope is as asked
            g = -(full * gain[owner])[..., None] * way_[owner]
            h = np.fft.ifft2(-1j * (ku * np.fft.fft2(g[..., 0]) + kv * np.fft.fft2(g[..., 1])) / (ku**2 + kv**2 + 1 / reach**2)).real
            fall = -(np.stack(np.gradient(h, step), -1) * way_[owner]).sum(-1)
            gain *= np.clip(want / np.maximum(np.bincount(owner.ravel(), fall.ravel(), len(way_)) / size, 0.2 * want + 1e-9), 0.5, 2.0)
        low = most if least is None else least
        self.high = np.where(h > 0, most * np.tanh(h / most), low * np.tanh(h / low))
        # what the light sees: one flat plane inside each drawn shape, like the artist's, and the gentle way back around it
        self.side = cover.astype(np.float32)  # soft at the edge, or a slanted fold climbs in steps
        self.slope = -clear * full[..., None] * way_[owner] + (1 - cover[..., None]) * np.stack(np.gradient(self.high, step), -1) * 0.7

    def _read(self, table, u, v):
        return map_coordinates(table, np.stack([(u - self.lo[0]) / self.step, (v - self.lo[1]) / self.step]), order=1, mode="constant")

    def __call__(self, u, v):
        return self._read(self.high, u, v)

    def sides(self, u, v):
        """1 on the side of a fold, where the drawing has a dark shape."""
        return self._read(self.side, u, v)

    def slopes(self, u, v):
        return self._read(self.slope[..., 0], u, v), self._read(self.slope[..., 1], u, v)


def wedge(x0, y0, x1, y1, wide):
    """The shape of a drawn fold in millimetres: a sharp point at the first end, widest near the other, cut off at an angle."""
    a, d = np.array([x0, y0], float), np.array([x1 - x0, y1 - y0], float)
    n = np.array([-d[1], d[0]]) / np.hypot(*d) * wide
    return np.array([a, a + d * 0.62 + n * 0.50, a + d + n * 0.18, a + d * 0.90 - n * 0.50, a + d * 0.45 - n * 0.26]) / 1000


class Folded:
    """What light finds on folded cloth. normals: of the cloth with its folds. tilt: the same for any point of
    the texture, from the plain cloth and the drawn planes, so that every fold keeps its crisp edges, and how
    deep in a fold the point lies (0 to 1)."""

    def __init__(self, v, plain, f, layers):
        self.normals, self.tree, self.layers = normals(v, f), cKDTree(v), layers
        spread, self.plain = evenly(v, plain, f)
        self.close = cKDTree(spread)

    def at(self, q):
        """The normals for these points of the cloth, which may have been cut and numbered anew since."""
        return self.normals[self.tree.query(q, workers=-1)[1]]

    def tilt(self, q, side=1):
        far, j = self.close.query(q, k=8, workers=-1)
        w = 1 / (far + 1e-3) ** 2
        n = unit((self.plain[j] * w[..., None]).sum(1))
        total, deep = np.zeros_like(n), np.zeros(len(n))
        for chart, relief, where in self.layers:
            u, v = chart(q)
            du, dv = np.zeros((len(q), 3)), np.zeros((len(q), 3))
            for k in range(3):
                a, b = chart(q + np.eye(3)[k] * 1e-3)
                du[:, k], dv[:, k] = (a - u) / 1e-3, (b - v) / 1e-3
            hu, hv = relief.slopes(u, v)
            seam = (np.abs(du).max(1) < 9) & (np.abs(dv).max(1) < 9)  # where a chart closes on itself
            w = seam * (1.0 if where is None else where(q, n))
            total += (hu * w)[:, None] * du + (hv * w)[:, None] * dv
            deep = np.maximum(deep, relief.sides(u, v) * np.clip(w * 2, 0, 1))
        return unit(n - (total - n * (total * n).sum(1, keepdims=True))) * side, deep * (1.0 if side > 0 else 0.5)


def folded(v, f, *layers):
    """Cloth with its folds worked in: (points, light) for Figure.add.

    layers: (chart, relief, where): chart(points) -> (right, up) on the flattened cloth, where(points,
    normals) -> how strongly the folds count there, or None for everywhere.
    """
    n = normals(v, f)
    out = np.zeros(len(v))
    for chart, relief, where in layers:
        out += relief(*chart(v)) * (1 if where is None else where(v, n))
    v = v + n * out[:, None]
    return v, Folded(v, n, f, layers)

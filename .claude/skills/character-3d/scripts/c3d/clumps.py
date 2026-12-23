"""Hair, fur and feathers, all made the same way: thick pointed clumps fused into one mass.

Separate thin locks look like leaves. Here every clump is a closed, rounded wedge with its root
sunk into the head, and all of them are fused into one skin, the way a sculptor lays on clay.
The seams between clumps become clean grooves that catch light on their own.
"""

import math

import numpy as np

from .shapes import normals, surface, vec


def unit(v):
    v = np.asarray(v, float)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def gradient(field, p, h=1e-3):
    g = np.stack([field(p + e) - field(p - e) for e in np.eye(3) * h], 1)
    return unit(g)


def on_surface(field, start, direction, reach=0.5, steps=400):
    """Last point along a ray that is still inside the shape."""
    q = np.asarray(start, float) + unit(direction) * np.linspace(0, reach, steps)[:, None]
    inside = np.flatnonzero(field(q) < 0)
    return q[inside[-1]] if len(inside) else q[0]


def clump(path, width, thick, up, belly=0.3, root=0.7, around=16, ridge=0.35, taper=(0.74, 0.40)):
    """One closed wedge along a path. up is the outward direction, per point or one for all.

    width: half width, one number (then belly, root and taper shape it) or one per point of the path.
    belly: where it is widest (0..1). root: width at the root. taper: width at 62% and 82%.
    Returns vertices, faces and per vertex (t along, u across, top) for painting.
    """
    path = np.asarray(path, float)
    n = len(path)
    t = np.linspace(0, 1, n)
    tan = unit(np.gradient(path, axis=0))
    side = unit(np.cross(tan, np.broadcast_to(np.asarray(up, float), path.shape)))
    upv = np.cross(side, tan)
    if np.ndim(width):
        w, width = np.maximum(np.asarray(width, float) / np.max(width), 0) + 0.004, float(np.max(width))
    else:
        w = np.interp(t, [0, belly, 0.62, 0.82, 1], [root, 1, taper[0], taper[1], 0.0]) + 0.004
    a = np.linspace(0, 2 * math.pi, around, endpoint=False)
    c, s = np.cos(a), np.sin(a)
    # rounded on top with a soft ridge, flatter underneath
    top = np.where(s > 0, s * (1 + ridge * np.maximum(1 - np.abs(c) * 1.6, 0)), s * 0.55)
    v = path[:, None] + side[:, None] * (width * w[:, None] * c)[..., None]
    v = v + upv[:, None] * (thick * np.sqrt(w)[:, None] * w[:, None] ** 0.35 * top)[..., None]
    idx = np.arange(n * around).reshape(n, around)
    nxt = np.roll(idx, -1, 1)
    f = np.stack([idx[:-1], nxt[:-1], nxt[1:], idx[1:]], -1).reshape(-1, 4)
    v = v.reshape(-1, 3)
    k = len(v)
    v = np.vstack([v, path[0], path[-1]])
    z = np.zeros(around, int)
    f = np.vstack([f, np.c_[z + k, nxt[0], idx[0], idx[0]], np.c_[z + k + 1, idx[-1], nxt[-1], nxt[-1]]])
    mid = np.repeat(path, around, 0)
    if (normals(v, f)[: len(mid)] * (v[: len(mid)] - mid)).sum() < 0:
        f = f[:, ::-1]
    uv = np.c_[np.repeat(t, around), np.tile(c, n), np.tile(s, n)]
    return v, f, np.vstack([uv, [0, 0, 0], [1, 0, 0]])


def lay(field, root, direction, length, lift=0.02, gravity=0.0, flick=0.0, sweep=0.0, sink=0.012, n=20):
    """Walk a path over the head: follows the surface, rises towards the tip, falls free past the edge.

    lift is how far the tip stands off, gravity how much it turns down on the way,
    flick turns the last third outwards, sweep curves it sideways.
    """
    p = np.asarray(root, float)[None]
    d = unit(direction)
    out = []
    step = length / (n - 1)
    for i in range(n):
        t = i / (n - 1)
        out.append(p[0])
        g = gradient(field, p)[0]
        want = -sink + (lift + sink) * t**1.2
        d = d - g * (d @ g) * (1 - 0.65 * t)  # hug the surface, less so near the tip
        d = unit(d + vec(0, 0, -1) * gravity * 0.16 + np.cross(g, d) * sweep * 0.14)
        d = unit(d + g * flick * max(t - 0.55, 0) * 0.55)
        q = p + d * step
        inside = want + step * 0.2 - field(q)[0]
        if inside > 0 or t < 0.25:
            q = q + gradient(field, q) * min(inside, step * 0.8)
        p = q
    return np.array(out)


def shingles(mass, field, middle, rows, thick=0.018, curl=0.30, flick=0.7):
    """Overlapping rows of locks or feathers round the sides and back of a head, the upper rows on top.

    rows: (height of the roots above the middle, degrees round the head with 0 in front, length, half
    width, how far the tips stand off, tones to take turns with), from the lowest row to the highest.
    """
    for r, (high, angles, long, half, lift, tones) in enumerate(rows):
        for i, a in enumerate(angles):
            u = np.array([math.sin(math.radians(a)), -math.cos(math.radians(a)), 0])
            side = np.sign(u[0]) if abs(u[0]) > 0.2 else (1 if i % 2 else -1)
            root = on_surface(field, np.asarray(middle) + [0, 0, high], u, 0.4)
            way = unit(np.array([0, 0, -1.0]) + np.cross((0, 0, 1), u) * curl * side * (1 if (i + r) % 3 else -0.6))
            line = lay(field, root, way, long * (1 + 0.10 * ((i * 5 + r * 3) % 3 - 1)), lift=lift, gravity=0.35, flick=flick, sweep=-curl * side)
            mass.add(line, half, thick, line - middle, tones[(i + r) % len(tones)], belly=0.34, root=0.85, taper=(0.86, 0.52))


def blown_up(cutout, depth, thick, box, step=0.003, soft=0.022, press=0.45):
    """A solid with exactly the outline of the picture, rounded front and back like a cushion.

    This is how tufts, crests and flying locks get the painter's own outline without tracing:
    cutout comes from Pictures.cutout, depth(x, z) says where the middle of the sheet lies,
    thick is half its thickness and soft how far in from the outline it reaches that.
    """
    far, low = cutout

    def field(p):
        x, z = p[:, 0], p[:, 2]
        q = far(x, z)
        k = np.clip(q / soft, 0, 1)
        t = thick * np.sqrt(np.maximum(1 - (1 - k) ** 2, 0)) * (1 - press * low(x, z))
        return np.maximum(np.abs(p[:, 1] - depth(x, z)) - t, -q)

    return surface(field, *box, step)


def scatter(field, sample, spacing, seed=0, tries=4000):
    """Evenly spread root points: sample(rng) proposes a point on the surface or None."""
    rng = np.random.default_rng(seed)
    pts = []
    for _ in range(tries):
        p = sample(rng)
        if p is None:
            continue
        s = spacing(p) if callable(spacing) else spacing
        if all(np.linalg.norm(p - q) > s for q in pts):
            pts.append(np.asarray(p, float))
    return np.array(pts)


class Mass:
    """Collects clumps, then fuses them with a base shape into one skin."""

    def __init__(self):
        self.items = []

    def add(self, path, width, thick, up, tone=0, **k):
        v, f, uv = clump(path, width, thick, up, **k)
        self.items.append((v, f, uv, tone))

    def braid(self, path, width, thick, up, lobes=8, tone=0, gap=2):
        """A plait down a path: pointed lobes from alternate sides, each tucked under the next.

        width: half the width of the plait. Every lobe lies on a slightly larger one in the darker
        tone `gap`, which draws a line between neighbours the way an artist does.
        """
        path = np.asarray(path, float)
        t = np.linspace(0, 1, len(path))
        on = lambda x: np.array([np.interp(x, t, path[:, i]) for i in range(3)]).T
        up = unit(up)
        side = unit(np.cross(unit(path[-1] - path[0]), up))
        step = 1 / (lobes + 1.6)
        q = np.linspace(0, 1, 14)
        for face in (1, -0.55):  # the back of the plait is flatter
            for k in range(lobes):
                s = 1 if k % 2 else -1
                u = np.linspace(max((k - 0.5) * step, 0), min((k + 2.5) * step, 1), 14)
                across = np.interp(q, [0, 0.35, 1], [0.40, 0.56, -0.14]) * s * width
                out = np.interp(q, [0, 0.4, 0.75, 1], [-1.0, -0.05, 0.22, 0.10]) * thick * face
                line = on(u) + side * across[:, None] + up * out[:, None]
                shape = dict(belly=0.42, root=0.70, taper=(0.90, 0.58))
                self.add(line, width * 0.52, thick * 0.46, up * np.sign(face), gap, **shape)
                self.add(line[1:-1] + up * thick * 0.17 * face, width * 0.42, thick * 0.48, up * np.sign(face), tone, **shape)

    def mirror(self, start=0):
        for v, f, uv, tone in list(self.items[start:]):
            self.items.append((v * vec(-1, 1, 1), f[:, ::-1], uv, tone))

    def mesh(self, extra=()):
        vs, fs, k = [], [], 0
        for v, f in [(i[0], i[1]) for i in self.items] + list(extra):
            f = np.asarray(f)
            f = f if f.shape[1] == 4 else np.c_[f, f[:, 2]]
            vs.append(v)
            fs.append(f + k)
            k += len(v)
        return np.concatenate(vs), np.concatenate(fs)

    def lookup(self):
        """Points on every clump with (id, t, u, tone), to paint the fused skin clump by clump."""
        p = np.concatenate([i[0] for i in self.items])
        info = [np.c_[np.full(len(i[0]), k), i[2][:, :2], np.full(len(i[0]), i[3])] for k, i in enumerate(self.items)]
        return p, np.concatenate(info)

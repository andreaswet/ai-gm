"""Shapes in plain numbers: distance fields, rings along a path, sheets with thickness.

Space: x to the character's left, y backwards, z up. Every function that takes points
takes an (n, 3) array and returns one signed distance per point (negative is inside).
"""

import math

import numpy as np
from scipy import ndimage as nd
from scipy.interpolate import PchipInterpolator
from skimage import measure


def vec(*a):
    return np.array(a, float)


def curve(t, y):
    """A smooth curve through the values y at t that never overshoots."""
    f = PchipInterpolator(np.array(t, float), np.array(y, float), axis=0)
    return lambda q: f(np.clip(q, t[0], t[-1]))


def rot(axis, degrees):
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    m = {"x": [[1, 0, 0], [0, c, -s], [0, s, c]], "y": [[c, 0, s], [0, 1, 0], [-s, 0, c]]}
    return np.array(m.get(axis, [[c, -s, 0], [s, c, 0], [0, 0, 1]]), float)


# --- distance fields -------------------------------------------------------------------


def smin(a, b, k):
    """Union of two fields with a soft seam of width k."""
    return np.minimum(a, b) - np.maximum(k - np.abs(a - b), 0) ** 2 / (4 * k)


def smax(a, b, k):
    """Cut or intersection with a soft edge of width k."""
    return -smin(-a, -b, k)


def ellipsoid(p, centre, radii, turn=None):
    q = p - np.asarray(centre, float)
    q = q @ turn if turn is not None else q
    r = np.asarray(radii, float)
    k0 = np.linalg.norm(q / r, axis=1)
    k1 = np.linalg.norm(q / r**2, axis=1)
    return np.where(k0 < 1e-6, -r.min(), k0 * (k0 - 1) / np.maximum(k1, 1e-9))


def capsule(p, a, b, ra, rb=None):
    a, b = np.asarray(a, float), np.asarray(b, float)
    rb = ra if rb is None else rb
    d = b - a
    t = np.clip(((p - a) @ d) / max(d @ d, 1e-12), 0, 1)
    return np.linalg.norm(p - a - t[:, None] * d, axis=1) - (ra + (rb - ra) * t)


def chain(p, points, radii, k=0.0):
    """Capsules end to end: fingers, brows, limbs."""
    out = None
    for i in range(len(points) - 1):
        d = capsule(p, points[i], points[i + 1], radii[i], radii[i + 1])
        out = d if out is None else (smin(out, d, k) if k else np.minimum(out, d))
    return out


def box(p, centre, half, radius=0.0, turn=None):
    q = p - np.asarray(centre, float)
    q = q @ turn if turn is not None else q
    d = np.abs(q) - (np.asarray(half, float) - radius)
    return np.linalg.norm(np.maximum(d, 0), axis=1) + np.minimum(d.max(1), 0) - radius


def surface(field, lo, hi, step):
    """Turn a distance field into a triangle mesh (vertices, faces), faces outward."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    n = np.ceil((hi - lo) / step).astype(int) + 1
    ax = [lo[i] + step * np.arange(n[i]) for i in range(3)]
    grid = np.empty(n, np.float32)
    for i in range(0, n[0], 32):
        g = np.stack(np.meshgrid(ax[0][i : i + 32], ax[1], ax[2], indexing="ij"), -1)
        grid[i : i + 32] = field(g.reshape(-1, 3)).reshape(g.shape[:3])
    for a in range(3):  # close anything that runs out of the box
        for e in (0, -1):
            s = [slice(None)] * 3
            s[a] = e
            grid[tuple(s)] = np.maximum(grid[tuple(s)], step * 0.5)
    v, f, _, _ = measure.marching_cubes(grid, 0.0, spacing=(step,) * 3, gradient_direction="ascent")
    return v + lo, outward(v, f)


# --- meshes ----------------------------------------------------------------------------


def tris(f):
    f = np.asarray(f)
    return f if f.shape[1] == 3 else np.concatenate([f[:, [0, 1, 2]], f[:, [0, 2, 3]]])


def normals(v, f):
    t = tris(f)
    n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    out = np.zeros_like(v)
    for i in range(3):
        np.add.at(out, t[:, i], n)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


def outward(v, f):
    """Faces of a closed shape, turned so that they look out."""
    t = tris(f)
    o = v - v.mean(0)
    volume = np.einsum("ij,ij->i", o[t[:, 0]], np.cross(o[t[:, 1]], o[t[:, 2]])).sum()
    return f if volume > 0 else f[:, ::-1]


def edges(f):
    """Every edge once, as pairs of points."""
    f = np.asarray(f)
    e = np.concatenate([f[:, [i, (i + 1) % f.shape[1]]] for i in range(f.shape[1])])
    return np.unique(np.sort(e[e[:, 0] != e[:, 1]], 1), axis=0)


def smooth(v, f, rounds=2, amount=0.5):
    """Taubin smoothing: takes the stair steps out without shrinking the shape."""
    k = f.shape[1]
    e = np.concatenate([f[:, [i, (i + 1) % k]] for i in range(k)])
    e = np.concatenate([e, e[:, ::-1]])
    n = np.maximum(np.bincount(e[:, 0], minlength=len(v)), 1)[:, None]
    for _ in range(rounds):
        for s in (amount, -amount * 1.04):
            a = np.stack([np.bincount(e[:, 0], v[e[:, 1], i], len(v)) for i in range(3)], 1)
            v = v + s * (a / n - v)
    return v


def largest_piece(v, f):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]]])
    g = coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (len(v), len(v)))
    lab = connected_components(g, False)[1]
    keep = lab == np.bincount(lab).argmax()
    index = np.cumsum(keep) - 1
    return v[keep], index[f[keep[f[:, 0]]]]


def grid_faces(rows, cols, closed=False):
    a = np.arange(rows * cols).reshape(rows, cols)
    b = np.roll(a, -1, 1) if closed else a[:, 1:]
    a = a if closed else a[:, :-1]
    return np.stack([a[:-1], b[:-1], b[1:], a[1:]], -1).reshape(-1, 4)


def loft(centre, width, front, back, n=2.4, around=48, along=40, tilt=None, caps=True):
    """Rings along a path from t=0 to 1: sleeves, trouser legs, bodies, belts.

    centre(t) gives a point, width(t) the half width, front(t) and back(t) the depth each way,
    tilt(t) leans the ring in the picture plane. n above 2 makes the ring boxier.
    Returns vertices, faces and natural uv (around, along).
    """
    th = np.linspace(0, 2 * math.pi, around, endpoint=False) + math.pi / 2  # seam at the back
    c, s = np.cos(th), np.sin(th)
    rows = []
    for t in np.linspace(0, 1, along):
        e = 2 / (n(t) if callable(n) else n)
        x = float(width(t)) * np.sign(c) * np.abs(c) ** e
        y = np.where(s < 0, float(front(t)), float(back(t))) * np.sign(s) * np.abs(s) ** e
        a = 0.0 if tilt is None else float(tilt(t))
        o = np.asarray(centre(t), float)
        rows.append(np.c_[o[0] + x * math.cos(a), o[1] + y, o[2] + x * math.sin(a)])
    v = np.concatenate(rows)
    f = grid_faces(along, around, closed=True)
    if caps:
        k = len(v)
        v = np.vstack([v, rows[0].mean(0), rows[-1].mean(0)])
        i = np.arange(around)
        j = (i + 1) % around
        last = (along - 1) * around
        f = np.vstack([f, np.c_[i * 0 + k, j, i, i], np.c_[i * 0 + k + 1, last + i, last + j, last + j]])
    n_ = normals(v, f)
    return v, (f if (n_ * (v - v.mean(0))).sum() > 0 else f[:, ::-1])


def thicken(v, f, rows, cols, thickness, closed=False):
    """Give an open sheet (rows x cols points) a real thickness with closed edges.

    Returns vertices, faces and a 0/1 flag per vertex: 1 on the inside (the lining).
    """
    n = normals(v, f)
    k = len(v)
    th = np.broadcast_to(np.asarray(thickness, float), k)[:, None]
    w = np.vstack([v, v - n * th])
    idx = np.arange(k).reshape(rows, cols)
    edge = {}
    for q in f:
        for a, b in zip(q, np.roll(q, -1)):
            if a != b:
                edge[(a, b)] = 1
    rim = [(b, a, a + k, b + k) for (a, b) in edge if (b, a) not in edge]
    del idx
    back = np.c_[f[:, :1], f[:, :0:-1]] + k  # starts at the same corner, so that a bent face is split the same way on both sides
    return w, np.vstack([f, back, np.array(rim)]), np.r_[np.zeros(k), np.ones(k)]


def facing(v, f, centre):
    """Turn a sheet so that it faces away from a point."""
    out = (normals(v, f) * (v - np.asarray(centre, float))).sum() > 0
    return f if out else f[:, ::-1]


def tube(path, radii, around=12, up=(0, 0, 1), closed=False):
    """A cord or band along a path. radii is one number, (side, up) or one pair per point."""
    path = np.asarray(path, float)
    n = len(path)
    r = np.broadcast_to(np.asarray(radii, float), (n, 2)) if np.ndim(radii) else np.full((n, 2), radii)
    if closed:
        tan = np.roll(path, -1, 0) - np.roll(path, 1, 0)
    else:
        tan = np.gradient(path, axis=0)
    tan /= np.linalg.norm(tan, axis=1, keepdims=True)
    side = np.cross(tan, np.broadcast_to(np.asarray(up, float), path.shape))
    side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-9)
    upv = np.cross(side, tan)
    a = np.linspace(0, 2 * math.pi, around, endpoint=False)
    v = path[:, None] + side[:, None] * (r[:, :1] * np.cos(a))[..., None] + upv[:, None] * (r[:, 1:] * np.sin(a))[..., None]
    f = grid_faces(n, around, closed=True)
    if closed:
        last = np.arange((n - 1) * around, n * around)
        f = np.vstack([f, np.c_[last, np.roll(last, -1), np.roll(np.arange(around), -1), np.arange(around)]])
    v = v.reshape(-1, 3)
    if not closed:
        k = len(v)
        v = np.vstack([v, path[0], path[-1]])
        i = np.arange(around)
        j = (i + 1) % around
        e = (n - 1) * around
        f = np.vstack([f, np.c_[i * 0 + k, j, i, i], np.c_[i * 0 + k + 1, e + i, e + j, e + j]])
    centre = np.repeat(path, around, 0)
    good = (normals(v, f)[: len(centre)] * (v[: len(centre)] - centre)).sum() > 0
    return v, (f if good else f[:, ::-1])


def spread(v, bins=60, centre=0.0):
    """Half width of a part at every height, used to keep pictures from smearing on the sides."""
    z = v[:, 2]
    b = np.linspace(z.min(), z.max(), bins + 1)
    i = np.clip(np.digitize(z, b) - 1, 0, bins - 1)
    w = np.zeros(bins)
    np.maximum.at(w, i, np.abs(v[:, 0] - centre))
    ok = np.flatnonzero(w > 0)
    w = nd.gaussian_filter1d(np.interp(np.arange(bins), ok, w[ok]), 1.5)
    m = (b[:-1] + b[1:]) / 2
    return lambda q: np.interp(q, m, w) * 1.02


def shorter(v, f, most, near=None):
    """The same surface, but no edge is longer than this. near: for points, whether that matters there."""
    v, f = np.asarray(v, float), tris(f)
    f = f[(f != np.roll(f, 1, 1)).all(1)]  # a list of four-sided faces may hold triangles that name a point twice
    for _ in range(8):
        pairs, j = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0, return_inverse=True)
        half = v[pairs].mean(1)
        go = np.linalg.norm(v[pairs[:, 0]] - v[pairs[:, 1]], axis=1) > most
        if near is not None:
            go[go] = near(half[go])
        if not go.any():
            break
        new = np.full(len(pairs), -1)
        new[go] = len(v) + np.arange(go.sum())
        v, new = np.concatenate([v, half[go]]), new[j.reshape(3, -1)].T  # one column for each edge of a face, -1 where it stays whole
        cut = (new >= 0).sum(1)
        a, b, c, x, y, z = *f[cut == 3].T, *new[cut == 3].T
        out = [f[cut == 0], np.c_[a, x, z], np.c_[x, b, y], np.c_[z, y, c], np.c_[x, y, z]]
        for r in range(3):
            q, m = np.roll(f, -r, 1), np.roll(new, -r, 1)
            a, b, c, x = *q[(cut == 1) & (m[:, 0] >= 0)].T, m[(cut == 1) & (m[:, 0] >= 0), 0]
            out += [np.c_[a, x, c], np.c_[x, b, c]]
            k = (cut == 2) & (m[:, 2] < 0)
            a, b, c, x, y = *q[k].T, *m[k, :2].T
            out += [np.c_[x, b, y], np.c_[a, x, y], np.c_[a, y, c]]
        f = np.concatenate(out)
    return v, f


def evenly(v, n, f, most=400_000):
    """Points and normals spread evenly over a surface. A cloth whose rows lie further apart than its columns would
    otherwise be read row by row, and every fold in it would turn into a row of beads."""
    tri = np.concatenate([f[:, [0, i, i + 1]] for i in range(1, f.shape[1] - 1)])
    p, m = np.asarray(v, float)[tri], np.asarray(n, float)[tri]
    size = lambda p: np.linalg.norm(np.roll(p, -1, 1) - p, axis=2)
    least = size(p)
    near = max(1.5 * np.median(least.min(1)), 0.0012)
    pts, nrm = [np.asarray(v, float)], [np.asarray(n, float)]
    while len(p) and sum(map(len, pts)) < most:
        a = size(p)
        k, r = a.argmax(1), np.arange(len(p))
        go = a[r, k] > near
        p, m, k, r = p[go], m[go], k[go], np.arange(go.sum())
        half, turn = (p[r, k] + p[r, (k + 1) % 3]) / 2, (m[r, k] + m[r, (k + 1) % 3]) / 2
        pts.append(half)
        nrm.append(turn)
        one, two, m1, m2 = p.copy(), p.copy(), m.copy(), m.copy()
        one[r, k], m1[r, k], two[r, (k + 1) % 3], m2[r, (k + 1) % 3] = half, turn, half, turn
        p, m = np.concatenate([one, two]), np.concatenate([m1, m2])
    p, m = np.concatenate(pts), np.concatenate(nrm)
    one = np.unique(np.round(p * 1e5).astype(np.int64), axis=0, return_index=True)[1] if len(p) > len(v) else slice(None)
    return p[one], m[one] / np.maximum(np.linalg.norm(m[one], axis=1, keepdims=True), 1e-12)

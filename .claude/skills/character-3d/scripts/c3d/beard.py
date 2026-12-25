"""Hair that grows all over a part of the skin: beards, moustaches, sideburns, fur.

Locks planted along the lines of one picture leave bare skin wherever that picture sees the face at a slant, and beside the
border to the next picture. So the roots are spread over the skin itself, evenly and on all sides. Only the direction comes
from the pictures: every one tells it where it sees the skin well, and in between, such as under the chin, it runs on evenly.
"""

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.sparse import coo_matrix, diags
from scipy.spatial import cKDTree

from . import figure
from .clumps import gradient, unit
from .locks import Locks, resampled
from .shapes import normals, tris

WIDER = 1.4  # in the light copy: fewer locks, and wider ones, so that they still cover the skin


def seen(project, q, n, mirrored=False):
    """How a picture sees the skin at q: (places in it, the two ways along the skin, what these are in the picture, how squarely
    it looks at it, 0 to 1). mirrored: the picture stands for the other side of the body too."""
    side = np.where(q[:, :1] > 0, -1.0, 1.0) if mirrored else np.ones((len(q), 1))
    flip = lambda p: p * np.c_[side, side * 0 + 1, side * 0 + 1]
    a = unit(np.cross(n, np.where(np.abs(n[:, 2:]) < 0.9, [[0.0, 0, 1]], [[0.0, 1, 0]])))
    b = np.cross(n, a)
    at, h = project(flip(q)), 5e-4
    to = np.stack([(project(flip(q + k * h)) - project(flip(q - k * h))) / (2 * h) for k in (a, b)], 2)
    turn = -np.linalg.det(to) * side[:, 0]  # a picture counts its rows downwards
    scale = np.linalg.norm(to, axis=(1, 2)) ** 2
    return at, (a, b), to, np.clip(2 * turn / np.maximum(scale, 1e-9), -1, 1)


def drawn(project, hairs, towards, q, n, mirrored=False, clear=(0.45, 0.85)):
    """What a picture says about the hair on the skin at q: (directions along the skin, how sure, how light it is there).
    hairs: a likeness.Hairs. towards(places in the picture): which of the two ways along a hair is outwards."""
    at, (a, b), to, facing = seen(project, q, n, mirrored)
    way, there, light = hairs.at(at)
    way = way * np.sign((way * towards(at)).sum(1, keepdims=True) + 1e-9)
    det = np.linalg.det(to)
    det = np.where(np.abs(det) < 1e-3 * np.linalg.norm(to, axis=(1, 2)) ** 2, np.inf, det)
    c = np.stack([to[:, 1, 1] * way[:, 0] - to[:, 0, 1] * way[:, 1], to[:, 0, 0] * way[:, 1] - to[:, 1, 0] * way[:, 0]], 1) / det[:, None]
    x = np.clip((facing - clear[0]) / (clear[1] - clear[0]), 0, 1)
    return unit(a * c[:, :1] + b * c[:, 1:] + 1e-12), x * x * (3 - 2 * x) * there, light


class Flow:
    """Which way hair lies on the skin. v, f: the skin where it grows. says: [(directions, how sure)] for each of its points;
    towards: a direction for places nobody knows anything about. rounds: how far what is known spreads into the rest."""

    def __init__(self, v, f, n, says, towards, rounds=60):
        along = lambda d: unit(d - n * (d * n).sum(1, keepdims=True))
        known = sum(along(d) * w[:, None] for d, w in says) + 0.03 * along(towards)
        sure = sum((w for _, w in says), np.full(len(v), 0.03))
        t = tris(f)
        e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
        e = np.concatenate([e, e[:, ::-1]])
        near = coo_matrix((np.ones(len(e)), e.T), (len(v), len(v))).tocsr()
        near = diags(1 / np.maximum(np.asarray(near.sum(1)).ravel(), 1)) @ near
        way = along(known / sure[:, None])
        for _ in range(rounds):
            way = along(known + 1.5 * (near @ way))
        self.tree, self.v, self.n, self.way, self.f = cKDTree(v), v, n, way, t

    def __call__(self, q):
        d, i = self.tree.query(q, k=4)
        w = 1 / (d + 1e-4)
        return unit((self.way[i] * w[..., None]).sum(1))

    def torn(self, wide=0.006):
        """For each of its points, 0 to 1: does the hair around it part or swirl? There the locks run away from each other and
        leave bare skin, so it wants an undercoat that runs across them."""
        d, i = self.tree.query(self.v, k=24)
        w = (d < wide)[..., None]
        return np.clip(8 * (1 - np.linalg.norm((self.way[i] * w).sum(1) / w.sum(1), axis=1)) - 0.4, 0, 1)

    def roots(self, gap, rng, where=None):
        """Places spread evenly over the skin, none closer together than gap. where: for each of its points how likely one is kept."""
        gap = gap * (WIDER if figure.LIGHT else 1)
        a, b, c = (self.v[self.f[:, k]] for k in range(3))
        big = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
        i = rng.choice(len(self.f), int(9 * big.sum() / gap**2) + 1, p=big / big.sum())
        s, t = np.sqrt(rng.random(len(i))), rng.random(len(i))
        k = np.c_[1 - s, s * (1 - t), s * t][..., None]
        q = (self.v[self.f[i]] * k).sum(1)
        if where is not None:
            keep = rng.random(len(q)) < (where[self.f[i]] * k[..., 0]).sum(1)
            q = q[keep]
        left = np.ones(len(q), bool)
        for j, others in enumerate(cKDTree(q).query_ball_point(q, gap)):
            if left[j]:
                left[others] = False
                left[j] = True
        return q[left]


def crossing(inside):
    """Where each row of numbers first falls below 0, as a share of its length, between two points if need be; 1 where it never does."""
    n, rows = inside.shape[1], np.arange(len(inside))
    out = inside < 0
    first = np.maximum(out.argmax(1), 1)
    a, b = inside[rows, first - 1], inside[rows, first]
    at = (first - 1 + a / np.where(a > b, a - b, 1)) / (n - 1)
    return np.where(out[:, 0], 0, np.where(out.any(1), at, 1))


def grown(flow, field, roots, long, half, lift, tone, rng, n=9, thick=0.26, wander=0.25, shape=None, free=None, within=None, under=False, sides=4):
    """Locks that start at the roots and lie along the flow over the surface of a field.

    long, half: length and half width in metres of each. lift: metres above the field at root and tip. tone: of each lock.
    wander: how much neighbours differ in direction. shape(lines, rng): bends them at the end. free(points): 0 to 1, how far a
    place is beyond the end of the body, where a hair goes on as it went and no longer follows the surface.
    within(points): how far inside the edge of the hair a place is, plus how far a lock may hang over it; it ends where that is 0.
    under: flat and broad ones that only close the gaps and stay below the others. sides: 3 is enough for a single hair."""
    thick, root = (0.12, 0.6) if under else (thick, 0.25)
    if figure.LIGHT:  # with few points a lock cuts corners, so the layers need more room
        half, lift = half * WIDER * 1.12, (lift[0] + (-0.0006 if under else 0.0005), lift[1] + (-0.0006 if under else 0.0008))
    long, half, tone = (np.broadcast_to(np.asarray(k, float), len(roots)) for k in (long, half, tone))
    t, q = np.linspace(0, 1, n), roots.copy()
    turn, way = rng.normal(0, wander, (len(q), 1)), flow(q)
    ends = np.array([lift[0] + (lift[1] - lift[0]) * k**0.8 for k in t]) * rng.uniform(0.7, 1.3, (len(q), 1))
    ups, lines = [], []
    for c in range(n):
        up = gradient(field, q)
        loose = np.zeros(len(q)) if free is None else free(q)
        q = q - up * ((field(q) - ends[:, c]) * (1 - loose))[:, None]
        lines.append(q)
        ups.append(up)
        near = flow(q)
        near = unit(near + np.cross(up, near) * turn * np.cos(2.5 * t[c]))
        way = unit(way * (0.35 + 0.65 * loose)[:, None] + near * (0.65 * (1 - loose))[:, None])
        q = q + way * (long / (n - 1))[:, None]
    lines, ups = gaussian_filter1d(np.stack(lines, 1), n / 9, axis=1, mode="nearest"), gaussian_filter1d(np.stack(ups, 1), n / 9, axis=1, mode="nearest")
    if shape is not None:
        lines = shape(lines, rng)
    if within is not None:
        stop = crossing(within(lines.reshape(-1, 3)).reshape(len(lines), n))
        keep = stop > 0.1  # what is left of a lock that starts at the edge is only a crumb
        lines, ups, half, tone, stop = (k[keep] for k in (lines, ups, half, tone, stop))
        lines, ups = (np.array([resampled(k, t, t * s) for k, s in zip(what, stop)]).reshape(-1, n, 3) for what in (lines, ups))
    out = Locks(around=sides, along=n, ridge=0.2, bend=0.05)
    for line, up, wide, own in zip(lines, ups, half, tone):
        w = wide * np.interp(t, [0, 0.2, 0.5, 0.8, 1], [root, 0.85, 1.0, 0.62, 0.02])
        out.add(line, w, thick * w + 0.0003, unit(up), own, (2, 0.12, rng.uniform(-1, 1)))
    return out


def skin_of(v, f, field, grows, reach=0.0):
    """The part of a surface where hair grows: (points, faces, normals, how far inside its edge)."""
    inside = grows(v)
    f = tris(f)
    f = f[(inside > -reach)[f].all(1)]
    used, f = np.unique(f, return_inverse=True)
    f = f.reshape(-1, 3)
    n = gradient(field, v[used])
    if (normals(v[used], f) * n).sum() < 0:
        f = f[:, ::-1]
    return v[used], f, n, inside[used]

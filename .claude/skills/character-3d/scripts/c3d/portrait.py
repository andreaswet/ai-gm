"""Fit a human head to a drawn face, and read the drawing back onto it.

Give the picture positions of eyes, nose, mouth, chin and ears. The fit finds how the drawn head is
turned and which mix of face shapes matches it, then bends the last few millimetres so that every
landmark lands exactly. After that a point in the picture and a point on the head are the same
thing: brows, lashes and hair can be traced on the picture and land where the artist put them.
"""

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import cKDTree

from .people import Person, delta
from .shapes import normals

# landmark -> point of the base head. L is the character's own left. Eyes: outer, inner, upper, lower.
POINTS = {
    "eye.outer.L": 6802,
    "eye.inner.L": 6851,
    "eye.upper.L": 6787,
    "eye.lower.L": 6828,
    "eye.outer.R": 18,
    "eye.inner.R": 67,
    "eye.upper.R": 3,
    "eye.lower.R": 44,
    "tip": 5134,
    "nose.base": 343,
    "wing.L": 7098,
    "wing.R": 336,
    "mouth.L": 7186,
    "mouth.R": 426,
    "mouth": 493,
    "lip": 5337,
    "chin": 780,
    "ear.top.L": 12012,
    "ear.low.L": 12358,
    "ear.top.R": 5413,
    "ear.low.R": 5761,
    "jaw.L": 11849,
    "jaw.R": 5240,
}
PAIRS = (
    [
        (n + "-decr", n + "-incr")
        for n in (
            "nose-scale-vert",
            "nose-scale-horiz",
            "nose-point-width",
            "nose-scale-depth",
            "nose-width3",
            "nose-volume",
            "mouth-scale-horiz",
            "mouth-scale-vert",
            "mouth-lowerlip-height",
            "mouth-upperlip-height",
            "chin-height",
            "chin-width",
            "chin-jaw-drop",
            "chin-prominent",
            "chin-bones",
            "chin-prognathism",
            "eye-scale",
            "eye-height2",
            "head-scale-vert",
            "head-scale-horiz",
            "forehead-scale-vert",
            "cheek-bones",
            "cheek-volume",
            "ear-scale",
            "head-fat",
            "head-age",
            "ear-wing",
        )
    ]
    + [(n + "-down", n + "-up") for n in ("nose-trans", "nose-base", "nose-point", "mouth-trans", "eye-trans", "eye-corner1", "eye-corner2", "mouth-angles", "ear-trans")]
    + [("eye-trans-in", "eye-trans-out")]
)
SINGLE = ["head-square", "head-rectangular", "head-oval", "head-diamond", "head-triangular", "head-invertedtriangular", "head-round", "chin-triangle"]
UNSEEN = {"nose-scale-depth": 3.0, "chin-prominent": 2.0, "chin-prognathism": 2.5, "nose-point-": 1.6}  # depth hardly shows in one picture: change it less
HIGH = 0.150  # from the brow to the chin, in metres
LOOSE = {"ear": 0.5, "jaw": 0.4, "tip": 0.7, "wing": 0.8, "lip": 0.7}  # hair and drawing style make these less sure


def turn(a):
    (cx, cy, cz), (sx, sy, sz) = np.cos(a), np.sin(a)
    return np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) @ np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])


class Face:
    """marks: {landmark: (px, py)}. base: the body mix to start from. keep: how strongly to stay near it."""

    def __init__(self, marks, base, keep=1.1, bend=0.022):
        ids = [POINTS[k] for k in marks]
        goal = np.array(list(marks.values()), float)
        w = np.array([next((x for n, x in LOOSE.items() if k.startswith(n)), 1.0) for k in marks])
        p = Person(base)
        start = p.v[ids]
        self.centre = start.mean(0)

        def moved(n):
            o = np.zeros((len(p.v), 3))
            i, d = delta(n)
            o[i] = d
            return o[ids]

        low = np.array([moved(a) for a, _ in PAIRS])
        high = np.array([moved(b) for _, b in PAIRS])
        one = np.array([moved(a) for a in SINGLE])
        n = len(PAIRS)

        def shape(u):
            a, b = u[:n], u[n:]
            return start + np.tensordot(np.maximum(-a, 0), low, 1) + np.tensordot(np.maximum(a, 0), high, 1) + np.tensordot(b, one, 1)

        size = np.ptp(goal[:, 1]) / 160  # errors count relative to the size of the face in the picture
        firm = np.array([next((x for u, x in UNSEEN.items() if a.startswith(u)), 1.0) for a in [a for a, _ in PAIRS] + SINGLE]) * keep

        def error(x):
            self.pose = x[:7]
            e = (self.project(shape(x[7:])) - goal) * w[:, None]
            return np.r_[e.ravel() / (1.5 * size), x[7:] * firm]

        k = n + len(SINGLE)
        px = np.ptp(goal[:, 1]) / np.ptp(start[:, 2]) / 1000
        mid = goal.mean(0)
        x0 = np.r_[-0.05, 0.02, 0.02, px, mid, 2.0, np.zeros(k)]
        lo = np.r_[-1, -1, -1, px * 0.4, mid - 200, 1.2, -np.ones(n), np.full(len(SINGLE), -1e-9)]
        hi = np.r_[1, 1, 1, px * 2.5, mid + 200, 6, np.ones(k)]
        # find how the head is turned first, from several guesses, so that the face shapes never have to make up for it
        still = lambda a: error(np.r_[a, np.zeros(k)])
        x0[:7] = min((least_squares(still, np.r_[a, b, 0, x0[3:7]], bounds=(lo[:7], hi[:7])) for a in (-0.35, 0, 0.35) for b in (-0.5, 0, 0.5)), key=lambda q: q.cost).x
        r = least_squares(error, np.clip(x0, lo + 1e-6, hi - 1e-6), bounds=(lo, hi))
        self.pose, u = r.x[:7], r.x[7:]
        mix = dict(base)
        for (a, b), x in zip(PAIRS, u):
            if abs(x) > 0.03:
                mix[a if x < 0 else b] = abs(float(x))
        mix.update({a: float(x) for a, x in zip(SINGLE, u[n:]) if x > 0.03})
        self.mix, self.person = mix, Person(mix)
        v = self.person.v
        miss = goal - self.project(v[ids])
        self.error = float(np.hypot(*miss.T).mean() / (self.pose[3] * 1000 * HIGH / 160))  # in 1/160 of the height of the face
        # bend the rest into place, ears and jaw only halfway
        r_ = (v[ids] - self.centre) @ turn(self.pose[:3]).T
        s = self.pose[3] * 1000 / (1 + r_[:, 1] / self.pose[6])
        push = np.c_[miss[:, 0] / s, np.zeros(len(ids)), -miss[:, 1] / s] @ turn(self.pose[:3]) * w[:, None] ** 2
        kernel = lambda a, b: np.exp(-((a[:, None] - b[None]) ** 2).sum(2) / (2 * bend**2))
        c = np.linalg.solve(kernel(v[ids], v[ids]) + 0.05 * np.eye(len(ids)), push)
        near = np.flatnonzero(v[:, 2] > self.person.joint["neck01"][2])
        v[near] += kernel(v[near], v[ids]) @ c

    def project(self, p):
        """Points on the head -> picture points."""
        a = self.pose
        r = (np.asarray(p, float) - self.centre) @ turn(a[:3]).T
        k = a[3] * 1000 / (1 + r[:, 1] / a[6])
        return np.c_[a[4] + r[:, 0] * k, a[5] - r[:, 2] * k]

    def facing(self, n):
        """1 where a surface faces the artist, falling to -1 behind."""
        return -(np.asarray(n) @ turn(self.pose[:3]).T)[:, 1]

    def view(self, grown=lambda v: v, box=1.9):
        """How to photograph the head exactly as the artist saw it: for the check beside the picture."""
        m = turn(self.pose[:3])
        ahead, up = m[1], m[2]  # the way the artist looks, and up in the picture
        yaw = np.degrees(np.arctan2(-ahead[0], ahead[1]))
        rise = -np.degrees(np.arcsin(np.clip(ahead[2], -1, 1)))
        flat = np.cross([-ahead[1], ahead[0], 0], ahead) * -1
        roll = np.degrees(np.arctan2(up @ np.cross(ahead, flat / np.linalg.norm(flat)), up @ flat / np.linalg.norm(flat)))
        at = self.centre + [0, 0, 0.02]
        px, py = self.project(at[None])[0]
        size = box * 0.125 * self.pose[3] * 1000
        big = np.linalg.norm(grown(at + up * 0.1) - grown(at)) / 0.1
        return dict(
            yaw=float(yaw),
            up=float(rise),
            roll=float(roll),
            at=np.asarray(grown(at)).tolist(),
            span=float(2 * size / (self.pose[3] * 1000) * big),
            box=[float(px - size), float(py - size), float(px + size), float(py + size)],
        )

    def place(self, points, field, off=0.0):
        """Picture points -> points on a surface (or nearest to it, for tips beyond the outline)."""
        a = self.pose
        d = np.linspace(-0.30, 0.25, 280)
        out = []
        for px, py in points:
            k = (1 + d / a[6]) / (a[3] * 1000)
            ray = np.c_[(px - a[4]) * k, d, -(py - a[5]) * k] @ turn(a[:3]) + self.centre
            f = field(ray) - off
            hit = np.flatnonzero(f < 0)
            out.append(ray[hit[0] if len(hit) else np.argmin(f)])
        return np.array(out)

    def mouth(self, left, right, n=25):
        """The line where the lips meet: points from the right corner to the left one, on the skin."""
        from mathutils import Vector
        from mathutils.bvhtree import BVHTree

        v, f = self.person.v, self.person.f
        near = (np.abs(v[:, 0]) < 0.08) & (v[:, 2] > left[2] - 0.08) & (v[:, 2] < left[2] + 0.08) & (np.arange(len(v)) < 13380)
        tree = BVHTree.FromPolygons(v.tolist(), f[near[f].all(1)].tolist())
        out = []
        for t in np.linspace(0, 1, n):
            p = right + (left - right) * t
            best = None
            for dz in np.linspace(-0.008, 0.008, 65):
                hit = tree.ray_cast(Vector((p[0], p[1] - 0.10, p[2] + dz)), Vector((0, 1, 0)))[0]
                if hit is not None and (best is None or hit.y > best.y):
                    best = hit
            out.append(best if best is not None else p)
        out = np.array(out, float)
        out[1:-1, 2] = (out[:-2, 2] + 2 * out[1:-1, 2] + out[2:, 2]) / 4
        return out


_mouth = []


def mouth_inside():
    """Numbers of the skin points that line the closed mouth: the same ones in every Person."""
    if not _mouth:
        from mathutils import Vector
        from mathutils.bvhtree import BVHTree
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components

        p = Person({"caucasian-male-young": 1})
        v, f, n = p.v, p.f, normals(p.v, p.f)
        at = (v[POINTS["mouth.L"]] + v[POINTS["mouth.R"]]) / 2
        tree, hid = BVHTree.FromPolygons(v.tolist(), f.tolist()), np.zeros(len(v), bool)
        for i in np.flatnonzero((np.abs(v - at) < [0.05, 0.16, 0.06]).all(1)):
            hid[i] = all(tree.ray_cast(Vector(v[i] + n[i] * 0.0006), Vector(d), 0.3)[0] is not None for d in ((0, -1, 0), (0, 0, -1)))
        e = np.concatenate([f[:, [k, (k + 1) % 4]] for k in range(4)])
        e = e[hid[e].all(1)]
        part = connected_components(coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (len(v), len(v))), False)[1]
        _mouth.append(np.flatnonzero(part == np.bincount(part[hid]).argmax()))
    return _mouth[0]


def on_skin(v, f, values):
    """Like spread_over, but exact where two parts of the skin touch, such as closed lips."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    tree = BVHTree.FromPolygons(np.asarray(v).tolist(), np.asarray(f).tolist())

    def read(q):
        i = np.array([tree.find_nearest(Vector(a))[2] for a in q], int).reshape(-1)
        w = 1 / (np.linalg.norm(v[f[i]] - q[:, None], axis=2) + 1e-6)
        return (values[f[i]] * w).sum(1) / w.sum(1)

    return read


def spread_over(v, values):
    """Values given per point of the skin, as a function of any place on it."""
    tree = cKDTree(v)

    def read(q):
        d, i = tree.query(q, k=3, workers=-1)
        w = 1 / (d + 1e-5)
        return (values[i] * w).sum(1) / w.sum(1)

    return read

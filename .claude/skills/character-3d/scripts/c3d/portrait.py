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
    "crown": 881,
    "chin.front": 5211,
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

    @property
    def turned(self):
        return turn(self.pose[:3])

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
        out[0], out[-1] = right, left  # beyond the corners the skin falls away, and the deepest place is not the mouth
        out[1:-1, 2] = (out[:-2, 2] + 2 * out[1:-1, 2] + out[2:, 2]) / 4
        return out


# points along the lower edge of the jaw, from the chin outwards to the ear: left side, right side
JAW = ([5171, 11780, 11900, 10366, 7594, 7460, 7691, 7458], [5167, 5294, 3698, 892, 740, 997, 738])
MIX = [  # MakeHuman's own controls that may move, and how unwilling each one is
    *(
        (n + "-decr", n + "-incr", k)
        for n, k in dict.fromkeys(("nose-scale-vert", "nose-scale-horiz", "nose-width1", "nose-width2", "nose-width3", "mouth-scale-vert", "chin-height", "chin-width"), 1).items()
    ),
    *((n + "-decr", n + "-incr", 1) for n in ("eye-height1", "eye-height2", "head-scale-vert", "forehead-scale-vert", "ear-scale")),
    *((n + "-decr", n + "-incr", 1.5) for n in ("nose-point-width", "mouth-scale-horiz", "chin-jaw-drop", "eye-scale", "head-scale-horiz")),
    *((n + "-decr", n + "-incr", 2.5) for n in ("nose-scale-depth", "mouth-lowerlip-height", "mouth-upperlip-height", "chin-prominent", "chin-bones", "cheek-bones", "cheek-volume", "ear-wing")),
    ("head-fat-decr", "head-fat-incr", 4),
    *((n + "-down", n + "-up", 1) for n in ("nose-trans", "nose-base", "nose-point", "mouth-trans", "eye-trans", "eye-corner1", "eye-corner2", "ear-trans")),
    ("mouth-angles-down", "mouth-angles-up", 2),
    ("eye-trans-in", "eye-trans-out", 1),
    *((None, n, 2.5) for n in ("head-square", "head-rectangular", "head-oval", "head-diamond", "head-triangular", "head-invertedtriangular", "chin-triangle")),
    (None, "face-mouth-corner-puller", 1),
    ("slim", "wide", 0.5),
]


SEEN = [  # more controls, for when a side picture shows the depth
    *((n + "-decr", n + "-incr", 1) for n in ("nose-hump", "nose-greek", "nose-volume", "nose-septumangle")),
    *((n + "-decr", n + "-incr", 3) for n in ("forehead-nubian", "head-scale-depth", "head-back-scale-depth")),
    *((n + "-backward", n + "-forward", 1) for n in ("nose-trans", "forehead-trans", "eyebrows-trans", "mouth-trans", "ear-trans")),
    ("flat", "deep", 0.5),
    *((a, b, 1) for a, b in (("nose-curve-concave", "nose-curve-convex"), ("eyebrows-trans-down", "eyebrows-trans-up"), ("nose-nostrils-angle-down", "nose-nostrils-angle-up"))),
]


class Traced(Face):
    """A gentle fit: only MakeHuman's own controls move, both sides stay alike and nothing is bent by force.

    A forced fit lands on every traced point and ruins the head. This one may miss a point by a few
    millimetres and stays a well-built head. The jaw is a line in the picture on which its points may
    slide, since nobody can say which point of a smooth edge the artist drew where.

    marks: {landmark: (px, py)}. jaw: the drawn lower edge of the face, from ear to ear. tilt: degrees
    that the artist looks up (above 0) or down. scale: picture points per millimetre at the face.
    keep: how strongly to stay near base.
    side: (landmarks, profile) read off a picture of the right side, at the same scale: places as in marks,
    and the drawn line from the hairline down to under the nose. Then depth is fitted too.
    """

    LOOSE = {"ear": 0.5, "tip": 0.8, "nose.base": 0.7, "lip": 0.7, "eye.outer": 0.8}

    def __init__(self, marks, base, jaw, tilt, scale, keep=1.8, most=0.9, side=None):
        ids = [POINTS[k] for k in marks]
        goal, line = np.array(list(marks.values()), float), np.array(jaw, float)
        w = np.array([next((x for n, x in self.LOOSE.items() if k.startswith(n)), 1.0) for k in marks])
        edge = JAW[0] + JAW[1]
        we = np.array([1.2] * 5 + [0.8, 0.6, 0.4] + [1.2] * 4 + [0.8, 0.6, 0.4])
        p = Person(base)
        turned, profile = side or ({}, None)
        middle = _profile(p) if side else []
        every, many, jaws = np.array(ids + edge + [POINTS[k] for k in turned] + list(middle)), len(ids), len(ids) + len(edge)
        flat, drawn = np.array(list(turned.values()), float).reshape(-1, 2), np.array(profile, float) if side else None
        ws = np.array([next((x for n, x in self.LOOSE.items() if k.startswith(n)), 1.0) for k in turned])
        mix = [(a, b, 4 if (b or "").startswith("head-") else min(k, 1.5)) if side else (a, b, k) for a, b, k in MIX] + (SEEN if side else [])
        self.beside, self.behind = self._beside(p.v), self._behind(p.v)
        start = p.v[every]
        self.centre = start[:many].mean(0)

        def moved(n):
            if n is None:
                return np.zeros((len(every), 3))
            if n in ("slim", "wide"):
                return self.beside[every] * (1 if n == "slim" else -1)
            if n in ("flat", "deep"):
                return self.behind[every] * (1 if n == "deep" else -1)
            o = np.zeros((len(p.v), 3))
            i, d = delta(n)
            o[i] = d
            return o[every]

        low, high = np.array([moved(a) for a, _, _ in mix]), np.array([moved(b) for _, b, _ in mix])
        firm = np.array([k for _, _, k in mix]) * keep
        shape = lambda u: start + np.tensordot(np.maximum(-u, 0), low, 1) + np.tensordot(np.maximum(u, 0), high, 1)

        def error(x):
            self.pose, u = x[:7], x[7 : 7 + k]
            v = shape(u)
            q = self.project(v)
            miss = (q[:many] - goal) * w[:, None]
            beside = []
            if side:
                a = self._from_side(v[jaws:], x[-2:])
                beside = [((a[: len(flat)] - flat) * ws[:, None]).ravel(), _off(a[len(flat) :], drawn) * 0.8]
            return np.concatenate([miss.ravel(), _off(q[many:jaws], line) * we, *beside, u * firm * 1.5, [(np.degrees(x[0]) + tilt) * 0.9, (x[3] - scale) * 50]]) / 1.5

        k = len(mix)
        x0 = np.r_[-np.radians(tilt), -0.1 if side is None else 0.0, 0.0, scale, goal.mean(0), 1.6, np.zeros(k)]
        lo = np.r_[-1, -0.7, -0.7, scale * 0.7, goal.mean(0) - 90, 1.0, [-most if a else -1e-9 for a, _, _ in mix]]
        hi = np.r_[1, 0.7, 0.7, scale * 1.4, goal.mean(0) + 90, 6, np.full(k, most)]
        if side:
            at = flat.mean(0)
            x0, lo, hi = np.r_[x0, at], np.r_[lo, at - 400], np.r_[hi, at + 400]
            x0[6], lo[6] = 5, 4  # sheets are drawn without perspective
        r = least_squares(error, x0, bounds=(lo, hi))
        self.pose, u = r.x[:7], r.x[7 : 7 + k]
        self.mix = dict(base)
        for (a, b, _), x in zip(mix, u):
            if abs(x) > 0.02:
                self.mix[a if x < 0 else b] = self.mix.get(a if x < 0 else b, 0) + abs(float(x))
        slim = self.mix.pop("slim", 0) - self.mix.pop("wide", 0)
        self.deep = deep = self.mix.pop("deep", 0) - self.mix.pop("flat", 0)
        self.person = Person(self.mix)
        self.person.v = self.person.v + self.beside * slim + self.behind * deep
        if side:
            self.beside_at = r.x[-2:]
            for _ in range(3):
                self._bend(ids, goal, w, edge, line, [POINTS[k] for k in turned], flat, ws, middle, drawn)
        q = self.project(self.person.v[every])
        self.misses = {k: (q[i] - goal[i]).round(1).tolist() for i, k in enumerate(marks)}
        self.misses["jaw"] = _off(q[many:jaws], line).round(1).tolist()
        if side:
            a = self._from_side(self.person.v[every[jaws:]], self.beside_at)
            self.misses.update({k + " from the side": (a[i] - flat[i]).round(1).tolist() for i, k in enumerate(turned)})
            self.misses["profile"] = _off(a[len(flat) :], drawn).round(1).tolist()
        self.error = float(np.r_[np.hypot(*(q[:many] - goal).T), np.abs(_off(q[many:jaws], line))].mean() / (self.pose[3] * 1000 * HIGH / 160))

    def _bend(self, ids, goal, w, edge, line, beside, flat, ws, middle, drawn, wide=0.020, soft=0.35, most=0.012):
        """Bring the last millimetres in, softly and the same on both sides. Only safe with a front and a side
        picture: with one drawing seen from below, the same step bends the head out of shape."""
        v, k = self.person.v, self.pose[3] * 1000
        at, go = [], []
        q = self.project(v[ids])
        for i, a, b, c in zip(ids, q, goal, w):
            at.append(i), go.append([(b[0] - a[0]) * c / k, 0, -(b[1] - a[1]) * c / k])
        q = self.project(v[edge])
        off, way = _off(q, line, True)
        for i, o, n in zip(edge, off, way):
            at.append(i), go.append([-o * n[0] / k, 0, o * n[1] / k])
        q = self._from_side(v[beside], self.beside_at)
        for i, a, b, c in zip(beside, q, flat, ws):
            at.append(i), go.append([0, -(b[0] - a[0]) * c / k, 0])
        q = self._from_side(v[middle], self.beside_at)
        off, way = _off(q, drawn, True)
        for i, o, n in zip(middle, off, way):
            at.append(i), go.append([0, o * n[0] / k, o * n[1] / k])
        at, go = np.array(at), np.array(go)
        go *= np.minimum(1, most / np.maximum(np.linalg.norm(go, axis=1, keepdims=True), 1e-9))
        p = v[at]
        kernel = lambda a, b: np.exp(-((a[:, None] - b[None]) ** 2).sum(2) / (2 * wide**2))
        c = np.linalg.solve(kernel(p, p) + soft * np.eye(len(p)), go)
        near = np.flatnonzero(v[:, 2] > v[POINTS["chin"], 2] - 0.06)
        move = kernel(v[near], p) @ c + (kernel(v[near] * [-1, 1, 1], p) @ c) * [-1, 1, 1]
        v[near] += move / 2

    def _from_side(self, p, at):
        """Points on the head -> points in the picture of the right side."""
        q = (np.asarray(p, float) - self.centre) * self.pose[3] * 1000
        return np.c_[at[0] - q[:, 1], at[1] - q[:, 2]]

    @staticmethod
    def _beside(v, start=0.044, soft=0.010, by=0.25):
        """How the skull, the ears and the cheeks beside the eyes move when the head gets a quarter slimmer there."""
        x = np.abs(v[:, 0])
        e = np.where(x < start - soft, 0, np.where(x < start + soft, (x - start + soft) ** 2 / (4 * soft), x - start))
        up = np.clip((v[:, 2] - v[POINTS["chin"], 2] + 0.022) / 0.045, 0, 1)
        d = np.zeros_like(v)
        d[:, 0] = -np.sign(v[:, 0]) * e * by * up * up * (3 - 2 * up)
        return d

    @staticmethod
    def _behind(v, by=0.25):
        """How everything behind the brow moves when the head gets a quarter deeper."""
        up = np.clip((v[:, 2] - v[POINTS["chin"], 2] + 0.022) / 0.045, 0, 1)
        d = np.zeros_like(v)
        d[:, 1] = np.maximum(v[:, 1] - v[POINTS["tip"], 1] - 0.020, 0) * by * up * up * (3 - 2 * up)
        return d


class Beside:
    """The picture of the head's right side, to trace on like the front one: hair, beard, scars."""

    turned = np.array([[0.0, -1, 0], [1, 0, 0], [0, 0, 1]])

    def __init__(self, face):
        self.face, self.pose = face, np.r_[0, 0, 0, face.pose[3], face.beside_at, 1e9]

    @property
    def centre(self):
        return self.face.centre

    def project(self, p):
        return self.face._from_side(p, self.face.beside_at)

    def place(self, points, field, off=0.0):
        """Picture points -> points on a surface, or nearest to it."""
        d, k = np.linspace(-0.25, 0.10, 360), self.pose[3] * 1000
        out = []
        for px, py in points:
            ray = self.centre + np.c_[d, np.full(len(d), -(px - self.pose[4]) / k), np.full(len(d), -(py - self.pose[5]) / k)] * [1, 1, 1]
            f = field(ray) - off
            hit = np.flatnonzero(f < 0)
            out.append(ray[hit[0] if len(hit) else np.argmin(f)])
        return np.array(out)


class Sheet:
    """A picture of the whole body, square on, to trace on around the finished head and body: hair that hangs free, cloth."""

    SEEN = {"front": ((1, 0, 0), (0, 1, 0)), "right": ((0, -1, 0), (1, 0, 0)), "back": ((-1, 0, 0), (0, -1, 0))}

    def __init__(self, seen, middle, ground, scale):
        """middle: the column over the middle of the body. ground: the row of the ground. scale: picture points to the metre."""
        self.turned = np.array([*self.SEEN[seen], (0, 0, 1)], float)
        self.pose, self.centre = np.r_[0, 0, 0, scale / 1000, middle, ground, 1e9], np.zeros(3)

    def place(self, points, field, off=0.0):
        """Picture points -> points on a surface, or nearest to it."""
        d, k = np.linspace(-0.35, 0.10, 360), self.pose[3] * 1000
        out = []
        for px, py in points:
            ray = np.c_[np.full(len(d), (px - self.pose[4]) / k), d, np.full(len(d), (self.pose[5] - py) / k)] @ self.turned
            f = field(ray) - off
            hit = np.flatnonzero(f < 0)
            out.append(ray[hit[0] if len(hit) else np.argmin(f)])
        return np.array(out)


def _profile(p):
    """Numbers of the points down the middle of the face, from the forehead to under the nose."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    i = np.flatnonzero((np.abs(p.v[:13380, 0]) < 1e-4) & (p.v[:13380, 1] < p.v[POINTS["ear.top.L"], 1] - 0.05))
    z = p.v[i, 2]
    i = i[(z < p.v[POINTS["eye.upper.L"], 2] + 0.055) & (z > p.v[POINTS["nose.base"], 2] - 0.002)]
    tree = BVHTree.FromPolygons(p.v.tolist(), p.f.tolist())
    free = lambda k: any(tree.ray_cast(Vector(p.v[k] + np.array(d) * 1e-3), Vector(d), 0.3)[0] is None for d in ((0, -1, 0), (0, -0.6, -0.8)))
    return np.array([k for k in i if free(k)])  # not the inside of the nose


def _off(p, line, way=False):
    """Distance of points from a drawn line, with a sign for the side. way: also which way the line lies, as (points, 2)."""
    e = np.diff(line, axis=0)
    q = p[:, None] - line[:-1]
    t = np.clip((q * e).sum(2) / (e * e).sum(1), 0, 1)
    r = q - e * t[..., None]
    d = np.hypot(r[..., 0], r[..., 1])
    k, a = d.argmin(1), np.arange(len(p))
    sign = np.sign(e[k, 0] * q[a, k, 1] - e[k, 1] * q[a, k, 0])
    return (d[a, k] * sign, r[a, k] / np.maximum(d[a, k], 1e-6)[:, None] * sign[:, None]) if way else d[a, k] * sign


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
        w = (w / w.sum(1, keepdims=True)).reshape(*w.shape, *[1] * (np.ndim(values) - 1))
        return (values[f[i]] * w).sum(1)

    return read


def spread_over(v, values):
    """Values given per point of the skin, as a function of any place on it."""
    tree = cKDTree(v)

    def read(q):
        d, i = tree.query(q, k=3, workers=-1)
        w = 1 / (d + 1e-5)
        return (values[i] * w).sum(1) / w.sum(1)

    return read

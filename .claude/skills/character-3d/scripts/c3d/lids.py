"""Eyelids that lie on round eyeballs, along the lines an artist drew.

The skin of the base body runs round each eye in rings of 28 points: over the lid, round its edge and into the socket.
Those rings are laid out anew here: the edge of the lid follows the drawn line at the true distance from the ball, it is as
thick as a lid, and the skin around goes along softly. Pushing a fitted face about never gives that.
"""

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial import cKDTree

from .paint import edge
from .portrait import on_skin

START = {1: (6954, 6948), -1: (178, 172)}  # two neighbours on their way down into the socket, over his left and his right eye
RINGS, INNER = 21, 9  # as many rings as are laid out, and the one that touches the ball
# every ring from the edge outwards: how far outside the drawn line on the upper lid, on the lower one, and above the ball on either, in mm
EDGE = {9: (0.0, 0.0, 0.05, 0.05), 8: (0.08, 0.30, 0.65, 0.45), 7: (0.30, 0.75, 1.15, 0.75), 6: (0.80, 1.25, 1.45, 0.90), 5: (1.6, 2.0, 1.55, 0.85), 4: (2.6, 2.9, 1.60, 0.60)}
INSIDE = {10: (1.2, 1.2, -0.25, -0.25), 11: (2.6, 2.6, -0.9, -0.9)}


def rings(faces):
    """{side: rings x 28 points} round the eyes of the base body, each ring beginning on the same line down."""
    near, beside = {}, {}
    for k, q in enumerate(faces):
        for a, b in zip(q, np.roll(q, -1)):
            near.setdefault(a, set()).add(b), near.setdefault(b, set()).add(a)
            beside.setdefault(frozenset((a, b)), set()).add(k)

    def on(a, b):  # straight on over the point b
        return next(c for c in near[b] if c != a and not beside[frozenset((a, b))] & beside[frozenset((b, c))])

    out = {}
    for side, (a, b) in START.items():
        down = [a, b]
        while len(down) < RINGS:
            down.append(on(*down[-2:]))
        way = [on(down[1], down[0])] + down
        first = next(c for c in near[a] if c not in way)
        every = []
        for i, k in enumerate(down):
            if i:  # the neighbour that shares a face with the one before
                first = next(c for c in near[k] if c not in way and beside[frozenset((k, c))] & beside[frozenset((down[i - 1], first))])
            ring = [k, first]
            while len(ring) < 28:
                ring.append(on(*ring[-2:]))
            every.append(ring)
        out[side] = np.array(every)
    return out


class Lids:
    """Lay the lids of a fitted head along drawn lines.

    eyes: {1 or -1 for his left or right eye: dict(upper=[...], lower=[...], iris=(column, row))}, all in picture points of the
    front, both lines from the corner at the nose to the outer one. front: the column of the side picture where the eyeball is
    furthest forward. radius: of the ball, in fitted size."""

    def __init__(self, me, eyes, front, radius=0.012, thick=1.0):
        self.me, self.eyes, self.radius, p = me, eyes, radius, me.p
        many, skin_points = len(p.v), len(me.skin)
        self.ring, self.along, self.upper, self.hold = np.zeros(many), np.zeros(many), np.zeros(many), np.zeros(many)
        self.target, self.corner, self.balls = p.v.copy(), {}, {}
        self.scale = me.face.pose[3]
        skin = p.f[(p.f < skin_points).all(1)]
        for side, ring in rings(skin).items():
            self._lay(side, ring, front, thick)
        self._go_along(p, skin)
        move = self.target - p.v
        p.v = self.target.copy()
        me.skin = p.v[:skin_points]
        me.face.person.v = me.face.person.v + move

    def _lay(self, side, ring, front, thick):
        """One eye: the ball behind the drawn iris, and the rings of the lids along the drawn lines."""
        me, p, a, radius, drawn = self.me, self.me.p, self.me.face.pose, self.radius, self.eyes[side]
        many, skin_points = len(p.v), len(me.skin)
        ball = np.flatnonzero((np.arange(many) >= skin_points) & (p.v[:, 0] * side > 0))
        c = self._centre(p.v[ball].mean(0), drawn["iris"], front)
        old = p.v[ball] - p.v[ball].mean(0)
        self.target[ball] = c + old * radius / np.median(np.linalg.norm(old, axis=1))
        self.balls[side] = c
        seen = (c - me.face.centre) @ me.face.turned.T  # the ball as the artist sees it: across, away, up
        k = (1 + seen[1] / a[6]) / (a[3] * 1000)
        flat = lambda q: np.c_[(np.array(q, float)[:, 0] - a[4]) * k, -(np.array(q, float)[:, 1] - a[5]) * k] - seen[[0, 2]]
        line, share, top = self._line(flat(drawn["upper"]), flat(drawn["lower"]), p.v[ring[INNER]], side)
        way = np.roll(line, -1, 0) - np.roll(line, 1, 0)
        out = np.c_[way[:, 1], -way[:, 0]] / np.linalg.norm(way, axis=1)[:, None]
        out *= np.sign((out * (line - line.mean(0))).sum())
        nose = -side
        place = lambda o, h: (np.c_[(line + out * o[:, None])[:, 0], self._deep(line + out * o[:, None], h, nose), (line + out * o[:, None])[:, 1]] + seen) @ me.face.turned + me.face.centre
        thin = 0.45 + 0.55 * np.clip(np.sin(np.pi * np.clip(share, 0, 1)) * 2.2, 0, 1)  # the edge gets thinner towards the corners
        up = np.clip(0.5 + top, 0, 1)
        both = lambda a, b: a * up + b * (1 - up)
        for i, (over, under, high, low) in {**EDGE, **INSIDE}.items():
            w = thin if i in EDGE else 1
            self.target[ring[i]] = place(both(over, under) * w / 1000, both(high, low) * w * thick / 1000)
            self.hold[ring[i]] = 1
        self.hold[ring[4]], self.hold[ring[3]] = 0.7, 0.25
        rest = ring[12:].ravel()
        d = p.v[rest] - p.v[ball].mean(0)
        self.target[rest] = c + d * 0.8 * radius / np.linalg.norm(d, axis=1)[:, None]
        self.hold[rest] = 1
        for i in range(RINGS):
            self.ring[ring[i]], self.along[ring[i]], self.upper[ring[i]] = i, share, top
        deepest = np.flatnonzero((np.linalg.norm(p.v[:skin_points] - c, axis=1) < 1.0 * radius) & (self.ring[:skin_points] == 0))
        self.target[deepest] = c + (p.v[deepest] - c) * 0.6
        corner = flat([drawn["upper"][0]])[0]
        self.corner[side] = lambda o, h: (
            (np.array([corner[0] + o[0] * nose, self._deep(np.array([[corner[0] + o[0] * nose, corner[1] + o[1]]]), h, nose)[0], corner[1] + o[1]]) + seen) @ me.face.turned + me.face.centre
        )

    def _go_along(self, p, faces, reach=0.017):
        """The skin around the lids gives way as softly as it can, and not at all this far away."""
        rim = np.flatnonzero(np.abs(self.ring - 4) < 0.1)
        went = self.target[rim] - p.v[rim]
        far, j = cKDTree(p.v[rim]).query(p.v[: faces.max() + 1], 12)
        free = np.flatnonzero((far[:, 0] < reach) & (self.ring[: faces.max() + 1] < 3.5) & (self.hold[: faces.max() + 1] < 0.9))
        w = np.exp(-((far[free] / 0.004) ** 2) + (far[free, :1] / 0.004) ** 2)
        fall = np.clip(1 - far[free, 0] / reach, 0, 1)
        self.target[free] = p.v[free] + (went[j[free]] * (w / w.sum(1, keepdims=True))[..., None]).sum(1) * (fall * fall * (3 - 2 * fall))[:, None]
        a = np.concatenate([faces[:, [i, (i + 1) % 4]] for i in range(4)])  # and the step at the lids is rubbed out
        a = np.concatenate([a, a[:, ::-1]])
        many = np.bincount(a[:, 0], minlength=len(p.v))[:, None]
        k = np.interp(self.ring, [0, 0.5, 2, 3, 4, 5], [0, 0.15, 0.4, 0.5, 0.3, 0])[:, None]
        for _ in range(4):
            mean = np.stack([np.bincount(a[:, 0], self.target[a[:, 1], i], len(p.v)) for i in range(3)], 1) / np.maximum(many, 1)
            self.target += (mean - self.target) * k

    def _centre(self, c, iris, front):
        """Where the ball lies: behind the drawn iris, and as far forward as the picture from the side shows it."""
        me, a = self.me, self.me.face.pose
        for _ in range(6):
            see = me.face.project(c[None])[0]
            c = c + [(iris[0] - see[0]) / (a[3] * 1000), 0, -(iris[1] - see[1]) / (a[3] * 1000)]
            c[1] -= (front - me.beside.project((c - [0, self.radius, 0])[None])[0, 0]) / (a[3] * 1000)
        return c

    def _line(self, upper, lower, was, side):
        """The drawn edge at the 28 lines of points: (places, share of the way from the nose outwards, 0.5 on the upper lid and -0.5 on the lower)."""
        q = was[:, [0, 2]]
        first, last = np.argmin(q[:, 0] * side), np.argmax(q[:, 0] * side)
        out, share, top = np.zeros((28, 2)), np.zeros(28), np.zeros(28)
        one = [(first + i) % 28 for i in range((last - first) % 28 + 1)]
        two = [(first - i) % 28 for i in range((first - last) % 28 + 1)]
        if q[one, 1].mean() < q[two, 1].mean():
            one, two = two, one
        for points, line, s in ((one, upper, 0.5), (two, lower, -0.5)):
            long = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
            t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q[points], axis=0), axis=1))]
            t = 0.5 * t / t[-1] + 0.5 * np.linspace(0, 1, len(t))
            out[points] = CubicSpline(long / long[-1], line)(t)
            share[points], top[points] = t, s
        top[[first, last]] = 0
        return out, share, top

    def _deep(self, q, h, nose):
        """How far behind the middle of the ball (negative: in front) the skin lies that touches it. Past the ball it goes on straight."""
        far = np.linalg.norm(q, axis=1)
        inwards = np.clip(q[:, 0] * nose / np.maximum(far, 1e-9), 0, 1)
        r = self.radius + h
        stop = r * (0.90 - 0.36 * inwards)
        s = np.minimum(far, stop)
        return -np.sqrt(r**2 - s**2) + (far - s) * stop / np.sqrt(r**2 - stop**2)

    def marks(self, v, f, own):
        """For painting: a function of places on the finished head -> (ring, share of the way outwards, upper or lower)."""
        ring, along, upper = own(self.ring), own(self.along), own(self.upper)
        near = (ring[f] > 0.5).any(1)
        read = on_skin(v, f[near], np.c_[ring, along, upper])
        middle = [v[(ring > 6) & (v[:, 0] * s > 0)].mean(0) for s in (1, -1)]

        def at(q):
            out = np.zeros((len(q), 3))
            i = np.flatnonzero(np.min([np.linalg.norm(q - c, axis=1) for c in middle], 0) < 0.026)
            if len(i):
                out[i] = read(q[i])
            return out

        return at


def painted_lids(at, lash, wet):
    """Strokes for the head: the soft dark line of the upper lashes, the moist edge of the lower lid, and the red inside."""

    def line(q, n):
        ring, along, upper = at(q).T
        ends = np.clip(np.minimum(along / 0.16, (1.04 - along) / 0.16), 0, 1)
        return 0.92 * ends * np.clip((ring - 4.7) / 1.6, 0, 1) * np.clip(upper * 5, 0, 1) * (ring < 11)

    def edge_(q, n):
        ring, along, upper = at(q).T
        return 0.85 * np.clip((ring - 6.2) / 1.0, 0, 1) * np.clip(-upper * 5, 0, 1)

    def inside(q, n):
        ring, along, upper = at(q).T
        return edge(ring - 8.7, 0.4) * np.clip(1 - 3 * upper, 0, 1)

    return [(inside, wet[0]), (edge_, wet[1]), (line, lash)]

"""A hand that really holds a hilt: the hilt lies against the palm, every finger closes until it touches, the thumb comes over them.

Whatever the shape of the hand, this is worked out on its own skin. While a sword is used the hilt slips in the hand (see
Body.held), so there is one closed hand for each of a few angles, and the moves blend between them.
"""

import numpy as np

from .motion import FINGERS, about, unit

HILT = (0.0130, 0.0152)  # half as thick as it is flat, half as wide as its edge looks (metres)
PRESS = 0.0015  # as far as flesh gives
ANGLES = np.linspace(-36.0, 30.0, 7)  # how far the hilt has slipped
JOINTS = ("Proximal", "Intermediate", "Distal")
MOST = (95, 108)


class Hand:
    def __init__(self, rig, v, weights, edges, s):
        self.rig, self.s, self.j = rig, s, rig.joint
        self.fingers = {f: [s + f + k for k in JOINTS if s + f + k in rig.joint] for f in FINGERS if s + f + "Proximal" in rig.joint}
        bones = [s + "Hand", *sum(self.fingers.values(), [])]
        cols = [rig.order.index(b) for b in bones]
        on = weights[:, cols].sum(1) > 0.6
        number = np.cumsum(on) - 1
        self.v, self.w, self.bones = v[on], weights[on][:, cols], bones
        self.w = self.w / self.w.sum(1, keepdims=True)
        self.edges = number[edges[on[edges].all(1)]]
        self.most = self.w.argmax(1)
        self.shaft, self.palm = rig.shaft[s], rig.palm[s]
        self.tip = {}
        for chain in self.fingers.values():  # the last joint may lie well before the end of the finger
            b = chain[-1]
            q = self.v[self.w[:, bones.index(b)] > 0.6]
            if len(q):
                far = np.linalg.norm(q - self.j[b], axis=1)
                self.tip[b] = q[far > np.percentile(far, 88)].mean(0)
            else:
                self.tip[b] = self.j[b] + rig.direction(b) * 0.02
        knuckles = [self.j[b[0]] for f, b in self.fingers.items() if f != "Thumb"]
        row = [f for f in self.fingers if f != "Thumb"]
        self.half = abs((knuckles[0] - knuckles[-1]) @ self.shaft) / 2 + self.thick(self.fingers[row[0]][0]) + 0.002  # from the middle of the hilt to its guard
        out = np.mean(knuckles, 0) - self.j[s + "Hand"]
        self.along = unit(out - self.shaft * (out @ self.shaft))  # towards the fingers
        self.normal = np.cross(self.shaft, self.along)  # what the hilt slips round

    def seat(self):
        """Where the middle of the hilt belongs: across the palm behind the knuckles, touching it."""
        j, s = self.j, self.s
        knuckles = np.array([j[b[0]] for f, b in self.fingers.items() if f != "Thumb"])
        size = np.linalg.norm(knuckles.mean(0) - j[s + "Hand"])
        at = knuckles.mean(0) + self.shaft * (((knuckles[0] + knuckles[-1]) / 2 - knuckles.mean(0)) @ self.shaft) - self.along * size * 0.14
        q = self.v - at
        x, y, z = q @ self.shaft, q @ self.along, q @ self.palm
        firm = (abs(x) < self.half * 0.8) & (abs(y) < HILT[1]) & np.isin(self.most, [0, *(self.bones.index(b[0]) for f, b in self.fingers.items() if f != "Thumb")])
        if firm.sum() < 5:
            return j[s + "Grip"]
        high = np.percentile(z[firm] + HILT[0] * np.sqrt(1 - (y[firm] / HILT[1]) ** 2), 96)
        return at + self.palm * (high - PRESS)

    def skin(self, g, on=slice(None)):
        """The skin of the hand, or a part of it, for these bone turns, and where the joints are."""
        p = {self.s + "Hand": self.j[self.s + "Hand"]}
        v, w = self.v[on], self.w[on]
        out = np.zeros_like(v)
        for i, b in enumerate(self.bones):
            if b not in p:
                q = self.rig.parent[b]
                p[b] = p[q] + g[q] @ (self.j[b] - self.j[q])
            if w[:, i].any():
                out += w[:, i, None] * ((v - self.j[b]) @ g[b].T + p[b])
        return out, p

    def into(self, q, axis):
        """How deep points are in the hilt (or in its guard); below zero outside."""
        d = q - self.j[self.s + "Grip"]
        edge = np.cross(self.normal, axis)
        x, y, z = d @ self.palm, d @ edge, d @ axis
        far = np.sqrt((x / HILT[0]) ** 2 + (y / HILT[1]) ** 2)
        return np.where(abs(z) < self.half + 0.03, (1 - far) * HILT[0], -1.0)

    def close(self, slip):
        """All bones of the closed hand, turned as seen from the hand."""
        axis = about(self.normal, -slip) @ self.shaft
        g = {b: np.eye(3) for b in self.bones}
        order = [f for f in self.fingers if f != "Thumb"]
        for f in order:
            self._finger(f, g, axis, order)
        if "Thumb" in self.fingers:
            self._thumb(g, axis)
        return g

    def reach(self):
        """How far the closed fingers come along the hilt, from its middle: thick gloves need more than their joints say."""
        fingers = np.isin(self.most, [self.bones.index(b) for f, c in self.fingers.items() if f != "Thumb" for b in c])
        on = self.skin(self.close(0.0))[0][fingers] - self.j[self.s + "Grip"]
        return float(np.percentile(on @ self.shaft, 98)) + 0.002

    def _finger(self, f, g, axis, order):
        chain = self.fingers[f]
        # next to each other round the hilt, not spread
        j = self.j
        middle = order[len(order) // 2 - 1] if len(order) > 2 else order[0]
        gap = (j[chain[0]] - j[self.fingers[middle][0]]) @ self.shaft
        steps = order.index(middle) - order.index(f)
        lean = np.degrees(np.arctan2(gap - steps * 0.88 * self.wide(), 0.045 / 0.105 * np.linalg.norm(self.tip[chain[-1]] - j[chain[0]]) + 1e-6)) if f != middle else 0.0
        side = about(self.normal, float(np.clip(lean, -13, 13)))
        if (side @ self.along) @ self.shaft * gap > 0:
            side = side.T

        def pose(bent):
            q = side
            for b, a in zip(chain, bent):
                q = q @ about(np.cross(self.rig.direction(b), self.palm), a - self.rig_curl(b))
                g[b] = q

        # what may touch the hilt: the first part of a finger from its middle on, because its root is the palm itself
        n = self.w[:, [self.bones.index(b) for b in chain]].sum(1) > 0.5
        first = j[chain[1]] - j[chain[0]] if len(chain) > 1 else self.tip[chain[0]] - j[chain[0]]
        n &= (self.v - j[chain[0]]) @ first > 0.4 * (first @ first)
        parts = [n & (self.most == self.bones.index(b)) for b in chain]
        far = np.linalg.norm(self.v[n] - j[chain[-1]], axis=1) * parts[-1][n]
        end = far > 0.8 * far.max()
        palm = (j[self.s + "Grip"] - j[self.s + "Hand"]) @ self.palm - HILT[0]
        best = (np.inf, None)
        for one in np.arange(15.0, 96.0, 5.0):
            for two in np.arange(10.0, MOST[1] + 1, 6.0) if len(chain) > 1 else (0,):
                bent = [one, two, 0.62 * two][: len(chain)]
                pose(bent)
                q = self.skin(g, n)[0]
                deep = self.into(q, axis)
                d = q - j[self.s + "Hand"]
                under = np.where((d - (j[self.s + "Grip"] - j[self.s + "Hand"])) @ self.along < 0, palm - d @ self.palm, -1.0)
                cost = 20 * (max(deep.max() - PRESS, 0) + max(under.max() - PRESS, 0)) ** 2
                cost += 0.25 * max(min(-deep[end].max(), -(palm - d[end] @ self.palm).max()), 0) ** 2  # the tip comes back to the hilt or to the palm
                cost += sum(min(deep[m[n]].max(), 0) ** 2 for m in parts if m.any()) + 1e-6 * (0.03 * (one - 60) ** 2 + 0.015 * (two - 65) ** 2)  # and a fist closes evenly
                if cost < best[0]:
                    best = cost, bent
        pose(best[1])

    def rig_curl(self, b):
        return getattr(self.rig, "curled", {}).get(b, 0)

    def wide(self):
        """How thick a finger is."""
        if not hasattr(self, "_wide"):
            seen = [self._girth(b) for f, c in self.fingers.items() if f != "Thumb" for b in c]
            seen = [x for x in seen if x] or [0.085 * np.linalg.norm(self.j[self.fingers["Middle" if "Middle" in self.fingers else next(iter(self.fingers))][0]] - self.j[self.s + "Hand"])]
            self._wide = 2 * float(np.median(seen))
        return self._wide

    def _thumb(self, g, axis):
        from scipy.optimize import minimize

        chain, j = self.fingers["Thumb"], self.j
        skin, p = self.skin(g)
        # the fingers as they lie now: capsules from joint to joint
        rods = []
        for f, bones in self.fingers.items():
            if f == "Thumb":
                continue
            for k, b in enumerate(bones):
                end = bones[k + 1] if k + 1 < len(bones) else None
                a, z = p[b], p[end] if end else p[b] + g[b] @ (self.tip[b] - j[b])
                rods.append((a, z, self.thick(b), f))
        tip = chain[-1]
        ends = [j[b] for b in chain[1:]] + [self.tip[tip]]
        radius = [self.thick(b) for b in chain]
        ways = [unit(e - j[b]) for b, e in zip(chain, ends)]
        flex = [unit(np.cross(w, self.palm * 0.7 - self.shaft * 0.7)) for w in ways]
        side = np.cross(ways[0], flex[0])

        def pose(x):
            r0 = about(flex[0], x[0]) @ about(side, x[1]) @ about(ways[0], x[2])
            turns = [r0]
            for k in range(1, len(chain)):
                turns.append(turns[-1] @ about(flex[k], x[2 + k]))
            return turns

        def places(turns):
            q, out = j[chain[0]], []
            for b, e, r in zip(chain, ends, turns):
                n = q + r @ (e - j[b])
                out.append((q, n))
                q = n
            return out

        grip = j[self.s + "Grip"]

        def cost(x):
            turns = pose(x)
            bones = places(turns)
            c, best = 0.0, {}
            for k, (a, z) in enumerate(bones):
                for t in (0.35, 0.7, 1.0) if k else (0.8,):
                    q = a + (z - a) * t
                    r = radius[k] * (1.0 if t < 1 else 0.8)
                    d = q - grip
                    h = d @ axis
                    far = np.linalg.norm(d - axis * h) - r - HILT[0]
                    c += 40 * min(far + PRESS, 0) ** 2 * 1e6
                    c += 40 * max(h + r - self.half, 0) ** 2 * 1e6 if np.linalg.norm(d - axis * h) < 0.05 else 0  # clear of the guard
                    for a_, z_, r_, f in rods:
                        e = z_ - a_
                        u = np.clip((q - a_) @ e / (e @ e), 0, 1)
                        gap = np.linalg.norm(q - a_ - u * e) - r - r_
                        c += 40 * min(gap + PRESS, 0) ** 2 * 1e6
                        if k == len(bones) - 1 and t < 1 and f in ("Index", "Middle"):
                            best[f] = min(best.get(f, 1), gap)
                    if k == len(bones) - 1 and t < 1:
                        best["hilt"] = min(best.get("hilt", 1), far)
            c += sum(q * max(best.get(f, 0), 0) ** 2 * 1e6 for f, q in (("Index", 1.0), ("Middle", 1.5)))
            limits = [(-20, 65), (-35, 35), (-45, 45), (0, 60), (0, 75)]
            c += sum(0.25 * (max(lo - a, 0) + max(a - hi, 0)) ** 2 for a, (lo, hi) in zip(x, limits))
            return c + 0.004 * (x[1] ** 2 + x[2] ** 2) + 0.006 * (x[3:] ** 2).sum() * 0.5

        starts = [np.array(q, float)[: 2 + len(chain)] for q in ((20, 0, 0, 20, 20), (45, 0, 20, 10, 10), (30, 20, 0, 30, 10), (30, -20, 0, 30, 10))]
        if getattr(self, "_last", None) is not None:
            starts = [self._last] + starts[:2]
        x = min((minimize(cost, q, method="Powell", options=dict(maxiter=12, xtol=0.3, ftol=1e-3)) for q in starts), key=lambda r: r.fun)
        self._last, self.left_over = x.x, x.fun
        for b, r in zip(chain, pose(x.x)):
            g[b] = r

    def thick(self, b):
        """Half as thick as this part of a finger is; like the others where a light model has too few points to tell."""
        return self._girth(b) or self.wide() / 2

    def _girth(self, b):
        q = self.v[self.w[:, self.bones.index(b)] > 0.7]
        if len(q) < 6:
            return None
        d = q - q.mean(0)
        way = np.linalg.svd(d, full_matrices=False)[2][0]
        return float(np.percentile(np.linalg.norm(d - np.outer(d @ way, way), axis=1), 60))


def fists(rig, v, weights, edges, sides=("Right",)):
    """For each side the closed hand at every angle of the hilt. Moves the sockets of the skeleton to where a hilt
    touches the palm, and says how long a hilt this hand needs (rig.hilt)."""
    out = {}
    for s in sides:
        hand = Hand(rig, v, weights, edges, s)
        if len(hand.fingers) < 2 or len(hand.v) < 60:
            continue
        rig.joint[s + "Grip"] = hand.seat()
        hand.half = max(hand.half, hand.reach())
        rig.hilt = 2 * hand.half  # so long has a hilt to be that this hand finds room on it
        out[s] = {float(a): hand.close(a) for a in ANGLES}
    return out

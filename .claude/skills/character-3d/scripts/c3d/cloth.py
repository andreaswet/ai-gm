"""Cloth, tails and hair follow the body by themselves: hanging, swinging, and lying on whatever is under them.

A chain is drawn towards its rest shape. That shape follows the body's turning fully, but its leaning only partly
(`hang`: 1 hangs straight down like heavy cloth, 0 sticks out like a tail). What touches the body is the cloth itself,
not only its bones: Touch knows the shape of legs, arms and trunk and a few hundred points of the cloth.
"""

import numpy as np

from .motion import about, angle_axis, partly, shortest

Z = np.array([0.0, 0.0, 1.0])
FALLS = 0.75  # a tail that hangs at least this much is cloth: it wants to hang straight down and lies on the body
RESTS = 0.45  # a sash or scarf comes to rest this many seconds after the body has gone down
SETTLES = 0.35  # and a coat needs this long to come to lie on someone who has fallen


def unit_rows(v):
    return v / np.maximum(np.sqrt((v * v).sum(-1, keepdims=True)), 1e-9)


def towards(a, b, most):
    """Directions a turned towards b, but by no more than `most` (radians)."""
    c = np.clip((a * b).sum(-1), -1, 1)
    side = unit_rows(b - a * c[..., None])
    return np.where((np.arccos(c) <= most)[..., None], b, a * np.cos(most)[..., None] + side * np.sin(most)[..., None])


def turning_to(a, b):
    """The shortest rotation from each direction a to the direction b beside it."""
    a, b = unit_rows(a), unit_rows(b)
    k, c = np.cross(a, b), (a * b).sum(-1)
    m = np.zeros((*c.shape, 3, 3))
    m[..., 0, 1], m[..., 0, 2], m[..., 1, 0], m[..., 1, 2], m[..., 2, 0], m[..., 2, 1] = -k[..., 2], k[..., 1], k[..., 2], -k[..., 0], -k[..., 1], k[..., 0]
    return np.eye(3) + m + m @ m / np.maximum(1 + c, 1e-6)[..., None, None]


class Shell:
    """One stiff part of the body: how far its skin lies from its axis, all along and all around."""

    def __init__(self, bone, start, end, v, joint):
        self.bone, self.start = bone, start - joint
        long = np.linalg.norm(end - start)
        a = (end - start) / long
        u = unit_rows(np.cross(a, [1.0, 0, 0] if abs(a[0]) < 0.8 else [0, 1.0, 0]))
        self.axes = np.stack([u, np.cross(a, u), a], 1)
        q = (v - start) @ self.axes
        self.low, self.high = np.percentile(q[:, 2], [1, 99])
        n, m = max(4, int((self.high - self.low) / 0.035)), 24
        i = np.clip(((q[:, 2] - self.low) / (self.high - self.low) * n).astype(int), 0, n - 1)
        j = (np.degrees(np.arctan2(q[:, 1], q[:, 0])) % 360 / 360 * m).astype(int) % m
        far = np.zeros((n, m))
        np.maximum.at(far, (i, j), np.hypot(q[:, 0], q[:, 1]))
        while (far == 0).any():  # nothing seen in this direction: as its neighbours
            more = np.stack([np.roll(far, 1, 1), np.roll(far, -1, 1), np.r_[far[:1], far[:-1]], np.r_[far[1:], far[-1:]]])
            far = np.where(far == 0, more.sum(0) / np.maximum((more > 0).sum(0), 1), far)
        self.far = far

    def look(self, q, at, r):
        """For points q: which way is out, how far they are from the axis, and how far the skin is."""
        n, m = self.far.shape
        axes = r @ self.axes
        x = (q - at - r @ self.start) @ axes
        far = np.hypot(x[:, 0], x[:, 1])
        i = np.clip((x[:, 2] - self.low) / (self.high - self.low) * n - 0.5, 0, n - 1)
        j = np.arctan2(x[:, 1], x[:, 0]) / (2 * np.pi) * m - 0.5
        i0, j0 = np.minimum(i.astype(int), n - 2), np.floor(j).astype(int)
        a, b = i - i0, j - j0
        f = self.far
        skin = (f[i0, j0 % m] * (1 - b) + f[i0, (j0 + 1) % m] * b) * (1 - a) + (f[i0 + 1, j0 % m] * (1 - b) + f[i0 + 1, (j0 + 1) % m] * b) * a
        past = 2.5 * np.maximum(np.maximum(self.low - x[:, 2], x[:, 2] - self.high), 0)  # round at both ends
        skin = np.sqrt(np.maximum(skin * skin - past * past, 0))
        way = (x[:, :1] * axes[:, 0] + x[:, 1:2] * axes[:, 1]) / np.maximum(far, 1e-6)[:, None]
        return way, far, skin, axes[:, 2], self.high - x[:, 2]


def spread(points, n):
    """n of these points, spread out as evenly as they allow."""
    if len(points) <= n:
        return np.arange(len(points))
    out = [0]
    d = np.linalg.norm(points - points[0], axis=1)
    for _ in range(n - 1):
        out.append(int(d.argmax()))
        d = np.minimum(d, np.linalg.norm(points - points[out[-1]], axis=1))
    return np.array(out)


class Touch:
    """What the cloth of one figure can touch, and where. Made once per figure."""

    ROOM = 0.026
    DEEP = 0.08

    def __init__(self, rig, fig, weights):
        self.rig, j = rig, rig.joint
        chains = rig.chains
        col = {b: i for i, b in enumerate(rig.order)}
        loose = np.array([col[b] for c in chains for b in c["bones"]])
        v = np.concatenate([p.v for p in fig.parts])
        hangs = weights[:, loose].sum(1)
        start = np.r_[0, np.cumsum([len(p.v) for p in fig.parts])]
        body, sheets = hangs < 0.01, weights[:, [col[b] for c in chains if c["cloth"] for b in c["bones"]]].sum(1)
        for a, b in zip(start, start[1:]):  # a coat doesn't lie on itself, not even on its waist
            body[a:b] &= not (sheets[a:b] > 0.5).any()
        heavy = lambda *bones: body & (weights[:, [col[b] for b in bones if b in col]].sum(1) > 0.5)
        shells = {}

        def shell(name, bone, start, end, on):
            if on.sum() > 30:
                shells[name] = Shell(bone, start, end, v[on], j[bone])

        for s in ("Left", "Right"):
            shell(s + "Thigh", s + "UpperLeg", j[s + "UpperLeg"], j[s + "LowerLeg"], heavy(s + "UpperLeg"))
            shell(s + "Shin", s + "LowerLeg", j[s + "LowerLeg"], j[s + "Foot"], heavy(s + "LowerLeg"))
            shell(s + "Sleeve", s + "UpperArm", j[s + "UpperArm"], j[s + "LowerArm"], heavy(s + "UpperArm"))
            shell(s + "Arm", s + "LowerArm", j[s + "LowerArm"], j[s + "Hand"], heavy(s + "LowerArm"))
            knuckle = next((b for b in (s + "MiddleProximal", s + "IndexProximal") if b in j), None)
            if knuckle:
                shell(s + "Palm", s + "Hand", j[s + "Hand"], j[knuckle], heavy(s + "Hand", *[b for b in rig.order if b.startswith(s) and b.endswith("Proximal") and "Thumb" not in b]))
        middle = (j["LeftUpperLeg"] + j["RightUpperLeg"]) / 2
        belt = min([c["points"][0, 2] for c in chains if c["cloth"] and c["parent"] == "Hips"], default=9.0)
        shell("Hips", "Hips", middle - Z * 0.05, j["Spine"], heavy("Hips", "Spine") & (weights[:, col["Hips"]] < 0.99) & (v[:, 2] < belt - 0.03))
        shell("Chest", "UpperChest", j["Chest"], j["Neck"], heavy("Spine", "Chest", "UpperChest", "LeftShoulder", "RightShoulder", "Neck") & (abs(v[:, 0]) < 0.6 * j["LeftUpperArm"][0]))
        knots = [c["points"][0] for c in chains if c["tail"] and c["hang"] >= FALLS and c["parent"] == "Head"]
        if knots:  # the head and its hair below the knot of a scarf, without the knot
            shell("Head", "Head", j["Head"], j["Head"] + Z * 0.1, heavy("Head") & (v[:, 2] < min(q[2] for q in knots)) & (np.min([np.linalg.norm(v - q, axis=1) for q in knots], 0) > 0.07))
        legs = [s + p for s in ("Left", "Right") for p in ("Thigh", "Shin")]

        # points of the cloth: for every curtain, and for every tail that hangs
        self.wide = m = max(len(c["bones"]) for c in chains)
        high = ["Chest"] + [s + p for s in ("Left", "Right") for p in ("Sleeve", "Arm", "Palm")]  # what a cloak lies on as well
        groups = [(name, [i for i, c in enumerate(chains) if c["cloth"] == name], 260, legs + ["Hips"] + (high if cloth.parent != "Hips" else [])) for name, cloth in rig.curtains.items()]
        for i, c in enumerate(chains):
            if c["tail"] and c["hang"] >= FALLS:
                groups.append((None, [i], 36, legs + ["Hips"] if c["parent"] == "Hips" else ["Head", "Chest"]))
        slot = {b: (i, k) for i, c in enumerate(chains) for k, b in enumerate(c["bones"])}
        ids, self.jobs, most = [], [], []
        for name, mine, n, near in groups:
            own = np.flatnonzero(weights[:, [col[b] for i in mine for b in chains[i]["bones"]]].sum(1) > 0.6)
            if not len(own):
                continue
            pick = own[spread(v[own], n)]
            at = np.arange(len(pick)) + sum(len(q) for q in ids)
            ids.append(pick)
            self.jobs += [(shells[s], at, s) for s in near if s in shells]
            sash = name is None and chains[mine[0]]["parent"] == "Hips"
            most += [self.ROOM + 0.010 * sash for s in near if s in shells]  # there is a coat between a sash and the leg
        ids = np.concatenate(ids) if ids else np.zeros(0, int)
        self.n = len(ids)
        if not self.n:
            return
        self.ids, q = ids, v[ids]
        w = weights[ids]
        best = np.argsort(-w, axis=1)[:, :5]
        self.w = np.take_along_axis(w, best, 1)
        self.w /= self.w.sum(1, keepdims=True)
        self.links = np.zeros_like(best)  # which link of which chain, or minus one: the bone that the chain hangs on
        self.off = np.zeros((*best.shape, 3))
        self.firm = {}
        self.hold = np.zeros((self.n, len(chains) * (m + 1)))
        for a in range(self.n):
            for b in range(best.shape[1]):
                bone, x = rig.order[best[a, b]], self.w[a, b]
                if bone in slot:
                    i, k = slot[bone]
                    p = chains[i]["points"]
                    e = p[k + 1] - p[k]
                    s = float(np.clip((q[a] - p[k]) @ e / (e @ e), -0.5, 1.5))
                    self.links[a, b], self.off[a, b] = i * m + k, q[a] - p[k] - s * e
                    self.hold[a, i * (m + 1) + k] += x * (1 - s)
                    self.hold[a, i * (m + 1) + k + 1] += x * s
                else:
                    self.links[a, b] = -1
                    self.off[a, b] = q[a] - j[bone]
                    self.firm.setdefault(bone, []).append((a, b))
        free = np.maximum(self.hold, 0) * np.array([k > 0 for _ in chains for k in range(m + 1)])
        self.reach = np.minimum(free / np.maximum((free * free).sum(1, keepdims=True), 1e-3), 1.0)
        # as near as it was at rest, but no more than this far off
        self.room = []
        for (s, at, name), limit in zip(self.jobs, most):
            _, far, skin, *_ = s.look(q[at], j[s.bone], np.eye(3))
            self.room.append(np.where(skin > 0, np.clip(far - skin, -0.20 if name in ("Hips", "Head", "Chest") else -0.01, limit), limit))

    def points(self, x, turned, g, p):
        """Where the points of the cloth are, for chains at x whose links are turned like this."""
        rest = np.zeros((self.n, 3))
        for bone, where in self.firm.items():
            a, b = np.array(where).T
            np.add.at(rest, a, self.w[a, b, None] * (self.off[a, b] @ g[bone].T + p[bone]))
        r = turned.reshape(-1, 3, 3)[self.links]
        rest += np.einsum("ab,abij,abj->ai", self.w * (self.links >= 0), r, self.off)
        return self.hold @ x.reshape(-1, 3) + rest, rest

    def push(self, q, g, p, least=-1.0):
        """How far every point has to move to lie on the body, not in it."""
        out = np.zeros_like(q)
        for (s, at, name), room in zip(self.jobs, self.room):
            way, far, skin, axis, short = s.look(q[at], p[s.bone], g[s.bone])
            room = np.maximum(room, least)
            inside = far < skin + room
            inside &= skin > 0
            if not inside.any():
                continue
            i = np.flatnonzero(inside)
            way, far, need = way[i], far[i], (skin + room)[i]
            if name.endswith("Thigh") or name.endswith("Shin"):  # over a raised thigh, not off to its side
                over = unit_rows((q[at[i]] - p["Hips"]) * [1, 1, 0]) + Z
                way_ = unit_rows(way + 0.6 * unit_rows(over - (over @ axis)[:, None] * axis))
                b = far * (way * way_).sum(1)
                d = way_ * (np.sqrt(np.maximum(b * b + need * need - far * far, 0)) - b)[:, None]
            else:
                d = way * (need - far)[:, None]
                if name.endswith("Sleeve") or name.endswith("Palm"):  # an elbow that comes back pushes a cloak away before it, not aside
                    trunk = g["UpperChest"] @ Z
                    off = q[at[i]] - p["UpperChest"]
                    behind = unit_rows(off - (off @ trunk)[:, None] * trunk) @ axis > 0.3
                    ahead = short[i] + room[i] + 0.01
                    d = np.where((behind & (ahead < self.DEEP))[:, None], axis * ahead[:, None], d)
            out[at[i]] = np.where((np.linalg.norm(out[at[i]], axis=1) > np.linalg.norm(d, axis=1))[:, None], out[at[i]], d)
        low = 0.010 - (q[:, 2] + out[:, 2])
        out[:, 2] += np.maximum(low, 0)
        return out

    def move(self, d):
        """The same for the joints of the chains: together they carry the points there."""
        far = np.linalg.norm(d, axis=1)
        on = far > 1e-4
        if not on.any():
            return None
        d, far, a = d[on], far[on], self.reach[on]
        a_ = a * far[:, None]
        most = np.where(a > 0.05, far[:, None], 0).max(0)
        return (a_.T @ d / np.maximum(np.maximum(a_.sum(0), most), 1e-6)[:, None]).reshape(-1, self.wide + 1, 3)


def lies(turn):
    """How far a bone that stands upright has gone down: 0 standing, 1 lying."""
    return 1 - np.clip((turn[2, 2] - 0.15) / 0.5, 0, 1)


def swing(rig, frames, fps, loop, touch=None, speed=0.0, layers=(), laid=False):
    """Simulate every loose chain through a clip and return its bone rotations per frame.

    frames: list of (rotations, positions). touch: what the cloth lies on.
    speed: how fast the character moves forward while the clip plays on the spot, for the wind: a number, or one for each frame.
    layers: [(bone, bone, radius, cloth)] clothes worn under this cloth, as wide thighs.
    laid: the cloth is spread out over someone who lies still, and the answer is where its joints end up.
    All chains are worked out together, one row for each; a chain with fewer links has still joints at its end.
    """
    chains = rig.chains
    if not chains:
        return [{} for _ in frames]
    n, sub, j = len(frames), 4, rig.joint
    dt, m = 1.0 / (fps * sub), max(len(c["bones"]) for c in chains)
    speed = np.broadcast_to(np.asarray(speed, float), n)
    pad = lambda x, last: np.concatenate([x, np.repeat(np.asarray(last)[None], m - len(x), 0)]) if len(x) < m else np.asarray(x)
    rest = np.array([np.concatenate([c["points"], np.repeat(c["points"][-1:], m + 1 - len(c["points"]), 0)]) for c in chains])
    lens = np.array([pad(c["lens"], 0.0) for c in chains])
    pull = np.array([pad(c["quick"] * dt * dt * c["grip"], 0.0) for c in chains])
    stray = np.radians([pad(c["stray"], 0.0) for c in chains])
    slow = np.array([np.log(c["drag"]) * dt for c in chains])[:, None, None]
    # a scarf or a sash has weight: it is modelled as the picture has it, but it wants to hang straight down
    sag = np.array([3.0 if c["tail"] and c["hang"] >= FALLS else 0.0 for c in chains])
    parents = [c["parent"] for c in chains]

    def goals(g, p):
        """Where every joint would hang by itself."""
        res, caught = np.empty_like(rest), np.zeros(len(chains))  # caught: 1 what lies between a body and the ground
        turned = {}
        for i, c in enumerate(chains):
            q = c["parent"]
            if (q, c["hang"]) not in turned:
                up = g[q] @ Z
                flat = lies(g[q])
                turned[q, c["hang"]] = partly(shortest(up, Z), (1 - flat) * c["hang"]) @ g[q], flat * c["hang"]
            way, sinks = turned[q, c["hang"]]
            top = p[q] + g[q] @ (rest[i, 0] - j[q])
            caught[i] = lies(g[q]) * np.clip((0.03 - top[2]) / 0.05, 0, 1)
            sinks = sinks * (1 - caught[i]) * (not laid)
            links = np.diff(rest[i], axis=0) @ way.T
            if laid and c["cloth"] and q == "Hips":  # a leg that has fallen to the side takes its part of the coat along
                x, y, _ = rest[i, 0] - j["Hips"]
                leg = ("Left" if x > 0 else "Right") + "UpperLeg"
                links = links @ partly(g[leg] @ g[q].T, 0.8 * np.clip((np.arctan2(abs(x), y) - 0.3) / 1.6, 0, 1)).T
            links[:, 2] -= (1.5 * sinks + sag[i]) * lens[i]  # lying down, cloth lies along the body and sinks on whatever is below it
            links = unit_rows(links) * lens[i][:, None]
            res[i] = top + np.concatenate([np.zeros((1, 3)), np.cumsum(links, 0)])
        return res, caught

    def turns(g, x):
        """How every link is turned when the joints are at x."""
        q = np.array([g[b] for b in parents])
        out = np.empty((len(chains), m, 3, 3))
        for k in range(m):
            q = turning_to(np.einsum("nij,nj->ni", q, rest[:, k + 1] - rest[:, k]), x[:, k + 1] - x[:, k]) @ q
            out[:, k] = q
        return out

    def whole(x):
        for k in range(1, m + 1):
            x[:, k] = x[:, k - 1] + unit_rows(x[:, k] - x[:, k - 1]) * lens[:, k - 1, None]

    under = []  # for each layer how far every joint of every chain stays off it: minus one where it doesn't matter
    for a, b, r, name in layers:
        near = -np.ones((len(chains), m))
        for i, c in enumerate(chains):
            if c["cloth"] == name:
                near[i, : len(c["bones"])] = r * (0.75 if laid else 1) + c["room"]  # what is worn under it lies flat as well
        under.append((a, b, near))
    if touch is not None and not touch.n:
        touch = None
    needs = {s.bone for s, *_ in touch.jobs} | set(touch.firm) if touch else set()
    needs |= {b for q in under for b in q[:2]} | {"Hips", "LeftUpperLeg", "RightUpperLeg", *parents}
    beside = np.array([(i - 1, i, i + 1) for i in range(1, len(chains) - 1) if len({chains[k]["cloth"] for k in (i - 1, i, i + 1)}) == 1 and chains[i]["cloth"]], int).reshape(-1, 3)
    now = frames[0]
    fast = went = speed[-1] if loop else speed[0]
    aim, stuck = goals(*now)
    x, old, before = aim.copy(), aim.copy(), now
    kept = np.empty((n, *x.shape))
    rested, sheet = np.zeros(len(chains)), np.array([bool(c["cloth"]) for c in chains])
    leant = np.zeros_like(stray)  # what lies on a raised leg may leave the way it hangs as far as the leg asks
    lay = None  # a coat that crumples in a fall would stay crumpled, so where it ends is worked out first
    if laid:
        stray, pull = stray + np.pi, pull * 0.1  # by its own weight, whichever way that is
    elif not loop and lies(frames[-1][0]["Hips"]) > 0.9 and any(c["cloth"] for c in chains):
        g, at = frames[-1]
        lay = (swing(rig, [frames[-1]] * fps, fps, False, touch, 0.0, layers, True) - at["Hips"]) @ g["Hips"]
    lain = np.zeros(len(chains))
    for i, keep in [(i, False) for i in (range(n) if loop else [0] * 20 * (not laid))] + [(i, True) for i in range(n)]:
        now = frames[i]
        new, caught = goals(*now)
        went, fast = fast, speed[i]
        flat = np.array([lies(now[0][c["parent"]]) for c in chains])
        down = np.array([bool(c["tail"]) for c in chains]) & (flat > 0.9)
        round_ = {b: angle_axis(now[0][b] @ before[0][b].T) for b in needs}
        for s in range(1, sub + 1):
            a = s / sub
            at = {b: before[1][b] * (1 - a) + now[1][b] * a for b in needs}
            r = {b: about(k, w * a) @ before[0][b] for b, (w, k) in round_.items()}
            goal = aim * (1 - a) + new * a
            pin = stuck * (1 - a) + caught * a
            if len(beside):  # neighbouring strips of one cloth pull each other along
                off = x - goal
                x[beside[:, 1], 1:] += (0.02 if laid else 0.10) * (off[beside[:, 0]] + off[beside[:, 2]] - 2 * off[beside[:, 1]])[:, 1:]
            # through still air: when he speeds up or stops, the cloth would rather go on as it went. Air hardly slows what moves slowly
            v = x - old - np.array([0, (went + (fast - went) * (a - 1 / sub)) * dt, 0])
            v *= np.exp(slow * np.minimum(np.sqrt((v * v).sum(-1, keepdims=True)) / dt / 6.0, 1.0))
            v += np.array([0, (went + (fast - went) * a) * dt, 0])
            along = (new - aim) / sub  # and cloth rubs against cloth, so it goes along with what it hangs on
            v = along + (v - along) * np.exp(slow)
            if laid:  # it only sinks, slower and slower
                v[:] = 0, 0, -0.010 * (1 - i / n)
            last, old = x, x.copy()
            x = x + v
            x[:, 1:] += (goal[:, 1:] - x[:, 1:]) * pull[..., None]
            x[:, 0] = goal[:, 0]
            whole(x)
            for k in range(1, m + 1):  # cloth has weight: by itself it only strays so far from how it hangs
                way, d = unit_rows(goal[:, k] - goal[:, k - 1]), unit_rows(x[:, k] - x[:, k - 1])
                x[:, k] = x[:, k - 1] + towards(way, d, np.maximum(stray, leant)[:, k - 1]) * lens[:, k - 1, None]
            for bone, end, near in under:
                p0, e = at[bone], at[end] - at[bone]
                q = x[:, 1:]
                d = q - p0 - np.clip(((q - p0) @ e) / (e @ e), 0, 1)[..., None] * e
                far = np.sqrt((d * d).sum(-1))
                x[:, 1:] += np.where((far < near)[..., None], d * (near / np.maximum(far, 1e-6) - 1)[..., None], 0)
            whole(x)
            if touch:
                was = x.copy()
                q, rest_ = touch.points(x, turns(r, x), r, at)
                loose = np.clip(1 - 6 * touch.hold @ np.repeat(pin, m + 1), 0, 1)[:, None]  # nor does it push its neighbours
                for _ in range(5):
                    more = touch.move(touch.push(q, r, at, 0.0 if laid else -1.0) * loose)
                    if more is None:
                        break
                    x += more
                    whole(x)
                    q = touch.hold @ x.reshape(-1, 3) + rest_
                # what is in the way stops the cloth but doesn't throw it
                d = x - was
                old += d
                d = unit_rows(d)
                old += np.minimum(((x - old) * d).sum(-1, keepdims=True), 0) * d
                leant = np.arccos(np.clip((unit_rows(np.diff(goal, axis=1)) * unit_rows(np.diff(x, axis=1))).sum(-1), -1, 1))
            else:
                x[:, 1:, 2] = np.maximum(x[:, 1:, 2], 0.015)
                whole(x)
            if pin.any():  # it can't go anywhere but along with him
                x += (goal - x) * pin[:, None, None]
                whole(x)
            lain = np.where(sheet & (flat > 0.5), np.minimum(lain + dt / SETTLES, 1.0), 0.0)
            if lay is not None and lain.any():
                x += (lay @ r["Hips"].T + at["Hips"] - x) * lain[:, None, None] ** 2
                whole(x)
            rested = np.where(down, np.minimum(rested + dt / RESTS, 1.0), 0.0)
            if rested.any():
                x += (last + along - x) * rested[:, None, None] ** 2
                whole(x)
        before, aim, stuck = now, new, caught
        if keep:
            kept[i] = x
    if laid:
        return kept[-1]
    out = [{} for _ in frames]
    for t in range(n):
        r = turns(frames[t][0], kept[t])
        for i, c in enumerate(chains):
            for k, b in enumerate(c["bones"]):
                out[t][b] = r[i, k]
    if loop:
        out[-1] = out[0]
    return out

"""Moves made from a few key poses. The same keys play on any body.

A key says where the hips, feet and hands are and where the weapon points; the body works out the
joints. Distances are in body units (hip height for legs, arm length for arms), so a mallard and a
wolfkin share every move and nobody's feet slide. Axes in keys: forward, left, up. Angles in
degrees: turn left, lean forward, lean right.
"""

import math

import numpy as np

V = lambda *a: np.array(a, float)


def unit(v):
    return v / max(np.linalg.norm(v), 1e-9)


def rot(axis, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return {"x": V([1, 0, 0], [0, c, -s], [0, s, c]), "y": V([c, 0, s], [0, 1, 0], [-s, 0, c]), "z": V([c, -s, 0], [s, c, 0], [0, 0, 1])}[axis]


def about(axis, deg):
    k = unit(axis)
    m = V([0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0])
    a = math.radians(deg)
    return np.eye(3) + math.sin(a) * m + (1 - math.cos(a)) * m @ m


world = lambda v: V(v[1], -v[0], v[2])  # (forward, left, up) -> model axes (x left, -y forward)
turn = lambda yaw, pitch, roll: rot("z", yaw) @ rot("x", pitch) @ rot("y", roll)


def frame(d, pole):
    d = unit(d)
    p = unit(pole - d * (pole @ d))
    return np.stack([d, p, np.cross(d, p)], 1)


def angle_axis(r):
    a = math.acos(max(-1, min(1, (np.trace(r) - 1) / 2)))
    if a < 1e-6:
        return 0.0, V(0, 0, 1)
    if a > math.pi - 1e-4:
        w, x = np.linalg.eigh((r + r.T) / 2)
        return math.degrees(a), x[:, -1]
    return math.degrees(a), V(r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]) / (2 * math.sin(a))


def partly(r, t):
    a, k = angle_axis(r)
    return about(k, a * t)


def shortest(a, b, most=180):
    a, b = unit(a), unit(b)
    k = np.cross(a, b)
    s = np.linalg.norm(k)
    if s < 1e-6:
        return np.eye(3)
    return about(k, min(math.degrees(math.atan2(s, a @ b)), most))


def quat(r):
    w = math.sqrt(max(0, 1 + r[0, 0] + r[1, 1] + r[2, 2])) / 2
    if w > 0.1:
        return V(w, (r[2, 1] - r[1, 2]) / (4 * w), (r[0, 2] - r[2, 0]) / (4 * w), (r[1, 0] - r[0, 1]) / (4 * w))
    i = int(np.argmax(np.diag(r)))
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(max(1e-12, 1 + r[i, i] - r[j, j] - r[k, k])) * 2
    q = np.zeros(4)
    q[0], q[1 + i] = (r[k, j] - r[j, k]) / s, s / 4
    q[1 + j], q[1 + k] = (r[j, i] + r[i, j]) / s, (r[k, i] + r[i, k]) / s
    return q


FINGERS = ("Thumb", "Index", "Middle", "Ring", "Little")


class Body:
    """Turns one key pose into bone rotations for one skeleton."""

    def __init__(self, rig):
        j = self.j = rig.joint
        self.rig = rig
        loose = {b for c in rig.chains for b in c["bones"]}
        # the left side comes last: a left hand on a two-handed weapon follows the right hand
        self.order = sorted((b for b in rig.order if b not in loose), key=lambda b: b.startswith("Left"))
        self.leg = (j["LeftUpperLeg"][2] - j["LeftFoot"][2]) / 0.80
        self.ankle = j["LeftFoot"][2]
        n = np.linalg.norm
        self.arm = (n(j["RightLowerArm"] - j["RightUpperArm"]) + n(j["RightHand"] - j["RightLowerArm"])) / 0.52
        st = rig.stance
        self.apart = st.get("apart", j["LeftFoot"][0] / 0.12)  # feet: wide bodies stand wider
        self.broad = st.get("broad", j["LeftUpperArm"][0] / 0.17)  # hands: clear of a broad chest
        self.belly = st.get("belly", 0.0)  # how much further out in front the hands must stay
        self.hang = j["LeftUpperArm"][2] - j["UpperChest"][2]
        self.ball, self.heel = {}, {}
        for s in ("Left", "Right"):
            a = j[s + "Foot"]
            self.ball[s] = (j[s + "Toes"] - a) * V(1, 1, 0) - V(0, 0, self.ankle)
            self.heel[s] = V(0, st.get("heel", 0.055 * self.leg), -self.ankle)

    def limb(self, a, m, e, pa, target, pole, rest_pole):
        j = self.j
        l1, l2 = np.linalg.norm(j[m] - j[a]), np.linalg.norm(j[e] - j[m])
        d = target - pa
        far = min(max(np.linalg.norm(d), abs(l1 - l2) + 0.02), (l1 + l2) * 0.997)
        d = unit(d)
        p = unit(pole - d * (pole @ d))
        c = (l1 * l1 + far * far - l2 * l2) / (2 * l1 * far)
        mid = pa + l1 * (c * d + math.sqrt(max(0, 1 - c * c)) * p)
        end = pa + far * d
        return frame(mid - pa, p) @ frame(j[m] - j[a], rest_pole).T, frame(end - mid, p) @ frame(j[e] - j[m], rest_pole).T

    def hand_target(self, chest, r, k, side):
        h = np.array(k["h" + side], float)
        t = world(V(h[0] * self.arm + self.belly * min(max(h[0] / 0.25, 0), 1), h[1] * self.arm * self.broad, h[2] * self.arm))
        return chest + (r @ t if k.get("own", 0) > 0.5 else t) + V(0, 0, self.hang)

    def pose(self, k):
        j, rig = self.j, self.rig
        g, p, leg, arm = {"Root": np.eye(3)}, {"Root": np.zeros(3)}, {}, {}
        hip = turn(*k["hr"])
        chest = hip @ turn(*k["ch"])
        look = k["look"]
        head = chest @ turn(look[0], look[1], k.get("hroll", 0)) if k.get("limp", 0) > 0.5 else turn(look[0], look[1], k.get("hroll", 0))
        bend = hip.T @ chest
        fixed = {"Hips": hip, "Spine": hip @ partly(bend, 0.35), "Chest": hip @ partly(bend, 0.75), "UpperChest": chest}
        fixed["Neck"], fixed["Head"] = chest @ partly(chest.T @ head, 0.5), head
        at = j["Hips"] + world(V(k["hip"][0], k["hip"][1], k["hip"][2]) * self.leg)
        for b in self.order[1:]:
            q = rig.parent[b]
            p[b] = at if b == "Hips" else p[q] + g[q] @ (j[b] - j[q])
            s = "Left" if b.startswith("Left") else "Right" if b.startswith("Right") else ""
            sd, name, m = s[:1], b[len(s) :], 1 if s == "Left" else -1
            if b in fixed:
                g[b] = fixed[b]
            elif name == "Shoulder":
                h = k["h" + sd]
                up, ahead = max(0, min(1, (h[2] + 0.05) / 0.5)), max(0, min(1, h[0] / 0.6))
                g[b] = chest @ rot("y", -22 * up * m) @ rot("z", -12 * ahead * m)
            elif name == "UpperLeg":
                f = np.array(k["f" + sd], float)
                yaw, pitch = k[f"f{sd}r"]
                foot = rot("z", yaw) @ rot("x", pitch)
                t = world(V(f[0] * self.leg, f[1] * self.apart, 0))
                t[2] = f[2] * self.leg + self.ankle
                # the foot rolls over its ball or its heel, which stays where it is
                roll = self.ball[s] if pitch > 0 else self.heel[s]
                t = t + rot("z", yaw) @ roll - foot @ roll
                pole = rot("z", yaw * 0.6 + k["hr"][0] * 0.4) @ V(0, -1, 0) + V(0, 0, k.get("kn", 0))
                g[b], low = self.limb(b, s + "LowerLeg", s + "Foot", p[b], t, pole, V(0, -1, 0))
                leg[s] = (low, foot)
            elif name == "LowerLeg":
                g[b] = leg[s][0]
            elif name == "Foot":
                g[b] = leg[s][1]
            elif name == "Toes":
                bend_ = max(0.0, min(45.0, k[f"f{sd}r"][1])) if k["f" + sd][2] < 0.25 else 0
                g[b] = g[q] @ rot("x", -bend_)
            elif name == "UpperArm":
                t = self.hand_target(p["UpperChest"], chest, k, sd)
                if sd == "L" and k.get("two", 0) > 0.01:  # the left hand holds the same weapon
                    grip, dir_ = self.right_grip(p, g, k)
                    t = grip + dir_ * k["two"] * self.arm - self.palm_offset(dir_, "Left", p[b], grip + dir_ * k["two"] * self.arm)
                t[2] = max(t[2], 0.04)
                u, low = j[s + "LowerArm"] - j[b], j[s + "Hand"] - j[s + "LowerArm"]
                rest_pole = -(low - unit(u) * (low @ unit(u))) + V(0, 0.02, 0)
                pole = world(np.array(k["e" + sd], float))
                g[b], arm[s] = self.limb(b, s + "LowerArm", s + "Hand", p[b], t, pole, rest_pole)
            elif name == "LowerArm":
                g[b] = arm[s]
            elif name == "Hand":
                want = k.get("s" + ("w" if sd == "R" else "l"))
                two = sd == "L" and k.get("two", 0) > 0.01
                if two:
                    want = k["sw"]
                fold = g[q]
                if want is not None and np.linalg.norm(want) > 0.1:
                    dir_ = world(np.array(want, float))
                    dir_ = chest @ dir_ if k.get("own", 0) > 0.5 else dir_
                    fold = shortest(fold @ rig.shaft[s], dir_, 125 if two else 90) @ fold
                g[b] = fold
                # half of the hand's twist goes into the forearm, as in a real arm
                y = rig.direction(q)
                r = g[q].T @ fold
                a, axis = angle_axis(r)
                twist = 2 * math.degrees(math.atan2(math.sin(math.radians(a / 2)) * (axis @ y), math.cos(math.radians(a / 2))))
                twist = (twist + 180) % 360 - 180
                g[q] = g[q] @ about(y, twist * 0.5)
            elif any(f in name for f in FINGERS):
                curl = k.get("g" + sd, 0.9)
                thumb = "Thumb" in name
                step = (22 if thumb else 78) if "Proximal" in name else (45 if thumb else 88)
                axis = np.cross(rig.direction(b), rig.palm[s])
                if thumb:
                    axis = np.cross(rig.direction(b), rig.palm[s] * 0.7 + rig.shaft[s] * -0.7)
                g[b] = g[q] @ about(axis, step * (0.12 + 0.88 * curl) - getattr(rig, "curled", {}).get(b, 0))
            else:
                g[b] = g[q]
        if k.get("ry"):  # the whole body turns: root motion
            r = rot("z", k["ry"])
            g, p = {b: r @ x for b, x in g.items()}, {b: r @ x for b, x in p.items()}
        return g, p

    def right_grip(self, p, g, k):
        s = "Right"
        # the right arm is worked out first, so its hand is known
        return p[s + "Hand"] + g[s + "Hand"] @ (self.j[s + "Grip"] - self.j[s + "Hand"]), g[s + "Hand"] @ self.rig.shaft[s]

    def palm_offset(self, dir_, s, shoulder, grip):
        """From the wrist to the middle of the closed hand, for a hand that holds a shaft."""
        size = np.linalg.norm(self.j[s + "Grip"] - self.j[s + "Hand"])
        d = unit(grip - shoulder)
        d = unit(d - dir_ * (d @ dir_) * 0.8)
        return d * size


# --- playing keys -------------------------------------------------------------------------------
def smooth_curve(t_keys, y_keys, t):
    """Smooth through the keys, still where two keys are the same (no overshoot)."""
    T, Y = np.array(t_keys, float), np.array(y_keys, float)
    n = len(T)
    if n == 1 or t <= T[0]:
        return Y[0]
    if t >= T[-1]:
        return Y[-1]
    h = np.diff(T)[:, None]
    d = np.diff(Y, axis=0) / h
    m = np.zeros_like(Y)
    for i in range(1, n - 1):
        w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
        ok = d[i - 1] * d[i] > 0
        m[i] = np.where(ok, (w1 + w2) / (w1 / np.where(ok, d[i - 1], 1) + w2 / np.where(ok, d[i], 1)), 0)
    i = int(np.searchsorted(T, t, side="right") - 1)
    u = (t - T[i]) / h[i][0]
    return (2 * u**3 - 3 * u * u + 1) * Y[i] + (u**3 - 2 * u * u + u) * h[i] * m[i] + (3 * u * u - 2 * u**3) * Y[i + 1] + (u**3 - u * u) * h[i] * m[i + 1]


class Clip:
    """keys: {time: {channel: value}}, only what changes. base: the pose everything starts from.

    stop: (time, length) freezes the blow for a moment. breathe: small life while standing.
    pose_at: a function of time instead of keys, for walk and run. face: {time: {shape: amount}}.
    """

    def __init__(self, name, length, keys=None, base=None, loop=False, stop=None, breathe=1.0, pose_at=None, face=None, speed=0.0, holds=None, hit=None):
        self.name, self.length, self.loop, self.stop, self.breathe = name, length, loop, stop, breathe
        self.base, self.keys, self.pose_at, self.face = dict(base or {}), keys or {}, pose_at, face or {}
        self.speed, self.holds, self.hit = speed, holds, hit

    def channels(self):
        ch = {c: ([0.0], [np.atleast_1d(v).astype(float)]) for c, v in self.base.items()}
        for t in sorted(self.keys):
            for c, v in self.keys[t].items():
                v = np.atleast_1d(v).astype(float)
                if c not in ch:
                    ch[c] = ([0.0], [v * 0])
                if t <= 0:
                    ch[c][1][0] = v
                else:
                    ch[c][0].append(t)
                    ch[c][1].append(v)
        return ch

    def poses(self, fps=30, wide=1.0):
        """wide: how much wider than long this body's step units are (Body.apart / Body.leg)."""
        n = int(round(self.length * fps))
        ch = self.channels()
        out = []
        for i in range(n + 1):
            t = i / fps
            if self.stop and t > self.stop[0]:
                t = max(self.stop[0], t - self.stop[1])
            k = {c: smooth_curve(*tv, t) for c, tv in ch.items()}
            if self.pose_at:
                k.update({c: np.atleast_1d(v).astype(float) for c, v in self.pose_at(t / self.length).items()})
            k = {c: float(v[0]) if len(v) == 1 else np.array(v) for c, v in k.items()}
            if self.breathe:
                turns = max(1, round(self.length * 0.42)) if self.loop else self.length * 0.42
                b = math.sin(2 * math.pi * turns * t / self.length) * self.breathe
                k["ch"] = k["ch"] + V(0, 1.1 * b, 0)
                k["hip"] = k["hip"] + V(0, 0, 0.004 * b)
            out.append(k)
        return out if self.loop else planted(out, wide)


def planted(poses, wide=1.0, up=0.02):
    """Feet that touch the ground stay exactly where they are; all travel happens in the air."""
    for s in "RL":
        yaw = np.array([k.get("ry", 0.0) for k in poses])
        at = np.array([(rot("z", y) @ world(V(k["f" + s][0], k["f" + s][1] * wide, 0)))[:2] for k, y in zip(poses, yaw)])
        turn_ = np.array([k[f"f{s}r"][0] for k in poses]) + yaw
        air = np.array([k["f" + s][2] > up for k in poses])
        edges = np.flatnonzero(np.diff(np.r_[1, air.astype(int), 1]))
        runs = list(zip(edges[::2], edges[1::2]))  # frames on the ground: from, up to
        last = len(poses)
        rest = lambda x, a, b, last=last: x[0] if a == 0 else x[-1] if b == last else np.median(x[a:b], 0)
        spot = [rest(at, a, b) for a, b in runs]
        face = [rest(turn_, a, b) for a, b in runs]
        whirl = np.ptp(yaw) > 1
        for (a, b), q, w in zip(runs, spot, face):
            at[a:b] = q
            if whirl:
                turn_[a:b] = w
        for i in range(len(runs) - 1):
            a, b = runs[i][1], runs[i + 1][0]
            u = (np.arange(a, b) - a + 1) / (b - a + 1)
            u = u * u * (3 - 2 * u)
            at[a:b] = spot[i] + (spot[i + 1] - spot[i]) * u[:, None]
            if whirl:
                turn_[a:b] = face[i] + (face[i + 1] - face[i]) * u
        for k, y, q, w in zip(poses, yaw, at, turn_):
            r = rot("z", -y) @ V(q[0], q[1], 0)
            k["f" + s] = V(-r[1], r[0] / wide, max(k["f" + s][2], 0))
            k[f"f{s}r"] = V(w - y, k[f"f{s}r"][1])
    return poses


# --- cloth, tails and hair that follow by themselves -------------------------------------------------
def swing(rig, frames, fps, loop, hard, speed=0.0):
    """Simulate every loose chain through a clip and return its bone rotations per frame.

    A chain is drawn towards its rest shape. That shape follows the body's turning fully, but its
    leaning only partly (`hang`: 1 hangs straight down like heavy cloth, 0 sticks out like a tail).
    frames: list of (rotations, positions). hard: [(bone, bone, radius, cloth)] limbs that this cloth, or None for all, may not enter.
    speed: how fast the character moves forward while the clip plays on the spot, for the wind.
    """
    chains = rig.chains
    if not chains:
        return [{} for _ in frames]
    n, sub, j = len(frames), 4, rig.joint
    dt = 1.0 / (fps * sub)
    z = V(0, 0, 1)

    def goals(c, g, p):
        q = c["parent"]
        up = g[q] @ z
        lean = np.clip((up[2] - 0.15) / 0.5, 0, 1) * c["hang"]  # lying down, cloth lies along the body
        r = partly(shortest(up, z), lean) @ g[q]
        return p[q] + g[q] @ (c["points"][0] - j[q]) + (c["points"] - c["points"][0]) @ r.T

    def radii(c, bone, end, r, room=None):
        """How far each joint of a chain stays from a limb: (hanging, raised). Beside a hanging limb it may come as near
        as it was at rest; off a raised one it keeps the limb's thickness and half of `room`, or up to all of it if it
        hung that far off: any nearer, and the limb shows between two chains."""
        p, e = c["points"][1:], j[end] - j[bone]
        t = np.clip(((p - j[bone]) @ e) / (e @ e), 0, 1)
        rest = np.linalg.norm(p - j[bone] - t[:, None] * e, axis=1)
        most = r + (c["room"] if room is None else room)
        return np.minimum(rest, most), np.clip(rest, (r + most) / 2, most)

    for c in chains:
        away = c["points"][-1] - j["Hips"]
        c["out"] = unit(V(away[0], away[1], 0))

    def solids(c):
        """The limbs a chain stays off, and how far each of its joints stays from them."""
        if c["tail"]:
            return []
        out = [(a, b, radii(c, a, b, r), q) for a, b, r, q in hard if q in (None, c["cloth"])]
        if c["room"] and c["parent"] != "Hips":  # his back, when he leans forward: never closer than at rest
            out += [(a, b, [np.minimum(radii(c, a, b, 0.0, 9.0)[0], 0.30)] * 2, None) for a, b in (("Hips", "Chest"), ("Chest", "Neck"))]
        return out

    keeps = [solids(c) for c in chains]
    beside = [(i - 1, i, i + 1) for i in range(1, len(chains) - 1) if len({chains[k]["cloth"] for k in (i - 1, i, i + 1)}) == 1 and chains[i]["cloth"]]
    now = frames[0]
    aim = [goals(c, *now) for c in chains]
    state = [[x.copy(), x.copy()] for x in aim]
    out = [None] * n
    start = range(n) if loop else [0] * 20
    air = V(0, speed * dt, 0)
    before = now
    for i, keep in [(i, False) for i in start] + [(i, True) for i in range(n)]:
        now = frames[i]
        new = [goals(c, *now) for c in chains]
        for s in range(1, sub + 1):
            a = s / sub
            at = {b: before[1][b] * (1 - a) + now[1][b] * a for b in now[1]}
            goal_now = [g0 * (1 - a) + g1 * a for g0, g1 in zip(aim, new)]
            for i0, i1, i2 in beside:  # neighbouring strips of one cloth pull each other along
                off = [state[q][0] - goal_now[q] for q in (i0, i1, i2)]
                state[i1][0][1:] += (0.10 * (off[0] + off[2] - 2 * off[1]))[1:]
            for c, st, goal, keep_off in zip(chains, state, goal_now, keeps):
                x, old = st
                lens = c["lens"]
                v = air + (x - old - air) * c["drag"] ** dt
                old = x.copy()
                x = x + v
                x[1:] += (goal[1:] - x[1:]) * (c["quick"] * dt * dt * c["grip"])[:, None]
                x[0] = goal[0]
                out_ = now[0][c["parent"]] @ c["out"]
                standing = np.clip((at["Hips"][2] / j["Hips"][2] - 0.35) / 0.3, 0, 1)  # what is worn underneath falls flat with its wearer
                for _ in range(3):
                    for bone, end, (near, off), only in keep_off:
                        p0, e = at[bone], at[end] - at[bone]
                        raised = np.clip((1 - unit(e) @ now[0]["Hips"] @ unit(j[end] - j[bone])) / 0.29, 0, 1)  # all of it from 45 degrees on
                        r = (near + (off - near) * raised) * (standing if only else 1)
                        t = np.clip(((x[1:] - p0) @ e) / (e @ e), 0, 1)
                        d = x[1:] - p0 - t[:, None] * e
                        far = np.linalg.norm(d, axis=1)
                        inside = far < r
                        if inside.any():
                            n = d / np.maximum(far, 1e-6)[:, None]
                            if c["room"]:  # over a raised thigh, not off to its side
                                over = out_ + z
                                n = n + unit(over - (over @ e) / (e @ e) * e)
                                n /= np.maximum(np.linalg.norm(n, axis=1), 1e-6)[:, None]
                            b = (d * n).sum(1)
                            x[1:][inside] += (n * (np.sqrt(np.maximum(b * b + r * r - far * far, 0)) - b)[:, None])[inside]
                    x[1:, 2] = np.maximum(x[1:, 2], 0.015)
                    for k in range(1, len(x)):
                        d = x[k] - x[k - 1]
                        x[k] = x[k - 1] + d / max(np.linalg.norm(d), 1e-9) * lens[k - 1]
                for k in range(1, len(x)):  # cloth has weight: it only strays so far from how it hangs
                    way = goal[k] - goal[k - 1]
                    d = shortest(way, x[k] - x[k - 1], c["stray"][k - 1]) @ way
                    x[k] = x[k - 1] + unit(d) * lens[k - 1]
                st[0], st[1] = x, old
        before, aim = now, new
        if keep:
            res = {}
            for c, (x, _) in zip(chains, state):
                q = now[0][c["parent"]]
                for k, b in enumerate(c["bones"]):
                    q = shortest(q @ (c["points"][k + 1] - c["points"][k]), x[k + 1] - x[k]) @ q
                    res[b] = q
            out[i] = res
    if loop:
        out[-1] = out[0]
    return out


def bake(rig, clip, skin, fps=30, hard=()):
    """All bone rotations for a clip: [(rotations relative to rest, hips position)], plus checks.

    skin: (points, weights) used to keep the body on top of the ground.
    """
    body = Body(rig)
    frames = []
    pts, w = skin
    keep = [rig.order.index(b) for b in body.order]
    for k in clip.poses(fps, body.apart / body.leg):
        g, p = body.pose(k)
        low = 1e9
        z = np.zeros(len(pts))
        for b, i in zip(body.order, keep):
            on = w[:, i] > 0
            if on.any():
                z[on] += w[on, i] * ((pts[on] - rig.joint[b]) @ g[b].T + p[b])[:, 2]
        low = z.min()
        if low < -0.004 and k.get("floor", 1) > 0.5:
            p = {b: q + V(0, 0, -low - 0.004) for b, q in p.items()}
            p["Root"] = np.zeros(3)
        frames.append((g, p))
    loose = swing(rig, frames, fps, clip.loop, hard, clip.speed * body.leg)
    return [({**g, **more}, p["Hips"]) for (g, p), more in zip(frames, loose)], frames

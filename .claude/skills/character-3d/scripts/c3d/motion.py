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
        self.ball, self.heel, self.edge, self.twist = {}, {}, {}, {}
        for s in ("Left", "Right"):
            knuckles = [j[s + f + "Proximal"] for f in FINGERS[1:] if s + f + "Proximal" in j]
            along, shaft = unit(np.mean(knuckles, 0) - j[s + "Hand"]), rig.shaft[s]
            self.edge[s] = unit(along - shaft * (along @ shaft))
            a = j[s + "Foot"]
            self.ball[s] = (j[s + "Toes"] - a) * V(1, 1, 0) - V(0, 0, self.ankle)
            self.heel[s] = V(0, st.get("heel", 0.055 * self.leg), -self.ankle)

    def leg_again(self, s, g, p, knee, ankle):
        """The hip has moved: the same foot, the knee on the same side. g, p are changed in place."""
        j, up, low, foot = self.j, s + "UpperLeg", s + "LowerLeg", s + "Foot"
        hip, way = p[up], knee - (p[up] + ankle) / 2
        for _ in range(2):
            g[up], g[low] = self.limb(up, low, foot, hip, ankle, way, V(0, -1, 0))
            p[low] = hip + g[up] @ (j[low] - j[up])
            way = self.on_the_floor(hip, ankle, p[low], 1 if s == "Left" else -1)
            if way is None:
                break
        p[foot] = p[low] + g[low] @ (j[foot] - j[low])
        p[s + "Toes"] = p[foot] + g[foot] @ (j[s + "Toes"] - j[foot])

    def on_the_floor(self, hip, foot, knee, side):
        """A knee that would go into the ground slides outwards along it. Returns which way it then points, or None."""
        thick = 0.082 * self.leg
        if knee[2] >= thick:
            return None
        way = unit(foot - hip)
        middle = hip + way * ((knee - hip) @ way)
        u = knee - middle
        w = np.cross(way, u)
        turns = np.radians(np.arange(0, 121, 2.0))
        w = w * (1 if w[0] * side > 0 else -1)
        high = middle[2] + u[2] * np.cos(turns) + w[2] * np.sin(turns)
        k = int(np.argmax(high >= thick)) if (high >= thick).any() else int(high.argmax())
        if k:  # between the two steps
            a = turns[k - 1] + (turns[k] - turns[k - 1]) * np.clip((thick - high[k - 1]) / max(high[k] - high[k - 1], 1e-9), 0, 1)
            return u * math.cos(a) + w * math.sin(a)
        return None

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

    def lifted(self, s, hip, spot, yaw, pitch, up, spin=0.0):
        """The foot's pitch and where the ankle is. A heel comes up by itself when the leg can't reach the ground any more.
        spin: how far the foot has turned on its ball since it was put down."""
        j = self.j
        most = 0.9965 * (np.linalg.norm(j[s + "LowerLeg"] - j[s + "UpperLeg"]) + np.linalg.norm(j[s + "Foot"] - j[s + "LowerLeg"]))

        def ankle(a):
            r = rot("z", yaw)
            foot = r @ rot("z", spin) @ rot("x", a)
            roll = j[s + "Toes"] - j[s + "Foot"] if a > 0 or spin else self.heel[s]  # the toes lie still while the foot rolls off them; a heel rolls over its edge
            return spot + r @ roll - foot @ roll, foot

        a = pitch
        if np.linalg.norm(ankle(a)[0] - hip) > most and a >= 0:
            low, high = a, 78.0
            for _ in range(12):
                a = (low + high) / 2
                low, high = (a, high) if np.linalg.norm(ankle(a)[0] - hip) > most else (low, a)
            a = pitch + (high - pitch) * max(0.0, 1 - up / 0.05)  # `up`: a foot in the air hangs as its key says
        return (*ankle(a), a)

    def within_reach(self, poses, loop=False, spread=4):
        """A man driven back sinks between his feet: the hips go down as far as the leg in front needs to stand flat, and so
        early and slowly that nobody sees it happen. Without this its heel comes up until the boot stands on its toes."""
        need, j = np.zeros(len(poses)), self.j
        for i, k in enumerate(poses):
            if k.get("heels", 0) < 0.5 or np.max(k.get("drop", 0)) > 0:
                continue
            hip = turn(*k["hr"])
            for s in ("Left", "Right"):
                f, (yaw, pitch) = np.array(k["f" + s[0]], float), k[f"f{s[0]}r"]
                at = j["Hips"] + world(V(*k["hip"]) * self.leg) + hip @ (j[s + "UpperLeg"] - j["Hips"])
                spot = world(V(f[0] * self.leg, f[1] * self.apart, 0)) + V(0, 0, self.ankle)
                ahead = (at - spot)[1] / self.leg  # the figure looks along -y
                if f[2] > 0.02 or pitch < -3 or pitch > 25 or ahead < 0.1:
                    continue
                r = rot("z", yaw)
                roll = j[s + "Toes"] - j[s + "Foot"]
                d = spot + r @ (roll - rot("x", max(pitch, 0)) @ roll) - at
                most = 0.995 * (np.linalg.norm(j[s + "LowerLeg"] - j[s + "UpperLeg"]) + np.linalg.norm(j[s + "Foot"] - j[s + "LowerLeg"]))
                need[i] = max(need[i], -d[2] - math.sqrt(max(most**2 - d[0] ** 2 - d[1] ** 2, 0)))
        if need.max() <= 0:
            return poses
        wide = lambda x: np.r_[x[-2 * spread - 1 : -1], x, x[1 : 2 * spread + 1]] if loop else np.r_[np.full(2 * spread, x[0]), x, np.full(2 * spread, x[-1])]
        high = np.array([w.max() for w in np.lib.stride_tricks.sliding_window_view(wide(need), 2 * spread + 1)])
        down = np.lib.stride_tricks.sliding_window_view(high, 2 * spread + 1) @ np.full(2 * spread + 1, 1 / (2 * spread + 1))
        if not loop:  # and he begins and ends where the other moves do
            ends = np.arange(len(poses)) / spread
            down = down * np.minimum(np.minimum(ends, ends[::-1]), 1)
        return [{**k, "hip": k["hip"] - V(0, 0, d / self.leg)} for k, d in zip(poses, down)]

    def held(self, s, below, shaft, edge):
        """Hand and weapon for a wanted blade. below: how the forearm lies. The blade points where it should; the fingers let
        the hilt slip and the edge turns away as far as it takes to keep wrist and forearm within what a person can do."""
        d, y = unit(shaft), self.rig.direction(s + "LowerArm")
        fore = below @ y
        e = edge - d * (edge @ d)
        e = unit(e) if np.linalg.norm(e) > 1e-3 else unit(np.cross(d, V(1, 0, 0)))
        mine = np.stack([self.rig.shaft[s], self.edge[s], np.cross(self.rig.shaft[s], self.edge[s])], 1)
        blade = np.stack([d, e, np.cross(d, e)], 1) @ mine.T
        bend = math.degrees(math.asin(max(-1, min(1, d @ fore))))  # how far the blade leans towards the line of the forearm
        lean = min(0.0, max(-36.0, 30 - bend)) + max(0.0, min(30.0, -bend - 18))
        slip = about(mine[:, 2], lean)
        turns = np.arange(-120.0, 121.0, 8.0)
        r = below.T @ np.array([about(d, a) for a in turns]) @ blade @ slip
        twist = np.degrees(2 * np.arctan2((r[:, 2, 1] - r[:, 1, 2]) * y[0] + (r[:, 0, 2] - r[:, 2, 0]) * y[1] + (r[:, 1, 0] - r[:, 0, 1]) * y[2], 1 + np.trace(r, axis1=1, axis2=2)))
        twist = (twist + 180) % 360 - 180
        wrist = np.degrees(np.arccos(np.clip(r @ self.edge[s] @ y, -1, 1)))
        cost = (turns / 60) ** 2 + (np.maximum(np.abs(twist) - 60, 0) / 22) ** 2 + (np.maximum(wrist - 55, 0) / 22) ** 2
        w = np.exp((cost.min() - cost) * 4)
        blade = about(d, float(w @ turns / w.sum())) @ blade
        return blade @ slip, blade, lean

    def hand_target(self, chest, r, k, side):
        h = np.array(k["h" + side], float)
        t = world(V(h[0] * self.arm + self.belly * min(max(h[0] / 0.25, 0), 1), h[1] * self.arm * self.broad, h[2] * self.arm))
        own = min(max(k.get("own" + side, k.get("own", 0)), 0), 1)  # 1: the hand goes along with the chest
        at = chest + (r @ t) * own + t * (1 - own) + V(0, 0, self.hang)
        w = min(max(k.get("u" + side, 0), 0), 1)  # 1: the hand stays at a spot in the world
        return at * (1 - w) + world(np.array(k["p" + side], float)) * self.leg * w if w > 0 else at

    def pose(self, k):
        j, rig = self.j, self.rig
        g, p, leg, arm, rolled = {"Root": np.eye(3)}, {"Root": np.zeros(3)}, {}, {}, {}
        hip = turn(*k["hr"])
        chest = hip @ turn(*k["ch"])
        look = k["look"]
        limp = min(max(k.get("limp", 0), 0), 1)  # 0: he keeps his eyes where he wants them, 1: the head hangs on the chest
        head = partly(chest, limp) @ turn(look[0], look[1], k.get("hroll", 0))
        bend = hip.T @ chest
        fixed = {"Hips": hip, "Spine": hip @ partly(bend, 0.35), "Chest": hip @ partly(bend, 0.75), "UpperChest": chest}
        fixed["Neck"], fixed["Head"] = chest @ partly(chest.T @ head, 0.5), head
        at, blades = j["Hips"] + world(V(k["hip"][0], k["hip"][1], k["hip"][2]) * self.leg), {}
        lean, fist = {}, {}  # how far the hilt has slipped in each hand, and the hand that closes round it there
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
                more = k.get("sh" + sd, (0, 0))  # lifted, pushed forward
                g[b] = chest @ rot("y", (-22 * up - more[0]) * m) @ rot("z", (-12 * ahead - more[1]) * m)
            elif name == "UpperLeg":
                f = np.array(k["f" + sd], float)
                yaw, pitch = k[f"f{sd}r"]
                foot = rot("z", yaw) @ rot("x", pitch)
                t = world(V(f[0] * self.leg, f[1] * self.apart, 0))
                t[2] = f[2] * self.leg + self.ankle
                if k.get("heels", 0) > 0.5:
                    t, foot, pitch = self.lifted(s, p[b], t, yaw, pitch, f[2], k.get("spin" + sd, 0))
                else:
                    # the foot rolls over its ball or its heel, which stays where it is
                    roll = self.ball[s] if pitch > 0 else self.heel[s]
                    t = t + rot("z", yaw) @ roll - foot @ roll
                slack = min(max(k.get("slack" + sd, 0), 0), 1)  # 1: nothing holds the foot, it hangs on its shin; the key says where the ankle lies
                if slack > 0:
                    t = t * (1 - slack) + slack * (world(V(f[0] * self.leg, f[1] * self.apart, 0)) * V(1, 1, 0) + V(0, 0, f[2] * self.leg + self.ankle))
                rolled[s] = pitch * (1 - slack)
                splay = k.get("k" + sd, 0)
                prone = max(0.0, min(90.0, 1.6 * (k["hr"][1] - 35))) * (1 - min(abs(splay) / 60, 1))  # face down, the knees point at the ground, unless a leg has fallen open
                pole = rot("z", (yaw + k.get("spin" + sd, 0)) * 0.6 + k["hr"][0] * 0.4 + splay) @ rot("x", prone) @ V(0, -1, 0) + V(0, 0, k.get("kn", 0))
                g[b], low = self.limb(b, s + "LowerLeg", s + "Foot", p[b], t, pole, V(0, -1, 0))
                knee = self.on_the_floor(p[b], t, p[b] + g[b] @ (j[s + "LowerLeg"] - j[b]), 1 if s == "Left" else -1)
                if knee is not None:
                    g[b], low = self.limb(b, s + "LowerLeg", s + "Foot", p[b], t, knee, V(0, -1, 0))
                if slack > 0:
                    foot = foot @ partly(foot.T @ low @ rot("x", 38), slack)
                leg[s] = (low, foot)
            elif name == "LowerLeg":
                g[b] = leg[s][0]
            elif name == "Foot":
                g[b] = leg[s][1]
            elif name == "Toes":
                bend_ = max(0.0, min(60.0 if k.get("heels", 0) > 0.5 else 45.0, rolled[s])) if k["f" + sd][2] < 0.25 else 0
                bend_ *= k.get("t" + sd, 1)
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
                edge = k.get("ed" + sd)
                if edge is not None and want is not None and np.linalg.norm(want) > 0.1 and not two:
                    along_chest = min(max(k.get("own" + sd, k.get("own", 0)), 0), 1)
                    r_ = partly(chest, along_chest) if along_chest > 0 else np.eye(3)
                    fold, blades[s], lean[s] = self.held(s, g[q], r_ @ world(np.array(want, float)), r_ @ world(np.array(edge, float)))
                    lax = min(max(k.get("lax" + sd, 0), 0), 1)  # 1: an empty hand that just hangs on its arm
                    if lax > 0:
                        fold = fold @ partly(fold.T @ g[q], lax)
                elif want is not None and np.linalg.norm(want) > 0.1:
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
                self.twist[s] = twist
                g[q] = g[q] @ about(y, twist * (0.75 if s in blades else 0.5))
            elif any(f in name for f in FINGERS):
                curl = k.get("g" + sd, 0.9)
                thumb = "Thumb" in name
                if not thumb and k.get("fan" + sd):  # a hand at ease: each finger a little more bent than the one before
                    curl = max(0.0, curl + k["fan" + sd] * (next(i for i, f in enumerate(FINGERS) if f in name) - 2.5))
                if thumb and "th" + sd in k:
                    curl = k["th" + sd]
                step = (22 if thumb else 78) if "Proximal" in name else (45 if thumb else 88)
                axis = np.cross(rig.direction(b), rig.palm[s])
                if thumb:
                    axis = np.cross(rig.direction(b), rig.palm[s] * 0.7 + rig.shaft[s] * -0.7)
                g[b] = g[q] @ about(axis, step * (0.12 + 0.88 * curl) - getattr(rig, "curled", {}).get(b, 0))
                firm = min(max((k.get("g" + sd, 0.9) - 0.5) / 0.4, 0), 1) if s in getattr(rig, "fists", {}) and (s in lean or k.get("two", 0) > 0.01) else 0
                if firm > 0:  # a hand that has something to hold closes until it touches it
                    if s not in fist:
                        fist[s] = closed(rig.fists[s], lean.get(s, 0.0))
                    g[b] = g[b] @ partly(g[b].T @ g[s + "Hand"] @ fist[s][b], firm * firm * (3 - 2 * firm))
            elif name == "Grip" and s in blades:
                g[b] = blades[s]
            elif name == "Eye":
                g[b] = g[q] @ turn(*k.get("eye", (0, 0)), 0)
            else:
                g[b] = g[q]
        if k.get("ry"):  # the whole body turns: root motion
            r = rot("z", k["ry"])
            g, p = {b: r @ x for b, x in g.items()}, {b: r @ x for b, x in p.items()}
        return g, p

    def right_grip(self, p, g, k):
        s = "Right"
        # the right arm is worked out first, so its hand is known
        return p[s + "Hand"] + g[s + "Hand"] @ (self.j[s + "Grip"] - self.j[s + "Hand"]), g.get(s + "Grip", g[s + "Hand"]) @ self.rig.shaft[s]

    def palm_offset(self, dir_, s, shoulder, grip):
        """From the wrist to the middle of the closed hand, for a hand that holds a shaft."""
        size = np.linalg.norm(self.j[s + "Grip"] - self.j[s + "Hand"])
        d = unit(grip - shoulder)
        d = unit(d - dir_ * (d @ dir_) * 0.8)
        return d * size


def closed(table, lean):
    """The closed hand for a hilt that has slipped this far, between those that hold.py has worked out: {angle: {bone: turn}}."""
    angles = sorted(table)
    i = min(max(int(np.searchsorted(angles, lean)) - 1, 0), len(angles) - 2)
    a, b = table[angles[i]], table[angles[i + 1]]
    x = min(max((lean - angles[i]) / (angles[i + 1] - angles[i]), 0), 1)
    return {k: a[k] @ partly(a[k].T @ b[k], x) for k in a}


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
    soft: {channel: (beats per second, damping, eagerness)}: this part trails behind its keys, swings past and settles.
    cuts: (from, to): between these moments the edge of the blade in the right hand turns the way the blade flies.
    go: a function of time, how far the figure has come: for setting off and coming to a halt. The game moves it (see travel).
    pace: how fast it goes where it joins the walk or run, as a part of full speed. The loop plays that much slower there.
    """

    def __init__(self, name, length, keys=None, base=None, loop=False, stop=None, breathe=1.0, pose_at=None, face=None, speed=0.0, holds=None, hit=None, soft=None, cuts=None, go=None, pace=1.0):
        self.name, self.length, self.loop, self.stop, self.breathe = name, length, loop, stop, breathe
        self.base, self.keys, self.pose_at, self.face = dict(base or {}), keys or {}, pose_at, face or {}
        self.speed, self.holds, self.hit = speed, holds, hit
        self.soft, self.cuts, self.go, self.pace = soft or {}, cuts, go, pace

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
        out, clock = [], []
        for i in range(n + 1):
            t = i / fps
            if self.stop and t > self.stop[0]:
                t = max(self.stop[0], t - self.stop[1])
            k = {c: smooth_curve(*tv, t) for c, tv in ch.items()}
            if self.pose_at:
                k.update({c: np.atleast_1d(v).astype(float) for c, v in self.pose_at(t / self.length).items()})
            out.append(k)
            clock.append(t)
        self.settle(out, clock)
        for k, t in zip(out, clock):
            for c, v in k.items():
                k[c] = float(v[0]) if len(v) == 1 else np.array(v)
            if self.breathe:
                turns = max(1, round(self.length * 0.42)) if self.loop else self.length * 0.42
                b = math.sin(2 * math.pi * turns * t / self.length) * self.breathe
                k["ch"] = k["ch"] + V(0, 1.1 * b, 0)
                k["hip"] = k["hip"] + V(0, 0, 0.004 * b)
        if self.cuts:
            self.lead_with_the_edge(out, clock)
        if self.loop:
            return out
        come = self.travel(fps) if self.go else np.zeros(len(out))
        for sign in (1, -1):  # feet stand still in the world, not on the spot
            for k, x in zip(out, come):
                for c in ("fR", "fL"):
                    k[c] = k[c] + V(sign * x, 0, 0)
            if sign > 0:
                planted(out, wide)
        return out

    def settle(self, poses, clock):
        """Parts with weight of their own follow their keys like a mass on a spring."""
        for c, (beats, damping, eager) in self.soft.items():
            if c not in poses[0]:
                continue
            x = np.array([k[c] for k in poses])
            w = 2 * math.pi * beats
            y, v, last = x[0].copy(), 0 * x[0], x[0]
            out = x.copy()
            for _ in range(3 if self.loop else 1):
                for i in range(1, len(x)):
                    dt = clock[i] - clock[i - 1]
                    if dt > 1e-6:
                        for s in range(8):
                            goal = last + (x[i] - last) * (s + 1) / 8
                            speed = (x[i] - last) / dt
                            v = v + dt / 8 * w * w * (goal + eager * damping / w * speed - y - 2 * damping / w * v)
                            y = y + dt / 8 * v
                        last = x[i]
                    out[i] = y
            if self.loop:
                out[0] = out[-1]
            else:  # and arrives where the next move starts
                left = np.clip((clock[-1] - np.array(clock)) / 0.25, 0, 1)
                left = (left * left * (3 - 2 * left))[:, None]
                out = out * left + x * (1 - left)
            for k, q in zip(poses, out):
                k[c] = q

    def lead_with_the_edge(self, poses, clock):
        tip = np.array([k["hR"] + 0.7 * unit(k["sw"]) for k in poses])
        fly = np.gradient(tip, axis=0)
        dt = np.gradient(np.array(clock))
        fly = fly / np.maximum(dt, 1e-3)[:, None]
        for i in np.flatnonzero(dt < 1e-3):  # frozen on the blow: as just before
            fly[i] = fly[i - 1]
        for k, v, t in zip(poses, fly, clock):
            d = unit(k["sw"])
            across = v - d * (v @ d)
            fast = np.linalg.norm(across)
            w = min(max((fast - 2.0) / 3.5, 0), 1) * min(max(min(t - self.cuts[0], self.cuts[1] - t) / 0.06, 0), 1)
            k["edR"] = unit(unit(k["edR"]) * (1 - w) + across / max(fast, 1e-6) * w)

    def travel(self, fps=30):
        """How far the figure has come at each frame, in body units. The game moves it by this much."""
        t = np.arange(int(round(self.length * fps)) + 1) / fps
        return np.array([self.go(min(q, self.length)) for q in t]) if self.go else t * self.speed


def tracks(**parts):
    """Keys written part by part, each with its own timing: tracks(hip={0: .., 0.2: ..}, ch={..}) -> {time: {channel: value}}."""
    out = {}
    for c, line in parts.items():
        for t, v in line.items():
            out.setdefault(t, {})[c] = v
    return out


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
        was = at.copy()
        for (a, b), q, w in zip(runs, spot, face):
            at[a:b] = q
            if whirl:
                turn_[a:b] = w
        for i in range(len(runs) - 1):
            a, b = runs[i][1], runs[i + 1][0]
            u = (np.arange(a, b) - a + 1) / (b - a + 1)
            u = u * u * (3 - 2 * u)
            if whirl:
                at[a:b] = spot[i] + (spot[i + 1] - spot[i]) * u[:, None]
                turn_[a:b] = face[i] + (face[i + 1] - face[i]) * u
            else:  # along the way the keys say, from where it stood to where it will stand
                off, to = spot[i] - was[a - 1], spot[i + 1] - was[b]
                at[a:b] = was[a:b] + off + (to - off) * u[:, None]
        for k, y, q, w in zip(poses, yaw, at, turn_):
            r = rot("z", -y) @ V(q[0], q[1], 0)
            k["f" + s] = V(-r[1], r[0] / wide, max(k["f" + s][2], 0))
            k[f"f{s}r"] = V(w - y, k[f"f{s}r"][1])
    return poses

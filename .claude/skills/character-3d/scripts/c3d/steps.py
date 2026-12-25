"""Steps that any figure can take: a foot through a cycle, setting off, coming to a halt, getting ready for a fight and
back, and small things to do while standing. Everything is worked out from the figure's own standing poses and its own walk
and run, so a new gait brings its first and last step with it. Channels: see moves.py.
"""

import math

import numpy as np

from .motion import V, rot, smooth_curve, tracks, world


def round_(t, line, turns=1.0):
    """A smooth line through {time: value} that comes round again after one cycle."""
    ts = np.array(sorted(line), float)
    ys = np.array([line[k] for k in sorted(line)], float)
    T = np.concatenate([ts - 1, ts, ts + 1])
    Y = np.concatenate([ys, ys, ys])
    t = (t * turns) % 1.0
    i = int(np.searchsorted(T, t, side="right") - 1)
    h, d = np.diff(T), np.diff(Y) / np.diff(T)

    def slope(k):
        a, b = d[k - 1], d[k]
        return 0.0 if a * b <= 0 else 3 * (h[k - 1] + h[k]) / ((2 * h[k] + h[k - 1]) / a + (h[k] + 2 * h[k - 1]) / b)

    u = (t - T[i]) / h[i]
    return float((2 * u**3 - 3 * u * u + 1) * Y[i] + (u**3 - 2 * u * u + u) * h[i] * slope(i) + (3 * u * u - 2 * u**3) * Y[i + 1] + (u**3 - u * u) * h[i] * slope(i + 1))


wave = lambda t, at, turns=1: math.cos(2 * math.pi * turns * (t - at))  # highest at `at`


def foot(t, stride, down, ahead, pitch, lift):
    """One foot through a cycle that starts when its heel lands: forward, up, pitch. While down it goes back with the ground."""
    t %= 1.0
    front = stride * down * 0.5 + ahead
    if t < down:
        x = front - stride * t
    else:
        u = (t - down) / (1 - down)
        back, m = front - stride * down, -stride * (1 - down)
        x = (2 * u**3 - 3 * u * u + 1) * back + (u**3 - 2 * u * u + u) * m + (3 * u * u - 2 * u**3) * front + (u**3 - u * u) * m
    return x, max(round_(t, lift), 0.0) if t >= down else 0.0, round_(t, pitch)


def mixed(a, b, w):
    """Between two poses. w: 0 the first, 1 the second, or {channel: amount} for parts that go first or last."""
    part = lambda c: w.get(c, w[""]) if isinstance(w, dict) else w
    return {c: np.array(a[c], float) * (1 - part(c)) + np.array(b[c], float) * part(c) for c in b if c in a}


def ramp(t, a, b):
    u = min(max((t - a) / max(b - a, 1e-6), 0), 1)
    return u * u * (3 - 2 * u)


def setting_off(rest, gait, how, seconds, stay, first, lean, pace):
    """From standing to the moment the first heel lands: the right one if the left foot is to stay ("L"), or the other way round. Returns the pose and how far he has come.
    pace: how fast he goes by then, as a part of full speed; the game lets the first steps pick up the rest."""
    beat = how["seconds"] / pace
    fly, lands = ("R", 0.0) if stay == "L" else ("L", 0.5)
    phase = lambda t: (lands + (t - seconds) / beat) % 1.0
    off_ground = seconds - max(0.5 - how["down"], 0) * beat  # in a run the foot that stays leaves before the other lands
    end, last = gait(lands), gait(phase(off_ground))
    far, speed = rest["f" + stay][0] - last["f" + stay][0], how["stride"] / beat  # the foot that stays decides how far the body comes
    p = max(speed * off_ground / far, 1.6)
    come = lambda t: far * (max(t, 0.0) / off_ground) ** p if t < off_ground else far + speed * (t - off_ground)
    lift, off = first
    S, F = "f" + stay, "f" + fly
    around, over = end[S + "r"][0] - rest[S + "r"][0], 0.022 if stay == "L" else -0.022  # the foot turns on its ball
    if off_ground < seconds:  # in a run it pushes off as it stands and turns the rest of the way in the air
        around = max(-8.0, min(8.0, around))

    def pose(u):
        t = u * seconds
        w, now = ramp(u, 0.05, 1.0), gait(phase(t))
        k = mixed(
            rest,
            now,
            {"": w, "sw": ramp(u, 0.0, 0.85), "look": ramp(u, 0.0, 0.5), "ch": ramp(u, 0.0, 0.7), "hL": V(ramp(u, 0.25, 1.0), ramp(u, 0.0, 0.5) + 0.15 * math.sin(math.pi * u), ramp(u, 0.25, 1.0))},
        )  # the free hand goes out first and then down, around whatever hangs from the belt
        x = come(t)
        if t < off_ground:
            v = t / off_ground
            k[S], k[S + "r"] = V(rest[S][0] - x, rest[S][1], 0.0), V(rest[S + "r"][0], last[S + "r"][1] * ramp(v, 0.45, 1.0))
            k["spin" + stay] = around * ramp(v, 0.45, 1.0)
        else:
            v = ramp(t, off_ground, seconds)
            k[S], k["spin" + stay] = V(now[S][0], rest[S][1] + (now[S][1] - rest[S][1]) * v, now[S][2]), around * (1 - v)
            k[S + "r"] = V(rest[S + "r"][0] + (now[S + "r"][0] - rest[S + "r"][0]) * v, now[S + "r"][1])
        a = min(max((u - off) / (1 - off), 0), 1)
        q = a * a * (3 - 2 * a) * 0.75 + a * 0.25
        home, goal = rest[F], come(seconds) + end[F][0]
        k[F] = V(home[0] + (goal - home[0]) * q - x, home[1] * (1 - q) + end[F][1] * q, lift * math.sin(math.pi * a**0.8) ** 1.1 if 0 < a < 1 else 0.0)
        heel = 34 * ramp(u, off - 0.16, off + 0.06) * (1 - ramp(a, 0.25, 0.62)) + end[F + "r"][1] * ramp(a, 0.62, 0.95)
        k[F + "r"] = V(rest[F + "r"][0] * (1 - q) + end[F + "r"][0] * q, heel)
        k["hip"] = k["hip"] + V(0, over * math.sin(math.pi * min(u / 0.8, 1)), -0.010 * math.sin(math.pi * u))  # over the leg that stays
        k["ch"] = k["ch"] + V(0, lean * ramp(u, 0.0, 0.35) * (1 - ramp(u, 0.35, 1.0)), 0)  # he leans first, and the feet follow
        return k

    return pose, come


def coming_to_rest(rest, gait, how, seconds, phase, down, back, pace):
    """From the moment a heel lands (phase 0 the right, 0.5 the left) to standing. The other foot comes up beside it."""
    start = gait(phase)
    stay, fly = ("R", "L") if phase < 0.25 else ("L", "R")
    far = start["f" + stay][0] - rest["f" + stay][0]
    speed = how["stride"] / how["seconds"] * pace
    p = max(speed * seconds / far, 1.6)
    come = lambda t: far * (1 - max(1 - t / seconds, 0.0) ** p)

    def pose(u):
        t = u * seconds
        w = ramp(u, 0.0, 0.80)
        k = mixed(
            gait((phase + t / how["seconds"] * pace * (1 - 0.5 * u)) % 1.0),
            rest,
            {
                "": w,
                "sw": ramp(u, 0.1, 0.95),
                "hL": V(ramp(u, 0.35, 0.92), ramp(u, 0.45, 0.92), ramp(u, 0.0, 0.55)),
                "ownL": ramp(u, 0.1, 0.92),
                "sl": ramp(u, 0.1, 0.92),
                "edL": ramp(u, 0.1, 0.92),
                "look": ramp(u, 0, 0.6),
            },
        )
        x = come(t)
        s0, s1 = start["f" + stay], rest["f" + stay]
        k["f" + stay] = V(s0[0] - x, s0[1] + (s1[1] - s0[1]) * w, 0.0)
        turned = rest[f"f{stay}r"][0] - start[f"f{stay}r"][0]  # on its heel, before the toes come down
        up = min(start[f"f{stay}r"][1], -0.3 * abs(turned))
        up = start[f"f{stay}r"][1] + (up - start[f"f{stay}r"][1]) * ramp(u, 0.0, 0.10)
        k[f"f{stay}r"] = V(start[f"f{stay}r"][0] + turned * ramp(u, 0, 0.17), up * (1 - ramp(u, 0.12, 0.28)))
        a = min(max(u / down, 0), 1)
        q = a * a * (3 - 2 * a) * 0.7 + (1 - (1 - a) ** 2) * 0.3
        goal, home = far + rest["f" + fly][0], start["f" + fly][0]
        up0 = start["f" + fly][2]
        k["f" + fly] = V(home + (goal - home) * q - x, start["f" + fly][1] * (1 - q) + rest["f" + fly][1] * q, max(up0 * (1 - a), 0) + 0.042 * math.sin(math.pi * a) ** 1.1)
        k[f"f{fly}r"] = V(start[f"f{fly}r"][0] * (1 - q) + rest[f"f{fly}r"][0] * q, start[f"f{fly}r"][1] * (1 - ramp(a, 0.05, 0.75)) + 9 * math.sin(math.pi * a) * ramp(a, 0.5, 0.8))
        sink = math.sin(math.pi * min(max((u - 0.05) / 0.8, 0), 1)) ** 2
        k["hip"] = k["hip"] + V(0, 0, -0.020 * sink)
        k["ch"] = k["ch"] + V(0, back * sink, 0)
        return k

    return pose, come


def braking(rest, gait, how, seconds, pace, phase, still, far, steps):
    """Out of a run into a stance. The speed goes over two or three steps: every foot lands ahead of the hips and takes some of
    it, and the hips sink behind them. phase: which heel lands as it begins (0 the right, 0.5 the left).
    still: when the body has stopped, `far` leg lengths on. steps: {foot: [(leaves, lands, how far ahead of the hips), ..]};
    None is the place where it will stand."""
    start = gait(phase)
    speed = how["stride"] / how["seconds"] * pace
    come = lambda t: far * (1 - max(1 - t / still, 0.0) ** (speed * still / far))
    soon = gait((phase + 0.02) % 1.0)  # a foot that is in the air flies on as it did
    flies = {s: speed + (soon["f" + s][0] - start["f" + s][0]) / (0.02 * how["seconds"] / pace) for s in "RL"}

    def put(s, t):
        """One foot in the world: ahead, to the side, up, turned, pitch."""
        (x, y, z), (yaw, pitch) = start["f" + s], start[f"f{s}r"]
        landed = 0.0
        for i, (leaves, lands, ahead) in enumerate(steps[s]):
            if t < leaves:
                break
            a = min((t - leaves) / (lands - leaves), 1.0)
            q = a * a * (3 - 2 * a) * 0.82 + a * 0.18
            goal, heel = far + rest["f" + s][0] if ahead is None else come(lands) + ahead, -15 if ahead is not None or not i else -6
            off = pitch if z > 0 else 34.0
            part = 1.0 if ahead is None else 0.6  # the first steps are still those of a runner
            y, yaw = y + (rest["f" + s][1] - y) * part * q, yaw + (rest[f"f{s}r"][0] - yaw) * part * q
            drift = flies[s] * (lands - leaves) * a * (1 - a) ** 2 if z > 0 else 0.0
            x, z = x + (goal - x) * (a * a * (3 - 2 * a) if z > 0 else q) + drift, max(z, 0) * (1 - q) ** 1.5 + 0.042 * math.sin(math.pi * a) ** 1.1
            pitch, landed = off * (1 - ramp(a, 0.0, 0.7)) + heel * ramp(a, 0.45, 0.95), lands
            if a >= 1:
                z = 0.0
        on = t >= landed
        if on:
            pitch *= 1 - ramp(t, landed + 0.01, landed + 0.11)
            pitch += next((34 * ramp(t, leaves - 0.18, leaves) for leaves, *_ in steps[s] if leaves > landed), 0.0)
        return x, y, z, yaw, pitch

    first = min(q[0][1] for q in steps.values())  # when the first foot is thrown out ahead of him

    def pose(u):
        t = u * seconds
        x = come(t)
        w = ramp(t, 0.02, still)
        k = mixed(
            gait((phase + t / how["seconds"] * pace * (1 - 0.45 * w)) % 1.0),
            rest,
            {"": w, "hr": ramp(t, 0.05, still * 1.1), "ch": ramp(t, 0.05, still * 1.1), "look": ramp(t, 0, still * 0.5), "sw": ramp(t, 0.05, still)},
        )
        for s in "RL":
            ahead, side, up, yaw, pitch = put(s, t)
            k["f" + s], k[f"f{s}r"] = V(ahead - x, side, up), V(yaw, pitch)
        sink = ramp(t, 0.0, first) * (1 - ramp(t, still * 0.62, seconds * 0.98))
        k["hip"] = k["hip"] + V(-0.030 * ramp(t, 0.0, still * 0.6) * (1 - ramp(t, still * 0.6, seconds)), 0, -0.075 * sink)
        return k

    return pose, come


def between_times(standing, seconds, keys):
    """Something a figure does now and then while it stands at ease (standing: its idle, a function of time): the breathing goes on, and what the keys leave alone stays as it is."""
    lines = {}
    for t in sorted(keys):
        for c, v in keys[t].items():
            lines.setdefault(c, ([], []))[0].append(t)
            lines[c][1].append(np.atleast_1d(v).astype(float))

    def pose(p):
        t = p * seconds
        k = dict(standing(0.0))
        b = [wave(p, 0.14, 1), wave(p, 0.19, 1)]
        still = math.sin(math.pi * p) ** 0.5
        k["hip"] = k["hip"] + V(0, 0, 0.0025 * b[0] * still)
        k["ch"] = k["ch"] + V(0, -1.5 * b[0] * still, 0)
        k["shR"], k["shL"] = k["shR"] + V(2.2 * b[1] * still, 0), k["shL"] + V(2.2 * b[1] * still, 0)
        for c, (ts, vs) in lines.items():
            first = np.atleast_1d(k[c]).astype(float)
            k[c] = smooth_curve([0.0, *ts, seconds], [first, *vs, first], t)
        return k

    return pose


def change(a, b, seconds, feet="LR", via=None):
    """From one standing pose to another: hips first, then chest and hands, and the feet one after the other.

    feet: which foot steps first. via: {channel: {part of the time: value}} for what a hand or a blade passes on its way.
    """
    when = {"look": (0.0, 0.45), "hip": (0.06, 0.70), "hr": (0.04, 0.68), "ch": (0.10, 0.80)}
    keys = {}
    for c in b:
        if c in ("fR", "fL", "fRr", "fLr") or c not in a:
            continue
        on, off = when.get(c, (0.10, 0.86))
        keys[c] = {0.0: a[c], on: a[c], **(via or {}).get(c, {}), off: b[c], 1.0: b[c]}
    for s, (on, off) in zip(feet, ((0.08, 0.42), (0.44, 0.78))):
        (x0, y0, z0), (x1, y1, z1) = a["f" + s], b["f" + s]
        far = math.hypot(x1 - x0, y1 - y0)
        mid = (on + off) / 2
        keys["f" + s] = {0.0: a["f" + s], on: a["f" + s], mid: ((x0 + x1) / 2, (y0 + y1) / 2, max(z0, z1) + 0.022 + 0.06 * far), off: b["f" + s], 1.0: b["f" + s]}
        turned = [a[f"f{s}r"][0], b[f"f{s}r"][0]]
        keys[f"f{s}r"] = {0.0: a[f"f{s}r"], on: a[f"f{s}r"], mid: (sum(turned) / 2, 12 if x1 < x0 else -5), off: b[f"f{s}r"], 1.0: b[f"f{s}r"]}
    return tracks(**{c: {t * seconds: v for t, v in line.items()} for c, line in keys.items()})


def turning(base, degrees, steps):
    """Turn on the spot in small steps. The feet stay put in the world while the body comes round."""
    s = 1 if degrees > 0 else -1

    def pose(t):
        k = dict(base)
        yaw = degrees * ramp(t, 0.10, 0.82)
        k["ry"] = yaw
        for side, (a, b) in steps.items():
            u = ramp(t, a, b)
            home = np.array(base["f" + side], float)
            w0, w1 = world(home), rot("z", degrees) @ world(home)
            now = rot("z", -yaw) @ (w0 * (1 - u) + w1 * u)
            lift = 0.085 * math.sin(math.pi * np.clip((t - a) / (b - a), 0, 1))
            k["f" + side] = V(-now[1], now[0], home[2] + lift)
            k[f"f{side}r"] = V(base[f"f{side}r"][0] + degrees * u - yaw, 14 * math.sin(math.pi * np.clip((t - a) / (b - a), 0, 1)))
        lead = math.sin(math.pi * np.clip(t / 0.72, 0, 1))
        k["look"] = np.array(base["look"], float) + V(26 * s * lead, 0)
        k["ch"] = np.array(base["ch"], float) + V(11 * s * lead, 0, 3 * s * lead)
        k["hip"] = np.array(base["hip"], float) + V(0, 0, -0.030 * lead)
        return k

    return pose

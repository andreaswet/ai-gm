"""A body that nobody holds up any more: trunk, head, arms, legs and blade come to lie on the ground, whatever its shape.

The keys of a fall only say roughly where everything ends. Channel `drop`: how much of the weight has come down, from 0 to 1,
for (trunk, head, arms, left leg, right leg).

It is the body that lies, not its clothes. A belly, a sash with its knot, a shirt, a cuff and the brim of a hat give way under it,
so they go into the ground, where nobody sees them. Without that a stout man balances on his own belt buckle.
"""

import numpy as np

from .motion import about, partly, shortest, unit

Z = np.array([0.0, 0.0, 1.0])
AS_IS, NOWHERE = np.eye(3), np.zeros(3)
TRUNK = ("Hips", "Spine"), ("Chest", "UpperChest", "LeftShoulder", "RightShoulder")
FLAT = 0.65  # how much of its depth a trunk keeps under its own weight
SIDES = ("Left", "Right")
FACE = np.array([0.0, -1.0, 0.0])


def share(b):
    """Which number of `drop` a bone goes by."""
    if b in ("Neck", "Head", "Jaw"):
        return 1
    if b.endswith(("UpperLeg", "LowerLeg", "Foot", "Toes")):
        return 3 if b.startswith("Left") else 4
    return 2 if b.startswith(SIDES) and not b.endswith("Shoulder") else 0


def pressed(rig, b, q):
    """Points of the skin round bone b, seen from its joint, as they are when the weight lies on them."""
    j = rig.joint
    if b in sum(TRUNK, ()):
        front, back = np.percentile(q[:, 1], [5, 95]) * FLAT
        return np.c_[q[:, 0], np.clip(q[:, 1], front, back), q[:, 2]]
    if b == "Head":  # the skull holds, hair and hats give way
        c = np.array([0, np.median(q[:, 1])])
        far = np.linalg.norm(q[:, :2] - c, axis=1)
        tall = j["Head"][2] - j["Neck"][2]
        band = (q[:, 2] > 0.1 * tall) & (q[:, 2] < 0.6 * tall)
        skull = np.median(far[band]) if band.any() else np.median(far)
        r = np.where(far > skull, skull + (far - skull) * 0.4, far)
        return np.c_[c + (q[:, :2] - c) * (r / np.maximum(far, 1e-6))[:, None], q[:, 2]]
    for a, end in (("UpperLeg", "LowerLeg"), ("LowerLeg", "Foot"), ("UpperArm", "LowerArm"), ("LowerArm", "Hand")):
        if b.endswith(a):
            e = j[b.replace(a, end)] - j[b]
            t = q @ e / (e @ e)
            out = q - t[:, None] * e
            far = np.linalg.norm(out, axis=1)
            most = np.median(far) * 0.75
            if end == "Hand":  # a cuff lies round a thin wrist
                wrist = 0.055 * np.linalg.norm(j[b.replace(a, "Hand")] - j[b.replace(a, "UpperArm")])
                most = np.interp(t, [0.2, 0.9], [most, min(most, wrist)])
            return t[:, None] * e + out * np.minimum(1, most / np.maximum(far, 1e-6))[:, None]
    return q


def outline(rig, v, weights):
    """({firm bone: the outermost points of its flesh, seen from the bone}, how far every point of the skin may be pressed in,
    which number of `drop` it goes by)"""
    from scipy.spatial import ConvexHull, QhullError

    out, best = {}, weights.argmax(1)
    give, goes = np.zeros(len(v)), np.array([share(b) for b in rig.order])[best]
    for i, b in enumerate(rig.order):
        on = np.flatnonzero((best == i) & (weights[:, i] > 0.5))
        if len(on) > 3:
            q = v[on] - rig.joint[b]
            flesh = pressed(rig, b, q)
            give[on] = np.linalg.norm(flesh - q, axis=1)
            try:
                flesh = flesh[ConvexHull(flesh).vertices]
            except QhullError:
                pass
            out[b] = flesh
    give[goes == 1] += 0.05  # hair, collars and scarves
    for k in range(5):  # what hangs on several bones goes by the ones around it
        mine = goes == k
        firm = mine & (weights.max(1) > 0.5)
        give[mine & ~firm] = give[firm].max() if firm.any() else 0.0
    return out, give, goes


def lie(body, shape, g, p, drop, reach, edge):
    """shape: the flesh of every bone, see outline. g, p: how every bone is turned and where it is; changed in place.
    reach: from the hand to the point of the weapon, edge: which way its edge looks in the hand."""
    rig = body.rig
    below = {b: [b] for b in rig.order}
    for b in reversed(rig.order[1:]):
        below[rig.parent[b]] += below[b]
    here = lambda bones: [b for b in bones if b in g]
    low = lambda bones, m=AS_IS, at=NOWHERE: min((((shape[b] @ g[b].T + p[b] - at) @ m.T + at)[:, 2].min() for b in bones if b in shape and b in g), default=0.0)

    def turned(b, r):
        at = p[b].copy()
        for c in here(below[b]):
            g[c], p[c] = r @ g[c], at + r @ (p[c] - at)

    def falls(b, bones, tip, amount, most):
        """Turn b until the lowest of these bones just touches the ground. What is in the ground comes out all the way, or it would lift the whole body."""
        if b not in g or not (axis := np.cross(tip - p[b], Z)).any():
            return
        deep = low(bones) < 0
        amount = 1.0 if deep else amount
        if amount <= 0 or np.linalg.norm(axis) < 1e-3:
            return
        axis = unit(axis) * (1 if deep else -1)  # up out of the ground, or down onto it
        turns = np.linspace(0, most, 31)
        high = np.array([low(bones, about(axis, a), p[b]) for a in turns])
        there = np.flatnonzero((high >= 0) if deep else (high <= 0))
        if len(there):
            k = max(there[0], 1)
            a = turns[k - 1] + (turns[k] - turns[k - 1]) * np.clip(high[k - 1] / (high[k - 1] - high[k] or 1), 0, 1)
        else:
            a = turns[np.abs(high).argmin()]
        turned(b, about(axis, a * amount))

    trunk, head, arms = drop[:3]
    seat, breast = TRUNK
    if trunk > 0:
        feet = {s: (p[s + "LowerLeg"].copy(), p[s + "Foot"].copy()) for s in ("Left", "Right")}
        axis = unit(np.cross(Z, p["Neck"] - p["Hips"]))
        uneven = lambda a: low(breast, about(axis, a), p["Hips"]) - low(seat, about(axis, a), p["Hips"])
        a, z = -45.0, 45.0
        if uneven(a) * uneven(z) < 0:
            rises = uneven(z) > uneven(a)
            for _ in range(14):
                mid = (a + z) / 2
                a, z = (a, mid) if (uneven(mid) > 0) == rises else (mid, z)
            turned("Hips", about(axis, a * trunk))
        down = low(seat + breast) * trunk
        for b in p:
            if b != "Root":
                p[b] = p[b] - Z * down
        for s, (knee, ankle) in feet.items():  # the legs stay where they were: they don't turn into the ground with the trunk
            body.leg_again(s, g, p, knee, ankle)
    if head > 0:  # onto the cheek that is nearer to the ground
        ahead = unit((p["Neck"] - p["Hips"]) * [1, 1, 0])
        aside = np.cross(Z, ahead)
        face = unit(aside * (1 if g["Head"] @ FACE @ aside > 0 else -1) - 0.2 * Z)
        crown = unit(ahead - face * (ahead @ face))
        for b, part in (("Neck", 0.5), ("Head", 1)):
            turned(b, partly(np.c_[np.cross(crown, face), -face, crown] @ g["Head"].T, head * part))
    falls("Neck", ["Head"], p["Head"] + g["Head"] @ Z * 0.1, head, 75)
    for s, legs in zip(SIDES, drop[3:]):
        falls(s + "UpperArm", [s + "UpperArm"], p[s + "LowerArm"], arms, 90)
        falls(s + "LowerArm", [s + "LowerArm"], p[s + "Hand"], arms, 120)
        if arms > 0:  # the hand lies on its palm or on its back, a fist as well
            hand, there = s + "Hand", unit((p[s + "Hand"] - p[s + "LowerArm"]) * [1, 1, 0])
            up = 1.0 if (g[hand] @ rig.palm[s])[2] > 0.5 else -1.0
            frame = lambda a, palm: np.c_[a, palm, np.cross(a, palm)]
            flat = frame(there, up * Z) @ frame(unit(body.edge[s] - rig.palm[s] * (body.edge[s] @ rig.palm[s])), rig.palm[s]).T
            # and the blade, or the thumb, points as far to where it pointed as a wrist allows
            a, b = g[hand] @ rig.shaft[s], flat @ rig.shaft[s]
            aside = (np.degrees(np.arctan2(a[1], a[0]) - np.arctan2(b[1], b[0])) + 180) % 360 - 180
            turned(hand, partly(about(Z, float(np.clip(aside, -45, 45))) @ flat @ g[hand].T, arms))
        falls(s + "Hand", below[s + "Hand"], p.get(s + "MiddleProximal", p[s + "Grip"]), arms, 40)
        falls(s + "LowerArm", [s + "LowerArm", *below[s + "Hand"]], p[s + "Hand"], arms, 40)  # a thick fist holds the arm up
        falls(s + "UpperLeg", [s + "UpperLeg"], p[s + "LowerLeg"], legs, 50)
        falls(s + "LowerLeg", [s + "LowerLeg", s + "Foot", s + "Toes"], p[s + "Foot"], legs, 100)  # a shin whose foot stands on the ground doesn't fall anywhere
        if legs > 0:  # a foot that nobody holds tips over onto its side
            shin = unit(p[s + "Foot"] - p[s + "LowerLeg"])
            toes = p[s + "Toes"] - p[s + "Foot"]
            toes = unit(toes - shin * (toes @ shin))
            out = np.cross(shin, Z) * (1 if s == "Left" else -1)
            r = partly(shortest(toes, unit(out - 0.35 * Z)), legs)
            turned(s + "LowerLeg", partly(r, 0.5))
            turned(s + "Foot", partly(r, 0.5))
        falls(s + "Foot", [s + "Foot", s + "Toes"], p[s + "Toes"], legs, 60)
        falls(s + "LowerLeg", [s + "LowerLeg", s + "Foot", s + "Toes"], p[s + "Foot"], legs, 30)  # a thick boot holds the shin up
    if arms > 0:  # the weapon lies flat, on its hilt and its point
        b = "RightGrip"
        d = g[b] @ rig.shaft["Right"]
        flat = unit(unit(d * [1, 1, 0]) * reach - Z * max(p[b][2] - 0.015, 0))
        g[b] = partly(shortest(d, flat), arms) @ g[b]
        e = g[b] @ edge
        roll = np.degrees(np.arctan2(-e[2], np.cross(flat, e)[2]))
        g[b] = about(flat, ((roll + 90) % 180 - 90) * arms) @ g[b]

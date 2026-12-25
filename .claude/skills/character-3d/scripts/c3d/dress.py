"""Clothes that fit a Person: everything is measured from the body, so it works for any build."""

import math

import numpy as np
from scipy.ndimage import gaussian_filter
from scipy.spatial import cKDTree

from .shapes import capsule, edges, facing, grid_faces, normals, smax, smin, smooth, surface, thicken, tris, vec

ARM = ("UpperArm", "LowerArm", "Hand", "Thumb", "Index", "Middle", "Ring", "Little")


def part_of(person, *names):
    """How much each body point belongs to bones whose names contain any of these words."""
    i = [k for k, b in enumerate(person.bones) if any(n in b for n in names)]
    return person.weights[:, i].sum(1)


def between(a, b):
    """Rotation that turns direction a into direction b."""
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), a @ b
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


def swing(person, weight, pivot, r, joints):
    """Turn a limb about a joint, bending the skin smoothly."""
    w = weight * weight * (3 - 2 * weight)
    person.v += w[:, None] * ((person.v - pivot) @ r.T + pivot - person.v)
    for n in joints:
        person.joint[n] = (person.joint[n] - pivot) @ r.T + pivot


def reshape(person, build):
    """Other proportions for the same body: short legs, broad shoulders, long arms.

    build: {bone without Left/Right: (length, thickness)} for limbs, or (wide, deep, high) for the
    trunk, the neck and the shoulders. "Hand" and "Foot" take one number and carry fingers and
    toes along. Bones that are not named keep their size. Joints follow; the head only moves.
    """
    from .rig import PARENT, joints_of

    j = joints_of(person)
    after = {"UpperArm": "LowerArm", "LowerArm": "Hand", "UpperLeg": "LowerLeg", "LowerLeg": "Foot"}

    def size(bone):
        side = next((s for s in ("Left", "Right") if bone.startswith(s)), "")
        n = bone[len(side) :]
        n = "Hand" if n.startswith(ARM[3:]) else "Foot" if n == "Toes" else n
        k = build.get(n, 1.0)
        if np.ndim(k) == 0:
            return np.eye(3) * k
        if len(k) == 3:
            return np.diag(k)
        a = j[side + after[n]] - j[bone]
        a = np.outer(a, a) / (a @ a)
        return a * k[0] + (np.eye(3) - a) * k[1]

    grow, new = {b: size(b) for b in j}, {}

    def place(b):
        if b not in new:
            up = PARENT.get(b) or (b.replace("Distal", "Intermediate") if "Distal" in b else None)
            new[b] = place(up) + grow[up] @ (j[b] - j[up]) if up in j else j[b].copy()
        return new[b]

    v = np.zeros_like(person.v)
    for i, b in enumerate(person.bones):
        v += person.weights[:, i : i + 1] * ((person.v - j[b]) @ grow[b].T + place(b))
    person.v = v / np.maximum(person.weights.sum(1), 1e-9)[:, None]
    near = lambda q: min(j, key=lambda b: np.linalg.norm(j[b] - q))
    person.joint = {n: grow[near(q)] @ (q - j[near(q)]) + place(near(q)) for n, q in person.joint.items()}
    return person


def relax(person, arm=20, leg=5):
    """The shared rest pose: arms hang this many degrees out from the body, legs a little apart."""
    from .rig import joints_of

    for side, s in (("Left", 1), ("Right", -1)):
        end = "." + side[0]
        j = joints_of(person)
        a = j[side + "UpperArm"]
        t = math.radians(arm)
        r = between(j[side + "Hand"] - a, vec(math.sin(t) * s, -0.06, -math.cos(t)))
        chain = [n for n in person.joint if n.endswith(end) and n.startswith(("upperarm", "lowerarm", "wrist", "finger", "metacarpal"))]
        swing(person, part_of(person, *(side + n for n in ARM)), a, r, chain)
        a = j[side + "UpperLeg"]
        t = math.radians(leg)
        r = between(j[side + "Foot"] - a, vec(math.sin(t) * s, 0.02, -math.cos(t)))
        chain = [n for n in person.joint if n.endswith(end) and n.startswith(("lowerleg", "foot", "toe", "upperleg02"))]
        swing(person, part_of(person, side + "UpperLeg", side + "LowerLeg", side + "Foot", side + "Toes"), a, r, chain)
    low = person.v[:13380, 2].min()
    person.v[:, 2] -= low
    for n in person.joint:
        person.joint[n] = person.joint[n] - vec(0, 0, low)
    return person


CURL = {"Thumb": (4, 10, 14), "Index": (14, 28, 16), "Middle": (18, 30, 18), "Ring": (22, 32, 18), "Little": (24, 32, 18)}  # a hand that hangs and holds nothing


def rest_hands(person, curl=1.0, gather=0.6, hang=0.0, thumb=0.0, stout=1.0):
    """Hands as they hang when nobody thinks of them: fingers together and bent, not spread like a glove.

    curl: 1 for the bends in CURL. gather: how much of the spread between the fingers goes away. hang: degrees the
    hand turns back at the wrist, to hang straight down. thumb: degrees it comes in towards the forefinger.
    stout: how much thicker the fingers are than the body has them.
    person.curled keeps the bends for the skeleton, whose moves count from a straight finger.
    """
    from .rig import joints_of

    unit_ = lambda a: a / np.linalg.norm(a)
    person.curled = {}
    for side in ("Left", "Right"):
        end = "." + side[0]
        fingers = list(CURL)
        joints = lambda i, k, end=end: [f"finger{i}-{m}{end}" for m in range(k, 4) if f"finger{i}-{m}{end}" in person.joint]
        j = joints_of(person)
        wrist = j[side + "Hand"]
        if hang:
            r = turned(np.array([1.0, 0, 0]), math.radians(hang))
            swing(
                person,
                part_of(person, *(side + n for n in ("Hand", *fingers))),
                wrist,
                r,
                [n for i in range(1, 6) for n in joints(i, 1)] + [n for n in person.joint if n.startswith("metacarpal") and n.endswith(end)],
            )
        j = joints_of(person)
        shaft = unit_(j[side + "IndexProximal"] - j[side + "LittleProximal"])
        along = unit_(np.mean([j[side + n + "Proximal"] for n in fingers[1:]], 0) - wrist)
        palm = unit_(np.cross(shaft, along)) * (-1 if side == "Left" else 1)
        flat = lambda a, palm=palm: unit_(a - palm * (a @ palm))
        middle = flat(j[side + "MiddleDistal"] - j[side + "MiddleProximal"])
        for i, n in enumerate(fingers, 1):
            bones = [side + n + q for q in ("Proximal", "Intermediate", "Distal")]
            for k in range(3):
                j = joints_of(person)
                at = j[bones[k]]
                way = unit_((j[bones[k + 1]] if k < 2 else 2 * at - j[bones[k - 1]]) - at)
                share = part_of(person, *bones[k:])
                if k == 0 and (n != "Thumb" or thumb):
                    a, b = flat(way), (middle if n != "Thumb" else shaft)
                    angle = math.atan2(np.cross(a, b) @ palm, a @ b)
                    angle = angle * gather if n != "Thumb" else -math.copysign(math.radians(thumb), angle)
                    swing(person, share, at, turned(palm, angle), joints(i, 2))
                    j = joints_of(person)
                    way = unit_(j[bones[1]] - at)
                bend = CURL[n][k] * curl
                axis = np.cross(way, palm if n != "Thumb" else palm * 0.7 - shaft * 0.7)
                swing(person, share, at, turned(unit_(axis), math.radians(bend)), joints(i, k + 2))
                person.curled[bones[k]] = bend
        if stout != 1:
            j = joints_of(person)
            for n in fingers:
                line = np.array([j[side + n + q] for q in ("Proximal", "Intermediate", "Distal")])
                share = part_of(person, side + n)
                m = np.flatnonzero(share > 0.02)
                v = person.v[m]
                way = unit_(line[2] - line[1])
                line = np.concatenate([line, [line[2] + way * max(((v - line[2]) @ way).max() - 0.006, 0.004)]])
                near, far, start = np.zeros_like(v), np.full(len(v), 9.0), np.zeros(len(v))
                for k, (a, b) in enumerate(zip(line, line[1:])):
                    t = np.clip(((v - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
                    on = a + t[:, None] * (b - a)
                    d = np.linalg.norm(v - on, axis=1)
                    closer = d < far
                    near[closer], far[closer], start[closer] = on[closer], d[closer], k + t[closer]
                more = (stout - 1) * np.clip(start / 0.7, 0.3, 1) * share[m]
                person.v[m] = v + (v - near) * more[:, None]


def turned(axis, angle):
    """The rotation about an axis by an angle in radians."""
    x, y, z = axis
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(angle) * k + (1 - math.cos(angle)) * k @ k


def section(points, centre, axis, front=(0, -1, 0), around=32, half=0.014):
    """Outline of a body slice as if a cloth were pulled tight round it: radius at even angles."""
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    f = np.asarray(front, float) - axis * np.dot(front, axis)
    f /= np.linalg.norm(f)
    s = np.cross(axis, f)
    q = points - centre
    th = np.linspace(0, 2 * math.pi, around, endpoint=False)
    wide = np.linspace(0, 2 * math.pi, 96, endpoint=False)
    for grow in (1, 2, 3, 4, 6, 8):  # a thicker slice where the body has few points, until they surround the centre
        near = np.abs(q @ axis) < half * grow
        a, b = q[near] @ s, q[near] @ f
        far = (a[:, None] * np.sin(wide) + b[:, None] * np.cos(wide)).max(0) if near.any() else np.zeros(96)
        if near.sum() > 7 and far.min() > 0.004:
            break
    c = np.cos(th[:, None] - wide[None])
    r = np.where(c > 0.15, far / np.maximum(c, 0.15), 9).min(1)
    return r, np.sin(th)[:, None] * s + np.cos(th)[:, None] * f


def wrap(points, path, ease, around=32, front=(0, -1, 0), wrinkle=None, level=False, half=0.014):
    """A tube of cloth round the body along a path. ease: slack at each station.

    wrinkle(t, angle) adds to the radius. level keeps every ring flat (skirts, belts).
    Returns vertices (rows x around) and faces.
    """
    path = np.asarray(path, float)
    n = len(path)
    ease = np.broadcast_to(ease, n)
    tan = np.gradient(path, axis=0)
    th = np.linspace(0, 2 * math.pi, around, endpoint=False)
    rows = []
    for i in range(n):
        r, d = section(points, path[i], (0, 0, 1) if level else tan[i], front, around, half)
        r = r + ease[i]
        if wrinkle:
            r = r + wrinkle(i / (n - 1), th)
        rows.append(path[i] + d * r[:, None])
    v = np.concatenate(rows)
    f = grid_faces(n, around, closed=True)
    down = level and path[-1][2] < path[0][2]
    return v, f[:, ::-1] if down else f


def skin_cloth(person, keep, ease, rounds=10):
    """Close-fitting cloth: the body's own surface moved outward and smoothed. ease may vary per point.

    The open edges are turned in until they meet the skin, so nobody looks into a sleeve or a neck opening.
    """
    v, f, used = person.piece(keep)
    n = normals(v, f)
    e = np.broadcast_to(ease, len(person.v))[used]
    out = smooth(v + n * e[:, None], f, rounds, 0.6)
    a, b = np.concatenate([f[:, [k, (k + 1) % 4]] for k in range(4)]).T
    key = a.astype(np.int64) * len(v) + b
    rim = ~np.isin(key, b.astype(np.int64) * len(v) + a)
    a, b = a[rim], b[rim]
    ring, at = np.unique(np.r_[a, b], return_inverse=True)
    at = at.reshape(2, -1) + len(v)
    return np.concatenate([out, v[ring] - n[ring] * 0.003]), np.concatenate([f, np.c_[b, a, at[0], at[1]]]), np.r_[used, used[ring]]


def buckle(centre, wide, high, bar, curve=1.0, step=0.0026):
    """A square belt buckle with a pin. centre is on the belt's surface, facing -y."""
    c = np.asarray(centre, float)

    def frame(p):
        x, z = p[:, 0] - c[0], p[:, 2] - c[2]
        y = p[:, 1] - c[1] - curve * x * x
        r = lambda hx, hz, q: np.hypot(np.maximum(np.abs(x) - hx + q, 0), np.maximum(np.abs(z) - hz + q, 0)) - q
        d = np.maximum(r(wide, high, bar * 0.8), -r(wide - bar, high - bar, bar * 0.4))
        pin = capsule(np.c_[x, y, z], (-wide + bar * 0.5, -bar * 0.2, 0), (wide * -0.25, -bar * 0.2, 0), bar * 0.42)
        return np.minimum(smax(d, np.abs(y) - bar * 0.48, bar * 0.3), pin)

    m = vec(wide + 0.01, bar + 0.01 + curve * wide**2, high + 0.01)
    return surface(frame, c - m, c + m, step)


def ironed(v, f, weight, rounds=40):
    """Cloth pulled flat where weight is 1: loose cloth hangs across the body's own small shapes."""
    e = edges(f)
    e = np.concatenate([e, e[:, ::-1]])
    many = np.maximum(np.bincount(e[:, 0], minlength=len(v)), 1)[:, None]
    for _ in range(rounds):
        v = v + (np.stack([np.bincount(e[:, 0], v[e[:, 1], k], len(v)) for k in range(3)], 1) / many - v) * weight[:, None] * 0.6
    return v


def boot(ankle, toe, heel, top, shaft, wide, step=0.0045, plump=0.0, sole=0.024, full=0.0):
    """A leather boot with a sole. shaft(z) gives (centre x, centre y, half width) up to the height top. sole: its height.
    full: from 0 to 1, how far the leather stands straight up from the sole instead of curving in under the foot.

    plump: from 0 to 1, how evenly the instep runs down into the toes.
    """
    ax, ay = ankle[0], ankle[1]

    def field(p):
        x, y, z = p.T
        cx, cy, w = shaft(z)
        d = (np.hypot((x - cx) / w, (y - cy) / (w * 1.12)) - 1) * w * 0.85
        d = np.maximum(d, np.maximum(z - top, wide * 1.1 - z))
        ball = vec(toe[0] * 0.55 + ax * 0.45, toe[1] * 0.62 + ay * 0.38, 0)
        a = capsule(p, (heel[0], heel[1], wide * 1.10), (ball[0], ball[1], wide * 1.05), wide * 0.92, wide)
        b = capsule(p, (ball[0], ball[1], wide * 1.0), (toe[0], toe[1], wide * 0.86), wide, wide * 0.92)
        on = ball + (vec(toe[0], toe[1], 0) - ball) * 0.75 * plump
        up = capsule(p, (ax, ay, ankle[2]), (on[0], on[1], wide * (1.30 - 0.30 * plump)), wide * 0.86, wide * (0.70 + 0.12 * plump))
        foot = smin(smin(a, b, 0.02), up, 0.035 + 0.025 * plump)
        flat = np.c_[x, y, 0 * z]
        if full:
            r = wide * (0.90 + 0.08 * full)
            wall = np.minimum(capsule(flat, (heel[0], heel[1], 0), (ball[0], ball[1], 0), r * 0.95, r), capsule(flat, (ball[0], ball[1], 0), (toe[0], toe[1], 0), r, r * 0.94))
            foot = smin(foot, smax(wall, z - wide * 0.55 * full, 0.02), 0.022)
        d = smax(smin(d, foot, 0.025 + 0.025 * plump), sole / 2 - z, 0.004)
        s = np.minimum(capsule(flat, (heel[0], heel[1], 0), (ball[0], ball[1], 0), wide * 0.98, wide * 1.06), capsule(flat, (ball[0], ball[1], 0), (toe[0], toe[1], 0), wide * 1.06, wide * 0.98))
        s = smax(s, np.abs(z - sole / 2) - sole / 2, 0.004)
        arch = np.maximum(np.abs(y - (heel[1] + (ball[1] - heel[1]) * 0.55)) - wide * 0.42, z - sole / 3)
        return np.minimum(d, np.maximum(s, -arch))

    lo = np.minimum(np.minimum(toe, heel), ankle)[:2] - wide * 1.5
    hi = np.maximum(np.maximum(toe, heel), ankle)[:2] + wide * 1.7
    v, f = surface(field, (*lo, -0.004), (*hi, top + 0.006), step)
    v = smooth(v, f, 2)
    v[:, 2] = np.maximum(v[:, 2], 0)
    return v, f


def drawn_boot(at, way, shaft, instep, plan, sole, heel, top, creases=(), soft=0.045, step=0.0031):
    """A boot built from its side view, with a sole, an arch and a heel of its own.

    at: the back of the heel on the ground, way: where the toes point. Lengths in metres, forward from there.
    shaft: rows of (height, its back, its front, half width). instep: (forward, height) of the leather from the shaft to the toe.
    plan: (forward, radius) of circles that make the outline seen from above. sole: (forward, underside, upper side).
    heel: how long the heel is. creases: (height at the back, height at the front, depth, width, from, to), from and to: which
    part of the way forward each covers, or (forward, None, depth, width, 0, 0) for one across the toes.
    Returns points, faces and a function that gives (forward, aside, upper side of the sole) for any point.
    """
    at, way = np.asarray(at, float)[:2], unit(np.asarray(way, float)[:2])
    aside = np.array([-way[1], way[0]])
    shaft, instep, plan, sole = (np.array(q, float) for q in (shaft, instep, plan, sole))
    shaft = shaft[np.argsort(shaft[:, 0])]
    slope = np.abs(np.gradient(instep[:, 1], instep[:, 0]))

    def local(p):
        e = p[:, :2] - at
        return e @ way, e @ aside

    def outline(q, more=0.0):
        z = [np.r_[f, 0.0, 0.0] for f in plan[:, 0]]
        return np.min([capsule(q, a, b, r0 + more, r1 + more) for a, b, r0, r1 in zip(z, z[1:], plan[:, 1], plan[1:, 1])], 0)

    def field(p):
        f, off = local(p)
        h = p[:, 2]
        flat = np.c_[f, off, 0 * f]
        back, front, wide = (np.interp(h, shaft[:, 0], shaft[:, k]) for k in (1, 2, 3))
        long = (front - back) / 2
        leg = (np.hypot((f - back - long) / long, off / wide) - 1) * np.minimum(long, wide) * 0.9
        leg = np.maximum(leg, np.maximum(h - top, 0.06 - h))
        up = (h - np.interp(f, instep[:, 0], instep[:, 1])) / np.sqrt(1 + np.interp(f, instep[:, 0], slope) ** 2)
        up = up + 0.35 * np.clip(np.abs(off) - 0.012, 0, 1)  # it falls off to both sides
        low, high = np.interp(f, sole[:, 0], sole[:, 1]), np.interp(f, sole[:, 0], sole[:, 2])
        foot = np.maximum(smax(outline(flat), up, soft), high - 0.004 - h)
        body = smin(leg, foot, 0.022)
        tread = smax(outline(flat, 0.0045), np.maximum(h - high, low - h), 0.003)
        block = smax(np.maximum(outline(flat, 0.0035), f - heel), np.maximum(h - high, -h), 0.003)
        return np.minimum(body, np.minimum(tread, block))

    long = instep[:, 0].max() + 0.03
    ends = np.concatenate([at + way * a + aside * b for a in (-0.02, long) for b in (-0.09, 0.09)]).reshape(-1, 2)
    v, f_ = surface(field, (*ends.min(0), -0.004), (*ends.max(0), top + 0.006), step)
    v = smooth(v, f_, 2)
    v[:, 2] = np.maximum(v[:, 2], 0)
    n = normals(v, f_)
    f, off = local(v)
    move = np.zeros(len(v))
    wobble = 0.007 * np.sin(off * 41 + f * 17 + 0.8) + 0.003 * np.sin(off * 97 - f * 31)
    leather = np.clip((v[:, 2] - np.interp(f, sole[:, 0], sole[:, 2]) - 0.006) / 0.012, 0, 1)
    for a, b, deep, wide, first, last in creases:
        if b is None:
            x = f - a - 0.25 * np.abs(off) + wobble * 0.5
            there = np.clip(n[:, 2] * 1.6, 0, 1) * np.clip(1.3 - np.abs(off) / 0.05, 0, 1)
        else:
            z = np.interp(v[:, 2], shaft[:, 0], shaft[:, 1]), np.interp(v[:, 2], shaft[:, 0], shaft[:, 2])
            t = (f - z[0]) / (z[1] - z[0])
            x = v[:, 2] - (a + (b - a) * t) + wobble
            there = np.clip((t - first) / 0.22 + 0.3, 0, 1) * np.clip((last - t) / 0.22 + 0.3, 0, 1)
        move += there * deep * (0.75 * np.exp(-(((x - 1.7 * wide) / (1.3 * wide)) ** 2)) + 0.35 * np.exp(-(((x + 1.6 * wide) / (1.2 * wide)) ** 2)) - np.exp(-((x / wide) ** 2)))
    v = v + n * (move * leather)[:, None]
    return v, f_, lambda q: (*local(q), np.interp(local(q)[0], sole[:, 0], sole[:, 2]))


def boot_top(at, way, rows, around=40, sag=0.006):
    """The top of a boot, turned over and hanging down outside, as drawn. at, way: as for `drawn_boot`.
    rows: (height, its back, its front, half width) from the fold down to the free edge.
    It closes inwards at both ends, so no gap shows. The third ring of points is the fold."""
    at, way = np.asarray(at, float)[:2], unit(np.asarray(way, float)[:2])
    aside = np.array([-way[1], way[0]])
    a = np.linspace(0, 2 * math.pi, around, endpoint=False)
    first, last = np.array(rows[0], float), np.array(rows[-1], float)
    less = lambda q, down, by: q + [-down, by, -by, -by]
    whole = [less(first, 0.040, 0.034), less(first, 0.002, 0.012), first, *np.array(rows[1:], float), less(last, 0.004, 0.005), less(last, -0.012, 0.022), less(last, -0.050, 0.040)]
    out = []
    for h, back, front, wide in whole:
        t = np.clip((first[0] - h) / (first[0] - last[0]), 0, 1)
        uneven = 1 + 0.018 * t * np.sin(3 * a + 0.7) + 0.010 * t * np.sin(5 * a + 2.0)
        x, y = np.cos(a) * (front - back) / 2 * uneven, np.sin(a) * wide * uneven
        out.append(np.c_[at + np.outer(x + (front + back) / 2, way) + np.outer(y, aside), h + sag * t * (np.sin(a + 0.9) + 0.6 * np.sin(2 * a + 2.4))])
    v, f = np.concatenate(out), grid_faces(len(out), around, closed=True)
    return v, facing(v, f, np.r_[at + way * (first[1] + first[2]) / 2, (first[0] + last[0]) / 2])


def cloak(body, ring, hem, ease, rows=26, cols=61, sway=None, slope=3.4, clasp=0):
    """A cloak that lies on the shoulders and hangs from their widest line.

    body: points it must clear. ring(a) and hem(a) give the height of the neckline and the lower edge
    at an angle (0 in front, 180 behind, negative on the character's right). ring also gives the
    radius at the neck: ring(a) -> (height, radius). sway(a, drop) adds folds to the radius.
    clasp: the angle at which it closes.
    slope: how far it goes out for every metre it goes down from the neck; small for sloping shoulders.
    Returns the outer sheet as (rows * cols) points.
    """
    top = float(body[:, 2].max())
    zs = np.linspace(top, 0.0, 150)
    table = np.zeros((len(zs), 72))
    mid = vec(0, float(np.median(body[:, 1])), 0)
    for i, z in enumerate(zs):
        near = np.abs(body[:, 2] - z) < 0.012
        if near.sum() > 7:
            r, _ = section(body, mid + vec(0, 0, z), (0, 0, 1), around=72)
            table[i] = r
    table = np.maximum.accumulate(table, 0)  # cloth never goes back in under the shoulders
    table = np.maximum(table, gaussian_filter(table, (4, 2.0), mode=("nearest", "wrap")))  # and bridges the hollows between them
    table = gaussian_filter(table, (2, 1.2), mode=("nearest", "wrap"))
    grid = []
    for a in np.linspace(0, 360, cols):  # the seam is at the clasp
        b = (a + clasp + 180) % 360 - 180  # degrees from the front, negative on the right
        zt, rt = ring(b)
        zb = min(hem(b), zt - 0.004)
        z = np.linspace(zt, zb, 90)
        col = (b % 360) / 5
        low, share = int(col) % 72, col % 1
        tight = np.interp(-z, -zs, table[:, low] * (1 - share) + table[:, (low + 1) % 72] * share) + 0.012
        r = tight - 0.012 + ease * np.clip((zt - z) / 0.05, 0.5, 1)
        r = np.maximum(np.minimum(r, np.maximum(rt + slope * (zt - z), tight)), rt)  # it slopes down from the neck, never a flat shelf
        if sway:
            r = r + sway(b, np.clip(zt - z, 0, None))
        step = np.r_[0, np.cumsum(np.hypot(np.diff(z), np.diff(r)))]
        k = np.interp(np.linspace(0, step[-1], rows), step, np.arange(90))
        z, r = np.interp(k, np.arange(90), z), np.interp(k, np.arange(90), r)
        d = vec(math.sin(math.radians(b)), -math.cos(math.radians(b)), 0)
        grid.append(mid + d * r[:, None] + vec(0, 0, 1) * z[:, None])
    g = np.stack(grid, 1)  # rows x cols
    return g


def sheet_faces(g, centre):
    rows, cols = g.shape[:2]
    v = g.reshape(-1, 3)
    return v, facing(v, grid_faces(rows, cols), centre)


def sheet_of_cloth(fig, name, g, size, inner, thick, paint, lining, centre, light=None, firm=0.0, hem=False, **k):
    """Cloth from a fine grid of points: a light outside and an even lighter lining, each with the light of the fine one.

    g: rows x columns x 3, first and last column equal if it closes. light: from sculpt.folded(), if it has folds.
    size, inner: (rows, columns) of the light versions. thick: one number, or one per point (rows x columns x 1).
    firm: the top share that does not swing (Curtain's `held`). It gets rows of its own: a face that reaches from there
    far into the swinging part would pull the edge along, and a slit opens under the cloth that lies over it.
    hem: the last row is closed between outside and lining, so that the edge shows how thick the cloth is.
    """
    v, f = sheet_faces(g, centre)
    true = normals(v, f).reshape(g.shape)
    n = (true if light is None else light.normals).reshape(g.shape).copy()
    if np.allclose(g[:, 0], g[:, -1]):
        n[:, 0] = n[:, -1] = n[:, 0] + n[:, -1]
        n = n / np.linalg.norm(n, axis=2, keepdims=True)
    shut = np.allclose(g[:, 0], g[:, -1])
    inward = gaussian_filter(true[:, :-1] if shut else true, (3, 3, 0), mode=("nearest", "wrap" if shut else "nearest", "nearest"))  # even, or the lining cuts through the outside in a deep fold
    inward = np.concatenate([inward, inward[:, :1]], 1) if shut else inward
    inward /= np.linalg.norm(inward, axis=2, keepdims=True)
    much = math.sqrt(max(fig.fine, 1))
    if hem:
        inner, last = (inner[0], size[1]), []  # both sides end in the same points
    for part, (r, c), way, p in (("", size, 1, paint), ("_lining", inner, -1, lining)):
        r, c = (min(m, round((x - 1) * much) + 1) for m, x in zip(g.shape, (r, c)))
        i, j = (np.round(np.linspace(0, m - 1, x)).astype(int) for m, x in zip(g.shape, (r, c)))
        i = np.union1d(i, np.arange(np.ceil(firm * (g.shape[0] - 1)) + 1).astype(int) if firm else i)
        r = len(i)
        layer = g if way > 0 else g - inward * thick
        low, faces = layer[np.ix_(i, j)].reshape(-1, 3), grid_faces(r, c)
        near = n[np.ix_(i, j)].reshape(-1, 3)
        if (normals(low, faces) * near).sum() * way < 0:
            faces = np.c_[faces[:, :1], faces[:, :0:-1]]  # split like the other side, or the two cross where the cloth is bent
        fig.add(name + part, low, faces, p, detail=(layer.reshape(-1, 3), n.reshape(-1, 3) * way, f), tilt=light and (lambda q, way=way: light.tilt(q, way)), **k)
        if hem:
            last.append(layer[-1, j])
    if hem:
        a, b = last
        fold = (a + b) / 2 + unit(gaussian_filter(g[-1] - g[-3], (2, 0), mode="nearest"))[j] * np.linalg.norm(a - b, axis=1)[:, None] * 0.22
        low, faces = np.concatenate([a, a * 0.75 + fold * 0.25, fold, b * 0.75 + fold * 0.25, b]), grid_faces(5, len(a))
        fig.add(name + "_hem", low, faces if (normals(low, faces)[2 * len(a) : 3 * len(a)] * (fold - (a + b) / 2)).sum() > 0 else faces[:, ::-1], paint, sharp=60, **k)


BRAID = ((0.0, 0.1), (0.05, 0.85), (0.16, 1.0), (0.28, 0.70), (0.78, 0.70), (0.90, 1.0))  # across a braid: place from its inner side to the edge, height


def braided(a, b, m, o, lift, thick, down, loop=False):
    """The surface of a flat braid with a raised cord along both sides, laid round an edge. a: the edge, b: how far the
    braid reaches in, m and o: the way the cloth faces at both, down: from b to a, as long as the braid sticks out."""
    face = [(b * (1 - u) + a * u + down * (u > 0.8) * 0.5, unit(o * (1 - u) + m * u), h) for u, h in BRAID]
    rows = [p + n * lift * h for p, n, h in face] + [a + m * lift * 0.5 + down, a - m * (thick + lift * 0.5) + down]
    rows += [p - n * (thick + lift * h) for p, n, h in face[::-1]]
    k = len(rows)
    v, f = np.stack(rows, 1).reshape(-1, 3), grid_faces(len(a), k, closed=True)
    if loop:
        last = np.arange(k) + (len(a) - 1) * k
        f = np.concatenate([f, np.c_[last, np.roll(last, -1), np.roll(np.arange(k), -1), np.arange(k)]])
    return v, f if (normals(v, f)[2::k] * m).sum() > 0 else f[:, ::-1]


def band(g, wide, every, lift=0.003, thick=0.008, braid=False):
    """A flat trim along the first row of a sheet: it lies on both sides of the edge and closes it.
    braid: with raised cords, and closed in itself on a sheet that closes."""
    n = normals(g.reshape(-1, 3), grid_faces(*g.shape[:2])).reshape(g.shape)
    if (n[0] * (g[0] - g.mean((0, 1)))).sum() < 0:
        n = -n
    step = np.vstack([np.zeros(g.shape[1]), np.cumsum(np.linalg.norm(np.diff(g, axis=0), axis=2), axis=0)])
    k = np.argmax(step > wide, axis=0)
    i = np.arange(g.shape[1])
    t = ((wide - step[k - 1, i]) / (step[k, i] - step[k - 1, i]))[:, None]
    up, over = g[k - 1, i] * (1 - t) + g[k, i] * t, n[k - 1, i] * (1 - t) + n[k, i] * t
    c = np.unique(np.r_[np.arange(0, g.shape[1], every), g.shape[1] - 1])
    a, b, m, o = g[0, c], up[c], n[0, c], over[c]
    down = a - b
    down = down / np.linalg.norm(down, axis=1, keepdims=True) * lift
    if not braid:
        v = np.stack([b + o * lift, a + m * lift + down, a - m * (thick + lift) + down, b - o * (thick + lift)], 1).reshape(-1, 3)
        f = grid_faces(len(c), 4, closed=True)
        return v, f if (normals(v, f)[1::4] * m).sum() > 0 else f[:, ::-1]
    if np.allclose(g[:, 0], g[:, -1]):
        m[0] = o[0] = unit(m[0] + m[-1])
        return braided(a[:-1], b[:-1], m[:-1], unit(o)[:-1], lift, thick, down[:-1], loop=True)
    return braided(a, b, m, unit(o), lift, thick, down)


def inwards(lines, faces, wide):
    """Lines of points that run from an edge into the cloth -> the places this far from the edge, and the way the cloth faces there."""
    step = np.concatenate([np.zeros((len(lines), 1)), np.cumsum(np.linalg.norm(np.diff(lines, axis=1), axis=2), axis=1)], 1)
    at = lambda q: np.array([[np.interp(wide, s, k[:, i]) for i in range(3)] for s, k in zip(step, q)])
    return at(lines), unit(at(faces))


def rim(g, wide, hem, centre):
    """The edge down the first column of a sheet, round the corner and along its last row over so many columns (hem), for
    braided(): (the edge, places this far inside it, the way the cloth faces at both). centre: what the cloth hangs around."""
    n = normals(*sheet_faces(g, centre)).reshape(g.shape)
    a1, a2 = g[:, 0], g[-1, 1:hem]
    b1, m1 = inwards(g[:, :hem], n[:, :hem], wide)
    b2, m2 = inwards(g[::-1, 1:hem].transpose(1, 0, 2), n[::-1, 1:hem].transpose(1, 0, 2), wide)
    far1, far2 = np.linalg.norm(a1 - g[-1, 0], axis=1) > wide * 1.05, np.linalg.norm(a2 - g[-1, 0], axis=1) > wide * 1.05
    in1, in2 = unit(b1[far1][-1] - a1[far1][-1]), unit(b2[far2][0] - a2[far2][0])
    corner = g[-1, 0]
    a = np.concatenate([a1[far1], corner[None], a2[far2]])
    b = np.concatenate([b1[far1], (corner + (in1 + in2) * wide)[None], b2[far2]])
    m = np.concatenate([n[:, 0][far1], n[-1, 0][None], n[-1, 1:hem][far2]])
    o = np.concatenate([m1[far1], unit(m1[far1][-1] + m2[far2][0])[None], m2[far2]])
    return a, b, m, o


def joined_edges(first, then, reach=0.05):
    """Two edges that meet, as from rim(), made one: over this many metres on both sides they give way to each other."""
    a, c = (np.array(q, float) for q in (first, then))
    gap = c[:2, 0] - a[:2, -1]
    way = lambda q: np.r_[0, np.cumsum(np.linalg.norm(np.diff(q[0], axis=0), axis=1))]
    s, t = way(a), way(c)
    ease = lambda d: (lambda k: k * k * (3 - 2 * k))(np.clip(1 - d / reach, 0, 1))[None, :, None] * 0.5
    a[:2] += gap[:, None] * ease(s[-1] - s)
    c[:2] -= gap[:, None] * ease(t)
    out = np.concatenate([a, c[:, 1:]], 1)
    d = np.r_[s - s[-1], t[1:]]
    k = np.clip(1.5 - np.abs(d) / reach, 0, 1)[None, :, None]
    out = out * (1 - k) + gaussian_filter(out, (0, 1.5, 0), mode="nearest") * k
    out[2:] = unit(out[2:])
    return out


def rolled(points, a, b, profile, around=24):
    """A rolled cuff round a limb from a to b: profile is a list of (share of the way, metres out from the limb)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    way = (b - a) / np.linalg.norm(b - a)
    size, d = [], None
    for t in (0.0, 0.5, 1.0):
        r, d = section(points, a + (b - a) * t, way, around=around)
        size.append(gaussian_filter(r, around / 12, mode="wrap"))
    rows = []
    for t, out in profile:
        r = [np.interp(t, (0, 0.5, 1), [q[i] for q in size]) for i in range(around)]
        rows.append(a + (b - a) * t + d * (np.array(r) + out)[:, None])
    v, f = np.concatenate(rows), grid_faces(len(rows), around, closed=True)
    return v, facing(v, f, (a + b) / 2)


def ribbon(line, up, wide, thick):
    """A flat closed band along a ring of points: up is the direction of its width at every point."""
    line = np.asarray(line, float)
    tan = np.roll(line, -1, 0) - np.roll(line, 1, 0)
    up = np.broadcast_to(np.asarray(up, float), line.shape)
    up = up - tan * ((up * tan).sum(1) / (tan * tan).sum(1))[:, None]
    up = up / np.linalg.norm(up, axis=1, keepdims=True)
    out = np.cross(tan, up)
    out = out / np.linalg.norm(out, axis=1, keepdims=True)
    out = out * np.sign((out * (line - line.mean(0))).sum())
    v = np.stack([line + up * x * wide / 2 + out * y * thick / 2 for x, y in ((-1, 1), (1, 1), (1, -1), (-1, -1))], 1).reshape(-1, 3)
    v = np.r_[v, v[:4]]
    f = grid_faces(len(line) + 1, 4, closed=True)
    f = np.where(f >= len(line) * 4, f - len(line) * 4, f)
    v = v[: len(line) * 4]
    return v, facing(v, f, line.mean(0)) if (normals(v, f)[::4] * out).sum() > 0 else f[:, ::-1]


def lined(v, f, near, deep=0.004):
    """The inside of a cloth that is only modelled from outside, where one can look into it: along the opening of a coat,
    and through its armholes into the sleeves. Without it the sky shows there, because nothing is drawn from behind.

    near: a mask, the points where it is needed. deep: metres under the cloth, one number or one per point. Where a sleeve
    bends it must lie deeper than at an edge, or its fewer faces come through the cloth."""
    f, deep = f[near[f].all(1)], np.broadcast_to(deep, len(v))[:, None]
    ring, j = np.unique(f, return_inverse=True)
    return (v - normals(v, f) * deep)[ring], j.reshape(f.shape)[:, ::-1]


def clipped(v, f, inside, turn=0.006):
    """Cut a surface exactly along a drawn line: keep where inside is positive.

    The new edge is turned in by this much, so that the cloth shows a thickness there.
    """
    t, d = tris(f), np.where(np.abs(inside) < 1e-7, 1e-7, inside)
    n = normals(v, f)
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), 1)
    e = np.unique(e[d[e[:, 0]] * d[e[:, 1]] < 0], axis=0)
    k = (d[e[:, 0]] / (d[e[:, 0]] - d[e[:, 1]]))[:, None]
    at = {(a, b): len(v) + i for i, (a, b) in enumerate(e)}
    out = np.concatenate([v, v[e[:, 0]] * (1 - k) + v[e[:, 1]] * k])
    on = np.concatenate([n, n[e[:, 0]] * (1 - k) + n[e[:, 1]] * k])
    mid = lambda a, b: at[(min(a, b), max(a, b))]
    faces, rim = [t[(d[t] > 0).all(1)]], []
    for q in t[((d[t] > 0).sum(1) % 3) > 0]:
        i = int(np.argmax(d[q] > 0)) if (d[q] > 0).sum() == 1 else int(np.argmin(d[q] > 0))
        a, b, c = q[i], q[(i + 1) % 3], q[(i + 2) % 3]
        x, y = mid(a, b), mid(a, c)
        if d[a] > 0:
            faces.append([[a, x, y]])
            rim.append((x, y))
        else:
            faces.append([[x, b, c], [x, c, y]])
            rim.append((y, x))
    if turn and rim:
        a, b = np.array(rim).T
        ring, j = np.unique(np.r_[a, b], return_inverse=True)
        j = j.reshape(2, -1) + len(out)
        out = np.concatenate([out, out[ring] - unit(on[ring]) * turn])
        faces += [np.c_[b, a, j[0]], np.c_[b, j[0], j[1]]]
    f = np.concatenate(faces)
    used, f = np.unique(f, return_inverse=True)
    return out[used], f.reshape(-1, 3)


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


def trim(line, out, wide, thick, side=0.0):
    """A flat braid along a line on cloth. out: the way the cloth faces. side: from -1 to 1, how far it lies to one side of the line."""
    line, out = np.asarray(line, float), unit(np.broadcast_to(out, np.shape(line)))
    way = unit(np.gradient(line, axis=0))
    across = unit(np.cross(way, out))
    out = np.cross(across, way)
    c = line + across * side * wide / 2
    ring = [(-1, 0), (-0.93, 0.85), (-0.76, 1), (-0.56, 0.72), (0.56, 0.72), (0.76, 1), (0.93, 0.85), (1, 0)]
    v = np.stack([c + across * a * wide / 2 + out * b * thick for a, b in ring], 1).reshape(-1, 3)
    f = grid_faces(len(line), len(ring))
    return v, f if (normals(v, f)[3 :: len(ring)] * out).sum() > 0 else f[:, ::-1]


def leaf(inner, outer, bulge, thick, rows=5):
    """A collar or a lapel: cloth between the line where it folds over and its free edge. bulge: how far it stands off between them."""
    a, b = np.asarray(inner, float), np.asarray(outer, float)
    t = np.linspace(0, 1, rows)[:, None, None]
    g = a * (1 - t) + b * t
    n = normals(g.reshape(-1, 3), grid_faces(rows, len(a))).reshape(g.shape)
    n *= np.sign((n[..., 1] * g[..., 1]).sum() + 1e-9) if abs(n[..., 1].mean()) > 0.2 else np.sign(n[..., 2].sum())
    wide = np.linalg.norm(b - a, axis=1)[None, :, None]
    g = g + n * np.minimum(bulge, 0.35 * wide) * np.sin(np.pi * t**0.7)  # where it runs out to a point it lies flat
    thick = np.broadcast_to(thick, g.shape[:2]).ravel()  # one number, or one for each place along the leaf
    return g, thicken(*_faced(g, n), rows, len(a), thick)[:2]


def collar(low, fold, free, roll=0.004, bulge=0.010, lies=None, cut=None, thick=0.0022, turned=6, fall=16):
    """A shirt's collar in one piece, from one end of its opening round the neck to the other: sewn on, up, over the fold and
    down to its free edge. Beside the opening there is hardly any way up, and it is the shirt's own front that is folded open.

    low, fold, free: three lines with as many points each, along the seam on the cloth, along the fold and along the free edge.
    roll: how round the fold is, bulge: how far the fall stands off between fold and edge. lies(points): moves places out of what
    lies under the fall. cut(points): negative where a notch is cut out, such as the one between collar and lapel. A notch never
    reaches the fold, so that the piece stays whole. Gives back points, faces and the sheet as it was before the cut, for rig.Sewn."""
    low, fold, free = (np.asarray(k, float) for k in (low, fold, free))
    wide = np.linalg.norm(free - fold, axis=1, keepdims=True)
    along, down = unit(np.gradient(fold, axis=0)), unit(free - fold)
    down = unit(down - along * (down * along).sum(1, keepdims=True))
    out = np.cross(along, down)
    out = out * np.sign((out * (fold - fold.mean(0))).sum() + 1e-9)
    r = np.minimum(roll, 0.30 * wide)
    rows = [low + (fold + down * r - out * r - low) * t for t in np.linspace(0, 1, 5)[:-1]]
    rows += [fold + down * r * (1 - np.sin(a)) - out * r * np.cos(a) for a in np.linspace(0, np.pi, turned)]
    start = rows[-1]
    n_ = np.minimum(bulge, 0.22 * wide)
    for t in np.linspace(0, 1, fall + 1)[1:]:
        q = start + (free - start) * t + out * n_ * np.sin(np.pi * t**0.75)
        rows.append(q if lies is None else lies(q, t))
    g = np.stack(rows)
    g[5 + turned :] = gaussian_filter(g, (0.8, 0.8, 0), mode="nearest")[5 + turned :]
    v = g.reshape(-1, 3)
    f = grid_faces(len(g), len(fold))
    middle = (4 + turned + fall // 3) * len(fold) + np.arange(len(fold))
    if (normals(v, f)[middle] * out).sum() < 0:
        f = f[:, ::-1]
    if cut is not None:
        far = np.where(np.arange(len(v)) < (5 + turned) * len(fold), 0.01, cut(v))
        v, f = clipped(v, f, far, 0)
        f = f[:, [0, 1, 2, 2]]
    v, f = thicken(v, f, 1, len(v), thick)[:2]
    f = tris(f)
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])]
    return v, f[:, [0, 1, 2, 2]], g


def _faced(g, n):
    v, f = g.reshape(-1, 3), grid_faces(*g.shape[:2])
    return v, f if (normals(v, f) * n.reshape(-1, 3)).sum() > 0 else f[:, ::-1]


def parted(v, f, one, other, gap=0.010, rounds=6):
    """Two parts of the same cloth that hang into each other, such as a sleeve and the side of a coat, laid side by side.
    one, other: which points belong to each. The first gives way more than the second."""
    from scipy.sparse import coo_matrix

    e = np.concatenate([f[:, [k, (k + 1) % f.shape[1]]] for k in range(f.shape[1])])
    e = np.concatenate([e, e[:, ::-1]])
    near = coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (len(v), len(v))).tocsr()
    near = near.multiply(1 / np.maximum(near.sum(1), 1)).tocsr()
    a, b = np.flatnonzero(one), np.flatnonzero(other)
    v = v.copy()
    for _ in range(rounds):
        n = normals(v, f)
        move = np.zeros_like(v)
        for these, those, share in ((a, b, 0.7), (b, a, 0.3)):
            d, j = cKDTree(v[those]).query(v[these], k=6, distance_upper_bound=0.05)
            ok = np.isfinite(d[:, 0])
            i, j = these[ok], those[np.minimum(j[ok], len(those) - 1)]
            m = unit(n[j].mean(1))
            off = ((v[i] - v[j].mean(1)) * m).sum(1)
            facing_ = (n[i] * m).sum(1) < 0.3
            move[i] += m * (np.clip(gap - off, 0, 0.03) * facing_ * share)[:, None]
        for _ in range(4):
            soft = near @ move
            move = np.where(np.linalg.norm(soft, axis=1, keepdims=True) > np.linalg.norm(move, axis=1, keepdims=True), soft, move * 0.5 + soft * 0.5)
        v = v + move
    return v


def frayed(edge_, down, out, rng, gap=0.0040, long=(0.005, 0.016), wide=0.0009):
    """Loose threads along the edge of a torn cloth. edge_: points along it, down: which way the cloth runs there, out: which way it faces."""
    edge_, down, out = (np.asarray(k, float) for k in (edge_, down, out))
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(edge_, axis=0), axis=1))]
    t = np.arange(0, s[-1], gap) + rng.uniform(-0.4, 0.4, len(np.arange(0, s[-1], gap))) * gap
    t = t[rng.random(len(t)) < 0.85]
    at, way, face = (np.stack([np.interp(t, s, k[:, i]) for i in range(3)], 1) for k in (edge_, down, out))
    way, face = unit(unit(way) + rng.normal(0, 0.22, way.shape) + [0, 0, -0.5]), unit(face)
    size = np.exp(rng.uniform(*np.log(long), len(t)))
    curl = rng.normal(0, 0.30, (len(t), 3)) * size[:, None]
    side = unit(np.cross(way, face))
    vs = []
    for k, w in ((-0.25, 1.0), (0.35, 0.9), (0.75, 0.75), (1.0, 0.25)):
        c = at + way * (size * k)[:, None] + curl * (max(k, 0) ** 2)
        vs.append(np.stack([c + (side * math.cos(a) + face * math.sin(a)) * wide * w for a in (0.5, 2.6, 4.7)], 1))
    v = np.stack(vs, 1).reshape(-1, 3)
    one = grid_faces(4, 3, closed=True)
    f = np.concatenate([one + 12 * i for i in range(len(t))])
    return v, f if (normals(v, f)[:3] * (v[:3] - v[:3].mean(0))).sum() > 0 else f[:, ::-1]


def button(at, out, r, high, around=8, rim=False):
    """A domed button that looks a given way. rim: with a raised edge round the dome."""
    out = unit(np.asarray(out, float))
    a = unit(np.cross(out, (0.0, 0.0, 1.0)))
    b = np.cross(a, out)
    t = np.linspace(0, 2 * math.pi, around, endpoint=False)
    ring = np.cos(t)[:, None] * a + np.sin(t)[:, None] * b
    rows = [
        at + ring * r * k + out * high * h
        for k, h in (((1.0, -0.3), (1.0, 0.30), (0.93, 0.46), (0.80, 0.40), (0.74, 0.44), (0.52, 0.86)) if rim else ((1.0, -0.3), (0.98, 0.45), (0.72, 0.62), (0.5, 0.95)))
    ]
    v = np.concatenate([*rows, [at + out * high * 1.1]])
    i = np.arange(around)
    m = len(rows)
    f = np.vstack([grid_faces(m, around, closed=True), np.c_[(m - 1) * around + i, (m - 1) * around + (i + 1) % around, 0 * i + m * around, 0 * i + m * around]])
    return v, facing(v, f, at)

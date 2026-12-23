"""Clothes that fit a Person: everything is measured from the body, so it works for any build."""

import math

import numpy as np

from .shapes import capsule, facing, grid_faces, normals, smax, smin, smooth, surface, vec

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


def boot(ankle, toe, heel, top, shaft, wide, step=0.0045):
    """A leather boot with a sole. shaft(z) gives (centre x, centre y, half width) up to the height top."""
    ax, ay = ankle[0], ankle[1]

    def field(p):
        x, y, z = p.T
        cx, cy, w = shaft(z)
        d = (np.hypot((x - cx) / w, (y - cy) / (w * 1.12)) - 1) * w * 0.85
        d = np.maximum(d, np.maximum(z - top, wide * 1.1 - z))
        ball = vec(toe[0] * 0.55 + ax * 0.45, toe[1] * 0.62 + ay * 0.38, 0)
        a = capsule(p, (heel[0], heel[1], wide * 1.10), (ball[0], ball[1], wide * 1.05), wide * 0.92, wide)
        b = capsule(p, (ball[0], ball[1], wide * 1.0), (toe[0], toe[1], wide * 0.86), wide, wide * 0.92)
        up = capsule(p, (ax, ay, ankle[2]), (ball[0], ball[1], wide * 1.30), wide * 0.86, wide * 0.70)
        foot = smin(smin(a, b, 0.02), up, 0.035)
        d = smax(smin(d, foot, 0.025), 0.012 - z, 0.004)
        flat = np.c_[x, y, 0 * z]
        s = np.minimum(capsule(flat, (heel[0], heel[1], 0), (ball[0], ball[1], 0), wide * 0.98, wide * 1.06), capsule(flat, (ball[0], ball[1], 0), (toe[0], toe[1], 0), wide * 1.06, wide * 0.98))
        s = smax(s, np.abs(z - 0.012) - 0.012, 0.004)
        arch = np.maximum(np.abs(y - (heel[1] + (ball[1] - heel[1]) * 0.55)) - wide * 0.42, z - 0.008)
        return np.minimum(d, np.maximum(s, -arch))

    lo = np.minimum(np.minimum(toe, heel), ankle)[:2] - wide * 1.5
    hi = np.maximum(np.maximum(toe, heel), ankle)[:2] + wide * 1.7
    v, f = surface(field, (*lo, -0.004), (*hi, top + 0.006), step)
    v = smooth(v, f, 2)
    v[:, 2] = np.maximum(v[:, 2], 0)
    return v, f


def cloak(body, ring, hem, ease, rows=26, cols=61, sway=None, reach=0.55):
    """A cloak that lies on the shoulders and hangs from their widest line.

    body: points it must clear. ring(a) and hem(a) give the height of the neckline and the lower edge
    at an angle (0 in front, 180 behind, negative on the character's right). ring also gives the
    radius at the neck: ring(a) -> (height, radius). sway(a, drop) adds folds to the radius.
    Returns the outer sheet as (rows * cols) points.
    """
    top = float(body[:, 2].max())
    zs = np.linspace(top, 0.0, 150)
    th = np.linspace(0, 2 * math.pi, 72, endpoint=False)
    table = np.zeros((len(zs), 72))
    mid = vec(0, float(np.median(body[:, 1])), 0)
    for i, z in enumerate(zs):
        near = np.abs(body[:, 2] - z) < 0.012
        if near.sum() > 7:
            r, _ = section(body, mid + vec(0, 0, z), (0, 0, 1), around=72)
            table[i] = r
    table = np.maximum.accumulate(table, 0)  # cloth never goes back in under the shoulders
    grid = []
    for a in np.linspace(-180, 180, cols):  # the seam is at the clasp: -180 and 180 are in front
        b = a + 180 if a < 0 else a - 180  # degrees from the front, negative on the right
        zt, rt = ring(b)
        zb = min(hem(b), zt - 0.004)
        z = np.linspace(zt, zb, 90)
        col = np.interp(math.radians(b) % (2 * math.pi), np.r_[th, 2 * math.pi], np.arange(73)).astype(int) % 72
        r = np.interp(-z, -zs, table[:, col]) + ease * np.clip((zt - z) / 0.05, 0.5, 1)
        r = np.maximum(np.minimum(r, rt + 3.4 * (zt - z)), rt)  # it slopes down from the neck, never a flat shelf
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

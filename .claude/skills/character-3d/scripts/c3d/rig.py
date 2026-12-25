"""One skeleton for everyone. Bone names follow Godot's humanoid profile."""

import numpy as np

from .shapes import normals

PEOPLE = {  # our bone -> the MakeHuman joint where it starts
    "Hips": "spine05",
    "Spine": "spine04",
    "Chest": "spine02",
    "UpperChest": "spine01",
    "Neck": "neck01",
    "Head": "head",
    "Jaw": "jaw",
    "Shoulder": "clavicle",
    "UpperArm": "upperarm01",
    "LowerArm": "lowerarm01",
    "Hand": "wrist",
    "UpperLeg": "upperleg01",
    "LowerLeg": "lowerleg01",
    "Foot": "foot",
    "Toes": "toe2-1",
}
FINGERS = ("Thumb", "Index", "Middle", "Ring", "Little")
PHALANX = ("Proximal", "Intermediate", "Distal")


def joints_of(person):
    """Where our bones start in a Person."""
    out = {}
    for n, m in PEOPLE.items():
        if m in person.joint:
            out[n] = person.joint[m]
        else:
            for side in ("Left", "Right"):
                out[side + n] = person.joint[f"{m}.{side[0]}"]
    for i, a in enumerate(FINGERS):
        for k, b in enumerate(PHALANX):
            for side in ("Left", "Right"):
                out[side + a + b] = person.joint[f"finger{i + 1}-{k + 1}.{side[0]}"]
    return {k: np.array(v) for k, v in out.items()}


# --- the skeleton ---------------------------------------------------------------------------
SPINE = ["Root", "Hips", "Spine", "Chest", "UpperChest", "Neck", "Head"]
LIMBS = ["Shoulder", "UpperArm", "LowerArm", "Hand", "UpperLeg", "LowerLeg", "Foot", "Toes"]
PARENT = {"Hips": "Root", "Spine": "Hips", "Chest": "Spine", "UpperChest": "Chest", "Neck": "UpperChest", "Head": "Neck", "Jaw": "Head"}
for _s in ("Left", "Right"):
    PARENT.update({_s + "Shoulder": "UpperChest", _s + "UpperArm": _s + "Shoulder", _s + "LowerArm": _s + "UpperArm", _s + "Hand": _s + "LowerArm"})
    PARENT.update({_s + "UpperLeg": "Hips", _s + "LowerLeg": _s + "UpperLeg", _s + "Foot": _s + "LowerLeg", _s + "Toes": _s + "Foot"})
    PARENT[_s + "Grip"] = _s + "Hand"
    for _f in FINGERS:
        PARENT[f"{_s}{_f}Proximal"] = _s + "Hand"
        PARENT[f"{_s}{_f}Intermediate"] = f"{_s}{_f}Proximal"


def unit(a):
    a = np.asarray(a, float)
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


def swinging(bones, points, parent, hang, quick, tail=False, cloth=None, stray=(26, 48), room=0.0, damp=1.2):
    """A loose chain. hang: 1 hangs like cloth, 0 keeps its angle to the body. quick: how fast it follows.
    stray: how many degrees the first and the last link may leave the way they hang.
    damp: how soon it comes to rest, 1.2 for most cloth, less for heavy cloth that swings on.
    room: keep up to this much more distance from a limb than its thickness, as far as the cloth had it at rest."""
    points = np.array(points, float)
    lens = np.linalg.norm(np.diff(points, axis=0), axis=1)
    return dict(
        bones=bones,
        points=points,
        parent=parent,
        hang=hang,
        quick=quick,
        lens=lens,
        tail=tail,
        cloth=cloth,
        room=room,
        drag=np.exp(-damp * np.sqrt(quick)),
        grip=np.linspace(1.6, 0.8, len(lens)),
        stray=np.linspace(*stray, len(lens)),
    )


def mirrored(half):
    """Joints given for the right side only -> both sides."""
    out = {}
    for n, p in half.items():
        p = np.array(p, float)
        out[n] = p
        if n.startswith("Right"):
            out["Left" + n[5:]] = p * np.array([-1.0, 1, 1])
    return out


def spread(w, f, rounds):
    """Mix values with those of the points next to them along a surface."""
    k = f.shape[1]
    e = np.concatenate([f[:, [i, (i + 1) % k]] for i in range(k)])
    e = np.concatenate([e, e[:, ::-1], np.repeat(np.arange(len(w)), 2).reshape(-1, 2)])
    many = np.bincount(e[:, 0], minlength=len(w))
    for _ in range(rounds):
        w = np.stack([np.bincount(e[:, 0], q[e[:, 1]], len(w)) / many for q in w.T], 1)
    return w


class Follow:
    """Cloth that moves with chosen points of the body: Follow(points of the cloth, their body points).

    Loose sleeves on a broad body lie close to the trunk. By nearness alone they would stick to it and
    tear when the arm lifts, so skin_cloth passes on which body point each point came from.
    arms: how much of an arm's pull reaches it, 1 for a sleeve, less for a collar that has to stay at the neck.
    out: the way the cloth faces at these points. Where a sleeve touches the trunk, the two face each
    other, and that keeps them apart.
    sewn: (bone, 0 to 1 for each of the points): where it is sewn to something that hangs on one bone, such as the
    skirts of a coat, it goes with that bone, or the seam opens when he bends.
    """

    def __init__(self, points, body, out=None, arms=1.0, sewn=None):
        self.points, self.body, self.out, self.arms, self.sewn = np.asarray(points, float), np.asarray(body), out, arms, sewn

    def firm(self, arms):
        return Follow(self.points, self.body, self.out, arms, self.sewn)


class Given:
    """Bone weights that a part brings along: for these points, facing these ways, {bone: weight}. The light version of the
    part reads them off where it lies on them."""

    def __init__(self, points, out, shares):
        self.points, self.out, self.shares = points, out, shares

    def weights(self, v, n):
        from scipy.spatial import cKDTree

        d, i = cKDTree(np.c_[self.points, self.out * 0.01]).query(np.c_[v, n * 0.01], k=4, workers=-1)
        k = 1 / (d + 1e-5)
        k /= k.sum(1, keepdims=True)
        return {b: (x[i] * k).sum(1) for b, x in self.shares.items()}


class Sewn:
    """What is sewn or pinned to cloth: a braid along an edge, a button, a collar or a lapel. It goes with the cloth along
    its seam and stays in one piece across it, so it keeps its width and its shape in every pose.

    to: names of the parts it is sewn to. line: where it runs, as points; one point for a button.
    at: where on the cloth each of these points is held, if not there.
    over: for a broad piece such as a collar the whole sheet, as rows of points that each run along the line, so that every
    place goes with its own point of the line and not with the nearest, which may be another in a bend.
    soft: over how many metres along the line neighbours share their way. A collar is stiffer than the shoulders under it."""

    def __init__(self, to, line, at=None, over=None, soft=None):
        self.over, self.soft = over, soft
        self.to, self.line = to, np.atleast_2d(np.asarray(line, float))
        self.at = self.line if at is None else np.atleast_2d(np.asarray(at, float))

    def weights(self, v, cloth, held):
        """cloth, held: the points of that cloth and their bone weights."""
        from scipy.ndimage import gaussian_filter1d
        from scipy.spatial import cKDTree

        d, i = cKDTree(cloth).query(self.at, k=6)
        k = 1 / (d + 0.002)
        w = (held[i] * (k / k.sum(1, keepdims=True))[..., None]).sum(1)
        if len(w) == 1:
            return np.repeat(w, len(v), 0)
        wide = 1.0 if self.soft is None else self.soft * (len(w) - 1) / np.linalg.norm(np.diff(self.line, axis=0), axis=1).sum()
        w = gaussian_filter1d(w, wide, axis=0, mode="nearest")
        if self.over is not None:
            # A point follows four bones at most. Let the fifth fade out along the line: cut off, it leaves a step in the piece.
            fifth = np.sort(w, 1)[:, -5][:, None]
            w = np.maximum(w - fifth**2 / np.maximum(w, 1e-9), 0)
            w /= w.sum(1, keepdims=True)
            many = self.over.shape[1]
            d, i = cKDTree(self.over.reshape(-1, 3)).query(v, k=4)
            k = 1 / (d + 1e-5)
            c = np.clip((i % many * k).sum(1) / k.sum(1), 0, many - 1.001)
            j = c.astype(int)
            return w[j] * (1 - (c - j)[:, None]) + w[j + 1] * (c - j)[:, None]
        a, e = self.line[:-1], np.diff(self.line, axis=0)
        t = np.clip(np.einsum("ijk,jk->ij", v[:, None] - a, e) / np.maximum((e * e).sum(1), 1e-12), 0, 1)
        j = np.linalg.norm(v[:, None] - a - t[..., None] * e, axis=2).argmin(1)
        t = t[np.arange(len(v)), j][:, None]
        return w[j] * (1 - t) + w[j + 1] * t


class Loose:
    """Hair or cloth that is fixed to one bone and swings with the nearest of a few tails where it hangs free:
    below the height `high`, and fully so once it is `soft` lower."""

    def __init__(self, parent, tails, high, soft):
        self.parent, self.tails, self.high, self.soft = parent, tails, high, soft

    def free(self, q):
        return np.clip((self.high - q[:, 2]) / self.soft, 0, 1) ** 1.3


def at_angle(x, a):
    """A setting that may differ between front and back: one number, or (front, back)."""
    front, back = x if isinstance(x, tuple) else (x, x)
    return front + (back - front) * (1 - np.cos(np.radians(a))) / 2


class Curtain:
    """Hanging cloth as a ring of bone chains: coats, skirts, cloaks.

    angles: where the chains hang (0 front, 90 the character's left, 180 back). at(angle, t) gives a
    point from top (t=0) to hem (t=1). Points between two chains share them; the top edge belongs
    to `parent`. body: also follow the body under the cloth near the top (cloaks on shoulders),
    until this far down (0..1). above: bones for the cloth above the top edge (a coat's chest).
    gap: no sharing across the front opening. stray: how far it may swing; short skirts need more, because a
    raised thigh lifts them. room: extra distance to the limbs, for the cloth between two chains.
    arms: how much the cloth above follows the arms.
    held: how far down (0..1) the cloth goes with `parent` alone. Where other cloth lies over its edge, as the upper
    part of a coat does over the skirts, hold it a little beyond that, or the hidden strip swings out into sight.
    body, room and arms are numbers, or (front, back).
    """

    def __init__(self, name, parent, angles, at, links=3, blend=0.12, body=0.0, hang=0.85, quick=34, gap=False, above=None, stray=(26, 48), room=0.0, arms=1.0, damp=1.2, held=0.0):
        self.above, self.arms, self.held = above, arms, held
        self.name, self.parent, self.angles, self.links = name, parent, list(angles), links
        self.blend, self.body, self.gap = blend, body, gap
        self.chains = [
            swinging([f"{name}{i + 1}_{k + 1}" for k in range(links)], [at(a, k / links) for k in range(links + 1)], parent, hang, quick, cloth=name, stray=stray, room=at_angle(room, a), damp=damp)
            for i, a in enumerate(self.angles)
        ]

    def centre_of(self):
        return self.centre if hasattr(self, "centre") else np.mean([q["points"][0] for q in self.chains], 0)

    def angle(self, v):
        centre = self.centre_of()
        return np.degrees(np.arctan2(v[:, 0] - centre[0], -(v[:, 1] - centre[1]))) % 360

    def weights(self, v):
        a = self.angle(v)
        n = len(self.angles)
        ang = np.array(self.angles, float) % 360
        out = {}
        top = np.array([c["points"][0, 2] for c in self.chains])
        low = np.array([c["points"][-1, 2] for c in self.chains])
        order = np.argsort(ang)
        s = ang[order]
        i = np.searchsorted(s, a, side="right") - 1
        lo, hi = order[i % n], order[(i + 1) % n]
        span = (ang[hi] - ang[lo]) % 360
        f = np.where(span > 0, ((a - ang[lo]) % 360) / np.maximum(span, 1e-6), 0)
        if self.gap:  # the front opening: each side keeps to its own chain
            across = (i == n - 1) | (i == -1)
            f = np.where(across, (f > 0.5).astype(float), f)
        f = f * f * (3 - 2 * f)
        z0, z1 = top[lo] * (1 - f) + top[hi] * f, low[lo] * (1 - f) + low[hi] * f
        t = np.clip((z0 - v[:, 2]) / np.maximum(z0 - z1, 1e-6), 0, 1)
        hold = np.clip(1 - (t - self.held) / self.blend, 0, 1)
        out[self.parent] = hold
        k = np.clip(t * self.links - 0.5, 0, self.links - 1)
        k0 = np.floor(k).astype(int)
        k1 = np.minimum(k0 + 1, self.links - 1)
        g = k - k0
        for c in range(n):
            share = np.where(lo == c, 1 - f, 0) + np.where(hi == c, f, 0)
            for b in range(self.links):
                out[self.chains[c]["bones"][b]] = (1 - hold) * share * (np.where(k0 == b, 1 - g, 0) + np.where(k1 == b, g, 0))
        return out, t


class Rig:
    """joints: where each bone starts. curtains and tails swing by themselves. extra: {bone: (parent, point)}."""

    even = 4  # rounds of sharing a bend among neighbouring points; finely divided parts need more, see bind

    def __init__(self, joints, curtains=(), tails=(), extra=None, person=None, stance=None):
        self.joint = {k: np.array(v, float) for k, v in joints.items() if not k.endswith("Distal")}
        self.joint["Root"] = np.zeros(3)
        self.tip = {}
        self.person, self.curtains = person, {c.name: c for c in curtains}
        self.stance = stance or {}
        for s in ("Left", "Right"):
            self._grip(s, joints)
        self.parent = {b: p for b, p in PARENT.items() if b in self.joint}
        for b, (p, at) in (extra or {}).items():
            self.joint[b], self.parent[b] = np.array(at, float), p
        self.chains = [c for q in curtains for c in q.chains]
        for name, parent, pts, hang, quick, *more in tails:  # more: other settings of `swinging`
            self.chains.append(swinging([f"{name}{i + 1}" for i in range(len(pts) - 1)], pts, parent, hang, quick, tail=True, **(more[0] if more else {})))
        for c in self.chains:
            for i, b in enumerate(c["bones"]):
                self.joint[b] = c["points"][i]
                self.parent[b] = c["parent"] if i == 0 else c["bones"][i - 1]
            self.tip[c["bones"][-1]] = c["points"][-1]
        self.order = ["Root"]
        left = [b for b in self.joint if b != "Root"]
        while left:
            now = [b for b in left if self.parent[b] in self.order]
            if not now:
                raise ValueError(f"bones without a parent: {left}")
            self.order += now
            left = [b for b in left if b not in now]

    def _grip(self, s, joints):
        """The socket in the palm: origin in the closed hand, Y along the weapon, out on the thumb side."""
        hand = self.joint[s + "Hand"]
        base = [self.joint[s + f + "Proximal"] for f in FINGERS[1:] if s + f + "Proximal" in self.joint]
        mid = np.mean(base, 0)
        along = unit(mid - hand)
        shaft = base[0] - base[-1] if len(base) > 1 else np.array([0, -1.0, 0])
        shaft = unit(shaft - along * (shaft @ along))
        palm = unit(np.cross(shaft, along)) * (-1 if s == "Left" else 1)
        size = np.linalg.norm(mid - hand)
        self.joint[s + "Grip"] = mid - along * size * 0.10 + palm * size * 0.30
        self.shaft = getattr(self, "shaft", {})
        self.palm = getattr(self, "palm", {})
        self.shaft[s], self.palm[s] = shaft, palm

    def direction(self, b):
        """Which way a bone points at rest."""
        if b in self.tip:
            return unit(self.tip[b] - self.joint[b])
        if b.endswith("Grip"):
            return self.shaft[b[:-4]]
        if b == "Root":
            return np.array([0, 0, 1.0])
        if b == "Hips":
            return unit(self.joint["Spine"] - self.joint["Hips"])
        kids = [c for c in self.parent if self.parent[c] == b and not c.endswith("Grip") and c != "Jaw"]
        main = {"UpperChest": "Neck", "LeftHand": "LeftMiddleProximal", "RightHand": "RightMiddleProximal"}.get(b)
        if main in self.joint:
            kids = [main]
        kids = [c for c in kids if "Ear" not in c and not c.startswith(tuple(self.curtains))]
        if len(kids) and b != "Head":
            return unit(self.joint[kids[0]] - self.joint[b])
        if b == "Head":
            return np.array([0, 0, 1.0])
        if b.endswith(("Foot", "Toes")) or b == "Jaw":
            return np.array([0, -1.0, 0])
        return self.direction(self.parent[b])

    def rest(self, b):
        """Bone axes at rest: Y along the bone, X as near to the character's left as it goes.
        Every character uses the same rule, so one character's moves also fit another's skeleton."""
        if b.endswith("Grip"):  # Y along the weapon, Z the way the knuckles point, where the edge goes
            s = b[:-4]
            y = self.shaft[s]
            z = unit(np.cross(np.cross(y, self.joint[b] - self.joint[s + "Hand"]), y))
            return np.stack([np.cross(y, z), y, z], 1)
        y = self.direction(b)
        x = np.array([1.0, 0, 0]) if abs(y[0]) < 0.9 else np.array([0, 0, 1.0])
        x = unit(x - y * (x @ y))
        return np.stack([x, y, np.cross(x, y)], 1)

    # --- skin weights ---------------------------------------------------------------------
    def weights(self, parts):
        """Bone weights for all points, part after part: (points x bones)."""
        rows = {}
        for i, p in enumerate(parts):
            if not isinstance(p.bones, Sewn):
                rows[i] = np.zeros((len(p.v), len(self.order)))
                for b, x in self._part(p).items():
                    rows[i][:, self.order.index(b)] += x
        firm = list(rows)
        for i, p in enumerate(parts):
            if i not in rows:
                on = [k for k in firm if parts[k].name in p.bones.to]
                rows[i] = p.bones.weights(p.v, np.concatenate([parts[k].v for k in on]), np.concatenate([rows[k] for k in on]))
        w = np.concatenate([rows[i] for i in range(len(parts))])
        low = np.sort(w, 1)[:, -4][:, None]  # at most four bones per point
        w = np.where(w >= low, w, 0)
        w[w < 0.01] = 0
        return w / w.sum(1, keepdims=True)

    def _part(self, p):
        spec, v = p.bones, p.v
        if spec is None:
            raise ValueError(f"part {p.name} has no bones")
        if isinstance(spec, str) and spec in self.curtains:
            c = self.curtains[spec]
            out, t = c.weights(v)
            if c.above:
                hold = out.pop(c.parent)
                for b, x in self._near(v, c.above).items():
                    out[b] = out.get(b, 0) + x * hold
            if c.body:
                far = at_angle(c.body, c.angle(v))
                k = np.clip((far - t) / (far * 0.8), 0, 1)
                k = k * k * (3 - 2 * k)
                out = {b: x * (1 - k) for b, x in out.items()}
                arms = at_angle(c.arms, c.angle(v))
                for b, x in self._body(v, soft=10).items():
                    if b.endswith("Arm"):  # behind the back the cloth stays with the shoulder when the arm goes forward
                        side = b.replace("UpperArm", "").replace("LowerArm", "")
                        out[side + "Shoulder"] = out.get(side + "Shoulder", 0) + x * k * (1 - arms)
                        x = x * arms
                    out[b] = out.get(b, 0) + x * k
            return out
        even = lambda out: dict(zip(out, spread(np.stack(list(out.values()), 1), p.f, self.even).T))  # share a stretch among the neighbours
        if isinstance(spec, Given):
            return spec.weights(v, normals(v, p.f))
        if isinstance(spec, str) and spec == "body":
            return even(self._body(v)) if self.even > 4 else self._body(v)
        if isinstance(spec, Follow):
            out = self._body(v, 8, spec, None if spec.out is None else normals(p.v, p.f))
            for s in ("Left", "Right"):
                gone = out.get(s + "UpperArm", 0) * (1 - spec.arms)
                if spec.arms < 1:
                    out[s + "UpperArm"], out[s + "Shoulder"] = out[s + "UpperArm"] - gone, out.get(s + "Shoulder", 0) + gone
            if spec.out is not None or self.even > 4:
                out = even(out)
            if spec.sewn is not None:
                from scipy.spatial import cKDTree

                d, i = cKDTree(spec.points).query(v, k=4, workers=-1)
                k = (spec.sewn[1][i] / (d + 1e-4)).sum(1) / (1 / (d + 1e-4)).sum(1)
                out = {b: x * (1 - k) for b, x in out.items()}
                out[spec.sewn[0]] = out.get(spec.sewn[0], 0) + k
            return out
        if isinstance(spec, Loose):
            k = np.clip(spec.free(v), 0, 1)
            links = [b for c in self.chains if c["tail"] and c["bones"][0].rstrip("0123456789") in spec.tails for b in c["bones"]]
            return {spec.parent: 1 - k, **{b: x * k for b, x in self._near(v, links).items()}}
        if isinstance(spec, str):
            tail = [c for c in self.chains if c["tail"] and c["bones"][0].rstrip("0123456789") == spec]
            spec = tail[0]["bones"] if tail else [spec]
        spec = [b for b in spec]
        if len(spec) == 1:
            return {spec[0]: np.ones(len(v))}
        return self._near(v, spec)

    def end(self, b):
        if b in self.tip:
            return self.tip[b]
        kids = [c for c in self.parent if self.parent[c] == b and not c.endswith("Grip")]
        main = {"Hips": "Spine", "UpperChest": "Neck", "LeftHand": "LeftMiddleProximal", "RightHand": "RightMiddleProximal"}.get(b)
        if main in self.joint:
            return self.joint[main]
        if len(kids) == 1:
            return self.joint[kids[0]]
        size = 0.6 * np.linalg.norm(self.joint[b] - self.joint[self.parent[b]]) if b in self.parent else 0.1
        return self.joint[b] + self.direction(b) * size

    def _near(self, v, bones):
        """Share a point between bones by how near it is to each."""
        d = []
        for b in bones:
            a, e = self.joint[b], self.end(b) - self.joint[b]
            t = np.clip(((v - a) @ e) / max(e @ e, 1e-9), 0, 1)
            d.append(np.linalg.norm(v - a - t[:, None] * e, axis=1))
        d = np.array(d)
        near = d.min(0)
        k = np.exp(-((d - near) ** 2) / (2 * (0.10 * near + 0.010) ** 2) - (d - near) / 0.05)
        k /= k.sum(0)
        return dict(zip(bones, k))

    def _body(self, v, soft=3, follow=None, out=None):
        from scipy.spatial import cKDTree

        p = self.person
        n = 13380
        if follow is None:
            if not hasattr(self, "_tree"):
                self._tree = cKDTree(p.v[:n])
            d, i = self._tree.query(v, k=max(soft, 3), workers=-1)
        else:
            a, b = (follow.points, v) if out is None else (np.c_[follow.points, follow.out * 0.03], np.c_[v, out * 0.03])
            d, i = cKDTree(a).query(b, k=soft, workers=-1)
            i = follow.body[i]
        x = 1 / (d + 0.004)
        x /= x.sum(1, keepdims=True)
        w = (p.weights[:n][i] * x[..., None]).sum(1)
        out = {}
        for k, b in enumerate(p.bones):
            if b.endswith("Distal"):
                b = b.replace("Distal", "Intermediate")
            if b == "Jaw" and "Jaw" not in self.joint:
                b = "Head"
            out[b] = out.get(b, 0) + w[:, k]
        return out


# --- into Blender ----------------------------------------------------------------------------
def bind(o, fig, scale):
    """Give the finished model its skeleton, skin weights and face shapes."""
    import bpy
    from mathutils import Matrix

    rig = fig.rig
    rig.even = round(4 * max(fig.fine, 1)) if fig.fine >= 2 else 4
    arm = bpy.data.objects.new("Skeleton", bpy.data.armatures.new("Skeleton"))
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for b in rig.order:
        e = arm.data.edit_bones.new(b)
        e.head, e.tail = (0, 0, 0), (0, max(np.linalg.norm(rig.end(b) - rig.joint[b]) * scale, 0.02), 0)
        m = np.eye(4)
        m[:3, :3], m[:3, 3] = rig.rest(b), rig.joint[b] * scale
        e.matrix = Matrix(m.tolist())
        if b != "Root":
            e.parent = arm.data.edit_bones[rig.parent[b]]
    bpy.ops.object.mode_set(mode="OBJECT")
    w = rig.weights(fig.parts)
    for i, b in enumerate(rig.order):
        g = o.vertex_groups.new(name=b)
        on = np.flatnonzero(w[:, i])
        for value in np.unique(np.round(w[on, i], 3)):
            g.add(on[np.round(w[on, i], 3) == value].tolist(), float(value), "REPLACE")
    o.parent = arm
    o.modifiers.new("Skeleton", "ARMATURE").object = arm
    names = sorted({m for p in fig.parts for m in p.morphs})
    if names:
        base = np.concatenate([p.v for p in fig.parts]) * scale
        o.shape_key_add(name="Basis")
        for n in names:
            move = np.concatenate([p.morphs.get(n, np.zeros_like(p.v)) for p in fig.parts]) * scale
            o.shape_key_add(name=n).data.foreach_set("co", (base + move).ravel())
    return arm, w

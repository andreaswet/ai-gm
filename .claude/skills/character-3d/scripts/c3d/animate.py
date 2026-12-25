"""Plays every move on one character, measures it, and stores it in the character's .glb file."""

import multiprocessing
import os

import numpy as np

from . import glb
from .cloth import Touch, swing
from .hold import fists
from .lying import lie, outline
from .motion import Body

THIGHS = [("LeftUpperLeg", "LeftLowerLeg"), ("RightUpperLeg", "RightLowerLeg")]


def bake(rig, clip, skin, fps=30, touch=None, layers=(), shape=None):
    """All bone rotations for a clip: [(rotations relative to rest, hips position)], plus checks.

    skin: (which points, their places, their weights) used to keep the body on top of the ground. touch, layers: what loose cloth lies on, see cloth.py.
    shape: what the body lies on when it has fallen, see lying.py.
    """
    body = Body(rig)
    frames = []
    some, pts, w = skin
    keep = [rig.order.index(b) for b in body.order]
    for k in body.within_reach(clip.poses(fps, body.apart / body.leg), clip.loop):
        g, p = body.pose(k)
        if shape and np.max(k.get("drop", 0)) > 0:
            lie(body, shape[0], g, p, k["drop"], 0.72 * body.leg, body.edge["Right"])
        z = np.zeros(len(pts))
        for b, i in zip(body.order, keep):
            on = w[:, i] > 0
            if on.any():
                z[on] += w[on, i] * ((pts[on] - rig.joint[b]) @ g[b].T + p[b])[:, 2]
        if shape and "drop" in k:  # what gives way under the weight goes into the ground
            z += shape[1][some] * np.asarray(k["drop"])[shape[2][some]]
        low = z.min()
        if low < -0.004 and k.get("floor", 1) > 0.5:
            p = {b: q + np.array([0, 0, -low - 0.004]) for b, q in p.items()}
            p["Root"] = np.zeros(3)
        frames.append((g, p))
    come = clip.travel(fps) * body.leg
    loose = swing(rig, frames, fps, clip.loop, touch, np.gradient(come) * fps, layers)
    return [({**g, **more}, p["Hips"]) for (g, p), more in zip(frames, loose)], frames


def layers(rig, fig):
    """Skirts and coats under a cloak, as wide thighs that only the cloak has to stay off."""
    out, cloth = [], list(rig.curtains)
    for k, name in enumerate(cloth[1:], 1):
        v = np.concatenate([p.v for p in fig.parts if isinstance(p.bones, str) and p.bones in cloth[:k]])
        for a, b in THIGHS:
            p0, e = rig.joint[a], rig.joint[b] - rig.joint[a]
            q = v[(v[:, 0] * p0[0] > 0) & (v[:, 2] < p0[2] + 0.03)]
            if len(q) > 10:
                t = np.clip((q - p0) @ e / (e @ e), 0, 1)
                out.append((a, b, float(np.percentile(np.linalg.norm(q - p0 - t[:, None] * e, axis=1), 95)) + 0.030, name))
    return out


def deform(rig, frame, v, weights, normals=None):
    """Where the skin is in one frame, and which way it faces if normals are given."""
    g, p = frame
    out, face = np.zeros_like(v), np.zeros_like(v)
    for i, b in enumerate(rig.order):
        w = weights[:, i]
        on = w > 0
        if on.any():
            out[on] += w[on, None] * ((v[on] - rig.joint[b]) @ g[b].T + p[b])
            if normals is not None:
                face[on] += w[on, None] * (normals[on] @ g[b].T)
    return out if normals is None else (out, face)


def positions(rig, frame, root):
    """Joint positions for all bones, loose chains included."""
    g = frame
    p = {"Root": np.zeros(3), "Hips": root}
    for b in rig.order[1:]:
        q = rig.parent[b]
        if b != "Hips":
            p[b] = p[q] + g[q] @ (rig.joint[b] - rig.joint[q])
    return g, p


def curve(points, n, fps):
    from .motion import smooth_curve

    names = sorted({k for v in points.values() for k in v})
    t = sorted(points)
    return {k: np.array([float(smooth_curve(t, [[points[a].get(k, 0)] for a in t], i / fps)[0]) for i in range(n)]) for k in names}


class Poke:
    """Measures what sticks out through skirts, coats and cloaks while a character moves."""

    def __init__(self, rig, fig, weights):
        k = np.r_[0, np.cumsum([len(p.v) for p in fig.parts])]
        cloth = list(rig.curtains)
        self.rig, self.outer = rig, []
        v = np.concatenate([p.v for p in fig.parts])
        layer = np.concatenate([np.full(len(p.v), cloth.index(p.bones) + 1 if isinstance(p.bones, str) and p.bones in cloth else 0) for p in fig.parts])
        self.inner = np.flatnonzero(layer < max(len(cloth), 1))[::3]  # the body, and cloth that is worn under other cloth
        self.layer = layer[self.inner]
        for i, p in enumerate(fig.parts):
            if isinstance(p.bones, str) and p.bones in cloth and p.normals is not None:
                c = np.array(rig.curtains[p.bones].centre_of())
                out = ((p.v - c) * p.normals)[:, :2].sum(1) > 0
                self.outer.append((k[i] + np.flatnonzero(out), p.normals[out], cloth.index(p.bones) + 1))
        self.v, self.w = v, weights
        self.start = self.count(({b: np.eye(3) for b in rig.order}, dict(rig.joint)), None)

    def count(self, frame, known):
        from scipy.spatial import cKDTree

        bad = np.zeros(len(self.inner), bool)
        p = deform(self.rig, frame, self.v[self.inner], self.w[self.inner])
        for ids, n, layer in self.outer:
            q, m = deform(self.rig, frame, self.v[ids], self.w[ids], n)
            d, i = cKDTree(q).query(p, distance_upper_bound=0.035)
            near = np.isfinite(d) & (self.layer < layer)
            bad[near] |= ((p[near] - q[i[near]]) * m[i[near]]).sum(1) > 0.004
        return bad if known is None else int((bad & ~known).sum())


def side_by_side(work, items):
    """Every item on its own processor. The workers are copies of this process, so nothing needs loading again."""
    global _work
    _work = work, items
    with multiprocessing.get_context("fork").Pool(min(os.cpu_count() or 1, len(items))) as pool:
        return pool.map(_do, range(len(items)), chunksize=1)


def _do(i):
    return _work[0](_work[1][i])


def animate(path, fig, weights, scale, clips, fps=30):
    """Returns the measurements per move; see references/quality.md for what they should be."""
    rig = fig.rig
    v = np.concatenate([p.v for p in fig.parts])
    poke = Poke(rig, fig, weights)
    loose = {b for c in rig.chains for b in c["bones"]}
    firm = weights[:, [i for i, b in enumerate(rig.order) if b not in loose]].sum(1) > 0.99
    pick = np.flatnonzero(firm)[:: max(1, firm.sum() // 2500)]
    foot = {s: np.flatnonzero((weights[:, [rig.order.index(s + "Foot"), rig.order.index(s + "Toes")]].sum(1) > 0.9) & (v[:, 2] < 0.03)) for s in ("Left", "Right")}
    pick = np.union1d(pick, np.concatenate(list(foot.values())))
    for s in foot:  # where the heel really is
        rig.stance["heel"] = float(v[foot[s]][:, 1].max() - rig.joint[s + "Foot"][1]) * 0.85
    touch, worn = Touch(rig, fig, weights) if loose else None, layers(rig, fig)
    shape = outline(rig, v, weights)
    start = np.r_[0, np.cumsum([len(p.v) for p in fig.parts])]
    pairs = np.concatenate([p.edges + k for p, k in zip(fig.parts, start)])
    rest = np.linalg.norm(v[pairs[:, 0]] - v[pairs[:, 1]], axis=1)
    owner = np.repeat([p.name for p in fig.parts], [len(p.edges) for p in fig.parts])
    leg = (rig.joint["LeftUpperLeg"][2] - rig.joint["LeftFoot"][2]) / 0.80
    rig.fists = fists(rig, v, weights, pairs)

    def one(c):
        frames, _ = bake(rig, c, (pick, v[pick], weights[pick]), fps, touch, worn, shape)
        moved, through, tear, where = [], 0, 0.0, None
        for i, fr in enumerate(frames):
            f = positions(rig, *fr)
            if i % 4 == 0:
                through = max(through, poke.count(f, poke.start) / max(len(poke.inner), 1))
                q = deform(rig, f, v, weights)
                more = np.linalg.norm(q[pairs[:, 0]] - q[pairs[:, 1]], axis=1) - rest
                k = np.argpartition(more, -12)[-12]  # a few long edges, not one odd one
                if more[k] > tear:
                    tear, where = more[k], str(owner[k])
            moved.append({s: deform(rig, f, v[foot[s]], weights[foot[s]]) for s in foot})
        slide, sink, come = 0.0, 0.0, c.travel(fps) * leg
        for a, b, x in zip(moved, moved[1:], np.diff(come)):
            for s in foot:
                sink = min(sink, b[s][:, 2].min())
                down = (a[s][:, 2] < 0.004) & (b[s][:, 2] < 0.004)
                if down.sum() > 0.15 * len(down):
                    step = b[s][down] - a[s][down]
                    step[:, 1] -= x  # the ground passes under a walking character
                    slide = max(slide, float(np.percentile(np.linalg.norm(step[:, :2], axis=1), 50)))
        checks = dict(
            seconds=c.length,
            metres_per_second=round(c.speed * leg * scale, 3),
            turns=round(float(np.degrees(np.arctan2(*frames[-1][0]["Root"][[1, 0], 0]))), 1),
            hit=c.hit,
            loop=c.loop,
            slide_mm=round(slide * scale * 1000, 1),
            sink_mm=round(max(-sink, 0) * scale * 1000, 1),
            poke_percent=round(through * 100, 2),
            tear_mm=round(tear * scale * 1000),
            tear_in=where,
        )
        down = [i / fps for i, k in enumerate(c.poses(fps)) if 0 < np.max(k.get("drop", 0)) and np.min(k["drop"]) < 1]
        if down:  # from when to when he comes to lie
            checks["falls"] = [round(down[0], 2), round(down[-1], 2)]
        if c.go:  # how far the game moves it, frame by frame
            checks["pace"] = c.pace
            checks["travel"] = [round(float(x) * scale, 4) for x in come]
        return (c.name, frames, curve(c.face, len(frames), fps) if c.face else None), checks

    done = side_by_side(one, clips)
    store, report = [q[0] for q in done], {q[0][0]: q[1] for q in done}
    glb.add_clips(path, rig, store, scale, fps)
    return report

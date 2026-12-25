"""Where loose cloth cuts through the body, in square centimetres: python cuts.py OUT/NAME [move,move]

Reads NAME.rig.pkl, plays the moves and compares every picture with the figure at rest, where a coat may well be sewn through
a lining. What a build reports under "poke" finds only what sticks out a little; this finds every triangle that is cut.
Below about 5 cm2 nobody sees it. Cloth that lies under a fallen body counts too, but isn't seen either."""

import json
import multiprocessing
import os
import pickle
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402, F401  (mathutils needs it)
from c3d import moves  # noqa: E402
from c3d.animate import bake, deform, layers, positions  # noqa: E402
from c3d.cloth import FALLS, Touch  # noqa: E402
from c3d.lying import outline  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

LEGS = [s + b for s in ("Left", "Right") for b in ("UpperLeg", "LowerLeg", "Foot", "Toes")]
ARMS = [s + b for s in ("Left", "Right") for b in ("LowerArm", "Hand")]
PAIRS = (("coat", "legs"), ("sash", "legs"), ("sash", "coat"), ("coat", "arms"))


def faces(edges):
    """Triangles and quads from edges alone."""
    near, out, quads = {}, [], {}
    for a, b in edges.tolist():
        near.setdefault(a, set()).add(b)
        near.setdefault(b, set()).add(a)
    for a in near:
        bigger = sorted(b for b in near[a] if b > a)
        for i, b in enumerate(bigger):
            for c in bigger[i + 1 :]:
                if c in near[b]:
                    out.append((a, b, c))
                    continue
                for d in (near[b] & near[c]) - {a}:
                    if d > a and d not in near[a]:
                        quads[tuple(sorted((a, b, c, d)))] = (a, b, d, c)
    return out + list(quads.values())


class Cuts:
    def __init__(self, rig, fig, weights):
        self.rig, col = rig, {b: i for i, b in enumerate(rig.order)}
        v = np.concatenate([p.v for p in fig.parts])
        start = np.r_[0, np.cumsum([len(p.v) for p in fig.parts])]
        share = lambda bones: weights[:, [col[b] for b in bones if b in col]].sum(1)
        sheets, tails = [], []
        for c in rig.chains:
            if c.get("cloth"):
                sheets += c["bones"]
            elif c["hang"] >= FALLS:
                tails += c["bones"]
        fingers = [b for b in rig.order if "Hand" in b or any(f in b for f in ("Thumb", "Index", "Middle", "Ring", "Little"))]
        kinds = {"coat": share(sheets) > 0.3, "sash": share(tails) > 0.3, "legs": share(LEGS) > 0.6, "arms": share(ARMS + fingers) > 0.8}
        triangles = [tuple(int(i) + k for i in f) for p, k in zip(fig.parts, start) for f in faces(p.edges)]
        self.sets = {}
        for name, on in kinds.items():
            mine = [f for f in triangles if all(on[i] for i in f)]
            ids = sorted({i for f in mine for i in f})
            place = {i: k for k, i in enumerate(ids)}
            if mine:
                self.sets[name] = (v[ids], weights[ids], [tuple(place[i] for i in f) for f in mine])
        self.rest = {}
        self.rest, _ = self.cut(({b: np.eye(3) for b in rig.order}, dict(rig.joint)))

    def cut(self, frame):
        at = {n: deform(self.rig, frame, v, w) for n, (v, w, _) in self.sets.items()}
        trees = {n: BVHTree.FromPolygons(at[n].tolist(), self.sets[n][2]) for n in at}
        return {(a, b): {i for i, _ in trees[a].overlap(trees[b])} - self.rest.get((a, b), set()) for a, b in PAIRS if a in at and b in at}, at

    def area(self, frame, scale):
        hit, at = self.cut(frame)
        out = {}
        for (a, b), found in hit.items():
            q = [at[a][list(self.sets[a][2][i])] for i in found]
            out[a, b] = sum(np.linalg.norm(np.cross(x[1] - x[0], x[2] - x[0])) / 2 * (len(x) - 2) for x in q) * (100 * scale) ** 2
        return out


def recipe(name):
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "characters", name)


def measure(folder, want=None, library=None):
    """{move: {pair: (most, pictures with more than 5 cm2, pictures)}}"""
    name = os.path.basename(os.path.normpath(folder))
    with open(f"{folder}/{name}.rig.pkl", "rb") as f:
        fig, weights, scale = pickle.load(f)
    with open(f"{folder}/{name}.json") as f:
        info = json.load(f)
    rig, v = fig.rig, np.concatenate([p.v for p in fig.parts])
    clips = [c for c in library or moves.of(recipe(name), info["weapon"], info["style"]) if not want or c.name in want]
    firm = np.arange(0, len(v), max(len(v) // 4000, 1))
    touch, worn, shape, cuts = Touch(rig, fig, weights), layers(rig, fig), outline(rig, v, weights), Cuts(rig, fig, weights)

    global one

    def one(i):
        frames, _ = bake(rig, clips[i], (firm, v[firm], weights[firm]), 30, touch, worn, shape)
        return [cuts.area(positions(rig, *f), scale) for f in frames[:: 1 if len(frames) < 100 else 3]]

    with multiprocessing.get_context("fork").Pool(min(os.cpu_count(), len(clips))) as p:
        done = p.map(_one, range(len(clips)), chunksize=1)
    return {c.name: {k: (max(x[k] for x in r), sum(x[k] > 5 for x in r), len(r)) for k in r[0]} for c, r in zip(clips, done)}


def _one(i):
    return one(i)


if __name__ == "__main__":
    for move, found in measure(sys.argv[1], sys.argv[2].split(",") if len(sys.argv) > 2 else None).items():
        print(move.ljust(18), "  ".join(f"{a} through {b}: {most:4.0f} cm2 in {n} of {m}" for (a, b), (most, n, m) in found.items() if n) or "clean")

"""Packs the CC0 MakeHuman base body into assets/people.npz. Only needed to refresh that file.

usage: python make_people.py <mpfb2 data folder> <people.npz>
The data comes from the PyPI package `anny` (folder anny/data/mpfb2, LICENSE.md: CC0 1.0).
"""

import glob
import gzip
import json
import os
import sys

import numpy as np

# MakeHuman bones that move together with one of ours
FOLD = {
    "Hips": ["root", "pelvis"],
    "Spine": ["spine05", "spine04"],
    "Chest": ["spine03", "spine02"],
    "UpperChest": ["spine01", "breast"],
    "Neck": ["neck"],
    "Jaw": ["jaw", "tongue", "oris06", "oris07", "special01"],
    "Head": ["head", "eye", "levator", "oculi", "orbicularis", "oris", "risorius", "special", "temporalis"],
    "Shoulder": ["clavicle", "shoulder01"],
    "UpperArm": ["upperarm"],
    "LowerArm": ["lowerarm"],
    "Hand": ["wrist", "metacarpal"],
    "UpperLeg": ["upperleg"],
    "LowerLeg": ["lowerleg"],
    "Foot": ["foot"],
    "Toes": ["toe"],
}
FINGERS = ["Thumb", "Index", "Middle", "Ring", "Little"]
JOINTS = ["Proximal", "Intermediate", "Distal"]


def ours(bone):
    side = {".L": "Left", ".R": "Right"}.get(bone[-2:], "")
    if bone.startswith("finger"):
        return f"{side}{FINGERS[int(bone[6]) - 1]}{JOINTS[int(bone[8]) - 1]}"
    for name, keys in FOLD.items():
        if any(bone.startswith(k) for k in keys):
            return name if name in ("Hips", "Spine", "Chest", "UpperChest", "Neck", "Jaw", "Head") else side + name
    raise KeyError(bone)


def target(path, count):
    out = np.zeros((count, 3), np.float32)
    for line in gzip.open(path, "rt"):
        p = line.split()
        if len(p) == 4 and p[0].isdigit():
            out[int(p[0])] = [float(q) for q in p[1:]]
    return out


def main(src, dest):
    v, f = [], []
    for line in open(f"{src}/3dobjs/base.obj"):
        if line.startswith("v "):
            v.append([float(q) for q in line.split()[1:4]])
        elif line.startswith("f "):
            f.append([int(a.split("/")[0]) - 1 for a in line.split()[1:]])
    v, f = np.array(v, np.float32), np.array(f)
    keep = np.r_[0:13380, 14598:14742]  # the body and the two eyeballs
    new = np.full(len(v), -1)
    new[keep] = np.arange(len(keep))
    face = new[f[(new[f] >= 0).all(1)]]
    turn = lambda a: np.stack([a[:, 0], -a[:, 2], a[:, 1]], 1) / 10  # metres, z up, facing -y
    paths = {}
    for folder in ("head", "chin", "cheek", "nose", "mouth", "eyes", "eyebrows", "ears", "forehead", "neck", "torso", "arms", "hands", "stomach", "hip", "legs", "buttocks"):
        for p in glob.glob(f"{src}/targets/{folder}/*.target.gz"):
            n = os.path.basename(p)[: -len(".target.gz")]
            paths.setdefault(n[2:] if n[:2] in ("l-", "r-") else n, []).append(p)
    for p in glob.glob(f"{src}/targets/expression/units/caucasian/*.target.gz"):
        paths.setdefault("face-" + os.path.basename(p)[: -len(".target.gz")], []).append(p)
    mac = f"{src}/targets/macrodetails/"
    for sex in ("male", "female"):
        for who in ("caucasian", "african", "asian"):
            for age in ("young", "old"):
                paths[f"{who}-{sex}-{age}"] = [f"{mac}{who}-{sex}-{age}.target.gz"]
        for age in ("young", "old"):
            for m in ("averagemuscle-averageweight", "maxmuscle-averageweight", "averagemuscle-maxweight", "minmuscle-minweight"):
                paths[f"{sex}-{age}-{m}"] = [f"{mac}universal-{sex}-{age}-{m}.target.gz"]
        for m in ("averagemuscle", "maxmuscle"):
            paths[f"{sex}-ideal-{m}"] = [f"{mac}proportions/{sex}-young-{m}-averageweight-idealproportions.target.gz"]
    names = []
    index, delta, start = [], [], [0]
    for n, ps in sorted(paths.items()):
        d = turn(sum(target(p, len(v)) for p in ps)[keep])
        i = np.flatnonzero(np.abs(d).max(1) > 2e-5)
        names.append(n)
        index.append(i.astype(np.uint16))
        delta.append(np.round(d[i] * 2e4).astype(np.int16))  # steps of 0.05 mm
        start.append(start[-1] + len(i))
    rig = json.load(open(f"{src}/rigs/standard/rig.default.json"))
    groups = json.load(open(f"{src}/mesh_metadata/basemesh_vertex_groups.json"))
    raw = json.load(open(f"{src}/rigs/standard/weights.default.json"))["weights"]
    bones = sorted({ours(b) for b in raw})
    w = np.zeros((len(v), len(bones)), np.float32)
    for b, pairs in raw.items():
        for i, x in pairs:
            w[i, bones.index(ours(b))] += x
    w = w[keep]
    w /= np.maximum(w.sum(1, keepdims=True), 1e-6)
    # joints sit in the middle of small helper cubes, which follow the targets too
    cubes = {}
    for b, r in rig.items():
        h = r["head"] if isinstance(r, dict) else {"strategy": ""}
        if h["strategy"] == "CUBE":
            a, z = groups[h["cube_name"]][0]
            cubes[b] = np.arange(a, z + 1)
    jn = sorted(cubes)
    joint = np.stack([turn(v)[cubes[b]].mean(0) for b in jn])
    jd = np.zeros((len(names), len(jn), 3), np.float32)
    for k, n in enumerate(names):
        d = turn(sum(target(p, len(v)) for p in paths[n]))
        jd[k] = np.stack([d[cubes[b]].mean(0) for b in jn])
    np.savez_compressed(
        dest,
        v=turn(v)[keep],
        f=face.astype(np.uint16),
        names=names,
        index=np.concatenate(index),
        delta=np.concatenate(delta),
        start=start,
        bones=bones,
        weights=np.round(w * 255).astype(np.uint8),
        joints=jn,
        joint=joint,
        joint_delta=np.round(jd * 2e4).astype(np.int16),
    )
    print(len(names), "shapes", len(jn), "joints", os.path.getsize(dest) // 1024, "KB")


if __name__ == "__main__":
    main(*sys.argv[1:3])

"""Adds moves to an exported .glb file. Faster and smaller than exporting them from Blender."""

import json
import struct

import numpy as np

TO_GLTF = np.array([[1.0, 0, 0], [0, 0, 1], [0, -1, 0]])


def read(path):
    raw = open(path, "rb").read()
    n = struct.unpack("<I", raw[12:16])[0]
    return json.loads(raw[20 : 20 + n]), bytearray(raw[28 + n :])


def write(path, doc, blob):
    blob += b"\0" * (-len(blob) % 4)
    doc["buffers"] = [{"byteLength": len(blob)}]
    head = json.dumps(doc, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(head) + len(blob)))
        f.write(struct.pack("<II", len(head), 0x4E4F534A) + head + struct.pack("<II", len(blob), 0x004E4942) + blob)


def quats(r):
    """Rotation matrices (n,3,3) -> x, y, z, w without sudden sign changes."""
    from scipy.spatial.transform import Rotation

    q = Rotation.from_matrix(r).as_quat()
    flip = np.cumprod(np.r_[1, np.where((q[1:] * q[:-1]).sum(1) < 0, -1, 1)])
    return q * flip[:, None]


def needed(y, tol):
    """Which keys a straight-line player needs to stay within tol everywhere."""
    keep, stack = {0, len(y) - 1}, [(0, len(y) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        t = np.linspace(0, 1, b - a + 1)[1:-1, None]
        miss = np.abs(y[a + 1 : b] - (y[a] * (1 - t) + y[b] * t)).max(1)
        i = int(miss.argmax())
        if miss[i] > tol:
            m = a + 1 + i
            keep.add(m)
            stack += [(a, m), (m, b)]
    return sorted(keep)


def local(rig, frames, scale):
    """Bone rotations relative to their parents, and where the hips are, as a .glb stores them."""
    rest = {b: rig.rest(b) for b in rig.order}
    turn = {}
    for b in rig.order:
        own = np.array([g[b] @ rest[b] for g, _ in frames])
        q = rig.parent.get(b)
        up = TO_GLTF.T[None] if q is None else np.array([g[q] @ rest[q] for g, _ in frames])
        turn[b] = np.einsum("nji,njk->nik", np.broadcast_to(up, own.shape), own)
    root = np.array([g["Root"] @ rest["Root"] for g, _ in frames])
    hips = np.einsum("nji,nj->ni", root, np.array([p for _, p in frames])) * scale
    return turn, hips


def add_clips(path, rig, clips, scale, fps=30, tol=0.0012):
    """clips: [(name, frames, face)] with frames from motion.bake; face: {shape: amounts per frame}."""
    doc, blob = read(path)
    node = {n.get("name"): i for i, n in enumerate(doc["nodes"])}
    meshes = [i for i, n in enumerate(doc["nodes"]) if "mesh" in n]
    shapes = doc["meshes"][0].get("extras", {}).get("targetNames", [])

    def store(a, kind):
        a = np.asarray(a, np.float32)
        blob.extend(b"\0" * (-len(blob) % 4))
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": a.nbytes})
        blob.extend(a.tobytes())
        acc = {"bufferView": len(doc["bufferViews"]) - 1, "componentType": 5126, "count": a.size if kind == "SCALAR" else len(a), "type": kind}
        if kind == "SCALAR":
            acc["min"], acc["max"] = [float(a.min())], [float(a.max())]
        doc["accessors"].append(acc)
        return len(doc["accessors"]) - 1

    for b in rig.order:  # hold.py has put the sockets where a hilt touches the palm
        if b.endswith("Grip"):
            q = rig.parent[b]
            up = rig.rest(q).T
            doc["nodes"][node[b]].update(translation=(up @ (rig.joint[b] - rig.joint[q]) * scale).tolist(), rotation=quats((up @ rig.rest(b))[None])[0].tolist())
    # a weapon that turns inside the hand needs its own track, and then in every move, or it keeps the turn of the move before
    slips = {b for b in rig.order if b.endswith("Grip") and any(np.abs(g[b] - g[rig.parent[b]]).max() > 1e-6 for _, frames, _ in clips for g, _ in frames)}
    doc.setdefault("animations", [])
    for name, frames, face in clips:
        turn, hips = local(rig, frames, scale)
        anim = {"name": name, "samplers": [], "channels": []}
        times = {}

        def track(target, prop, y, kind, tol, anim=anim, times=times):
            keys = needed(y, tol)
            k = tuple(keys)
            if k not in times:
                times[k] = store(np.array(keys) / fps, "SCALAR")
            out = y[keys] if kind != "SCALAR" else y[keys].ravel()
            anim["samplers"].append({"input": times[k], "output": store(out, kind), "interpolation": "LINEAR"})
            anim["channels"].append({"sampler": len(anim["samplers"]) - 1, "target": {"node": target, "path": prop}})

        for b in rig.order:
            if not b.endswith("Grip") or b in slips:
                track(node[b], "rotation", quats(turn[b]), "VEC4", tol)
        track(node["Hips"], "translation", hips, "VEC3", 0.0006)
        if shapes:  # also when the face rests, so that it lets go of the look an interrupted move left on it
            y = np.array([(face or {}).get(s, np.zeros(len(frames))) for s in shapes]).T
            for m in meshes:
                track(m, "weights", y, "SCALAR", 0.01)
        doc["animations"].append(anim)
    write(path, doc, blob)

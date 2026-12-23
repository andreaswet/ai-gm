"""Puts parts together into one game model: one skin, one material, three textures.

Parts are added in figure units. Heavy sculpted parts are kept as the detail version, and a light
version is made from them: even quads where the body bends (`quads`), triangles that follow the
outline where it does not (`tris`).
"""

import math
import os
import time

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from PIL import Image
from scipy import ndimage as nd
from scipy.spatial import cKDTree

from .shapes import normals, vec


def new_object(name, v, f):
    me = bpy.data.meshes.new(name)
    faces = []
    for q in np.asarray(f).tolist():
        g = list(dict.fromkeys(q))
        if len(g) > 2:
            faces.append(g)
    me.from_pydata(np.asarray(v, float).tolist(), [], faces)
    me.update()
    me.validate()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def read(o):
    me = o.data
    v = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", v)
    f = [list(p.vertices) for p in me.polygons]
    return v.reshape(-1, 3), np.array([q if len(q) == 4 else [q[0], q[1], q[2], q[2]] for q in f if len(q) < 5])


def only(o):
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o


def fuse(v, f, voxel):
    """Fuse overlapping closed shapes into one skin."""
    o = new_object("fuse", np.asarray(v) * 100, f)
    only(o)
    o.data.remesh_voxel_size = voxel * 100
    o.data.remesh_voxel_adaptivity = 0
    bpy.ops.object.voxel_remesh()
    v, f = read(o)
    bpy.data.objects.remove(o)
    return v / 100, f


def to_quads(v, f, count, sharp=False):
    """Even four-sided faces that follow the shape. The mesh must be closed."""
    o = new_object("quads", np.asarray(v) * 100, f)
    only(o)
    r = bpy.ops.object.quadriflow_remesh(mode="FACES", target_faces=int(count), use_mesh_symmetry=False, use_preserve_sharp=sharp, seed=1)
    v2, f2 = read(o)
    bpy.data.objects.remove(o)
    if r != {"FINISHED"} or len(f2) < count * 0.3:
        raise RuntimeError("quad remesh failed: is the part one closed shape?")
    return v2 / 100, f2


def to_tris(v, f, count):
    """Fewer triangles, keeping the outline and pointed tips."""
    o = new_object("tris", v, f)
    m = o.modifiers.new("d", "DECIMATE")
    n = sum(len(p.vertices) - 2 for p in o.data.polygons)
    m.ratio = min(count / n, 1)
    m.use_collapse_triangulate = True
    dg = bpy.context.evaluated_depsgraph_get()
    e = o.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(e)
    bpy.data.objects.remove(o)
    o = bpy.data.objects.new("t", me)
    out = read(o)
    bpy.data.objects.remove(o)
    return out


def soft_normals(v, f, rounds):
    n = normals(v, f)
    k = f.shape[1]
    e = np.concatenate([f[:, [j, (j + 1) % k]] for j in range(k)])
    for _ in range(rounds):
        n = unit(n + np.stack([np.bincount(e[:, 0], n[e[:, 1], c], len(v)) for c in range(3)], 1) / 4)
    return n


class Part:
    def __init__(self, name, v, f, paint, **k):
        self.name, self.v, self.f, self.paint = name, np.asarray(v, float), np.asarray(f), paint
        self.detail = k.pop("detail", None)  # (vertices, normals) of the sculpted version
        self.density = k.pop("density", 1.0)  # share of the texture, 1 = normal, or a function of the points
        self.sharp = k.pop("sharp", None)  # edges steeper than this many degrees stay hard
        self.metal = k.pop("metal", 0.0)
        self.rough = k.pop("rough", 0.85)
        self.bones = k.pop("bones", None)
        self.proxy = k.pop("proxy", None)  # smooth stand-in normals, for clean shading on faces
        self.occlude = k.pop("occlude", 1.0)
        self.morphs = k.pop("morphs", {})
        if k:
            raise TypeError(f"unknown part settings {list(k)}")

    @property
    def triangles(self):
        return sum(len(set(q)) - 2 for q in self.f.tolist())

    def shape(self, name, *pulls, mirror=True):
        """A face shape made by pulling the skin: each pull is (where, how wide, which way)."""
        d = np.zeros_like(self.v)
        for at, r, move in pulls:
            for s in (1, -1) if mirror else (1,):
                m = vec(s, 1, 1)
                d += np.exp(-(((self.v - vec(*at) * m) / r) ** 2).sum(1))[:, None] * vec(*move) * m
        self.morphs[name] = self.morphs.get(name, 0) + d


def rounded(centre, radii, strength=0.6, spare=()):
    """Stand-in normals from a simple egg, mixed with the real ones, so that light falls over a face
    in a few clean shapes. spare: (place, radius) where the real form must stay, such as the nose."""

    def proxy(p, n):
        k = np.full(len(p), float(strength))
        for at, r in spare:
            k *= 1 - np.exp(-(((p - vec(*at)) / r) ** 2).sum(1))
        return unit(n * (1 - k[:, None]) + unit((p - vec(*centre)) / vec(*radii) ** 2) * k[:, None])

    return proxy


class Figure:
    def __init__(self, pictures=None):
        self.pics, self.parts, self.rig = pictures, [], None

    def add(self, name, v, f, paint, quads=None, tris=None, mirror=False, soften=0, **k):
        """quads or tris: size of the light version. mirror: also make the other side.
        soften: rounds of smoothing on the shading only, for clean light on sculpted fur."""
        f = np.asarray(f)
        if quads or tris:
            k["detail"] = (np.asarray(v, float), soft_normals(v, f, soften))
            v, f = to_quads(v, f, quads) if quads else to_tris(v, f, tris)
        p = Part(name, v, f, paint, **k)
        self.parts.append(p)
        if mirror:
            m = vec(-1, 1, 1)
            q = Part(name + ".R", p.v * m, p.f[:, ::-1], Mirrored(paint, mirror), **dict(k))
            q.name, p.name = name + ".R", name + ".L"
            if p.v[:, 0].mean() < 0:
                q.name, p.name = p.name, q.name
            if q.detail is not None:
                q.detail = (q.detail[0] * m, q.detail[1] * m)
            q.morphs = {a: d * m for a, d in p.morphs.items()}
            if isinstance(p.bones, dict):
                q.bones = {flip(b): w for b, w in p.bones.items()}
            elif isinstance(p.bones, (list, tuple)):
                q.bones = [flip(b) for b in p.bones]
            elif isinstance(p.bones, str):
                q.bones = flip(p.bones)
            self.parts.append(q)
        return p

    @property
    def triangles(self):
        return sum(p.triangles for p in self.parts)

    def report(self):
        by = {}
        for p in self.parts:
            k = p.name.split(".")[0]
            by[k] = by.get(k, 0) + p.triangles
        return dict(sorted(by.items(), key=lambda q: -q[1]))


def flip(bone):
    for a, b in (("Left", "Right"), ("Right", "Left")):
        if bone.startswith(a):
            return b + bone[len(a) :]
    return bone


class Mirrored:
    """The same paint seen in a mirror. mode "own": read the picture on its own side instead."""

    def __init__(self, paint, mode):
        self.paint, self.mode = paint, mode

    def __call__(self, p, n, pics):
        if self.mode == "own":
            return self.paint(p, n, pics)
        m = vec(-1, 1, 1)
        c, d, light = self.paint(p * m, n * m, pics)
        return c, d, light


# --- textures --------------------------------------------------------------------------


def raster(uv, size):
    """Which triangle covers each texture point: (texel index, triangle, barycentric weights)."""
    t = uv * size - 0.5
    lo = np.floor(t.min(1)).astype(int)
    hi = np.ceil(t.max(1)).astype(int)
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    det = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    span = np.maximum((hi - lo + 1).max(1), 1)
    texel, tri, w1, w2 = [], [], [], []
    k = 4
    done = np.abs(det) < 1e-9
    while not done.all():
        ids = np.flatnonzero(~done & (span <= k))
        done[ids] = True
        for s in range(0, len(ids), max(1, 3_000_000 // (k * k))):
            i = ids[s : s + max(1, 3_000_000 // (k * k))]
            gy, gx = np.mgrid[0:k, 0:k]
            x = lo[i, 0][:, None] + gx.ravel()
            y = lo[i, 1][:, None] + gy.ravel()
            dx, dy = x - a[i, 0][:, None], y - a[i, 1][:, None]
            u = (dx * (c[i, 1] - a[i, 1])[:, None] - dy * (c[i, 0] - a[i, 0])[:, None]) / det[i][:, None]
            v = (dy * (b[i, 0] - a[i, 0])[:, None] - dx * (b[i, 1] - a[i, 1])[:, None]) / det[i][:, None]
            e = -1e-4
            m = (u >= e) & (v >= e) & (u + v <= 1 - e) & (x >= 0) & (y >= 0) & (x < size) & (y < size)
            r, q = np.nonzero(m)
            texel.append(y[r, q] * size + x[r, q])
            tri.append(i[r])
            w1.append(u[r, q])
            w2.append(v[r, q])
        k *= 2
    texel, tri = np.concatenate(texel), np.concatenate(tri)
    w1, w2 = np.concatenate(w1), np.concatenate(w2)
    texel, first = np.unique(texel, return_index=True)
    return texel, tri[first], np.stack([1 - w1 - w2, w1, w2], 1)[first]


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


def occlusion(v, f, n, reach, rays=40):
    """How open the surface is around each vertex, 0 closed to 1 open."""
    tree = BVHTree.FromPolygons(v.tolist(), [list(dict.fromkeys(q)) for q in f.tolist()])
    rng = np.random.default_rng(1)
    d = unit(rng.normal(size=(rays, 3)))
    out = np.ones(len(v))
    for i in range(len(v)):
        q = d * np.sign(d @ n[i])[:, None]
        c = q @ n[i]
        o = Vector(v[i] + n[i] * reach * 0.03)
        hit = 0.0
        for k in range(rays):
            h = tree.ray_cast(o, Vector(q[k]), reach)[3]
            if h is not None:
                hit += c[k] * (1 - h / reach)
        out[i] = 1 - hit / c.sum()
    return out


def fill(image, mask, reach=12):
    """Carry colours a little past the edges so that nothing shows through at the seams."""
    near = nd.distance_transform_edt(~mask, return_distances=False, return_indices=True)
    return image[near[0], near[1]]


def assemble(fig, name, height, top=None, size=2048, folds=1.0, occlude=True, folder="."):
    """Join the parts, unwrap, paint, and return the Blender object. top: figure height in units."""
    t0 = time.time()
    scale = height / (top or max(p.v[:, 2].max() for p in fig.parts))
    vs, fs, part, nrm, k = [], [], [], [], 0
    for i, p in enumerate(fig.parts):
        n = normals(p.v, p.f)
        if p.detail is not None:
            d, j = cKDTree(p.detail[0]).query(p.v, k=4, workers=-1)
            w = 1 / (d + 1e-5)
            n2 = unit((p.detail[1][j] * w[..., None]).sum(1))
            n = np.where((n2 * n).sum(1, keepdims=True) > 0.2, n2, n)
        if p.proxy is not None:
            n = p.proxy(p.v, n)
        vs.append(p.v)
        nrm.append(n)
        fs.append(p.f + k)
        part.append(np.full(len(p.v), i))
        k += len(p.v)
    v, f, part, nrm = np.concatenate(vs), np.concatenate(fs), np.concatenate(part), np.concatenate(nrm)
    o = new_object(name, v * scale, f)
    me = o.data
    a = me.attributes.new("part", "INT", "POINT")
    a.data.foreach_set("value", part.astype(np.int32))
    # hard edges on buckles and blades, soft everywhere else
    ang = {i: math.radians(p.sharp) for i, p in enumerate(fig.parts) if p.sharp}
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    hard = np.zeros(len(v), bool)
    if ang:
        import bmesh

        bm = bmesh.new()
        bm.from_mesh(me)
        for e in bm.edges:
            lim = ang.get(int(part[e.verts[0].index]))
            if lim and len(e.link_faces) == 2 and e.calc_face_angle(0) > lim:
                e.smooth = False
                hard[[q.index for q in e.verts]] = True
        bm.to_mesh(me)
        bm.free()
    for i in ang:
        hard[part == i] = True
    unwrap(o, fig, part)
    # normals taken from the sculpted version
    loops = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", loops)
    corner = np.empty(len(loops) * 3, np.float32)
    me.corner_normals.foreach_get("vector", corner)
    corner = np.where(hard[loops][:, None], corner.reshape(-1, 3), nrm[loops])
    me.normals_split_custom_set(corner.tolist())
    print(f"  joined and unwrapped, {fig.triangles} triangles, {time.time() - t0:.0f}s")
    bake(fig, o, part, scale, size, folds, occlude, folder)
    print(f"  painted, {time.time() - t0:.0f}s")
    return o, scale


def islands(me, loops, uv):
    """Number of the flat piece that each face corner belongs to."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    key = np.unique(np.c_[loops, np.round(uv * 1e5).astype(np.int64)], axis=0, return_inverse=True)[1].ravel()
    start = np.array([p.loop_start for p in me.polygons])
    size = np.array([p.loop_total for p in me.polygons])
    first = np.repeat(key[start], size)
    k = key.max() + 1
    return connected_components(coo_matrix((np.ones(len(key)), (key, first)), (k, k)), False)[1][key]


def unwrap(o, fig, part):
    me = o.data
    me.uv_layers.new(name="UVMap")
    only(o)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(78), island_margin=0.0, area_weight=0.4, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    n = len(me.loops)
    uv = np.empty(n * 2, np.float32)
    me.uv_layers[0].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    loops = np.empty(n, np.int32)
    me.loops.foreach_get("vertex_index", loops)
    dens = np.concatenate([p.density(p.v) if callable(p.density) else np.full(len(p.v), p.density) for p in fig.parts])[loops]
    piece = islands(me, loops, uv)
    dens = (np.bincount(piece, dens) / np.bincount(piece))[piece]
    me.uv_layers[0].data.foreach_set("uv", (uv * dens[:, None]).ravel())
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(margin=0.0022, rotate=True, scale=True, shape_method="CONCAVE")
    bpy.ops.object.mode_set(mode="OBJECT")


def bake(fig, o, part, scale, size, folds, occlude, folder):
    me = o.data
    me.calc_loop_triangles()
    nt = len(me.loop_triangles)
    get = lambda c, a, m, t: (c.foreach_get(a, b := np.empty(m, t)), b)[1]
    tl = get(me.loop_triangles, "loops", nt * 3, np.int32).reshape(-1, 3)
    tv = get(me.loop_triangles, "vertices", nt * 3, np.int32).reshape(-1, 3)
    uv = get(me.uv_layers[0].data, "uv", len(me.loops) * 2, np.float32).reshape(-1, 2)
    co = get(me.vertices, "co", len(me.vertices) * 3, np.float32).reshape(-1, 3) / scale
    me.calc_tangents()
    cn = get(me.loops, "normal", len(me.loops) * 3, np.float32).reshape(-1, 3)
    ct = get(me.loops, "tangent", len(me.loops) * 3, np.float32).reshape(-1, 3)
    cs = get(me.loops, "bitangent_sign", len(me.loops), np.float32)
    texel, tri, w = raster(uv[tl].astype(np.float64), size)
    mix = lambda a, idx: (a[idx[tri]] * w[..., None]).sum(1)
    pos, n = mix(co, tv), unit(mix(cn, tl))
    tan = mix(ct, tl)
    tan = unit(tan - n * (tan * n).sum(1, keepdims=True))
    bit = np.cross(n, tan) * cs[tl[tri, 0]][:, None]
    pid = part[tv[tri, 0]]
    col = np.zeros((len(texel), 3), np.float32)
    want = n.copy()
    orm = np.ones((len(texel), 3), np.float32)
    drawn = np.zeros(len(texel), np.float32)  # folds the artist drew: they also fall into shadow a little earlier
    for i, p in enumerate(fig.parts):
        m = np.flatnonzero(pid == i)
        if not len(m):
            continue
        q, fine = pos[m], n[m]
        if p.detail is not None:
            d, j = cKDTree(p.detail[0]).query(q, k=4, workers=-1)
            ww = 1 / (d + 2e-4) ** 2
            f2 = unit((p.detail[1][j] * ww[..., None]).sum(1))
            if p.proxy is not None:
                f2 = p.proxy(q, f2)
            fine = np.where((f2 * fine).sum(1, keepdims=True) > 0.1, f2, fine)
        c, dark, light = p.paint(q, fine, fig.pics)
        k = np.clip((dark - 0.10) / 0.16, 0, 1)
        k = k * k * (3 - 2 * k)
        bent = unit(fine - folds * (k * np.maximum(dark, 1))[:, None] * unit(np.broadcast_to(light, q.shape)))
        low = (bent * n[m]).sum(1, keepdims=True)  # never tilt past the surface itself
        want[m] = np.where(low < 0.22, unit(bent + n[m] * (0.22 - low) * 1.1), bent)
        col[m] = c
        orm[m, 1], orm[m, 2] = p.rough, p.metal
        drawn[m] = k
    if occlude:
        vn = np.zeros_like(co)
        np.add.at(vn, tv.ravel(), np.repeat(cn[tl].mean(1), 3, 0))
        ao = occlusion(co, tv, unit(vn), 0.10)
        orm[:, 0] = (ao[tv[tri]] * w).sum(1)
        amt = np.array([p.occlude for p in fig.parts], np.float32)[pid]
        orm[:, 0] = 1 - (1 - orm[:, 0]) * amt
    tang = np.stack([(want * a).sum(1) for a in (tan, bit, n)], 1)
    mask = np.zeros(size * size, bool)
    mask[texel] = True
    orm[:, 0] *= 1 - 0.6 * drawn
    mask = mask.reshape(size, size)
    os.makedirs(folder, exist_ok=True)
    o["texture_fill"] = float(mask.mean())
    for key, a in (("colour", col), ("normal", unit(tang) * 127.5 + 127.5), ("surface", orm * 255)):
        im = np.zeros((size * size, 3), np.float32)
        im[texel] = a
        im = fill(im.reshape(size, size, 3), mask)[::-1]
        Image.fromarray(np.clip(im + 0.5, 0, 255).astype(np.uint8)).save(f"{folder}/{o.name}_{key}.png")
    material(o, folder)


def material(o, folder):
    m = bpy.data.materials.new(o.name)
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    b = nodes["Principled BSDF"]

    def tex(key, space):
        t = nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(f"{folder}/{o.name}_{key}.png")
        t.image.colorspace_settings.name = space
        return t.outputs[0]

    links.new(tex("colour", "sRGB"), b.inputs["Base Color"])
    nm = nodes.new("ShaderNodeNormalMap")
    links.new(tex("normal", "Non-Color"), nm.inputs["Color"])
    links.new(nm.outputs[0], b.inputs["Normal"])
    sep = nodes.new("ShaderNodeSeparateColor")
    links.new(tex("surface", "Non-Color"), sep.inputs[0])
    links.new(sep.outputs[1], b.inputs["Roughness"])
    links.new(sep.outputs[2], b.inputs["Metallic"])
    g = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    g.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    gn = nodes.new("ShaderNodeGroup")
    gn.node_tree = g
    links.new(sep.outputs[0], gn.inputs[0])
    o.data.materials.clear()
    o.data.materials.append(m)


def export(objects, path, animations=False):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.export_scene.gltf(
        filepath=path, use_selection=True, export_tangents=True, export_animations=animations, export_image_format="AUTO", export_attributes=False, export_extras=True, export_morph_normal=False
    )
    return os.path.getsize(path)

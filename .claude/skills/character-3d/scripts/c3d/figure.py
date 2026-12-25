"""Puts parts together into one game model: one skin, one material, three textures.

Parts are added in figure units. Heavy sculpted parts are kept as the detail version, and a light
version is made from them: even quads where the body bends (`quads`), triangles that follow the
outline where it does not (`tris`).
"""

import math
import os
import resource
import time

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from PIL import Image
from scipy import ndimage as nd
from scipy.spatial import cKDTree

from .rig import Sewn
from .shapes import evenly, normals, shorter, vec
from .strokes import Guide

FOLD = 0.42  # how much less open the side of a fold is than the cloth around it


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


def to_tris(v, f, count, spare=None):
    """Fewer triangles, keeping the outline and pointed tips. spare: 0 to 1 per point, where to keep the most."""
    o = new_object("tris", v, f)
    m = o.modifiers.new("d", "DECIMATE")
    if spare is not None:
        g = o.vertex_groups.new(name="spare")
        for i, w in enumerate(np.asarray(spare, float).tolist()):
            g.add([i], 1 - w, "REPLACE")
        m.vertex_group, m.vertex_group_factor = "spare", 20.0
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
        self.detail = k.pop("detail", None)  # (vertices, normals, faces) of the sculpted version
        self.density = k.pop("density", 1.0)  # share of the texture, 1 = normal, or a function of the points
        self.sharp = k.pop("sharp", None)  # edges steeper than this many degrees stay hard
        self.metal = k.pop("metal", 0.0)
        self.rough = k.pop("rough", 0.85)
        self.bones = k.pop("bones", None)
        self.proxy = k.pop("proxy", None)  # smooth stand-in normals, for clean shading on faces
        self.occlude = k.pop("occlude", 1.0)
        self.apart = k.pop("apart", 0)  # a number for parts that move against the others: painted shade would stay behind, so they neither throw nor take any
        self.flat = k.pop("flat", False)  # a piece with flat faces and narrow rounded rims: large faces decide the shading, or a rim makes them look dented
        self.shade = k.pop("shade", None)  # points -> 0..1, places that light from above hardly reaches, like the throat under the chin
        self.morphs = k.pop("morphs", {})
        self.normal = k.pop("normal", None)  # ready-made normals, one per point
        self.tilt = k.pop("tilt", None)  # points -> (normals with folds in them, how deep in a fold), asked for every point of the texture
        self.marks = k.pop("marks", None)  # numbers on each point that the paint gets as a fourth input
        self.sheet = k.pop("sheet", "")  # which set of textures it is painted on: parts with the same name share one
        self.uv = k.pop("uv", None)  # its places on the page, 0 to 1, one per point, for parts that know better than Blender how to lie flat
        self.grain = k.pop("grain", None)  # (points, normals, colours) -> (colours, fine height in metres, roughness): pores, weave, wear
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


LIGHT = False  # set by build.py --light: the same character with a fifth of the triangles and small pages, for web browsers


class Figure:
    def __init__(self, pictures=None, fine=1.0, pages=None):
        """fine: how many times more triangles than the recipe names. pages: {sheet: how many times larger than the others}."""
        if LIGHT:
            fine, pages = min(fine, 1.3), {}
        self.pics, self.parts, self.rig, self.fine, self.pages = pictures, [], None, fine, pages or {}
        self.lit = "drawn"  # "real": light comes from the shapes alone, not from drawn folds
        self.reach = 0.012  # how far around a point its ridges and hollows are looked for, in metres
        self.dirt = 0.0  # how much darker corners are, where dust and grease gather
        self.cut = ()  # sheets with loose ends: the fourth channel of their colours says where the surface is
        self.broad = ()  # sheets whose strokes are laid at half the resolution: the grain over them keeps every point, and it takes a quarter of the time

    def bend_together(self, most=0.03, near=0.026):
        """A braid and the cloth it is sewn to must bend at the same places, or in a swinging coat the cloth shows through it.
        So neither may have long faces along the seam. Thinned parts have them, above all in the light copy."""
        for p in [p for p in self.parts if isinstance(p.bones, Sewn) and len(p.bones.line) > 1]:
            tree, cloth = cKDTree(p.bones.line), {n + k for n in p.bones.to for k in ("", "_lining", "_inside", "_hem")}
            for q in self.parts:
                if (q is p or q.name in cloth) and not q.morphs and q.marks is None and q.normal is None and q.uv is None:
                    v, f = shorter(q.v, q.f, most, lambda x, tree=tree: tree.query(x)[0] < near)
                    if len(v) > len(q.v):
                        q.v, q.f = v, np.c_[f, f[:, 2:]]  # as read() gives triangles

    def add(self, name, v, f, paint, quads=None, tris=None, mirror=False, soften=0, light=None, spare=None, rounds=0, **k):
        """quads or tris: size of the light version. mirror: also make the other side.
        rounds: how often a part that is built point by point is rounded off, with four times as many faces each time.
        Only for a figure with fine of 2 or more.
        soften: rounds of smoothing on the shading only, for clean light on sculpted fur.
        light: from sculpt.folded(), for cloth with folds. spare: 0 to 1 per point, where the light
        version keeps the most triangles."""
        f = np.asarray(f)
        if rounds and self.fine >= 2:
            from .sculpt import finer

            v, f = finer(v, f, rounds)
        if LIGHT and not (quads or tris) and len(f) > 300 and k.get("normal") is None and not k.get("morphs"):
            tris = 0.4 * len(f) * (f.shape[1] - 2) / self.fine  # built point by point, so the recipe names no lighter number
        if quads or tris:
            whole = np.asarray(v, float)
            if k.get("detail") is None:
                k["detail"] = (whole, soft_normals(v, f, soften) if light is None else light.at(whole), f)
            v, f = to_quads(v, f, quads * self.fine) if quads else to_tris(v, f, tris * self.fine, spare)
            if k.get("morphs"):
                d, j = cKDTree(whole).query(v, k=3)
                w = 1 / (d + 1e-6)
                w = (w / w.sum(1, keepdims=True))[..., None]
                k["morphs"] = {a: (np.asarray(m)[j] * w).sum(1) for a, m in k["morphs"].items()}
        if light is not None:
            k["tilt"] = light.tilt
        p = Part(name, v, f, paint, **k)
        self.parts.append(p)
        if mirror:
            m = vec(-1, 1, 1)
            q = Part(name + ".R", p.v * m, p.f[:, ::-1], Mirrored(paint, mirror), **dict(k))
            q.name, p.name = name + ".R", name + ".L"
            if p.v[:, 0].mean() < 0:
                q.name, p.name = p.name, q.name
            if q.detail is not None:
                q.detail = (q.detail[0] * m, q.detail[1] * m, *q.detail[2:])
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
        return self.paint(p * m, n * m, pics)


# --- textures --------------------------------------------------------------------------


def raster(uv, size):
    """Which triangle covers each texture point: (texel index, triangle, barycentric weights).

    Points just outside belong to the nearest triangle too: a very thin one may cover no point at all,
    and would otherwise show the colour of its neighbour in the texture."""
    texel, tri, w, out = covered(uv, size)
    order = np.lexsort((out, texel))
    texel, first = np.unique(texel[order], return_index=True)
    first = order[first]
    w = np.clip(w[first], 0, 1)
    return texel, tri[first], w / w.sum(1, keepdims=True)


def covered(uv, size):
    """Every pair of a triangle and a texture point in it or just outside: (texel index, triangle, weights, how far outside)."""
    t = uv * size - 0.5
    lo = np.floor(t.min(1)).astype(int)
    hi = np.ceil(t.max(1)).astype(int)
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    det = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    span = np.maximum((hi - lo + 1).max(1), 1)
    side = [np.hypot(*(p - q).T) for p, q in ((b, c), (a, c), (a, b))]  # opposite each corner
    texel, tri, w1, w2, out = [], [], [], [], []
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
            high = np.abs(det[i])[:, None]
            off = np.max([-(1 - u - v) * high / side[0][i][:, None], -u * high / side[1][i][:, None], -v * high / side[2][i][:, None]], 0)  # points outside
            m = (off <= 0.8) & (x >= 0) & (y >= 0) & (x < size) & (y < size)
            r, q = np.nonzero(m)
            texel.append(y[r, q] * size + x[r, q])
            tri.append(i[r])
            w1.append(u[r, q])
            w2.append(v[r, q])
            out.append(np.where(off[r, q] < 1e-3, 0, off[r, q]))
        k *= 2
    w1, w2 = np.concatenate(w1), np.concatenate(w2)
    return np.concatenate(texel), np.concatenate(tri), np.stack([1 - w1 - w2, w1, w2], 1), np.concatenate(out)


def apart(me, uv, piece, size=1024):
    """A sleeve that hangs in front of the trunk can lie over it in the same flat piece, and both would get
    the same paint. Whatever lies on top there gets a piece of its own."""
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    get = lambda c, a, m: (c.foreach_get(a, b := np.empty(m, np.int32)), b)[1]
    corner, face = get(me.loop_triangles, "loops", n * 3).reshape(-1, 3), get(me.loop_triangles, "polygon_index", n)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    p = co.reshape(-1, 3)[get(me.loop_triangles, "vertices", n * 3).reshape(-1, 3)]
    out = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    own = piece[corner[:, 0]]
    way = unit(np.stack([np.bincount(own, out[:, k]) for k in range(3)], 1))
    high = (p.mean(1) * way[own]).sum(1)
    layer = np.zeros(len(me.polygons), int)
    for k in range(3):
        here = np.flatnonzero(layer[face] == k)
        texel, tri, w, _ = covered(uv[corner[here]].astype(np.float64), size)
        inside = w.min(1) > 0.02
        texel, tri = texel[inside], here[tri[inside]]
        order = np.lexsort((high[tri], texel))
        texel, tri = texel[order], tri[order]
        top = (texel == np.roll(texel, 1)) & (texel != np.roll(texel, -1))
        hit = np.bincount(tri[top], minlength=n) > 1
        if not hit.any():
            break
        layer[face[hit]] = k + 1
    return uv + np.repeat(layer, get(me.polygons, "loop_total", len(me.polygons)))[:, None] * [2.0, 0.0]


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


def openness(o, sizes, reaches, samples=48, away=None):
    """How open every point of the pages is to the sky and the ground, 1 open to 0 closed, traced by Cycles for each
    reach in metres: a square of (points, reaches) for every page. sizes: of the pages, in the order of the materials.
    away: metres that each vertex is set aside for it."""
    q = o.copy()
    q.data = me = o.data.copy()
    if away is not None:
        at = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", at)
        me.vertices.foreach_set("co", at + np.repeat(away, 3).astype(np.float32) * np.tile([1, 0, 0], len(away)))
    scene = bpy.context.scene
    scene.collection.objects.link(q)
    own = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", own)
    me.materials.clear()  # this also sets every face back to the first one
    images = []
    sizes = [s // 2 if s > 1024 else s for s in sizes]  # shade is soft, so half as many points do, and it takes a quarter of the time
    for size in sizes:
        m = bpy.data.materials.new("open")
        m.use_nodes = True
        node = m.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.new("open", size, size, alpha=False, float_buffer=True)
        m.node_tree.nodes.active = node
        me.materials.append(m)
        images.append(node.image)
    me.polygons.foreach_set("material_index", own)
    hidden = [x for x in scene.objects if x is not q and not x.hide_render]
    for x in hidden:
        x.hide_render = True
    scene.render.engine = "CYCLES"
    scene.cycles.device, scene.cycles.samples = "CPU", samples
    scene.render.bake.margin = 3
    if scene.world is None:
        scene.world = bpy.data.worlds.new("open")
    only(q)
    out = [[] for _ in sizes]
    for r in reaches:
        scene.world.light_settings.distance = r
        bpy.ops.object.bake(type="AO")
        for size, im, page in zip(sizes, images, out):
            a = np.empty(size * size * 4, np.float32)
            im.pixels.foreach_get(a)
            page.append(a[::4].reshape(size, size))
    for x in hidden:
        x.hide_render = False
    for im in images:
        bpy.data.images.remove(im)
    bpy.data.objects.remove(q)
    return [np.stack(a, 2) for a in out]


def picked(image, texel, size):
    """What a smaller square image shows at the points of a page of this size."""
    k = image.shape[0] / size
    y, x = ((texel // size + 0.5) * k - 0.5, (texel % size + 0.5) * k - 0.5)
    return np.stack([nd.map_coordinates(image[..., c], [y, x], order=1, mode="nearest") for c in range(image.shape[2])], 1)


def near_texels(texel, size, pid, pos):
    """For each texture point its neighbours to the left, right, below and above on the same piece, or itself."""
    where = np.full(size * size, -1, np.int32)
    where[texel] = np.arange(len(texel), dtype=np.int32)
    own, out = np.arange(len(texel), dtype=np.int32), []
    for step, edge_ in ((-1, 0), (1, size - 1), (-size, None), (size, None)):
        j = where[np.clip(texel + step, 0, size * size - 1)]
        ok = (j >= 0) & (pid[j] == pid)
        if edge_ is not None:
            ok &= texel % size != edge_
        ok &= np.linalg.norm(pos[j] - pos, axis=1) < 0.008
        out.append(np.where(ok, j, own))
    return out


def broad(texel, size):
    """Every second point of the page in both directions."""
    return np.flatnonzero((texel // size % 2 == 0) & (texel % size % 2 == 0))


def spread_out(some, q, *values):
    """Numbers known at some points, blended to all the others."""
    out = [np.empty((len(q), *np.shape(a)[1:]), np.float32) for a in values]
    tree = cKDTree(some)
    for i in range(0, len(q), 1_000_000):
        d, j = tree.query(q[i : i + 1_000_000], k=min(4, len(some)), workers=-1)
        d, j = d.reshape(len(d), -1), j.reshape(len(d), -1)
        w = 1 / (d + 1e-5) ** 2
        w /= w.sum(1, keepdims=True)
        for a, b in zip(values, out):
            b[i : i + 1_000_000] = (np.asarray(a)[j] * (w if np.ndim(a) == 1 else w[..., None])).sum(1)
    return out


def raised_by(high, near, pos, n, most=1.0):
    """The normals of a surface with this much fine height on it, in metres."""
    a, b, c, d = near
    pu, pv, hu, hv = pos[b] - pos[a], pos[d] - pos[c], (high[b] - high[a])[:, None], (high[d] - high[c])[:, None]
    det = (n * np.cross(pu, pv)).sum(1, keepdims=True)
    size = np.linalg.norm(pu, axis=1, keepdims=True) * np.linalg.norm(pv, axis=1, keepdims=True)
    g = np.where(np.abs(det) > 0.05 * size + 1e-14, (hu * np.cross(pv, n) + hv * np.cross(n, pu)) / np.where(det == 0, 1, det), 0)
    steep = np.linalg.norm(g, axis=1, keepdims=True)
    return unit(n - g * np.minimum(1, most / np.maximum(steep, 1e-9)))


def fill(image, mask, reach=12):
    """Carry colours a little past the edges so that nothing shows through at the seams."""
    near = nd.distance_transform_edt(~mask, return_distances=False, return_indices=True)
    return image[near[0], near[1]]


def assemble(fig, name, height, top=None, size=2048, folds=1.0, occlude=True, folder="."):
    """Join the parts, unwrap, paint, and return the Blender object. top: figure height in units."""
    t0 = time.time()
    fig.bend_together()
    scale = height / (top or max(p.v[:, 2].max() for p in fig.parts))
    vs, fs, part, nrm, k = [], [], [], [], 0
    for i, p in enumerate(fig.parts):
        n = normals(p.v, p.f)
        if p.detail is not None and not p.flat:
            d, j = cKDTree(p.detail[0]).query(p.v, k=4, workers=-1)
            w = 1 / (d + 1e-5)
            n2 = unit((p.detail[1][j] * w[..., None]).sum(1))
            n = np.where((n2 * n).sum(1, keepdims=True) > 0.2, n2, n)
        if p.normal is not None:
            n = p.normal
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
    sheets = list(dict.fromkeys(p.sheet for p in fig.parts))
    kind = np.array([sheets.index(p.sheet) for p in fig.parts])[part]
    for _ in sheets:
        me.materials.append(None)
    first = np.array([q.vertices[0] for q in me.polygons])
    me.polygons.foreach_set("material_index", kind[first].astype(np.int32))
    unwrap(o, fig, part, sheets, kind[first])
    # normals taken from the sculpted version
    loops = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", loops)
    corner = np.empty(len(loops) * 3, np.float32)
    me.corner_normals.foreach_get("vector", corner)
    corner = np.where(hard[loops][:, None], corner.reshape(-1, 3), nrm[loops])
    me.normals_split_custom_set(corner.tolist())
    print(f"  joined and unwrapped, {fig.triangles} triangles, {time.time() - t0:.0f}s")
    os.makedirs(folder, exist_ok=True)
    sizes = [int(size * fig.pages.get(s, 1)) for s in sheets]
    open_ = openness(o, sizes, (0.030 * scale, 0.22 * scale), 24 if size > 1024 else 12, 10.0 * np.array([p.apart for p in fig.parts])[part]) if occlude and fig.lit == "real" else [None] * len(sheets)
    print(f"  shade traced, {time.time() - t0:.0f}s")
    files, flat, jobs = [f"{folder}/{o.name}{s and '_' + s}" for s in sheets], laid(me, scale), []
    for i, big in enumerate(sizes):
        jobs.append(lambda i=i, big=big: bake(fig, flat, part, big, folds, open_[i], files[i], kind == i, occlude))
    fills = side_by_side(jobs, [big * big for big in sizes])
    for i, file in enumerate(files):
        me.materials[i] = material(file, sheets[i] in fig.cut)
    o["texture_fill"] = float(np.mean(fills))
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


def unwrap(o, fig, part, sheets, kind):
    """Lay the skin of the model out flat, one page per sheet. kind: the sheet of every face."""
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
    uv = apart(me, uv, islands(me, loops, uv))
    piece = islands(me, loops, uv)
    dens = (np.bincount(piece, dens) / np.bincount(piece))[piece]
    me.uv_layers[0].data.foreach_set("uv", (uv * dens[:, None]).ravel())
    for i, s in enumerate(sheets):
        if all(p.uv is not None for p in fig.parts if p.sheet == s):
            continue
        if len(sheets) > 1:  # packing takes every piece that can be seen, selected or not
            me.polygons.foreach_set("hide", kind != i)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.select_all(action="SELECT")
        bpy.ops.uv.pack_islands(margin=0.0019, rotate=True, scale=True, shape_method="CONCAVE")
        bpy.ops.mesh.reveal()
        bpy.ops.object.mode_set(mode="OBJECT")
    if any(p.uv is not None for p in fig.parts):
        me.uv_layers[0].data.foreach_get("uv", flat := np.empty(n * 2, np.float32))
        own = np.concatenate([np.full((len(p.v), 2), np.nan) if p.uv is None else p.uv for p in fig.parts])[loops]
        flat = np.where(np.isfinite(own), own, flat.reshape(-1, 2))
        me.uv_layers[0].data.foreach_set("uv", flat.astype(np.float32).ravel())


POINT = 520  # bytes of memory that painting takes at its peak for every point of a page


def side_by_side(jobs, points):
    """Paint several pages at the same time, each in a process of its own, as many as fit into memory, large ones first.
    Returns what each one answers. points: how many each page has."""
    if len(jobs) < 2:
        return [job() for job in jobs]
    from multiprocessing import connection, get_context

    fork = get_context("fork")
    free = 1024 * next(int(line.split()[1]) for line in open("/proc/meminfo") if line.startswith("MemAvailable")) * 0.9 if os.path.exists("/proc/meminfo") else np.inf
    todo, running, out = sorted(range(len(jobs)), key=lambda i: -points[i]), {}, {}
    while todo or running:
        used = sum(points[i] for i, _ in running.values()) * POINT
        for i in [i for i in todo]:
            if running and used + points[i] * POINT > free:
                continue
            here, there = fork.Pipe(False)
            p = fork.Process(target=lambda job=jobs[i], there=there: there.send(job()))
            p.start()
            there.close()
            running[here] = i, p
            used += points[i] * POINT
            todo.remove(i)
        for line in connection.wait(list(running)):
            i, p = running.pop(line)
            try:
                out[i] = line.recv()
            except EOFError:
                raise RuntimeError("a page could not be painted, see the message above. Without a message it ran out of memory") from None
            p.join()
    return [out[i] for i in range(len(jobs))]


def laid(me, scale):
    """The mesh as plain numbers: corners and points of its triangles, places on the page, points, and the frame of the normals."""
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
    return tl, tv, uv, co, cn, ct, cs


def bake(fig, flat, part, size, folds, open_, file, mine, occlude):
    """Paint one sheet: colour, fine normals, and how open, rough and metallic each point is. mine: its points."""
    tl, tv, uv, co, cn, ct, cs = flat
    use = mine[tv[:, 0]]
    tl, tv = tl[use], tv[use]
    texel, tri, w = raster(uv[tl].astype(np.float64), size)
    w = w.astype(np.float32)  # a large page has 16 million points: half as many digits keep four pages at once in memory
    if open_ is not None:
        open_ = picked(open_, texel, size)
    mix = lambda a, idx: (a[idx[tri]] * w[..., None]).sum(1)
    pos, n = mix(co, tv), unit(mix(cn, tl))
    tan = mix(ct, tl)
    tan = unit(tan - n * (tan * n).sum(1, keepdims=True))
    bit = np.cross(n, tan) * cs[tl[tri, 0]][:, None]
    pid = part[tv[tri, 0]]
    col = np.zeros((len(texel), 3), np.float32)
    want = n.copy()
    orm = np.ones((len(texel), 3), np.float32)
    first = np.cumsum([0] + [len(p.v) for p in fig.parts])
    deep = np.zeros(len(texel), np.float32)  # the sides of folds: less open than the cloth around them, so light leaves them sooner
    throat = np.zeros(len(texel), np.float32)
    drawn = np.zeros(len(texel), np.float32)  # folds the artist drew: they also fall into shadow a little earlier
    high = np.zeros(len(texel), np.float32)  # fine height in metres: strokes, pores, seams
    paint_ = np.full(
        len(texel), 1.0 if any(p.sheet in fig.cut for p, k in zip(fig.parts, np.bincount(pid, minlength=len(fig.parts))) if k) else 0.5, np.float32
    )  # 0 to 1, another number for every stroke: the edge of a shadow breaks up along them
    for i, p in enumerate(fig.parts):
        m = np.flatnonzero(pid == i)
        if not len(m):
            continue
        q, fine = pos[m], n[m]
        if p.detail is not None:
            spread, facing_ = evenly(*p.detail) if len(p.detail) > 2 else p.detail
            tree, facing_ = cKDTree(spread), np.asarray(facing_, np.float32)
            f2 = np.empty_like(fine)
            for k in range(0, len(q), 500_000):  # all at once would take 400 bytes for every point of the page
                some = slice(k, k + 500_000)
                d, j = tree.query(q[some], k=8, workers=-1)
                near = facing_[j]
                ww = np.clip((near * fine[some, None]).sum(2), 0.02, None) / (d + 3e-4) ** 2  # not from the other side of a lip or a nostril
                f2[some] = unit((near * ww[..., None]).sum(1))
            if p.proxy is not None:
                f2 = p.proxy(q, f2)
            fine = np.where((f2 * fine).sum(1, keepdims=True) > 0.1, f2, fine)
        if p.tilt is not None:
            fine, deep[m] = p.tilt(q)
        if p.shade is not None:
            throat[m] = p.shade(q)
        seen = fig.pics if fig.lit == "drawn" else Guide(q, fine, None if open_ is None else open_[m, 0], fig.reach)
        few = broad(texel[m], size) if p.sheet in fig.broad and p.marks is None and size > 2048 else None
        if few is not None:
            c, dark, light, *thick = p.paint(q[few], fine[few], seen)
            c, dark, *thick = spread_out(q[few], q, c, dark, *thick)
            light = spread_out(q[few], q, light)[0] if np.ndim(light) == 2 else light  # some paints say for every point where a fold faces
        elif p.marks is None:
            c, dark, light, *thick = p.paint(q, fine, seen)
        else:
            if fig.lit != "drawn" and open_ is not None:
                seen.own = open_[m, 0]  # between locks the nearest point can belong to another one
            c, dark, light, *thick = p.paint(q, fine, seen, (p.marks[tv[tri[m]] - first[i]] * w[m][..., None]).sum(1))
        if thick:
            high[m], paint_[m] = thick[0].T
        if p.grain is not None:
            c, extra, rough = p.grain(q, fine, c, seen)
            high[m] += extra
            orm[m, 1] = rough
        k = np.clip((dark - 0.10) / 0.16, 0, 1)
        k = k * k * (3 - 2 * k)
        bent = unit(fine - folds * (k * np.maximum(dark, 1))[:, None] * unit(np.broadcast_to(light, q.shape)))
        low = (bent * n[m]).sum(1, keepdims=True)  # never tilt past the surface itself
        want[m] = np.where(low < 0.15, unit(bent + n[m] * (0.15 - low) * 1.1), bent)
        col[m] = c
        orm[m, 2] = p.metal
        if p.grain is None:
            orm[m, 1] = p.rough
        drawn[m] = k
    if high.any():
        near = near_texels(texel, size, pid, pos)
        want = raised_by(high, near, pos, want)
    if occlude and open_ is None:
        vn = np.zeros_like(co)
        np.add.at(vn, tv.ravel(), np.repeat(cn[tl].mean(1), 3, 0))
        ao = occlusion(co, tv, unit(vn), 0.10)
        a, b = np.concatenate([tv[:, [0, 1]], tv[:, [1, 2]], tv[:, [2, 0]]]).T
        least = np.ones(len(ao), ao.dtype)
        np.minimum.at(least, a, ao[b])
        np.minimum.at(least, b, ao[a])
        ao = np.maximum(ao, least)  # one dark point among light ones is a speck, not a corner
        orm[:, 0] = (ao[tv[tri]] * w).sum(1)
        amt = np.array([p.occlude for p in fig.parts], np.float32)[pid]
        orm[:, 0] = 1 - (1 - orm[:, 0]) * amt
    if open_ is not None:
        near = near if high.any() else near_texels(texel, size, pid, pos)
        a = open_
        for _ in range(3):  # fewer rays, and even out the grain
            a = a * 0.4 + 0.15 * sum(a[j] for j in near)
        amt = np.array([p.occlude for p in fig.parts], np.float32)[pid]
        orm[:, 0] = 1 - (1 - a[:, 0] ** 0.8 * a[:, 1] ** 0.7) * amt
        dirt = np.clip((0.75 - a[:, 0]) / 0.6, 0, 1) * amt * fig.dirt
        col *= 1 - dirt[:, None] * np.array([0.8, 1.0, 1.1], np.float32)  # dust and old grease gather in corners
    tang = np.stack([(want * a).sum(1) for a in (tan, bit, n)], 1)
    mask = np.zeros(size * size, bool)
    mask[texel] = True
    if fig.lit == "drawn":
        orm[:, 0] = np.minimum(orm[:, 0], np.maximum(orm[:, 0] * (1 - FOLD * deep), 0.575))
        orm[:, 0] *= 1 - 0.6 * drawn
    orm[:, 0] = np.maximum(orm[:, 0] * (1 - 0.5 * throat), 0.2)  # some light finds its way everywhere: nothing is a black hole
    mask = mask.reshape(size, size)
    for key, a in (("colour", np.c_[col, paint_ * 255]), ("normal", unit(tang) * 127.5 + 127.5), ("surface", orm * 255)):
        im = np.zeros((size * size, a.shape[1]), np.float32)
        im[texel] = a
        im = fill(im.reshape(size, size, -1), mask)[::-1]
        Image.fromarray(np.clip(im + 0.5, 0, 255).astype(np.uint8)).save(f"{file}_{key}.png", compress_level=1)
    print(f"  {os.path.basename(file)}: {size} wide, {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20:.1f} GB of memory", flush=True)
    return float(mask.mean())


def material(file, cut=False):
    """cut: the fourth channel of the colours says where the surface is, for the loose ends of hair and cloth."""
    m = bpy.data.materials.new(os.path.basename(file))
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    b = nodes["Principled BSDF"]

    def tex(key, space):
        t = nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(f"{file}_{key}.png")
        t.image.colorspace_settings.name = space
        return t.outputs[0]

    colour = nodes.new("ShaderNodeTexImage")
    colour.image = bpy.data.images.load(f"{file}_colour.png")
    colour.image.colorspace_settings.name = "sRGB"
    links.new(colour.outputs[0], b.inputs["Base Color"])
    if cut:
        whole = nodes.new("ShaderNodeMath")
        whole.operation = "ROUND"
        links.new(colour.outputs[1], whole.inputs[0])
        links.new(whole.outputs[0], b.inputs["Alpha"])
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
    return m


def export(objects, path, animations=False):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.export_scene.gltf(
        filepath=path, use_selection=True, export_tangents=True, export_animations=animations, export_image_format="AUTO", export_attributes=False, export_extras=True, export_morph_normal=False
    )
    return os.path.getsize(path)

"""Cloth that falls into folds by itself: Blender works out how it hangs, bunches and stretches on the body.

Drawn folds (`sculpt.Relief`) put a crease exactly where the picture has one. Cloth that fell by itself has the
folds nobody drew: where a sleeve bends, where trousers bunch over a boot, where a skirt hangs from its seam.
Use this first, then add the few drawn ones that matter.
"""

import bpy
import numpy as np

from .figure import new_object
from .shapes import tris


def drape(v, f, body, pin, rest=None, frames=50, mass=0.35, stretch=18.0, shear=6.0, bend=0.6, gap=0.004, drag=1.0, quality=7, apart=0.0, pull=1.0, push=None):
    """Where the points of this cloth come to lie on the body (points, faces).

    pin: 0 to 1 per point, 1 where it is sewn or belted down. rest: the same points as the cloth was cut; larger
    than v means more cloth than room, which is what makes folds. bend: stiffness, higher gives fewer and broader
    folds. gap: how far it stays off the body. apart: how far it stays off itself, 0 to leave that out.
    pull: gravity, 1 is the earth's. push: swells the cloth, as air in a sleeve does.
    """
    scene = bpy.context.scene
    under = new_object("under", body[0], tris(np.asarray(body[1])))
    under.modifiers.new("c", "COLLISION")
    under.collision.thickness_outer, under.collision.thickness_inner = gap, 0.02
    under.collision.cloth_friction, under.collision.damping = 8.0, 0.8
    o = new_object("cloth", v, f)
    group = o.vertex_groups.new(name="pin")
    for w in np.unique(np.round(pin, 2)):
        if w > 0:
            group.add(np.flatnonzero(np.round(pin, 2) == w).tolist(), float(w), "REPLACE")
    if rest is not None:
        o.shape_key_add(name="Basis", from_mix=False)
        k = o.shape_key_add(name="cut", from_mix=False)
        k.data.foreach_set("co", np.asarray(rest, np.float32).ravel())
        for value, at in ((1.0, 1), (0.0, max(frames // 3, 2))):  # it starts as it was cut, then the sewn places draw it in
            k.value = value
            k.keyframe_insert("value", frame=at)
        o.data.update()
    m = o.modifiers.new("cloth", "CLOTH")
    s, c = m.settings, m.collision_settings
    s.quality, s.mass, s.air_damping = quality, mass, drag
    s.tension_stiffness = s.compression_stiffness = stretch
    s.shear_stiffness, s.bending_stiffness = shear, bend
    s.tension_damping = s.compression_damping = s.shear_damping = 10
    s.bending_damping = 2.0
    s.vertex_group_mass, s.pin_stiffness = "pin", 1.0
    s.effector_weights.gravity = pull
    if push:
        s.use_pressure, s.uniform_pressure_force = True, push
    c.use_collision, c.collision_quality, c.distance_min = True, 4, gap
    c.use_self_collision, c.self_distance_min = apart > 0, max(apart, 0.001)
    m.point_cache.frame_start, m.point_cache.frame_end = 1, frames
    scene.frame_start, scene.frame_end = 1, frames
    scene.frame_set(1)
    bpy.context.view_layer.update()
    for i in range(1, frames + 1):
        scene.frame_set(i)
    me = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    out = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", out)
    for q in (o, under):
        bpy.data.objects.remove(q)
    scene.frame_set(1)
    return out.reshape(-1, 3).astype(float)

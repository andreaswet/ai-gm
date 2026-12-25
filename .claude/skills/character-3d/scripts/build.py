"""Build one character: python build.py <recipe folder> <pictures folder> <output folder> [--quick] [--light]

quick: half-size pages without corner shading, to look at while shaping. light: the copy for web browsers."""

import importlib.util
import json
import os
import pickle
import shutil
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
from c3d import figure, moves, rig  # noqa: E402
from c3d.animate import animate  # noqa: E402
from c3d.shapes import edges, normals  # noqa: E402


def load(folder):
    spec = importlib.util.spec_from_file_location("recipe", os.path.join(folder, "recipe.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def poseable(fig):
    """What the moves need to know about a figure: points, skeleton and which way the cloth faces."""
    parts = [SimpleNamespace(name=p.name, v=p.v, bones=p.bones, normals=normals(p.v, p.f), edges=edges(p.f)) for p in fig.parts]
    return SimpleNamespace(rig=fig.rig, parts=parts)


def save(fig, weights, scale, path):
    shutil.copy(path, path.replace(".glb", ".still.glb"))
    with open(path.replace(".glb", ".rig.pkl"), "wb") as f:
        pickle.dump((poseable(fig), weights, scale), f)


def main(recipe, pictures, out, size=2048, quick=False, light=False):
    figure.LIGHT = light
    t = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    r = load(recipe)
    name = os.path.basename(os.path.normpath(recipe))
    fig = r.build(pictures)
    print(f"  shaped, {fig.triangles} triangles, {time.time() - t:.0f}s", fig.report())
    o, scale = figure.assemble(fig, name, r.HEIGHT, size=size, occlude=not quick, folder=out)
    arm, weights = rig.bind(o, fig, scale)
    path = f"{out}/{name}.glb"
    figure.export([arm, o], path)
    save(fig, weights, scale, path)  # so that moves can be redone without building again
    checks = animate(path, poseable(fig), weights, scale, moves.of(recipe, getattr(r, "WEAPON", "one_hand"), r.STYLE))
    kb = os.path.getsize(path) // 1024
    info = dict(
        name=name,
        triangles=fig.triangles,
        seconds=round(time.time() - t),
        kilobytes=kb,
        texture_fill=o["texture_fill"],
        parts=fig.report(),
        bones=len(fig.rig.order),
        loose=[b for c in fig.rig.chains for b in c["bones"]],
        moves=checks,
    )
    info.update(
        size="browser" if light else "painted" if fig.lit == "real" else "plain",
        height=r.HEIGHT,
        weapon=getattr(r, "WEAPON", "one_hand"),
        scale=scale,
        held=getattr(r, "HELD", "sword"),
        style=r.STYLE,
        accept=getattr(r, "ACCEPT", {}),
        pictures=os.path.abspath(pictures),
        **getattr(fig, "notes", {}),
    )
    if fig.pics and "back" in fig.pics.view:  # whole-body pictures: the outline can be compared
        info["picture"] = dict(centre=fig.pics.centre, ground=fig.pics.ground, scale=fig.pics.scale)
    if "face_view" in info:
        w = info["face_view"]
        w["at"], w["span"] = [x * scale for x in w["at"]], w["span"] * scale
    info["head"] = [round(float(x) * scale, 4) for x in fig.rig.joint["Head"]]
    info["hand"] = [round(float(x) * scale, 4) for x in fig.rig.joint["LeftHand"]]
    if hasattr(fig.rig, "hilt"):
        info["hilt"] = round(fig.rig.hilt * scale, 3)
    json.dump(info, open(f"{out}/{name}.json", "w"), indent=1)
    print(f"  saved {kb} KB, {info['seconds']}s, texture fill {info['texture_fill']:.2f}")


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    main(*a[:3], size=1024 if {"--quick", "--light"} & set(sys.argv) else 2048, quick="--quick" in sys.argv, light="--light" in sys.argv)

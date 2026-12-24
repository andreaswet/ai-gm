"""Puts models next to each other: the same pose, camera, light and size, in colour and in plain grey.

python lineup.py OUT.jpg NAME=model.glb ... [--picture drawing.png] [--move idle] [--time 0]

Give every version of the character, oldest first, and then the other finished characters. The .json
that build.py writes must lie next to each .glb. Plain grey shows what is really modelled.
"""

import json
import os
import sys
import tempfile

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from c3d.photo import around, camera, sheet, shoot, style_file  # noqa: E402

BACK = (158, 168, 178)
GREY = dict(plain=True, sun_energy=0.64, ambient_energy=0.30)


VIEWS = (("body", 25, 0), ("body", 25, 1), ("head", 15, 0), ("head", 15, 1), ("head", 90, 1), ("head", 180, 0))  # what, from where, in grey


def fitted(picture, size, box=None):
    """The drawing in one tile, not cut and not stretched. box: only this part of it."""
    p = Image.open(picture).convert("RGBA")
    p = p.crop([int(b) for b in box]) if box else p
    p.thumbnail(size, Image.LANCZOS)
    tile = Image.new("RGB", size, BACK)
    tile.paste(p, ((size[0] - p.width) // 2, (size[1] - p.height) // 2), p)
    return tile


def lineup(out, models, picture=None, move="idle", time=0.0, body=(460, 700), head=(460, 460)):
    """models: {label: path of the .glb}. One column for each model, one row for each of VIEWS."""
    folder, rows, jobs = tempfile.mkdtemp(), [[] for _ in VIEWS], []
    infos = [json.load(open(os.path.splitext(p)[0] + ".json")) for p in models.values()]
    for i, (path, info) in enumerate(zip(models.values(), infos)):
        h, (x, y, z) = info["height"], info["head"]
        look = json.load(open(style_file(info["style"])))
        spots = {"body": ((0, h * 0.5, 0), h * 1.12, body), "head": ((x, z + (h - z) * 0.3, -y), (h - z) * 2.1, head)}
        for v, (what, yaw, grey) in enumerate(VIEWS):
            c = camera(f"{folder}/{i}{v}.png", yaw, *spots[what], up=5, clip=move, time=time)
            sun = around(yaw - 45, (0, 0, 0), 5.0, 38.0)  # from the upper left of every camera
            light = dict(GREY, sun=sun) if grey else dict(look["light"], style=look["shader"], sun=sun)
            jobs.append(dict(light, floor=False, background=[b / 255 for b in BACK], models=[dict(path=os.path.abspath(path))], cameras=[c]))
            rows[v].append(c["out"])
    shoot(jobs)
    names = [list(models)] + [[None] * len(models) for _ in rows[1:]]
    if picture:
        box = infos[0].get("face_view", {}).get("box")
        for r, n, (what, yaw, _) in zip(rows, names, VIEWS):
            r.insert(0, fitted(picture, body) if what == "body" else fitted(picture, head, box) if box and yaw < 45 else Image.new("RGB", head, BACK))
            n.insert(0, "drawing" if n[0] else None)
    return sheet(rows, out, labels=names)


if __name__ == "__main__":
    args, opt = [], {}
    rest = sys.argv[1:]
    while rest:
        a = rest.pop(0)
        if a.startswith("--"):
            opt[a[2:]] = rest.pop(0)
        else:
            args.append(a)
    if "time" in opt:
        opt["time"] = float(opt["time"])
    print(args[0], lineup(args[0], dict(a.split("=", 1) for a in args[1:]), **opt))

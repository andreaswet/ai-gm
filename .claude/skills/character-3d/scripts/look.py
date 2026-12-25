"""Pictures of a finished character from any side, near or far, in any light and at any moment of a move.

python look.py OUT.jpg MODEL.glb [MODEL2.glb ...] VIEW [VIEW ...] [--light day] [--style NAME] [--size 800] [--across 3] [--clay]

VIEW is yaw:height:span[:up[:move:second]], or fight:metres[:move:second].
yaw 0 is in front, 90 his left side, 180 behind. height (metres above the ground) is the middle of the picture, span how many
metres it shows from top to bottom, up how many degrees the camera looks down. fight is the camera of the game's fights.
Without --light the sun turns with the camera, so that every side is seen in the same light, as in the drawings.
--light takes one of the "moods" of the style file. --clay shows the bare shape. Several models: one row for each.

python look.py face.jpg captain.glb 0:1.62:0.4 45:1.62:0.4 90:1.62:0.4 --light dusk
python look.py hit.jpg old.glb new.glb 30:1.2:1.0:5:hit:0.24 fight:27
"""

import argparse
import json
import math
import os
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from c3d.photo import camera, fight_camera, sheet, shoot, style_file  # noqa: E402


def view(text, out, n):
    q = text.split(":")
    if q[0] == "fight":
        move, c = q[2:4], fight_camera(out, distance=float(q[1]), size=(round(n * 16 / 9), n))
    else:
        yaw, height, span = map(float, q[:3])
        move, c = q[4:6], camera(out, yaw, (0, height, 0), span, (2 * n, 2 * n), up=float(q[3]) if len(q) > 3 else 5)
    return {**c, **(dict(clip=move[0], time=float(move[1])) if move else {})}


def main(a):
    style = a.style or json.load(open(os.path.splitext(a.models[0])[0] + ".json"))["style"]
    look = json.load(open(style if style.endswith(".json") else style_file(style)))
    scenes, rows = [], []
    for i, glb in enumerate(a.models):
        rows.append([])
        for k, text in enumerate(a.views):
            c = view(text, f"{os.path.splitext(os.path.abspath(a.out))[0]}_{i}{k}.png", a.size)
            s = dict(style=look["shader"], floor=False, plain=a.clay, models=[dict(path=os.path.abspath(glb))], cameras=[c], **(look["moods"][a.light] if a.light else look["light"]))
            if not a.light:
                turn = math.radians(0 if text.startswith("fight") else float(text.split(":")[0]))
                x, y, z = -2.2, 3.4, 3.0
                s["sun"] = [x * math.cos(turn) + z * math.sin(turn), y, z * math.cos(turn) - x * math.sin(turn)]
            scenes.append(s)
            rows[-1].append(c["out"])
    shoot(scenes)
    small = [[Image.open(f).convert("RGB") for f in r] for r in rows]
    small = [[p if v.startswith("fight") else p.resize((a.size, a.size), Image.LANCZOS) for p, v in zip(r, a.views)] for r in small]
    lines = [r[i : i + a.across] for r in small for i in range(0, len(r), a.across)]
    blank = Image.new("RGB", (a.size, a.size), (38, 40, 44))  # a short last row is filled up, not blown up
    sheet([q + [blank] * (max(map(len, lines)) - len(q)) for q in lines], a.out)
    for r in rows:
        for f in r:
            os.remove(f)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("out")
    p.add_argument("things", nargs="+", help="models (.glb), then views")
    p.add_argument("--light")
    p.add_argument("--style")
    p.add_argument("--size", type=int, default=800)
    p.add_argument("--across", type=int, default=3)
    p.add_argument("--clay", action="store_true")
    a = p.parse_intermixed_args([" " + x if x[:1] == "-" and x[1:2].isdigit() else x for x in sys.argv[1:]])  # -35:1.6:0.4 is a view
    a.models, a.views = [x for x in a.things if x.endswith(".glb")], [x.strip() for x in a.things if not x.endswith(".glb")]
    main(a)

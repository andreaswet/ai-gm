"""Figures that act by themselves in Godot, with the first and last steps, locked feet and smooth changes of the game.

python act_film.py story.json out.mp4 [--built <folder>] [--style x.json] [--numbers]

story: {"size": [1280, 720], "camera": {"yaw": 30, "tilt": 12, "far": 14, "fov": 24, "look": [0, 0.9, 0]},
  "place": scene.glb, "hide": [name starts], "moves": true (prints when each move begins),
  "actors": [{"built": folder, "held": {"RightGrip": "sword"}, "at": [x, z], "yaw": degrees, "acts": [["go", [x, z]], ...]}]}
The acts are listed in godot/act.gd. --numbers takes no pictures: it only prints how far feet on the ground slip, move by move.
"""

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from c3d.photo import GODOT, STUDIO, style_file  # noqa: E402


def act(story, out, built=".", style=None, pictures=True, fps=30, limit=900):
    look = json.load(open(style or style_file("dragonbane")))
    job = {"size": [1280, 720], **look["light"], **story, "style": look["shader"], "pictures": pictures, "actors": []}
    if "place" in story:
        job.update(place=os.path.abspath(os.path.join(built, story["place"])), floor=False)
    for a in story["actors"]:
        folder = os.path.abspath(os.path.join(built, a["built"]))
        name = os.path.basename(folder)
        held = {bone: f"{os.path.dirname(folder)}/weapons/{what}.glb" for bone, what in a.get("held", {}).items()}
        job["actors"].append(dict(a, path=f"{folder}/{name}.glb", report=f"{folder}/{name}.json", held=held))
    with tempfile.TemporaryDirectory() as tmp:
        job["out"] = tmp
        with open(f"{tmp}/job.json", "w") as f:
            json.dump(job, f)
        cmd = ["xvfb-run", "-a", "-s", "-screen 0 320x240x24", GODOT, "--path", STUDIO, "--fixed-fps", str(fps), "--disable-vsync"]
        cmd += ["--rendering-driver", "opengl3", "--audio-driver", "Dummy", "--script", "act.gd", "--", f"{tmp}/job.json"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=limit)
        print("\n".join(x for x in r.stdout.splitlines() if x.startswith("MOVE ")))
        slip = [x for x in r.stdout.splitlines() if x.startswith("SLIP ")]
        if not slip:
            raise RuntimeError("Godot stopped:\n" + "\n".join([x for x in (r.stdout + r.stderr).splitlines() if "rror" in x or "at:" in x][:12]))
        if pictures:
            cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i", f"{tmp}/%05d.jpg", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", out]
            subprocess.run(cmd, check=True)
    return {m: round(x * 1000, 1) for m, x in json.loads(slip[0][5:]).items()}


if __name__ == "__main__":
    args = sys.argv[1:]
    opt = lambda k, d=None: args[args.index(k) + 1] if k in args else d
    print("feet on the ground slip, mm per picture:", act(json.load(open(args[0])), args[1], opt("--built", os.path.dirname(os.path.abspath(args[0]))), opt("--style"), "--numbers" not in args))

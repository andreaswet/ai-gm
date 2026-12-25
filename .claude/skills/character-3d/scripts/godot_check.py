"""Import finished characters into a fresh Godot project, the way the game will, and report.

python godot_check.py built/human/human.glb built/wolfkin/wolfkin.glb ...
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GODOT = os.environ.get("GODOT", "/opt/c3d/godot")
MOVES = {"idle", "guard", "walk", "run", "turn_left", "turn_right", "attack", "shoot", "cast", "hit", "die"}
LOOPS = {"idle", "guard", "walk", "run"}


def main(paths, style):
    style = style or os.path.join(HERE, "..", "config", "styles", json.load(open(os.path.splitext(paths[0])[0] + ".json"))["style"] + ".json")
    with tempfile.TemporaryDirectory() as d:
        for n in os.listdir(os.path.join(HERE, "..", "godot")):
            if n != ".godot" and not n.endswith((".import", ".uid")):
                shutil.copy(os.path.join(HERE, "..", "godot", n), d)
        shutil.copy(style, os.path.join(d, "style.json"))
        names = []
        for p in paths:
            shutil.copy(p, d)
            names.append(os.path.splitext(os.path.basename(p))[0])
        r = subprocess.run([GODOT, "--headless", "--path", d, "--import"], capture_output=True, text=True, timeout=600)
        errors = [x for x in (r.stdout + r.stderr).splitlines() if "ERROR" in x]
        r = subprocess.run(
            ["xvfb-run", "-a", GODOT, "--path", d, "--rendering-driver", "opengl3", "--audio-driver", "Dummy", "--script", "check.gd", "--", *names], capture_output=True, text=True, timeout=600
        )
        line = [x for x in r.stdout.splitlines() if x.startswith("REPORT ")]
        if not line:
            raise SystemExit("Godot gave no report:\n" + r.stdout[-1500:] + r.stderr[-1500:])
        out = json.loads(line[0][7:])
    ok = not errors
    budget = json.load(open(os.path.join(HERE, "..", "config", "budgets.json")))
    size = {n: json.load(open(os.path.splitext(p)[0] + ".json")).get("size", "plain") for n, p in zip(names, paths)}
    for e in errors[:8]:
        print("  import:", e)
    for n in names:
        q = out[n]
        lacks, still = MOVES - set(q["moves"]), LOOPS - set(q["loops"])
        good = (
            not q["missing"]
            and not lacks
            and not still
            and q["meshes"] == 1
            and q["surfaces"] <= {**budget, **budget.get(size[n], {})}["materials"]
            and q["grips"]
            and not q["keeps"]
            and q["looks"] == q["face_shapes"]
        )
        ok &= good
        print(
            f"{n}: {'ok' if good else 'NOT OK'}, {q['bones']} bones, {len(q['moves'])} moves, {q['face_shapes']} face shapes, triangles near to far {q['levels']}, click shape {q['capsule']}, {q['texture']}, missing {q['missing']} {sorted(lacks)}; not looping: {sorted(still)}; keeps from the move before: {q['keeps']}"
        )
    for far, q in out["twenty_figures"].items():
        print(f"twenty figures from {float(far):.0f} m: {q['draws']:.0f} draws, {q['triangles']:,.0f} triangles with shadows")
    print(f"textures in memory: {out['texture_megabytes']:.0f} MB (one shadow map included)")
    return 0 if ok else 1


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("models", nargs="+")
    a.add_argument("--style", help="a style file, if not the one the first recipe names")
    a = a.parse_args()
    sys.exit(main(a.models, a.style))

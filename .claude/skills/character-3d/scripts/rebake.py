"""Works the moves out again on a finished figure, without building it again: python rebake.py OUT/NAME RESULT [grounded|lively]

OUT/NAME is the folder that build.py filled, and it stays as it is. RESULT/NAME gets the figure with its new moves. Fingers, cloth
and everything that depends on the body are fitted anew. Without a third word he gets the moves that build.py would give him."""

import json
import os
import pickle
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from c3d import glb, moves  # noqa: E402
from c3d.animate import animate  # noqa: E402


def main(folder, result, manner=None):
    start, name = time.time(), os.path.basename(os.path.normpath(folder))
    out = f"{result}/{name}"
    if os.path.abspath(out) == os.path.abspath(folder):
        raise SystemExit("the result needs another folder")
    os.makedirs(out, exist_ok=True)
    with open(f"{folder}/{name}.rig.pkl", "rb") as f:
        fig, weights, scale = pickle.load(f)
    with open(f"{folder}/{name}.json") as f:
        info = json.load(f)
    for n in os.listdir(folder):  # the checks look at the pages and the skeleton too
        if n.startswith(name) and n not in (f"{name}.glb", f"{name}.json"):
            shutil.copy(f"{folder}/{n}", out)
    doc, blob = glb.read(f"{folder}/{name}.glb")
    doc.pop("animations", None)
    glb.write(f"{out}/{name}.glb", doc, blob)
    clips = moves.library(info["weapon"], manner) if manner else moves.of(os.path.join(HERE, "..", "characters", name), info["weapon"], info["style"])
    info["moves"] = animate(f"{out}/{name}.glb", fig, weights, scale, clips)
    if hasattr(fig.rig, "hilt"):
        info["hilt"] = round(fig.rig.hilt * scale, 3)
    with open(f"{out}/{name}.json", "w") as f:
        json.dump(info, f, indent=1)
    for n, m in info["moves"].items():
        print(f"{n:16s} slide {m['slide_mm']:5.1f}  sink {m['sink_mm']:4.1f}  poke {m['poke_percent']:5.2f}  tear {m['tear_mm']:4.0f} {m['tear_in']}")
    print(round(time.time() - start), "seconds")


if __name__ == "__main__":
    main(*sys.argv[1:4])

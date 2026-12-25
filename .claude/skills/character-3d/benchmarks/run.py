"""Builds and checks every benchmark character and compares the numbers with the last approved version.

python run.py <out folder> [--pictures <folder>] [--only dwarf,human] [--quick] [--before <folder of approved .glb files>] [--accept 1.1.0]

Two characters are built at a time. The table says what got better or worse than results.json.
--accept writes the new numbers into results.json: only after Andreas has approved the change.
Pictures live outside the repo, in the project files (see README.md).
"""

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
STORE = "/mnt/project-files/3d-characters/benchmark"
# how much a number may move before it is called a change; the sign says which way is better
WATCH = {
    "seconds": -15,
    "megabytes": -0.3,
    "triangles": -300,
    "texture_fill": 0.02,
    "outline_front": 0.005,
    "outline_back": 0.005,
    "colour_front": -0.5,
    "colour_back": -0.5,
    "face_miss": -0.2,
    "holes, %": -0.03,
    "worst_slide_mm": -2,
    "worst_sink_mm": -2,
    "worst_poke_percent": -1,
    "worst_tear_mm": -10,
    "failed": -0.5,
}


def script(name, *args):
    r = subprocess.run([sys.executable, f"{SKILL}/scripts/{name}.py", *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{name} {args[0]}:\n{(r.stdout + r.stderr)[-1500:]}")
    return r.stdout


def one(name, a):
    out, t = f"{a.out}/{name}", time.time()
    script("build", f"{SKILL}/characters/{name}", f"{a.pictures}/{name}", out, *(["--quick"] if a.quick else []))
    before = f"{a.before}/{name}.glb"
    script("review", out, *(["--before", before] if a.before and os.path.exists(before) else []))
    info, report = json.load(open(f"{out}/{name}.json")), json.load(open(f"{out}/review/report.json"))
    got = {q["check"]: q["value"] for q in report}
    row = {k: got[k] for k in WATCH if k in got}
    row["seconds"] = info["seconds"]
    for k in ("slide_mm", "sink_mm", "poke_percent", "tear_mm"):
        row[f"worst_{k}"] = max(m[k] for m in info["moves"].values())
    row["failed"] = sum(not q["ok"] and "accepted" not in q for q in report)
    print(f"{name}: built and checked in {time.time() - t:.0f}s, {row['failed']} failed", flush=True)
    return name, row


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out")
    p.add_argument("--pictures", default=f"{STORE}/pictures")
    p.add_argument("--before")
    p.add_argument("--only")
    p.add_argument("--quick", action="store_true")
    p.add_argument("--accept", metavar="VERSION")
    a = p.parse_args()
    every = sorted(os.listdir(f"{SKILL}/characters"))
    names = a.only.split(",") if a.only else [n for n in every if os.path.isdir(f"{a.pictures}/{n}")]
    if not a.only and len(names) < len(every):
        print("no pictures in the benchmark, so not built:", ", ".join(sorted(set(every) - set(names))))
    script("weapons", f"{a.out}/weapons")
    with ThreadPoolExecutor(2) as pool:
        new = dict(pool.map(lambda n: one(n, a), names))
    known = json.load(open(f"{HERE}/results.json"))
    old, worse = known["characters"], 0
    for n, row in new.items():
        print(f"\n{n}")
        for k, v in row.items():
            was = old.get(n, {}).get(k)
            change = "" if was is None or abs(v - was) <= abs(WATCH[k]) else "better" if (v - was) * WATCH[k] > 0 else "WORSE"
            worse += change == "WORSE"
            print(f"  {k:20} {'-' if was is None else was:>9} {v:>9}  {change}")
    if a.accept:
        old.update(new)
        json.dump({"version": a.accept, "characters": old}, open(f"{HERE}/results.json", "w"), indent=1)
    print(f"\n{worse} numbers got worse than version {known['version']}. Now look at every sheet in */review: numbers do not see ugly.")
    sys.exit(bool(worse))


if __name__ == "__main__":
    main()

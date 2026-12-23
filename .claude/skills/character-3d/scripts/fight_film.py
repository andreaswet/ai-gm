"""A short staged fight in a lit place: the test that matters, several characters moving together.

python fight_film.py storyboard.json out.mp4 [--built <folder>] [--place scene.glb] [--style x.json] [--still 3.2,5] [--fps 30]

storyboard: {"place": glb, "hide": [name starts], "seconds": 12, "lamps": [...],
  "stops": [[second, how long]],                      a short freeze when a blow lands
  "cameras": [[from second, {fight_camera settings}]],
  "actors": [{"built": folder, "held": "sword", "acts": [[second, move, {"at": [x, z], "yaw": degrees, "to": [x, z]}]]}]}
Paths in it start from --built, or else from where the storyboard lies. Weapons are taken from the folder "weapons"
beside the character's folder. See benchmarks/fight.json.
The first act and the first camera start at 0. A move that ends hands over to "guard", or to the one named in "then".
"to" walks or runs there at the speed the move was made for; "face" is the way to look afterwards.
"""

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from c3d.photo import fight_camera, shoot, style_file  # noqa: E402
from review import bend, film  # noqa: E402

FADE = 0.16  # seconds in which one move melts into the next


class Actor:
    def __init__(self, a, base):
        folder = os.path.join(base, a["built"])
        name = os.path.basename(os.path.normpath(folder))
        self.info = json.load(open(f"{folder}/{name}.json"))
        self.path = os.path.abspath(f"{folder}/{name}.glb")
        self.held = {("LeftGrip" if a["held"] == "bow" else "RightGrip"): os.path.abspath(f"{folder}/../weapons/{a['held']}.glb")}
        self.line = self.plan(a["acts"])

    def plan(self, acts):
        """Fill the gaps: every move gets a place and a turn, and is followed by guard."""
        line, at, yaw = [], [0, 0], 0
        for i, (t, clip, *more) in enumerate(acts):
            o = more[0] if more else {}
            at, yaw = o.get("at", at), o.get("yaw", yaw)
            m = self.info["moves"][clip]
            step = dict(t=t, clip=clip, at=at, yaw=yaw, to=None)
            line.append(step)
            end = t + m["seconds"]
            after = acts[i + 1][0] if i + 1 < len(acts) else 1e9
            way = yaw + m["turns"]  # the figure takes over the turn as the move fades out
            if m["turns"] and end > after:
                raise SystemExit(f"{clip} at {t} s needs {m['seconds']} s before the next move")
            if "to" in o:
                there = o["to"]
                way = math.degrees(math.atan2(there[0] - at[0], there[1] - at[1]))
                end = t + math.dist(at, there) / m["metres_per_second"]
                if end > after:  # the next move cuts the walk short, and starts from where the feet are
                    k = (after - t) / (end - t)
                    there, end = [a + (b - a) * k for a, b in zip(at, there)], after
                step.update(to=there, end=end, yaw=way)
                at = there
            yaw = o.get("face", way)
            if end < after and (not m["loop"] and clip != "die" or "to" in o):
                line.append(dict(t=end, clip=o.get("then", "guard"), at=at, yaw=yaw, to=None))
        return line

    def moment(self, clip, t):
        m = self.info["moves"][clip]
        return t % m["seconds"] if m["loop"] else min(t, m["seconds"] - 0.001)

    def state(self, t):
        i = max(k for k, s in enumerate(self.line) if s["t"] <= t + 1e-6)
        s = self.line[i]
        now = self.moment(s["clip"], t - s["t"])
        out = dict(clip=s["clip"], time=now, yaw=s["yaw"], morphs={"drawn": bend(now) if s["clip"] == "shoot" else 0})
        at = s["at"]
        if s["to"]:
            k = min((t - s["t"]) / max(s["end"] - s["t"], 1e-6), 1)
            at = [at[0] + (s["to"][0] - at[0]) * k, at[1] + (s["to"][1] - at[1]) * k]
        out["at"] = [at[0], 0, at[1]]
        if i and t - s["t"] < FADE:
            p, k = self.line[i - 1], (t - s["t"]) / FADE
            out["from"] = dict(clip=p["clip"], time=self.moment(p["clip"], t - p["t"]), done=k)
            turn = (s["yaw"] - p["yaw"] + 180) % 360 - 180
            out["yaw"] = p["yaw"] + turn * k
        return out


def main(argv):
    opt = lambda k, d=None: argv[argv.index(k) + 1] if k in argv else d
    board = json.load(open(argv[0]))
    base = os.path.abspath(opt("--built", os.path.dirname(os.path.abspath(argv[0]))))
    fps = int(opt("--fps", 30))
    actors = [Actor(a, base) for a in board["actors"]]
    look = json.load(open(opt("--style", style_file(actors[0].info["style"]))))
    raw = os.path.splitext(os.path.abspath(argv[1]))[0] + "_frames"
    os.makedirs(raw, exist_ok=True)
    size = tuple(board.get("size", (1280, 720)))
    if "--still" in argv:
        times, fps = [float(x) for x in opt("--still").split(",")], 0
    else:
        times, t, stops = [], 0.0, sorted(board.get("stops", []))
        while t < board["seconds"]:
            times.append(t)
            if stops and t >= stops[0][0]:
                times += [t] * round(stops.pop(0)[1] * fps)
            t += 1 / fps
    cams = []
    for i, t in enumerate(times):
        view = [c for s, c in board["cameras"] if s <= t + 1e-6][-1]
        cams.append(fight_camera(f"{raw}/{i:04d}.jpg", size=size, states=[a.state(t) for a in actors], **view))
    scene = dict(
        style=look["shader"],
        **look["light"],
        place=os.path.abspath(opt("--place", os.path.join(base, board["place"]))),
        hide=board.get("hide", []),
        floor=False,
        shadow_distance=60.0,
        lamps=board.get("lamps", []),
        ambient_energy=board.get("ambient_energy", 0.6),
    )
    scene["models"] = [dict(path=a.path, held=a.held) for a in actors]
    shoot([dict(scene, cameras=cams)], timeout=3000)
    if fps:
        film([c["out"] for c in cams], argv[1], fps)


if __name__ == "__main__":
    main(sys.argv[1:])

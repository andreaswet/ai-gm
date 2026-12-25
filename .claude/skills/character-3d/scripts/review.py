"""Photographs and measures a finished character, inside Godot.

python review.py <built folder> [--style config/styles/x.json] [--place scene.glb] [--held sword] [--films] [--before old.glb]

The weapon is the one the recipe names, read from <built folder>/../weapons (see weapons.py).

Writes to <built folder>/review: views.jpg, close.jpg, compare.jpg, moves.jpg, fight.jpg, films, and
report.json with a pass or fail for every limit in config/budgets.json. Numbers only catch what
numbers can: look at every sheet yourself before calling a model good.
"""

import glob
import json
import os
import struct
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from c3d.photo import camera, fight_camera, sheet, shoot, style_file  # noqa: E402

SHOW = {  # the moments that tell most about each move
    "idle": (0, 1.4),
    "guard": (0, 1.8),
    "walk": (0.0, 0.27, 0.53, 0.80),
    "run": (0.0, 0.17, 0.34, 0.51),
    "turn_left": (0.12, 0.3, 0.5, 0.7),
    "attack": (0.18, 0.30, 0.40, 0.62),
    "heavy_attack": (0.8, 0.98, 1.05, 1.3),
    "shoot": (0.3, 0.93, 1.0, 1.4),
    "cast": (0.3, 0.58, 0.8, 1.2),
    "hit": (0.16, 0.24, 0.5, 0.8),
    "die": (0.2, 0.5, 0.85, 2.2),
}


def bend(t):
    """How far the bow is drawn at each moment of "shoot"."""
    return 0.0 if t < 0.28 or t > 0.955 else min(1.0, (t - 0.28) / 0.34)


class Review:
    def __init__(self, folder, style, place=None, held=None):
        self.folder, self.name = folder, os.path.basename(os.path.normpath(folder))
        self.info = json.load(open(f"{folder}/{self.name}.json"))
        self.glb = os.path.abspath(f"{folder}/{self.name}.glb")
        self.out = os.path.abspath(f"{folder}/review")
        os.makedirs(self.out + "/raw", exist_ok=True)
        look = json.load(open(style or style_file(self.info["style"])))
        self.scene = dict(style=look["shader"], **look["light"])
        self.weapons = os.path.join(folder, "..", "weapons")
        self.held, self.place = held or self.info["held"], place and os.path.abspath(place)
        self.h = self.info["height"]

    def raw(self, n):
        return f"{self.out}/raw/{n}.jpg"

    def model(self, move=None, **k):
        w = lambda n: os.path.abspath(f"{self.weapons}/{n}.glb")
        held = {} if move is None else {"LeftGrip": w("bow")} if move == "shoot" else {"RightGrip": w(self.held)}
        return dict(path=self.glb, held=held, **k)

    def views(self):
        h, c = self.h, []
        names = ["front", "front left", "left", "back left", "back", "back right", "right", "front right"]
        for i in range(8):
            c.append(camera(self.raw(f"v{i}"), i * 45, (0, h * 0.5, 0), h * 1.10, (560, 860), up=4))
        shoot([dict(self.scene, models=[self.model()], cameras=c)])
        sheet([[q["out"] for q in c[:4]], [q["out"] for q in c[4:]]], f"{self.out}/views.jpg", labels=[names[:4], names[4:]], width=1800)

    def close(self):
        x, y, z = self.info["head"]
        head = (x, z + self.h * 0.055, -y)
        hx, hy, hz = self.info["hand"]
        hand, s = (hx, hz - self.h * 0.03, -hy), self.h * 0.30
        c = [camera(self.raw(f"c{i}"), a, head, s, (720, 720), up=u) for i, (a, u) in enumerate(((0, 2), (40, 6), (90, 2), (180, 4), (-40, 25)))]
        c.append(camera(self.raw("c5"), 60, hand, self.h * 0.16, (720, 720), up=5))
        c.append(camera(self.raw("c6"), 30, (0, self.h * 0.10, 0), self.h * 0.30, (720, 720), up=18))
        c.append(camera(self.raw("c7"), 20, (0, self.h * 0.5, 0), self.h * 0.42, (720, 720), up=5))
        faces = []
        for i, m in enumerate(({"blink": 1}, {"smile": 1}, {"angry": 1}, {"hurt": 1, "surprise": 1, "jaw_open": 1})):
            faces.append(dict(self.scene, models=[self.model(morphs=m)], cameras=[camera(self.raw(f"e{i}"), 15, head, s, (720, 720), up=4)]))
        shoot([dict(self.scene, models=[self.model()], cameras=c)] + faces)
        sheet(
            [[self.raw(f"c{i}") for i in range(4)], [self.raw(f"c{i}") for i in range(4, 8)], [self.raw(f"e{i}") for i in range(4)]],
            f"{self.out}/close.jpg",
            labels=[[None] * 4, [None] * 4, ["blink", "smile", "angry", "hurt"]],
            width=2000,
        )

    def holes(self):
        """Pictures with the outside of the model blue and the inside pink: how much pink shows in the worst one, with the mouth closed and open."""
        x, y, z = self.info["head"]
        head, jobs = (x, z + self.h * 0.055, -y), []
        for i, m in enumerate(({}, {"hurt": 1, "surprise": 1, "jaw_open": 1})):
            c = [camera(self.raw(f"h{i}{k}{a}"), a * 30, head, self.h * 0.30, (640, 640), up=u) for k, u in enumerate((0, 35)) for a in range(12)]
            c += [camera(self.raw(f"h{i}2{a}"), a * 30, (0, self.h * 0.5, 0), self.h * 1.1, (640, 960), up=5) for a in range(12)] if i == 0 else []
            jobs.append(dict(holes=True, floor=False, background=[0, 0, 0], models=[self.model(morphs=m)], cameras=c))
        shoot(jobs)
        seen = []
        for q in [q["out"] for j in jobs for q in j["cameras"]]:
            a = np.asarray(Image.open(q)).astype(int)
            pink = ndimage.binary_opening((a[..., 0] > 128) & (a[..., 2] > 128))  # single points along edges do not count
            seen.append((float(100 * pink.sum() / max((a[..., 2] > 128).sum(), 1)), q))
        worst = [round(max(v for v, q in seen if f"/h{i}" in q), 3) for i in (0, 1)]
        seen.sort(reverse=True)
        sheet([[q for _, q in seen[:4]]], f"{self.out}/holes.jpg", labels=[[f"{v:.2f} %" for v, _ in seen[:4]]], width=1600)
        return worst

    def compare(self, before=None):
        """The picture next to the model from the same side at the same size, and what differs."""
        p, got = self.info.get("picture"), {}
        rows = []
        folder = self.info["pictures"]
        if p:
            for side, yaw in (("front", 0), ("back", 180)):
                pic = Image.open(f"{folder}/{side}.png").convert("RGBA")
                m = self.info["scale"] / p["scale"]  # metres per picture point
                at = ((pic.width / 2 - p["centre"]) * m * (1 if side == "front" else -1), (p["ground"] - pic.height / 2) * m, 0)
                f = f"{self.out}/raw/cut_{side}.png"
                shoot([dict(self.scene, cut_out=True, floor=False, models=[self.model()], cameras=[camera(f, yaw, at, pic.height * m, pic.size, up=0)])])
                mine = Image.open(f).convert("RGBA")
                a, b = np.asarray(pic)[..., 3] > 128, np.asarray(mine)[..., 3] > 128
                got[f"outline_{side}"] = round(float((a & b).sum() / (a | b).sum()), 3)
                small = [np.asarray(i.convert("RGB").resize((i.width // 24, i.height // 24), Image.BOX), float) for i in (pic, mine)]
                both = np.asarray(Image.fromarray(((a & b) * 255).astype(np.uint8)).resize((pic.width // 24, pic.height // 24), Image.BOX)) > 240
                got[f"colour_{side}"] = round(float(difference(*small)[both].mean()), 1)
                over = np.full((*a.shape, 3), 235, np.uint8)
                over[a & b], over[a & ~b], over[~a & b] = (150, 150, 150), (40, 90, 220), (230, 80, 40)
                flat = lambda i: Image.alpha_composite(Image.new("RGBA", i.size, (158, 168, 178, 255)), i).convert("RGB")
                rows.append([flat(pic), flat(mine), Image.fromarray(over)])
            rows = [rows[0] + rows[1]]
            labels = [["picture", "model", "difference"] * 2]
        else:
            pic = Image.open(f"{folder}/front.png").convert("RGBA")
            pic = Image.alpha_composite(Image.new("RGBA", pic.size, (158, 168, 178, 255)), pic).convert("RGB")
            w = self.info["face_view"]
            x, y, z = w["at"]
            c = [
                camera(self.raw("p0"), w["yaw"], (x, z, -y), w["span"], (900, 900), up=w["up"]),
                camera(self.raw("p1"), w["yaw"] / 2, (0, self.h * 0.72, 0), self.h * 0.62, (900, int(900 * pic.height / pic.width)), up=-2),
            ]
            shoot([dict(self.scene, models=[self.model()], cameras=c)])
            face = Image.open(self.raw("p0")).rotate(w["roll"], Image.BICUBIC, fillcolor=(158, 168, 178))
            whole = pic.resize((900, int(900 * pic.height / pic.width)))
            box = [int(q) for q in w["box"]]
            near = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), (158, 168, 178))
            near.paste(pic, (-box[0], -box[1]))  # the box may reach past the edge of the picture
            rows, labels = [[near.resize((900, 900)), face, whole.resize((900, whole.height)), self.raw("p1")]], [["picture", "model", "picture", "model"]]
        if before:
            c = [camera(self.raw(f"o{i}"), a, (0, self.h * 0.5, 0), self.h * 1.1, (560, 860), up=4) for i, a in enumerate((0, 40, 180))]
            shoot([dict(self.scene, models=[dict(path=os.path.abspath(before))], cameras=c)])
            sheet([[q["out"] for q in c] + [self.raw(i) for i in ("v0", "v1", "v4")]], f"{self.out}/before_after.jpg", labels=[["before"] * 3 + ["after"] * 3], width=2000)
        sheet(rows, f"{self.out}/compare.jpg", labels=labels, width=2000)
        return got

    def moves(self):
        jobs, rows, names = [], [], []
        for clip, times in SHOW.items():
            if clip not in self.info["moves"]:
                continue
            c = []
            for i, t in enumerate(times):
                q = camera(self.raw(f"m_{clip}{i}"), 60 if clip in ("walk", "run") else 40, (0, self.h * 0.5, 0), self.h * 1.35, (440, 440), up=14, clip=clip, time=t)
                q["morphs"] = {"drawn": bend(t)} if clip == "shoot" else {}
                c.append(q)
            jobs.append(dict(self.scene, models=[self.model(clip)], cameras=c))
            rows += [q["out"] for q in c]
            names += [clip.replace("_", " ") if i == 0 else None for i in range(len(c))]
        shoot(jobs)
        n = 8
        rows += [Image.new("RGB", (440, 440), (38, 40, 44))] * (-len(rows) % n)
        names += [None] * (-len(names) % n)
        sheet([rows[i : i + n] for i in range(0, len(rows), n)], f"{self.out}/moves.jpg", labels=[names[i : i + n] for i in range(0, len(names), n)], width=2000)

    def fight(self):
        """The way players see it: from the fight camera, among others, in a real place."""
        spots = [
            ("guard", 0, (0.0, 0.0), 35),
            ("attack", 0.40, (-1.7, 0.7), 80),
            ("hit", 0.24, (-0.35, 0.75), -100),
            ("walk", 0.3, (1.6, -0.6), 200),
            ("cast", 0.8, (1.5, 1.2), -20),
            ("idle", 0.0, (-1.8, -1.0), 10),
        ]
        models = [self.model(c, clip=c, time=t, pos=[x, 0, z], yaw=y) for c, t, (x, z), y in spots]
        scene = dict(self.scene, models=models, shadow_distance=60.0)
        if self.place:
            scene.update(place=self.place, floor=False)
        c = [fight_camera(self.raw("fight"), size=(1600, 900)), fight_camera(self.raw("fight_near"), distance=13.0, size=(1600, 900))]
        shoot([dict(scene, cameras=c)])
        sheet([[self.raw("fight"), self.raw("fight_near")]], f"{self.out}/fight.jpg", labels=[["fight camera", "zoomed in"]], width=2400)

    def films(self, fps=30):
        h = self.h
        c = [dict(camera(self.raw(f"t{i:03d}"), i * 5, (0, h * 0.5, 0), h * 1.12, (720, 900), up=6)) for i in range(72)]
        shoot([dict(self.scene, models=[self.model()], cameras=c)])
        film([q["out"] for q in c], f"{self.out}/turntable.mp4", 24)
        frames, jobs, k = [], [], 0
        for clip, m in self.info["moves"].items():
            times = np.arange(0, m["seconds"] * (3 if m["loop"] and m["seconds"] < 2 else 1), 1 / fps)
            c = []
            for t in times:
                t = float(t % m["seconds"]) if m["loop"] else float(t)
                q = camera(self.raw(f"f{k:04d}"), 40, (0, h * 0.5, 0), h * 1.4, (720, 720), up=14, clip=clip, time=t)
                q["morphs"] = {"drawn": bend(t)} if clip == "shoot" else {}
                c.append(q)
                k += 1
            frames += [(q["out"], clip) for q in c]
            jobs.append(dict(self.scene, models=[self.model(clip)], cameras=c))
        shoot(jobs, timeout=1500)
        for f, clip in frames:
            im = Image.open(f)
            ImageDraw.Draw(im).text((18, 14), clip.replace("_", " "), fill=(25, 28, 32), font_size=26)
            im.save(f, quality=92)
        film([f for f, _ in frames], f"{self.out}/moves.mp4", fps)

    def report(self, seen):
        limit, i = json.load(open(os.path.join(HERE, "..", "config", "budgets.json"))), self.info
        limit.update(limit.get(i.get("size"), {}))  # the painted way has other sizes, and its copy for browsers too
        doc = json.loads((lambda b: b[20 : 20 + struct.unpack("<I", b[12:16])[0]])(open(self.glb, "rb").read()))
        size = max(Image.open(f).width for f in glob.glob(f"{self.folder}/{self.name}*_colour.png"))
        rows = [
            ("triangles", i["triangles"], "<=", limit["triangles"]),
            ("bones", i["bones"], "<=", limit["bones"]),
            ("materials", len(doc["materials"]), "<=", limit["materials"]),
            ("texture", size, "<=", limit["texture"]),
            ("texture_fill", round(i["texture_fill"], 2), ">=", limit["texture_fill"]),
            ("megabytes", round(os.path.getsize(self.glb) / 1e6, 1), "<=", limit["megabytes"]),
        ]
        rows += [(k, v, ">=" if k.startswith("outline") else "<=", limit["outline_match" if k.startswith("outline") else "colour_miss"]) for k, v in seen.items()]
        rows += [(n, v, "<=", limit[k]) for n, v, k in zip(("holes, %", "holes with the mouth open, %"), self.pink, ("holes_percent", "holes_percent_mouth"))]
        if "face_miss" in i:
            rows.append(("face_miss", i["face_miss"], "<=", limit["face_miss"]))
        for n, m in i["moves"].items():
            step = m["metres_per_second"] * 1000 / 30
            slide = limit["slide_mm_falling"] if n == "die" else max(limit["slide_mm"], round(step * limit["slide_share_walking"], 1))
            rows.append((f"{n}: feet slide, mm", m["slide_mm"], "<=", slide))
            rows.append((f"{n}: into the ground, mm", m["sink_mm"], "<=", limit["sink_mm"]))
            rows.append((f"{n}: through cloth, %", m["poke_percent"], "<=", limit["poke_percent"]))
            rows.append((f"{n}: torn, mm ({m['tear_in']})", m["tear_mm"], "<=", limit["tear_mm"]))
        out = [dict(check=a, value=b, limit=f"{c} {d}", ok=bool(b <= d if c == "<=" else b >= d)) for a, b, c, d in rows]
        for q in out:  # what a recipe says is meant to differ, with its reason
            if not q["ok"] and q["check"] in i.get("accept", {}):
                q["accepted"] = i["accept"][q["check"]]
        json.dump(out, open(f"{self.out}/report.json", "w"), indent=1)
        bad = [r for r in out if not r["ok"]]
        print(f"{self.name}: {len(out) - len(bad)} of {len(out)} checks passed")
        for r in bad:
            print("  accepted" if "accepted" in r else "  FAILED", r["check"], r["value"], "wanted", r["limit"], r.get("accepted", ""))


def difference(a, b):
    """Colour difference as the eye sees it (CIE76), with light and dark counting half."""
    from skimage.color import rgb2lab

    d = rgb2lab(a / 255) - rgb2lab(b / 255)
    return np.sqrt((0.5 * d[..., 0]) ** 2 + d[..., 1] ** 2 + d[..., 2] ** 2)


def film(frames, out, fps):
    w, h = Image.open(frames[0]).size
    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{w}x{h}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        out,
    ]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(Image.open(f).convert("RGB").tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError(f"could not write {out}")


def main(argv):
    opt = lambda k, d=None: argv[argv.index(k) + 1] if k in argv else d
    r = Review(argv[0], opt("--style"), opt("--place"), opt("--held"))
    r.views()
    r.close()
    r.pink = r.holes()
    seen = r.compare(opt("--before"))
    r.moves()
    r.fight()
    if "--films" in argv:
        r.films()
    r.report(seen)


if __name__ == "__main__":
    main(sys.argv[1:])

"""Puts a finished character beside its pictures, whole and place by place at the same size, and compares the colours.

python compare.py <built folder> [--with old.glb] [--moods]

The recipe says where the pictures and the places are: fig.notes["picture"] = dict(centre, ground, scale,
side=(column of the middle of the body, yaw), heads={picture: (column of the middle, row of the ground, points to the metre, yaw)},
places={name: (picture, column, row, half width)}). human.head_pages() gives "heads" for a traced face.

Writes to <built folder>/review: sheet.jpg and heads.jpg (the pictures over the model), places.jpg (each place, picture above model),
versions.jpg (--with: picture, older model, this one) and moods.jpg (--moods: the lights of the style file), and prints
for each place the colour that the paint would have to be multiplied with. Pictures are often lit evenly from all sides, so
a model comes out lighter in front and darker behind. Aim for the middle of both, nearer to the front.
"""

import json
import math
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from c3d.photo import camera, sheet, shoot, style_file  # noqa: E402

BACK = (158, 168, 178)


class Compare:
    def __init__(self, folder):
        self.name = os.path.basename(os.path.normpath(folder))
        self.info = json.load(open(f"{folder}/{self.name}.json"))
        self.glb, self.out = os.path.abspath(f"{folder}/{self.name}.glb"), os.path.abspath(f"{folder}/review")
        os.makedirs(self.out + "/raw", exist_ok=True)
        self.look = json.load(open(style_file(self.info["style"])))
        self.p = self.info["picture"]
        side = self.p.get("side", (self.p["centre"], -90))
        size = (self.p["ground"], self.p["scale"])
        self.view = {"front": (self.p["centre"], *size, 0), "side": (side[0], *size, side[1]), "back": (self.p["centre"], *size, 180)}
        self.whole_views, self.head_views = list(self.view), list(self.p.get("heads", {}))
        self.view |= {k: tuple(v) for k, v in self.p.get("heads", {}).items()}
        self.pics = {}
        for v in self.view:
            f = f"{self.info['pictures']}/{v}.png"
            if os.path.exists(f):
                p = Image.open(f).convert("RGBA")
                self.pics[v] = Image.alpha_composite(Image.new("RGBA", p.size, (*BACK, 255)), p).convert("RGB")

    def cut(self, view, column, row, wide, high, size):
        """A part of a picture. wide and high: half its size, in picture points."""
        page = Image.new("RGB", (round(2 * wide), round(2 * high)), BACK)
        page.paste(self.pics[view], (round(wide - column), round(high - row)))
        return page.resize(size, Image.LANCZOS)

    def camera(self, out, view, column, row, high, size):
        """The camera that sees the model the way cut() shows the picture."""
        middle, ground, scale, yaw = self.view[view]
        m = self.info["scale"] / scale
        u, a = (column - middle) * m, math.radians(yaw)
        return camera(f"{self.out}/raw/{out}.jpg", yaw, (u * math.cos(a), (ground - row) * m, -u * math.sin(a)), 2 * high * m, [2 * q for q in size], up=0)

    def shots(self, spots, size, tag, glb=None):
        cams = [self.camera(f"{tag}{i}", v, x, y, high, size) for i, (v, x, y, _, high) in enumerate(spots)]
        shoot([dict(style=self.look["shader"], **self.look["light"], floor=False, models=[dict(path=glb or self.glb)], cameras=cams)])
        return [Image.open(c["out"]).convert("RGB").resize(size, Image.LANCZOS) for c in cams]

    def whole(self):
        spots = [(v, self.view[v][0], self.p["ground"] - 0.485 * self.pics[v].height, 0.36 * self.pics[v].height, 0.52 * self.pics[v].height) for v in self.whole_views if v in self.pics]
        size = (720, round(720 * 0.52 / 0.36))
        sheet([[self.cut(*s, size) for s in spots], self.shots(spots, size, "w")], f"{self.out}/sheet.jpg")

    def heads(self, n=760):
        spots = [(v, self.pics[v].width / 2, self.pics[v].height / 2, self.pics[v].width / 2, self.pics[v].width / 2) for v in self.head_views if v in self.pics]
        if spots:
            sheet([[self.cut(*s, (n, n)) for s in spots], self.shots(spots, (n, n), "f")], f"{self.out}/heads.jpg")

    def versions(self, old):
        n = round(0.485 * self.pics["front"].height)
        spots = [(v, self.view[v][0], self.p["ground"] - n, 0.36 * n / 0.485, 0.52 * n / 0.485) for v in self.whole_views if v in self.pics]
        size = (560, round(560 * 0.52 / 0.36))
        rows = [[self.cut(*s, size) for s in spots], self.shots(spots, size, "o", os.path.abspath(old)), self.shots(spots, size, "n")]
        sheet([[r[i] for r in rows] for i in range(len(spots))], f"{self.out}/versions.jpg", labels=[["picture", "before", "after"]] + [[None] * 3] * (len(spots) - 1))

    def places(self, n=460, across=4):
        names = [k for k, q in self.p.get("places", {}).items() if q[0] in self.pics]
        if not names:
            return
        spots = [(*self.p["places"][k][:3], self.p["places"][k][3], self.p["places"][k][3]) for k in names]
        pic, mine = [self.cut(*s, (n, n)) for s in spots], self.shots(spots, (n, n), "p")
        print(f"{'place':14s} {'picture':15s} {'model':15s} multiply by      uneven: picture, model")
        for k, a, b in zip(names, pic, mine):
            a, b = (np.asarray(q, float)[n // 3 : -n // 3, n // 3 : -n // 3].reshape(-1, 3) for q in (a, b))
            c, d = np.median(a, 0), np.median(b, 0)
            print(f"{k:14s} {np.round(c).astype(int)!s:15s} {np.round(d).astype(int)!s:15s} {np.round(linear(c) / linear(d), 2)!s:16s} {a.mean(1).std():.1f} {b.mean(1).std():.1f}")
        empty = [Image.new("RGB", (n, n), (38, 40, 44))] * (-len(names) % across)
        pic, mine, tags = pic + empty, mine + empty, names + [None] * len(empty)
        rows = [r for i in range(0, len(pic), across) for r in (pic[i : i + across], mine[i : i + across])]
        sheet(rows, f"{self.out}/places.jpg", labels=[t for i in range(0, len(pic), across) for t in (tags[i : i + across], [None] * across)])

    def moods(self):
        """The same figure in every light of the style file."""
        h, (x, y, z), rows, tags = self.info["height"], self.info["head"], [], []
        jobs = []
        for i, (name, light) in enumerate(self.look.get("moods", {}).items()):
            c = [
                camera(f"{self.out}/raw/l{i}{k}.jpg", yaw, look, span, (620, 1000) if k < 2 else (1000, 1000), up=8)
                for k, (yaw, look, span) in enumerate(((-25, (0, h * 0.5, 0), h * 1.12), (150, (0, h * 0.5, 0), h * 1.12), (-25, (x, z + h * 0.045, -y), h * 0.24)))
            ]
            jobs.append(dict(dict(style=self.look["shader"], floor_colour=[0.36, 0.34, 0.32], models=[dict(path=self.glb)], cameras=c), **light))
            rows.append([q["out"] for q in c])
            tags.append([name, None, None])
        if jobs:
            shoot(jobs)
            sheet(rows, f"{self.out}/moods.jpg", labels=tags, width=1800)


def linear(c):
    c = np.maximum(np.asarray(c, float), 1) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def main(argv):
    c = Compare(argv[0])
    c.whole()
    c.heads()
    c.places()
    if "--with" in argv:
        c.versions(argv[argv.index("--with") + 1])
    if "--moods" in argv:
        c.moods()


if __name__ == "__main__":
    main(sys.argv[1:])

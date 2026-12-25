"""Weapons as separate models: python weapons.py <output folder> [style.json] [--light] [hilt=0.125] [name ...]

Each one has its origin where the hand closes round it, points along +Z and has its edge towards -Y,
so it drops into the LeftGrip or RightGrip socket of any character without adjustment.
Without names it makes the flat coloured ones. Those of c3d/arms.py are painted: cutlass, pistol, boarding_axe, knife.
--light: small ones for web browsers.
hilt: how long the hilt of a sword or cutlass is, in metres. A big hand needs more; the report of a character says how much ("hilt").
"""

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from c3d import arms, figure  # noqa: E402
from c3d.paint import Flat, Over, edge, signed  # noqa: E402
from c3d.shapes import ellipsoid, facing, grid_faces, surface, tube, vec  # noqa: E402

COLOURS = {"steel": "#c9ccd0", "steel_dark": "#8e939b", "gold": "#d08f3e", "leather": "#5a3526", "wood": "#7a5233", "wood_dark": "#54351f", "string": "#e6d6b8", "fletch": "#b43626", "cord": "#a07a50"}


def blade(length, wide, thick, point, base=0.0, curve_back=0.0):
    """A blade with a flat diamond section: rows of eight points from hilt to tip."""
    g = []
    ts = [1 - point, 1 - point * 0.55, 1 - point * 0.22, 1]
    ts = sorted(ts + [t for t in (0, 0.12, 0.3, 0.5, 0.7) if min(abs(t - q) for q in ts) > 0.02])
    for t in ts:
        k = 1.0 if t <= 1 - point else math.sqrt(max((1 - t) / point, 0)) * 0.9 + 0.1 * (1 - t) / point
        w, h = wide * (1 - 0.16 * t) * max(k, 0.02), thick * (1 - 0.35 * t) * max(k, 0.10)
        c = vec(0, curve_back * t * t, base + length * t)
        for x, y in ((0, -1), (0.55, -0.62), (1, 0), (0.55, 0.62), (0, 1), (-0.55, 0.62), (-1, 0), (-0.55, -0.62)):
            g.append(c + vec(x * h, y * w, 0))
    v = np.array(g)
    f = np.concatenate([grid_faces(len(ts), 8, closed=True), [[3, 2, 1, 0], [7, 4, 3, 0], [7, 6, 5, 4]]])  # and the lower end shut
    return v, facing(v, f, (0, curve_back * 0.3, base + length / 2))


def sword(fig, c, length=0.78, wide=0.026, grip=0.105, guard=0.105, name="sword"):
    v, f = blade(length, wide, 0.0065, 0.13, base=grip * 0.5 + 0.012)
    fuller = lambda q, n: edge(0.0065 - np.abs(q[:, 1]), 0.001) * (q[:, 2] < length * 0.62)
    fig.add("blade", v, f, Over(Flat(c["steel"]), (fuller, Flat(c["steel_dark"]))), metal=1.0, rough=0.3, sharp=20, density=1.6)
    z = np.linspace(-grip * 0.5, grip * 0.5, 9)
    r = 0.0135 + 0.0022 * np.cos(np.linspace(-1.3, 1.3, 9)) + 0.0010 * (np.arange(9) % 2)
    fig.add("grip", *tube(np.c_[0 * z, 0 * z, z], np.c_[r * 0.85, r], 10, up=(0, 1, 0)), Flat(c["leather"]))
    y = np.linspace(-guard, guard, 11)
    up = 0.10 * y**2 / guard
    r = 0.0095 + 0.004 * (np.abs(y) > guard * 0.85) + 0.002 * (np.abs(y) < guard * 0.12)
    fig.add("guard", *tube(np.c_[0 * y, y, grip * 0.5 + 0.004 + up], np.c_[r, r], 8, up=(0, 0, 1)), Flat(c["gold"]), metal=1.0, rough=0.4)
    p = vec(0, 0, -grip * 0.5 - 0.018)
    fig.add("pommel", *surface(lambda q: ellipsoid(q, p, (0.019, 0.022, 0.020)), p - 0.027, p + 0.027, 0.0055), Flat(c["gold"]), tris=220, metal=1.0, rough=0.4)


def short_sword(fig, c):
    sword(fig, c, length=0.46, wide=0.029, grip=0.092, guard=0.066)


def spear(fig, c, length=2.05, hold=0.62):
    """Held a third of the way up: `hold` is the length of shaft behind the rear hand."""
    z = np.linspace(-hold, length - hold - 0.26, 12)
    r = np.full(12, 0.0145) + 0.0012 * np.sin(np.arange(12) * 2.1)
    fig.add("shaft", *tube(np.c_[0.002 * np.sin(z * 5), 0 * z, z], np.c_[r, r], 8, up=(0, 1, 0)), Flat(c["wood"]))
    top = length - hold - 0.27
    v, f = blade(0.27, 0.036, 0.0085, 0.80, base=top)
    fig.add("head", v, f, Flat(c["steel"]), metal=1.0, rough=0.3, sharp=20, density=1.4)
    q = np.linspace(top - 0.10, top + 0.015, 6)
    fig.add("socket", *tube(np.c_[0 * q, 0 * q, q], np.c_[[0.019, 0.020, 0.0195, 0.019, 0.018, 0.013]] * np.ones((1, 2)), 10, up=(0, 1, 0)), Flat(c["steel_dark"]), metal=1.0, rough=0.45)
    for s in (1, -1):  # the wings of a hunting spear
        y = np.linspace(0, 0.062, 5)
        fig.add("wing", *tube(np.c_[0 * y, s * y, top - 0.045 + 0.30 * y], np.c_[[0.010, 0.009, 0.008, 0.007, 0.003]] * np.ones((1, 2)), 6, up=(0, 0, 1)), Flat(c["steel_dark"]), metal=1.0, rough=0.45)
    for k in range(3):
        q = np.linspace(-0.010, 0.010, 3) + top - 0.125 - 0.024 * k
        fig.add("cord", *tube(np.c_[0 * q, 0 * q, q], np.full((3, 2), 0.0185), 8, up=(0, 1, 0)), Flat(c["cord"]))
    q = np.linspace(-hold - 0.045, -hold + 0.02, 4)
    fig.add("butt", *tube(np.c_[0 * q, 0 * q, q], np.c_[[0.006, 0.016, 0.018, 0.0175]] * np.ones((1, 2)), 8, up=(0, 1, 0)), Flat(c["steel_dark"]), metal=1.0, rough=0.45)


def axe(fig, c, length=0.74, hold=0.13):
    """A one-handed war axe with a bearded blade."""
    top = length - hold
    z = np.linspace(-hold, top + 0.035, 14)
    r = np.interp(z, [-hold, -hold + 0.02, 0, top - 0.1, top + 0.035], [0.019, 0.0165, 0.0150, 0.0150, 0.0140])
    grip = lambda q, n: edge(0.075 - np.abs(q[:, 2] + 0.01), 0.001)
    fig.add("haft", *tube(np.c_[0 * z, 0.012 * np.sin((z + hold) / length * 3.1), z], np.c_[r * 0.85, r * 1.15], 10, up=(1, 0, 0)), Over(Flat(c["wood"]), (grip, Flat(c["leather"]))))
    outline = [
        (0.034, top - 0.034),
        (0.034, top + 0.026),
        (-0.020, top + 0.030),
        (-0.075, top + 0.040),
        (-0.142, top + 0.085),
        (-0.163, top + 0.045),
        (-0.172, top - 0.010),
        (-0.170, top - 0.070),
        (-0.150, top - 0.128),
        (-0.105, top - 0.080),
        (-0.060, top - 0.045),
        (-0.020, top - 0.036),
    ]
    head = lambda q: np.maximum(-signed(outline, q[:, 1], q[:, 2]), np.abs(q[:, 0]) - np.interp(q[:, 1], [-0.172, -0.135, -0.03, 0.034], [0.0012, 0.0065, 0.0190, 0.0200]))
    v, f = surface(head, (-0.025, -0.180, top - 0.135), (0.025, 0.042, top + 0.092), 0.0032)
    honed = lambda q, n: edge(-signed([(y * 0.82, top + (h - top) * 0.80) for y, h in outline], q[:, 1], q[:, 2]) - 0.001, 0.0008) * (q[:, 1] < -0.10)
    fig.add("head", v, f, Over(Flat(c["steel_dark"]), (honed, Flat(c["steel"]))), tris=900, metal=1.0, rough=0.35, sharp=24, density=1.6)
    fig.add(
        "butt",
        *tube(np.c_[0 * z[:3], 0 * z[:3], [-hold - 0.012, -hold + 0.002, -hold + 0.016]], np.c_[[0.012, 0.021, 0.0185]] * np.ones((1, 2)), 10, up=(1, 0, 0)),
        Flat(c["gold"]),
        metal=1.0,
        rough=0.4,
    )


def bow(fig, c, tall=1.36, draw=0.46):
    """Held in the left hand, string towards the archer. Shape key "drawn" pulls the string and bends the wood."""
    h = tall / 2
    t = np.linspace(-1, 1, 25)
    line = lambda bend: np.c_[0 * t, 0.17 * np.abs(t) ** 1.9 * (1 + bend) - 0.05 * np.clip(np.abs(t) - 0.82, 0, 1) / 0.18, h * np.sin(t * 1.45) / math.sin(1.45) * (1 - 0.09 * bend * t * t)]
    r = np.interp(np.abs(t), [0, 0.09, 0.12, 0.5, 1], [0.0165, 0.0165, 0.0135, 0.0125, 0.0060])
    v, f = tube(line(0), np.c_[r * 1.15, r * 0.85], 8, up=(1, 0, 0))
    v2, _ = tube(line(0.85), np.c_[r * 1.15, r * 0.85], 8, up=(1, 0, 0))
    grip = lambda q, n: edge(0.060 - np.abs(q[:, 2]), 0.001)
    fig.add("limbs", v, f, Over(Flat(c["wood"]), (grip, Flat(c["leather"]))), morphs={"drawn": v2 - v})
    a, b = line(0)[[1, -2]], line(0.85)[[1, -2]]
    s = np.linspace(0, 1, 9)
    rest = a[0] + (a[1] - a[0]) * s[:, None]
    pull = b[0] + (b[1] - b[0]) * s[:, None]
    pull[:, 1] += (draw + 0.12) * (1 - np.abs(2 * s - 1))
    v, f = tube(rest, np.full((9, 2), 0.0022), 5, up=(1, 0, 0))
    v2, _ = tube(pull, np.full((9, 2), 0.0022), 5, up=(1, 0, 0))
    fig.add("string", v, f, Flat(c["string"]), morphs={"drawn": v2 - v})


def arrow(fig, c, length=0.74):
    """Lies along +Z from the string to the point."""
    z = np.linspace(0, length, 5)
    fig.add("shaft", *tube(np.c_[0 * z, 0 * z, z], np.full((5, 2), 0.0042), 6, up=(0, 1, 0)), Flat(c["wood"]))
    v, f = blade(0.055, 0.011, 0.003, 0.9, base=length)
    fig.add("head", v, f, Flat(c["steel_dark"]), metal=1.0, rough=0.4, sharp=20, density=4)
    for a in (90, 210, 330):
        d = vec(math.cos(math.radians(a)), math.sin(math.radians(a)), 0)
        w = np.cross(d, (0, 0, 1)) * 0.0012
        o = [vec(0, 0, 0.015), d * 0.026 + vec(0, 0, 0.018), d * 0.026 + vec(0, 0, 0.075), vec(0, 0, 0.115)]
        v = np.array([p + w for p in o] + [p - w for p in o])
        fig.add("fletch", v, facing(v, np.array([[0, 1, 2, 3], [7, 6, 5, 4], [0, 4, 5, 1], [1, 5, 6, 2], [2, 6, 7, 3], [3, 7, 4, 0]]), v.mean(0)), Flat(c["fletch"]))


KINDS = {"axe": axe, "sword": sword, "short_sword": short_sword, "spear": spear, "bow": bow, "arrow": arrow}
PAINTED = arms.KINDS  # for settings with painted surfaces and real light
SMALL = {"knife": 1024}  # pages of the short ones: a point then covers as much as on the others


def painted(name, hilt=None):
    fig = figure.Figure(fine=1.5)
    if figure.LIGHT:
        fig.fine = 0.55  # held in a hand a browser shows it a few dozen points long
    fig.lit, fig.dirt, fig.reach = "real", 0.35, 0.005  # small things: ridges and hollows are looked for closer by
    PAINTED[name](fig, **({"hilt": hilt} if hilt and name == "cutlass" else {}))
    return fig


def make(name, out, colours=None, hilt=None):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if name in PAINTED:
        fig = painted(name, hilt)
    else:
        fig = figure.Figure()
        KINDS[name](fig, {**COLOURS, **(colours or {})}, **({"grip": hilt} if hilt and name == "sword" else {}))
    os.makedirs(out, exist_ok=True)
    top = max(p.v[:, 2].max() for p in fig.parts)
    o, scale = figure.assemble(fig, name, top, size=512 if figure.LIGHT or name not in PAINTED else SMALL.get(name, 2048), occlude=name in PAINTED, folder=out)
    names = sorted({m for p in fig.parts for m in p.morphs})
    if names:
        base = np.concatenate([p.v for p in fig.parts])
        o.shape_key_add(name="Basis")
        for n in names:
            o.shape_key_add(name=n).data.foreach_set("co", (base + np.concatenate([p.morphs.get(n, 0 * p.v) for p in fig.parts])).ravel())
    figure.export([o], f"{out}/{name}.glb")
    return fig.triangles


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if x != "--light"]
    figure.LIGHT = "--light" in sys.argv
    style = json.load(open(a.pop(1))).get("weapons", {}) if len(a) > 1 and a[1].endswith(".json") else {}
    hilt = next((float(x[5:]) for x in a if x.startswith("hilt=")), None)
    for n in [x for x in a[1:] if not x.startswith("hilt=")] or KINDS:
        print(n, make(n, a[0], style, hilt), "triangles")

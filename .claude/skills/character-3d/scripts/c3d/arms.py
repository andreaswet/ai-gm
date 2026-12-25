"""Weapons of pirates and sailors, about 1716: cutlass, sea pistol, boarding axe, knife. Painted, for settings with real light.

Shapes and sizes come from museum pieces (reference library, `weapons/`), a little sturdier so that they read from the
fight camera. Like every weapon they have their origin where the hand closes, run along +Z and have their edge towards -Y.
The pistol's grip runs along Z, so its barrel leans forward out of the fist. The outer side of a right hand is -X.
"""

import math

import numpy as np

from .paint import edge, signed
from .shapes import box, capsule, chain, curve, facing, grid_faces, outward, smax, smin, surface, tube, vec
from .strokes import Painted
from .wear import Brass, Iron, Leather, Timber

ALONG = ((0, 0, 1),)
LEAN = 42.0  # how far the barrel of a pistol leans forward out of the fist


def _held(v):
    """(side, along, up) of the pistol -> the socket's axes."""
    a = math.radians(LEAN)
    v = np.asarray(v, float)
    return np.stack([-v[..., 0], -v[..., 1] * math.sin(a) + v[..., 2] * math.cos(a), v[..., 1] * math.cos(a) + v[..., 2] * math.sin(a)], -1)


STEEL = dict(
    ramp=["#4a5154", "#6b7375", "#8d9493", "#adb1ae", "#d0d1c9"],
    long=0.16,
    wide=0.007,
    way=((0, 0.05, 1), (0, -0.04, 1)),
    follow=0.0,
    form=1.0,
    vary=0.08,
    bristles=0.10,
    accents=0.10,
    middle=0.50,
    tint=("#33302f", 0.2),
    patch=0.5,
    planes=0.04,
)
IRON = dict(ramp=["#1f2123", "#303335", "#424547", "#5a5d5d", "#808280"], long=0.030, wide=0.007, way=ALONG, form=2.0, vary=0.13, bristles=0.08, middle=0.5, tint=("#2c1a12", 0.35))
BLACK_IRON = Painted(**IRON)
STEEL_GREY = Painted(
    ["#2f3234", "#484c4e", "#646868", "#7f8280", "#a2a39d"], long=0.075, wide=0.006, way=ALONG, form=1.8, vary=0.10, bristles=0.08, middle=0.50, tint=("#2c1a12", 0.3), patch=0.3, planes=0.04
)
BRASS = Painted(["#59360f", "#7f5118", "#a26e24", "#bd8a37", "#d9ac58"], long=0.022, wide=0.006, way=ALONG, form=2.0, vary=0.13, bristles=0.06, middle=0.5)
WALNUT = Painted(
    ["#22110a", "#371b10", "#4d2817", "#643720", "#824c2d"], long=0.085, wide=0.009, way=(_held((0, 1, 0.12)), _held((0, 1, 0.22))), follow=0.25, form=1.6, vary=0.15, bristles=0.12, middle=0.48
)
ASH = Painted(["#33271b", "#4a3a29", "#61503b", "#7a6950", "#968466"], long=0.11, wide=0.008, way=ALONG, follow=0.2, form=1.6, vary=0.14, bristles=0.12, middle=0.5)
HIDE = Painted(["#170f0b", "#271810", "#3a2417", "#4f3221", "#6d4830"], long=0.020, wide=0.006, way=((0.4, 1, 0.2),), form=1.8, vary=0.14, bristles=0.06, middle=0.5)
CORD = Painted(["#2b2118", "#443526", "#5e4a35", "#7a6248", "#967c5d"], long=0.014, wide=0.004, way=((0.5, 1, 0.2),), form=1.8, vary=0.16, bristles=0.06)
HORN = Painted(["#1d1611", "#33271d", "#4f3e2d", "#735d43", "#a38b68"], long=0.050, wide=0.006, way=ALONG, follow=0.2, form=2.6, vary=0.14, bristles=0.08, middle=0.45)
FLINT = Painted(["#4a3a2a", "#6f5b41", "#94805f", "#b5a381", "#d3c6a6"], long=0.006, wide=0.003, form=2.0)
BORE = Painted(["#0b0a0a", "#121111", "#1a1817"], long=0.01, wide=0.004)


def blade(rows, nicks=()):
    """A blade with one edge. rows: (z, back, edge, thickness, hollow), back and edge as places on y. nicks: (z, how long, how deep)."""
    r = np.asarray(rows, float)
    z = np.unique(np.concatenate([np.linspace(r[0, 0], r[-1, 0], 90), *[a + b * np.linspace(-1, 1, 7) for a, b, _ in nicks]]))
    back, front, thick, hollow = (np.interp(z, r[:, 0], r[:, k]) for k in range(1, 5))
    for a, b, deep in nicks:
        front = front + deep * np.clip(1 - np.abs(z - a) / b, 0, 1)
    # across: the flat back, a hollow beside it, the thickest place, the slope down to the edge
    across = [(0.00, 0.42, 0), (0.05, 0.50, 0), (0.14, 0.50, 0), (0.22, 0.50, 0.6), (0.33, 0.50, 1), (0.45, 0.49, 0.6), (0.54, 0.47, 0), (0.80, 0.30, 0), (0.985, 0.055, 0), (1.0, 0.0, 0)]
    ring = [(1, *a) for a in across] + [(-1, *a) for a in across[-2::-1]]
    g = [np.stack([s * thick * (t - 0.24 * h * hollow), back + (front - back) * y, z], 1) for s, y, t, h in ring]
    v, m = np.stack(g, 1).reshape(-1, 3), len(ring)
    f = grid_faces(len(z), m, closed=True)
    ends = [[i, i + 1, m - 2 - i, m - 1 - i] for i in range(len(across) - 1)]
    f = np.concatenate([f, ends, np.array(ends)[:, ::-1] + (len(z) - 1) * m])
    return v, facing(v, f, v.mean(0))


def honed(rows, wide, hollow=None):
    """Steel as a painter sees a blade: a light back, a darker hollow with a crisp rim, and a bright band where it is sharpened
    again and again. rows: as for blade(). wide: of that band. hollow: where the hollow ends, on z."""
    r = np.asarray(rows, float)

    def across(q):
        back, front = (np.interp(q[:, 2], r[:, 0], r[:, k]) for k in (1, 2))
        return back - q[:, 1], q[:, 1] - front, np.maximum(back - front, 1e-4)

    def value(q, n):
        a, _, w = across(q)
        s = a / w
        v = 0.16 * edge(0.0016 - a, 0.0006) + 0.05 * edge(s - 0.60, 0.02)
        if hollow is not None:
            end = hollow - q[:, 2] - 1.6 * np.abs(s - 0.34) ** 1.5 * 0.4  # it runs out in a tongue
            v = v - 0.24 * edge(0.20 - np.abs(s - 0.34), 0.012) * edge(end, 0.002) + 0.10 * edge(0.02 - np.abs(s - 0.56), 0.012) * edge(end, 0.002)
        return v

    steel, bright = Painted(**STEEL, value=value), Painted(["#8d9394", "#b9bdb9", "#e2e3dc"], long=0.05, wide=0.004, way=ALONG, follow=0.0, vary=0.10)

    def paint(q, n, guide):
        base, *rest = steel(q, n, guide)
        k = edge(wide - across(q)[1] + 0.0012 * np.sin(q[:, 2] * 210) * np.sin(q[:, 2] * 67), 0.0007)
        return base + (bright(q, n, guide)[0] - base) * (0.9 * k)[:, None], *rest

    return paint


def cutlass(fig, hilt=0.145):
    """A short, broad, slightly curved blade, an iron shell over the knuckles, and a leather grip bound with wire. Cutlasses had no pattern yet.
    hilt: length of the grip, a little more than the breadth of the fist."""
    top, long = hilt - 0.066, 0.66
    bend = lambda t: 0.050 * t**2.0
    rows = []
    for t in np.linspace(0, 1, 40):
        wide = np.interp(t, [0, 0.10, 0.55, 0.80, 1], [0.043, 0.041, 0.040, 0.043, 0.043])
        clip = 0.014 * np.clip((t - 0.80) / 0.20, 0, 1) ** 0.8  # the back falls off towards the point
        rise = np.clip((t - 0.80) / 0.20, 0, 1) ** 2.1  # and the edge sweeps up to it
        back, front = bend(t) + 0.020 - clip, bend(t) + 0.020 - wide
        front += (back - front - 0.0006) * rise
        rows.append((top - 0.010 + (long + 0.010) * t, back, front, np.interp(t, [0, 0.8, 1], [0.0072, 0.0046, 0.0016]), np.interp(t, [0, 0.03, 0.55, 0.64], [0, 1, 1, 0])))
    v, f = blade(rows, nicks=[(top + a, b, c) for a, b, c in ((0.29, 0.0035, 0.0022), (0.335, 0.0022, 0.0014), (0.45, 0.003, 0.0020), (0.53, 0.0025, 0.0012))])
    fig.add("blade", v, f, honed(rows, 0.0095, hollow=top + 0.41), metal=0.45, sharp=28, density=1.5, grain=Iron(rust=0.35, rough=0.36))
    # the shell: a dished plate that drops over the back of the hand, one piece with the bow
    middle, size = vec(-0.009, -0.014, top - 0.002), vec(0.046, 0.055)
    lobes = lambda a: 1 + 0.055 * np.cos(9 * a)  # beaten like a scallop

    def shell(q):
        e = q - middle
        a, d = np.arctan2(e[:, 1] / size[1], e[:, 0] / size[0]), np.hypot(e[:, 0] / size[0], e[:, 1] / size[1])
        dish = e[:, 2] + 0.014 * d**2.2 - 0.0016 * np.cos(9 * a) * np.clip(d, 0, 1) ** 2
        plate = np.maximum(np.abs(dish) - 0.0017, (d - lobes(a)) * 0.05)
        rim = np.hypot((d - lobes(a)) * 0.052, dish) - 0.0027
        return smin(plate, rim, 0.0012)

    line = np.array([(-0.005, -0.036, top - 0.004), (-0.004, -0.056, top - 0.012), (-0.003, -0.071, top - 0.034), (0, -0.074, 0.0), (0, -0.066, -0.038), (0, -0.042, -0.066), (0, -0.012, -0.0745)])
    t = np.linspace(0, 1, 500)
    path = np.stack([curve(np.linspace(0, 1, len(line)), line[:, k])(t) for k in range(3)], 1)
    strap = lambda q: _band(q, path, np.interp(t, [0, 0.4, 1], [0.0100, 0.0088, 0.0060]), 0.0023)
    bends = np.array([(0, 0.000, top - 0.002), (0, 0.024, top - 0.001), (0, 0.044, top - 0.004), (0, 0.0555, top + 0.001), (0, 0.057, top + 0.012)])
    curl = np.stack([curve(np.linspace(0, 1, 5), bends[:, k])(np.linspace(0, 1, 16)) for k in range(3)], 1)
    hook = lambda q: smin(chain(q, curl, np.interp(np.linspace(0, 1, len(curl)), [0, 0.45, 1], [0.0066, 0.0052, 0.0038])), np.linalg.norm(q - vec(0, 0.056, top + 0.016), axis=1) - 0.0064, 0.002)
    block = lambda q: box(q, (0, 0.0, top + 0.001), (0.0068, 0.0215, 0.0085), 0.004)  # it holds the root of the blade
    guard = lambda q: smin(smin(smin(shell(q), strap(q), 0.006), hook(q), 0.003), block(q), 0.004)
    v, f = surface(guard, (-0.064, -0.084, -0.082), (0.066, 0.072, top + 0.032), 0.0010)
    fig.add("guard", v, f, BLACK_IRON, tris=3000, metal=0.6, density=1.2, grain=Iron(rust=0.6, rough=0.5))
    # wood under leather, bound with twisted wire
    z = np.linspace(-0.066, top - 0.010, 60)
    turn = np.modf((z + 0.066) / 0.0118)[0]
    rib = 0.0011 * np.sin(np.pi * turn) ** 0.7
    swell = np.interp(z, [-0.066, -0.040, 0.0, 0.040, top], [0.0150, 0.0140, 0.0158, 0.0142, 0.0138])
    fig.add(
        "grip",
        *tube(np.c_[0 * z, 0.002 * np.cos(z * 40), z], np.c_[(swell + rib) * 0.86, swell + rib], 20, up=(0, 1, 0)),
        HIDE,
        density=1.3,
        grain=Leather(crack="#6b4630", scuff="#5b3d2a", much=0.3, worn=0.35, size=0.3, rough=0.6),
    )
    for k in range(3):  # in three lengths, each short enough that the light copy leaves it alone
        a = np.linspace(k / 3, (k + 1) / 3, 49)
        w, h = a * 2 * np.pi * (top + 0.061) / 0.0118, -0.066 + (top + 0.061) * a
        s = np.interp(h, z, swell) + 0.0006
        fig.add(f"wire{k}", *tube(np.c_[s * 0.86 * np.cos(w), 0.002 * np.cos(h * 40) + s * np.sin(w), h], 0.0010, 4, up=(0, 0, 1)), BRASS, metal=0.6, density=0.8, grain=Brass(old=0.7))
    cap = lambda q: smin(
        np.maximum(np.linalg.norm((q - vec(0, -0.001, -0.070)) / vec(0.0175, 0.0205, 0.0125), axis=1) - 1, 0 * q[:, 0] - 1) * 0.0125,
        np.linalg.norm(q - vec(0, -0.001, -0.0835), axis=1) - 0.0048,
        0.002,
    )
    fig.add("pommel", *surface(cap, (-0.022, -0.026, -0.092), (0.022, 0.024, -0.054), 0.0012), BLACK_IRON, tris=700, metal=0.6, grain=Iron(rust=0.5, rough=0.45))


def _band(q, path, half, thick):
    """A flat strap along a path in the plane of the edge: half its width towards the sides, `thick` half its thickness."""
    from scipy.spatial import cKDTree

    d, i = cKDTree(path).query(q)
    way = np.gradient(path, axis=0)
    way /= np.linalg.norm(way, axis=1, keepdims=True)
    e = q - path[i]
    side = np.broadcast_to(vec(1, 0, 0), e.shape)
    x, along = (e * side).sum(1), (e * way[i]).sum(1)
    y = np.sqrt(np.maximum((e**2).sum(1) - x**2 - along**2, 0))
    a = np.stack([np.abs(x) - half[i] + thick, y], 1)
    return np.maximum(np.hypot(np.maximum(a[:, 0], 0), a[:, 1]) - thick, np.abs(along) - 0.004)


# --- the pistol -------------------------------------------------------------------------------------------------------
# traced from the side of a British sea service pistol (Smithsonian, AF*43547, 49.2 cm long) in the pixels of a 1800 wide picture
PIXEL = 0.492 / 1825
STOCK = [
    (1790, 385),
    (1500, 370),
    (1200, 357),
    (900, 345),
    (790, 333),
    (700, 318),
    (650, 304),
    (560, 300),
    (500, 306),
    (440, 325),
    (370, 350),
    (300, 385),
    (230, 421),
    (150, 490),
    (80, 535),
    (20, 562),
    (-15, 592),
    (-27, 640),
    (-17, 698),
    (18, 733),
    (70, 745),
    (120, 735),
    (152, 710),
    (185, 660),
    (215, 612),
    (260, 562),
    (320, 517),
    (370, 499),
    (420, 493),
    (455, 486),
    (500, 478),
    (600, 471),
    (700, 471),
    (900, 474),
    (1050, 482),
    (1130, 484),
    (1190, 480),
    (1215, 469),
    (1240, 461),
    (1500, 461),
    (1700, 458),
    (1768, 457),
    (1790, 440),
]
LOCK = [
    (375, 425),
    (398, 396),
    (430, 369),
    (470, 352),
    (520, 344),
    (640, 341),
    (700, 356),
    (740, 374),
    (800, 379),
    (880, 396),
    (906, 409),
    (909, 420),
    (896, 433),
    (850, 438),
    (600, 438),
    (480, 438),
    (410, 433),
]
COCK = [
    (508, 408),
    (500, 388),
    (506, 366),
    (522, 352),
    (545, 346),
    (567, 351),
    (580, 345),
    (582, 330),
    (572, 312),
    (562, 294),
    (563, 272),
    (574, 255),
    (594, 247),
    (618, 252),
    (640, 268),
    (662, 298),
    (640, 296),
    (624, 293),
    (622, 304),
    (612, 314),
    (604, 322),
    (612, 336),
    (625, 352),
    (627, 372),
    (618, 396),
    (600, 414),
    (572, 426),
    (545, 429),
    (522, 422),
]
JAW = [(576, 243), (582, 222), (598, 206), (620, 204), (640, 212), (660, 240), (676, 286), (655, 268), (630, 252), (604, 246)]
SPUR = [(600, 214), (596, 190), (597, 170), (606, 161), (619, 165), (624, 180), (618, 200), (622, 214)]
STEEL_FOOT = [(733, 268), (748, 272), (764, 300), (775, 330), (790, 352), (804, 372), (797, 383), (782, 372), (764, 366), (748, 360), (744, 344), (752, 326), (744, 304)]
STEEL_FACE = [(733, 268), (748, 278), (790, 250), (828, 214), (848, 184), (843, 178), (812, 196), (776, 236)]
SPRING = [
    (712, 392),
    (760, 380),
    (820, 392),
    (890, 408),
    (897, 418),
    (884, 426),
    (820, 424),
    (764, 428),
    (700, 424),
    (700, 418),
    (764, 420),
    (820, 415),
    (878, 417),
    (882, 411),
    (818, 400),
    (762, 388),
]
BOW = [
    (180, 664),
    (215, 612),
    (262, 564),
    (322, 518),
    (372, 500),
    (420, 497),
    (447, 512),
    (456, 546),
    (482, 572),
    (530, 583),
    (580, 571),
    (608, 540),
    (613, 505),
    (600, 482),
    (640, 474),
    (730, 473),
    (818, 476),
]
# the same pistol from its other side, in the pixels of a second picture
SIDE = [
    (436, 236),
    (470, 234),
    (520, 233),
    (570, 235),
    (610, 231),
    (650, 216),
    (700, 206),
    (745, 205),
    (766, 213),
    (782, 226),
    (796, 239),
    (812, 241),
    (822, 232),
    (833, 236),
    (831, 248),
    (818, 257),
    (796, 264),
    (740, 262),
    (690, 250),
    (650, 254),
    (600, 260),
    (560, 257),
    (520, 249),
    (480, 251),
    (456, 259),
    (437, 252),
    (431, 244),
]
HOOK = [
    (801, 259),
    (795, 244),
    (770, 230),
    (735, 221),
    (708, 214),
    (708, 196),
    (698, 181),
    (682, 176),
    (666, 183),
    (658, 198),
    (654, 209),
    (600, 206),
    (300, 204),
    (110, 203),
    (84, 205),
    (72, 212),
    (72, 224),
    (84, 231),
    (110, 233),
    (300, 233),
    (600, 235),
    (655, 235),
    (690, 243),
    (730, 256),
    (765, 267),
    (790, 268),
]
TILT = math.radians(2.84)  # the barrel slopes this much in the picture
HOLD = (262, 478)  # where the middle of the fist closes, in the picture


def rounded(outline, rounds=2):
    """A closed outline with its corners cut, again and again."""
    p = np.asarray(outline, float)
    for _ in range(rounds):
        q = np.roll(p, -1, 0)
        p = np.stack([0.75 * p + 0.25 * q, 0.25 * p + 0.75 * q], 1).reshape(-1, 2)
    return p


def _place(p):
    """Picture (right, down) -> along the barrel and up from it, in metres from the hand."""
    p = (np.asarray(p, float) - HOLD) * PIXEL * [1, -1]
    c, s = math.cos(TILT), math.sin(TILT)
    return np.stack([p[..., 0] * c - p[..., 1] * s, p[..., 0] * s + p[..., 1] * c], -1)


def _across(p):
    """The same for a place in the picture of the other side, counted from the end of the barrel there."""
    e = (np.asarray(p, float) - (637, 163)) @ np.array([[-1, 0.02], [0.02, 1]]) * PIXEL * 1.272
    return _place((655, 345)) + e * [1, -1]


def pistol(fig):
    """A sea service pistol: walnut, a flintlock, brass mounts, a wooden ramrod and a hook for the belt. Shape key "fired" lets the cock fall."""
    put = lambda name, v, f, paint, **k: fig.add(name, _held(v), outward(_held(v), f), paint, **k)
    pieces = lambda q: np.array_split(q, len(q) // 200_000 + 1)  # an outline of 160 corners against every point at once takes gigabytes
    solid = lambda field, lo, hi, step: surface(lambda q: np.concatenate([field(*e.T) for e in pieces(q)]), lo, hi, step)
    body = _place(rounded(STOCK))
    half = lambda y: np.interp(
        y,
        _place([(p, 480) for p in (-27, 30, 90, 150, 230, 330, 420, 520, 860, 960, 1250, 1790)])[:, 0],
        [0.0225, 0.0245, 0.0225, 0.0185, 0.0165, 0.0168, 0.0188, 0.0196, 0.0196, 0.0185, 0.0165, 0.0160],
    )
    axis = _place([(655, 345), (1805, 395)])  # the middle of the barrel
    mid = lambda y: np.interp(y, axis[:, 0], axis[:, 1])

    def stock(x, y, z, grow=0.0):
        d, w = signed(body, y, z) + grow, half(y) + grow
        h = np.minimum(0.017, 0.92 * w)
        r = np.sqrt((x / w) ** 2 + np.clip((h - d) / h, 0, None) ** 2)
        return np.maximum((r - 1) * h, -d)

    lock, flat = _place(LOCK), 0.0205  # the panel under the lock is flat
    lo, hi = body.min(0), body.max(0)
    box = ((-0.030, lo[0] - 0.004, lo[1] - 0.004), (0.030, hi[0] + 0.004, hi[1] + 0.004))

    def wood(x, y, z):
        panel = -signed(lock, y, z) - 0.0045
        out = smin(stock(x, y, z), np.maximum(np.maximum(panel, np.abs(x) - flat), 0.004 - signed(body, y, z)), 0.003)
        bed = np.hypot(x, z - mid(y)) - 0.0128
        rod = np.hypot(x, z - ramrod(y)) - 0.0052
        return smax(smax(out, -np.maximum(bed, axis[0, 0] - y), 0.0012), -np.maximum(rod, _place((1205, 470))[0] - y), 0.001)

    rod_line = _place([(1190, 472), (1795, 478)])
    ramrod = lambda y: np.interp(y, rod_line[:, 0], rod_line[:, 1])
    put("stock", *solid(wood, *box, 0.0011), WALNUT, tris=3600, density=1.0, grain=Timber(way=_held((0, 1, 0.15)), oil=0.4))
    # a brass cap over the butt, with a tongue up each side
    edge_ = _place([(-40, 548), (60, 556), (112, 572), (111, 610), (100, 640), (104, 670), (150, 716), (170, 770), (-60, 770), (-60, 548)])
    cap = lambda x, y, z: smax(np.abs(stock(x, y, z, 0.0006)) - 0.0010, -signed(edge_, y, z), 0.0008)
    end = _place([(-45, 540), (175, 775)])
    put("cap", *solid(cap, (-0.028, end[0, 0], end[1, 1]), (0.028, end[1, 0], end[0, 1]), 0.0012), BRASS, tris=1100, metal=0.6, grain=Brass(old=0.5))
    # barrel: rings at the breech, a dark bore
    y = np.concatenate(
        [axis[0, 0] + np.array([0, 0.0005, 0.004, 0.0045, 0.0075, 0.008, 0.012, 0.0125]), np.linspace(axis[0, 0] + 0.03, axis[1, 0] - 0.006, 12), axis[1, 0] - np.array([0.0045, 0.004, 0.0008, 0])]
    )
    r = np.interp(y, [axis[0, 0] + 0.012, axis[1, 0] - 0.006], [0.0128, 0.0102])
    r[[2, 3]] += 0.0010
    r[[6]] += 0.0008
    r[[0, -1]] -= 0.0008
    r[-3:-1] += 0.0006
    v, f = tube(np.c_[0 * y, y, mid(y)], np.c_[r, r], 32, up=(0, 0, 1))
    put("barrel", v, f, STEEL_GREY, metal=0.7, sharp=40, density=0.9, grain=Iron(rust=0.35, rough=0.42))
    e = axis[1, 0] + np.array([0.0003, 0.0004])
    v, f = tube(np.c_[0 * e, e, mid(e)], np.c_[[0.0072, 0.0070]] * np.ones((1, 2)), 24, up=(0, 0, 1))
    put("bore", v, f, BORE, density=0.3)
    tang = _place([(660, 304), (600, 300), (545, 301)])
    strip = lambda x, y, z: np.maximum(np.maximum(np.abs(x) - 0.0062, np.abs(stock(x, y, z)) - 0.0010), np.maximum(tang[-1, 0] - y, y - axis[0, 0])) * 1.0
    put(
        "tang",
        *solid(lambda x, y, z: np.maximum(strip(x, y, z), mid(y) - z), (-0.008, tang[-1, 0] - 0.003, tang[:, 1].min() - 0.008), (0.008, axis[0, 0] + 0.002, tang[:, 1].max() + 0.006), 0.0009),
        STEEL_GREY,
        tris=160,
        metal=0.7,
        grain=Iron(rust=0.4),
    )

    def plate(name, outline, low, high, step=0.0007, paint=BLACK_IRON, bevel=0.0010, holes=(), moves=None, **k):
        """A flat piece on the lock side, cut from an outline in the picture. low, high: how far out it begins and ends."""
        o = _place(rounded(outline))

        def field(x, y, z):
            d = -signed(o, y, z)
            for at, size in holes:
                a = _place(at)
                d = np.maximum(d, size * PIXEL - np.hypot(y - a[0], z - a[1]))
            return smax(d, np.abs(x - (low + high) / 2) - (high - low) / 2, bevel)

        v, f = solid(field, (low - 0.002, o[:, 0].min() - 0.002, o[:, 1].min() - 0.002), (high + 0.002, o[:, 0].max() + 0.002, o[:, 1].max() + 0.002), step)
        if moves:  # turned back about its screw: the shape in the picture is the one after the shot
            k["morphs"] = {"fired": _held(v)}
            v = turned(v, *moves)
            k["morphs"]["fired"] = k["morphs"]["fired"] - _held(v)
        put(name, v, f, paint, metal=0.65, density=1.5, grain=Iron(rust=0.35, rough=0.42), **k)

    def turned(v, about, degrees):
        a, c = _place(about), math.radians(degrees)
        e = v[:, 1:] - a
        return np.c_[v[:, 0], a + np.stack([e[:, 0] * math.cos(c) - e[:, 1] * math.sin(c), e[:, 0] * math.sin(c) + e[:, 1] * math.cos(c)], 1)]

    def screw(name, a, s, low, high, moves=None, side=1):
        """A round head with a slot. a: its place in metres, s: its radius, low and high: how far out it begins and ends. side -1: the other side."""
        x = np.array([low, low + 0.55 * (high - low), low + 0.9 * (high - low), high, high + 0.0001])
        v, f = tube(np.c_[x * side, a[0] + 0 * x, a[1] + 0 * x], np.c_[[s, s, 0.82 * s, 0.45 * s, 0.05 * s]] * np.ones((1, 2)), 18, up=(0, 0, 1))
        e = np.array([[0.6, 0.8]]) * np.linspace(-0.86, 0.86, 6)[:, None] * s
        lift = high + 0.0003 - 0.1 * (high - low) * (np.abs(np.linspace(-0.86, 0.86, 6)) > 0.45)
        w, g = tube(np.c_[lift * side, a + e], np.c_[np.full(6, 0.00055), np.full(6, 0.00025)], 6, up=(side, 0, 0))
        look = dict(metal=0.7, density=1.2, grain=Iron(rust=0.3, rough=0.36))
        for n, p, faces, paint, k in ((name, v, f, STEEL_GREY, look), (name + "_slot", w, g, BORE, dict(density=0.5))):
            q = turned(p, *moves) if moves else p
            put(n, q, faces, paint, **k, **(dict(morphs={"fired": _held(p) - _held(q)}) if moves else {}))

    back, shut = ((541, 388), 42.0), ((757, 350), 70.0)  # the cock drawn back, the steel closed over the pan
    out = flat + 0.0022
    plate("lock", LOCK, flat - 0.001, out, tris=700)
    plate("cock", COCK, out, out + 0.0058, holes=[((598, 283), 11)], moves=back, tris=900, bevel=0.0022)
    plate("jaw", JAW, out - 0.0045, out + 0.0095, moves=back, tris=420, bevel=0.0020)
    plate("lower_jaw", [(590, 250), (612, 247), (640, 266), (664, 301), (636, 288), (606, 268)], out - 0.0045, out + 0.0095, moves=back, tris=300, bevel=0.0018)
    plate("spur", SPUR, out + 0.0005, out + 0.0045, moves=back, tris=200, bevel=0.0014)
    plate("flint", [(606, 252), (622, 236), (652, 246), (690, 284), (716, 318), (706, 322), (664, 296), (622, 268)], out - 0.0040, out + 0.0090, paint=FLINT, moves=back, tris=160, bevel=0.0010)
    screw("cock_screw", _place((541, 388)), 21 * PIXEL, out + 0.004, out + 0.0085, back)
    pin = _place([(598, 283), (655, 178)])
    ball = _place((657, 170))
    v, f = solid(
        lambda x, y, z: smin(
            capsule(np.c_[x, y, z], (out + 0.0025, *pin[0]), (out + 0.0025, *pin[1]), 0.0021),
            smax(np.linalg.norm(np.c_[x, y, z] - np.array([out + 0.0025, *ball]), axis=1) - 0.0056, 0.0018 - np.hypot(y - ball[0], z - ball[1]), 0.0008),
            0.001,
        ),
        (out - 0.005, pin[0, 0] - 0.005, pin[0, 1] - 0.005),
        (out + 0.010, ball[0] + 0.008, ball[1] + 0.008),
        0.0007,
    )
    done = _held(v)
    v = turned(v, *back)
    put("jaw_screw", v, f, STEEL_GREY, tris=420, metal=0.7, grain=Iron(rust=0.3, rough=0.36), morphs={"fired": done - _held(v)})
    pan = _place((697, 318))
    bowl = lambda x, y, z: smax(np.linalg.norm(np.c_[(x - flat) / 0.0125, (y - pan[0]) / 0.0125, (z - pan[1]) / 0.0125], axis=1) * 0.0125 - 0.0125, z - pan[1], 0.0008)
    put("pan", *solid(bowl, (flat - 0.012, pan[0] - 0.015, pan[1] - 0.015), (flat + 0.014, pan[0] + 0.015, pan[1] + 0.003), 0.0008), BLACK_IRON, tris=360, metal=0.6, grain=Iron(rust=0.5))
    plate("steel_foot", STEEL_FOOT, out - 0.001, out + 0.0045, moves=shut, tris=300, bevel=0.0012)
    plate("steel_face", STEEL_FACE, out - 0.0075, out + 0.0095, moves=shut, tris=360, bevel=0.0012, paint=STEEL_GREY)
    plate("spring", SPRING, out - 0.0005, out + 0.0032, tris=340, bevel=0.0008)
    screw("steel_screw", _place((757, 350)), 13 * PIXEL, out + 0.003, out + 0.0062)
    screw("spring_screw", _place((757, 424)), 14 * PIXEL, out, out + 0.0040)
    # trigger and its brass bow
    t = np.linspace(0, 1, 9)
    v, f = tube(np.c_[0 * t, _place(curve([0, 0.4, 0.75, 1], [(521, 470), (528, 505), (522, 534), (508, 552)])(t))], np.c_[0.0024 - 0.0004 * t**4, 0.0026 - 0.0012 * t], 10, up=(1, 0, 0))
    put("trigger", v, f, STEEL_GREY, metal=0.65, grain=Iron(rust=0.3))
    line = _place(BOW)
    t = np.linspace(0, 1, 90)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
    p = np.stack([np.interp(t * s[-1], s, line[:, k]) for k in (0, 1)], 1)
    for _ in range(3):
        p[1:-1] = 0.25 * p[:-2] + 0.5 * p[1:-1] + 0.25 * p[2:]
    wide = np.interp(t, [0, 0.03, 0.25, 0.42, 0.62, 0.80, 0.97, 1], [0.0015, 0.0052, 0.0062, 0.0060, 0.0068, 0.0060, 0.0044, 0.0008])
    v, f = tube(np.c_[0 * t, p], np.c_[np.minimum(0.0015, wide * 0.6), wide], 12, up=(1, 0, 0))
    put("trigger_guard", v, f, BRASS, metal=0.6, density=1.1, grain=Brass(old=0.55))
    # ramrod with a brass tip, in a brass pipe
    y = np.linspace(*_place([(1200, 470), (1700, 476)])[:, 0], 6)
    put("ramrod", *tube(np.c_[0 * y, y, ramrod(y)], 0.0040, 12, up=(0, 0, 1)), ASH, grain=Timber(way=_held((0, 1, 0)), oil=0.3))
    y = _place([(1698, 476), (1700, 476), (1715, 476), (1760, 476), (1785, 477), (1795, 477)])[:, 0]
    put("tip", *tube(np.c_[0 * y, y, ramrod(y)], np.c_[[0.0040, 0.0046, 0.0046, 0.0052, 0.0063, 0.0058]] * np.ones((1, 2)), 16, up=(0, 0, 1)), BRASS, metal=0.6, sharp=40, grain=Brass(old=0.4))
    y = _place([(1366, 473), (1368, 473), (1378, 473), (1380, 473), (1488, 474), (1490, 474), (1500, 474), (1502, 474)])[:, 0]
    put(
        "pipe",
        *tube(np.c_[0 * y, y, ramrod(y)], np.c_[[0.0056, 0.0064, 0.0064, 0.0057, 0.0057, 0.0064, 0.0064, 0.0056]] * np.ones((1, 2)), 18, up=(0, 0, 1)),
        BRASS,
        metal=0.6,
        sharp=40,
        grain=Brass(old=0.6),
    )

    # where the ramrod goes into the wood, a second pipe with a tail that lies along the stock
    y = _place([(1120, 473), (1150, 473), (1185, 473), (1200, 473), (1236, 473), (1238, 473), (1248, 473), (1250, 473)])[:, 0]
    r = np.array([0.0006, 0.0034, 0.0056, 0.0061, 0.0060, 0.0066, 0.0066, 0.0058])
    under = _place([(1120, 481), (1150, 474), (1185, 471), (1200, 471), (1236, 472), (1238, 472), (1248, 472), (1250, 472)])[:, 1]
    put("tail_pipe", *tube(np.c_[0 * y, y, under], np.c_[r, r], 18, up=(0, 0, 1)), BRASS, metal=0.6, sharp=40, grain=Brass(old=0.6))

    # the other side: a brass plate, and over it the long iron hook that hangs on a belt
    def plaque(name, outline, middle, half, paint, step=0.0008, **k):
        """A flat piece on the other side. middle: how far out it lies, also as a function of the place along the barrel."""
        o = _across(rounded(outline))
        x0 = middle if callable(middle) else lambda y: middle + 0 * y
        far = x0(np.linspace(o[:, 0].min(), o[:, 0].max(), 60))
        field = lambda x, y, z: smax(-signed(o, y, z), np.abs(-x - x0(y)) - half, min(half, 0.0012))
        lo, hi = (-far.max() - half - 0.002, *(o.min(0) - 0.002)), (-far.min() + half + 0.002, *(o.max(0) + 0.002))
        put(name, *solid(field, lo, hi, step), paint, metal=0.65, density=1.2, **k)

    plaque("side_plate", SIDE, flat + 0.0006, 0.0016, BRASS, tris=420, grain=Brass(old=0.6))
    y, out = _across([(801, 230), (690, 230), (640, 230), (520, 230), (300, 230), (130, 230), (75, 230)])[:, 0], [0.0038, 0.0038, 0.0044, 0.0064, 0.0070, 0.0046, 0.0060]
    plaque("belt_hook", HOOK, lambda q: curve(y, out)(q) + flat, 0.0017, STEEL_GREY, step=0.0009, tris=900, grain=Iron(rust=0.45, rough=0.4))
    screw("hook_screw", _across((684, 200)), 0.0050, flat + 0.0040, flat + 0.0078, side=-1)
    screw("side_screw", _across((451, 243)), 0.0044, flat + 0.0010, flat + 0.0036, side=-1)


def boarding_axe(fig):
    """A one-handed axe with a spike behind, for ropes, doors and heads. Iron straps keep the head on a haft of ash."""
    low, top = -0.15, 0.40
    z = np.linspace(low, top + 0.018, 40)
    bow = lambda z: 0.006 * np.sin((z - low) / (top - low) * 2.6)
    r = np.interp(z, [low, low + 0.012, low + 0.035, low + 0.08, 0.02, 0.18, top - 0.03, top + 0.018], [0.0165, 0.0195, 0.0180, 0.0150, 0.0158, 0.0145, 0.0155, 0.0135])
    fig.add("haft", *tube(np.c_[0 * z, bow(z), z], np.c_[r * 0.78, r * 1.08], 20, up=(0, 1, 0)), ASH, density=1.0, grain=Timber(oil=0.6))
    a = np.linspace(0, 1, 330)
    turns = 15
    w, h = a * 2 * np.pi * turns, -0.050 + 0.098 * a
    s = np.interp(h, z, r) + 0.0016
    fig.add("cord", *tube(np.c_[s * 0.80 * np.cos(w), bow(h) + s * 1.06 * np.sin(w), h], np.c_[np.full(330, 0.0031), np.full(330, 0.0036)], 8, up=(0, 0, 1)), CORD, rough=0.95, density=0.9)
    # the head from the side: an edge that flares, an eye round the haft, a spike that drops a little
    up = lambda p: [(y, top + h) for y, h in p]
    outline = up(
        [
            (0.026, -0.022),
            (0.026, 0.024),
            (-0.012, 0.024),
            (-0.050, 0.023),
            (-0.088, 0.034),
            (-0.122, 0.062),
            (-0.131, 0.040),
            (-0.1355, 0.010),
            (-0.1350, -0.020),
            (-0.129, -0.050),
            (-0.118, -0.074),
            (-0.086, -0.043),
            (-0.050, -0.026),
            (-0.012, -0.022),
        ]
    )
    spike = up([(0.020, 0.016), (0.050, 0.013), (0.100, 0.000), (0.146, -0.022), (0.147, -0.025), (0.098, -0.016), (0.050, -0.013), (0.020, -0.016)])
    line = np.array(outline)[5:11]
    outline, spike = rounded(outline), rounded(spike)
    thick = lambda y: np.interp(y, [-0.136, -0.124, -0.100, -0.040, -0.016, 0.018, 0.030, 0.060, 0.146], [0.0004, 0.0034, 0.0058, 0.0090, 0.0195, 0.0195, 0.0125, 0.0100, 0.0012])

    def head(q):
        cheek = smax(-signed(outline, q[:, 1], q[:, 2]), np.abs(q[:, 0]) - thick(q[:, 1]), 0.0015)
        point = smax(-signed(spike, q[:, 1], q[:, 2]), np.abs(q[:, 0]) - thick(q[:, 1]), 0.004)
        return smin(cheek, point, 0.004)

    v, f = surface(head, (-0.024, -0.140, top - 0.080), (0.024, 0.152, top + 0.068), 0.0013)
    bright = Painted(["#8d9394", "#b3b7b4", "#d9dbd5"], long=0.03, wide=0.005, way=((0, 0.2, 1),), follow=0.0, vary=0.14)

    cheek_iron = Painted(**{**IRON, "way": ((0, 1, 0.15), (0, 1, -0.10)), "long": 0.075, "wide": 0.010, "vary": 0.09})

    def paint(q, n, guide):
        base, *rest = cheek_iron(q, n, guide)
        far = np.min([np.hypot(q[:, 1] - a[0] - (b[0] - a[0]) * t, q[:, 2] - a[1] - (b[1] - a[1]) * t) for a, b in zip(line[:-1], line[1:]) for t in np.linspace(0, 1, 9)], 0)
        k = edge(0.013 - far + 0.0016 * np.sin(q[:, 2] * 160) * np.sin(q[:, 2] * 47), 0.0012)
        return base + (bright(q, n, guide)[0] - base) * (0.85 * k)[:, None], *rest

    fig.add("head", v, f, paint, tris=2600, metal=0.65, density=1.5, grain=Iron(rust=0.45, rough=0.44))
    for s in (1, -1):  # straps down the haft, each with three rivets
        h = np.linspace(top - 0.135, top - 0.012, 12)
        x = s * (np.interp(h, z, r) * 0.78 + 0.0004)
        fig.add("strap", *tube(np.c_[x, bow(h), h], np.c_[np.r_[0.0040, np.full(11, 0.0078)], np.full(12, 0.0016)], 10, up=(s, 0, 0)), BLACK_IRON, metal=0.6, grain=Iron(rust=0.55))
        for h in (top - 0.120, top - 0.080, top - 0.040):
            x = s * (np.interp(h, z, r) * 0.78 + 0.0018)
            y = np.array([-0.0002, 0.0008, 0.0016, 0.0020])
            fig.add(
                "rivet", *tube(np.c_[x + s * y, 0 * y + bow(h), 0 * y + h], np.c_[[0.0036, 0.0034, 0.0022, 0.0004]] * np.ones((1, 2)), 12, up=(0, 0, 1)), STEEL_GREY, metal=0.65, grain=Iron(rust=0.3)
            )
    y = np.linspace(-0.010, 0.012, 4)
    fig.add("wedge", *tube(np.c_[0 * y, y, 0 * y + top + 0.0185], np.c_[np.full(4, 0.0012), np.full(4, 0.0012)], 6, up=(1, 0, 0)), BLACK_IRON, metal=0.6, density=0.5, grain=Iron(rust=0.6))


def knife(fig):
    """A sailor's knife: a broad blade with one edge, a small iron collar and a grip of stag horn with two rivets."""
    top, long = 0.062, 0.185
    rows = []
    for t in np.linspace(0, 1, 30):
        rise, clip = np.clip((t - 0.55) / 0.45, 0, 1) ** 2.0, 0.006 * np.clip((t - 0.62) / 0.38, 0, 1) ** 1.2
        back = 0.013 - clip
        front = -0.0165 + (back - 0.0005 + 0.0165) * rise
        rows.append((top + long * t, back, front, np.interp(t, [0, 0.7, 1], [0.0048, 0.0034, 0.0012]), 0.0))
    v, f = blade(rows, nicks=[(0.133, 0.002, 0.0012), (0.171, 0.0016, 0.0009)])
    fig.add("blade", v, f, honed(rows, 0.0060), metal=0.45, sharp=28, density=1.4, grain=Iron(rust=0.35, rough=0.38))
    z = np.linspace(-0.062, 0.055, 44)
    lump = 0.0004 * np.sin(z * 190) + 0.0004 * np.sin(z * 333 + 1)
    s = np.interp(z, [-0.062, -0.058, -0.045, 0.0, 0.043, 0.055], [0.0095, 0.0155, 0.0170, 0.0138, 0.0142, 0.0135]) + lump
    middle = np.interp(z, [-0.062, -0.03, 0.055], [-0.005, 0.0, 0.0])
    fig.add("grip", *tube(np.c_[0 * z, middle, z], np.c_[s * 0.76, s], 22, up=(0, 1, 0)), HORN, density=1.2, grain=Timber(oil=0.4, pores=0.6, pore="#1d120a"))
    y = np.array([0.053, 0.0532, 0.057, 0.061, 0.0635, 0.0637])
    fig.add(
        "collar",
        *tube(np.c_[0 * y, 0 * y - 0.0015, y], np.c_[[0.0100, 0.0125, 0.0132, 0.0122, 0.0105, 0.0060], [0.0140, 0.0170, 0.0182, 0.0175, 0.0165, 0.0140]], 24, up=(0, 1, 0)),
        BLACK_IRON,
        metal=0.6,
        sharp=40,
        grain=Iron(rust=0.5),
    )
    for h in (-0.036, 0.022):
        for s_ in (1, -1):
            x = np.interp(h, z, s) * 0.76 + np.array([-0.001, 0.0003, 0.0009, 0.0011])
            fig.add(
                "rivet",
                *tube(np.c_[s_ * x, 0 * x + np.interp(h, z, middle), 0 * x + h], np.c_[[0.0032, 0.0032, 0.0020, 0.0003]] * np.ones((1, 2)), 12, up=(0, 0, 1)),
                BRASS,
                metal=0.6,
                grain=Brass(old=0.5),
            )


KINDS = {"cutlass": cutlass, "pistol": pistol, "boarding_axe": boarding_axe, "knife": knife}

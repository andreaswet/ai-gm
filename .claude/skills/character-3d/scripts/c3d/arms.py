"""Weapons of pirates and sailors, about 1716: cutlass, sea pistol, boarding axe, knife. Painted, for settings with real light.

Shapes and sizes come from museum pieces (reference library, `weapons/`), a little sturdier so that they read from the
fight camera. Like every weapon they have their origin where the hand closes, run along +Z and have their edge towards -Y.
The pistol's grip runs along Z, so its barrel leans forward out of the fist. The outer side of a right hand is -X.
"""

import math

import numpy as np
from scipy.interpolate import splev, splprep
from scipy.ndimage import map_coordinates
from scipy.spatial import ConvexHull, HalfspaceIntersection, cKDTree

from . import figure
from .paint import Over, edge, signed
from .shapes import box, chain, curve, facing, grid_faces, outward, smax, smin, surface, tube, vec
from .strokes import Painted, unit
from .wear import Brass, Calm, Iron, Leather, Timber, Twisted

ALONG = ((0, 0, 1),)
LEAN = 42.0  # how far the barrel of a pistol leans forward out of the fist


def _held(v):
    """(side, along, up) of the pistol -> the socket's axes."""
    a = math.radians(LEAN)
    v = np.asarray(v, float)
    return np.stack([-v[..., 0], -v[..., 1] * math.sin(a) + v[..., 2] * math.cos(a), v[..., 1] * math.cos(a) + v[..., 2] * math.sin(a)], -1)


STEEL = ["#454c50", "#666e71", "#878e8f", "#a9adab", "#cbccc5"]
IRON = ["#1f2123", "#303335", "#424547", "#5a5d5d", "#808280"]
BLACK_IRON = Calm(IRON, form=2.0)
STEEL_GREY = Calm(["#33373a", "#4e5356", "#6b6f70", "#898c8a", "#adaea8"], form=1.8)
LOCK_IRON = Calm(["#26292b", "#3b3f42", "#565a5c", "#75797a", "#9b9e9d"], form=1.8)
BRASS = Calm(["#4f3514", "#735120", "#936e30", "#af8a48", "#ccae70"], form=2.0, worn=0.10, tint=("#3a1f10", 0.35))
WALNUT = ["#22110a", "#371b10", "#4d2817", "#643720", "#824c2d"]
ASH = Calm(["#3b2e20", "#54432f", "#6b5840", "#837055", "#9d8a69"], form=1.2, size=0.014, stretch=10, worn=0.30)
HIDE = Painted(["#170f0b", "#271810", "#3a2417", "#4f3221", "#6d4830"], long=0.020, wide=0.006, way=((0.4, 1, 0.2),), form=1.8, vary=0.14, bristles=0.06, middle=0.5)
CORD = Calm(["#2b2118", "#443526", "#5e4a35", "#7a6248", "#967c5d"], form=1.4, size=0.014, worn=0.14, way=(0, 1, 0.2))
BOXWOOD = Calm(["#3a2412", "#583a1f", "#77532f", "#956d42", "#b38a5a"], form=1.4, size=0.012, stretch=10, worn=0.30, middle=0.48)
FLINT = Calm(["#1d1916", "#2e2722", "#43382f", "#5b4d40", "#7a6a58"], form=1.4, middle=0.42, size=0.007, stretch=1, worn=0.35)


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
    """Steel as a painter sees a blade: a light back, a long calm shadow in the hollow with a crisp rim, and a bright band where
    it is sharpened again and again. Gives back the paint and its Iron. rows: as for blade(). wide: of that band. hollow: where
    the hollow ends, on z."""
    r = np.asarray(rows, float)

    def across(q):
        back, front = (np.interp(q[:, 2], r[:, 0], r[:, k]) for k in (1, 2))
        return back - q[:, 1], q[:, 1] - front, np.maximum(back - front, 1e-4)

    sharp = lambda q: edge(wide - across(q)[1] + 0.0007 * np.sin(q[:, 2] * 41) + 0.0004 * np.sin(q[:, 2] * 97), 0.0006)

    def value(q, n):
        a, _, w = across(q)
        s = a / w
        v = 0.14 * edge(0.0018 - a, 0.0006) + 0.42 * sharp(q)
        if hollow is not None:
            end = hollow - q[:, 2] - 0.64 * np.abs(s - 0.34) ** 1.5  # it runs out in a tongue
            v = v - 0.34 * edge(0.20 - np.abs(s - 0.34), 0.025) * edge(end, 0.004) + 0.12 * edge(0.02 - np.abs(s - 0.56), 0.012) * edge(end, 0.002)
        return v

    return Calm(STEEL, value=value, form=0.8, middle=0.46, size=0.028, worn=0.12, tint=("#33302f", 0.2)), Iron(rust=0.55, rough=0.38, brown="#46423f", clean=sharp)


def cutlass(fig, hilt=0.145):
    """A short, broad, slightly curved blade, an iron shell over the knuckles, and a leather grip bound with wire. Cutlasses had no pattern yet.
    hilt: length of the grip, a little more than the breadth of the fist."""
    top, long = hilt - 0.066, 0.66
    bend = lambda t: 0.050 * t**2.0
    rows = []
    for t in np.linspace(0, 1, 60):
        wide = np.interp(t, [0, 0.10, 0.55, 0.80, 1], [0.043, 0.041, 0.040, 0.043, 0.043])
        k = np.clip((t - 0.72) / 0.28, 0, 1)
        clip, rise = 0.014 * k**1.5, np.clip((t - 0.80) / 0.20, 0, 1) ** 2.1  # the back falls off towards the point, and the edge sweeps up to it
        back, front = bend(t) + 0.020 - clip, bend(t) + 0.020 - wide
        front += (back - front - 0.0006) * rise
        rows.append((top - 0.003 + (long + 0.003) * t, back, front, np.interp(t, [0, 0.8, 1], [0.0072, 0.0046, 0.0016]), np.interp(t, [0, 0.03, 0.55, 0.64], [0, 1, 1, 0])))
    v, f = blade(rows, nicks=[(top + a, b, c) for a, b, c in ((0.27, 0.0040, 0.0021), (0.292, 0.0018, 0.0009), (0.45, 0.0026, 0.0012), (0.53, 0.0050, 0.0014))])
    paint, iron = honed(rows, 0.0105, hollow=top + 0.41)
    fig.add("blade", v, f, paint, metal=0.55, sharp=28, density=1.5, grain=iron)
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

    # the bow lies in the dish, runs over its rim and bends down to the pommel
    line = np.array(
        [
            (-0.009, -0.046, top - 0.0060),
            (-0.009, -0.060, top - 0.0112),
            (-0.008, -0.0715, top - 0.020),
            (-0.004, -0.0770, top - 0.040),
            (0, -0.0765, 0.0),
            (0, -0.067, -0.040),
            (0, -0.042, -0.066),
            (0, -0.010, -0.0735),
        ]
    )
    t = np.linspace(0, 1, 500)
    path = np.stack([curve(np.linspace(0, 1, len(line)), line[:, k])(t) for k in range(3)], 1)
    strap = lambda q: _band(q, path, np.interp(t, [0, 0.12, 0.30, 0.5, 1], [0.0170, 0.0165, 0.0115, 0.0090, 0.0064]), 0.0024)
    bends = np.array([(0, 0.000, top - 0.002), (0, 0.024, top - 0.001), (0, 0.044, top - 0.004), (0, 0.0555, top + 0.001), (0, 0.057, top + 0.012)])
    curl = np.stack([curve(np.linspace(0, 1, 5), bends[:, k])(np.linspace(0, 1, 40)) for k in range(3)], 1)
    hook = lambda q: smin(chain(q, curl, np.interp(np.linspace(0, 1, len(curl)), [0, 0.45, 1], [0.0066, 0.0052, 0.0038])), np.linalg.norm(q - vec(0, 0.056, top + 0.016), axis=1) - 0.0064, 0.002)
    block = lambda q: box(q, (0, -0.0015, top + 0.001), (0.0078, 0.0265, 0.0095), 0.004)  # it holds the root of the blade on all sides
    guard = lambda q: smin(smin(smin(shell(q), strap(q), 0.004), hook(q), 0.003), block(q), 0.004)
    v, f = surface(guard, (-0.064, -0.086, -0.082), (0.066, 0.072, top + 0.032), 0.0009)
    fig.add("guard", v, f, BLACK_IRON, tris=6500, metal=0.65, density=1.2, grain=Iron(rust=0.55, rough=0.46))
    # wood under leather, with a groove for the wire that winds round it
    low, pitch = -0.066, 0.0118
    turns, m = (top - 0.003 - low) / pitch, 36
    z, a = np.meshgrid(np.linspace(low, top - 0.003, 110), np.arange(m) * 2 * np.pi / m, indexing="ij")
    swell = lambda z: np.interp(z, [low, -0.050, -0.030, 0.0, 0.040, top], [0.0150, 0.0142, 0.0144, 0.0158, 0.0144, 0.0138])
    r = swell(z) + 0.0013 * np.sin(np.pi * np.modf((z - low) / pitch - a / (2 * np.pi) + 1)[0]) ** 0.8
    v, f = np.stack([0.86 * r * np.cos(a), r * np.sin(a), z], -1).reshape(-1, 3), grid_faces(110, m, closed=True)
    fig.add("grip", v, outward(v, f), HIDE, tris=4200, density=1.3, grain=Leather(crack="#6b4630", scuff="#5b3d2a", much=0.3, worn=0.35, size=0.3, rough=0.6))
    few = 12 if figure.LIGHT else 28  # points for one turn
    for k in range(4):  # in four lengths, each short enough that the light copy leaves it alone
        w = np.linspace(k / 4, (k + 1) / 4, round(turns * few / 4) + 1) * (turns - 0.75) * 2 * np.pi
        h = low + pitch * w / (2 * np.pi)
        s = swell(h) + 0.0005
        wire = np.c_[0.86 * s * np.cos(w), s * np.sin(w), h]
        fig.add(f"wire{k}", *tube(wire, 0.0010, 4 if figure.LIGHT else 8, up=np.c_[0 * w, 0 * w, 0 * w + 1]), BRASS, metal=0.6, density=0.8, grain=Brass(old=0.5))
    cap = lambda q: smin(
        np.maximum(np.linalg.norm((q - vec(0, -0.001, -0.070)) / vec(0.0175, 0.0205, 0.0125), axis=1) - 1, 0 * q[:, 0] - 1) * 0.0125,
        np.linalg.norm(q - vec(0, -0.001, -0.0835), axis=1) - 0.0048,
        0.002,
    )
    fig.add("pommel", *surface(cap, (-0.022, -0.026, -0.092), (0.022, 0.024, -0.054), 0.0011), BLACK_IRON, tris=1600, metal=0.65, grain=Iron(rust=0.45, rough=0.42))


def _band(q, path, half, thick):
    """A flat strap along a path in the plane of the edge: half its width towards the sides, `thick` half its thickness."""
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
COCK = [  # as it stands after the shot: the disc round its screw, the neck, and the spur behind the upper jaw
    (503, 392),
    (506, 376),
    (514, 363),
    (529, 353),
    (550, 350),
    (566, 348),
    (573, 341),
    (572, 333),
    (563, 319),
    (558, 300),
    (558, 286),
    (563, 267),
    (571, 254),
    (574, 240),
    (581, 223),
    (593, 202),
    (595, 188),
    (594, 175),
    (600, 164),
    (610, 161),
    (620, 165),
    (624, 175),
    (621, 187),
    (615, 201),
    (611, 220),
    (609, 246),
    (640, 279),
    (634, 292),
    (622, 296),
    (616, 304),
    (603, 315),
    (613, 325),
    (623, 342),
    (627, 363),
    (623, 382),
    (610, 403),
    (590, 418),
    (564, 428),
    (538, 430),
    (518, 420),
    (507, 407),
]
FRIZZEN = [  # shut: the face the flint strikes, the lid under it, and the foot with a heel and a toe that turns on the screw
    (664, 338),
    (663, 326),
    (671, 318),
    (668, 296),
    (660, 268),
    (650, 236),
    (641, 206),
    (644, 199),
    (652, 200),
    (664, 228),
    (674, 256),
    (682, 284),
    (687, 308),
    (692, 319),
    (704, 325),
    (734, 325),
    (736, 338),
]
FOOT = [
    (728, 338),
    (732, 326),
    (758, 322),
    (777, 329),
    (789, 328),
    (796, 323),
    (801, 316),
    (808, 324),
    (804, 334),
    (796, 341),
    (784, 344),
    (779, 356),
    (776, 368),
    (768, 379),
    (759, 375),
    (749, 363),
    (742, 350),
]
GUARD = [
    (176, 666),
    (195, 632),
    (225, 598),
    (262, 563),
    (300, 533),
    (340, 511),
    (380, 501),
    (410, 501),
    (432, 511),
    (447, 532),
    (462, 556),
    (485, 573),
    (512, 582),
    (540, 583),
    (568, 577),
    (592, 562),
    (608, 540),
    (614, 515),
    (609, 493),
    (597, 476),
    (586, 464),
]
TRIGGER = [(528, 470), (529, 479), (521, 506), (517, 531), (515, 551), (509, 559), (503, 558), (502, 551), (508, 546), (509, 531), (507, 506), (501, 493), (500, 470)]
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


def _within(outline, step=0.0004, room=0.012):
    """signed() for one outline, worked out once on a grid: a field asks for the same places again at every depth."""
    o = np.asarray(outline, float)
    lo = o.min(0) - room
    y, z = (lo[k] + step * np.arange(int((np.ptp(o[:, k]) + 2 * room) / step) + 2) for k in (0, 1))
    far = np.stack([signed(o, np.full(len(z), a), z) for a in y])
    return lambda a, b: map_coordinates(far, [(a - lo[0]) / step, (b - lo[1]) / step], order=1, mode="nearest")


def _bar(line, half, low, high, bevel=0.0005):
    """A flat band bent along a line in the plane of the lock. line: its middle, half: half its thickness at each place,
    low, high: how far out it begins and ends. A surface of so thin a thing would be full of holes and dents."""
    p, h = np.asarray(line, float), np.asarray(half, float)
    way = unit(np.gradient(p, axis=0))
    side, b = np.c_[-way[:, 1], way[:, 0]], np.minimum(bevel, 0.45 * h)
    corners = [(low + b, -h), (high - b, -h), (high, b - h), (high, h - b), (high - b, h), (low + b, h), (low, h - b), (low, b - h)]
    v = np.stack([np.c_[x + 0 * h, p + side * u[:, None]] for x, u in corners], 1).reshape(-1, 3)
    ends = np.array([[0, 1, 2, 3], [0, 3, 4, 7], [4, 5, 6, 7]])
    return v, np.concatenate([grid_faces(len(p), 8, closed=True), ends, ends[:, ::-1] + 8 * (len(p) - 1)])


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
    """A sea service pistol: walnut, a flintlock, brass mounts, a wooden ramrod and a hook for the belt.
    It is ready to fire: cock drawn back, steel shut over the pan. Shape key "fired": the cock down, the steel thrown open."""
    put = lambda name, v, f, paint, **k: fig.add(name, _held(v), outward(_held(v), f), paint, **k)
    solid = lambda field, lo, hi, step: surface(lambda q: field(*q.T), lo, hi, step)
    few = figure.LIGHT
    iron = lambda **k: dict(metal=0.7, grain=Iron(rust=0.35, rough=0.42), **k)
    brass = lambda old=0.6: dict(metal=0.6, grain=Brass(old=old))
    axis = _place([(655, 345), (1805, 395)])  # the middle of the barrel
    y0, y1 = axis[:, 0]
    mid = lambda y: np.interp(y, axis[:, 0], axis[:, 1])
    thick = lambda y: np.interp(y, [y0 + 0.014, y1 - 0.006], [0.0128, 0.0102])

    # --- the wood. Along the barrel its outline is drawn higher and longer than it is, and then cut off: so it keeps its full
    # width up to the rim and to its end, and holds the barrel
    top, end = _place([(640, 303), (700, 318), (900, 345), (1200, 357), (1500, 370), (1800, 384)]), _place((1792, 420))[0]
    whole = [(1890, 300), (1500, 300), (1200, 300), (900, 300), (790, 300), (700, 299), (650, 299), *STOCK[7:-2], (1890, 455)]
    body = _place(rounded(whole))
    in_body, in_lock = _within(body, 0.0005), _within(_place(rounded(LOCK)))
    half = lambda y: np.interp(
        y,
        _place([(p, 480) for p in (-27, 30, 90, 150, 230, 330, 420, 520, 860, 960, 1250, 1790)])[:, 0],
        [0.0225, 0.0245, 0.0225, 0.0185, 0.0165, 0.0168, 0.0188, 0.0196, 0.0196, 0.0180, 0.0158, 0.0144],
    )

    def stock(x, y, z, grow=0.0):
        d, w = in_body(y, z) + grow, half(y) + grow
        h = np.minimum(0.017, 0.92 * w)
        r = np.sqrt((x / w) ** 2 + np.clip((h - d) / h, 0, None) ** 2)
        return np.maximum((r - 1) * h, -d)

    lock, flat = _place(rounded(LOCK)), 0.0205  # the panel under the lock is flat
    rod_line = _place([(1190, 469), (1795, 471)])
    ramrod = lambda y: np.interp(y, rod_line[:, 0], rod_line[:, 1])
    wide_rod = lambda y: np.interp(y, _place([(1690, 470), (1700, 470), (1760, 470), (1785, 470)])[:, 0], [0.0040, 0.0046, 0.0052, 0.0063])
    pan, deep = _place((699, 338)), (0.0089, 0.0072)  # its middle at the rim, half its length and its depth

    def bowl(x, y, z, less=0.0, reach=0.0310):
        """A boat across the lock: from the barrel outwards, rounded at its outer end."""
        e = np.sqrt(((y - pan[0]) / (deep[0] - less)) ** 2 + (np.minimum(z - pan[1], 0) / (deep[1] - less)) ** 2 + (np.maximum(x - 0.0225, 0) / (reach - 0.0225 - less)) ** 2)
        return (e - 1) * (deep[1] - less)

    def wood(x, y, z):
        panel = -in_lock(y, z) - 0.0045
        out = smin(stock(x, y, z), np.maximum(np.maximum(panel, np.abs(x) - flat), 0.004 - in_body(y, z)), 0.006)
        rim = np.where(y > y0, z - np.interp(y, top[:, 0], top[:, 1]), -1)
        out = smax(smax(out, rim, 0.0016), y - end, 0.0016)
        bed = np.maximum(np.hypot(x, z - mid(y)) - thick(y) + 0.0003, y0 - y)  # it bites a little into the barrel: no gap anywhere
        rod = np.maximum(np.hypot(x, z - ramrod(y)) - wide_rod(y) - 0.0001, rod_line[0, 0] - y)
        slot = box(np.c_[x, y, z], (0, *_place((514, 478))), (0.0042, 0.0062, 0.0060), 0.001)
        for hole in (bed, rod, slot, np.maximum(bowl(x, y, z) - 0.0003, 0.004 - x)):
            out = smax(out, -hole, 0.0011)
        return out

    lo, hi = body.min(0), np.r_[end, body[:, 1].max()]
    way = _held((0, 1, 0.15))
    put(
        "stock",
        *solid(wood, (-0.030, lo[0] - 0.004, lo[1] - 0.004), (0.030, hi[0] + 0.002, hi[1] + 0.004), 0.0008),
        Calm(WALNUT, form=1.5, middle=0.50, size=0.016, stretch=10, worn=0.30, way=way),
        tris=6500,
        density=1.0,
        grain=Timber(way=way, oil=0.4),
    )
    # a brass cap over the butt, with a tongue up each side
    in_cap = _within(_place(rounded([(-70, 588), (-14, 595), (22, 601), (60, 590), (88, 571), (106, 578), (105, 605), (96, 645), (97, 678), (113, 702), (152, 718), (190, 780), (-70, 780)], 3)))
    cap = lambda x, y, z: smax(stock(x, y, z, 0.0005), -in_cap(y, z), 0.0010)
    a, b = _place([(-40, 760), (170, 555)])
    put("cap", *solid(cap, (-0.028, a[0], a[1]), (0.028, b[0], b[1]), 0.0008), BRASS, tris=1700, **brass(0.5))

    # --- the barrel, turned round its middle: rings at the breech, a ring at the muzzle, and in again along the bore
    ring = lambda at, w, h: [(at - w, 0.0), (at - 0.6 * w, 0.7 * h), (at, h), (at + 0.6 * w, 0.7 * h), (at + w, 0.0)]
    breech = [(y0 + a, thick(y0 + a) + b) for a, b in [(0.0, -0.0008), (0.0006, 0.0), *ring(0.0042, 0.0007, 0.0005), *ring(0.0128, 0.0006, 0.0004), *ring(0.0142, 0.0006, 0.0004)]]
    along = [(y, thick(y)) for y in np.linspace(y0 + 0.022, y1 - 0.0065, 12)]
    mouth = [
        (y1 - 0.0055, thick(y1) + 0.0002),
        (y1 - 0.0045, thick(y1) + 0.0008),
        (y1 - 0.0008, thick(y1) + 0.0008),
        (y1, thick(y1) + 0.0001),
        (y1, 0.0074),
        (y1 - 0.0007, 0.0068),
        (y1 - 0.015, 0.0068),
        (y1 - 0.045, 0.0068),
    ]
    y, r = np.array([(y0, 0.0001), *breech, *along, *mouth, (y1 - 0.045, 0.0001)]).T
    a = np.linspace(0, 2 * np.pi, 18 if few else 44, endpoint=False)
    v = np.stack([np.outer(r, np.cos(a)), np.repeat(y[:, None], len(a), 1), mid(y)[:, None] + np.outer(r, np.sin(a))], -1).reshape(-1, 3)
    way = _held((0, 1, 0))
    vent = np.array([0.0124, *_place((698, 336))])
    vent = _held(vent)
    inside = lambda q: (_held((0, y1, 0)) - q) @ way  # metres from the mouth inwards
    inner = lambda q, n: edge(0.0072 - np.linalg.norm(np.cross(q - _held((0, y1, mid(y1))), way), axis=1), 0.0004) * np.interp(inside(q), [0, 0.004, 0.020, 0.050, 0.051], [0.35, 0.6, 1, 1, 0])
    hole = lambda q, n: edge(0.0012 - np.linalg.norm(q - vent, axis=1), 0.0002)
    soot = lambda q, n: 0.35 * np.clip(1 - np.linalg.norm(q - vent, axis=1) / 0.010, 0, 1) ** 1.5
    black = Calm(["#0b0a0a", "#121111", "#1b1918"], form=0.5, worn=0.05)
    grey = Calm(["#33373a", "#4e5356", "#6b6f70", "#898c8a", "#adaea8"], form=1.8, size=0.022, way=way)
    put("barrel", v, grid_faces(len(y), len(a), closed=True), Over(grey, (inner, black), (soot, black), (hole, black)), sharp=50, density=1.0, **iron())
    # its tongue lies in the wood, level with it, and a screw goes through it
    tail = _place([(478, 312), (674, 297)])
    tang = lambda x, y, z: smax(smax(stock(x, y, z, 0.0004), -stock(x, y, z, 0.0004) - 0.004, 0.0004), np.maximum(np.hypot(x, np.minimum(y - tail[0, 0] - 0.0058, 0)) - 0.0058, y - tail[1, 0]), 0.0006)
    put("tang", *solid(tang, (-0.008, tail[0, 0] - 0.002, tail[0, 1] - 0.012), (0.008, tail[1, 0] + 0.002, tail[1, 1] + 0.004), 0.0005), STEEL_GREY, tris=560, flat=True, **iron())

    # --- the lock
    def plate(name, outline, low, high, paint=LOCK_IRON, step=0.0005, bevel=0.0010, holes=(), more=None, room=(), grain=None, rounds=2, **k):
        """A piece on the lock side, cut from an outline in the picture. low, high: how far out it begins and ends.
        more(x, y, z, field): what is joined to it, room: places in the picture that this reaches."""
        o = _place(rounded(outline, rounds))
        in_o = _within(o, 0.0003)

        def field(x, y, z):
            d = -in_o(y, z)
            for at, size in holes:
                d = smax(d, size * PIXEL - np.hypot(*(np.c_[y, z] - _place(at)).T), bevel)
            d = smax(d, np.abs(x - (low + high) / 2) - (high - low) / 2, bevel)
            return d if more is None else more(x, y, z, d)

        side, whole = 0.012 if more else 0.002, np.concatenate([o, _place(room)]) if len(room) else o
        v, f = solid(field, (low - side, *(whole.min(0) - 0.002)), (high + side, *(whole.max(0) + 0.002)), step)
        place(name, v, f, paint, **{**iron(density=1.4), "flat": True, **({"grain": grain} if grain else {}), **k})

    def turned(v, about, degrees):
        a, c = _place(about), math.radians(degrees)
        e = v[:, 1:] - a
        return np.c_[v[:, 0], a + np.stack([e[:, 0] * math.cos(c) - e[:, 1] * math.sin(c), e[:, 0] * math.sin(c) + e[:, 1] * math.cos(c)], 1)]

    def place(name, v, f, paint, moves=None, **k):
        """moves: (which way it goes, its screw, degrees). A part that moves neither throws nor takes painted shade: it would stay behind."""
        if moves:
            how, about, degrees = moves
            shot = v if how == "cock" else turned(v, about, degrees)
            v = turned(v, about, degrees) if how == "cock" else v
            k.update(morphs={"fired": _held(shot) - _held(v)}, apart=1 if how == "cock" else 2)
        put(name, v, f, paint, **k)

    def screw(name, at, size, high, way=(1, 0, 0), slot=(0.6, 0.8), moves=None):
        """A round head with a slot across it. at: the middle of its foot, size: its radius, high: how far it stands out."""
        way = unit(np.asarray(way, float))
        s = np.cross(way, (0, 0, 1) if abs(way[2]) < 0.9 else (0, 1, 0))
        s, t = unit(s), np.cross(way, unit(s))
        cut = s * slot[0] + t * slot[1]
        rise = np.array([-0.0010, 0.55 * high, 0.85 * high, high, high + 0.00005])
        v, f = tube(at + rise[:, None] * way, np.c_[np.array([1, 1, 0.82, 0.45, 0.02]) * size] * np.ones((1, 2)), 10 if few else 20, up=s)
        groove = lambda q, n: edge(0.13 * size - np.abs((q - _held(at)) @ _held(np.cross(way, cut))), 0.0002) * ((q - _held(at)) @ _held(way) > 0.3 * high)
        if moves:
            a, b = _held(turned(np.stack([at, at + np.cross(way, cut)]), *moves[1:]))
            groove = lambda q, n: edge(0.13 * size - np.abs((q - a) @ (b - a)), 0.0002)
        place(name, v, f, Over(LOCK_IRON, (groove, black)), moves=moves, **iron(density=1.6))

    out, lane = flat + 0.0022, 0.0225  # the face of the lock plate, and the middle of all that works together over the pan
    back, shut = ("cock", (541, 388), 60.0), ("steel", (758, 351), -63.0)
    flat_way = np.stack([_held((0, 1, 0)), _held((0, 0, 1))])
    line = lambda q: signed(lock, q @ flat_way[0], q @ flat_way[1])
    engraved = Over(LOCK_IRON, (lambda q, n: 0.75 * edge(0.00022 - np.abs(line(q) - 0.0016), 0.0002), black))
    plate("lock", LOCK, flat - 0.001, out, paint=engraved, tris=1300, bevel=0.0007, step=0.0005, more=lambda x, y, z, d: smax(d, -bowl(x, y, z) - 0.0008, 0.0003))  # it makes room for the pan

    screw("tang_screw", np.r_[0, _place((552, 301.5))], 0.0046, 0.0008, way=(0, 0, 1))

    # the cock: a clamp. Both jaws lie along one line, the stone between them wrapped in leather, and a screw pulls them together
    along_, up_ = np.array([0.720, 0.694]), np.array([0.694, -0.720])  # in the picture: towards the edge of the stone, and across it to the upper jaw
    grip = np.array([607.0, 250.0])  # where the lower jaw begins, on its upper face
    frame = lambda y, z, o: ((np.c_[y, z] - _place(o)) @ (_place(grip + along_) - _place(grip)) / PIXEL, (np.c_[y, z] - _place(o)) @ (_place(grip + up_) - _place(grip)) / PIXEL)
    gap = 0.0074

    def jaw(x, y, z, o, turn):
        """A leaf, flat towards the stone and round behind."""
        s, u = frame(y, z, o)
        u, full = u * turn, curve([-0.004, 0.0, 0.007, 0.014, 0.0205, 0.0225], [0.0006, 0.0018, 0.0034, 0.0029, 0.0010, 0.0004])(s)
        wide = curve([-0.004, 0.0, 0.006, 0.015, 0.0205, 0.0225], [0.0045, 0.0062, 0.0080, 0.0078, 0.0055, 0.0030])(s)
        e = np.sqrt((np.minimum(u + 0.0012, 0) / full) ** 2 + (np.abs(x - lane) / wide) ** 3)  # its rim is 1 mm thick
        return np.maximum(smax((e - 1) * full, u, 0.0005), np.maximum(-0.004 - s, s - 0.0225))

    lower = lambda x, y, z, d: smin(d, jaw(x, y, z, grip, 1), 0.0016)
    plate("cock", COCK, out + 0.0003, out + 0.0055, holes=[((596, 289), 17)], more=lower, room=[(672, 316), (590, 240)], moves=back, tris=2400, bevel=0.0016)
    over = grip + up_ * gap / PIXEL
    a, b = _place(over + along_ * 35) - 0.018, _place(over + along_ * 35) + 0.018
    place("jaw", *solid(lambda x, y, z: jaw(x, y, z, over, -1), (lane - 0.010, *a), (lane + 0.010, *b), 0.0007), LOCK_IRON, moves=back, tris=700, **iron(density=1.4))
    # the stone: split, not ground, so it is a body of flat faces that meet in sharp corners. Each: which way it looks (across,
    # up towards the upper jaw, along to the edge) and how far it is from the middle
    faces = [(1, 0.06, 0.04, 72), (-1, -0.05, 0.05, 72), (0.04, 1, 0, 29), (0.03, -1, 0.02, 29), (0, 0.05, -1, 118)]
    faces += [(0.02, 0.92, 0.39, 49), (-0.20, 0.88, 0.43, 53), (0.24, 0.86, 0.45, 56), (0.05, -0.90, 0.43, 55), (-0.30, -0.84, 0.45, 61), (0.36, -0.80, 0.48, 65)]  # the edge
    faces += [(0.62, 0.70, 0.34, 76), (-0.66, 0.68, 0.32, 74), (0.70, -0.62, 0.35, 82), (-0.72, -0.60, 0.34, 80), (0.91, 0.10, 0.40, 106), (-0.93, 0.05, 0.36, 101), (0.6, 0.7, -0.4, 84)]
    faces = np.array(faces, float)
    faces[:, 3] *= -1e-4
    corners = HalfspaceIntersection(faces, np.zeros(3)).intersections
    s, u = corners[:, 2] + 0.0186, corners[:, 1] + gap / 2
    v = np.c_[corners[:, 0] + lane, _place(grip) + s[:, None] * ((_place(grip + along_) - _place(grip)) / PIXEL) + u[:, None] * ((_place(grip + up_) - _place(grip)) / PIXEL)]
    t = ConvexHull(corners).simplices
    a, b, c = _held(v)[t.T]
    t = np.where((np.cross(b - a, c - a) * (a + b + c - 3 * _held(v).mean(0))).sum(1, keepdims=True) > 0, t, t[:, ::-1])
    place("flint", v, t[:, [0, 1, 2, 2]], FLINT, moves=back, sharp=12, density=1.8, rough=0.35)

    def wrap(x, y, z):
        s, u = frame(y, z, grip + up_ * gap / PIXEL / 2)
        pad = box(np.c_[x - lane, s - 0.0145, u], (0, 0, 0), (0.0080, 0.0095, 0.0038), 0.0016)
        return np.maximum(pad, -np.maximum(np.abs(u) - 0.0027, 0.0065 - s))

    a, b = _place(grip + along_ * 50 + up_ * 14) - 0.022, _place(grip + along_ * 50 + up_ * 14) + 0.022
    place("wrap", *solid(wrap, (lane - 0.010, *a), (lane + 0.010, *b), 0.0007), HIDE, moves=back, tris=420, density=1.2, rough=0.9)
    # the screw through both jaws, its thread, and the ball with a hole for a pin
    low, ball = np.r_[lane, _place((598, 285))], np.r_[lane, _place((665, 169))]
    t = np.linspace(0, 1, 9 if few else 60)
    worm = 0.0021 + (0 if few else 0.00035 * np.sin(t * 2 * np.pi * 14))
    place("thread", *tube(low + (ball - low) * 0.62 * t[:, None], np.c_[worm, worm], 6 if few else 12, up=(1, 0, 0)), LOCK_IRON, moves=back, **iron(density=1.2))
    neck = low + (ball - low) * np.array([0.60, 0.61, 0.70, 0.72, 0.78, 0.92])[:, None]
    ring_ = [0.0030, 0.0042, 0.0042, 0.0032, 0.0028, 0.0036]
    knob = lambda x, y, z: smax(smin(chain(np.c_[x, y, z], neck, ring_, 0.0004), np.linalg.norm(np.c_[x, y, z] - ball, axis=1) - 0.0050, 0.0016), 0.0022 - np.hypot(y - ball[1], z - ball[2]), 0.0008)
    a, b = np.minimum(neck[0], ball) - 0.007, np.maximum(neck[0], ball) + 0.007
    place("jaw_screw", *solid(knob, a, b, 0.0007), LOCK_IRON, moves=back, tris=620, **iron(density=1.2))
    screw("cock_screw", np.r_[out + 0.0052, _place((541, 388))], 23 * PIXEL, 0.0030, slot=(0.45, 0.89), moves=back)

    # the pan: a hollow from the barrel to the outer end, a shield behind it, and an arm that holds the screw of the steel
    in_arm = _within(_place(rounded([(712, 338), (738, 337), (757, 334), (770, 338), (776, 350), (771, 363), (757, 369), (736, 368), (712, 362)])), 0.0003)
    in_shield = _within(_place(rounded([(650, 318), (656, 316), (662, 330), (672, 342), (668, 350), (657, 340)])), 0.0003)

    def basin(x, y, z):
        d = np.maximum(bowl(x, y, z), 0.0112 - x)
        d = smin(d, smax(-in_arm(y, z), np.abs(x - out - 0.0064) - 0.0014, 0.0008), 0.0012)
        d = smin(d, smax(-in_shield(y, z), np.abs(x - 0.0220) - 0.0080, 0.0008), 0.0010)
        rim = np.where(np.abs(y - pan[0]) < deep[0] + 0.0002, z - pan[1], -1)
        return smax(smax(d, rim, 0.0005), -bowl(x, y, z, 0.0016), 0.0006)

    a, b = _place([(646, 372), (780, 312)])
    burnt = lambda q, n: 0.7 * np.clip(1 - np.linalg.norm(q - _held((0.0210, *_place((699, 346)))), axis=1) / 0.0085, 0, 1) ** 0.7
    place("pan", *solid(basin, (0.0105, *a), (0.0330, *b), 0.0006), Over(LOCK_IRON, (burnt, black)), tris=1500, **iron(density=1.4))
    screw("steel_screw", np.r_[out + 0.0076, _place((758, 351))], 13 * PIXEL, 0.0022, slot=(0.7, -0.7))

    # the steel: lid and striking face in one piece, and a narrow foot between the lock plate and the arm of the pan
    in_foot = _within(_place(rounded(FOOT)), 0.0003)

    def with_foot(x, y, z, d):
        corner = np.hypot(np.maximum(np.abs(x - lane) - 0.0045, 0), np.maximum(z - _place((643, 216))[1], 0)) - 0.0040
        d = np.maximum(d, corner)  # round at the top
        return smin(d, smax(-in_foot(y, z), np.abs(x - out - 0.0024) - 0.0022, 0.0007), 0.0016)

    plate("steel", FRIZZEN, lane - 0.0085, lane + 0.0085, more=with_foot, room=FOOT, moves=shut, tris=2000, bevel=0.0009)
    # its spring: a flat band, bent over at the front. The heel rests on it while the steel is shut, the toe when it is open
    c, u = splprep(_place([(728, 378), (768, 380), (800, 388.5), (850, 397), (880, 401), (893, 408), (893, 418), (880, 423), (800, 424), (757, 424), (702, 421)]).T, s=0)
    t = np.unique(np.r_[np.linspace(0, 1, 9 if few else 16), np.linspace(u[4], u[7], 7 if few else 14)])
    place("spring", *_bar(np.stack(splev(t, c), 1), np.interp(t, u, [2.0, 3.5, 4.0, 4.0, 4.0, 4.5, 4.5, 4.0, 4.0, 4.5, 1.5]) * PIXEL, out - 0.0003, out + 0.0044), LOCK_IRON, **iron(density=1.4))
    screw("spring_screw", np.r_[out + 0.0040, _place((757, 424))], 14 * PIXEL, 0.0024, slot=(0.1, 1.0))
    for k, at in enumerate([(717, 395), (491, 372), (487, 401)]):  # ends of the pins that hold the works inside
        screw(f"pin{k}", np.r_[out - 0.0002, _place(at)], 6 * PIXEL, 0.0009)

    # --- below: the trigger in its slot, and the guard, one even bow of brass
    pull = _place(rounded(TRIGGER))
    in_pull = _within(pull, 0.0003)
    v, f = solid(lambda x, y, z: smax(-in_pull(y, z), np.abs(x) - 0.0034, 0.0011), (-0.0045, *(pull.min(0) - 0.002)), (0.0045, *(pull.max(0) + 0.002)), 0.0006)
    put("trigger", v, f, LOCK_IRON, tris=360, **iron())

    def strap(name, line, wide, thin=0.0015, rounds=70):
        c, _ = splprep(_place(line).T, s=2e-7 * len(line))
        t = np.linspace(0, 1, rounds // 3 if few else rounds)
        p = np.stack(splev(t, c), 1)
        w = np.interp(t, np.linspace(0, 1, len(wide)), wide)
        put(name, *tube(np.c_[0 * t, p], np.c_[np.minimum(thin, 0.5 * w), w], 8 if few else 14, up=(1, 0, 0)), BRASS, density=1.0, **brass())

    strap("guard", GUARD, [0.0015, 0.0050, 0.0058, 0.0052, 0.0045, 0.0055, 0.0062, 0.0062, 0.0058, 0.0050])
    strap("guard_horn", [(450, 527), (449, 508), (458, 492), (474, 482), (492, 474), (508, 464)], [0.0040, 0.0042, 0.0045], rounds=18)
    strap("guard_tail", [(572, 466), (600, 474), (650, 475), (700, 473), (760, 473), (790, 474), (820, 472)], [0.0050, 0.0050, 0.0052, 0.0046, 0.0060, 0.0030, 0.0008], rounds=30)

    # --- the ramrod in its groove, with a brass tip, in two brass pipes
    lathe = lambda name, xs, r, paint, sides, **k: put(name, *tube(np.c_[0 * xs, xs, ramrod(xs)], np.c_[r, r], sides // 2 if few else sides, up=(0, 0, 1)), paint, **k)
    at = lambda *p: _place([(q, 470) for q in p])[:, 0]
    way = _held((0, 1, 0))
    ash = Calm(["#3b2e20", "#54432f", "#6b5840", "#837055", "#9d8a69"], size=0.010, stretch=10, worn=0.3, way=way)
    lathe("ramrod", at(1195, 1300, 1400, 1500, 1600, 1700), np.full(6, 0.0040), ash, 14, grain=Timber(way=way, oil=0.3))
    lathe("tip", at(1698, 1700, 1715, 1760, 1785, 1797, 1800), np.array([0.0040, 0.0046, 0.0046, 0.0052, 0.0063, 0.0062, 0.0050]), BRASS, 18, **brass(0.4))
    lathe("pipe", at(1366, 1368, 1378, 1382, 1486, 1490, 1500, 1502), np.array([56, 64, 64, 57, 57, 64, 64, 56]) * 1e-4, BRASS, 20, **brass())
    lathe("tail_pipe", at(1150, 1165, 1190, 1205, 1236, 1240, 1249, 1251), np.array([6, 30, 52, 60, 60, 66, 66, 58]) * 1e-4, BRASS, 20, **brass())

    # the other side: a brass plate, and over it the long iron hook that hangs on a belt
    def plaque(name, outline, middle, half, paint, step=0.0008, **k):
        """A flat piece on the other side. middle: how far out it lies, also as a function of the place along the barrel."""
        o = _across(rounded(outline))
        in_o = _within(o, 0.0003)
        x0 = middle if callable(middle) else lambda y: middle + 0 * y
        far = x0(np.linspace(o[:, 0].min(), o[:, 0].max(), 60))
        field = lambda x, y, z: smax(-in_o(y, z), np.abs(-x - x0(y)) - half, min(half, 0.0012))
        lo, hi = (-far.max() - half - 0.002, *(o.min(0) - 0.002)), (-far.min() + half + 0.002, *(o.max(0) + 0.002))
        put(name, *solid(field, lo, hi, step), paint, metal=0.65, density=1.2, flat=True, **k)

    plaque("side_plate", SIDE, flat + 0.0006, 0.0016, BRASS, tris=420, grain=Brass(old=0.6))
    y, out = _across([(801, 230), (690, 230), (640, 230), (520, 230), (300, 230), (130, 230), (75, 230)])[:, 0], [0.0038, 0.0038, 0.0044, 0.0064, 0.0070, 0.0046, 0.0060]
    plaque("belt_hook", HOOK, lambda q: curve(y, out)(q) + flat, 0.0017, STEEL_GREY, step=0.0009, tris=900, grain=Iron(rust=0.45, rough=0.4))
    screw("hook_screw", np.r_[-flat - 0.0040, _across((684, 200))], 0.0050, 0.0036, way=(-1, 0, 0))
    screw("side_screw", np.r_[-flat - 0.0010, _across((451, 243))], 0.0044, 0.0024, way=(-1, 0, 0))


def boarding_axe(fig):
    """A one-handed axe with a spike behind, for ropes, doors and heads. The haft of ash goes through the eye of the head and is
    held by a wedge; iron straps keep the head on it."""
    low, top = -0.15, 0.40
    end = top + 0.0275  # it stands out of the eye a little
    z = np.linspace(low, end, 48)
    bow = lambda z: 0.006 * np.sin((np.minimum(z, top - 0.03) - low) / (top - low) * 2.6)
    r = np.interp(
        z, [low, low + 0.004, low + 0.014, low + 0.035, low + 0.08, 0.02, 0.18, top - 0.03, end - 0.002, end], [0.0150, 0.0185, 0.0198, 0.0180, 0.0150, 0.0158, 0.0145, 0.0155, 0.0152, 0.0144]
    )
    hand = lambda q: np.exp(-(((q[:, 2] - 0.0) / 0.10) ** 2))
    fig.add("haft", *tube(np.c_[0 * z, bow(z), z], np.c_[r * 0.78, r * 1.08], 28, up=(0, 1, 0)), ASH, density=1.0, sharp=50, grain=Timber(oil=0.5, pores=0.35, held=hand))
    # tarred cord wound round the grip, both ends tucked under the last turn
    turns, few = 15, 14 if figure.LIGHT else 30
    a = np.linspace(0, 1, turns * few + 1)
    w, up_ = a * 2 * np.pi * turns, -0.050 + 0.098 * a
    s = np.interp(up_, z, r) + 0.0016 - 0.0052 * (1 - np.clip(np.minimum(a, 1 - a) * turns / 0.45, 0, 1)) ** 2
    rope = np.c_[s * 0.80 * np.cos(w), bow(up_) + s * 1.06 * np.sin(w), up_]
    along = np.r_[0, np.cumsum(np.linalg.norm(np.diff(rope, axis=0), axis=1))]
    tree, run = cKDTree(rope), unit(np.gradient(rope, axis=0))

    def laid(q):
        i = tree.query(q)[1]
        e, out = q - rope[i], rope[i] - np.c_[0 * up_, bow(up_), up_][i]
        return along[i] + (e * run[i]).sum(1), np.arctan2(e[:, 2], (e * out).sum(1) / np.linalg.norm(out, axis=1))

    for k in range(5):  # in lengths short enough that the light copy leaves them alone
        i = slice(k * 3 * few, (k + 1) * 3 * few + 1)
        fig.add(f"cord{k}", *tube(rope[i], (0.0031, 0.0035), 6 if figure.LIGHT else 12, up=np.c_[0 * a, 0 * a, 0 * a + 1][i]), CORD, rough=0.95, density=0.9, grain=Twisted(laid))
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
    outline, spike = rounded(outline, 3), rounded(spike)
    ring = np.concatenate([outline, outline[:1]])
    dense = np.concatenate([a_ + (b_ - a_) * np.linspace(0, 1, 9)[:-1, None] for a_, b_ in zip(ring[:-1], ring[1:])])
    cutting = cKDTree(dense[(dense[:, 0] < -0.1195) & (dense[:, 1] > top - 0.0715) & (dense[:, 1] < top + 0.0595)])
    far = lambda q: cutting.query(q[:, 1:])[0]
    body = curve([-0.140, -0.100, -0.050, -0.022, -0.012, 0.004, 0.018, 0.030, 0.060, 0.147], [0.0056, 0.0060, 0.0085, 0.0135, 0.0170, 0.0185, 0.0170, 0.0120, 0.0095, 0.0012])
    ground = lambda q: np.minimum(body(q[:, 1]), 0.0003 + 0.17 * far(q))  # half its thickness: thin along the whole edge, to both corners
    built = lambda q: np.maximum(ground(q), 0.0016)  # as thick as the grid can carry, and drawn thin afterwards
    eye = lambda q: (np.hypot(q[:, 0] / (0.0154 * 0.78 + 0.0003), (q[:, 1] - bow(top)) / (0.0154 * 1.08 + 0.0003)) - 1) * 0.0120

    def head(q):
        cheek = smax(-signed(outline, q[:, 1], q[:, 2]), np.abs(q[:, 0]) - built(q), 0.0012)
        point = smax(-signed(spike, q[:, 1], q[:, 2]), np.abs(q[:, 0]) - built(q), 0.004)
        return smax(smin(cheek, point, 0.004), -eye(q), 0.0010)

    v, f = surface(head, (-0.024, -0.140, top - 0.080), (0.024, 0.152, top + 0.068), 0.0012)
    v[:, 0] *= np.where(v[:, 1] < -0.03, ground(v) / built(v), 1)
    sharp = lambda q: edge(0.015 - far(q) + 0.0010 * np.sin(q[:, 2] * 63) + 0.0005 * np.sin(q[:, 2] * 151), 0.0008)
    iron = Calm(IRON, form=1.6, middle=0.42, size=0.026, worn=0.16, way=(0, 1, 0))
    bright = Calm(["#7f8687", "#a4a9a7", "#c9cbc5"], form=0.4, size=0.022, worn=0.12)

    def paint(q, n, guide):
        base, *rest = iron(q, n, guide)
        return base + (bright(q, n, guide)[0] - base) * (0.95 * sharp(q))[:, None], *rest

    fig.add("head", v, f, paint, tris=5200, metal=0.65, density=1.5, grain=Iron(rust=0.45, rough=0.42, clean=sharp))
    for s in (1, -1):  # straps down the haft, each with three rivets
        h = np.linspace(top - 0.135, top - 0.012, 16)
        x = s * (np.interp(h, z, r) * 0.78 + 0.0002)
        fig.add("strap", *tube(np.c_[x, bow(h), h], np.c_[np.r_[0.0030, 0.0066, np.full(14, 0.0078)], np.full(16, 0.0015)], 14, up=(s, 0, 0)), BLACK_IRON, metal=0.6, grain=Iron(rust=0.5))
        for h in (top - 0.120, top - 0.080, top - 0.040):
            x = s * (np.interp(h, z, r) * 0.78 + 0.0012)
            y = np.array([-0.0002, 0.0008, 0.0015, 0.0019, 0.0020])
            fig.add(
                "rivet",
                *tube(np.c_[x + s * y, 0 * y + bow(h), 0 * y + h], np.c_[[0.0036, 0.0034, 0.0025, 0.0012, 0.0002]] * np.ones((1, 2)), 18, up=(0, 0, 1)),
                Calm(IRON, middle=0.68),
                metal=0.65,
                grain=Iron(rust=0.3),
            )
    y = np.linspace(-0.0125, 0.0125, 8)
    fig.add("wedge", *tube(np.c_[0 * y, y + bow(end), 0 * y + end - 0.0004], np.c_[np.full(8, 0.0013), np.full(8, 0.0011)], 8, up=(1, 0, 0)), BLACK_IRON, metal=0.6, density=0.6, grain=Iron(rust=0.6))


def knife(fig):
    """A sailor's knife: a broad blade with one edge. Its iron goes on as a tang between two scales of boxwood, held by three
    flush pins, with an iron bolster in front."""
    top, long = 0.062, 0.185
    rows = []
    for t in np.linspace(0, 1, 40):
        rise, clip = np.clip((t - 0.55) / 0.45, 0, 1) ** 2.0, 0.006 * np.clip((t - 0.62) / 0.38, 0, 1) ** 1.2
        back = 0.013 - clip
        front = -0.0165 + (back - 0.0005 + 0.0165) * rise
        rows.append((top - 0.004 + (long + 0.004) * t, back, front, np.interp(t, [0, 0.7, 1], [0.0048, 0.0034, 0.0012]), 0.0))
    v, f = blade(rows, nicks=[(0.118, 0.0032, 0.0008), (0.166, 0.0015, 0.0010)])
    paint, iron = honed(rows, 0.0085)
    fig.add("blade", v, f, paint, metal=0.55, sharp=28, density=1.4, grain=iron)
    # the grip from the side: straight at the back, a belly for the palm, a beak that keeps the little finger from slipping
    side = rounded(
        [
            (0.0140, 0.056),
            (0.0140, 0.020),
            (0.0148, -0.020),
            (0.0140, -0.050),
            (0.0090, -0.0655),
            (-0.0060, -0.0690),
            (-0.0190, -0.0640),
            (-0.0205, -0.0560),
            (-0.0150, -0.0440),
            (-0.0165, -0.010),
            (-0.0150, 0.020),
            (-0.0160, 0.056),
        ],
        3,
    )
    half = curve([-0.070, -0.045, -0.010, 0.030, 0.056], [0.0098, 0.0104, 0.0112, 0.0102, 0.0100])
    inside = lambda q: signed(side, q[:, 1], q[:, 2])
    tang = 0.0017

    def scales(q):
        d, w = inside(q), half(q[:, 2])
        r = np.hypot(np.abs(q[:, 0]) / w, np.clip((0.0085 - d) / 0.0085, 0, None))
        return smax(np.maximum((r - 1) * 0.0085, -d), tang - np.abs(q[:, 0]), 0.0005)

    lo, hi = np.array([-0.013, side[:, 0].min() - 0.002, side[:, 1].min() - 0.002]), np.array([0.013, side[:, 0].max() + 0.002, side[:, 1].max() + 0.002])
    v, f = surface(scales, lo, hi, 0.0009)
    hand = lambda q: np.exp(-(((q[:, 2] + 0.005) / 0.045) ** 2))
    fig.add("grip", v, f, BOXWOOD, tris=2600, density=1.2, grain=Timber(oil=0.35, pores=0.4, pore="#24140a", held=hand))
    v, f = surface(lambda q: smax(-inside(q) - 0.0003, np.abs(q[:, 0]) - tang - 0.0004, 0.0006), lo, hi, 0.0008)
    fig.add("tang", v, f, BLACK_IRON, tris=700, metal=0.6, grain=Iron(rust=0.5))
    bolster = lambda q: smax(np.hypot(q[:, 0] / 0.0110, (q[:, 1] + 0.0010) / 0.0178) * 0.0110 - 0.0110, np.abs(q[:, 2] - 0.0575) - 0.0050, 0.0016)
    fig.add("bolster", *surface(bolster, (-0.014, -0.022, 0.050), (0.014, 0.020, 0.065), 0.0008), BLACK_IRON, tris=900, metal=0.65, density=1.2, grain=Iron(rust=0.4, rough=0.4))
    for h, y in ((-0.050, -0.001), (-0.010, -0.0005), (0.032, -0.0005)):
        for s in (1, -1):
            x = half(h) + np.array([-0.0010, 0.0000, 0.0003, 0.0004])
            fig.add(
                "pin",
                *tube(np.c_[s * x, 0 * x + y, 0 * x + h], np.c_[[0.0026, 0.0026, 0.0019, 0.0002]] * np.ones((1, 2)), 18, up=(0, 0, 1)),
                Calm(["#59360f", "#7f5118", "#a26e24"], middle=0.6),
                metal=0.6,
                grain=Brass(old=0.7, bright="#b98a45"),
            )


KINDS = {"cutlass": cutlass, "pistol": pistol, "boarding_axe": boarding_axe, "knife": knife}

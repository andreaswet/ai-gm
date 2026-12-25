"""Pirate captain: tricorne over a red bandana, long open coat, sash, wide boots.

Two sheets show him from the front, the side and behind, and his head from four sides, so nearly
nothing is guessed. The hat hides the top of his hair. Guesses: the lining of the coat and the
inside of the hat.

He is a test piece and will not be in the game (Andreas, 24 December 2026). These faults of his own
were found by the critic and stay: strips of the scarf show through the seam between crown and brim;
the trousers don't sit in the middle of the boots, and the boot tops stand 7 cm too far apart; the
knot of the sash is a lump and its ends are thin; the cuffs are closed tubes; the ears are half
buried; the face is about a tenth too wide at the cheekbones.
"""

import math

import numpy as np
from c3d import human
from c3d.beard import Flow, grown, skin_of
from c3d.beard import drawn as drawn_hair
from c3d.clumps import gradient
from c3d.drape import drape
from c3d.dress import (
    band,
    boot_top,
    braided,
    button,
    clipped,
    collar,
    drawn_boot,
    frayed,
    inwards,
    ironed,
    joined_edges,
    leaf,
    lined,
    part_of,
    parted,
    ribbon,
    rim,
    rolled,
    sheet_faces,
    sheet_of_cloth,
    skin_cloth,
    wrap,
)
from c3d.figure import Figure
from c3d.human import unit
from c3d.lids import Lids
from c3d.likeness import Hairs, Likeness, View, onto
from c3d.locks import Combed, Locks, on_page, resampled, through
from c3d.paint import Flat, Over, edge, signed
from c3d.portrait import POINTS, Sheet
from c3d.rig import Follow, Loose, Sewn
from c3d.sculpt import Relief, finer, folded, wedge
from c3d.shapes import curve, ellipsoid, facing, grid_faces, largest_piece, normals, smin, smooth, surface, thicken, tris, tube, vec
from c3d.strokes import Painted, Ramp
from c3d.wear import Along, Braid, Brass, Leather, Seam, Woven, cloudy, either, limb, round_trunk, traced
from scipy.ndimage import gaussian_filter, gaussian_filter1d
from scipy.spatial import cKDTree

HEIGHT = 1.905  # with the hat; he is 1.85 without it
HELD = "sword"
STYLE = "dark-caribbean"
INK, BRASS = "#1d1411", "#c08a37"
GREY = ["#2f241a", "#4a3b2e", "#6a5947", "#8a7761", "#a79379", "#c0ac91", "#d7c4a8"]
# every material is a ramp of close tones from dark to light, read off the sheet and laid on in strokes that follow the form
SLANT = ((-0.8, 0, -1), (-1.1, 0, -0.9), (-0.45, 0, -1), (0.25, 0, -1))
GOLD = Painted(["#854f17", "#a3671f", "#b97a27", "#cb8b37", "#e0a54f"], long=0.035, wide=0.0075, way=((1, 0, 0.2), (0.2, 0, 1)), form=1.3, vary=0.20, bristles=0.16)
SKIN = dict(torn=0.35, way=((-0.6, 0, -1), (0.5, 0, -1), (1, 0, -0.2)), form=0.7, bristles=0.05, tint=("#7a351c", 0.36), crisp=0.45)
HIDE = Painted(["#91512c", "#a35f36", "#b16d42", "#bc784c", "#c7875c"], long=0.030, wide=0.0085, vary=0.13, **{**SKIN, "form": 1.1})
WARM = Painted(["#943b21", "#a2492d", "#af5635", "#b96644"], long=0.018, wide=0.0060, way=((-0.6, 0, -1), (0.5, 0, -1)), vary=0.15, bristles=0.05)
NAIL = Painted(["#b47a56", "#ca946d", "#d7a680", "#e4bd98"], long=0.010, wide=0.0035, way=((0, 0, -1),), form=0.8, vary=0.10, bristles=0.05)
CREASE = Flat("#955638")  # weathered skin is darker where it always folds
BROW = ["#1f1815", "#332a25", "#4c413a", "#746960", "#a89e95"]
IRIS = ["#140b07", "#2a190e", "#452d18", "#644624", "#7d5c34"]
UNDER = Painted(["#2b2420", "#352d28", "#463d36", "#574c43"], long=0.040, wide=0.0045, way=((0, 0.3, -1), (0, -0.3, -1)), vary=0.2)
SHORN = Painted(["#4a4036", "#62564a", "#7b6e5e", "#948774"], long=0.030, wide=0.0026, way=((0, 0.8, -0.6), (0, 0.9, -0.3)), vary=0.25)
LIP_GROUND = Painted(["#2c2621", "#39322b", "#463e35", "#544b40"], long=0.030, wide=0.0045, way=((0, 0.5, -1), (0, -0.4, -1)), vary=0.22)
STUBBLE = Painted(["#54473a", "#6b5c4c", "#827260", "#998874"], long=0.030, wide=0.0045, way=((0, 0.5, -1), (0, -0.4, -1)), vary=0.22)
FELT = Painted(
    ["#382114", "#472d1b", "#563822", "#684429", "#815735"],
    long=0.10,
    wide=0.027,
    way=((1, 0.6, -0.8), (1, -0.6, 0.9), (0.5, 0, 1)),
    vary=0.11,
    accents=0.22,
    bristles=0.13,
    crisp=0.8,
    patch=0.1,
    planes=0.15,
    ridge=0.20,
)
FELT2 = Painted(["#2a1b12", "#382418", "#452e1f", "#533826"], long=0.085, wide=0.024, way=((1, 0, -0.5), (1, 0, 0.6)), vary=0.06, patch=0.12)
RED = Painted(
    ["#5d170a", "#7d2210", "#9c2d16", "#b0391c", "#c54c2a"], long=0.08, wide=0.012, way=((1, 0, -0.2), (1, 0, 0.1)), form=1.0, vary=0.10, accents=0.14, crisp=0.6, patch=0.09, planes=0.10, ridge=0.18
)
COAT = Painted(
    ["#1b2320", "#232c27", "#2c3330", "#333c37", "#424b42"],
    long=0.17,
    wide=0.030,
    way=SLANT,
    vary=0.13,
    accents=0.30,
    bristles=0.17,
    crisp=0.95,
    drift=("#34505a", 0.5),
    patch=0.2,
    planes=0.20,
    tint=("#10181a", 0.25),
    ridge=0.42,
)
LINING = Painted(["#161c1a", "#1e2623", "#272f2c", "#303a35"], long=0.18, wide=0.034, way=SLANT, vary=0.07, patch=0.22, tint=("#0c1213", 0.25))
LINEN = Painted(
    ["#a87d54", "#be9569", "#cca57a", "#d5b086", "#e1c299"], long=0.1, wide=0.024, way=SLANT, form=1.2, vary=0.09, accents=0.24, crisp=0.8, patch=0.13, planes=0.13, tint=("#6a4526", 0.12), ridge=0.12
)
SASH = Painted(
    ["#691b0f", "#892816", "#a4371e", "#b74528", "#ca5837"], long=0.14, wide=0.018, way=((1, 0, 0.35), (1, 0, 0.15)), form=1.1, accents=0.22, crisp=0.85, vary=0.10, patch=0.16, planes=0.12, ridge=0.20
)
KNOT = Painted(
    ["#691b0f", "#892816", "#a4371e", "#b74528", "#ca5837"],
    long=0.09,
    wide=0.015,
    way=((0.75, 0, -0.62), (0.6, 0, -0.7)),
    form=1.1,
    accents=0.22,
    crisp=0.85,
    vary=0.10,
    patch=0.08,
    planes=0.12,
    ridge=0.20,
)
TAIL = Painted(
    ["#631b0e", "#802615", "#9a351d", "#ac4326", "#be5735"],
    long=0.14,
    wide=0.02,
    way=((-0.2, 0, -1), (0.15, 0, -1)),
    form=0.8,
    accents=0.22,
    crisp=0.85,
    vary=0.10,
    patch=0.14,
    planes=0.14,
    ridge=0.20,
)
BUTTON = Painted(["#713f0f", "#995d16", "#bc741f", "#d48b2b", "#e7a542"], long=0.012, wide=0.004, way=((1, 0, 0.6),), form=2.0, vary=0.12, bristles=0.06)
BUFF = Painted(
    ["#745232", "#8c6540", "#a0774e", "#ae845b", "#bf986f"],
    long=0.12,
    wide=0.026,
    way=SLANT,
    form=1.2,
    vary=0.12,
    accents=0.26,
    crisp=0.9,
    patch=0.16,
    planes=0.17,
    tint=("#6a4526", 0.12),
    ridge=0.16,
    bristles=0.13,
)
LEATHER = Painted(
    ["#2d190e", "#3c2313", "#4c2b1a", "#5a3520", "#72492e"],
    long=0.085,
    wide=0.027,
    way=((1, 0, -0.6), (-0.7, 0, -1), (1, 0, -0.2)),
    form=1.3,
    vary=0.13,
    accents=0.20,
    crisp=0.8,
    patch=0.10,
    planes=0.18,
    ridge=0.20,
    bristles=0.13,
)
SOLE = Painted(["#2c1b11", "#3a2617", "#49321f", "#5b4029"], long=0.05, wide=0.007, way=((1, 0, 0), (0, 1, 0)), vary=0.12)
CUFF = Painted(
    ["#352013", "#442918", "#53341e", "#623e26", "#765032"],
    long=0.085,
    wide=0.027,
    way=((1, 0, -0.6), (-0.7, 0, -1), (1, 0, -0.2)),
    form=1.3,
    vary=0.13,
    accents=0.20,
    crisp=0.8,
    patch=0.10,
    planes=0.16,
    ridge=0.20,
    bristles=0.13,
)

MARKS = {
    "crown": (548, 118),
    "eye.outer.R": (386, 532),
    "eye.inner.R": (479, 550),
    "eye.upper.R": (420, 526),
    "eye.lower.R": (420, 550),
    "eye.inner.L": (615, 550),
    "eye.outer.L": (707, 532),
    "eye.upper.L": (671, 526),
    "eye.lower.L": (671, 550),
    "tip": (548, 652),
    "nose.base": (548, 706),
    "wing.R": (468, 664),
    "wing.L": (628, 664),
    "mouth.R": (450, 803),
    "mouth.L": (646, 803),
    "mouth": (549, 787),
    "lip": (549, 807),
    "ear.top.R": (205, 592),
    "ear.low.R": (256, 771),
    "ear.top.L": (885, 598),
    "ear.low.L": (825, 771),
}
JAW = [(283, 690), (288, 780), (303, 845), (327, 885), (368, 925), (412, 948), (470, 964), (548, 969), (626, 964), (684, 948), (728, 925), (769, 885), (793, 845), (806, 780), (812, 690)]
SIDE = {
    "crown": (520, 118),
    "chin.front": (978, 905),
    "tip": (1040, 669),
    "wing.R": (905, 669),
    "eye.outer.R": (832, 544),
    "mouth.R": (909, 803),
    "lip": (979, 819),
    "ear.top.R": (470, 585),
    "ear.low.R": (551, 778),
}
PROFILE = [
    (858, 302),
    (880, 331),
    (902, 390),
    (917, 430),
    (942, 463),
    (953, 493),
    (955, 507),
    (950, 529),
    (939, 540),
    (950, 555),
    (983, 599),
    (1019, 632),
    (1038, 661),
    (1038, 683),
    (1023, 705),
    (997, 713),
    (975, 716),
]
BODY = {
    "caucasian-male-old": 0.45,
    "caucasian-male-young": 0.55,
    "male-old-averagemuscle-averageweight": 0.1,
    "male-old-averagemuscle-maxweight": 0.4,
    "male-young-maxmuscle-averageweight": 0.5,
    "stomach-pregnant-incr": 0.45,
    "torso-scale-depth-incr": 0.4,
    "head-trans-forward": 0.45,
    "hand-fingers-diameter-incr": 0.75,
    "hand-scale-incr": 0.72,
    "lowerarm-muscle-incr": 0.5,
}
TRACED = (JAW, 0, 3.84, dict(side=(SIDE, PROFILE), keep=3.0, most=0.75))
BIG = 1.18
BUILD = {
    "Spine": (1.05, 1.15, 1.02),
    "Chest": (1.06, 1.20, 1.02),
    "UpperChest": (1.10, 1.20, 1.0),
    "Shoulder": (1.12, 1.05, 1.05),
    "Neck": (0.94, 1.03, 1.40),
    "UpperArm": (1.14, 1.05),
    "LowerArm": (1.14, 1.05),
    "UpperLeg": (1.035, 1.0),
    "LowerLeg": (1.045, 1.0),
}
POSE = dict(arm=27, leg=5, hands=dict(curl=0.60, gather=0.85, hang=12, thumb=26, stout=1.17))
SIDE_0 = 419  # the column of the side picture where y is 0
# Places that scripts/compare.py puts beside the model: picture, column, row, half the width
PLACES = {
    "hat": ("front", 596, 48, 188),
    "lapels": ("front", 435, 478, 188),
    "sash": ("front", 686, 819, 188),
    "trousers": ("front", 596, 1106, 188),
    "boot": ("front", 757, 1573, 188),
    "collar": ("side", 419, 514, 188),
    "shoulders": ("back", 757, 460, 188),
    "waist": ("back", 596, 747, 188),
}
FRONT = (596, 1734, 897.0)  # middle, ground and points to the metre in the pictures of the whole body
BROWS = [
    (504, 512),
    (508, 498),
    (516, 492),
    (486, 480),
    (462, 476),
    (440, 464),
    (418, 455),
    (395, 442),
    (376, 436),
    (350, 441),
    (330, 455),
    (322, 470),
    (314, 487),
    (318, 510),
    (328, 498),
    (350, 490),
    (385, 492),
    (420, 500),
    (450, 510),
    (478, 517),
    (495, 519),
]
EYES = {  # the edges of the lids, from the nose outwards, and the middle of the iris
    -1: dict(
        upper=[(485, 552), (477, 547), (466, 539), (456, 531), (446, 526), (434, 523), (422, 523), (411, 525), (400, 530), (390, 537), (382, 544), (377, 549)],
        lower=[(485, 552), (472, 555), (460, 556), (448, 557), (436, 559), (422, 560), (408, 559), (395, 557), (384, 553), (377, 549)],
        iris=(422, 536),
    ),
    1: dict(
        upper=[(606, 552), (616, 546), (630, 538), (640, 530), (650, 523), (664, 519), (680, 519), (694, 522), (704, 528), (712, 537), (717, 546)],
        lower=[(606, 552), (620, 554), (632, 555), (645, 558), (660, 560), (676, 560), (690, 558), (702, 555), (712, 550), (717, 546)],
        iris=(668.5, 535),
    ),
}
LASHES = [(364, 549), (374, 541), (391, 527), (410, 519), (432, 516), (453, 521), (472, 535), (485, 553), (470, 543), (452, 529), (432, 523), (410, 526), (393, 534), (377, 546)]
NOSTRIL = [(478, 690), (490, 680), (506, 681), (520, 690), (526, 699), (510, 697), (494, 697), (484, 699)]


def slim(line, share):
    """The same outline, lower: the upper edge comes down towards the lower one."""
    q = np.array(line, float)
    x = np.linspace(q[:, 0].min(), q[:, 0].max(), 60)
    low = np.array([max((a[1] + (b[1] - a[1]) * (c - a[0]) / (b[0] - a[0]) for a, b in zip(q, np.roll(q, -1, 0)) if min(a[0], b[0]) <= c <= max(a[0], b[0]) and a[0] != b[0]), default=0) for c in x])
    floor = np.interp(q[:, 0], x, low)
    return [tuple(k) for k in np.c_[q[:, 0], floor + (q[:, 1] - floor) * share]]


def inner(line, share=0.84):
    """The same outline, a little smaller."""
    c = np.mean(line, 0)
    return [tuple(c + (np.array(q) - c) * [1 - (1 - share) * 0.4, share]) for q in line]


def mirror(line, middle=547):
    return [(2 * middle - q[0], *q[1:]) for q in line]


def clay(me):
    """What thirty years at sea did to a plain face, traced from the front picture."""
    k = me.clay()
    line = lambda *q: me.spots(q)
    k.ridge(line((592, 500), (640, 492), (690, 474), (730, 480)), 11, [2.8, 3.8, 3.6, 1.4], out=(0.1, -0.90, -0.42))  # brow, low over the eyes
    k.ridge(line((632, 640), (662, 690), (690, 738), (716, 790)), 6.5, [-1.7, -2.5, -2.3, -0.6])  # from the nose to the mouth
    k.ridge(line((655, 640), (690, 690), (716, 740)), 9, [1.2, 1.9, 1.0])
    lid = [(612, 550), (630, 537), (652, 527), (672, 523), (694, 526), (714, 536), (730, 546)]  # the edge of the upper lid, on his left
    under = [(614, 553), (636, 559), (660, 562), (684, 561), (706, 556), (726, 547)]
    up = lambda q, *h: [(x, y - a) for (x, y), a in zip(q, h)]
    k.ridge(line(*up(lid, 16, 17, 16, 16, 15, 12, 6)), 2.2, [-0.4, -0.8, -0.9, -0.9, -0.9, -0.8, -0.4])  # the crease over it
    k.ridge(line(*up(lid, 30, 31, 31, 31, 28, 21, 6)), 4.5, [0.2, 0.6, 0.8, 1.0, 1.3, 1.4, 0.7])  # loose skin that hangs over the crease, most of all outside
    k.ridge(line(*up(under, -20, -21, -22, -21, -19, -14)), 2.6, [-0.5, -0.9, -0.9, -0.9, -0.8, -0.3])  # under the lower lid
    k.ridge(line(*up(under, -36, -42, -45, -43, -36, -26)), 5.5, [0.2, 0.7, 0.9, 0.9, 0.7, 0.2])  # the bag
    k.ridge(line((600, 568), (622, 594), (652, 616), (690, 624), (726, 612)), 4.0, [-0.6, -1.1, -1.1, -0.9, -0.3])  # and its lower edge
    k.ridge(line((568, 438), (564, 470), (572, 502)), 4, [-0.9, -2.0, -1.3])  # frown
    for (q, _), h in zip(WRINKLES[:2], (-1.5, -1.2)):  # forehead
        half = [k for k in q if k[0] >= 545]
        k.ridge(line(*half), 3.2, [h * a for a in np.interp(np.arange(len(half)), [0, len(half) - 3, len(half) - 1], [1, 0.8, 0])])
        k.ridge(line(*[(x, y - 17) for x, y in half]), 7.0, [-0.5 * h] * len(half))  # and the bank of skin over each
    k.plane(line((735, 625))[0], (0.55, -0.80, 0.10), (18, 14, 16), 0.5, 0.7)  # cheekbone
    k.push(line((742, 700))[0], (14, 14, 17), (-2.8, 1.2, 0))  # hollow under it
    k.plane(line((590, 620))[0], (0.80, -0.60, 0.05), (8, 11, 14), 0.4, 0.6)  # side of the nose
    tip, wing = line((548, 652), (612, 672))
    k.push(line((582, 596))[0], (7, 9, 15), (2.4, -0.6, 0))  # a broad bridge
    k.ball(tip + [0, 9.0, -1.0], (12.5, 8.8, 8.5), 1.0)  # the ball of the nose, broad and round
    k.ball(wing + [-2.0, 6.0, 0.5], (6.5, 9.0, 7.0), 0.7)  # its wings
    k.ridge(line((588, 640), (600, 632), (622, 636), (640, 652), (644, 676)), 2.6, [-0.6, -1.4, -1.7, -1.6, -0.8])  # the groove round each wing
    return k


def like(me, pictures):
    """The wrinkles and the skin colours of the head sheet."""
    see = lambda view, marks: [(view.project(me.p.v[[POINTS[k]]])[0], q) for k, q in marks.items() if k in POINTS]
    eye = [*LASHES, (470, 556), (420, 562), (375, 552)]
    front = View(f"{pictures}/head_front.png", me.face.project, see(me.face, MARKS), [eye, mirror(eye)])
    return Likeness(front, View(f"{pictures}/head_side.png", me.beside.project, see(me.beside, SIDE)))


# wrinkles as the front picture has them, one by one: they are not the same on both sides
WRINKLES = [
    ([(350, 417), (383, 404), (430, 402), (473, 407), (507, 410), (533, 413), (560, 414), (587, 409), (620, 404), (653, 398), (693, 399), (723, 407), (740, 420)], 2.2),
    ([(447, 360), (473, 359), (507, 364), (533, 367), (560, 367), (587, 362), (620, 356), (653, 357), (693, 363), (717, 370), (737, 387)], 2.0),
    ([(487, 397), (507, 392), (533, 393), (553, 393), (587, 388), (613, 389)], 1.3),
    ([(526, 431), (530, 448), (531, 466), (527, 490), (515, 512)], 2.8),
    ([(563, 431), (561, 448), (562, 466), (567, 493), (581, 516)], 2.8),
    ([(420, 415), (443, 440), (467, 463)], 1.7),
    ([(667, 420), (647, 440), (620, 463)], 1.7),
    ([(350, 387), (373, 370), (400, 357)], 1.6),
]


def creases():
    """Thin dark strokes that swell in the middle and run out at both ends."""
    out = []
    for line, wide in WRINKLES:
        q = through([(*k, 0) for k in line], 24)[:, :2]
        side = unit(np.gradient(q, axis=0))[:, ::-1] * [-1, 1] * (wide * np.sin(np.linspace(0.10, np.pi - 0.05, 24)) ** 0.8)[:, None]
        out.append(([tuple(k) for k in np.concatenate([q + side, (q - side)[::-1]])], CREASE))
    return out


def head(fig, me):
    at = lambda *q: me.spots([q])[0]
    skull, cap, *_ = me.hair
    plain = me.like.plain
    tip = me.grown(me.p.v[[POINTS["tip"]]])[0]

    def colour(q, n):  # the head sheet gives the pattern, the sheet of the whole body the tone: sunburnt, golden, a red nose
        a = np.c_[np.abs(q[:, 0]), q[:, 1:]]
        nose = np.clip(1.5 - np.linalg.norm((a - tip - [0, 0.006, 0]) / [0.022, 0.026, 0.020], axis=1), 0, 1)
        cheek = np.clip(1.4 - np.linalg.norm((a - tip - [0.045, 0.045, 0.004]) / [0.024, 0.040, 0.022], axis=1), 0, 1)
        face = np.clip((q[:, 2] - tip[2] + 0.075) / 0.03, 0, 1)[:, None]
        gain = np.array([1.05, 0.90, 0.66]) * (1 - face) + np.array([1.10, 0.98, 0.76]) * face
        gain = gain * (1 - nose[:, None] * [-0.04, 0.24, 0.32]) * (1 - cheek[:, None] * [-0.02, 0.10, 0.14])
        c = np.asarray(me.like.colour(me.bare(q), n, plain), float)
        return 255 * (np.maximum(c, 0) / 255 * gain ** (1 / 2.2)).clip(0, 1)

    lines = lambda q, n: 0.12 * np.clip(me.like.height(me.bare(q), n), -0.7, 0.3) + chest(q, n)  # wrinkles are painted as well as carved
    skin = Painted([], long=0.034, wide=0.0095, vary=0.022, accents=0.03, soft=0.0018, colour=colour, value=lines, **SKIN)
    small = Painted([], long=0.013, wide=0.0036, vary=0.024, accents=0.10, soft=0.0010, colour=colour, value=lines, **SKIN, seed=2)

    me.flesh = Over(skin, (stubble(me), STUBBLE))

    def fine(q, n, c, guide):  # the thinnest lines of the picture, and a little grease on nose and forehead
        h = np.clip(me.like.height(me.bare(q), n), -0.7, 0.35)
        return c * (1 + 0.16 * h)[:, None], 0.0007 * h, 0.72 - 0.08 * np.clip(-n[:, 1], 0, 1)

    features = [at(420, 545), at(548, 640), at(380, 560), at(548, 520)]
    near = lambda q, n: edge(1.2 - np.min([np.linalg.norm((np.c_[np.abs(q[:, 0]), q[:, 1:]] - np.abs([a[0], 0, 0]) - [0, a[1], a[2]]) / [22, 30, 18], axis=1) for a in features], 0), 0.3)
    strokes = [
        (chest_hair(), "#6b4a38"),
        (near, small),
        (inner(slim(BROWS, 0.8)), "#5a3f30"),
        (mirror(inner(slim(BROWS, 0.8)))[::-1], "#5a3f30"),
        *creases(),
        (NOSTRIL, "#4a2018", 5),
        (mirror(NOSTRIL), "#4a2018", 5),
    ]
    hidden = (
        human.covered(me, cap, 0.010)
        | (me.p.v[:, 2] < me.j["Neck"][2] - 0.21)
        | ((me.p.v[:, 2] < me.j["Neck"][2] - 0.07) & (np.abs(me.p.v[:, 0]) > 0.125))
        | ((me.p.v[:, 2] < me.j["Neck"][2] + 0.025) & (me.p.v[:, 1] > 0.015))
    )
    human.head(
        fig,
        me,
        me.flesh,
        strokes,
        mouth="#7c2a20",
        lip="#6b3226",
        hidden=hidden,
        clay=me.sculpted,
        calm=0.0,
        low=0.22,
        rounds=3,
        dense=1,
        sheet="skin",
        sockets="#8a4a3a",
        grain=fine,
        relief=lambda q, n: 0.0026 * np.clip(me.like.height(q, n), -0.6, 0.35) + 0.010 * chest(me.grown(q), n),
    )
    human.teeth(fig, me)
    human.eyes(fig, me, IRIS, "#a8623f", gloss=True, white="#b8a999", ink="#0c0706", gaze=(0.0, 0.0), size=(28, 11), turning=True)


HAIRLINE = [(270, 560), (300, 450), (320, 340), (365, 270), (430, 250), (490, 272), (547, 290), (604, 272), (664, 250), (729, 270), (774, 340), (794, 450), (824, 560)]
NAPE = (0.030, 0.150)
# hair that shows under the bandana, traced from the pictures of the whole body, from root to tip:
# (column, row, half width, millimetres above the head), tone. The right side is mirrored for the left.
SIDE_HAIR = [
    ([(516, 170, 9, -4), (505, 186, 14, 6), (482, 196, 15, 11), (455, 203, 15, 20), (436, 213, 14, 28), (427, 228, 11, 33), (430, 243, 7, 35), (441, 256, 0, 34)], 0),
    ([(512, 190, 7, -1), (482, 206, 10, 7), (456, 213, 10, 15), (441, 225, 9, 24), (434, 241, 6, 28), (437, 253, 0, 27)], 1),
    ([(492, 174, 9, -4), (470, 188, 11, 8), (445, 196, 10, 16), (425, 208, 11, 26), (416, 228, 12, 34), (417, 248, 12, 38), (402, 262, 11, 38), (385, 268, 8, 38), (369, 275, 0, 42)], 0),
    ([(440, 200, 9, -3), (420, 216, 10, 10), (405, 230, 11, 20), (397, 244, 9, 24), (396, 258, 0, 23)], 1),
    ([(436, 238, 9, 18), (430, 252, 12, 28), (414, 263, 12, 34), (395, 272, 12, 36), (380, 285, 12, 34), (376, 299, 9, 29), (388, 313, 0, 22)], 0),
    ([(446, 240, 7, 12), (441, 260, 10, 22), (425, 269, 11, 29), (408, 281, 12, 32), (404, 295, 9, 29), (409, 307, 6, 25), (420, 312, 0, 20)], 0),
    ([(447, 250, 7, 4), (455, 270, 9, 9), (454, 284, 7, 10), (446, 293, 5, 9), (435, 294, 0, 8)], 2),
    ([(412, 206, 10, -3), (392, 236, 12, 8), (377, 263, 13, 16), (368, 286, 13, 17), (363, 306, 10, 13), (369, 322, 5, 9), (380, 324, 0, 7)], 1),
    ([(428, 206, 10, -3), (412, 240, 13, 8), (404, 268, 13, 14), (396, 290, 11, 14), (402, 306, 0, 12)], 2),
]
BACK_HAIR = [
    ([(532, 192, 9, -4), (520, 208, 11, 6), (504, 217, 9, 11), (492, 219, 6, 15), (483, 212, 0, 19)], 0),
    ([(540, 200, 11, -4), (521, 224, 13, 8), (502, 238, 11, 13), (495, 251, 9, 15), (505, 263, 8, 15), (497, 274, 7, 16), (483, 268, 0, 20)], 0),
    ([(548, 202, 11, -4), (532, 236, 14, 8), (535, 256, 12, 13), (520, 271, 13, 15), (504, 286, 11, 16), (497, 299, 8, 15), (504, 311, 0, 13)], 1),
    ([(552, 204, 10, -4), (538, 236, 12, 10), (540, 258, 12, 15), (530, 275, 11, 17), (521, 290, 8, 16), (528, 305, 0, 14)], 0),
    ([(572, 206, 13, -4), (553, 234, 16, 9), (557, 253, 16, 14), (573, 266, 15, 17), (582, 283, 12, 17), (574, 297, 8, 16), (557, 304, 0, 16)], 0),
    ([(556, 214, 10, -4), (548, 250, 11, 4), (550, 266, 10, 8), (558, 280, 8, 9), (564, 292, 0, 9)], 2),
    ([(588, 210, 12, -4), (582, 238, 13, 7), (592, 258, 12, 11), (606, 274, 10, 13), (622, 287, 7, 13), (632, 298, 0, 13)], 1),
    ([(604, 212, 14, -4), (600, 243, 17, 9), (616, 260, 16, 14), (632, 275, 14, 17), (638, 290, 10, 17), (630, 303, 6, 16), (616, 310, 0, 16)], 0),
    ([(628, 214, 11, -4), (632, 243, 13, 7), (648, 262, 12, 11), (663, 281, 10, 13), (671, 295, 6, 12), (666, 307, 0, 12)], 1),
    ([(616, 218, 10, -4), (624, 246, 12, 4), (640, 266, 11, 7), (650, 284, 8, 8), (652, 300, 0, 8)], 2),
    ([(650, 216, 11, -4), (664, 246, 13, 6), (672, 270, 12, 10), (682, 290, 8, 11), (678, 306, 0, 10)], 1),
    ([(586, 240, 10, 0), (580, 268, 12, 3), (588, 288, 10, 6), (598, 303, 0, 6)], 2),
]
FRONT_HAIR = [  # beside the face, on his left in the front picture
    ([(661, 172, 6, -3), (673, 193, 9, 6), (688, 210, 10, 13), (699, 229, 8, 16), (693, 248, 0, 18)], 0),
    ([(672, 186, 6, 3), (684, 200, 6, 9), (694, 207, 5, 13), (705, 204, 0, 15)], 1),
    ([(682, 214, 8, 5), (693, 236, 11, 13), (688, 256, 9, 14), (694, 270, 7, 17), (708, 267, 0, 21)], 1),
    ([(676, 246, 9, 3), (683, 270, 11, 10), (693, 290, 9, 14), (690, 307, 7, 14), (679, 317, 0, 13)], 0),
    ([(668, 258, 9, 0), (670, 282, 11, 5), (679, 302, 8, 9), (690, 315, 0, 12)], 2),
]
# where beard, moustache and brows grow in the pictures of the head, and the beard's outline row by row: row, half width
# from the front, front edge and back edge from the side
BEARD_FRONT = [
    (268, 660),
    (318, 660),
    (322, 760),
    (372, 800),
    (420, 842),
    (470, 872),
    (512, 872),
    (532, 826),
    (547, 818),
    (562, 826),
    (582, 872),
    (624, 872),
    (674, 842),
    (722, 800),
    (772, 760),
    (776, 660),
    (828, 660),
    (815, 880),
    (760, 960),
    (660, 1025),
    (547, 1085),
    (440, 1025),
    (334, 960),
    (280, 880),
]
BEARD_SIDE = [
    (596, 640),
    (655, 600),
    (690, 700),
    (735, 785),
    (800, 826),
    (880, 838),
    (940, 850),
    (965, 880),
    (1010, 900),
    (1024, 1000),
    (1005, 1080),
    (960, 1070),
    (880, 1020),
    (780, 975),
    (700, 920),
    (640, 860),
    (600, 760),
]
TEMPLE = [(540, 470), (620, 380), (690, 330), (726, 330), (722, 470), (697, 545), (684, 650), (640, 690), (600, 690), (588, 600), (545, 540)]
TEMPLE_EDGE = [(250, 690), (330, 700), (400, 710), (470, 710), (540, 692), (640, 678), (700, 670)]  # where hair ends in front, from the side: row, column
MOUSTACHE = [(538, 714), (547, 712), (610, 718), (662, 750), (705, 784), (752, 806), (800, 812), (756, 824), (700, 826), (640, 800), (590, 778), (547, 768), (538, 760)]
PARTING = [(545, 704), (596, 711), (600, 752), (545, 752)]
CHIN_LOW = [(478, 925), (547, 915), (616, 925), (596, 985), (560, 1030), (534, 1030), (498, 985)]
BEARD_EDGE = [
    (600, 570),
    (668, 590),
    (712, 690),
    (752, 752),
    (812, 786),
    (868, 812),
    (868, 850),
    (800, 838),
    (735, 800),
    (684, 715),
    (650, 625),
    (610, 610),
]  # where the beard thins out into the cheek
CHIN = [(884, 40, 962, 800), (916, 84, 992, 730), (940, 108, 1010, 726), (980, 106, 1021, 765), (1010, 84, 1018, 806), (1040, 50, 1008, 880), (1066, 25, 1002, 935), (1088, 8, 997, 975)]
# where hair grows on the face: seen from the side, and from the front
GROWS_SIDE = [(584, 545), (658, 545), (668, 650), (690, 740), (740, 805), (800, 835), (850, 780), (1100, 740), (1100, 1180), (900, 1085), (812, 1002), (700, 952), (612, 895), (578, 800), (580, 660)]
GROWS_FRONT = [(180, 520), (286, 520), (296, 690), (314, 780), (352, 822), (408, 820), (420, 845), (436, 872), (464, 892), (492, 876), (514, 842), (528, 814), (547, 803)]


def shave(me):
    """Hair on the skin of jaw and chin, thin at its edge: the ground under the locks."""
    skin, s = me.field(), me.face.pose[3] * 1000
    front = GROWS_FRONT + mirror(GROWS_FRONT)[::-1][1:] + [(914, 1200), (180, 1200)]

    def grows(q):
        a = np.c_[-np.abs(q[:, 0]), q[:, 1:]]
        return np.minimum(signed(GROWS_SIDE, *me.beside.project(a).T), signed(front, *me.face.project(q).T)) / s

    top = -(np.array([925, 868, 790, 640]) - me.face.pose[5]) / s + me.face.centre[2]

    def thick(q):  # nothing rises under the lip, where the beard begins thin
        return np.minimum(grows(q) - 0.007, (np.interp(np.abs(q[:, 0]), [0, 0.022, 0.045, 0.060], top) - q[:, 2]) * 0.7)

    return lambda q: skin(q) - np.clip(thick(q) * 0.40, -0.004, 0.0038), skin, grows


def stubble(me):
    """How thick the beard grows on the skin, 0 to 1: more and more from its edge inwards."""
    _, skin, grows = shave(me)
    lip, low = lip_hair(me, skin)[0], me.grown(me.eyes[None])[0, 2] - 0.02

    def dense(q, n):
        out = np.zeros(len(q))
        i = np.flatnonzero((q[:, 2] < low) & (q[:, 2] > low - 0.16) & (q[:, 1] < me.j["Head"][1] + 0.02))
        p = me.bare(q[i])
        out[i] = np.clip(np.maximum((grows(p) - 0.0005) / 0.009, (lip(p) + 0.0005) / 0.003) + 0.5 * cloudy(q[i] / 0.004, 3), 0, 1) * 0.96
        return out

    return dense


def whiskers(me):
    """The beard as one soft mass: skin with hair on it, and the chin that runs down to a point. A field in fitted size."""
    ground, skin, _ = shave(me)
    k, z0, x0 = me.face.pose[3] * 1000, me.face.centre[2] + me.face.pose[5] / (me.face.pose[3] * 1000), me.beside.pose[4]
    rows, wide, front, back = np.array(CHIN, float).T
    z = -(z0 - rows / k)
    wide, front, back = (curve(z, q) for q in (wide / k, me.beside.centre[1] - (front - x0) / k, me.beside.centre[1] - (back - x0) / k))
    lo, hi = -z[-1] - 0.003, -z[0]

    def mass(q):
        h = -np.clip(q[:, 2], lo, hi)
        a, b = front(h) + 0.002, back(h)
        w, deep = np.maximum(wide(h), 0.002), np.maximum((b - a) / 2, 0.002)
        x, y = q[:, 0] / w, (q[:, 1] - (a + b) / 2) / deep
        d = (np.sqrt(np.abs(x) ** 2.2 + np.abs(y) ** 2.2 + 1e-9) - 1) * np.minimum(w, deep)
        return np.maximum(d, np.maximum(lo - q[:, 2], q[:, 2] - hi))

    def gather(at, rng):  # the hairs run together towards the tip, into a few wisps
        low = np.clip((lo + 0.034 - at[..., 2]) / 0.042, 0, 1) ** 1.6
        past = np.clip((lo + 0.006 - at[..., 2]) / 0.012, 0, 1)
        wisp = rng.integers(0, 7, len(at))
        x, y = np.array([-0.0085, -0.0050, -0.0012, 0.0012, 0.0046, 0.0080, 0.0002])[wisp], np.array([0.003, -0.002, -0.004, 0.003, -0.002, 0.002, 0.006])[wisp]
        h = -np.clip(at[..., 2], lo, hi).ravel()
        middle = ((front(h) + back(h)) / 2).reshape(low.shape)
        out = at.copy()
        out[..., 0] += (x[:, None] * (1 - 0.6 * past) - at[..., 0]) * low * (0.70 + 0.24 * past)
        out[..., 1] += (middle + y[:, None] * (1 - 0.6 * past) - at[..., 1]) * low * (0.60 + 0.3 * past)
        return out

    return lambda q: smin(ground(q), mass(q), 0.008), skin, gather


def tufts(
    view, picture, region, field, rng, gap, long, half, lift, towards, tone, thick=0.5, bare=False, n=9, fine=None, keep=None, root=0.35, free=False, thin_edge=0, graze=0.35, shape=None, gather=None
):
    """Small locks along the hairs that the artist drew in one part of a picture. thin_edge: over how many pixels from the
    edge of that part they get finer and fewer."""
    roots = picture.seeds(region, gap, rng, bare)
    dense = np.clip(signed(region, *roots.T) / max(thin_edge, 1), 0, 1)
    if thin_edge:
        some = rng.random(len(dense)) < 0.35 + 0.65 * dense
        roots, dense = roots[some], dense[some]
    long = rng.uniform(*long, len(roots))
    if free:  # single hairs that leave the region in the given way
        way = unit(towards(roots) + rng.normal(0, 0.18, (len(roots), 2)))
        lines = roots[:, None] + way[:, None] * long[:, None, None] * np.linspace(0, 1, n)[:, None]
    else:
        lines = picture.lines(roots, long, towards(roots), n, within=region)
    if shape:
        lines = shape(lines, rng)
    size = (np.ones(len(roots)) if fine is None else fine(roots)) * (0.35 + 0.65 * dense if thin_edge else 1)
    t = np.linspace(0, 1, n)
    at = onto(view, lines, field, (lift[0] + (lift[1] - lift[0]) * t**0.7) * rng.uniform(0.7, 1.3, (len(roots), 1)))
    at = gaussian_filter1d(at, n / 8, axis=1, mode="nearest")  # where the skin turns away from the artist, the depth jumps from point to point
    if gather:
        at = gather(at, rng)
    light = picture.tone(lines[:, :4] if free else lines)
    out = Locks(around=4 if half < 0.0007 else 6, along=n, ridge=0.2, bend=0.05)
    g = gradient(field, at.reshape(-1, 3)).reshape(at.shape)
    ok = np.ones(len(roots), bool) if keep is None else keep(at[:, 0])
    ok &= (unit(g) @ -view.turned[1]).mean(1) > graze  # and there the other picture knows better
    for line, up, a, own, big, good in zip(at, g, light, rng.uniform(0.75, 1.3, len(roots)), size, ok):
        if not good or up[0, 2] < -0.8 * np.linalg.norm(up[0]):  # under the chin a line of sight only grazes the skin
            continue
        w = half * own * big * np.interp(t, [0, 0.2, 0.5, 0.8, 1], [root, 0.85, 1.0, 0.62, 0])
        out.add(line, w, thick * w + 0.0003, unit(up), tone(a) + rng.normal(0, 0.04), (2, 0.12, rng.uniform(-1, 1)))
    return out


def chin(lines, rng):
    """The beard of the chin runs together into a few wisps of different length, not into a straight edge."""
    y = lines[..., 1] + np.clip(lines[..., 1] - 930, 0, None) * rng.uniform(-0.55, 0.40, len(lines))[:, None] * np.linspace(0, 1, lines.shape[1])
    return np.stack([lines[..., 0], y], -1)


def grey(a):
    """The tone of a lock of beard, from how light it is in the picture."""
    return np.clip(0.63 + (a - 0.50) * 0.85, 0.40, 0.84)


def whole_beard(me, mass, skin, gather, rng):
    """Beard and moustache, planted all over the skin where they grow. Both pictures say which way the hairs run.
    Gives back the locks one sees and, apart, a dark undercoat like tiles, so that no skin shows between them."""
    grows, s = shave(me)[2], me.face.pose[3] * 1000
    front, side = me.drawn
    tip = np.array([0, me.beside.centre[1] - (985 - me.beside.pose[4]) / s, me.face.centre[2] - (1088 - me.face.pose[5]) / s])
    # under the lip the hairs fan out, further down they run together
    down = lambda at: np.c_[(at[:, 0] - 547) * np.interp(at[:, 1], [860, 930], [0.02, -0.0015]), np.ones(len(at))]
    ahead = lambda at: np.c_[np.full(len(at), 0.45), np.ones(len(at))]
    field = lambda q: np.minimum(mass(q), skin(q))  # the mass begins under the skin, and hair on top of it
    c = me.eyes + vec(0, 0.045, -0.055)
    v, f, n, inside_ = skin_of(*surface(field, c - vec(0.085, 0.080, 0.095), c + vec(0.085, 0.080, 0.080), 0.0022), field, grows, 0.004)
    a, b = drawn_hair(me.face.project, front, down, v, n), drawn_hair(me.beside.project, side, ahead, v, n, mirrored=True)
    flow = Flow(v, f, n, [a[:2], b[:2]], unit(tip - v) + [0, 0, -0.3])
    light = cKDTree(v), np.clip((a[1] * a[2] + b[1] * b[2] + 0.02 * 0.45) / (a[1] + b[1] + 0.02), 0.2, 0.8)
    tone = lambda q: grey(light[1][light[0].query(q, k=12)[1]].mean(1))
    deep = lambda q: np.clip(grows(q) / 0.012, 0, 1)  # thin at its edge
    low = lambda q: me.face.project(q)[:, 1]
    beyond = lambda q: np.clip((tip[2] + 0.006 - q[:, 2]) / 0.010, 0, 1)
    # it hangs a little over its edge, and at the tip some hairs further than others
    within = lambda q: np.minimum(grows(q) + 0.005, q[:, 2] - tip[2] + 0.007 + 0.005 * np.sin(q[:, 0] * 2100 + q[:, 1] * 1300))
    way = dict(shape=gather, free=beyond, within=within)
    r = flow.roots(0.0028, rng, np.clip(inside_ / 0.0015, 0, 1))
    under = [grown(flow, field, r, rng.uniform(0.012, 0.022, len(r)), 0.0027 * (0.7 + 0.3 * deep(r)), (-0.0005, 0.0005), tone(r) - 0.17, rng, n=5, under=True, **way)]
    r = flow.roots(0.0024, rng, np.clip(0.35 + inside_ / 0.006, 0, 1))
    long = np.interp(low(r), [640, 800, 880, 960, 1060], [0.018, 0.026, 0.046, 0.056, 0.026]) * rng.uniform(0.7, 1.3, len(r)) * (0.5 + 0.5 * deep(r))
    out = [grown(flow, field, r, long, 0.0012 * rng.uniform(0.6, 1.5, len(r)) * (0.45 + 0.55 * deep(r)), (-0.0006, 0.0030), tone(r) + rng.normal(0, 0.05, len(r)), rng, wander=0.20, **way)]
    # thin single hairs over them
    r = flow.roots(0.0038, rng)
    long = np.interp(low(r), [640, 800, 880, 960, 1060], [0.016, 0.026, 0.048, 0.060, 0.030]) * rng.uniform(0.8, 1.3, len(r))
    out.append(grown(flow, field, r, long, 0.00036, (0.0, 0.0042), tone(r) + 0.08, rng, n=7, wander=0.30, **way))
    # the edge thins out into the cheek
    edge_ = np.clip(1 - np.abs(inside_ - 0.0005) / 0.0035, 0, 1) * (low(v) < 900)
    r = flow.roots(0.0021, rng, edge_)
    out.append(grown(flow, skin, r, rng.uniform(0.006, 0.013, len(r)), 0.00030, (-0.0003, 0.0010), tone(r) - 0.06, rng, n=4, wander=0.5))
    return out, under


def lip_hair(me, skin):
    """Where the moustache grows, metres inside its edge, and the skin with its mass on it."""
    s, nose = me.face.pose[3] * 1000, me.p.v[POINTS["nose.base"]]
    both = MOUSTACHE + [(1094 - x, y) for x, y in MOUSTACHE[::-1]]

    def grows(q):  # up to the nose, not on it
        high = nose[2] + np.interp(np.abs(q[:, 0]), [0, 0.014, 0.022, 0.030], [-0.0005, -0.0008, 0.0, 0.02]) - q[:, 2]
        return np.where(q[:, 1] < me.beside.centre[1], np.minimum(signed(both, *me.face.project(q).T) / s, high), -1.0)

    return grows, lambda q: skin(q) - 0.0062 * np.interp(np.abs(q[:, 0]), [0.018, 0.036, 0.052], [1, 0.72, 0.15]) * np.sin(np.pi / 2 * np.clip((grows(q) + 0.0010) / 0.0065, 0, 1))


def whole_moustache(me, skin, rng):
    """From the middle outwards over the lip and past the corners of the mouth, down to where it lies on the beard."""
    front, side = me.drawn
    grows, full = lip_hair(me, skin)
    c = me.eyes + vec(0, 0.02, -0.055)
    v, f = surface(full, c - vec(0.060, 0.075, 0.035), c + vec(0.060, 0.060, 0.035), 0.0018)
    v, f, n, _ = skin_of(v, f, full, grows, 0.0012)
    aside = lambda at: np.c_[np.sign(at[:, 0] - 547) * 1.0, np.full(len(at), 0.55)]
    back = lambda at: np.c_[np.full(len(at), -1.0), np.full(len(at), 0.8)]
    a, b = drawn_hair(me.face.project, front, aside, v, n), drawn_hair(me.beside.project, side, back, v, n, mirrored=True)
    flow = Flow(v, f, n, [a[:2], (b[0], 0.5 * b[1])], np.c_[np.sign(v[:, 0]), 0.5 + 0 * v[:, 0], -0.6 + 0 * v[:, 0]])
    tree = cKDTree(v)
    tone = lambda q: grey(a[2][tree.query(q, k=12)[1]].mean(1))
    middle = lambda q: np.clip(1 - np.abs(q[:, 0]) / 0.040, 0, 1)
    within = lambda q: grows(q) + np.interp(np.abs(q[:, 0]), [0.010, 0.022, 0.036], [0.0020, 0.0035, 0.020])  # it leaves the mouth free
    slim_ = lambda q: np.interp(np.abs(q[:, 0]), [0.028, 0.050], [1, 0.45])  # it runs out to a point
    r = flow.roots(0.0028, rng)
    under = [grown(flow, full, r, rng.uniform(0.014, 0.022, len(r)), 0.0025 * slim_(r), (-0.0005, 0.0003), tone(r) - 0.24, rng, n=6, under=True, within=within)]
    r = np.concatenate([flow.roots(0.0021, rng), flow.roots(0.0021, rng, (np.abs(v[:, 0]) < 0.014) * 1.0)])  # denser at the parting, where the locks run away from each other
    long = (0.030 + 0.034 * middle(r)) * rng.uniform(0.75, 1.2, len(r))
    out = [
        grown(
            flow, full, r, long, 0.0011 * rng.uniform(0.6, 1.5, len(r)) * slim_(r), (-0.0006, 0.0024), tone(r) - 0.10 + rng.normal(0, 0.05, len(r)), rng, n=11, thick=0.30, wander=0.12, within=within
        )
    ]
    r = flow.roots(0.0036, rng)
    out.append(grown(flow, full, r, (0.026 + 0.036 * middle(r)) * rng.uniform(0.8, 1.2, len(r)), 0.00036, (0.0, 0.0030), tone(r), rng, n=10, wander=0.2, within=within))
    return out, under, (v, f[:, [0, 1, 2, 2]])


def hairs(fig, me):
    """Hair in broad locks with thinner ones over them, and a beard, a moustache and brows along the hairs of the head sheet."""
    skull, cap, middle, r = me.hair
    rng = np.random.default_rng(7)
    field, skin, gather = whiskers(me)
    c = me.eyes + vec(0, 0.045, -0.055)
    v, f = surface(field, c - vec(0.085, 0.080, 0.095), c + vec(0.085, 0.080, 0.080), 0.0022)
    v, f = largest_piece(v, f[(skin(v) > -0.0030)[f].all(1)])  # it rises out of the skin where the beard is thick, painted alike
    v = v - (0.0012 if fig.fine < 2 else 0) * gradient(field, v)  # with few points it is coarser and must not come through the hair
    fig.add("shave", me.grown(v), f, me.flesh, tris=1500, bones="Head", density=0.7, sheet="skin", occlude=0.3, morphs=human.carried(me, me.grown(v)))
    v, f = surface(cap, middle - vec(0.14, 0.16, 0.20), middle + vec(0.14, 0.17, 0.17), 0.005)
    v, f = clipped(v, f, me.brim(v) + 0.004 - v[:, 2], 0.004)
    fig.add("cap", me.grown(v), f, Over(SHORN, (lambda q, n: edge(q[:, 2] - band_low(q) - 0.006, 0.002), RED)), tris=500, bones="Head", density=0.5, sheet="skin")
    back = Locks(around=12, along=28, ridge=0.0, bend=0.09)
    back.coat(lambda q: skull(me.bare(q)) * BIG, me.grown(middle), (62, 298), (0.034, 0.016, -0.004), 0.013, 0.072, 0.32, rng, top=band_low)
    o, drop = me.grown(middle), middle[2] + (BAND[0] - BAND[1] * 0.12 - me.grown(middle)[2]) / BIG
    hang = lambda q: skull(np.c_[me.bare(q)[:, :2], np.maximum(me.bare(q)[:, 2], drop)]) * BIG  # below the widest part of the head it hangs free
    tones = (0.46, 0.38, 0.27, 0.54)
    for sheet, group, near, sides in (
        (Sheet("right", SIDE_0, *FRONT[1:]), SIDE_HAIR, 0.05, True),
        (Sheet("back", 1193 - FRONT[0], *FRONT[1:]), BACK_HAIR, 0.03, False),
        (Sheet("front", *FRONT), FRONT_HAIR, None, True),
    ):
        # hair comes out from under the cloth round his head, never over it
        def rim(x, near=near):
            q = [[-0.09, (SIDE_0 - x) / FRONT[2], 0]] if near == 0.05 else [[(597 - x) / FRONT[2], 0.06, 0]] if near else [[(x - FRONT[0]) / FRONT[2], -0.09, 0]]
            return FRONT[1] - band_low(np.array(q))[0] * FRONT[2] + 3

        for line, tone in group:
            line = [(x, y, h, min(up, -6) if y < rim(x) else up) for x, y, h, up in line]
            guide = Locks(around=6, along=8, bend=0.09)
            guide.drawn(
                sheet, hang, o, [(x, y, h, up + 6 * (up > 0)) for x, y, h, up in line], tones[tone], deep=0.34, near=near, back=0.005 if near is None else None
            )  # beside the face it hangs behind the ears
            for s in (1, -1) if sides else (1,):  # never quite the same on both sides
                q, half, thick, up = (np.asarray(k, float) for k in guide.given[0])
                if s < 0:  # on his left it lies closer to the head, and the scarf starts higher
                    t = np.linspace(0, 1, len(q))
                    q = q * np.c_[np.interp(t, [0, 0.3, 1], [1, 0.95, 0.86]), t * 0 + 1, t * 0 + 1]
                    q[:, 2] += (band_low(q * [-1, 1, 1]) - band_low(q)) * np.clip(1 - t * 1.6, 0, 1)
                back.family(q * [s, 1, 1], half * rng.uniform(0.9, 1.1), thick, up * [s, 1, 1], tones[tone] + rng.normal(0, 0.04), rng, many=4, stray=2)
                if not sides:  # behind, a second and darker layer fills the gaps
                    away = np.interp(np.linspace(0, 1, len(q)), [0, 1], [0.010, 0.016])[:, None] * rng.choice([-1, 1])
                    back.family(q + away * [1, 0, 0] - 0.004 * unit(up), half * rng.uniform(0.8, 1.0), thick, up, tones[tone] - 0.10, rng, many=3, stray=0)
    front, side = me.drawn
    (beard, below), (lip, below_lip, core) = whole_beard(me, field, skin, gather, rng), whole_moustache(me, skin, rng)
    core = core[0] + np.where(fig.fine < 2, 0.0012, 0.0002) * [0, 1, 0], core[1]
    fig.add(
        "shave.lip",
        me.grown(core[0]),
        core[1],
        Over(me.flesh, (lambda q, n: np.clip(lip_hair(me, skin)[0](me.bare(q)) / 0.004, 0, 1), LIP_GROUND)),
        tris=700,
        bones="Head",
        density=0.7,
        sheet="skin",
        occlude=0.3,
        morphs=human.carried(me, me.grown(core[0]), me.grown(me.lips)[:, 2].mean()),
    )
    dark = lambda a: np.clip(0.26 + (a - 0.22) * 2.0, 0.10, 0.8)
    brow = []
    out = lambda k: np.sign(k[:, 0] - 547)
    fan = lambda k: np.c_[out(k) * np.interp(np.abs(k[:, 0] - 547), [40, 110, 230], [0.35, 0.9, 1.0]), np.interp(np.abs(k[:, 0] - 547), [40, 110, 170, 230], [-0.9, -0.50, -0.10, 0.25])]
    for q in (BROWS, mirror(BROWS)[::-1]):
        brow.append(tufts(me.face, front, slim(q, 0.80), skin, rng, 4.8, (34, 72), 0.00050, (-0.0005, 0.0011), lambda k: np.c_[out(k), np.full(len(k), -0.25)], dark, bare=True, n=6))
        brow.append(tufts(me.face, front, slim(q, 0.92), skin, rng, 9.0, (16, 30), 0.00030, (0.0, 0.0012), fan, dark, bare=True, n=6, free=True))
    temple = tufts(
        me.beside,
        side,
        TEMPLE,
        lambda q: smin(skin(q), cap(q), 0.012),
        rng,
        12,
        (70, 180),
        0.0011,
        (-0.0012, 0.0006),
        lambda q: np.tile([-0.85, 0.5], (len(q), 1)),
        lambda a: grey(a) - 0.04,
        n=8,
        bare=True,
        root=0.05,
        thin_edge=46,
    )
    for k in (temple,):  # the side view only shows his right
        k.all += [(v * [-1, 1, 1], f[:, ::-1], n * [-1, 1, 1], marks) for v, f, n, marks in k.all]
    groups = {"hair": ([back], 1.0), "beard": ([*beard, temple], 1.5), "beard.under": (below, 0.9), "moustache": (lip, 1.6), "moustache.under": (below_lip, 0.9), "brow": (brow, 1.8)}
    cut = {name: joined(many, dense, name == "hair", fig.fine < 2) for name, (many, dense) in groups.items()}
    # below the ears the hair hangs free: two links on each side and two behind
    v = cut["hair"][0]
    high, wide = me.grown(me.p.v[[POINTS["ear.low.R"]]])[0, 2] + 0.010, 0.055
    for name, on in (("HairL", (v[:, 0] > wide) & (v[:, 1] < 0.05)), ("HairR", (v[:, 0] < -wide) & (v[:, 1] < 0.05)), ("HairB", (np.abs(v[:, 0]) < wide) & (v[:, 1] > 0))):
        z = np.linspace(high, np.quantile(v[on, 2], 0.03), 3)
        me.tails[name] = np.array([v[on & (np.abs(v[:, 2] - h) < 0.010)].mean(0) for h in z])
    loose = Loose("Head", ("HairL", "HairR", "HairB"), high, 0.055)
    for (name, (v, f, n, marks, *_)), place in zip(cut.items(), on_page([q[4:] for q in cut.values()])):
        paint = Combed(Ramp(BROW if name == "brow" else GREY), strands=0.0011 if name == "hair" else 0.0007, clear=1.5 if name == "hair" else 1.4, loose=0.35 if "under" in name else 1.0)
        v = v if name == "hair" else me.grown(v)
        ball = hang if name == "hair" else lambda q: field(me.bare(q))
        n = unit(n + 0.9 * unit(gradient(ball, v)))  # light falls over the hair as one mass first, and over its locks second
        moves = {} if name == "hair" else human.carried(me, v, me.grown(me.lips)[:, 2].mean() if name.startswith("moustache") else None)
        fig.add(name, v, f, paint, morphs=moves, normal=n, marks=marks, uv=place, bones=loose if name == "hair" else "Head", occlude=0.55, sheet="hair")


def joined(many, dense, under, light):
    """Several sets of locks as one, cut open into strips."""
    parts = [k.strips(dense, under, light) for k in many]
    start, first = (np.cumsum([0] + [len(p[j]) for p in parts]) for j in (0, 5))
    whole = [np.concatenate([p[j] for p in parts]) for j in range(6)]
    whole[1] = np.concatenate([p[1] + k for p, k in zip(parts, start)])
    whole[4] = np.concatenate([p[4] + [0, 0, k] for p, k in zip(parts, first)])
    return whole


def at(front, side, py):
    """A place from the pictures of the whole body: column in the front one, column in the side one, row."""
    return vec((front - FRONT[0]) / FRONT[2], (SIDE_0 - side) / FRONT[2], (FRONT[1] - py) / FRONT[2])


BAND = (1.7265, 0.340)  # lower edge of the bandana 7 cm in front of the middle, and how much it falls towards the back


HAT_AT, HAT_TILT = (0, -0.062, 1.758), 0.33


def band_low(q):
    """How high the lower edge of the bandana lies at places round his head. Behind it climbs from the knot to his left."""
    left = np.clip((q[:, 0] + 0.06) / 0.15, 0, 1)
    return BAND[0] - BAND[1] * (q[:, 1] + 0.07) + 0.030 * left * left * (3 - 2 * left) * np.interp(q[:, 1], [-0.12, 0, 0.08], [0, 0.45, 1])


def seat(q):
    """The height at which the hat sits on his head. It sits lower behind."""
    return HAT_AT[2] - HAT_TILT * (q[..., 1] - HAT_AT[1])


def bandana(fig, me):
    """A cloth round the head under the hat, twisted into three turns and tied behind his right ear. Its ends hang free."""
    kerchief = lambda q: (np.arctan2(q[:, 0], -q[:, 1] - 0.07) * 0.09 + 0.3 * q[:, 2], q[:, 2] - 0.3 * q[:, 0])
    skull, cap, middle, r = me.hair
    v, f = surface(lambda q: np.minimum(cap(q), skull(q) + 0.004), middle - vec(0.14, 0.16, 0.13), middle + vec(0.14, 0.17, 0.10), 0.006)
    round_head = np.concatenate([me.grown(v), me.grown(me.skin[me.skin[:, 2] > me.neck + 0.1])])
    tilt = unit(vec(0, BAND[1], 1))
    c = vec(0, -0.07, BAND[0])
    c[1] = round_head[np.abs((round_head - c) @ tilt) < 0.01][:, 1].mean()
    c[2] -= BAND[1] * (c[1] + 0.07)
    s, many = np.linspace(-0.026, 0.092, 32), 144
    ring = wrap(round_head, c + tilt * s[:, None], 0.0, many)[0].reshape(len(s), many, 3)
    ring = gaussian_filter(ring, (1.0, 2.0, 0), mode=("nearest", "wrap", "nearest"))
    a = np.linspace(0, 2 * np.pi, many, endpoint=False)  # from the front
    t = np.linspace(0, 1, 13)[:, None]
    at_edge = np.stack([[np.interp(0, s, ring[:, i, k]) for i in range(many)] for k in range(3)], -1)
    climb = 1000 * (band_low(at_edge) - at_edge[:, 2])
    # where each turn starts above the lower edge, how wide it is and how far it lies out, in millimetres
    for low, wide, lift in ((1 + 3 * np.sin(a + 0.3), 25, 1.5), (20 + 5 * np.sin(a - 0.5), 30, 2.0), (11 + 9 * np.sin(a + 0.9) + 2 * np.sin(2 * a), 18 + 4 * np.cos(2 * a), 5.0)):
        up = (climb + low - 4.5 * (1 - np.cos(a)) + (wide + 3 * (1 - np.cos(a))) * t) / 1000  # wider behind
        g = np.stack([[np.interp(up[:, i], s, ring[:, i, k]) for i in range(many)] for k in range(3)], -1).transpose(1, 0, 2)
        out = unit((g - c) - tilt * ((g - c) @ tilt)[..., None])
        high = -3 + (lift + 4.5) * np.sqrt(np.clip(4 * t * (1 - t), 0, 1)) + 0.9 * np.sin(2 * np.pi * (2.4 * t + 0.35 * np.sin(2 * a + low / 9)))
        g = g + out * high[..., None] / 1000
        g[..., 2] = np.minimum(g[..., 2], seat(g) + 0.04 * np.clip(-g[..., 1] / 0.05, 0, 1))  # behind, nothing of it may look out inside the brim
        f = grid_faces(len(t), many, closed=True)
        fig.add("bandana", g.reshape(-1, 3), facing(g.reshape(-1, 3), f, c), RED, bones="Head", density=1.2, grain=Woven(kerchief, **KERCHIEF))
    knot = at(596 - 78, 370, 212)
    v, f = surface(
        lambda q: ellipsoid(q, knot, (0.024, 0.026, 0.023)) + 0.0025 * np.sin(np.arctan2(q[:, 2] - knot[2], q[:, 1] - knot[1]) * 3 + (q[:, 0] - knot[0]) * 90), knot - 0.035, knot + 0.035, 0.0025
    )
    fig.add("knot", v, f, RED, tris=400, bones="Head", grain=Woven(kerchief, **KERCHIEF))
    for name, half, line in (
        ("KnotA", 0.034, [(505, 368, 210), (462, 330, 232), (414, 296, 262), (376, 268, 300)]),
        ("KnotB", 0.031, [(502, 372, 220), (478, 350, 262), (450, 326, 310), (420, 308, 368)]),
        ("KnotB", 0.021, [(508, 376, 222), (500, 368, 262), (482, 352, 300), (470, 338, 336)]),
    ):
        q = np.array([at(*k) for k in line])
        k = Locks(around=20, along=30, ridge=0.5, bend=0.05)
        t = np.linspace(0, 1, 30)
        wave = 0.004 * np.sin(t * 9 + half * 200)[:, None] * t[:, None] * unit(vec(-0.45, 0.75, 0.45))
        k.add(
            curve([0, 0.33, 0.66, 1], q)(t) + wave,
            half * np.interp(t, [0, 0.12, 0.45, 0.72, 1], [0.35, 0.6, 1, 0.85, 0]),
            np.interp(t, [0, 0.5, 1], [0.013, 0.007, 0.002]),
            np.broadcast_to(unit(vec(-0.45, 0.75, 0.45)), (30, 3)),
            0,
            (3, 0.45, 0.25),
        )
        v, f, n, _ = k.mesh()
        fig.add("tail", v, f, RED, bones=name, grain=Woven(kerchief, **KERCHIEF))
        me.tails.setdefault(name, q)


def rings(fig, me):
    """A gold ring in each ear."""
    a = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    for s in (-1, 1):
        o = me.grown(me.p.v[[POINTS["ear.low." + ("L" if s > 0 else "R")]]])[0] + vec(s * 0.006, 0.0, -0.0165)
        way = unit(vec(s * 0.75, -0.9, 0))
        line = o + 0.0160 * (np.cos(a)[:, None] * way + np.sin(a)[:, None] * vec(0, 0, 1))
        fig.add("ring", *tube(line, np.outer(0.0034 - 0.0012 * np.sin(a), [1, 1]), 12, up=np.cross(way, vec(0, 0, 1)), closed=True), BUTTON, bones="Head", metal=0.55, grain=Brass(old=0.4, rough=0.30))


# the edge of the hat, from the front corner round his right side to the middle of the back: columns front and side, row
HAT = [  # the edge of the brim from the middle in front round his right side to the middle behind: column in front, column from the side, row
    (596, 676, 39),
    (572, 664, 36),
    (546, 634, 28),
    (522, 590, 26),
    (502, 540, 31),
    (484, 492, 52),
    (468, 446, 80),
    (453, 404, 103),
    (436, 372, 109),
    (420, 344, 98),
    (404, 316, 92),
    (390, 290, 104),
    (376, 270, 130),
    (366, 256, 156),
    (370, 252, 174),
    (384, 258, 168),
    (400, 276, 142),
    (420, 300, 118),
    (444, 326, 114),
    (468, 350, 104),
    (492, 384, 84),
    (522, 412, 69),
    (556, 426, 65),
    (596, 430, 69),
]


HAT_FOLDS = [
    (-60, 90, -20, 30, 40),
    (40, 110, 80, 40, 36),
    (-250, 60, -170, 10, 34),
    (180, 70, 240, 20, 34),
    (330, 90, 400, 30, 40),
    (-420, 100, -340, 40, 40),
]  # dents in old felt: round it and above the head, in millimetres


def hat(fig, me):
    """A tricorne: a brim turned up all round a low crown, so high that the crown is only seen from above. The front
    corner stands forward, the two behind stand out to the sides and lower."""
    from scipy.interpolate import CubicSpline

    e = np.array([at(FRONT[0] - (FRONT[0] - a) * 0.93, b, r) for a, b, r in HAT])  # drawn a little to his right
    e = np.concatenate([e, e[-2:0:-1] * [-1, 1, 1], e[:1]])
    step = np.r_[0, np.cumsum(np.linalg.norm(np.diff(e, axis=0), axis=1) ** 0.6)]
    cols, rows = 193, 33
    g = CubicSpline(step, e, bc_type="periodic")(np.linspace(0, step[-1], cols))
    g = np.concatenate([g[cols // 2 :], g[1 : cols // 2 + 1]])  # the seam lies behind
    c, half, tilt = vec(*HAT_AT), vec(0.114, 0.130), HAT_TILT
    # the ring round the head gets a point for each point of the edge, evenly, so that the felt is not pulled into the corners
    turn = np.unwrap(np.arctan2(-(g[:, 0]), -(g[:, 1] - c[1])))
    even = np.linspace(turn[0], turn[-1], cols)
    turn = turn * 0.45 + even * 0.55
    ring = np.c_[-np.sin(turn) * half[0], c[1] - np.cos(turn) * half[1] * (1 + 0.25 * np.clip(-np.cos(turn), 0, 1)), np.zeros(cols)]
    ring[:, 2] = c[2] - tilt * (ring[:, 1] - c[1])  # and closes over the bandana
    soft = np.concatenate([g[:-1]] * 3)
    soft = gaussian_filter(soft, (cols / 22, 0), mode="nearest")[cols - 1 : 2 * cols - 1]  # the felt under the wavy edge is one broad shape
    out = unit((ring - c) * [1, 1, 0])
    far = np.clip(((soft - ring) * out).sum(1), 0, 9)
    aside = (soft - ring) * [1, 1, 0] - out * ((soft - ring) * out).sum(1)[:, None]
    bulge = ring + out * (0.034 + 0.62 * far)[:, None] + aside * 0.55 + vec(0, 0, 1) * (0.010 - 0.40 * np.clip(far, 0, 0.06))[:, None]
    s = np.linspace(0, 1, rows)[:, None, None]
    top = soft * (1 - s**3) + g * s**3
    sheet = ring * (1 - s) ** 2 + 2 * bulge * s * (1 - s) + top * s**2
    centre = c + vec(0, 0, 0.05)
    v, f = sheet_faces(sheet, centre)
    dent = lambda q: (np.arctan2(q[:, 0], -(q[:, 1] - c[1])) * 0.15, q[:, 2] - c[2])
    v, light = folded(v, f, (dent, Relief([wedge(*w) for w in HAT_FOLDS], steep=0.30, reach=0.06, most=0.006, clear=1.0), None))
    sheet = v.reshape(sheet.shape)
    sheet[:, -1] = sheet[:, 0]
    thick = 0.007 * np.clip(np.linspace(0, 6, rows), 0, 1)[:, None, None]  # outside and lining meet at the head, or one looks between them
    sheet_of_cloth(fig, "hat", sheet, (7, 61), (5, 37), thick, FELT, FELT2, centre, light, bones="Head", sheet="gear", grain=HAT_HIDE)
    fig.add("hat_trim", *band(sheet[::-1], 0.020, 2, lift=0.0028, thick=0.007, braid=True), GOLD, bones="Head", sharp=60, rounds=1, sheet="gear", grain=BRAID)
    a, up = np.meshgrid(np.linspace(0, 2 * math.pi, 36, endpoint=False), np.linspace(0, 1, 10))
    high = 0.102
    wide = (1 - up**2.6) ** 0.5 * (1 - 0.05 * up)
    back = 1 + 0.25 * np.clip(-np.cos(a), 0, 1) * (1 - up) ** 4  # its lower edge is the ring of the brim all round, or one sees the scarf and the sky between them
    y = -np.cos(a) * half[1] * wide * back
    v = np.stack([np.sin(a) * half[0] * wide, c[1] + y + 0.010 * up, c[2] - tilt * y * (1 - up) + high * up], -1)
    v[..., 1] -= 0.55 * np.clip(v[..., 1] - c[1], 0, 1) * np.clip(up * 1.6, 0, 1)  # the brim leans over it behind
    q = sheet[0, :-1] - c  # and it runs on a little into the felt, wherever that really lies
    way = np.arctan2(q[:, 0], -q[:, 1])
    order = np.argsort(way)
    rim = (
        c
        + vec(0, 0, 0.003)
        + (1.02 + 0.10 * np.abs(np.sin(a[0])) ** 1.4)[:, None] * np.stack([np.interp((a[0] + np.pi) % (2 * np.pi) - np.pi, way[order], x[order], period=2 * np.pi) for x in q.T], -1)[None]
    )
    v[0] = rim[0] * 0.3 + v[0] * 0.7 + vec(0, 0, 0.004)
    v = np.concatenate([rim, v]).reshape(-1, 3)[: 10 * 36 + 1]  # the top is one point
    k = np.arange(0, 36, 2)
    f = np.concatenate([grid_faces(10, 36, closed=True), np.stack([324 + k, 325 + k, 324 + (k + 2) % 36, k * 0 + 360], 1)])
    f = facing(v, f, c)
    fig.add("crown", v, f, FELT, bones="Head", sharp=60, rounds=1, sheet="gear", grain=HAT_HIDE)
    deep = c + vec(0, 0, 0.03)  # from below one looks past the scarf into it, so it has an inside
    fig.add("crown_lining", deep + (v - deep) * np.where(np.arange(len(v)) < 36, 0.998, 0.965)[:, None], f[:, ::-1], FELT2, bones="Head", sharp=60, sheet="gear", density=0.3)


def both(locks, draw):
    """The same lock on both sides of the head."""
    draw(locks)
    v, f, n, marks = locks.all[-1]
    locks.all.append((v * [-1, 1, 1], f[:, ::-1], n * [-1, 1, 1], marks))


# --- clothes, in places of the pictures of the whole body: columns, rows ------------------------------------------
SKIN_SHOWS = [(515, 290), (524, 330), (533, 365), (545, 397), (566, 436), (586, 472), (604, 513), (614, 472), (626, 436), (643, 397), (653, 365), (660, 330), (668, 290)]
OPEN = [  # where the coat stands open: his right edge downwards, then his left edge upwards
    (500, 250), (498, 380), (501, 430), (505, 485), (516, 520), (524, 548), (518, 582), (508, 620), (499, 655), (490, 700), (483, 760),
    (762, 760), (749, 700), (735, 650), (713, 600), (703, 552), (697, 520), (694, 485), (693, 430), (696, 380), (694, 250),
]  # fmt: skip
SHIRT_FOLDS = [  # the shaded sides of the folds, as drawn in the front picture
    [(596, 566), (566, 582), (530, 612), (552, 606), (598, 588)], [(668, 540), (650, 580), (612, 622), (650, 606), (680, 566)],
    [(556, 500), (580, 536), (598, 556), (592, 526), (574, 496)], [(524, 606), (512, 646), (534, 642), (548, 618)], [(566, 648), (606, 640), (660, 634), (628, 658), (584, 660)], [(664, 634), (690, 656), (716, 642), (694, 622)],
]  # fmt: skip
PLACKET = [(601, 512), (603, 534), (602, 559), (597, 584), (602, 608), (605, 633), (600, 672)]  # the seam down the middle of it
PLEATS = [  # the same in the front of the trousers, under the sash
    [(536, 798), (552, 800), (560, 850), (549, 892), (546, 840)], [(584, 798), (598, 798), (600, 860), (596, 900), (590, 846)], [(630, 800), (644, 798), (640, 850), (628, 884)], [(664, 798), (686, 798), (672, 846), (658, 880)], [(506, 800), (518, 798), (516, 850), (504, 880)],
]  # fmt: skip
ARM_FOLDS = [  # round the sleeve, and above the elbow
    (-70, 170, 25, 95, 30), (20, 190, 85, 120, 26), (95, 150, 160, 70, 28), (-150, 160, -80, 80, 28), (-60, 60, 40, 5, 26), (60, 45, 130, -10, 26), (-160, 40, -90, 0, 24), (-20, -20, 60, -70, 22), (100, -40, 170, -80, 22), (-130, -30, -60, -75, 22),
]  # fmt: skip
CHEST_FOLDS = [(-215, 250, -150, 130, 30), (-190, 150, -120, 40, 30), (-150, 60, -110, -10, 26), (215, 250, 150, 130, 30), (190, 150, 130, 40, 30), (160, 60, 120, -10, 26)]
BACK_FOLDS = [  # across the back, and above the seam
    (-190, 300, -60, 170, 44), (-60, 330, 20, 190, 40), (70, 300, 170, 200, 44), (-170, 130, -30, 40, 38), (30, 150, 150, 50, 38), (-60, 90, 50, 14, 30), (-200, 60, -120, 8, 26), (110, 60, 200, 10, 26),
]  # fmt: skip
SKIRT_FOLDS = [  # down the skirt of the coat: degrees round, from, to (millimetres under the seam), width
    (60, 20, 480, 40), (82, 120, 520, 46), (104, 10, 420, 44), (124, 150, 520, 50), (236, 150, 520, 50), (256, 10, 420, 44), (278, 120, 520, 46), (300, 20, 480, 40),
]  # fmt: skip
PLEATS_BACK = [(142, 470, 40), (154, 540, 46), (167, 500, 42), (193, 500, 42), (206, 540, 46), (218, 470, 40)]  # laid into the back seam: degrees round, how far down (millimetres), width
TROUSER_FOLDS = [  # round the leg, and above the fullest place over the boot
    (-150, 60, -20, 18, 36), (-40, 84, 90, 40, 34), (60, 30, 180, -4, 34), (-90, 4, 40, -36, 34), (20, -20, 130, -58, 30), (-190, 10, -90, -40, 32), (-230, 90, -130, 50, 34), (170, 90, 250, 40, 34),
    (-100, 420, -60, 190, 40), (90, 400, 50, 160, 40), (0, 260, 80, 130, 34),
    (275, 60, 190, 30, 32), (-280, 20, -190, 60, 30), (280, 4, 200, -30, 28), (-270, 110, -215, 150, 34), (262, 130, 210, 96, 34),
]  # fmt: skip
BOOT_FOLDS = [
    (-205, 110, -120, 145, 24),
    (205, 160, 125, 118, 24),
    (-200, 205, -130, 180, 22),
    (190, 215, 140, 240, 22),
    (-160, 85, -90, 110, 18),
    (170, 75, 100, 95, 18),
    (-75, 95, 45, 45, 26),
    (85, 140, -20, 92, 24),
    (-70, 190, 20, 140, 24),
    (90, 230, 10, 185, 24),
    (-130, 120, -80, 50, 22),
    (140, 80, 90, 10, 20),
]
row = lambda r: (FRONT[1] - np.asarray(r, float)) / FRONT[2]
col = lambda c: (np.asarray(c, float) - FRONT[0]) / FRONT[2]
back_col = lambda c: (SIDE_0 - np.asarray(c, float)) / FRONT[2]
WIDE_GOLD = 0.019  # the gold along the edges, in metres
SEAM = 690  # the row of the coat's waist seam
drawn = lambda shapes, low: [np.c_[col(np.array(q)[:, 0]), row(np.array(q)[:, 1]) - row(low)] for q in shapes]
arch = lambda q: 0.040 * np.clip(np.cos(np.arctan2(q[..., 0], q[..., 1] + 0.03)), 0, 1) ** 1.5  # the seam runs higher behind


def belted(q):
    """0 to 1: how firmly cloth is held at the waist. Coat, shirt and sash share it, or one comes through the other when he turns."""
    k = np.clip((row(SEAM) + arch(q) + 0.105 - q[..., 2]) / 0.080, 0, 1)
    return k * k * (3 - 2 * k)


def worn_on(me, v):
    """The bones of cloth that lies on the body and is held at the waist."""
    return Follow(v, cKDTree(me.skin).query(v)[1], sewn=("Hips", belted(v)))


class Surface:
    """Finds the place on a piece of cloth that a spot of the front picture shows."""

    def __init__(self, v, f):
        from mathutils.bvhtree import BVHTree

        self.tree = BVHTree.FromPolygons(np.asarray(v).tolist(), tris(f).tolist())

    def __call__(self, x, z, start=-1.0):
        """(points, normals) in front, nan where there is no cloth."""
        from mathutils import Vector

        p, n = np.full((len(x), 3), np.nan), np.full((len(x), 3), np.nan)
        for i, (a, b) in enumerate(zip(x, z)):
            q, m, *_ = self.tree.ray_cast(Vector((a, start, b)), Vector((0, 1, 0)))
            if q is not None:
                p[i], n[i] = q, m
        return p, n * -np.sign(n[:, 1:2])

    def spots(self, places, lift=0.0, many=None):
        """The same for places in the front picture, many of them evenly along the line."""
        q = np.array(places, float)
        if many:
            t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
            t, u = t / t[-1], np.linspace(0, 1, many)
            q = np.c_[np.interp(u, t, q[:, 0]), np.interp(u, t, q[:, 1])]
        p, n = self(col(q[:, 0]), row(q[:, 1]))
        ok = np.isfinite(p[:, 0])
        for k in range(3):
            p[:, k], n[:, k] = (np.interp(np.arange(len(q)), np.flatnonzero(ok), a[ok, k]) for a in (p, n))
        n = unit(n)
        p[:, 0], p[:, 2] = col(q[:, 0]), row(q[:, 1])
        return p + n * lift, n


# what the cloth and the leather are up close, and how long he has worn them
WOOL = dict(size=0.0018, faded="#6f674c", worn=0.20, thread="#59573f")
SHIRTING = dict(size=0.0015, faded="#ecd9b0", worn=0.15, seed=2, thread="#a88a5c")
DUCK = dict(size=0.0019, faded="#d9bd8a", worn=0.20, seed=4, thread="#6e5231")
GAUZE = dict(size=0.0021, show=0.04, warp=0.45, slub=0.9, faded="#d9785a", worn=0.20, seed=3)
KERCHIEF = dict(size=0.0014, faded="#c56a4e", worn=0.20, seed=5)
HAT_HIDE, CUFF_HIDE, BOOT_HIDE = (
    Leather(much=0.35, worn=0.35, rough=0.74, seed=1),
    Leather(much=0.4, worn=0.4, size=0.8, rough=0.70, seed=2),
    Leather(crack="#8a5a3a", much=0.3, worn=0.5, size=0.9, rough=0.72, seed=3),
)
BRAID = Braid(worn=0.25)
flat_front = lambda q: (q[:, 0], q[:, 2])


def polyline(line):
    """How far places lie from a line in the front picture, in its columns."""
    q = np.array(line, float)
    q = np.array([q[0] + (q[-1] - q[0]) * t for t in np.linspace(0, 1, 2)]) if len(q) < 2 else q
    a, b = q[:-1], np.diff(q, axis=0)

    def far(p):
        e = np.c_[p[:, 0] * FRONT[2] + FRONT[0], FRONT[1] - p[:, 2] * FRONT[2]][:, None] - a
        t = np.clip((e * b).sum(2) / (b * b).sum(1), 0, 1)
        return np.linalg.norm(e - t[..., None] * b, axis=2).min(1)

    return far


CHEST = [  # throat and chest as drawn: line, half width in columns, how dark
    ([(604, 411), (605, 448), (604, 479), (606, 500)], 3.2, 0.20), ([(577, 402), (593, 417), (602, 440)], 3.6, 0.16), ([(636, 396), (621, 417), (608, 440)], 3.6, 0.16),
    ([(544, 396), (565, 389), (584, 400)], 3.0, 0.16), ([(652, 383), (630, 391), (615, 400)], 3.0, 0.16),
    ([(537, 331), (560, 368), (584, 396)], 4.0, 0.16), ([(646, 331), (630, 365), (612, 396)], 4.0, 0.16), ([(594, 398), (602, 402)], 6.0, 0.16),
]  # fmt: skip


def chest(q, n):
    """The value of throat and chest: dark along collarbones, tendons and breastbone, light beside them."""
    on = np.flatnonzero((q[:, 2] < row(322)) & (q[:, 2] > row(520)) & (np.abs(q[:, 0]) < 0.11) & (n[:, 1] < 0.1))
    out = np.zeros(len(q))
    for line, wide, much in CHEST:
        d = polyline(line)(q[on]) / wide
        out[on] -= much * (np.exp(-(d**2)) - 0.55 * np.exp(-((d - 2.2) ** 2)))
    return out


def chest_hair():
    """Short hairs that fan out from the middle of his chest."""
    rng = np.random.default_rng(5)
    lines = []
    for _ in range(46):
        x, y = rng.normal(0, 9), rng.uniform(412, 486)
        x *= 1 - (y - 412) / 130
        s, long = np.sign(x) * rng.uniform(0.3, 1.1), rng.uniform(8, 17)
        lines.append(polyline([(604 + x, y), (604 + x + s * long * 0.45, y + long * 0.45), (604 + x + s * long * 0.65, y + long)]))
    return lambda q, n: 0.55 * np.max([np.exp(-((k(q) / 0.55) ** 2)) for k in lines], 0) * (n[:, 1] < 0) if len(q) else np.zeros(0)


def shirt(fig, me):
    """An open linen shirt over a broad belly: only the front of it is ever seen."""
    skin = Surface(me.p.v, me.p.f[(me.p.f < human.SKIN_POINTS).all(1)])
    x, z = np.meshgrid(np.linspace(-0.168, 0.168, 85), np.linspace(row(350), row(706), 107))
    front = curve(-row([370, 450, 500, 550, 600, 632, 650, 668, 706]), [-0.10, -0.190, -0.224, -0.250, -0.272, -0.284, -0.280, -0.262, -0.240])
    p, _ = skin(x.ravel(), z.ravel())
    y = p[:, 1].reshape(x.shape)
    y = np.where(np.isfinite(y), y, 0.0)
    round_ = -0.045 - (-0.045 - front(-z)) * (1 - (np.abs(x) / 0.174) ** 1.8) ** 0.62
    y = y - 0.007 + np.minimum(round_ - y + 0.007, 0) * np.clip((row(420) - z) / 0.09, 0, 1)
    y = gaussian_filter(y, 1.5, mode="nearest")
    y = np.minimum(y, np.where(np.isfinite(p[:, 1].reshape(x.shape)), p[:, 1].reshape(x.shape) - 0.006, y))
    g = np.stack([x, y, z], -1)
    v, f = sheet_faces(g, (0, 0.1, 1.2))
    # more linen than room: it bulges over the sash and falls in folds from his chest
    held = np.clip(np.max([(np.abs(v[:, 0]) - 0.140) / 0.02, (row(392) - v[:, 2]) * -40, (row(676) - v[:, 2]) / 0.008], 0), 0, 1)
    held = np.maximum(held, np.clip((v[:, 2] - row(540)) / 0.05, 0, 0.8) * (np.abs(v[:, 0]) < 0.10))  # round the opening
    v = drape(v, f, (v + [0, 0.006, 0], f), held, v * [1.07, 1, 1.07], frames=40, bend=1.0, gap=0.003)
    v, light = folded(
        v,
        f,
        (
            lambda q: (q[:, 0], q[:, 2] - row(664)),
            Relief(drawn([*SHIRT_FOLDS, [(602, 516), (607, 518), (606, 600), (612, 640), (604, 660), (606, 630), (599, 590)]], 664), steep=0.42, reach=0.06, most=0.013, clear=1.0),
            None,
        ),
    )
    opening = lambda v: signed(SKIN_SHOWS, v[:, 0] * FRONT[2] + FRONT[0], FRONT[1] - v[:, 2] * FRONT[2]) / FRONT[2]
    v = ironed(v, f, np.clip(1.4 - np.abs(opening(v)) / 0.012, 0, 1), 12)  # a hem lies smooth, or its edge looks frayed from the side
    real = (v[:, 2] < row(376)) | (np.abs(v[:, 0]) < 0.075)
    me.belly, me.linen = Surface(v, f), (v, f[real[f].all(1)])
    coat_ = signed(OPEN, v[:, 0] * FRONT[2] + FRONT[0], FRONT[1] - v[:, 2] * FRONT[2]) / FRONT[2]
    v = v - normals(v, f) * (0.010 * np.clip((-coat_ - 0.004) / 0.012, 0, 1) * np.clip((row(400) - v[:, 2]) / 0.03, 0, 1))[:, None]  # under the coat it lies deeper, and never comes through
    beside_neck = np.where(v[:, 2] > row(374), np.minimum(np.abs(v[:, 0] - 0.006) - 0.066, 0.116 - np.abs(v[:, 0])), 0.05)
    v, f = clipped(v, f, np.minimum(np.minimum(-opening(v), beside_neck), coat_ + 0.026), 0.005)
    seam = polyline(PLACKET)
    fold = lambda q, n: 0.75 * np.exp(-((seam(q) / 1.1) ** 2)) * (q[:, 1] < 0) * (q[:, 2] < row(505))
    beside = lambda q, n: (
        0.35 * np.exp(-(((seam(q) - 4.5) / 2.6) ** 2)) * (q[:, 1] < 0) * (q[:, 2] < row(505)) * (q[:, 0] > col(np.interp(-q[:, 2], -row([p[1] for p in PLACKET]), [p[0] for p in PLACKET])))
    )
    fig.add(
        "shirt",
        v,
        f,
        Over(LINEN, (beside, Flat("#ecd3ab")), (fold, Flat("#8d633b"))),
        bones=worn_on(me, v),
        tris=480,
        light=light,
        grain=Woven(flat_front, **SHIRTING, seams=[Seam(lambda q, n: (np.where(n[:, 1] < 0, (seam(q) - 9.5) / FRONT[2], 9.0), q[:, 2]), (0.0,), 0)]),
    )
    me.shirt = v
    # over the shoulders and round the neck, for the collar to be sewn to
    z = me.p.v[:, 2]
    keep = (
        (part_of(me.p, "UpperChest", "Chest", "Neck", "Shoulder") > 0.5)
        & (z > np.where(me.p.v[:, 1] > -0.05, me.j["Neck"][2] + 0.005, row(500)))
        & (z < me.j["Neck"][2] + 0.035)
        & (np.abs(me.p.v[:, 0]) < 0.140)
        & (np.arange(len(z)) < human.SKIN_POINTS)
    )
    v, f, used = skin_cloth(me.p, keep, 0.0045, 4)
    v, f = finer(v, f, 1)
    v, f = clipped(v, f, np.where(v[:, 1] < 0, -opening(v) - 0.002, 0.05), 0.004)
    fig.add("shirt", v, f, LINEN, bones=worn_on(me, v), tris=260, grain=Woven(flat_front, **SHIRTING))
    # the collar: from the back of the neck to the end of the opening, where it folds and its free edge, columns front and side, row
    fold = [
        (601, 396, 290),
        (560, 402, 291),
        (533, 424, 296),
        (522, 446, 302),
        (525, 470, 316),
        (528, 497, 332),
        (530, 518, 345),
        (532, 535, 358),
        (538, 548, 377),
        (546, 558, 397),
        (565, 569, 430),
        (585, 581, 470),
        (604, 592, 516),
    ]
    free = [
        (601, 390, 306),
        (556, 397, 307),
        (527, 420, 308),
        (517, 440, 310),
        (507, 464, 326),
        (502, 490, 344),
        (500, 510, 361),
        (497, 526, 380),
        (498, 537, 397),
        (516, 556, 426),
        (548, 570, 453),
        (575, 580, 484),
        (600, 592, 521),
    ]
    body = Surface(np.concatenate([me.p.v, v]), np.concatenate([me.p.f[(me.p.f < human.SKIN_POINTS).all(1)], tris(f)[:, [0, 1, 2, 2]] + len(me.p.v)]))
    under = np.concatenate([me.skin, me.shirt, v])
    tree, s = cKDTree(under), np.linspace(0, 1, 60)
    ends = np.interp(s, [0.93, 1], [1, -0.6])  # it runs out under the end of the opening

    def front(q):
        y = [s(q[:, 0], q[:, 2])[0][:, 1] for s in (body, me.belly)]
        return np.min([np.where(np.isfinite(k), k, 9.0) for k in y] + [q[:, 1] + 0.012], 0)

    edge_ = lambda q: 0.5 - 0.5 * np.cos(np.pi * np.clip((row(345) - q[:, 2]) / (row(345) - row(385)), 0, 1))  # from where it lies on his chest
    # the opening isn't the same on both sides: how much further from the middle the left edge is, in columns
    other = lambda r: np.interp(r, [340, 365, 397, 436, 472, 513], [0, 6, 4, 0, -8, -16])

    def half(left):
        """Seam, fold and free edge of one side, from the back of the neck to the end of the opening."""
        lines = []
        for line, off in zip((fold, free), (0.004, 0.006)):
            off = off * ends
            q = np.array([at(c + left * other(r), d, r) for c, d, r in line])
            q[0, 0] = 0
            q = resampled(curve(np.linspace(0, 1, len(q)), q)(np.linspace(0, 1, 400)), np.linspace(0, 1, 400), s)
            chest = edge_(q)
            q[:, 1] += (np.minimum(q[:, 1], front(q) - off) - q[:, 1]) * chest
            lines.append(q)
        a, b = lines
        # sewn on: round the neck three centimetres further down, beside the opening on the cloth right under it
        chest = np.clip((row(325) - a[:, 2]) / (row(325) - row(372)), 0, 1)[:, None]
        q = a - np.outer(np.interp(s, [0, 0.35, 0.6], [0.034, 0.032, 0.026]), [0, 0, 1]) * (1 - chest) + unit(b - a) * 0.008 * chest
        low = gaussian_filter(under[tree.query(q)[1]], (1.5, 0), mode="nearest") * [0.97, 1, 1]
        low[:, 1] += 0.002 * chest[:, 0]
        low[0, 0] = 0
        return [q[::-1] * [-1, 1, 1] if left else q[1:] for q in (low, a, b)]

    low, fold, free = (np.concatenate(k) for k in zip(half(1), half(0)))
    notch = [(470, 393.5), (497, 393.5), (505, 380), (517, 371), (525, 373), (536, 391), (520, 427), (470, 427)]

    def cut(q):
        r = FRONT[1] - q[:, 2] * FRONT[2]
        return -signed(notch, FRONT[0] - np.abs(q[:, 0]) * FRONT[2] - (q[:, 0] > 0) * other(r), r) / FRONT[2]

    def lies(q, t):
        return np.c_[q[:, 0], q[:, 1] + (np.minimum(q[:, 1], front(q) - 0.0045 * np.r_[ends[::-1], ends[1:]]) - q[:, 1]) * edge_(q), q[:, 2]]

    fig.add(
        "collar",
        *collar(low, fold, free, lies=lies, cut=cut),
        LINEN,
        bones=Sewn(("shirt",), fold, low),
        sharp=60,
        sheet="gear",
        grain=Woven(flat_front, **SHIRTING, seams=[Seam(Along(free).field, (0.0055,), 0)]),
    )


def coat(fig, me):
    p, j = me.p, me.j
    me.wool = wool_chart(me)
    v, z = p.v, p.v[:, 2]
    seam = float(row(SEAM))
    arm = part_of(p, "UpperArm", "LowerArm", "Hand")
    t = {}
    for side in ("Left", "Right"):
        a, b, c = j[side + "UpperArm"], j[side + "LowerArm"], j[side + "Hand"]
        up, low = (v - a) @ unit(b - a) / np.linalg.norm(b - a), (v - b) @ unit(c - b) / np.linalg.norm(c - b)
        t[side] = np.where(low > 0, 1 + low, np.minimum(up, 1))
    along = np.where(v[:, 0] > 0, t["Left"], t["Right"])
    keep = (part_of(p, "Chest", "Spine", "Hips", "Shoulder", "Neck", "Head") > 0.5) & (z > seam - 0.070 + arch(v)) & (z < j["Neck"][2] + np.interp(v[:, 1], [-0.10, -0.02, 0.02], [-0.03, 0.0, 0.055]))
    keep |= (arm > 0.3) & (along < 1.62)
    keep &= np.arange(len(v)) < human.SKIN_POINTS
    bump = lambda x, at, wide: np.clip(1 - np.abs(x - at) / wide, 0, 1)
    behind = np.clip(v[:, 1] * 12, 0, 1)
    ease = 0.016 + 0.018 * bump(z, seam + 0.05, 0.16) * (1 - 0.4 * behind) + 0.012 * behind
    ease = ease + 0.026 * bump(z, seam - 0.02, 0.20) * np.clip(np.abs(v[:, 0]) / 0.12 - 0.3, 0, 1)  # straight down to the waist
    ease = np.where(arm > 0.5, 0.018 + 0.006 * np.clip(along * 2, 0, 1) + 0.010 * bump(along, 1.0, 0.35), ease)
    ease = ease * np.clip((j["Neck"][2] + 0.03 - z) / 0.06, 0.4, 1)
    rough, f, used = skin_cloth(p, keep, ease, 14)
    v, f = finer(rough, f, 1)
    from_ = cKDTree(rough).query(v)[1]
    trunk = arm[used][from_] < 0.4
    # it lies over the shirt in front
    near = (v[:, 1] < -0.02) & (np.abs(v[:, 0]) < 0.165) & (v[:, 2] < row(372))
    at = me.belly(v[near][:, 0], v[near][:, 2])[0][:, 1]
    want = np.zeros(len(v))
    off = 0.010 + 0.008 * np.clip((row(610) - v[near][:, 2]) / 0.05, 0, 1)  # and over the sash
    want[near] = np.minimum(np.where(np.isfinite(at), at - off, 0) - v[near][:, 1], 0)
    for _ in range(3):
        v[:, 1] += want
        want *= 0
        v = smooth(v, f, 3)
        at = me.belly(v[near][:, 0], v[near][:, 2])[0][:, 1]
        want[near] = np.minimum(np.where(np.isfinite(at), at - off, 0) - v[near][:, 1], 0)
    v[:, 1] += want
    k = np.clip(1 - (v[:, 2] - seam) / 0.16, 0, 1)
    wide = np.abs(v[trunk & (np.abs(v[:, 2] - seam) < 0.02)][:, 0]).max()
    v[trunk, 0] *= 1 - (1 - 0.216 / wide) * (k * k * (3 - 2 * k))[trunk]
    v, f, from_ = fallen(me, v, f, used[from_], arm[used][from_], along[used][from_], seam)
    trunk = arm[from_] < 0.4
    fades = lambda q: np.clip((0.215 - np.abs(q[:, 0])) / 0.03, 0, 1) * np.clip((q[:, 2] - seam - arch(q) + 0.005) / 0.03, 0, 1)
    layers = [
        (lambda q: (q[:, 0], q[:, 2] - seam), Relief([wedge(*w) for w in CHEST_FOLDS], steep=0.36, most=0.011, clear=1.0), lambda q, n: np.clip(-n[:, 1] * 3 - 0.4, 0, 1) * fades(q)),
        (lambda q: (-q[:, 0], q[:, 2] - seam), Relief([wedge(*w) for w in BACK_FOLDS], steep=0.32, most=0.011, clear=1.0), lambda q, n: np.clip(n[:, 1] * 3 - 0.4, 0, 1) * fades(q)),
    ]
    for side, s in (("Left", 1), ("Right", -1)):
        layers.append((*sleeve_chart(j, side, s), Relief([wedge(*w) for w in ARM_FOLDS], steep=0.42, reach=0.05, most=0.012, clear=1.0), None))
        layers[-1] = (layers[-1][0], layers[-1][2], layers[-1][1])
    me.over = Surface(v, f)
    skirt(fig, me)
    v = joined_waist(me, v, trunk, seam)
    calm = np.exp(-(((v[:, 2] - seam - arch(v) - 0.045) / 0.035) ** 2)) * trunk * np.clip((np.abs(v[:, 0]) - 0.10) / 0.05, 0, 1)
    v = joined_waist(me, ironed(v, f, calm, 40), trunk, seam)  # no shelf of wool over the hips
    v, light = folded(v, f, *layers)
    low = "Hips", belted(v) * trunk
    me.over, me.follow, cloth = Surface(v, f), Follow(v, from_, sewn=low), Follow(v, from_, normals(v, f), sewn=low)  # uncut, for the edges that are drawn on it
    inside = Follow(v, from_, -normals(v, f), sewn=low)
    away = signed(OPEN, v[:, 0] * FRONT[2] + FRONT[0], FRONT[1] - v[:, 2] * FRONT[2]) / FRONT[2]
    into = np.clip(1 - (v[:, 2] - seam - arch(v)) / 0.010, 0, 1.6) * trunk
    v = v - normals(v, f) * (0.0030 * into**2)[:, None]  # it is sewn to the skirt there, and both turn in to the seam
    hem = seam - 0.0045 + arch(v)
    v, f = clipped(v, f, np.minimum(np.where(v[:, 1] < -0.03, -away, 0.05), np.where(trunk, v[:, 2] - hem, 0.05)), 0.006)
    even = 0.6 * np.exp(-(((v[:, 2] - seam - 0.005 - arch(v)) / 0.03) ** 2)) * (np.abs(v[:, 0]) < 0.24)  # it lies close over the skirts here

    def sewn(q, n):  # the dark line where the sleeve is set in
        far, near = set_in(q)
        return near * (0.75 * np.exp(-((far / 0.0021) ** 2)) + 0.30 * np.exp(-(((far + 0.006) / 0.005) ** 2)))

    fig.add("coat", v, f, Over(COAT, (sewn, Flat("#161c1c"))), bones=cloth, tris=4000, spare=even, light=light, grain=Woven(me.wool, **WOOL, seams=coat_seams(me)))
    edge_ = -signed(OPEN, v[:, 0] * FRONT[2] + FRONT[0], FRONT[1] - v[:, 2] * FRONT[2]) / FRONT[2]
    seen = (v[:, 1] < 0.02) & (edge_ < 0.20) | (np.abs(v[:, 0]) < 0.34) & (v[:, 2] > 1.24) & (v[:, 1] < 0.07)  # past the belly one looks through the armhole into the sleeve
    sleeve = np.clip(set_in(v)[0] / 0.03, 0, 1)
    deep = np.interp(edge_, [0.02, 0.05], [0.005, 0.010]) * (1 - sleeve) + 0.020 * sleeve
    fig.add("coat_inside", *lined(v, f, seen, deep), LINING, bones=inside, tris=900)
    facings(fig, me)
    for side in ("Left", "Right"):
        cuff(fig, me, side)


def wool_chart(me):
    """Threads run down the trunk and along each sleeve."""
    arms = [limb([me.j[side + q] for q in ("UpperArm", "LowerArm", "Hand")], 0.075) for side in ("Left", "Right")]
    return either(lambda q: set_in(q)[0] > 0, either(lambda q: q[:, 0] > 0, *arms), round_trunk)


BACK_SEAM = [(0.188, 1.400), (0.150, 1.335), (0.112, 1.255), (0.092, 1.195)]  # from where the sleeve is set in down to the waist, places on the back in metres


def coat_seams(me):
    """How such a coat is cut: a seam down the middle of the back, a curved one on each side of it, one round each arm
    and one on each shoulder, all sewn down with a thread that has gone pale."""
    seam = float(row(SEAM))
    down = [*BACK_SEAM, (0.083, seam - 0.02)]
    arm = lambda q, n: (np.where(q[:, 2] > 1.29, -set_in(q)[0], 9.0), q[:, 2])
    waist = lambda q, n: (np.where((set_in(q)[0] < 0) & (q[:, 1] > 0), q[:, 2] - seam - arch(q), 9.0), round_trunk(q)[0])
    return [Seam(traced([(0, 1.66), (0, seam)], both=False)), Seam(traced(curve(np.linspace(0, 1, len(down)), np.array(down))(np.linspace(0, 1, 12)))), Seam(arm, wide=0), Seam(waist, (0.0055,), 0)]


def set_in(q):
    """How far places lie outside the seam where a sleeve is set in, as drawn from in front, and whether they are near it."""
    far = (np.abs(q[:, 0]) - 0.207 - 0.243 * (q[:, 2] - 1.305)) / 1.03
    return far, np.clip((q[:, 2] - 1.29) / 0.02, 0, 1)


def joined_waist(me, v, trunk, seam):
    """The upper part of the coat closes over the top of the skirt without a step."""
    from mathutils import Vector

    mid = np.array([0, -0.03, 0])
    low = seam + arch(v)
    near = np.flatnonzero(trunk & (v[:, 2] < low + 0.075) & (v[:, 2] > low - 0.06))
    out = v.copy()
    for i in near:
        d = unit((v[i] - mid) * [1, 1, 0])
        r = [me.under.tree.ray_cast(Vector((0, mid[1], min(v[i, 2], low[i] + 0.004) - h)), Vector(d))[3] for h in (0.004, 0.024)]
        if None in r:
            continue
        want = r[0] + 0.0016 + max(v[i, 2] - low[i] - 0.004, 0) * np.clip((r[0] - r[1]) / 0.020, -0.4, 0.4)
        k = np.clip((low[i] + 0.070 - v[i, 2]) / 0.066, 0, 1)
        k = k * k * (3 - 2 * k)
        out[i] = v[i] + d * (want - np.linalg.norm((v[i] - mid)[:2])) * k
    return out


def fallen(me, v, f, body, arm, along, seam):
    """The upper part of the coat as heavy wool: sleeves longer and wider than the arm bunch at the elbow and over the
    cuff, and the back hangs a little full over the seam. Where it lies on his shirt it stays as drawn.
    Returns finer cloth and, for each point, the body point it follows."""
    j, rest = me.j, v.copy()
    w = np.clip(arm * 1.4 - 0.2, 0, 1)[:, None]
    for side, s in (("Left", 1), ("Right", -1)):
        a, b, c = j[side + "UpperArm"], j[side + "LowerArm"], j[side + "Hand"]
        m = v[:, 0] * s > 0
        t = np.clip(along, 0, 2)[:, None]
        line = np.where(t < 1, a + (b - a) * t, b + (c - b) * (t - 1))
        longer = (b - a) * np.minimum(t, 1) * 0.10 + (c - b) * np.clip(t - 1, 0, 1) * 0.09
        rest[m] = (rest + w * (longer + (v - line) * 0.07))[m]
    back = (np.clip(v[:, 1] / 0.06, 0, 1) * (1 - w[:, 0]))[:, None]
    rest = rest + back * (v - [0, 0, seam]) * [0.05, 0, 0.025]
    ahead = np.clip((0.03 - v[:, 1]) / 0.05, 0, 1) * np.clip((0.30 - arm) / 0.2, 0, 1)
    held = np.max(
        [
            ahead,
            np.clip((v[:, 2] - me.j["Neck"][2] + 0.05) / 0.03, 0, 1) * (arm < 0.3),
            np.clip((seam + 0.016 + arch(v) - v[:, 2]) / 0.012, 0, 1) * (arm < 0.3),
            np.clip((along - 1.46) / 0.06, 0, 1) * (arm > 0.3),
        ],
        0,
    )
    skin = me.p.f[(me.p.f < human.SKIN_POINTS).all(1)]
    v = drape(v, f, (np.concatenate([me.p.v, me.linen[0]]), np.concatenate([skin, me.linen[1] + len(me.p.v)])), held, rest, frames=45, mass=0.5, bend=2.2, gap=0.005, apart=0.0045)
    # under the arms so much wool meets that it would cut into itself
    pit = np.linalg.norm((v * [0, 1, 1] + np.abs(v * [1, 0, 0]) - [0.215, 0.005, 1.325]) / [0.07, 0.10, 0.10], axis=1)
    v = ironed(v, f, np.clip(1.9 - pit, 0, 1) ** 2, 60)
    v = parted(v, f, (arm > 0.7) & (along > 0.12), (arm < 0.3) & (np.abs(v[:, 0]) > 0.12))  # the sleeves hang beside the back, not in it
    v = ironed(v, f, np.clip(arm * 1.6 - 0.4, 0, 1) * np.clip((1.56 - along) / 0.06, 0.2, 1) * 0.9, 11)  # wool this heavy has round folds, no sharp ones
    new, f = finer(v, f, 1)
    near = cKDTree(v).query(new)[1]
    far, there = set_in(new)  # the wool dips along the seam of the sleeve
    new = new - normals(new, f) * ((0.0032 * np.exp(-((far / 0.0045) ** 2)) - 0.0022 * np.exp(-(((far - 0.011) / 0.007) ** 2))) * there)[:, None]
    return new, f, body[near]


def sleeve_chart(j, side, s):
    chart = human.round_limb([j[side + q] for q in ("Hand", "LowerArm", "UpperArm")], 0.075, j[side + "LowerArm"][2], -s)
    return chart, lambda q, n: (q[:, 0] * s > 0.19) * np.clip((np.abs(q[:, 0]) - 0.19) / 0.03, 0, 1)


# the skirt of the coat, row by row: its edges in front, how wide and how deep it is
EDGES = [680, 720, 800, 900, 1000, 1100, 1204]
EDGE_R, EDGE_L, EDGE_Y = (492, 487, 475, 462, 449, 438, 427), (745, 752, 765, 776, 786, 794, 802), (606, 604, 597, 590, 583, 575, 568)
WIDE, REAR = (0.214, 0.219, 0.245, 0.272, 0.294, 0.311, 0.329), (312, 311, 306, 284, 262, 249, 236)


def skirt(fig, me):
    seam, cols = float(row(SEAM)), 241
    t = np.r_[0, 0.006, 0.013, 0.021, np.linspace(0.034, 1, 55)]  # close rows where it is sewn on
    rows = len(t)
    z = row(SEAM - 2) + (row(1200) - row(SEAM - 2)) * t
    k = -row(EDGES)
    right, left, ahead, wide, rear = (curve(k, q)(-z) for q in (col(EDGE_R), col(EDGE_L), back_col(EDGE_Y), WIDE, back_col(REAR)))
    mid = -0.03
    g = np.zeros((rows, cols, 3))
    for i in range(rows):
        lo, hi = np.degrees(np.arcsin(-right[i] / wide[i])), np.degrees(np.arcsin(left[i] / wide[i]))
        front = (mid - ahead[i]) / math.cos(math.radians((lo + hi) / 2))
        a = np.radians(np.linspace(-lo, hi - 360, cols))
        x, y = np.sin(a) * wide[i], -np.cos(a) * np.where(np.cos(a) > 0, front, rear[i] - mid)
        deg = np.degrees(a) % 360
        edge_ = np.clip(np.minimum(deg - hi, 360 - lo - deg) / 25, 0, 1)
        wave = (0.016 * np.cos(np.radians(deg * 9)) + 0.007 * np.cos(np.radians(deg * 14 + 40))) * t[i] ** 0.7 * edge_
        r = np.hypot(x, y)
        g[i] = np.c_[x * (1 + wave / r), mid + y * (1 + wave / r), z[i] + (1 - t[i]) ** 2 * arch(np.c_[x, y + mid]) + 0.004 * np.cos(np.radians(deg * 9)) * t[i] * edge_]
    # at the seam it starts just inside the upper part, whatever the drawn width
    from mathutils import Vector

    flat = unit((g[0] - [0, mid, 0]) * [1, 1, 0])
    hit = np.array([[me.over.tree.ray_cast(Vector((0, mid, seam + h + up)), Vector(q))[3] or 0.2 for q, up in zip(flat, arch(g[0]))] for h in (-0.012, 0.004, 0.028)])
    ring = gaussian_filter(hit[:2].max(0), 5, mode="nearest") + 0.002
    far = np.linalg.norm((g - [0, mid, 0])[..., :2], axis=2)
    k = np.clip(t / 0.30, 0, 1)[:, None]
    k = k * k * (3 - 2 * k)
    new = (ring + (far - far[0]) * 0.5) * (1 - k) + far * k
    g[..., :2] = (g[..., :2] - [0, mid]) * (new / far)[..., None] + [0, mid]
    # in front it hangs clear of the trousers, also where they bulge
    legs_ = Surface(me.worn, me.worn_f)
    near = legs_(g[..., 0].ravel(), g[..., 2].ravel())[0][:, 1].reshape(rows, cols)
    want = np.where((g[..., 1] < mid) & np.isfinite(near), np.minimum(near - 0.020 - g[..., 1], 0), 0)
    g[..., 1] += gaussian_filter(want, (4, 3), mode="nearest") * np.clip(t * 6, 0, 1)[:, None]
    c = (0, mid, 1.0)
    v, f = sheet_faces(g, c)
    round_ = lambda q: ((np.arctan2(q[:, 0], -(q[:, 1] - mid)) % (2 * np.pi)) * 0.26, q[:, 2] - seam)
    # heavy wool, sewn on at the seam and open in front, with more cloth below than above
    held = np.maximum(np.clip(1 - (t - 0.02) / 0.05, 0, 1)[:, None], np.clip(1.15 - np.minimum(np.arange(cols), np.arange(cols)[::-1]) / 42, 0, 1)[None])  # the gold keeps the front edges stiff
    held = np.maximum(held, 0.22)  # it keeps the outline of the drawing
    cut = c + (v - c) * np.repeat(1 + 0.015 * t, cols)[:, None] * [1, 1, 0] + (v - c) * [0, 0, 1.02]
    skin = me.p.f[(me.p.f < human.SKIN_POINTS).all(1)]
    v = drape(
        v,
        f,
        (np.concatenate([me.p.v, me.worn]), np.concatenate([skin, me.worn_f + len(me.p.v)])),
        np.broadcast_to(held, (rows, cols)).ravel(),
        cut,
        frames=30,
        mass=0.6,
        bend=16.0,
        gap=0.008,
        pull=0.5,
    )
    down = [wedge(math.radians(a) * 260, -y0, math.radians(a) * 260 + (6 if a < 180 else -6), -y1, w) for a, y0, y1, w in SKIRT_FOLDS]
    pleats = [wedge(math.radians(a) * 260 + (-14 if a < 180 else 14), -y1, math.radians(a) * 260, -1, w) for a, y1, w in PLEATS_BACK]
    v, light = folded(v, f, (round_, Relief(down, steep=0.25, reach=0.07, most=0.008, clear=1.0), None), (round_, Relief(pleats, steep=0.75, reach=0.03, most=0.020, clear=1.0), None))
    g = v.reshape(rows, cols, 3)
    me.skirt, me.under, me.hang = g[::4, ::5], Surface(v, f), (v, f)
    me.rims = [rim(q, WIDE_GOLD, 25, c) for q in (g, g[:, ::-1])]
    tuck = 0.0045 * np.clip(1 - (g[:1, :, 2] - g[..., 2] - 0.002) / 0.012, 0, 1) ** 2  # it turns in to the seam
    g = g - unit(((g - c) * [1, 1, 0]).reshape(-1, 3)).reshape(g.shape) * tuck[..., None]
    sheet_of_cloth(fig, "coat_skirt", g, (12, 70), (8, 46), 0.010, COAT, LINING, c, light, firm=0.09, hem=True, bones="Coat", grain=Woven(round_, **WOOL, seams=skirt_seams(g)))


def skirt_seams(g):
    """The seams of the back go on to the hem, and the hem is sewn up."""
    seam, low = float(row(SEAM)), float(row(1204))
    hem = Along(g[-1])
    return [
        Seam(traced([(0, seam + 0.05), (0, low)], both=False)),
        Seam(traced([(0.083, seam + 0.04), (0.092, seam - 0.12), (0.122, seam - 0.34), (0.150, low)])),
        Seam(lambda q, n: (q[:, 2] - seam - arch(q), np.arctan2(q[:, 0], -q[:, 1] - 0.03) * 0.21), (), 0.0014),
        Seam(hem.field, (0.016, 0.0205), 0),
    ]


def _faced_leaf(g):
    v, f = g.reshape(-1, 3), grid_faces(*g.shape[:2])
    f = f if normals(v, f)[:, 1].mean() < 0 else f[:, ::-1]
    thin = np.interp(np.arange(g.shape[1]), [0, 7, g.shape[1] - 8, g.shape[1] - 1], [0.2, 1, 1, 0.2])  # it starts as a point under the collar
    return thicken(v, f, *g.shape[:2], np.broadcast_to(0.007 * thin, g.shape[:2]).ravel())[:2]


def leaf_edge(g, out):
    """The free edge of a collar or a lapel, for braided(). out: roughly the way it faces."""
    n = normals(g.reshape(-1, 3), grid_faces(*g.shape[:2])).reshape(g.shape)
    n = gaussian_filter(n * np.sign((n * out).sum()), (0, 1.5, 0), mode="nearest")
    lines, faces = (q[::-1].transpose(1, 0, 2) for q in (g, n))
    far, over = inwards(lines, faces, WIDE_GOLD)
    return g[-1], far, unit(n[-1]), over


def facings(fig, me):
    """Lapels, collar, the gold along the edges and the buttons."""
    on = me.over
    fold_r = [(498, 398), (501, 430), (506, 485), (516, 520), (524, 548)]
    edge_r = [(494, 414), (450, 447), (472, 476), (501, 508), (524, 548)]
    fold_l = [(696, 398), (693, 430), (694, 485), (697, 520), (703, 552)]
    edge_l = [(699, 414), (736, 447), (716, 476), (700, 510), (703, 552)]
    for fold, edge_, low, below in (
        (fold_r, edge_r, [(524, 548), (518, 582), (508, 620), (499, 655), (492, SEAM - 1)], me.rims[0]),
        (fold_l, edge_l, [(703, 552), (713, 600), (735, 650), (746, SEAM - 1)], me.rims[1]),
    ):
        s = 1 if fold is fold_r else -1
        a, _ = on.spots(fold, 0.004, 33)
        b, n = on.spots(edge_, 0.015, 33)
        b, n = (gaussian_filter(q, (0.8, 0), mode="nearest") for q in (b, n))
        b[-1] = a[-1]
        b = b - n * np.interp(np.arange(33), [0, 7], [0.010, 0])[:, None]
        g, (v, f) = leaf(a, b, 0.014, 0.007, rows=7)
        # below it runs out in a point that slips under the gold
        v, f = _faced_leaf(g[:, :-1] + np.interp(np.arange(32), [19, 27, 31], [0, 0.017, 0.022])[:, None] * [0, 1, 0])
        # one braid from the notch down the lapel, along the front, over the waist and round the corner of the skirt
        line = np.array([p for p in low], float)
        c, m = on.spots(line, 0.002, 21)
        d, o = on.spots(line - [s * WIDE_GOLD * FRONT[2], 0], 0.0035, 21)
        front = c, d, m, o
        notch, face = on.spots([(491, 392), (497, 408)] if s > 0 else [(702, 392), (697, 408)], 0.017, 5)
        # the lapel is the inside of the same edge turned over, so there the gold goes on beyond it instead of lying on it
        beyond = gaussian_filter(unit(g[-1] - g[-3]), (1.5, 0), mode="nearest")[1:-3]
        near, up = g[-1, 1:-3] - beyond * 0.004, unit(n[1:-3])
        far = near + beyond * WIDE_GOLD
        under = on(far[:, 0], far[:, 2])[0][:, 1]
        far[:, 1] = np.minimum(far[:, 1], np.where(np.isfinite(under), under - 0.009, 9))
        path = np.array([np.r_[notch, near], np.r_[notch + (far[:1] - near[:1]), far], np.r_[face, up], np.r_[face, up]])
        path = joined_edges(path, front, 0.03)
        path = joined_edges(path, below, 0.05)
        middle = (path[0] + path[1]) / 2
        held = middle.copy()  # on the lapel it goes with the fold, like the lapel itself
        held[5 : 5 + len(a) - 4] = a[1:-3]
        held[:5] = a[1]
        fig.add("lapel", v, f, COAT, bones=Sewn(("coat",), a), sharp=60, rounds=1, grain=Woven(flat_front, **WOOL, seams=[Seam(Along(path[0]).field, (0.021,), 0)]))
        fig.add("trim_front", *braided(*path, 0.003, 0.009, unit(path[0] - path[1]) * 0.003), GOLD, bones=Sewn(("coat", "coat_skirt"), middle, held), sharp=60, rounds=1, sheet="gear", grain=BRAID)
    # the collar: from the notch over the shoulder to the middle of the back, and mirrored
    out = [at(*q) for q in ((494, 540, 376), (420, 508, 408), (440, 470, 376), (476, 432, 354), (528, 396, 340), (596, 374, 334))]
    fold = [at(*q) for q in ((497, 548, 372), (500, 520, 352), (500, 480, 326), (508, 436, 306), (540, 404, 297), (596, 388, 294))]
    out, fold = (curve(np.linspace(0, 1, 6), q)(np.linspace(0, 1, 25)) for q in (out, fold))
    s, n = on(out[:, 0], out[:, 2])
    out[:9, 1] = np.minimum(out[:9, 1], np.where(np.isfinite(s[:9, 1]), s[:9, 1] - 0.016, 0))
    out, fold = (np.concatenate([q, q[-2::-1] * [-1, 1, 1]]) for q in (out, fold))
    g, (v, f) = leaf(fold, out, 0.014, 0.008, rows=8)
    near_neck = Sewn(("coat",), fold)  # each part of it goes with the place where it is sewn on
    fig.add("coat_collar", v, f, COAT, bones=near_neck, sharp=60, rounds=1, grain=Woven(round_trunk, **WOOL, seams=[Seam(Along(out).field, (0.021,), 0)]))
    low = fold * [0.93, 1, 1] - np.outer(
        np.interp(np.arange(len(fold)), [0, 6, 9, 13, len(fold) - 14, len(fold) - 10, len(fold) - 7, len(fold) - 1], [0.004, 0.012, 0.050, 0.075, 0.075, 0.050, 0.012, 0.004]), [0, 0.15, 1]
    )  # inside, down to the neck
    many = len(fold) - 12
    v, f = np.concatenate([fold[6:-6], low[6:-6]]), grid_faces(2, many)
    f = facing(v, f, vec(0, -0.04, 1.60))
    fig.add("coat_stand", *thicken(v, f, 2, many, 0.003)[:2], LINING, bones=near_neck, sharp=40, grain=Woven(round_trunk, **WOOL))
    edge_ = leaf_edge(g, unit(g[-1:] - [0, 0, 1.6]) * [1, 1, 0.2])
    fig.add("trim_collar", *braided(*edge_, 0.003, 0.008, unit(edge_[0] - edge_[1]) * 0.003), GOLD, bones=near_neck, sharp=60, rounds=1, sheet="gear", grain=BRAID)
    for q in ((490, 540), (475, 625), (457, 722)):
        a, n = (on if q[1] < SEAM else me.under).spots([q, q], 0.010 if q[1] < 600 else 0.002)
        fig.add("button", *button(a[0], n[0], 0.0185, 0.012, 20, True), BUTTON, bones=Sewn(("coat", "coat_skirt"), a[0]), metal=0.55, rounds=1, sheet="gear", grain=Brass())


def hand_paint(me, side):
    """Weathered skin: redder knuckles, dark lines over the joints of the fingers, pale nails with a dark rim."""
    list_, palm = human.nails(me, side)
    grown = lambda q: (q - me.j[side + "Hand"]) * BIG + me.j[side + "Hand"]
    red = [
        (grown(me.j[side + a + b]), r)
        for a in ("Index", "Middle", "Ring", "Little", "Thumb")
        for b, r in (("Proximal", 0.013), ("Intermediate", 0.009), ("Distal", 0.007))
        if not (a == "Thumb" and b == "Proximal")
    ]

    def knuckles(q, n):
        k = np.zeros(len(q))
        for at, r in red:
            k = np.maximum(k, np.exp(-((np.linalg.norm(q - at, axis=1) / (r * 1.35)) ** 2)))
        return np.clip(k * 1.1, 0, 0.55) * np.clip(0.35 - n @ palm, 0, 1)

    def nail(q, n, grow=1.0):
        k = np.zeros(len(q))
        for c, out, way, wide in list_:
            e = q - c
            r = (np.abs(e @ way / (0.0082 * grow)) ** 3 + np.abs(e @ np.cross(way, out) / (wide * grow)) ** 3) ** (1 / 3)
            k = np.maximum(k, np.clip((1 - r) / 0.10, 0, 1) * (n @ out > 0.15) * (np.abs(e @ out) < 0.010))
        return k

    return Over(HIDE, (knuckles, WARM), (lambda q, n: 0.8 * nail(q, n, 1.16), CREASE), (nail, NAIL))


def cuff(fig, me, side):
    """A wide leather cuff, turned back over the sleeve, with gold along both edges."""
    j, s = me.j, 1 if side == "Left" else -1
    b, c = j[side + "LowerArm"], j[side + "Hand"]
    part = me.skin[me.share(side + "LowerArm") > 0.6]
    up, low = b + (c - b) * 0.37, b + (c - b) * 0.97
    v, f = rolled(part, up, low, [(0.60, 0.006), (0.97, 0.029), (1.0, 0.033), (0.98, 0.039), (0.5, 0.045), (0.02, 0.052), (0.0, 0.047), (0.08, 0.022), (0.22, -0.004)], around=40)
    fig.add("cuff", v, f, CUFF, bones=side + "LowerArm", sharp=60, rounds=1, sheet="gear", grain=CUFF_HIDE)
    ring = v.reshape(-1, 40, 3)
    way = unit(up - low)
    for k, share in ((3, 0.10), (5, -0.10)):
        line = ring[k] + (ring[4] - ring[k]) * abs(share)
        fig.add("trim_cuff", *ribbon(line, way, 0.021, 0.013), GOLD, bones=side + "LowerArm", sharp=60, rounds=1, sheet="gear", grain=BRAID)
    out = unit(vec(s * 0.6, -0.8, 0) - way * (vec(s * 0.6, -0.8, 0) @ way))
    k = np.argmax((ring[4] - ring[4].mean(0)) @ out)
    q = ring[4][k] * 0.85 + ring[5][k] * 0.15
    fig.add(
        "button", *button(q, unit(q - (up + low) / 2 - way * ((q - (up + low) / 2) @ way)), 0.0185, 0.012, 20, True), BUTTON, bones=side + "LowerArm", metal=0.55, rounds=1, sheet="gear", grain=Brass()
    )
    human.hand(fig, me, side, hand_paint(me, side), start=1.55, tris=900, sheet="skin", worn=1.45, grain=human.weathered(me, side))


TURNS = [  # the turns of the sash in the front picture: upper edge, lower edge, millimetres it lies over the others
    ([(476, 676), (520, 667), (560, 662), (620, 660), (680, 664), (720, 675), (752, 692)], [(476, 712), (540, 706), (600, 694), (650, 688), (752, 702)], 3),
    ([(476, 698), (540, 696), (600, 688), (752, 688)], [(476, 750), (520, 740), (580, 726), (640, 716), (752, 716)], 0),
    ([(476, 778), (540, 764), (600, 743), (650, 724), (700, 712), (752, 704)], [(476, 792), (540, 784), (600, 774), (650, 766), (700, 754), (752, 744)], 2),
    ([(476, 782), (540, 777), (600, 766), (650, 758), (700, 747), (752, 738)], [(476, 796), (560, 798), (640, 797), (700, 792), (752, 783)], 4),
    ([(476, 742), (520, 732), (560, 718), (620, 698), (670, 684), (710, 679), (752, 683)], [(476, 790), (520, 779), (570, 767), (620, 748), (670, 727), (710, 714), (752, 707)], 9),
]


def sash(fig, me):
    trunk = np.concatenate([me.shirt, me.worn[me.worn[:, 2] > row(840)], me.skin[(me.share("Arm", "Hand") < 0.1) & (me.share("UpperLeg", "LowerLeg") < 0.95)]])
    path = np.c_[np.zeros(9), np.full(9, -0.06), np.linspace(row(812), row(646), 9)]
    ring = wrap(trunk, path, 0.005, 96, level=True, half=0.02)[0].reshape(9, 96, 3)
    ring = gaussian_filter(np.roll(ring, 48, 1)[:, 22:75], (1, 1.5, 0), mode="nearest")  # the front half, from his right to his left
    c = np.linspace(476, 752, 47)
    for up, low, lift in TURNS:
        up, low = (gaussian_filter(np.interp(c, *np.array(q, float).T), 3, mode="nearest") for q in (up, low))
        s_ = np.linspace(0, 1, 13)[:, None]
        x, z = np.broadcast_to(col(c), (13, 47)), row(up + (low - up) * s_)
        y = np.array(
            [
                [np.interp(a, *q) for a, q in zip(x_, zip(*k))]
                for x_, k in ((x_, [[[np.interp(h, ring[:, i, 2], ring[:, i, m]) for i in range(ring.shape[1])] for h in z_] for m in (0, 1)]) for x_, z_ in zip(x, z))
            ]
        )
        g = np.stack([x, y, z], -1)
        wide = (low - up) / FRONT[2]
        high = lift / 1000 - 0.005 + (np.minimum(0.30 * wide, 0.013) + 0.004) * np.clip(4 * s_ * (1 - s_), 0, 1) ** 0.5 + 0.0016 * np.sin(s_ * 2 * np.pi * np.maximum(wide / 0.014, 1) + c * 0.012)
        g = g + unit((g - [0, -0.02, 0]) * [1, 1, 0]) * high[..., None]
        v, f = sheet_faces(g, (0, 0, 1.05))
        fig.add("sash", v, f, SASH, bones=worn_on(me, v), tris=150, density=1.1, rounds=1, sheet="gear", grain=Woven(round_trunk, **GAUZE))
    knot = at(738, 0, 738)
    knot[1] = min(Surface(v, f).spots([(706, 700)] * 2)[0][0, 1], np.interp(-knot[2], -me.skirt[:, -1, 2], me.skirt[:, -1, 1])) - 0.012
    knot[2] = row(752)
    slant = lambda q: (q[:, 0] - knot[0]) * 0.62 + (q[:, 2] - knot[2]) * 0.78 + 0.25 * (q[:, 1] - knot[1])
    v, f = surface(lambda q: ellipsoid(q, knot, (0.043, 0.034, 0.050)) - 0.0030 * np.sin(slant(q) * 210 + 0.6 + 30 * (q[:, 0] - knot[0])), knot - 0.07, knot + 0.07, 0.0022)
    fig.add("sash_knot", v, f, KNOT, tris=700, bones="Hips", sheet="gear", grain=Woven(lambda q: (slant(q), q[:, 0] - q[:, 2]), **GAUZE))
    # Two ends hang from the knot, one over the other. A corner of cloth held at one point falls in pleats that turn back
    # and forth, so its slanted edge runs in steps. Each place along that edge, as drawn: column, row, millimetres in front
    # of the last layer, and the column where it comes out of the knot.
    ends = {
        "SashB": [(767, 1135, 22, 742), (712, 1205, 13, 734), (747, 1233, 2, 738), (757, 1302, 2, 742), (777, 1240, 2, 746), (804, 1187, 8, 754), (791, 1062, 15, 750), (814, 1028, 6, 758)],
        "SashA": [(750, 1058, 36, 722), (728, 1060, 38, 716), (668, 1087, 28, 704), (714, 1119, 16, 710), (742, 1090, 14, 720)],
    }
    me.ends = {}
    for name, edge_ in ends.items():
        x1, z1, y1, x0 = np.array(edge_, float).T
        n = 8 * (len(edge_) - 1) + 1
        u, t = np.arange(len(edge_)), np.linspace(0, 1, 41)[:, None]
        last = len(edge_) - 1
        line = lambda q, n=n, u=u, last=last: gaussian_filter(np.interp(np.linspace(0, last, n), u, q), 1.2, mode="nearest")
        x1, z1, y1, x0 = (line(q) for q in (x1, z1, y1, x0))
        spread_ = t**0.8 * 0.92 + 0.08 * t  # it widens soon under the knot and then falls straight
        z = row(764) + (row(z1) - row(764)) * t
        lies = np.interp(z, row([1300, 1000, 850, 760]), [0.004, -0.018, -0.012, 0.002])
        g = np.stack([col(x0 + (x1 - x0) * spread_), knot[1] + 0.016 + lies - y1 / 1000 * (0.35 + 0.65 * t), z], -1)[:, ::-1]
        cv, cf = sheet_faces(g, (0, 0.2, g[..., 2].mean()))
        hold = np.repeat(np.clip(1 - (np.linspace(0, 1, 41) - 0.05) / 0.10, 0.30, 1), n)
        middle = g.mean(1, keepdims=True)
        wider = (middle + (g - middle) * [1.25, 1.25, 1]).reshape(-1, 3)
        lie = [(me.worn, me.worn_f), (me.hang[0], me.hang[1] + len(me.worn))]
        g = drape(cv, cf, tuple(np.concatenate(q) for q in zip(*lie)), hold, wider, frames=36, mass=0.25, bend=0.5, gap=0.005).reshape(g.shape)
        rim = np.minimum(1, 8 * np.minimum(np.minimum(t, 1 - t), np.minimum(np.linspace(0, 1, n), np.linspace(1, 0, n))))  # both sides meet along the edges
        size = (6, 2 * (len(edge_) - 1) + 1)
        sheet_of_cloth(fig, "sash_end", g, size, size, 0.005 * rim[..., None], TAIL, TAIL, (0, 0.2, g[..., 2].mean()), bones=name, sheet="gear", grain=Woven(flat_front, **GAUZE))
        v, f = frayed(g[-1], g[-1] - g[-3], normals(g.reshape(-1, 3), grid_faces(*g.shape[:2])).reshape(g.shape)[-1], np.random.default_rng(len(name) + n))
        fig.add("fringe", v, f, TAIL, bones=name, sheet="gear", density=0.6)
        me.ends[name] = g.mean(1)[[0, 13, 27, 40]]


# a boot from the side, in metres: forward from the back of the heel, and up. Read off the first picture.
BOOT_SHAFT = [
    (0.45, -0.004, 0.166, 0.076),
    (0.27, -0.003, 0.161, 0.074),
    (0.241, 0.002, 0.160, 0.072),
    (0.214, 0.005, 0.157, 0.069),
    (0.187, 0.010, 0.164, 0.064),
    (0.168, 0.004, 0.166, 0.066),
    (0.150, 0.006, 0.166, 0.063),
    (0.130, 0.014, 0.170, 0.056),
    (0.06, 0.010, 0.170, 0.050),
]
BOOT_TOP = [(0.426, 0.002, 0.180, 0.080), (0.418, -0.006, 0.183, 0.085), (0.395, -0.010, 0.183, 0.0875), (0.363, -0.021, 0.185, 0.094), (0.334, -0.030, 0.189, 0.102), (0.314, -0.034, 0.193, 0.108)]
BOOT_INSTEP = [
    (-0.02, 0.118),
    (0.06, 0.140),
    (0.13, 0.156),
    (0.165, 0.148),
    (0.182, 0.132),
    (0.208, 0.108),
    (0.232, 0.092),
    (0.260, 0.080),
    (0.290, 0.076),
    (0.312, 0.070),
    (0.330, 0.056),
    (0.340, 0.040),
]
BOOT_PLAN = [(0.045, 0.045), (0.130, 0.046), (0.238, 0.057), (0.284, 0.053)]
BOOT_SOLE = [(-0.01, 0.0, 0.042), (0.090, 0.020, 0.041), (0.115, 0.018, 0.038), (0.150, 0.009, 0.031), (0.195, 0.0, 0.025), (0.290, 0.0, 0.022), (0.345, 0.006, 0.026)]
BOOT_CREASES = [
    (0.118, 0.158, 0.0078, 0.0058, 0.0, 1.0),
    (0.136, 0.187, 0.0066, 0.0066, 0.42, 1.0),
    (0.186, 0.140, 0.0055, 0.0062, 0.0, 0.50),
    (0.262, 0.206, 0.0050, 0.0085, 0.35, 1.0),
    (0.206, 0.262, 0.0045, 0.0090, 0.0, 0.55),
    (0.228, None, 0.0040, 0.0050, 0, 0),
    (0.252, None, 0.0034, 0.0045, 0, 0),
]


def seam_on_boot(on, q):
    """The seams round the back of the heel and up behind it."""
    f, off, up = on(q)
    z = np.interp(f, [0.0, 0.017, 0.045, 0.066, 0.081, 0.09], [0.128, 0.125, 0.104, 0.076, 0.040, 0.0])
    round_ = np.exp(-(((q[:, 2] - z) / 0.0030) ** 2)) * (f < 0.088)
    return np.maximum(round_, np.exp(-((off / 0.0016) ** 2)) * (f < 0.05) * (q[:, 2] > up)) * (q[:, 2] > up)


def legs(fig, me):
    p, j = me.p, me.j
    me.boots = []
    for side, s in (("Left", 1), ("Right", -1)):
        knee, ankle = j[side + "LowerLeg"], j[side + "Foot"]
        low = ankle + (knee - ankle) * 0.70
        v, f, on = drawn_boot((ankle[0] - 0.004 * s, 0.101), (0.19 * s, -1), BOOT_SHAFT, BOOT_INSTEP, BOOT_PLAN, BOOT_SOLE, 0.093, low[2] - 0.012, BOOT_CREASES)
        sole = lambda q, n, on=on: edge(0.0005 - q[:, 2] + on(q)[2], 0.001)
        welt = lambda q, n, on=on: 0.9 * np.exp(-(((q[:, 2] - on(q)[2] - 0.0022) / 0.0022) ** 2))
        counter = lambda q, n, on=on: 0.8 * seam_on_boot(on, q)
        v, light = folded(
            v,
            f,
            (
                human.round_limb([ankle, ankle], 0.07, ankle[2], s),
                Relief([wedge(*w) for w in BOOT_FOLDS], steep=0.30, reach=0.045, most=0.004, clear=0.5),
                lambda q, n: np.clip((q[:, 2] - 0.07) / 0.03, 0, 1),
            ),
        )
        fig.add(f"boot.{side[0]}", v, f, Over(LEATHER, (counter, Flat("#22140d")), (sole, SOLE), (welt, Flat("#1d110b"))), tris=700, bones="body", light=light, sheet="gear", grain=BOOT_HIDE)
        top_ = boot_top((ankle[0] - 0.004 * s, 0.101), (0.19 * s, -1), BOOT_TOP)
        fig.add(f"turndown.{side[0]}", *top_, LEATHER, bones="body", sharp=60, rounds=1, sheet="gear", grain=BOOT_HIDE)
        me.boots.append(top_)
    v, z = p.v, p.v[:, 2]
    keep = (part_of(p, "UpperLeg", "LowerLeg", "Hips", "Spine", "Foot") > 0.5) & (z < row(752)) & (z > row(1408)) & (np.arange(len(v)) < human.SKIN_POINTS)
    loose = np.interp(-z, -row([760, 860, 1000, 1120, 1200, 1250, 1300, 1340, 1370, 1410]), [0.024, 0.024, 0.026, 0.032, 0.044, 0.060, 0.060, 0.040, 0.016, 0.004])
    n = normals(p.v, p.f)
    loose += 0.012 * np.clip(-n[:, 1], 0, 1) * np.clip((z - row(1060)) / 0.28, 0, 1)  # under the belly
    loose *= 1 - 0.55 * np.clip(-n[:, 0] * np.sign(v[:, 0]), 0, 1) * np.clip((z - row(1130)) / 0.10, 0, 1)  # between the legs
    rough, f, used = skin_cloth(p, keep, loose, 8)
    far = np.linalg.norm((rough - vec(0, -0.12, float(row(935)))) / [0.085, 0.09, 0.075], axis=1)
    rough = ironed(rough, f, np.clip(1.6 - far, 0, 1) * np.clip((rough[:, 2] - row(985)) / 0.03, 0, 1), 40)
    v, f = finer(rough, f, 1)
    # cut longer and wider than his legs, belted under the sash and tucked into the boots, so that it bulges over them
    top, low, mid = row(782), row(1384), row(806)
    held = np.clip(np.maximum((v[:, 2] - top) / 0.012, (low - v[:, 2]) / 0.010), 0, 1)
    rest = v.copy()
    for side, s in (("Left", 1), ("Right", -1)):
        path = human.leg_path(me, side, down=0.60, rows=60)[0]
        path, m = path[np.argsort(path[:, 2])], v[:, 0] * s >= 0
        axis = np.stack([np.interp(v[m, 2], path[:, 2], path[:, k]) for k in (0, 1)], -1)
        rest[m, :2] += (v[m, :2] - axis) * 0.06 * np.clip(np.abs(v[m, :1]) / 0.05, 0, 1)
    below = v[:, 2] < mid
    rest[below, 2] = mid + (v[below, 2] - mid) * 1.09
    flat = p.f[(p.f < human.SKIN_POINTS).all(1)]
    fell = drape(v, f, (p.v, flat), held, rest, frames=45, mass=0.35, bend=1.4, gap=0.004)
    for side, (q, _) in zip(("Left", "Right"), me.boots):  # tucked in: it rests on the tops of the boots and never hangs down outside them
        rim = q.reshape(-1, 40, 3)[2]
        c, s = rim.mean(0), 1 if side == "Left" else -1
        off = (fell - c) * [1, 1 / 1.12, 0]
        far, wide, up = np.linalg.norm(off, axis=1), np.linalg.norm((rim - c)[:, :2] / [1, 1.12], axis=1).mean(), fell[:, 2] - c[2]
        most = wide - 0.008 + 0.050 * np.clip(up / 0.030, 0, 1) ** 0.5
        k = np.where((fell[:, 0] * s > 0) & (up < 0.030), np.minimum(1, most / np.maximum(far, 1e-6)), 1)
        fell[:, :2] = c[:2] + (fell[:, :2] - c[:2]) * k[:, None]
    # between his legs it hangs straight down from the crotch, as drawn, instead of following his thighs
    fell, levels = smooth(fell, f, 1), np.linspace(row(1240), row(895), 32)
    for s in (1, -1):
        m = np.flatnonzero((fell[:, 0] * s > 0.002) & (fell[:, 2] > levels[0] - 0.02) & (fell[:, 2] < levels[-1] + 0.02))
        x, z = fell[m, 0] * s, fell[m, 2]
        near = np.array([np.quantile(x[np.abs(z - h) < 0.012], 0.02) for h in levels])
        near = np.interp(z, levels, gaussian_filter(near, 1.5, mode="nearest"))
        want = np.interp(z, row([1240, 1100, 1079, 1016, 985, 895]), [0.040, 0.022, 0.018, 0.006, 0.002, 0.001])
        k = np.clip(1 - (x - near) / 0.085, 0, 1) * np.clip((z - levels[0] + 0.02) / 0.06, 0, 1) * np.clip((levels[-1] + 0.02 - z) / 0.03, 0, 1)
        fell[m, 0] += s * (want - near) * k * k * (3 - 2 * k)
    fell = smooth(fell, f, 1)
    v, f = finer(fell, f, 1)
    from_ = cKDTree(rough).query(v)[1]
    layers = []
    for side, s in (("Left", 1), ("Right", -1)):
        path = human.leg_path(me, side, down=0.60, rows=60)[0]
        chart = human.round_limb(path, 0.090, float(row(1290)), s)
        layers.append((chart, Relief([wedge(*w) for w in TROUSER_FOLDS], steep=0.36, most=0.013, clear=1.0), lambda q, n, s=s: np.clip(q[:, 0] * s / 0.02, 0, 1)))
    layers.append(
        (
            lambda q: (q[:, 0], q[:, 2] - row(800)),
            Relief(drawn(PLEATS, 800), steep=0.38, reach=0.04, most=0.010, clear=1.0),
            lambda q, n: np.clip(-n[:, 1] * 3 - 0.5, 0, 1) * np.clip((q[:, 2] - row(930)) / 0.03, 0, 1),
        )
    )
    v, light = folded(v, f, *layers)
    me.worn, me.worn_f = v, f
    duck = either(lambda q: q[:, 0] > 0, *[limb(human.leg_path(me, side, down=0.60, rows=7)[0], 0.090) for side in ("Left", "Right")])
    fly = lambda q, n: 0.75 * np.exp(-(((q[:, 0] - 0.004) / 0.0015) ** 2)) * (n[:, 1] < 0) * np.clip((q[:, 2] - row(985)) / 0.02, 0, 1)
    fig.add(
        "trousers",
        v,
        f,
        Over(BUFF, (fly, Flat("#5f4125"))),
        bones=Follow(v, used[from_], normals(v, f)),
        tris=1500,
        light=light,
        occlude=0.42,
        grain=Woven(duck, **DUCK, seams=[Seam(lambda q, n: (np.where(np.abs(q[:, 0]) > 0.10, np.abs(duck(q)[0]) - 0.090 * np.pi / 2, 9.0), q[:, 2]))]),
    )


def start(pictures):
    me = human.Human(MARKS, BODY, big=BIG, build=BUILD, **POSE, traced=TRACED)
    me.lids = Lids(me, EYES, 874)
    # the folds of the old throat are ironed out to the two broad cords that the picture shows
    z, skin = me.p.v[:, 2] - me.j["Neck"][2], me.p.f[(me.p.f < human.SKIN_POINTS).all(1)]
    calm = np.clip((z + 0.10) / 0.05, 0, 1) * np.clip((0.075 - z) / 0.03, 0, 1) * np.clip((me.p.v[:, 1] - me.eyes[1] - 0.012) / 0.02, 0, 1)
    me.p.v = ironed(me.p.v, skin, calm * (np.arange(len(me.p.v)) < human.SKIN_POINTS) * 0.8, 14)
    me.skin = me.p.v[: human.SKIN_POINTS]
    me.like = like(me, pictures)
    me.tails = {}
    me.drawn = Hairs(f"{pictures}/head_front.png"), Hairs(f"{pictures}/head_side.png")
    me.sculpted = clay(me)
    skull, cap, *rest = human.scalp(me, HAIRLINE, NAPE, lift=(0.016, 0.020, 0.012), rise=0.5, deep=0.080)
    rows, columns = np.array(TEMPLE_EDGE, float).T

    def behind(q):  # the hair also ends where the picture of the side shows it
        x, y = me.beside.project(np.c_[-np.abs(q[:, 0]), q[:, 1:]]).T
        return np.maximum(cap(q), (x - np.interp(y, rows, columns)) / (me.face.pose[3] * 1000) * 0.7)

    me.hair = skull, behind, *rest
    # the lower edge of the bandana: hair above it is hidden under the hat
    me.brim = lambda v: me.bare(np.c_[v[:, 0] * 0, v[:, 1] * 0, 1.735 + 0.27 * (-0.06 - me.grown(v)[:, 1])])[:, 2] + 0.02
    return me


def new_figure(folder=None):
    fig = Figure(None, fine=6, pages={"": 2, "hair": 2, "skin": 2})
    fig.lit, fig.dirt, fig.broad, fig.cut = "real", 0.25, ("", "skin"), ("hair",)
    return fig


def rigged(me):
    cloth = human.curtain("Coat", me.skirt, "Hips", [36, 64, 94, 124, 152, 180, 208, 236, 266, 296, 324], 3, blend=0.10, held=0.065, gap=True, quick=50, room=0.03)
    tails = [(name, "Head", q[[0, 2, 3]] if len(q) == 4 else q, *((0.7, 90) if name.startswith("Hair") else (0.8, 60))) for name, q in me.tails.items()]
    tails += [(name, "Hips", q, 0.9, 45) for name, q in me.ends.items()]
    return human.skeleton(me, [cloth], tails=tails, stance=dict(belly=0.08))


def build(folder):
    me = start(folder)
    fig = new_figure()
    head(fig, me)
    hairs(fig, me)
    bandana(fig, me)
    rings(fig, me)
    hat(fig, me)
    shirt(fig, me)
    legs(fig, me)
    coat(fig, me)
    sash(fig, me)
    fig.rig = rigged(me)
    fig.notes = dict(
        face_miss=round(me.face.error, 2),
        face_view=me.face.view(me.grown),
        picture=dict(centre=FRONT[0] - 5, ground=FRONT[1], scale=FRONT[2], side=(SIDE_0, -90), places=PLACES, heads=human.head_pages(me)),
    )  # the drawn body stands a little to his right of his face
    return fig

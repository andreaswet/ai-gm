"""Dwarf: red beard with two plaits, quilted blue tunic with gold bands, broad belt, bracers.

There is one drawing, cut off under the belt and seen a little from below. The face is fitted to it,
hair and beard take their outline from it. Legs, boots and back are guesses.
"""

import numpy as np
from c3d import human
from c3d.clumps import Mass, lay, on_surface
from c3d.dress import buckle, part_of, sheet_faces, skin_cloth, wrap
from c3d.figure import Figure, fuse
from c3d.human import unit
from c3d.paint import LIGHT, ByClump, Flat, Folds, Over, edge, inside, signed, stroke
from c3d.pictures import Pictures
from c3d.portrait import POINTS, turn
from c3d.rig import Follow
from c3d.shapes import curve, largest_piece, smin, smooth, surface, thicken, tube, vec
from scipy import ndimage as nd

HEIGHT = 1.38
HELD = "axe"
STYLE = "dragonbane"  # its setting, see config/styles
SKIN, SHADE, BROW, INK = "#f3a36d", "#dd8455", "#7a2f17", "#1b1210"
HAIR, HAIR2, HAIR3 = "#da5a20", "#b2451c", "#83301a"
NAVY, STITCH, GOLD, LINEN = "#464a66", "#2b2f45", "#e6951c", "#e9c4a5"
GREEN, BELT, PANEL, BRACER, TAN, EARTH, BOOT, STEEL = "#466044", "#63332b", "#9b4b39", "#7d3f2e", "#d07c46", "#4c393c", "#573024", "#b9aeaa"
PAINTS = {
    "hair": [HAIR, "#d6551e", "#c74d1d"],
    "hair2": [HAIR2, "#a53d1a", "#8f351b"],
    "hair3": [HAIR3, "#5d2419", "#55231b", "#7e3016"],
    "face": [SKIN, "#e58a67", "#d06f48", "#cf6a5a"],
    "navy": [NAVY, "#272b3f", "#1c1e28", "#353a4f"],
    "gold": [GOLD, "#c27718"],
    "green": [GREEN, "#273229"],
    "ring": [STEEL, "#725e5d"],
}
BODY = {"caucasian-male-young": 0.6, "caucasian-male-old": 0.4, "male-young-maxmuscle-averageweight": 0.55, "male-young-averagemuscle-maxweight": 0.45}
BUILD = {
    "Hips": (1.28, 1.20, 0.95),
    "Spine": (1.32, 1.25, 0.90),
    "Chest": (1.30, 1.22, 0.92),
    "UpperChest": (1.25, 1.20, 0.95),
    "Neck": (1.35, 1.30, 0.60),
    "Shoulder": (1.2, 1.1, 1.1),
    "UpperArm": (0.85, 1.40),
    "LowerArm": (0.82, 1.45),
    "Hand": 1.10,
    "UpperLeg": (0.60, 1.30),
    "LowerLeg": (0.60, 1.35),
    "Foot": 1.25,
}
MARKS = {
    "eye.outer.R": (693, 189),
    "eye.inner.R": (762, 192),
    "eye.upper.R": (729, 177),
    "eye.lower.R": (731, 198),
    "eye.outer.L": (888, 191),
    "eye.inner.L": (838, 189),
    "eye.upper.L": (867, 179),
    "eye.lower.L": (861, 200),
    "tip": (823, 222),
    "nose.base": (827, 254),
    "wing.R": (757, 231),
    "wing.L": (877, 235),
    "mouth": (826, 272),
    "lip": (826, 281),
    "ear.top.R": (603, 203),
    "ear.low.R": (611, 299),
    "ear.top.L": (923, 211),
    "ear.low.L": (940, 271),
}
STROKES = [
    ([(671, 169), (704, 157), (725, 160), (750, 171), (717, 171), (701, 178), (685, 185), (673, 178)], "#d0744b"),
    ([(853, 177), (869, 167), (887, 159), (900, 168), (898, 193), (889, 193), (880, 182), (864, 177)], "#d0744b"),
    ([(653, 211), (677, 221), (699, 238), (697, 261), (684, 274), (684, 254), (675, 246), (663, 238)], "#cf7048"),
    ([(909, 219), (897, 239), (899, 251), (911, 259), (913, 225)], "#cf7048"),
    (
        [
            (790, 177),
            (780, 190),
            (769, 205),
            (757, 228),
            (757, 241),
            (784, 238),
            (800, 238),
            (806, 249),
            (826, 256),
            (851, 251),
            (861, 241),
            (875, 243),
            (876, 230),
            (867, 215),
            (857, 204),
            (850, 192),
            (842, 183),
            (826, 183),
            (808, 186),
        ],
        "#e98d70",
    ),
    ([(756, 229), (773, 230), (803, 225), (856, 227), (873, 231), (878, 243), (861, 241), (851, 252), (829, 257), (808, 253), (797, 242), (784, 238), (771, 242), (757, 242)], "#cf6a5a"),
    ([(810, 201), (816, 203), (825, 215), (817, 225), (807, 219)], "#f9cfae"),
    ([(768, 243), (784, 237), (800, 243), (806, 250), (797, 252), (784, 249)], "#5a2418"),
    ([(851, 253), (856, 243), (863, 239), (870, 244), (858, 252)], "#5a2418"),
    ([(817, 139), (827, 153), (824, 167), (815, 166), (820, 158)], "#d98457"),
    ([(796, 145), (797, 158), (787, 171), (790, 161)], "#d98457"),
    ([(583, 245), (589, 227), (597, 223), (613, 229), (627, 245), (615, 258), (620, 277), (604, 267), (600, 257), (607, 249), (608, 241), (595, 234)], "#b9603f"),
    (
        [
            (671, 168),
            (679, 153),
            (691, 138),
            (711, 126),
            (731, 132),
            (757, 143),
            (781, 151),
            (795, 150),
            (791, 161),
            (785, 173),
            (776, 178),
            (768, 179),
            (747, 173),
            (720, 162),
            (704, 159),
            (685, 163),
        ],
        BROW,
    ),
    ([(827, 153), (843, 147), (859, 140), (877, 131), (891, 137), (904, 153), (905, 166), (899, 165), (887, 161), (869, 169), (851, 178), (843, 177), (835, 171), (825, 167)], BROW),
    ([(692, 189), (704, 180), (720, 176), (747, 175), (754, 180), (763, 192), (756, 190), (747, 183), (720, 182), (705, 186), (699, 191)], INK),
    ([(844, 187), (849, 180), (864, 177), (878, 181), (890, 191), (879, 187), (869, 183), (853, 185), (848, 189)], INK),
]
NAPE, LIFT = (0.060, 0.170), (0.016, 0.020, 0.020)
HAIRLINE = [
    (560, 210),
    (600, 203),
    (630, 213),
    (636, 300),
    (650, 300),
    (654, 208),
    (660, 165),
    (668, 143),
    (679, 117),
    (695, 99),
    (712, 88),
    (735, 87),
    (770, 94),
    (797, 103),
    (815, 97),
    (832, 92),
    (845, 94),
    (862, 108),
    (885, 133),
    (902, 162),
    (911, 215),
]
# hair: all round the face; the beard has its own outline
HULL = [
    (380, -5),
    (1110, -5),
    (1110, 425),
    (1030, 425),
    (1008, 400),
    (1000, 360),
    (984, 322),
    (950, 287),
    (940, 250),
    (925, 208),
    (912, 214),
    (905, 165),
    (885, 133),
    (862, 108),
    (845, 93),
    (832, 91),
    (815, 97),
    (797, 104),
    (770, 94),
    (735, 87),
    (712, 87),
    (695, 99),
    (679, 117),
    (668, 140),
    (658, 165),
    (652, 210),
    (650, 300),
    (612, 303),
    (585, 330),
    (548, 375),
    (522, 388),
    (545, 425),
    (380, 430),
]
BEARD = [
    (652, 215),
    (668, 278),
    (690, 255),
    (735, 239),
    (770, 245),
    (790, 254),
    (806, 261),
    (845, 261),
    (870, 244),
    (890, 242),
    (912, 257),
    (946, 286),
    (985, 320),
    (1006, 365),
    (1008, 400),
    (1010, 470),
    (985, 485),
    (905, 485),
    (890, 560),
    (868, 600),
    (836, 634),
    (806, 612),
    (775, 570),
    (752, 490),
    (700, 485),
    (610, 485),
    (585, 430),
    (548, 400),
    (520, 394),
    (545, 378),
    (585, 330),
    (612, 303),
    (636, 300),
    (650, 290),
]
LIP = [(768, 322), (783, 307), (811, 291), (825, 282), (840, 291), (867, 311), (859, 325), (827, 313), (801, 319), (786, 329), (771, 323)]
MUSTACHE = [
    [(808, 266), (790, 255), (770, 246), (735, 240), (700, 253), (680, 270), (668, 300), (662, 345), (668, 388), (690, 345), (715, 326), (750, 314), (780, 300), (800, 285)],
    [(843, 267), (860, 252), (878, 242), (900, 249), (930, 274), (950, 304), (962, 345), (966, 378), (942, 342), (915, 324), (880, 311), (858, 299), (848, 284)],
]
PLAITS = {"Right": [(672, 420), (682, 480), (690, 550), (694, 620), (692, 690)], "Left": [(985, 430), (984, 490), (978, 560), (976, 630), (980, 697)]}
CREASES = [([(-0.12, 0.02), (0.06, -0.03)], 0.014, 0.001), ([(0.13, 0.05), (-0.03, 0.0)], 0.013, 0.001), ([(-0.10, 0.14), (0.05, 0.07)], 0.015, 0.001), ([(0.16, 0.16), (0.05, 0.08)], 0.013, 0.001)]


class Beard:
    """Beard coordinates: the drawing on the face, and straight down from the chin on."""

    def __init__(self, me, worn):
        self.face, self.scale = me.face, me.face.pose[3] * 1000
        self.chin = me.p.v[POINTS["chin"]]
        self.at = me.face.project(self.chin[None])[0]
        # the front of whatever lies behind the beard: face, throat, chest
        q = np.concatenate([me.skin[me.skin[:, 2] > me.neck], me.bare(worn)])
        q = q[(np.abs(q[:, 0]) < 0.19) & (q[:, 2] > self.chin[2] - 0.40) & (q[:, 2] < self.chin[2] + 0.18)]
        self.x0, self.z0, h = -0.19, self.chin[2] - 0.40, 0.008
        g = np.full((48, 74), np.inf)
        np.minimum.at(g, (((q[:, 0] - self.x0) / h).astype(int).clip(0, 47), ((q[:, 2] - self.z0) / h).astype(int).clip(0, 73)), q[:, 1])
        near = nd.distance_transform_edt(np.isinf(g), return_distances=False, return_indices=True)
        self.map, self.h = nd.gaussian_filter(nd.minimum_filter(g[near[0], near[1]], 3), 1.6), h

    def front(self, x, z):
        return nd.map_coordinates(self.map, [(x - self.x0) / self.h, (z - self.z0) / self.h], order=1, mode="nearest")

    def seen(self, q):
        t = np.clip((self.chin[2] + 0.015 - q[:, 2]) / 0.06, 0, 1)[:, None]
        t = t * t * (3 - 2 * t)
        down = self.at + np.c_[q[:, 0] - self.chin[0], self.chin[2] - q[:, 2]] * self.scale
        return self.face.project(q) * (1 - t) + down * t

    def spot(self, points, out):
        """Picture points under the chin -> places this far in front of the chest."""
        p = (np.array(points, float) - self.at) / self.scale
        x, z = self.chin[0] + p[:, 0], self.chin[2] - p[:, 1]
        return np.c_[x, self.front(x, z) - out, z]


def head(fig, me):
    tip = me.p.v[POINTS["tip"]].copy()

    def nose(v):  # a round, heavy nose
        base = tip[1] + 0.062
        half = np.interp(v[:, 2] - tip[2], [-0.02, 0.004, 0.018], [0.035, 0.033, 0.012])
        near = np.exp(-(np.maximum(np.abs(v[:, 0]) - half, 0) ** 2) / 0.00008 - (np.maximum(np.abs(v[:, 2] - tip[2] - 0.022) - 0.030, 0) ** 2) / 0.0004)
        near[human.SKIN_POINTS :] = 0
        v = v + vec(0, 1, 0) * (np.maximum(base - v[:, 1], 0) * 0.42 * near)[:, None]
        c = tip + vec(0, 0.050, -0.001)
        d = (v - c) / vec(0.031, 0.029, 0.0215)
        r = np.linalg.norm(d, axis=1)
        near = np.exp(-(np.maximum(r - 0.75, 0) ** 2) / 0.10) * (v[:, 1] < c[1] + 0.010)
        near[human.SKIN_POINTS :] = 0
        return v + (c + (v - c) / np.maximum(r, 1e-6)[:, None] - v) * (near * 0.8)[:, None]

    hidden = human.covered(me, human.scalp(me, HAIRLINE, NAPE, lift=LIFT)[1])
    for n in "LR":  # the fitted ears give way to larger ones
        a, b = me.p.v[POINTS[f"ear.top.{n}"]], me.p.v[POINTS[f"ear.low.{n}"]]
        o = (a + b) / 2
        hidden |= (np.linalg.norm((me.p.v - o) / vec(1, 0.018, 0.026), axis=1) < 1) & (me.p.v[:, 0] * np.sign(o[0]) > np.abs(o[0]) - 0.003)
    hidden &= np.arange(len(me.p.v)) < human.SKIN_POINTS
    human.head(fig, me, SKIN, STROKES, hidden=hidden, shape=nose, cover=[([(740, 268), (920, 268), (900, 340), (760, 340)], SKIN)])
    human.ears(fig, me, SKIN, "#c9744c")
    human.eyes(fig, me, "#2a201c", SHADE, white="#e9d8c8", size=(33, 19))


def hair(fig, me, pics):
    face, scale = me.face, me.face.pose[3] * 1000
    skull, cap, middle, r = human.scalp(me, HAIRLINE, NAPE, lift=LIFT)
    tones, rest = ["hair", "hair2", "hair3"], ["face", "navy", "gold"]
    pics.layer("hair", tones, [HULL], against=rest, shade=0)
    far, light = pics.cutout([HULL], tones, against=rest, low=["hair"])
    _, dark = pics.cutout([HULL], tones, against=rest, low=["hair3"])
    whole, _ = pics.cutout([[(380, -5), (1110, -5), (1110, 425), (380, 430)]], [*tones, "face"], against=["navy", "gold"])
    ahead = turn(face.pose[:3])[1]
    k = pics.scale / scale

    def drawn(q):
        """The drawn outline: a shell on the skull, and a sheet behind the ears that falls on the shoulders."""
        at = face.project(q)
        x, z = pics.x(at[:, 0]), pics.z(at[:, 1])
        rim, deep = far(x, z) * k, (q - middle) @ ahead
        shell = skull(q) - (0.007 + 0.008 * light(x, z)) * np.clip(rim / 0.045, 0, 1) + 0.006 * dark(x, z)
        all_ = whole(x, z) * k
        t = np.clip(all_ / 0.026, 0, 1)
        back = np.interp(q[:, 2] - middle[2], [-0.20, -0.08, 0.02, 0.08], [0.052, 0.040, 0.020, 0.0])
        sheet = np.abs(q[:, 1] - middle[1] - back - 0.005 * np.sin(at[:, 1] / 23)) - 0.030 * np.sqrt(1 - (1 - t) ** 2) + 0.006 * dark(x, z)
        shell = np.maximum(np.maximum(shell, -skull(q) - 0.03), -rim - np.maximum(deep - 0.02, 0) * 0.35)
        return smin(shell, np.maximum(sheet, -all_), 0.014)

    m = Mass()
    # long locks from the crown down the back
    # three layers, the upper ones over the lower ones
    for row, (z0, end, half, out, tones_) in enumerate(((-0.050, -0.222, 0.030, 0.006, (2, 1, 1)), (0.005, -0.165, 0.032, 0.020, (1, 0, 1)), (0.052, -0.098, 0.034, 0.034, (0, 0, 1)))):
        for i, a in enumerate(np.linspace(122, 238, 7) + (9 if row % 2 else 0)):
            u = vec(np.sin(np.radians(a)), -np.cos(np.radians(a)), 0)
            s = np.linspace(0, 1, 20)
            z = z0 + (end - z0 + 0.020 * ((i * 7 + row * 3) % 3 - 1)) * s
            start = np.interp(s, [0, 0.25], [0.66, 1])
            wide = np.interp(z, [-0.23, -0.14, -0.05, 0.05], [0.140, 0.118, 0.100, 0.088]) * start
            deep = np.interp(z, [-0.23, -0.14, -0.05, 0.05], [0.104, 0.096, 0.104, 0.104]) * start
            q = middle + np.c_[u[0] * wide, u[1] * deep, z] + u * (out * s**0.7 + 0.016 * np.maximum(s - 0.75, 0) / 0.25)[:, None]
            q += np.cross((0, 0, 1), u) * (0.014 * np.sin(s * 4 + i * 1.7 + row))[:, None]
            m.add(q, half, 0.017, u, tones_[i % 3], belly=0.40, root=0.8, taper=(0.80, 0.48))
    # sideburns join the hair and the beard in front of the ears
    v = me.skin
    for s, n in ((1, "L"), (-1, "R")):
        a, b = (me.p.v[POINTS[f"ear.{k}.{n}"]] for k in ("top", "low"))
        line = []
        for z in np.linspace(a[2] + 0.028, b[2] - 0.050, 14):
            near = v[np.hypot(v[:, 1] - a[1] + 0.036, v[:, 2] - z) < 0.012]
            line.append(vec(s * (np.max(near[:, 0] * s) + 0.002), a[1] - 0.036 - 0.25 * max(b[2] - z, 0), z))
        m.add(nd.gaussian_filter1d(line, 1.5, axis=0, mode="nearest"), 0.021, 0.009, vec(s, -0.1, 0), 1, belly=0.5, root=0.95, taper=(1.0, 0.95))
    # the top, seen only from above, is combed back from the forehead
    for x, y, tone, long in (
        (0.0, -1.05, 0, 0.24),
        (0.36, -1.0, 1, 0.24),
        (-0.36, -1.0, 0, 0.24),
        (0.74, -0.85, 0, 0.22),
        (-0.74, -0.85, 1, 0.22),
        (1.15, -0.55, 1, 0.20),
        (-1.15, -0.55, 0, 0.20),
        (0.16, -0.05, 1, 0.16),
        (-0.18, -0.05, 2, 0.16),
    ):
        root = on_surface(skull, middle, unit(vec(x, y, 1)), 0.3)
        m.add(lay(skull, root, vec(x * 0.25, 1, 0), long, lift=0.014, sweep=-0.15 * np.sign(x)), 0.031, 0.017, root - middle, tone, root=0.6, belly=0.45)
    v, f = surface(cap, middle - vec(0.15, 0.16, 0.24), middle + vec(0.15, 0.18, 0.16), 0.0045)
    front = surface(drawn, middle - vec(0.24, 0.17, 0.26), middle + vec(0.24, 0.15, 0.19), 0.0034)
    v, f = fuse(*m.mesh([(v, f), front]), 0.0024)
    v, f = largest_piece(v, f)
    v = smooth(v, f, 1)
    back = ByClump(m, [HAIR, HAIR2, HAIR3], (v, f), human.under_locks(middle, HAIR2, HAIR3), reach=0.008)
    seen = lambda q, n: edge(face.facing(n) - 0.52, 0.05) * edge(0.075 - (q - middle) @ ahead, 0.002)
    picture = lambda q, n, pc: (pc.colour("hair", "front", *face.project(q).T), np.zeros(len(q), np.float32), LIGHT["front"])
    paint = Over(back, (seen, picture))
    fig.add("hair", me.grown(v), f, lambda q, n, pc: paint(me.bare(q), n, pc), tris=3350, soften=3, bones="Head", density=1.0)


def beard(fig, me, pics, worn):
    b = Beard(me, worn)
    tones, rest = ["hair", "hair2", "hair3"], ["face", "navy", "gold", "ring"]
    pics.layer("beard", tones, [BEARD], against=rest, holes=[LIP], shade=0)
    far, light = pics.cutout([BEARD], tones, against=rest, low=["hair"], holes=[LIP])
    _, dark = pics.cutout([BEARD], tones, against=rest, low=["hair3"], holes=[LIP])
    k, scale = pics.scale / b.scale, b.scale
    ear = me.p.v[POINTS["ear.low.L"]]

    def field(q):
        at = b.seen(q)
        x, z = pics.x(at[:, 0]), pics.z(at[:, 1])
        rim = far(x, z) * k
        lip = np.max([signed(o, *at.T) for o in MUSTACHE], 0) / scale
        round_ = lambda d, w: np.sqrt(1 - (1 - np.clip(d / w, 0, 1)) ** 2)
        low = np.clip((b.chin[2] + 0.02 - q[:, 2]) / 0.06, 0, 1)
        thick = (0.018 + 0.024 * low) * round_(rim, 0.032) + 0.012 * round_(lip, 0.016) + 0.005 * light(x, z) - 0.006 * dark(x, z)
        y = b.front(q[:, 0], q[:, 2])
        behind = q[:, 1] - ear[1] - np.interp(q[:, 2] - ear[2], [-0.13, -0.04, 0.0, 0.02], [-0.050, 0.0, -0.004, -0.034])  # it ends under the ears
        return np.maximum(np.maximum(np.maximum(y - thick - q[:, 1], q[:, 1] - y - 0.012) * 0.8, -rim), behind)

    lo, hi = b.chin - vec(0.18, 0.13, 0.20), b.chin + vec(0.18, 0.16, 0.13)
    v, f = surface(field, lo, hi, 0.0030)
    v, f = largest_piece(v, f)
    ahead = lambda q, n: edge(-n[:, 1] - 0.05, 0.05)
    picture = lambda q, n, pc: (pc.colour("beard", "front", *b.seen(q).T), np.zeros(len(q), np.float32), LIGHT["front"])
    paint = Over(Flat(HAIR3), (ahead, picture))
    fig.add("beard", me.grown(smooth(v, f, 1)), f, lambda q, n, pc: paint(me.bare(q), n, pc), tris=2050, soften=2, bones=["Head", "Beard1", "Beard2"], density=1.1)
    ends = {}
    for side, line in PLAITS.items():
        path = curve(np.linspace(0, 1, 5), b.spot(line, 0.030))(np.linspace(0, 1, 40))
        path[:, 1] = nd.gaussian_filter1d(path[:, 1], 5, mode="nearest")
        ends[side] = path
        m = Mass()
        m.braid(path, 0.037, 0.030, (0, -1, 0), lobes=7)
        # the tuft under the ring
        for dx, w, long, tone in ((0, 0.030, 0.118, 0), (-0.018, 0.021, 0.082, 0), (0.018, 0.021, 0.086, 1), (-0.030, 0.012, 0.056, 1), (0.031, 0.012, 0.054, 0)):
            s = np.linspace(0, 1, 16)
            q = path[-1] + np.c_[dx * np.sin(np.minimum(s * 1.9, 1.75)) * 1.15, -0.006 - 0.010 * np.sin(s * 3) - 0.004 * (dx == 0) + 0 * s, 0.006 - (long + 0.018) * s]
            m.add(q, w, 0.020, (0, -1, 0), tone, belly=0.38, root=0.45, taper=(0.72, 0.36))
        v, f = largest_piece(*fuse(*m.mesh(), 0.0016))
        lobes = ByClump(m, [HAIR, HAIR2, HAIR3], (v, f), Flat(HAIR3), reach=0.004)
        fig.add(f"plait.{side[0]}", me.grown(v), f, lambda q, n, pc, lobes=lobes: lobes(me.bare(q), n, pc), tris=1050, soften=2, bones=["Head", *(f"{side}Plait{i}" for i in (1, 2, 3))], density=1.2)
    tails = [("Beard", "Head", me.grown(b.spot([(828, 350), (828, 480), (832, 620)], 0.015)), 0.35, 60)]
    for side, path in ends.items():
        z = path[-1]
        ring = z + np.c_[np.zeros(6), np.zeros(6), [0.014, 0.017, 0.013, -0.011, -0.015, -0.012]]
        v, f = tube(ring, np.c_[[0.0190, 0.0245, 0.0265, 0.0265, 0.0245, 0.0190], np.array([0.0190, 0.0245, 0.0265, 0.0265, 0.0245, 0.0190]) * 0.86], 14, up=(0, 1, 0))
        fig.add(f"ring.{side[0]}", me.grown(v), f, Flat(STEEL), bones=[f"{side}Plait2", f"{side}Plait3"], metal=1.0, rough=0.4)
        pts = np.array([path[0], path[20], path[-1], path[-1] - vec(0, 0, 0.13)])
        tails.append((f"{side}Plait", "Head", me.grown(pts), 0.45, 46))
    return tails


def quilt(a, b, size=0.084, half=0.0032):
    """Diamond stitching on two flat coordinates."""
    u, w = (a / size + b / (size * 1.15)), (a / size - b / (size * 1.15))
    d = np.minimum(np.abs(u - np.round(u)), np.abs(w - np.round(w))) * size * 0.75
    return edge(half - d, 0.0006)


def clothes(fig, me):
    p, j, waist = me.p, me.j, me.waist
    body = me.skin
    trunk = body[(me.share("UpperArm", *human.ARM_END) < 0.35) & (me.share("UpperLeg", "LowerLeg", "Foot", "Toes") < 0.9)]
    z = p.v[:, 2]
    long = np.linalg.norm(j["LeftLowerArm"] - j["LeftUpperArm"])
    along = sum(np.maximum((p.v - j[s + "UpperArm"]) @ unit(j[s + "LowerArm"] - j[s + "UpperArm"]), 0) * (p.v[:, 0] * k > 0) for s, k in (("Left", 1), ("Right", -1))) / long
    arm = part_of(p, "UpperArm", "LowerArm", "Hand")
    keep = (part_of(p, "Chest", "Spine", "Hips", "Shoulder", "UpperArm", "Neck") > 0.4) & (z > waist - 0.05) & (z < me.neck + 0.030)
    keep |= (part_of(p, "Shoulder", "UpperArm", "Chest") > 0.8) & (np.abs(p.v[:, 0]) > 0.09) & (z > waist)
    keep &= (arm < 0.5) | (along < 0.66)
    bump = lambda at, w: np.clip(1 - np.abs(z - waist - at) / w, 0, 1)
    puff = 0.022 + 0.020 * bump(0.10, 0.06) - 0.012 * bump(0, 0.05) + 0.028 * np.clip(along / 0.66, 0, 1) * (arm > 0.4)
    v, f, used = skin_cloth(p, keep, puff, 14)
    me.worn = v
    c = trunk[np.abs(trunk[:, 2] - waist - 0.15) < 0.05].mean(0)
    chest = lambda q: (0.20 * np.arctan2(q[:, 0], -(q[:, 1] - c[1])), q[:, 2] - waist)
    sleeve = {s: human.round_limb([j[s + "UpperArm"], j[s + "LowerArm"]], 0.085, j[s + "LowerArm"][2], k) for s, k in (("Left", 1), ("Right", -1))}
    wide = abs(j["LeftUpperArm"][0])
    on_arm = lambda q: np.abs(q[:, 0]) > wide + 0.018

    def stitched(q, n):
        a = quilt(*chest(q))
        for s, k in (("Left", 1), ("Right", -1)):
            m = on_arm(q) & (q[:, 0] * k > 0)
            a[m] = quilt(*(x[m] for x in sleeve[s](q)))
        return np.maximum(a, edge(0.0045 - np.abs(np.abs(q[:, 0]) - wide - 0.018), 0.0006))  # the armhole seam

    def bands(q, n):
        """The shoulder piece with its gold edge, the same in front and behind, and the front opening."""
        x, h = np.abs(q[:, 0]), q[:, 2] - waist
        yoke = stroke([(0, 0.292), (0.205, 0.272), (wide - 0.004, 0.40), (wide + 0.004, 0.60)], x, h, 0.0135)
        neck = inside([(-0.052, 0.292), (0.052, 0.292), (0.0135, 0.236), (-0.0135, 0.236)], q[:, 0], h) + edge(0.0135 - x, 0.0007) * (h < 0.24)
        return np.maximum(yoke, np.minimum(neck, 1) * (n[:, 1] < 0))

    folds = Folds(
        NAVY,
        chest,
        [([(s * 0.20, 0.03), (s * 0.13, 0.14)], 0.012, 0.001) for s in (1, -1)]
        + [([(s * 0.27, 0.02), (s * 0.24, 0.17)], 0.014, 0.001) for s in (1, -1)]
        + [([(s * 0.08, 0.03), (s * 0.05, 0.10)], 0.010, 0.001) for s in (1, -1)],
    )
    fig.add("tunic", v, f, Over(folds, (stitched, Flat(STITCH)), (bands, Flat(GOLD))), bones=Follow(v, used), tris=2100)
    for side, s in (("Left", 1), ("Right", -1)):
        a, e, w = j[side + "UpperArm"], j[side + "LowerArm"], j[side + "Hand"]
        part = body[me.share(side + "UpperArm", side + "LowerArm") > 0.5]
        arm = me.limb(*(side + n for n in ("UpperArm", *human.ARM_END)))
        line = lambda t, a=a, e=e, w=w: np.where(np.asarray(t)[:, None] < 1, a + (e - a) * np.asarray(t)[:, None], e + (w - e) * (np.asarray(t)[:, None] - 1))
        hem = np.array([0.585, 0.59, 0.61, 0.72, 0.74, 0.735])
        v, f = wrap(part, line(hem), [0.030, 0.050, 0.056, 0.064, 0.058, 0.030], 24)
        fig.add(f"hem.{side[0]}", v, f, Flat(GOLD), bones=arm)
        v, f = wrap(part, line([0.62, 0.72, 0.84, 0.97, 1.10, 1.20, 1.24, 1.22]), [0.012, 0.034, 0.040, 0.038, 0.036, 0.028, 0.016, 0.003], 22, wrinkle=lambda u, th: 0.004 * np.sin(3 * th + 6 * u))
        drape = human.round_limb([a, e, w], 0.075, e[2], s)
        fig.add(
            f"cuff.{side[0]}",
            v,
            f,
            Folds(LINEN, drape, [([(-0.13, 0.04), (0.02, -0.02)], 0.011, 0.001), ([(0.02, 0.05), (0.14, 0.0)], 0.011, 0.001), ([(-0.05, -0.05), (0.09, -0.02)], 0.009, 0.001)]),
            bones=arm,
        )
        v, f = wrap(part, line([1.36, 1.365, 1.40, 1.62, 1.66, 1.90, 1.94, 1.93]), [0.002, 0.012, 0.016, 0.015, 0.0125, 0.013, 0.010, 0.001], 20)
        cut = lambda q, n, e=e, w=w: edge(0.0035 - np.min([np.abs((q - e) @ unit(w - e) / np.linalg.norm(w - e) - t) for t in (0.64, 0.86)], 0) * np.linalg.norm(w - e), 0.0006)
        clasp = human.round_limb([e, w], 0.055, w[2], s)
        hook = lambda q, n, clasp=clasp: np.maximum(*(stroke([(0.050, h), (0.050, h + 0.022), (0.078, h + 0.022), (0.078, h)], *clasp(q), 0.0032) for h in (0.028, 0.078)))
        fig.add(f"bracer.{side[0]}", v, f, Over(Flat(BRACER), (cut, Flat("#4a231b")), (hook, Flat(TAN))), bones=arm, density=1.3)
        human.hand(fig, me, side, Flat(SKIN), start=1.12, tris=1030)
    waistband(fig, me, trunk, body[me.share("UpperArm", *human.ARM_END) < 0.35])
    legs(fig, me, body)


def waistband(fig, me, trunk, lower):
    waist = me.waist
    y = trunk[np.abs(trunk[:, 2] - waist) < 0.03][:, 1].mean()
    ring = lambda hs: np.array([[0, y, waist + h] for h in hs])
    flat = lambda q: (0.20 * np.arctan2(q[:, 0], -(q[:, 1] - y)), q[:, 2] - waist)
    # skirt of the tunic, open in front
    drop, rows, n = 0.210, 8, 44
    t = np.linspace(0, 1, rows)
    v, _ = wrap(lower, ring(-0.010 - drop * t), 0.024 + 0.045 * t, n, level=True, wrinkle=lambda u, th: 0.007 * u * np.cos(7 * th), half=0.03)
    g = v.reshape(rows, n, 3)
    g = np.concatenate([g, g[:, :1]], 1)
    gap = 0.004 + 0.030 * t
    for k, s in ((0, 1), (1, 1), (n, -1), (n - 1, -1)):
        g[:, k, 0] = s * np.maximum(np.abs(g[:, k, 0]), gap + (0.022 if k in (1, n - 1) else 0))
    me.skirt = g
    v, f = sheet_faces(g, (0, y, waist - 0.1))
    v, f, _ = thicken(v, f, rows, n + 1, 0.010)
    hem = waist - 0.010 - drop
    gold = lambda q, n: np.maximum(edge(hem + 0.028 - q[:, 2], 0.0007), edge(np.interp(q[:, 2], [hem, waist], [0.034 + 0.028, 0.004 + 0.028]) - np.abs(q[:, 0]), 0.0007) * (q[:, 1] < y))
    lining = lambda q, n: (((q - vec(0, y, 0)) * n)[:, :2].sum(1) < 0).astype(float)
    pleat = Folds(NAVY, flat, [([(x, -0.06), (x * 1.03, -0.21)], 0.002, 0.012) for x in (-0.50, -0.33, -0.19, 0.24, 0.40, 0.56)])
    fig.add("skirt", v, f, Over(pleat, (lambda q, n: quilt(*flat(q)), Flat(STITCH)), (gold, Flat(GOLD)), (lining, Flat("#262a3c"))), bones="Skirt")
    # sash, belt and buckle
    v, f = wrap(
        trunk,
        ring((0.070, 0.066, 0.045, 0.020, -0.020, -0.050, -0.072, -0.074)),
        [0.016, 0.034, 0.041, 0.036, 0.036, 0.043, 0.036, 0.020],
        40,
        level=True,
        wrinkle=lambda u, th: 0.003 * np.sin(3 * th + 9 * u),
    )
    lines = [
        ([(x, h), (x + s * 0.13, h + 0.018)], 0.006, 0.001)
        for x, h, s in (
            (-0.28, 0.040, 1),
            (-0.06, 0.044, 1),
            (0.10, 0.042, 1),
            (0.30, 0.046, -1),
            (-0.10, -0.062, -1),
            (0.02, -0.066, 1),
            (0.26, -0.060, 1),
            (0.50, 0.044, 1),
            (-0.45, -0.060, 1),
            (-0.50, 0.050, -1),
        )
    ]
    middle = me.limb("Hips", "Spine", "Chest")
    fig.add("sash", v, f, Folds(GREEN, flat, lines), bones=middle)
    v, f = wrap(trunk, ring((0.034, 0.031, 0.024, -0.024, -0.031, -0.034)), [0.034, 0.045, 0.050, 0.050, 0.045, 0.034], 36, level=True)
    panels = lambda q, n: edge(0.011 + 0.10 * np.maximum(np.abs(flat(q)[1]) - 0.012, 0) - np.abs(np.abs(flat(q)[0] % 0.105 - 0.0525) - 0.0), 0.0007) * (np.abs(flat(q)[0]) > 0.08)
    fig.add("belt", v, f, Over(Flat(BELT), (panels, Flat(PANEL))), bones=middle)
    front = v[np.abs(v[:, 0]) < 0.03][:, 1].min()
    v, f = buckle((0, front - 0.004, waist), 0.056, 0.050, 0.0145, 1.2)
    fig.add("buckle", v, f, Flat(GOLD), tris=460, bones="Hips", metal=1.0, rough=0.4)
    # the ends of the sash hang over the skirt
    sheet = me.skirt.reshape(-1, 3)
    for name, top, low, end in (("a", (0.062, 0.098), (0.046, 0.092), 0.172), ("b", (0.086, 0.122), (0.100, 0.172), 0.206)):
        u, t = np.meshgrid(np.linspace(0, 1, 5), np.linspace(0, 1, 7))
        x = (top[0] + (top[1] - top[0]) * u) * (1 - t) + (low[0] + (low[1] - low[0]) * u) * t
        h = waist - 0.045 - (end - 0.045) * t
        near = sheet[sheet[:, 1] < y]
        i = [np.argmin((near[:, 0] - a) ** 2 + (near[:, 2] - b) ** 2) for a, b in zip(x.ravel(), h.ravel())]
        d = nd.gaussian_filter(near[i, 1].reshape(x.shape), 1.0, mode="nearest") - 0.020 - (0.010 if name == "a" else 0.0) - 0.014 * np.clip(1 - t / 0.35, 0, 1) + 0.006 * np.cos(u * 9)
        v, f = sheet_faces(np.stack([x, d, h], -1), (0.1, y, waist - 0.1))
        v, f, _ = thicken(v, f, 7, 5, 0.007)
        across = lambda q, x=x, h=h: ((q[:, 0] - np.interp(-q[:, 2], -h[:, 0], x[:, 0])), waist - q[:, 2])
        fig.add(f"end.{name}", v, f, Folds(GREEN, across, [([(0.018, 0.06), (0.026, end)], 0.002, 0.007), ([(0.032, 0.08), (0.052, end)], 0.002, 0.006)]), bones="Skirt")


def legs(fig, me, body):
    j = me.j
    for side, s in (("Left", 1), ("Right", -1)):
        knee, ankle = j[side + "LowerLeg"], j[side + "Foot"]
        part = body[(me.share(side + "UpperLeg", side + "LowerLeg", "Hips") > 0.5) & (body[:, 0] * s > -0.004)]
        low = human.leg_path(me, side, down=0.80)[1]
        path = human.leg_path(me, side, down=0.68, rows=13)[0]  # they end inside the boots
        loose = np.interp(np.linspace(0, 1, 13), [0, 0.3, 0.6, 0.8, 0.9, 1], [0.012, 0.018, 0.024, 0.022, 0.004, -0.010])
        v, f = wrap(part, path, loose, 20, wrinkle=lambda u, th: 0.005 * np.sin(2 * th + 12 * u) * (u > 0.4))
        fig.add(f"trousers.{side[0]}", v, f, Folds(EARTH, human.round_limb(path, 0.10, knee[2], s), CREASES), bones="body")
        shaft = (0.068, 0.096)
        v, f = human.boots(me, side, low, wide=0.068, shaft=shaft, long=0.044, heel=0.034)
        sole = lambda q, n: edge(0.0235 - q[:, 2], 0.001)
        strap = lambda q, n, ankle=ankle: edge(0.010 - np.abs(q[:, 2] - ankle[2] - 0.012 - 0.25 * (q[:, 1] - ankle[1]) * (q[:, 1] < ankle[1])), 0.0008)
        fig.add(f"boot.{side[0]}", v, f, Over(Flat(BOOT), (strap, Flat(BRACER)), (sole, Flat("#2c1913"))), tris=1000, bones="body")
        fig.add(f"turndown.{side[0]}", *human.turndown(me, side, low, shaft, out=0.016), Flat(BRACER), bones="body")


def build(folder):
    me = human.Human(MARKS, BODY, big=1.30, build=BUILD)
    scale = me.face.pose[3] * 1000 / me.big
    pics = Pictures(folder, PAINTS, centre=829, ground=1035 + scale * me.waist, scale=scale, views=("front",))
    fig = Figure(pics)
    head(fig, me)
    clothes(fig, me)
    hair(fig, me, pics)
    tails = beard(fig, me, pics, me.worn)
    skirt = human.curtain("Skirt", me.skirt, "Hips", [14, 50, 95, 140, 180, 220, 265, 310, 346], 2, blend=0.20, quick=70, gap=True)
    fig.rig = human.skeleton(me, [skirt], tails=tails, stance=dict(belly=0.06))
    fig.notes = dict(face_miss=round(me.face.error, 2), face_view=me.face.view(me.grown))
    return fig

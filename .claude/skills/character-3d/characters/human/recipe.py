"""Human hero: open face, big swept hair, red tunic, short grey cloak with a gold lining.

There is only one drawing, cut off at the thighs and seen from below. The face is fitted to it, the
hair is traced on it, and the body comes from the shared base body. Legs, boots and back are guesses.
"""

import math

import numpy as np
from c3d import human
from c3d.clumps import Mass, lay, on_surface
from c3d.dress import buckle, cloak, part_of, sheet_faces, skin_cloth, wrap
from c3d.figure import Figure, fuse
from c3d.human import unit
from c3d.paint import LIGHT, ByClump, Flat, Folds, FromPictures, Over, edge, inside
from c3d.pictures import Pictures
from c3d.portrait import turn
from c3d.rig import Follow
from c3d.shapes import curve, largest_piece, normals, smin, smooth, surface, thicken, tube, vec

HEIGHT = 1.86
HELD = "sword"
STYLE = "dragonbane"  # its setting, see config/styles
SKIN, LINE, BROW, INK = "#f09a63", "#7a3421", "#4a2a19", "#1f1210"
HAIR, HAIR2, HAIR3 = "#d9964a", "#b97a38", "#8a5427"
TUNIC, LINEN, GREY, GOLD, LINING = "#b43626", "#f0c496", "#625a5e", "#da8a24", "#b8701c"
BELT, EARTH, BOOT, CUFF = "#623424", "#64452f", "#4c2c20", "#7b573a"
PAINTS = {
    "tunic": [TUNIC, "#77231b", "#50191a"],
    "linen": [LINEN, "#b98f69"],
    "cloak": [GREY, "#383334"],
    "gold": [GOLD, "#81471a"],
    "leather": [BELT, "#41251c", "#80442e"],
    "skin": [SKIN, "#e27e50"],
    "earth": [EARTH, "#321d16"],
    "hair": [HAIR, "#e0a04e"],
    "hair2": [HAIR2, "#c07c30", "#a5692c"],
    "hair3": [HAIR3, "#6f4120", "#96602c", "#4a2a19"],
    "face": [SKIN, "#e27e50", "#c8653f", "#b4583c", "#8f4030"],
}
BODY = {"caucasian-male-young": 1, "male-young-averagemuscle-averageweight": 0.55, "male-young-maxmuscle-averageweight": 0.45}
BUILD = {"Neck": (1.0, 1.0, 1.45), "Shoulder": (0.96, 1.0, 1.0)}  # the drawing's long neck
MARKS = {
    "eye.outer.L": (664, 168),
    "eye.inner.L": (617, 177),
    "eye.upper.L": (640, 160),
    "eye.lower.L": (641, 178),
    "eye.outer.R": (524, 193),
    "eye.inner.R": (573, 184),
    "eye.upper.R": (550, 175),
    "eye.lower.R": (550, 195),
    "tip": (599, 215),
    "nose.base": (600, 236),
    "wing.L": (623, 222),
    "wing.R": (574, 229),
    "mouth.L": (652, 246),
    "mouth.R": (568, 261),
    "mouth": (610, 251),
    "lip": (611, 268),
    "chin": (598, 321),
    "ear.top.L": (722, 172),
    "ear.low.L": (702, 246),
    "ear.top.R": (487, 206),
    "ear.low.R": (517, 273),
    "jaw.L": (691, 285),
    "jaw.R": (534, 292),
}
BROWS = [
    [(511, 181), (513, 172), (525, 156), (555, 151), (571, 154), (574, 163), (567, 165), (535, 167), (521, 170)],
    [(602, 160), (604, 148), (611, 142), (631, 138), (648, 133), (657, 136), (673, 150), (657, 144), (641, 147), (621, 155), (607, 161)],
]
LASHES = [
    [(519, 194), (530, 181), (542, 173), (555, 170), (566, 174), (574, 183), (561, 180), (547, 179), (535, 185), (528, 192)],
    [(615, 176), (622, 163), (634, 156), (647, 156), (660, 162), (672, 169), (657, 169), (649, 164), (635, 164), (625, 169)],
]
NOSE = [[(574, 231), (578, 224), (586, 226), (592, 232), (588, 238), (578, 238)], [(604, 230), (612, 222), (620, 223), (623, 229), (616, 233), (606, 234)]]  # nostrils
CHIN = [(596, 275), (606, 270), (616, 268), (627, 272), (616, 279), (603, 280)]
# rough outline of the hair, open where the face and the ears are; the exact edge is found by colour
HULL = [
    (395, -5),
    (780, -5),
    (780, 300),
    (700, 330),
    (690, 290),
    (694, 210),
    (700, 160),
    (690, 175),
    (676, 140),
    (668, 110),
    (640, 95),
    (600, 92),
    (596, 140),
    (580, 140),
    (575, 100),
    (548, 118),
    (520, 145),
    (508, 165),
    (505, 215),
    (480, 200),
    (478, 235),
    (500, 270),
    (525, 280),
    (536, 340),
    (395, 340),
]
HAIRLINE = [(488, 230), (503, 170), (514, 148), (530, 126), (548, 110), (574, 93), (600, 86), (642, 87), (658, 96), (670, 113), (678, 140), (690, 175), (708, 230)]
NAPE = (0.030, 0.160)
# the flicks on the drawing's outline, repeated round the sides and back: (points as x, y, half width), tone
FLICKS = [
    [
        ([(560, 50, 13), (525, 58, 13), (500, 58, 9), (487, 46, 6), (491, 31, 0)], 1),
        ([(520, 76, 16), (485, 80, 15), (460, 88, 10), (441, 106, 0)], 0),
        ([(505, 118, 15), (456, 144, 14), (426, 148, 9), (404, 168, 0)], 1),
        ([(494, 160, 14), (452, 176, 13), (432, 194, 9), (438, 220, 0)], 0),
        ([(494, 200, 14), (472, 226, 13), (450, 240, 9), (424, 231, 0)], 2),
        ([(500, 246, 14), (504, 286, 13), (492, 304, 9), (474, 296, 0)], 2),
    ],
    [
        ([(560, 34, 12), (520, 40, 13), (492, 56, 9), (474, 78, 0)], 0),
        ([(512, 96, 16), (478, 106, 15), (456, 128, 9), (436, 122, 0)], 1),
        ([(500, 142, 15), (462, 158, 14), (438, 180, 9), (440, 200, 0)], 0),
        ([(494, 184, 14), (466, 206, 13), (440, 212, 9), (418, 196, 0)], 1),
        ([(494, 224, 14), (470, 246, 12), (460, 264, 8), (470, 286, 0)], 2),
        ([(512, 262, 14), (512, 300, 12), (520, 320, 8), (538, 332, 0)], 2),
    ],
]
# drawn folds: (line, half width at the start and at the end), seen on the left leg from in front, heights from the knee and the ankle
CREASES = [
    ([(-0.11, 0.13), (0.05, 0.045)], 0.013, 0.001),
    ([(0.12, 0.17), (-0.03, 0.085)], 0.012, 0.001),
    ([(0.10, -0.01), (-0.06, -0.055)], 0.012, 0.001),
    ([(-0.12, -0.05), (0.02, -0.10)], 0.011, 0.001),
    ([(-0.07, 0.38), (0.05, 0.26)], 0.014, 0.001),
    ([(0.20, 0.05), (0.13, -0.06)], 0.013, 0.001),
    ([(-0.21, 0.24), (-0.12, 0.10)], 0.013, 0.001),
]
WEAR = [([(-0.07, 0.075), (0.05, 0.045)], 0.010, 0.001), ([(0.08, 0.13), (-0.02, 0.09)], 0.010, 0.001), ([(-0.06, 0.27), (-0.03, 0.15)], 0.011, 0.001), ([(0.10, 0.25), (0.07, 0.17)], 0.010, 0.001)]


def head(fig, me):
    strokes = [(CHIN, "#e08a56"), *((o, "#8f4030") for o in NOSE), *((o, BROW) for o in BROWS), *((o, INK) for o in LASHES)]
    human.head(fig, me, SKIN, strokes, lip=LINE, hidden=human.covered(me, human.scalp(me, HAIRLINE, NAPE)[1]))
    human.eyes(fig, me, "#5a2f1c", "#e08a56")
    hair(fig, me, fig.pics)


def hair(fig, me, pics):
    face, scale = me.face, me.face.pose[3] * 1000
    skull, cap, middle, r = human.scalp(me, HAIRLINE, NAPE)
    zc = middle[2]
    # everything the artist drew: the picture's own outline, and each tone at its own height
    tones = ["hair", "hair2", "hair3"]
    pics.layer("hair", tones, [HULL], against=["face", "cloak", "linen"], shade=0)
    far, light = pics.cutout([HULL], tones, against=["face", "cloak", "linen"], low=["hair"])
    _, dark = pics.cutout([HULL], tones, against=["face", "cloak", "linen"], low=["hair3"])
    ahead = turn(face.pose[:3])[1]
    k = pics.scale / scale

    def drawn(q):
        at = face.project(q)
        x, z = pics.x(at[:, 0]), pics.z(at[:, 1])
        rim, deep = far(x, z) * k, (q - middle) @ ahead
        shell = skull(q) - (0.009 + 0.009 * light(x, z)) * np.sqrt(np.clip(rim / 0.022, 0, 1)) + 0.008 * dark(x, z)
        t = np.clip(rim / 0.020, 0, 1)
        sheet = np.abs(deep - 0.004 * np.sin(at[:, 1] / 23)) - 0.021 * np.sqrt(1 - (1 - t) ** 2)
        return np.maximum(smin(np.maximum(shell, -skull(q) - 0.03), sheet, 0.012), -rim - np.maximum(deep - 0.02, 0) * 0.35)

    m = Mass()
    x0, y0 = face.project(middle[None])[0]
    for k, a in enumerate((114, 137, 160, 180)):
        for s in (1, -1) if a < 178 else (1,):
            u = vec(math.sin(math.radians(a)) * s, -math.cos(math.radians(a)), 0)
            twist = np.cross((0, 0, 1), u) * (s if k % 2 else -s)
            deep = 1 + (r[1] / r[0] - 1) * u[1] ** 2 * 0.8  # the head is longer than it is wide
            for pts, tone in FLICKS[(k + (s < 0)) % 2]:
                pts = np.array(pts, float)
                line = curve(np.linspace(0, 1, len(pts)), pts)(np.linspace(0, 1, 26))
                t = np.linspace(0, 1, 26)
                out = (x0 - line[:, 0]) / scale * 0.86 * deep
                q = middle + u * out[:, None] + twist * (0.030 * t**1.5)[:, None]
                q[:, 2] = zc + (y0 - line[:, 1]) / scale * 0.96 - 0.012
                m.add(q, np.maximum(line[:, 2], 0) / scale * 1.35, 0.020, q - middle, tone)
    # the crown, seen only from above: from the whorl forwards over the drawn hair, then backwards
    human.crown(m, skull, middle, [(0, 1, 0.150), (34, 0, 0.150), (-34, 0, 0.150), (68, 1, 0.140), (-68, 1, 0.140), (96, 0, 0.130), (-96, 2, 0.130)])
    for a, tone, long in ((180, 0, 0.17), (150, 1, 0.16), (-150, 0, 0.16), (118, 0, 0.15), (-118, 1, 0.15), (165, 1, 0.12), (-165, 0, 0.12)):
        way = vec(math.sin(math.radians(a)), -math.cos(math.radians(a)), 0)
        root = on_surface(skull, middle, unit(way * 0.22 + vec(0, 0, 1)), 0.3)
        m.add(lay(skull, root, way, long, lift=0.022, flick=0.6, sweep=0.35 * np.sign(math.sin(math.radians(a)) + 0.1)), 0.026, 0.020, root - middle, tone, root=0.7, belly=0.4)
    lo, hi = middle - vec(0.14, 0.16, 0.20), middle + vec(0.14, 0.17, 0.17)
    v, f = surface(cap, lo, hi, 0.0045)
    front = surface(drawn, middle - vec(0.19, 0.17, 0.17), middle + vec(0.19, 0.12, 0.19), 0.0030)
    v, f = fuse(*m.mesh([(v, f), front]), 0.0021)
    v, f = largest_piece(v, f)
    v = smooth(v, f, 1)
    back = ByClump(m, [HAIR, HAIR2, HAIR3], (v, f), human.under_locks(middle, HAIR2, HAIR3), reach=0.008)
    seen = lambda q, n: edge(face.facing(n) - 0.34, 0.05) * edge(0.045 - (q - middle) @ ahead, 0.002)

    def picture(q, n, pc):
        return pc.colour("hair", "front", *face.project(q).T), np.zeros(len(q), np.float32), LIGHT["front"]

    paint = Over(back, (seen, picture))
    fig.add("hair", me.grown(v), f, lambda q, n, pc: paint(me.bare(q), n, pc), tris=3950, soften=3, bones="Head", density=1.1)


def neck_line(q, neck):
    """The shirt opening at an angle from the front: (height, distance from the neck, how far forward)."""
    ahead = np.clip(1 - np.abs(q) / 60, 0, 1)
    h = neck + 0.034 - 0.016 * np.clip(1 - np.abs(np.abs(q) - 90) / 60, 0, 1) - 0.120 * ahead**1.1
    return h, 0.071 - 0.018 * ahead, 0.050 * ahead**1.3


def clothes(fig, me, pics):
    p, j = me.p, me.j
    body = me.skin
    arms = me.share("UpperArm", *human.ARM_END)
    trunk = body[(arms < 0.35) & (me.share("UpperLeg", "LowerLeg", "Foot", "Toes") < 0.9)]
    waist = me.waist
    # tunic above the belt: follows the body, blouses a little over the belt
    z = p.v[:, 2]
    along = np.maximum(((p.v - j["LeftUpperArm"]) @ unit(j["LeftLowerArm"] - j["LeftUpperArm"])), 0) * (p.v[:, 0] > 0) + np.maximum(
        ((p.v - j["RightUpperArm"]) @ unit(j["RightLowerArm"] - j["RightUpperArm"])), 0
    ) * (p.v[:, 0] < 0)
    reach = 0.75 * np.linalg.norm(j["LeftLowerArm"] - j["LeftUpperArm"])
    arm = part_of(p, "UpperArm", "LowerArm", "Hand")
    neck = j["Neck"]
    turned = np.degrees(np.arcsin(np.clip(p.v[:, 0] / 0.062, -1, 1)))
    opening = neck_line(turned, neck[2])[0] + 0.007
    under = np.where(p.v[:, 1] < neck[1] + 0.01, opening, neck[2] + 0.030)
    keep = (part_of(p, "Chest", "Spine", "Hips", "Shoulder", "UpperArm", "Neck") > 0.4) & (z > waist - 0.035) & (z < under)
    keep |= (part_of(p, "Shoulder", "UpperArm", "Chest") > 0.8) & (np.abs(p.v[:, 0]) > 0.07) & (z > waist)
    keep &= (arm < 0.5) | (along < reach)
    puff = 0.020 + 0.022 * np.clip(1 - np.abs(z - waist - 0.075) / 0.07, 0, 1) - 0.012 * np.clip(1 - np.abs(z - waist + 0.01) / 0.03, 0, 1) + 0.012 * np.clip(along / reach, 0, 1) * (arm > 0.4)
    v, f, used = skin_cloth(p, keep, puff, 14)
    follow = Follow(v, used)
    front = [(560, 545), (478, 600), (405, 780), (395, 908), (560, 945), (812, 912), (795, 800), (775, 700), (690, 660), (640, 600)]
    pics.layer("tunic", ["tunic"], [front], against=["cloak", "gold", "linen", "leather"])
    at = lambda q, n, x, h: (x * 1.02, h)
    facing_us = lambda q, n: np.ones(len(q))
    cloth = FromPictures("tunic", at=at, where=facing_us)
    chest = lambda q, n: ((n[:, 1] < -0.15) & (np.abs(q[:, 0]) < 0.18)).astype(float)
    slip, notch = [(0.028, 1.350), (0.064, 1.350), (0.057, 1.262), (0.034, 1.258)], [(0.040, 1.350), (0.052, 1.350), (0.0455, 1.278)]
    placket = lambda q, n: (inside(slip, q[:, 0], q[:, 2], 0.0008) - inside(notch, q[:, 0], q[:, 2], 0.0008)) * (n[:, 1] < -0.2)
    behind = [([(x, waist + 0.01), (x * 0.55, waist + h)], 0.012, 0.001) for x, h in ((-0.14, 0.17), (-0.07, 0.11), (0.02, 0.20), (0.09, 0.12), (0.15, 0.19))]
    fig.add("tunic", v, f, Over(Folds(TUNIC, lambda q: (q[:, 0], q[:, 2]), behind), (chest, cloth), (placket, Flat(LINEN))), bones=follow, tris=2000)
    # linen band along the neck opening
    q = np.linspace(-180, 180, 37)[:-1]
    h, d, out = neck_line(q, neck[2])
    line = np.c_[np.sin(np.radians(q)) * d, neck[1] - np.cos(np.radians(q)) * d * 1.02 - out + 0.004, h]
    v, f = tube(line, (0.0055, 0.017), 6, up=(0, -0.45, 1), closed=True)
    fig.add("collar", v, f, Flat(LINEN), bones="body")
    # short sleeves end in a rolled linen cuff
    for side in ("Left", "Right"):
        a, b = j[side + "UpperArm"], j[side + "LowerArm"]
        part = body[(me.share(side + "UpperArm", side + "LowerArm") > 0.5)]
        t = np.array([0.66, 0.70, 0.74, 0.86, 0.98, 1.02, 0.99])
        path = a + (b - a) * t[:, None]
        path[-1] = a + (b - a) * 1.005
        v, f = wrap(part, path, np.array([0.010, 0.026, 0.031, 0.034, 0.034, 0.026, 0.006]), 22, wrinkle=lambda u, th: 0.003 * np.sin(3 * th + 5 * u))
        fig.add(f"cuff.{side[0]}", v, f, Flat(LINEN), bones=me.limb(*(side + n for n in ("UpperArm", *human.ARM_END))))
        human.hand(fig, me, side, Flat(SKIN))
    # belt, buckle and the skirt of the tunic
    hips = np.array([[0, 0.0, q] for q in (waist + 0.030, waist + 0.022, waist - 0.022, waist - 0.030)])
    hips[:, 1] = trunk[np.abs(trunk[:, 2] - waist) < 0.03][:, 1].mean()
    v, f = wrap(trunk, hips, [0.020, 0.029, 0.031, 0.022], 36, level=True)
    fig.add("belt", v, f, Flat(BELT), bones="body")
    ahead = v[np.argmin(np.abs(v[:, 0]) + (v[:, 1] > 0) * 9 + np.abs(v[:, 2] - waist) * 0.1)]
    v, f = buckle((-0.004, ahead[1] - 0.003, waist), 0.044, 0.036, 0.0105, 1.6)
    fig.add("buckle", v, f, Flat(GOLD), tris=420, bones="Hips", metal=1.0, rough=0.4)
    skirt(fig, me, pics, trunk, hips[0, 1])
    legs(fig, me, body)


def skirt(fig, me, pics, trunk, y):
    waist, drop = me.waist, 0.235
    zs = waist - 0.010 - drop * np.linspace(0, 1, 9)
    path = np.c_[np.zeros(9), np.full(9, y), zs]
    fold = lambda u, th: 0.014 * u * np.cos(5 * th + 0.6) + 0.006 * u * np.cos(9 * th)
    flare = 0.016 + np.array([0, 0.010, 0.018, 0.026, 0.034, 0.041, 0.048, 0.054, 0.058])
    v, f = wrap(trunk, path, flare, 44, level=True, wrinkle=fold, half=0.03)
    around = np.arange(44)
    g = np.concatenate([v.reshape(9, 44, 3), v.reshape(9, 44, 3)[:, :1]], 1).reshape(-1, 3)
    del around
    me.skirt = g.reshape(9, 45, 3)
    v, f = sheet_faces(me.skirt, (0, y, waist - 0.1))
    v, f, _ = thicken(v, f, 9, 45, 0.010)
    hem = lambda q: (0.17 * np.arctan2(q[:, 0], -(q[:, 1] - y)), waist - q[:, 2])
    pleats = [
        ([(x, 0.02), (x * 1.04 + 0.006, d)], 0.002, w)
        for x, d, w in (
            (-0.47, 0.23, 0.016),
            (-0.36, 0.17, 0.010),
            (-0.27, 0.23, 0.017),
            (-0.17, 0.15, 0.010),
            (-0.09, 0.23, 0.015),
            (0.03, 0.16, 0.010),
            (0.12, 0.23, 0.017),
            (0.22, 0.18, 0.011),
            (0.31, 0.23, 0.016),
            (0.42, 0.20, 0.012),
        )
    ]
    lining = lambda q, n: (((q - vec(0, y, 0)) * n)[:, :2].sum(1) < 0).astype(float)
    fig.add("skirt", v, f, Over(Folds(TUNIC, hem, pleats), (lining, Flat("#5e1d19"))), bones="Skirt")


def legs(fig, me, body):
    j = me.j
    for side, s in (("Left", 1), ("Right", -1)):
        knee, ankle = j[side + "LowerLeg"], j[side + "Foot"]
        part = body[(me.share(side + "UpperLeg", side + "LowerLeg", "Hips") > 0.5) & (body[:, 0] * s > -0.004)]
        low = human.leg_path(me, side)[1]
        path = human.leg_path(me, side, down=0.50)[0]  # they end inside the boots
        loose = np.interp(np.linspace(0, 1, 17), [0, 0.3, 0.6, 0.76, 0.88, 1], [0.012, 0.018, 0.024, 0.026, 0.014, 0.0])
        v, f = wrap(part, path, loose, 20, wrinkle=lambda u, th: 0.004 * np.sin(2 * th + 14 * u) * (u > 0.4))
        fig.add(f"trousers.{side[0]}", v, f, Folds(EARTH, human.round_limb(path, 0.085, knee[2], s), CREASES), bones="body")
        shaft = (0.049, 0.070)
        v, f = human.boots(me, side, low, wide=0.048, shaft=shaft)
        sole = lambda q, n: edge(0.0235 - q[:, 2], 0.001)
        fig.add(f"boot.{side[0]}", v, f, Over(Folds(BOOT, human.round_limb([ankle, ankle], 0.06, ankle[2], s), WEAR), (sole, Flat("#2c1913"))), tris=1100, bones="body")
        fig.add(f"turndown.{side[0]}", *human.turndown(me, side, low, shaft), Flat(CUFF), bones="body")


def cape(fig, me):
    p, j = me.p, me.j
    worn = np.concatenate([q.v + normals(q.v, q.f) * 0.016 for q in fig.parts if q.name.split(".")[0] in ("tunic", "skirt", "cuff", "belt")])
    body = me.skin
    lower = me.share(*human.ARM_END)
    room = body + normals(p.v, p.f)[: human.SKIN_POINTS] * 0.036  # for the tunic, the sleeves and the cuffs
    solid = room[(lower < 0.6) & (body[:, 2] < j["Neck"][2] + 0.012) & (me.share("Leg", "Foot", "Toes") < 0.5)]
    solid = np.concatenate([solid, worn[worn[:, 2] < j["Neck"][2] - 0.03]])
    c = np.array([0, solid[:, 1].mean(), 0])
    neck = j["Neck"][2]
    ring = lambda a: (
        np.interp(
            a,
            [-180, -120, -60, -28, 10, 32, 52, 75, 100, 140, 180],
            [neck + 0.050, neck + 0.042, neck + 0.010, neck - 0.080, neck - 0.105, neck - 0.080, neck - 0.030, neck + 0.022, neck + 0.038, neck + 0.045, neck + 0.050],
        ),
        np.interp(a, [-180, -120, -60, -28, 10, 32, 52, 75, 100, 140, 180], [0.088, 0.088, 0.102, 0.128, 0.140, 0.132, 0.118, 0.104, 0.095, 0.090, 0.088]),
    )
    low = curve(
        [-180, -150, -128, -112, -100, -88, -60, -36, -18, 10, 40, 66, 88, 100, 112, 128, 150, 180],
        [0.44, 0.44, 0.47, 0.60, 0.90, 1.16, 1.235, 1.262, 1.31, 1.27, 1.215, 1.150, 1.09, 0.88, 0.60, 0.47, 0.44, 0.44],
    )
    hem = lambda a: float(low(a)) * neck / 1.46
    fold = lambda a, d: (
        np.clip((d - 0.12) / 0.8, 0, 1) * (0.040 * math.cos(math.radians(a * 9)) + 0.10 * math.cos(math.radians(a)) * -0.55) + 0.006 * np.sin(d * 30 + a * 0.12) * np.clip(1 - d / 0.4, 0, 1)
    )
    rows, cols = 15, 53
    g = me.cloak = cloak(solid, ring, hem, 0.022, rows, cols, fold)
    v, f = sheet_faces(g, (0, c[1], neck - 0.25))
    v, f, inner = thicken(v, f, rows, cols, 0.009)
    inside_ = lambda q, n: (((q - c) * n)[:, :2].sum(1) < 0).astype(float)
    # folds as the artist draws them: a fan from the clasp over the shoulders, long ones down the back
    flat = lambda q: (np.arctan2(q[:, 0], -(q[:, 1] - c[1])) * 0.30, neck + 0.05 - q[:, 2])
    fan = [
        ([(x0, y0), ((x0 + x1) / 2 - 0.01, (y0 + y1) / 2 - 0.012), (x1, y1)], 0.002, w, 0.001)
        for x0, y0, x1, y1, w in (
            (-0.05, 0.13, -0.30, 0.34, 0.016),
            (-0.09, 0.13, -0.40, 0.27, 0.019),
            (-0.16, 0.12, -0.52, 0.20, 0.016),
            (-0.30, 0.10, -0.62, 0.13, 0.012),
            (0.05, 0.14, 0.24, 0.42, 0.015),
            (0.08, 0.13, 0.36, 0.37, 0.020),
            (0.13, 0.12, 0.47, 0.29, 0.019),
            (0.20, 0.12, 0.58, 0.20, 0.015),
            (0.34, 0.09, 0.66, 0.12, 0.011),
        )
    ]
    long = [
        ([(x, y), (x * 1.02, 1.2)], 0.001, w * 0.8, w)
        for x, y, w in (
            (-0.86, 0.34, 0.030),
            (-0.75, 0.58, 0.020),
            (-0.65, 0.28, 0.030),
            (-0.54, 0.50, 0.020),
            (-0.44, 0.40, 0.022),
            (0.92, 0.55, 0.020),
            (0.82, 0.30, 0.030),
            (0.71, 0.52, 0.021),
            (0.61, 0.36, 0.028),
            (0.50, 0.50, 0.020),
            (0.42, 0.56, 0.018),
        )
    ]
    fig.add("cloak", v, f, Over(Folds(GREY, flat, fan + long), (inside_, Flat(LINING))), bones="Cloak")
    fig.add("cloak_hem", *tube(g[-1] + vec(0, 0, 0.004), (0.0075, 0.013), 5, up=(0, 0, 1)), Flat(GOLD), bones="Cloak")
    fig.add("cloak_top", *tube(g[0], (0.0065, 0.0075), 5), Flat(GOLD), bones="Cloak")
    o = g[1, 0] + vec(0, -0.010, -0.004)
    n = unit(vec(-0.12, -1, 0.22))
    disc = lambda q: np.maximum(np.linalg.norm(np.cross(q - o, n), axis=1) - 0.031, np.abs((q - o) @ n) - 0.0065 - 0.004 * np.cos(np.linalg.norm(np.cross(q - o, n), axis=1) / 0.031 * 7))
    fig.add("clasp", *surface(disc, o - 0.045, o + 0.045, 0.0026), Flat(GOLD), tris=320, bones="UpperChest", metal=1.0, rough=0.4)


def build(folder):
    me = human.Human(MARKS, BODY, build=BUILD)
    pics = Pictures(folder, PAINTS, centre=602, ground=985 + 1250 * me.waist, scale=1250, views=("front",))
    fig = Figure(pics)
    head(fig, me)
    clothes(fig, me, pics)
    cape(fig, me)
    cloths = [
        human.curtain("Skirt", me.skirt, "Hips", [0, 45, 90, 135, 180, 225, 270, 315], 2, blend=0.20, quick=70),
        human.curtain("Cloak", me.cloak, "UpperChest", [20, 62, 104, 146, 186, 226, 262, 298], 3, blend=0.05, body=0.42),
    ]
    fig.rig = human.skeleton(me, cloths, stance=dict(belly=0.02))
    fig.notes = dict(face_miss=round(me.face.error, 2), face_view=me.face.view(me.grown))  # average miss of the traced points, face height = 160
    return fig

"""Human hero: open face, big swept hair, red tunic, short grey cloak with a gold lining.

There is only one drawing, cut off at the thighs and seen from below. The face is fitted to it, the
hair is traced on it, and the body comes from the shared base body. Legs, boots and back are guesses.
"""

import math

import numpy as np
from c3d import human
from c3d.dress import band, buckle, cloak, part_of, ribbon, rolled, sheet_faces, sheet_of_cloth, skin_cloth, wrap
from c3d.figure import Figure
from c3d.human import unit
from c3d.locks import Locks, Lying
from c3d.motion import about
from c3d.paint import LIGHT, Flat, Over, edge, inside
from c3d.pictures import Pictures, rgb
from c3d.rig import Follow
from c3d.sculpt import Relief, finer, folded, wedge
from c3d.shapes import curve, normals, smooth, surface, vec
from scipy.ndimage import gaussian_filter
from scipy.spatial import cKDTree

HEIGHT = 1.86
HELD = "sword"
STYLE = "dragonbane"  # its setting, see config/styles
SKIN, WARM, LINE, BROW, INK = "#f59b66", "#f08e5e", "#7f3823", "#6a4029", "#1f1210"
HAIR, HAIR2, HAIR3 = "#db9648", "#be7a34", "#834b27"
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
BODY = {
    "caucasian-male-young": 1,
    "male-young-averagemuscle-averageweight": 0.6,
    "male-young-maxmuscle-averageweight": 0.4,
    # what makes a young hero of a plain head: a firm chin and jaw, a low brow, a straight nose, quiet lips
    "chin-bones-incr": 0.4,
    "chin-prominent-incr": 0.3,
    "head-square": 0.2,
    "eyebrows-trans-forward": 0.12,
    "eyebrows-trans-down": 0.3,
    # slim in the waist, strong forearms and hands
    "measure-waist-circ-decr": 0.5,
    "torso-vshape-incr": 0.25,
    "lowerarm-muscle-incr": 0.8,
    "lowerarm-scale-horiz-incr": 0.2,
    "upperarm-muscle-incr": 0.3,
    "hand-scale-incr": 0.35,
    "hand-fingers-diameter-incr": 0.4,
    "nose-hump-incr": 0.25,
    "nose-greek-incr": 0.3,
    "mouth-lowerlip-volume-decr": 0.5,
    "mouth-upperlip-volume-decr": 0.4,
}
BUILD = {"Neck": (1.0, 1.0, 1.45)}
BIG = 1.17  # so that head and hair measure against chin to belt as they do in the drawing
MARKS = {
    "eye.outer.L": (661, 168.5),
    "eye.inner.L": (617, 176),
    "eye.upper.L": (640, 161),
    "eye.lower.L": (640, 177.5),
    "eye.outer.R": (530, 192),
    "eye.inner.R": (571, 184),
    "eye.upper.R": (554, 176),
    "eye.lower.R": (546, 194.5),
    "tip": (598, 212),
    "nose.base": (600, 233),
    "wing.L": (625, 221),
    "wing.R": (571, 226),
    "mouth.L": (651, 246),
    "mouth.R": (567, 261),
    "mouth": (609, 252),
    "lip": (611, 268),
    "ear.top.L": (717, 172),
    "ear.low.L": (705, 246),
    "ear.top.R": (487, 206),
    "ear.low.R": (516, 273),
}
JAW = [(521, 238), (527, 262), (531, 282), (535, 293), (541, 300), (550, 306), (565, 311.5), (580, 317), (590, 320.5), (596, 321)]
JAW += [(620, 317.5), (635, 315.5), (645, 313), (655, 307), (665, 300.5), (677, 291), (687, 281), (692, 273), (694, 245)]
BROWS = {
    "R": [(511, 180), (513, 170), (519, 159), (525, 155), (540, 153), (556, 151), (566, 153), (571, 158), (574.5, 162), (571, 165.5), (549, 167), (528, 167), (518, 171)],
    "L": [(600, 159), (602, 148), (606, 142), (611, 141), (625, 138), (640, 135), (648, 133), (656, 136), (666, 144), (673, 150.5), (664, 146.5), (652, 145), (640, 148), (620, 155), (607, 160)],
}
LASHES = {
    "R": [
        (521, 192),
        (528, 186),
        (534, 181),
        (542, 177),
        (551, 175.3),
        (560, 176),
        (566, 179.5),
        (572, 184.5),
        (565, 182.5),
        (558, 180.5),
        (550, 180),
        (542, 182),
        (536, 186),
        (532, 191),
        (527, 193.5),
    ],
    "L": [
        (616.5, 176.5),
        (621, 170),
        (624, 164.5),
        (633, 161.3),
        (643, 160.3),
        (651, 161.5),
        (659, 166),
        (669.5, 168.5),
        (662, 170),
        (657, 170.5),
        (654, 167.5),
        (647, 165),
        (638, 164.5),
        (630, 166.5),
        (624, 172),
    ],
}
NOSE = [[(581.5, 229), (583, 224.5), (588, 223), (592.5, 226.5), (595, 229.5), (589, 228.5)], [(605.5, 223.5), (609, 219.5), (615, 219), (618.5, 222.5), (616.5, 225.5), (611, 223)]]  # nostrils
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
# every lock the artist drew, from root to tip: (x, y, half width, millimetres above the skull), tone, how far behind the middle of the head
LOCKS = [
    # behind the ears and at the neck
    ([(500, 215, 9, -6), (478, 232, 13, 2), (463, 247, 9, 6), (467, 265, 0, 8)], 2, 0.034),
    ([(512, 235, 10, -6), (497, 262, 13, 0), (499, 284, 12, 4), (489, 294, 8, 6), (476, 284, 0, 8)], 2, 0.034),
    ([(520, 262, 10, -6), (513, 288, 11, 0), (518, 310, 10, 2), (531, 326, 0, 2)], 2, 0.034),
    ([(700, 215, 8, -6), (712, 233, 9, 1), (727, 242, 7, 5), (742, 235, 0, 8)], 2, 0.034),
    ([(700, 228, 9, -6), (714, 250, 9, 1), (722, 266, 7, 5), (721, 282, 0, 7)], 2, 0.034),
    ([(696, 235, 9, -6), (706, 268, 11, 0), (704, 290, 9, 2), (693, 308, 0, 2)], 2, 0.034),
    # his right side, from below to above
    ([(484, 165, 10, -4), (470, 192, 12, 4), (456, 212, 11, 8), (440, 222, 8, 9), (423, 214, 0, 10)], 1, None),
    ([(480, 135, 14, -3), (450, 158, 15, 5), (434, 178, 10, 9), (436, 203, 0, 10)], 1, None),
    ([(520, 66, 14, -3), (485, 98, 19, 4), (460, 120, 15, 8), (438, 142, 0, 8)], 1, None),
    ([(530, 60, 10, -2), (490, 76, 12, 6), (461, 79, 10, 10), (443, 98, 0, 12)], 0, None),
    ([(646, 74, 3, 0), (643, 52, 6, 6), (628, 37, 9, 10), (603, 27, 12, 13), (566, 25, 15, 14), (535, 42, 15, 13), (512, 56, 12, 12), (495, 55, 8, 13), (488, 46, 5, 14), (491, 32, 0, 16)], 0, None),
    ([(500, 100, 8, -2), (532, 104, 13, 2), (550, 97, 9, 1), (568, 92, 0, 0)], 2, None),
    ([(512, 88, 9, 0), (517, 114, 14, 6), (506, 138, 13, 10), (491, 160, 8, 12), (466, 174, 0, 13)], 0, None),
    (
        [(638, 80, 3, 2), (622, 50, 9, 8), (592, 50, 13, 14), (555, 66, 17, 17), (521, 78, 17, 18), (499, 101, 14, 18), (482, 126, 13, 17), (455, 146, 12, 17), (427, 148, 9, 17), (406, 163, 0, 17)],
        0,
        None,
    ),
    # over the forehead
    ([(640, 88, 2, 2), (633, 71, 4, 7), (617, 65, 5, 12), (599, 76, 8, 15), (589, 97, 9, 14), (588, 114, 6, 12), (593, 131, 0, 10)], 0, None),
    # his left side
    ([(664, 70, 9, -2), (662, 52, 9, 4), (655, 40, 6, 8), (644, 32, 0, 9)], 1, None),
    ([(670, 76, 10, 0), (683, 56, 10, 7), (679, 36, 8, 11), (660, 20, 0, 13)], 1, 0.034),
    ([(728, 140, 12, -3), (744, 162, 8, 3), (743, 182, 6, 4), (735, 197, 0, 3)], 1, None),
    ([(640, 89, 2, 2), (662, 76, 6, 8), (692, 79, 12, 13), (714, 99, 14, 14), (730, 120, 13, 15), (748, 123, 9, 16), (762, 107, 0, 17)], 0, None),
    ([(684, 108, 6, 6), (677, 134, 5, 9), (683, 153, 5, 9), (698, 169, 0, 8)], 0, None),
    ([(700, 94, 10, 0), (704, 124, 13, 6), (717, 146, 13, 12), (738, 150, 11, 15), (755, 154, 7, 16), (757, 174, 0, 18)], 0, None),
    ([(643, 89, 2, 4), (664, 80, 5, 10), (681, 94, 9, 13), (689, 118, 10, 14), (692, 140, 7, 13), (701, 157, 0, 12)], 0, None),
    # in front of the ears
    ([(500, 160, 9, 0), (506, 190, 9, 2), (513, 215, 5, 2), (520, 239, 0, 2)], 2, None),
    ([(692, 150, 8, 0), (697, 178, 7, 2), (694, 210, 0, 2)], 2, None),
]
# locks no picture shows. Round the sides and the back, the upper rows on top: where each lock starts (degrees
# round the head, 90 at his left), then the way it goes (degrees towards the back, millimetres up, half width,
# millimetres above the skull), then the tones to take turns with
ROWS = [
    ((108, 126, 144, 162, 180, -162, -144, -126, -108), [(0, -8, 14, -5), (6, -42, 21, 1), (4, -70, 16, 3), (-3, -92, 9, 6), (-13, -97, 0, 14)], (2, 2, 1)),
    ((106, 124, 143, 162, 180, -162, -143, -124, -106), [(0, 52, 14, -4), (8, 18, 25, 3), (8, -18, 22, 7), (-1, -46, 12, 10), (-14, -50, 0, 19)], (1, 1, 0)),
    ((92, 122, 150, 178, -154, -124, -94), [(8, 98, 9, -2), (8, 74, 22, 3), (11, 40, 28, 7), (7, 6, 18, 11), (-8, -8, 0, 19)], (0, 0, 1)),
]
SIDES = [
    ([(34, 100, 9, -2), (48, 82, 20, 2), (62, 52, 24, 5), (77, 24, 16, 8), (92, 10, 0, 14)], 1),
    ([(62, 102, 9, -2), (76, 80, 20, 3), (89, 48, 22, 6), (101, 20, 14, 9), (114, 8, 0, 15)], 1),
    ([(-34, 100, 9, -2), (-48, 82, 20, 2), (-62, 52, 24, 5), (-77, 24, 16, 8), (-92, 10, 0, 14)], 1),
    ([(-62, 102, 9, -2), (-76, 80, 20, 3), (-89, 48, 22, 6), (-101, 20, 14, 9), (-114, 8, 0, 15)], 1),
]
# on top, as seen from above, from the whorl forwards: (millimetres to his left, to the back, half width, above the skull), tone
TOP = [
    ([(-4, 62, 9, 0), (-38, 48, 23, 5), (-66, 28, 25, 7), (-88, 4, 14, 9), (-100, 2, 0, 14)], 1),
    ([(20, 60, 9, 0), (54, 38, 23, 5), (76, 10, 24, 7), (92, -16, 14, 9), (104, -16, 0, 15)], 1),
    ([(0, 56, 9, 1), (-22, 26, 24, 6), (-46, -4, 26, 8), (-74, -26, 15, 9), (-92, -28, 0, 12)], 1),
    ([(18, 54, 9, 1), (42, 18, 24, 6), (52, -22, 26, 7), (68, -50, 14, 7), (88, -52, 0, 11)], 0),
    ([(10, 52, 9, 2), (6, 12, 25, 8), (-6, -28, 26, 9), (-30, -56, 16, 8), (-54, -62, 0, 7)], 0),
    ([(16, 52, 8, 2), (28, 8, 20, 7), (26, -36, 20, 6), (20, -70, 12, 3), (24, -88, 0, -2)], 1),
]
# the dark side of every fold the artist drew, as picture points. Each becomes a real slope in the cloth.
CHEST_FOLDS = [
    [(497, 658), (470, 695), (420, 800), (412, 845), (455, 800), (490, 730), (500, 685)],
    [(560, 743), (520, 795), (473, 856), (530, 863), (545, 820)],
    [(524, 912), (570, 848), (590, 855), (608, 836), (640, 860), (657, 894), (610, 883), (575, 890)],
    [(765, 757), (730, 815), (688, 878), (740, 872), (757, 820)],
    [(390, 912), (455, 885), (478, 912), (500, 950), (440, 925)],
    [(525, 940), (605, 905), (680, 927), (690, 948), (610, 925), (560, 940)],
    [(685, 928), (725, 890), (785, 885), (815, 912), (755, 918), (700, 945)],
]
SKIRT_FOLDS = [
    ([(545, 1015), (533, 1092), (562, 1020)], 0.9),
    ([(603, 1030), (593, 1130), (634, 1033)], 0.9),
    ([(522, 1118), (485, 1250), (552, 1264), (541, 1150)], 0.8),
    ([(548, 1148), (570, 1240), (619, 1268), (590, 1210)], 0.8),
    ([(684, 1036), (680, 1315), (720, 1290), (716, 1226), (734, 1220), (706, 1032)], 1.4),
    ([(395, 1060), (348, 1300), (384, 1300), (424, 1060)], 1.4),
    ([(378, 1140), (306, 1212), (360, 1170)], 0.9),
    ([(800, 1090), (822, 1190), (860, 1165)], 0.9),
]
CLOAK_FOLDS = [
    [(383, 398), (432, 372), (455, 388), (484, 422), (440, 408)],
    [(322, 475), (355, 445), (400, 428), (512, 468), (512, 485), (420, 455), (370, 460)],
    [(395, 515), (440, 498), (512, 492), (520, 508), (440, 522)],
    [(230, 598), (260, 545), (355, 508), (340, 535), (290, 575)],
    [(588, 502), (660, 525), (750, 568), (700, 570), (640, 535)],
    [(745, 528), (825, 518), (810, 546)],
    [(735, 590), (800, 630), (905, 635), (945, 708), (890, 700), (800, 665), (765, 640)],
    [(893, 495), (892, 540), (830, 587), (858, 535)],
    [(808, 508), (825, 465), (845, 472)],
]
# folds no picture shows, in millimetres on the flattened cloth: the sharp end, the blunt end, the width
BACK_FOLDS = [(-120, 60, -40, 190, 34), (-60, 40, -20, 120, 26), (30, 45, 70, 170, 32), (110, 50, 95, 150, 26), (-95, 300, -60, 190, 30), (80, 310, 40, 210, 28), (0, 30, 40, 70, 22)]
SLEEVE_FOLDS = [
    (-60, 150, 20, 60, 26),
    (-10, 175, 60, 105, 24),
    (60, 160, 110, 70, 26),
    (110, 120, 170, 40, 24),
    (-120, 150, -70, 50, 26),
    (-175, 110, -130, 30, 22),
    (0, 70, 60, 25, 20),
    (-90, 60, -40, 20, 18),
]
TROUSER_FOLDS = [
    (-120, 120, 60, 40, 40), (130, 60, -40, -40, 34), (-90, -30, 70, -120, 34), (-90, 400, 60, 250, 46), (230, 150, 110, 0, 40), (-230, 280, -120, 90, 42), (245, 380, 150, 200, 44),
]  # fmt: skip
CUFF_FOLDS = [(-60, 85, -20, 15, 22), (15, 95, 60, 25, 24), (100, 90, 150, 10, 24), (-150, 95, -100, 20, 24), (-190, 60, -175, 5, 18), (60, 60, 95, -5, 16)]
BOOT_FOLDS = [(-70, 80, 40, 35, 24), (85, 130, -15, 85, 22), (-60, 270, -25, 150, 24), (100, 250, 65, 150, 22), (-130, 100, -80, 30, 20), (140, 60, 90, 0, 18)]
CAPE_FOLDS = [  # down the back and the sides: (degrees round, from, to: millimetres under the neck, width)
    # a few big ones from the shoulders, and shorter ones from the hem between them
    (118, 170, 1180, 78), (146, 90, 800, 66), (174, 210, 1200, 84), (-156, 100, 760, 62), (-132, 190, 1180, 78),
    (129, 690, 1190, 42), (160, 560, 1100, 44), (-170, 660, 1200, 48), (-145, 600, 1160, 50), (98, 460, 1160, 56), (-112, 470, 1140, 54), (-90, 330, 1160, 50),
]  # fmt: skip


def clay(me):
    """The planes of the face, in millimetres from the point between the eyes: beside it, behind it, above it."""
    k = me.clay()
    jaw = [(0, -7, -100), (17, -3, -100), (31, 13, -95), (42, 32, -90), (49, 50, -87), (55, 68, -81), (59, 83, -72), (62, 90, -58)]
    k.plane((34, 1, -44), (0.42, -0.90, 0.02), (20, 14, 24), 0.75, 0.7)  # front of the cheek
    k.plane((44, 24, -66), (0.87, -0.42, -0.20), (30, 34, 34), 0.6, 0.6)  # side of the face
    k.plane((0, -9, -90), (0, -0.97, -0.22), (19, 10, 13), 0.6, 0.6)  # chin
    k.plane((0, -8, 44), (0, -0.97, 0.24), (34, 16, 24), 0.6, 0.7)  # forehead
    k.ridge(jaw, 13, [1.0, 1.6, 2.0, 2.4, 2.6, 2.4, 1.4, 0], out=(0.62, -0.25, -0.55))
    k.plane((24, 28, -106), (0.10, -0.05, -0.99), (34, 34, 12), 0.6, 0.5)  # under the jaw
    k.ridge([(5, -19, 11), (18, -17, 14), (34, -11, 17), (48, 3, 13)], 11, [1.6, 2.6, 2.4, 1.0], out=(0.1, -0.95, -0.25))  # brow
    k.push((15, -3, 5), (7, 8, 7), (0, 2.6, 0)).push((49, 8, 2), (9, 9, 8), (0, 1.2, 0))  # corners of the eye sockets
    k.plane((9, -16, -8), (0.78, -0.62, 0.05), (8, 11, 15), 0.5, 0.6)  # side of the nose
    k.ridge([(5.2, -17, 4), (5.4, -23, -9), (6.2, -28, -20)], 4.5, [0.5, 1.0, 0.6], out=(0.6, -0.8, 0), sharp=0.8)
    k.plane((0, -25, -38.5), (0, -0.50, -0.87), (16, 13, 8), 0.6, 0.5)  # under the nose
    k.push((33, -1, -54), (8, 8, 8), (0, 0.8, 0.3)).push((0, -8, -77), (15, 8, 6), (0, 2.6, 0))  # corners of the mouth, under the lip
    spots = [((58, 46, -5), (16, 28, 60)), ((60, 70, -60), (14, 24, 26))]
    return lambda v, f: k(k.iron(v, f, spots), f)


def throat(q):
    """The shadow the chin casts on the neck, as drawn: it follows the jaw and ends in a point on the throat."""
    x, y, z = np.abs(q[:, 0]), q[:, 1], q[:, 2]
    jaw = np.minimum(np.interp(x, [0, 17, 31, 42, 49, 55, 59, 62], [-101, -101, -96, -91, -88, -82, -73, -59]), np.interp(y, [13, 32, 50, 68, 83, 90], [-59, -80, -84, -80, -72, -62]))
    low = -138 + 50 * np.clip(x / 58, 0, 1)
    low = np.maximum(low, jaw - 46 * np.clip(1 - (y - 20) / 68, 0, 1))  # thinner and thinner towards the ear
    return edge(jaw - z, 0.8) * edge(z - low, 0.8)


def under_band(p, neck, over=0.007):
    """Height of the tunic's edge under the linen band, for every point of the body."""
    turned = np.degrees(np.arcsin(np.clip(p.v[:, 0] / 0.062, -1, 1)))
    return np.where(p.v[:, 1] < neck[1] + 0.01, neck_line(turned, neck[2])[0] + over, neck[2] + 0.030)


def head(fig, me):
    warm = lambda q, n: edge(1 - np.hypot(q[:, 0] / 60, (q[:, 2] + 22 + 0.0040 * q[:, 0] ** 2) / 18), 0.10) * (q[:, 1] < 40)
    hollow = human.ear_hollows(me)
    ears = [(lambda q, n, a=a: edge(hollow(q) - a, 0.4) * (np.abs(q[:, 0]) > 55), c) for a, c in ((3.0, "#c9633c"), (6.5, "#8a3b26"))]
    strokes = [(warm, WARM), *((o, "#6b2f22") for o in NOSE), *ears]
    hidden = human.covered(me, human.scalp(me, HAIRLINE, NAPE)[1]) | (me.p.v[:, 2] < under_band(me.p, me.j["Neck"]) - 0.030)
    human.head(fig, me, SKIN, strokes, lip=LINE, hidden=hidden, clay=clay(me), calm=0.3, tris=7600, curl=0.0030, throat=throat)
    human.eyes(fig, me, "#34201a", "#e08a56", gloss=False)
    for side in "LR":
        human.on_face(fig, me, f"brow.{side}", BROWS[side], BROW, 0.0020, lift=0.0008, tris=180, occlude=0.2)
        human.on_face(fig, me, f"lash.{side}", LASHES[side], INK, 0.0010, tris=180, eyes=True)


def hair(fig, me, pics):
    skull, cap, middle, r = human.scalp(me, HAIRLINE, NAPE, lift=(0.022, 0.016, 0.028), rise=0.8, deep=0.080)
    v, f = surface(cap, middle - vec(0.14, 0.16, 0.20), middle + vec(0.14, 0.17, 0.17), 0.005)
    fig.add("cap", me.grown(smooth(v, f, 2)), f, Flat(HAIR3), tris=400, bones="Head", density=0.7)
    m, rest = Locks(around=8, along=9), Locks(around=6, along=7)  # the traced locks finer than those no picture shows
    for angles, line, tones in ROWS:
        for i, a in enumerate(angles):
            way = [(a + b * np.sign(a) * (1 if i % 3 else 1.5), up - (0 if i % 2 else 7), h, o) for b, up, h, o in line]
            rest.round(skull, middle + vec(0, 0.025, 0), way, tones[i % len(tones)])
    for line, tone in SIDES:
        rest.round(skull, middle + vec(0, 0.025, 0), line, tone)
    for line, tone in TOP:
        m.over(skull, middle, line, tone)
    for line, tone, back in LOCKS:
        m.drawn(me.face, skull, middle, [(x, y, h * 1.12, o * 0.6) for x, y, h, o in line], tone, back=back)
    tones = np.array([rgb(c) for c in (HAIR, HAIR2, HAIR3)], np.float32)
    under = np.array([rgb(c) for c in ("#955a2a", "#6d4023", "#5a3520")], np.float32)

    made = [(name, me.grown(v), f, n, marks) for name, (v, f, n, marks) in (("hair", m.mesh()), ("hair_back", rest.mesh()))]
    start = np.cumsum([0] + [len(v) for _, v, *_ in made])
    over = Lying(np.concatenate([v for _, v, *_ in made]), np.concatenate([f + k for k, (_, _, f, *_) in zip(start, made)]), me.grown(middle))

    def paint(q, n, pc, k):
        t = np.clip(np.round(k[:, 3]), 0, 2).astype(int)
        low = np.maximum(edge(0.22 - k[:, 2], 0.05), over(q))[:, None]  # the undersides, and where another lock lies on top
        return tones[t] * (1 - low) + under[t] * low, np.zeros(len(q), np.float32), LIGHT["front"]

    for name, v, f, n, marks in made:
        fig.add(name, v, f, paint, normal=n, marks=marks, bones="Head", density=1.1)


def neck_line(q, neck):
    """The shirt opening at an angle from the front: (height, distance from the neck, how far forward)."""
    ahead = np.clip(1 - np.abs(q) / 60, 0, 1)
    h = neck + 0.034 - 0.016 * np.clip(1 - np.abs(np.abs(q) - 90) / 60, 0, 1) - 0.120 * ahead**1.1
    return h, 0.071 - 0.018 * ahead, 0.050 * ahead**1.3


def drawn_relief(pics, shapes, **k):
    """Folds traced from the front picture, on the chart (to the viewer's right, up) in metres."""
    metres = lambda q: np.c_[pics.x(np.array(q, float)[:, 0]), pics.z(np.array(q, float)[:, 1])]
    return Relief([(metres(q[0]), q[1]) if isinstance(q, tuple) else metres(q) for q in shapes], **k)


def clothes(fig, me, pics):
    p, j = me.p, me.j
    body = me.skin
    arms = me.share("UpperArm", *human.ARM_END)
    trunk = body[(arms < 0.35) & (me.share("UpperLeg", "LowerLeg", "Foot", "Toes") < 0.9)]
    waist = me.waist
    # tunic above the belt: follows the body and blouses over the belt; loose sleeves down to the cuffs
    z = p.v[:, 2]
    limb = {s: j[s + "LowerArm"] - j[s + "UpperArm"] for s in ("Left", "Right")}
    along = sum(np.maximum((p.v - j[s + "UpperArm"]) @ unit(limb[s]), 0) * (p.v[:, 0] * k > 0) for s, k in (("Left", 1), ("Right", -1)))
    long = np.linalg.norm(limb["Left"])
    arm = part_of(p, "UpperArm", "LowerArm", "Hand")
    neck = j["Neck"]
    under = under_band(p, neck, 0.017)
    keep = (part_of(p, "Chest", "Spine", "Hips", "Shoulder", "UpperArm", "Neck") > 0.4) & (z > waist - 0.035) & (z < under)
    keep |= (part_of(p, "Shoulder", "UpperArm", "LowerArm", "Chest") > 0.8) & (np.abs(p.v[:, 0]) > 0.07) & (z > waist)
    keep &= (arm < 0.5) | (along < 0.86 * long)
    bump = lambda x, at, wide: np.clip(1 - np.abs(x - at) / wide, 0, 1)
    puff = 0.016 + 0.030 * bump(z, waist + 0.060, 0.07) - 0.012 * bump(z, waist - 0.01, 0.03) + (0.022 * bump(along / long, 0.52, 0.24) - 0.008 * bump(along / long, 0.86, 0.12)) * (arm > 0.4)
    puff = 0.005 + (puff - 0.005) * np.where(np.abs(p.v[:, 0]) < 0.11, np.clip((under - z - 0.012) / 0.05, 0, 1), 1)  # flat under the linen band
    v, f, used = skin_cloth(p, keep, puff, 14)
    v, f = finer(v, f)
    front = lambda q, n: np.clip(-n[:, 1] * 3 - 0.3, 0, 1) * (np.abs(q[:, 0]) < 0.19)
    behind = lambda q, n: np.clip(n[:, 1] * 3 - 0.3, 0, 1) * (np.abs(q[:, 0]) < 0.19)
    layers = [(lambda q: (q[:, 0], q[:, 2]), drawn_relief(pics, CHEST_FOLDS, steep=0.9), front), (lambda q: (-q[:, 0], q[:, 2] - waist), Relief([wedge(*w) for w in BACK_FOLDS], steep=0.9), behind)]
    for side, s in (("Left", 1), ("Right", -1)):
        a, way = j[side + "LowerArm"], unit(-limb[side])
        ahead = unit(vec(0, -1, 0) + way * way[1])
        out = np.cross(way, ahead) * -1
        chart = lambda q, a=a, way=way, ahead=ahead, out=out, s=s: (0.065 * np.arctan2((q - a) @ out * s, (q - a) @ ahead), (q - a) @ way)
        on = lambda q, n, a=a, way=way, s=s: ((q[:, 0] * s > 0.17) & ((q - a) @ way > 0.03)) * np.clip(((q - a) @ way - 0.03) / 0.03, 0, 1) * np.clip((np.abs(q[:, 0]) - 0.17) / 0.03, 0, 1)
        layers.append((chart, Relief([wedge(*w) for w in SLEEVE_FOLDS], steep=0.9, reach=0.05, most=0.012), on))
    v, light = folded(v, f, *layers)
    slip, notch = [(0.028, 1.350), (0.064, 1.350), (0.057, 1.262), (0.034, 1.258)], [(0.040, 1.350), (0.052, 1.350), (0.0455, 1.278)]
    placket = lambda q, n: (inside(slip, q[:, 0], q[:, 2], 0.0008) - inside(notch, q[:, 0], q[:, 2], 0.0008)) * (n[:, 1] < -0.2)
    armpit = np.minimum(*(np.linalg.norm(v - j[side + "UpperArm"] + vec(0, 0, 0.07), axis=1) for side in ("Left", "Right")))
    spare = 0.35 * np.clip((0.12 - armpit) / 0.03, 0, 1)  # the cloth that stretches when he lifts an arm keeps more points
    fig.add("tunic", v, f, Over(Flat(TUNIC), (placket, Flat(LINEN))), bones=Follow(p.v[used], used), tris=2600, light=light, spare=spare)
    # linen band along the neck opening, with the drawn corners
    q = np.array([-180, -150, -120, -90, -66, -44, -24, 0, 24, 44, 66, 90, 120, 150], float)
    h, d, out = neck_line(q, neck[2])
    line = np.c_[np.sin(np.radians(q)) * d, neck[1] - np.cos(np.radians(q)) * d * 1.02 - out - 0.003, h + 0.004]
    lean = np.c_[np.sin(np.radians(q)) * 0.45, -np.cos(np.radians(q)) * 0.45, np.ones(len(q))]
    v, f = ribbon(line, lean, 0.034, 0.007)
    fig.add("collar", v, f, Flat(LINEN), bones="body", sharp=30)
    # the sleeves end in a rolled linen cuff at the elbow
    for side, s in (("Left", 1), ("Right", -1)):
        a, b, c = j[side + "UpperArm"], j[side + "LowerArm"], j[side + "Hand"]
        part = body[(me.share(side + "UpperArm", side + "LowerArm") > 0.5)]
        a, b = a + (b - a) * 0.76, b + (c - b) * 0.10
        v, f = rolled(part, a, b, [(0.14, 0.008), (0.0, 0.026), (0.02, 0.036), (0.22, 0.041), (0.55, 0.036), (0.92, 0.036), (1.0, 0.027), (0.97, 0.012), (0.85, 0.002)])
        way = unit(a - b)
        ahead = unit(vec(0, -1, 0) + way * way[1])
        over = np.cross(way, ahead) * -1
        chart = lambda q, b=b, way=way, ahead=ahead, over=over, s=s: (0.07 * np.arctan2((q - b) @ over * s, (q - b) @ ahead), (q - b) @ way)
        v, f = finer(v, f, 2)
        v, light = folded(v, f, (chart, Relief([wedge(*w) for w in CUFF_FOLDS], steep=0.8, reach=0.03, most=0.007), None))
        fig.add(f"cuff.{side[0]}", v, f, Flat(LINEN), bones=me.limb(*(side + n for n in ("UpperArm", *human.ARM_END))), tris=320, light=light)
        human.hand(fig, me, side, Flat(SKIN), start=1.0, tris=900)
    # belt, buckle and the skirt of the tunic
    hips = np.array([[0, 0.0, q] for q in (waist + 0.030, waist + 0.022, waist - 0.022, waist - 0.030)])
    hips[:, 1] = trunk[np.abs(trunk[:, 2] - waist) < 0.03][:, 1].mean()
    v, f = wrap(trunk, hips, [0.016, 0.024, 0.026, 0.018], 36, level=True)
    round_ = lambda q: 0.15 * np.arctan2(q[:, 0], -(q[:, 1] - hips[0, 1]))
    zigzag = lambda q, n: edge(0.0045 - np.abs((round_(q) + 0.045) % 0.09 - 0.045 - 0.9 * (np.abs(q[:, 2] - waist) - 0.010)), 0.0008) * edge(0.0185 - np.abs(q[:, 2] - waist), 0.001)
    fig.add("belt", v, f, Over(Flat(BELT), (zigzag, Flat("#8a5240"))), bones="body")
    ahead = v[np.argmin(np.abs(v[:, 0]) + (v[:, 1] > 0) * 9 + np.abs(v[:, 2] - waist) * 0.1)]
    v, f = buckle((-0.004, ahead[1] - 0.003, waist), 0.044, 0.036, 0.0105, 1.6)
    fig.add("buckle", v, f, Flat(GOLD), tris=300, bones="Hips", metal=1.0, rough=0.4)
    skirt(fig, me, pics, trunk, hips[0, 1])
    legs(fig, me, body)


def skirt(fig, me, pics, trunk, y):
    waist, drop, rows, cols = me.waist, 0.225, 45, 181
    t = np.linspace(0, 1, rows)
    path = np.c_[np.zeros(rows), np.full(rows, y), waist - 0.010 - drop * t]
    v, f = wrap(trunk, path, 0.012 + 0.004 * t, cols - 1, level=True, half=0.03)
    g = v.reshape(rows, cols - 1, 3)
    # an even flare, as wide at the hem as in the drawing, and wider only where the hips need it
    d = g - vec(0, y, 0)
    far = np.hypot(d[..., 0], d[..., 1])
    wave = 0.010 * np.cos(5 * np.arctan2(d[..., 0], -d[..., 1]) + 0.6)
    straight = np.maximum(far[:1] + 0.072 * t[:, None], far) + wave * t[:, None]
    g = np.stack([d[..., 0] * straight / far, y + d[..., 1] * straight / far, g[..., 2]], 2)
    g[1:] = gaussian_filter(gaussian_filter(g, (5, 0, 0), mode="nearest"), (0, 2.5, 0), mode="wrap")[1:]  # the belt line stays
    g = np.concatenate([g, g[:, :1]], 1)
    v, f = sheet_faces(g, (0, y, waist - 0.1))
    round_ = lambda q: 0.20 * np.arctan2(-q[:, 0], q[:, 1] - y)
    behind = [((x, -25, x * 1.1 + 8, -215, w), how) for x, w, how in ((-150, 34, 0.9), (-75, 28, 0.9), (-10, 40, 1.3), (70, 30, 0.9), (150, 34, 1.0))]
    v, light = folded(
        v,
        f,
        (lambda q: (q[:, 0], q[:, 2]), drawn_relief(pics, SKIRT_FOLDS, most=0.028, least=0.007), lambda q, n: np.clip(-n[:, 1] * 3 - 0.2, 0, 1)),
        (lambda q: (round_(q), q[:, 2] - waist), Relief([(wedge(*w), how) for w, how in behind], most=0.028, least=0.007), lambda q, n: np.clip(n[:, 1] * 3 - 0.2, 0, 1)),
    )
    v.reshape(rows, cols, 3)[:, -1] = v.reshape(rows, cols, 3)[:, 0]
    g = v.reshape(rows, cols, 3)
    me.skirt = g[::5, ::4]
    sheet_of_cloth(fig, "skirt", g, (8, 61), (3, 61), 0.014, Flat(TUNIC), Flat("#5e1d19"), (0, y, waist - 0.1), light, bones="Skirt")
    fig.add("skirt_hem", *band(g[::-1], 0.007, 3, lift=0.0015, thick=0.012), Flat(TUNIC), bones="Skirt")


def legs(fig, me, body):
    j = me.j
    for side, s in (("Left", 1), ("Right", -1)):
        knee, ankle = j[side + "LowerLeg"], j[side + "Foot"]
        part = body[(me.share(side + "UpperLeg", side + "LowerLeg", "Hips") > 0.5) & (body[:, 0] * s > -0.004)]
        low = human.leg_path(me, side)[1]
        path = human.leg_path(me, side, down=0.50, rows=120)[0]  # they end inside the boots
        loose = np.interp(np.linspace(0, 1, 120), [0, 0.3, 0.6, 0.76, 0.88, 1], [0.012, 0.018, 0.024, 0.028, 0.016, 0.0])
        v, f = wrap(part, path, loose, 90)
        v = gaussian_filter(v.reshape(120, 90, 3), (5, 0, 0), mode="nearest")
        v = gaussian_filter(v, (0, 3, 0), mode="wrap").reshape(-1, 3)
        v, light = folded(v, f, (human.round_limb(path, 0.085, knee[2], s), Relief([wedge(*w) for w in TROUSER_FOLDS], steep=0.8, most=0.014), None))
        fig.add(f"trousers.{side[0]}", v, f, Flat(EARTH), bones="body", tris=760, light=light)
        shaft = (0.049, 0.070)
        v, f = human.boots(me, side, low, wide=0.048, shaft=shaft, worn=0.0, plump=1.0)
        sole = lambda q, n: edge(0.0235 - q[:, 2], 0.001)
        v, light = folded(
            v, f, (human.round_limb([ankle, ankle], 0.06, ankle[2], s), Relief([wedge(*w) for w in BOOT_FOLDS], steep=0.7, reach=0.04, most=0.008), lambda q, n: np.clip((q[:, 2] - 0.05) / 0.03, 0, 1))
        )
        fig.add(f"boot.{side[0]}", v, f, Over(Flat(BOOT), (sole, Flat("#2c1913"))), tris=860, bones="body", light=light)
        fig.add(f"turndown.{side[0]}", *human.turndown(me, side, low, shaft), Flat(CUFF), bones="body", sharp=30)


def cape(fig, me, pics):
    p, j = me.p, me.j
    off = lambda n: n * (0.016 + 0.018 * np.clip(n[:, 1] * 2, 0, 1))[:, None]  # more room behind, where he bends and twists
    worn = np.concatenate([q.v + off(normals(q.v, q.f)) for q in fig.parts if q.name.split(".")[0] in ("tunic", "skirt", "cuff", "belt")])
    body = me.skin
    lower = me.share(*human.ARM_END)
    room = body + normals(p.v, p.f)[: human.SKIN_POINTS] * 0.030  # for the tunic, the sleeves and the cuffs
    solid = room[(lower < 0.6) & (body[:, 2] < j["Neck"][2] + 0.012) & (me.share("Leg", "Foot", "Toes") < 0.5)]
    # room for the sleeves as well when the arms hang down or reach forward, not only as they are modelled
    swung = []
    for side, s in (("Left", 1), ("Right", -1)):
        a, b = j[side + "UpperArm"], j[side + "LowerArm"]
        t = (worn - a) @ unit(b - a) / np.linalg.norm(b - a)
        near = worn[(t > 0.2) & (t < 1.1) & (worn[:, 0] * s > np.abs(a[0]))]
        for ahead, inward in ((-14, 8), (-24, 0)):
            swung.append((near - a) @ (about(vec(1, 0, 0), ahead) @ about(vec(0, 1, 0), inward * s)).T + a)
    solid = np.concatenate([solid, worn[worn[:, 2] < j["Neck"][2] - 0.03], *swung])
    c = np.array([0, solid[:, 1].mean(), 0])
    neck = j["Neck"][2]
    # neckline and front edge where the drawing has them: the clasp sits on his right, close under the collar;
    # on his left the edge runs level to the shoulder and rises there with its gold trim
    up = lambda *y: [float(pics.z(q)) for q in y]
    clasp = -16
    turn = [-180, -130, -90, -56, -34, clasp, 6, 38, 56, 70, 100, 140, 180]
    high = [neck + 0.050, neck + 0.050, *up(362, 372, 398, 480, 497, 503, 455, 408), neck + 0.040, neck + 0.046, neck + 0.050]
    wide = [0.090, 0.092, 0.100, 0.108, 0.124, 0.146, 0.150, 0.166, 0.170, 0.168, 0.108, 0.092, 0.090]
    ring = lambda a: (np.interp(a, turn, high), np.interp(a, turn, wide))
    across = lambda a: math.sin(math.radians(a)) / math.hypot(math.sin(math.radians(a)) / 0.31, math.cos(math.radians(a)) / 0.17)
    edge_x = np.array([pics.x(q) * 0.86 for q in (160, 200, 365, 440, 500, 552, 600, 640, 700, 760, 830, 900, 975, 1050, 1105)])
    edge_z = np.array(up(695, 630, 610, 597, 560, 522, 555, 595, 650, 695, 730, 743, 750, 785, 820))
    back = curve([80, 90, 100, 112, 126, 145, 180], [1, 0.90, 0.62, 0.30, 0.08, 0, 0])

    def hem(a):
        k, low = float(back(np.clip(abs(a), 80, 180))), 0.44 * neck / 1.46
        return low + (np.interp(across(a), edge_x, edge_z) - low) * k

    fold = lambda a, d: (
        np.clip((d - 0.12) / 0.8, 0, 1) * (0.040 * math.cos(math.radians(a * 9)) + 0.10 * math.cos(math.radians(a)) * -0.55) + 0.006 * np.sin(d * 30 + a * 0.12) * np.clip(1 - d / 0.4, 0, 1)
    )
    rows, cols = 57, 241
    g = cloak(solid, ring, hem, 0.016, rows, cols, fold, slope=1.7, clasp=clasp)
    soft = gaussian_filter(gaussian_filter(g[:, :-1], (3, 0, 0), mode="nearest"), (0, 2.5, 0), mode="wrap")
    soft = np.concatenate([soft, soft[:, :1]], 1)
    k = np.clip(np.linalg.norm(g - g[-1:], axis=2) / 0.10, 0, 1) * np.clip(np.linalg.norm(g - g[:1], axis=2) / 0.03, 0, 1)
    g += (soft + unit(soft - vec(0, 1, 0) * c[1] - soft * vec(0, 0, 1)) * 0.004 - g) * k[..., None]
    v, f = sheet_faces(g, (0, c[1], neck - 0.25))
    # the drawn folds lie where the front of the cloak shows them; the long ones down the back are made up
    flat = lambda q: (np.arctan2(q[:, 0], -(q[:, 1] - c[1])) * 0.30, q[:, 2] - neck)
    n = normals(v, f)
    ahead = np.flatnonzero(v[:, 1] < c[1] - 0.02)
    see, u = cKDTree(v[ahead][:, [0, 2]]), np.c_[flat(v[ahead])]
    moved = lambda q: u[see.query(np.c_[pics.x(np.array(q, float)[:, 0]) * 1.12, pics.z(np.array(q, float)[:, 1])], 3)[1]].mean(1)
    down = [wedge(math.radians(a) * 300, -y0, math.radians(a) * 300, -y1, w * 1.3) for a, y0, y1, w in CAPE_FOLDS]
    v, light = folded(v, f, (flat, Relief([(moved(q), 0.9) for q in CLOAK_FOLDS] + [(q, 0.9) for q in down], reach=0.09, most=0.035, least=0.012), None))
    g = v.reshape(rows, cols, 3)
    me.cloak = g[::4, ::4]
    sheet_of_cloth(fig, "cloak", g, (12, 61), (12, 61), 0.010, Flat(GREY), Flat(LINING), (0, c[1], neck - 0.25), light, bones="Cloak")
    fig.add("cloak_hem", *band(g[::-1], 0.018, 4), Flat(GOLD), bones="Cloak", sharp=40)
    split = int((40 - clasp) / 360 * (cols - 1) / 4) * 4  # from here on the trim shows, round the neck to his right
    last = int((230 - clasp) / 360 * (cols - 1) / 4) * 4
    for part, cut, paint in (("", slice(split, last + 1), GOLD), ("_front", slice(0, split + 1), GREY), ("_side", slice(last, cols), GREY)):
        fig.add("cloak_top" + part, *band(g[:, cut], 0.014, 4), Flat(paint), bones="Cloak", sharp=40)
    o = g[1, 0] + vec(0, -0.010, -0.004)
    n = unit(vec(-0.12, -1, 0.22))
    disc = lambda q: np.maximum(np.linalg.norm(np.cross(q - o, n), axis=1) - 0.031, np.abs((q - o) @ n) - 0.0065 - 0.004 * np.cos(np.linalg.norm(np.cross(q - o, n), axis=1) / 0.031 * 7))
    fig.add("clasp", *surface(disc, o - 0.045, o + 0.045, 0.0026), Flat(GOLD), tris=240, bones="UpperChest", metal=1.0, rough=0.4)


def build(folder):
    me = human.Human(MARKS, BODY, big=BIG, build=BUILD, traced=(JAW, 12, 1.42))
    pics = Pictures(folder, PAINTS, centre=602, ground=985 + 1250 * me.waist, scale=1250, views=("front",))
    fig = Figure(pics)
    head(fig, me)
    hair(fig, me, pics)
    clothes(fig, me, pics)
    cape(fig, me, pics)
    cloths = [
        human.curtain("Skirt", me.skirt, "Hips", [16, 45, 75, 112, 156, 204, 248, 285, 315, 344], 2, blend=0.14, quick=70, stray=(70, 85), room=(0.075, 0.005)),
        human.curtain("Cloak", me.cloak, "UpperChest", [20, 62, 104, 146, 186, 226, 262, 298], 3, blend=0.05, body=(0.52, 0.45), room=0.05, arms=(1.0, 0.15)),
    ]
    fig.rig = human.skeleton(me, cloths, stance=dict(belly=0.02))
    fig.notes = dict(face_miss=round(me.face.error, 2), face_view=me.face.view(me.grown))  # average miss of the traced points, face height = 160
    return fig

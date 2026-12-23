"""Wolfkin: tall, lean, calm. Built from a front and a back picture plus the portrait for the muzzle."""

import math

import numpy as np
from c3d.clumps import Mass, blown_up, on_surface, shingles, unit
from c3d.figure import Figure, fuse
from c3d.paint import ByClump, Flat, FromPictures, Over, edge, inside
from c3d.pictures import Pictures
from c3d.rig import FINGERS, Curtain, Rig, mirrored
from c3d.shapes import capsule, chain, curve, ellipsoid, facing, grid_faces, largest_piece, loft, rot, smax, smin, smooth, surface, thicken, tube, vec
from scipy import ndimage as nd
from scipy.spatial import cKDTree

HEIGHT = 1.80  # metres, to the tips of the ears
HELD = "spear"
STYLE = "dragonbane"  # its setting, see config/styles
WEAPON = "two_hand"
GROUND = 1523
FUR, FUR2, LIGHT, CREAM = "#766a6e", "#655a5f", "#8a7b79", "#d5bda9"
COAT, LINING, GOLD, INK = "#57352d", "#33211f", "#d08f3e", "#231819"
TRUNK = ["Hips", "Spine", "Chest", "UpperChest", "Neck"]
HAND = ["RightLowerArm", "RightHand"] + [f"Right{a}{b}" for a in FINGERS for b in ("Proximal", "Intermediate")]
PAINTS = {
    "fur": [FUR, "#443d41", "#564c50", "#6e6266", "#867673"],
    "lock": [FUR, "#6e6266"],  # the three tones of the long hair, each kept as its own paint
    "lock_light": [LIGHT, "#8a7f7b"],
    "lock_dark": ["#564c50", "#443d41"],
    "cream": [CREAM, "#a7938a", "#c5ab98"],
    "ink": [INK],
    "eye": ["#d29545", "#8a4f1c"],
    "coat": [COAT, "#422924", "#2c1d1c"],
    "gold": [GOLD, "#a86a2a", "#e0a850"],
    "shirt": ["#e6cbb0", "#c1ab9c", "#947a69"],
    "trousers": ["#3b4c37", "#222f23", "#2e3c2c"],
    "leather": ["#583a2e", "#3a2520"],
    "boot": ["#583c31", "#4d362d", "#2f201c"],
    "strap": ["#7f5c46", "#684737"],
    "teal": ["#2f8f98", "#1d5a62"],
}


def P(px, py, y=0.0):
    return ((px - 512) / 1000, y, (GROUND - py) / 1000)


def flipped(points):
    return [(1024 - x, y) for x, y in points]


def table(t):
    """Columns of a table as smooth functions of 0..1; the first column says where each row sits."""
    a = np.array(t, float)
    return [curve(a[:, 0], a[:, i]) for i in range(1, a.shape[1])]


# --- head ----------------------------------------------------------------------------------
def skull(p):
    q = p.copy()
    q[:, 0] = np.abs(q[:, 0])
    d = ellipsoid(p, (0, 0.014, 1.352), (0.099, 0.110, 0.086))
    d = smin(d, ellipsoid(q, (0.050, -0.022, 1.312), (0.056, 0.074, 0.056)), 0.035)  # cheeks
    d = smin(d, capsule(p, (0, -0.050, 1.314), (0, -0.190, 1.3010), 0.053, 0.0300), 0.030)  # muzzle
    d = smin(d, capsule(p, (0, -0.050, 1.290), (0, -0.176, 1.2815), 0.046, 0.0215), 0.010)  # lower jaw
    d = smin(d, capsule(p, (0, -0.074, 1.388), (0, -0.128, 1.340), 0.024, 0.020), 0.03)
    d = smin(d, chain(q, [(0.014, -0.094, 1.366), (0.044, -0.094, 1.383), (0.080, -0.066, 1.376)], [0.012, 0.015, 0.011]), 0.022)
    d = smax(d, -ellipsoid(q, (0.0385, -0.119, 1.3505), (0.0245, 0.0200, 0.0125)), 0.016)
    d = smin(d, ellipsoid(q, (0.0365, -0.0800, 1.3505), (0.0215, 0.0265, 0.0175)), 0.004)  # eyes
    d = smin(d, ellipsoid(p, (0, -0.2120, 1.3015), (0.0180, 0.0160, 0.0135)), 0.004)  # nose
    d = smax(d, -ellipsoid(q, (0.0090, -0.2305, 1.2975), (0.0045, 0.006, 0.0040)), 0.003)
    return smin(d, capsule(p, (0, 0.012, 1.285), (0, 0.012, 1.17), 0.056, 0.054), 0.04)


def scalp(p):
    """What the hair lies on: the back of the head, the neck and the fall between the shoulders."""
    d = ellipsoid(p, (0, 0.035, 1.345), (0.100, 0.080, 0.088))
    d = smin(d, ellipsoid(p, (0, 0.050, 1.265), (0.088, 0.062, 0.080)), 0.04)
    d = smin(d, chain(p, [(0, 0.070, 1.235), (0, 0.092, 1.185), (0, 0.108, 1.140)], [0.070, 0.050, 0.026]), 0.03)
    return np.maximum(d, -0.012 - p[:, 1])


# locks at the sides, seen from the front: tip, root, sideways bend, half width (picture points)
SIDE = [((380, 146), (446, 92), 13, 25), ((360, 188), (428, 112), 17, 30), ((350, 250), (416, 152), 20, 33), ((344, 296), (410, 200), 18, 33), ((362, 350), (420, 246), 14, 30)]
# locks that fall forward beside the face, down to the collar
FRONT = [((396, 340), (424, 206), 16, 23, -0.030), ((434, 334), (446, 226), 12, 19, -0.052), ((466, 336), (455, 250), 9, 14, -0.062)]
# the back, traced from the back picture (his left half; the other half is the mirror image):
# tip, root, half width in picture points, how far back the root and the tip lie
BEHIND = [
    ((512, 228), (512, 92), 40, 0.030, 0.122),
    ((470, 212), (478, 96), 27, 0.030, 0.112),
    ((432, 196), (452, 100), 26, 0.030, 0.096),
    ((512, 352), (512, 190), 46, 0.092, 0.136),
    ((462, 318), (474, 176), 34, 0.088, 0.130),
    ((416, 296), (440, 160), 30, 0.074, 0.106),
    ((512, 444), (512, 300), 40, 0.112, 0.128),
    ((474, 396), (486, 280), 30, 0.110, 0.126),
    ((438, 366), (456, 250), 28, 0.100, 0.116),
]


def wavy(a, b, bend, n=20, start=-0.10):
    """A line from a to b in the picture with a gentle double curve, like a lock of long hair."""
    a, b = np.array(a, float), np.array(b, float)
    t = np.linspace(start, 1, n)
    across = np.array([-(b - a)[1], (b - a)[0]]) / np.hypot(*(b - a))
    k = np.clip(t, 0, 1)
    return a + (b - a) * t[:, None] - across * (bend * (1.9 * np.sin(math.pi * k) - 1.5 * np.sin(2 * math.pi * k)) / 1.9)[:, None], k


def mane():
    m = Mass()
    # the sides, which no picture shows: long locks from the ears down and back
    both = lambda *a: [*a, *(360 - x for x in a)]
    shingles(
        m,
        scalp,
        (0, 0.035, 1.330),
        [(-0.095, both(88, 116, 142), 0.15, 0.029, 0.026, (1, 0)), (-0.035, both(78, 104, 130), 0.17, 0.031, 0.026, (0, 1, 0)), (0.020, both(84, 112, 138), 0.17, 0.031, 0.022, (0, 0, 1))],
        thick=0.017,
        curl=0.35,
        flick=0.5,
    )
    for i, (tip, root, bend, width, y) in enumerate(FRONT):
        for s in (1, -1):
            line, t = wavy(root, tip, bend, start=0)
            path = np.c_[(line[:, 0] - 512) / 1000 * s, y - 0.018 * np.sin(math.pi * t) + 0.014 * t, (GROUND - line[:, 1] - 5 * s * (i % 2)) / 1000]
            m.add(path, width / 1000, 0.013, (s * 0.75, -0.65, 0.2), i % 2, root=0.7, belly=0.32)
    for tip, root, half, near, far in BEHIND:
        for s in (1, -1) if tip[0] != 512 else (1,):
            t = np.linspace(-0.08, 1, 22)
            k = np.clip(t, 0, 1)
            a, b = np.array(root, float), np.array(tip, float)
            line = a + (b - a) * t[:, None] + np.c_[6 * np.sin(2 * math.pi * k), 0 * k]
            x = (line[:, 0] - 512) / 1000 * -s
            path = np.c_[x, near + (far - near) * np.sin(math.pi / 2 * k) + 0.012 * np.sin(math.pi * k) - 2.6 * x**2, (GROUND - line[:, 1] - 4 * s * (tip[0] != 512)) / 1000]
            m.add(path, half / 1000, 0.016, (0, 1, 0.12), 0, root=0.85, belly=0.30, taper=(0.86, 0.52))
    return m


def lip(p):
    """Height of the line between the lips: along the muzzle, and curling up at the sides in front."""
    along = np.interp(p[:, 1], [-0.215, -0.190, -0.160, -0.125, -0.106], [1.2800, 1.2800, 1.2785, 1.2805, 1.2850])
    return along + 9.0 * np.minimum(np.abs(p[:, 0]), 0.030) ** 2


# cream on the side of the muzzle and cheek: (depth y, height z), with fur points at the back
CHEEK = [
    (-0.30, 1.3000),
    (-0.200, 1.2960),
    (-0.150, 1.3080),
    (-0.105, 1.3260),
    (-0.070, 1.3310),
    (-0.030, 1.3400),
    (0.006, 1.3340),
    (-0.018, 1.3200),
    (0.014, 1.3060),
    (-0.016, 1.2960),
    (0.004, 1.2760),
    (-0.028, 1.2760),
    (-0.024, 1.2500),
    (-0.060, 1.2300),
    (-0.30, 1.2300),
]


def head(fig, pics):
    face = [
        (476, 104),
        (548, 104),
        (572, 122),
        (586, 146),
        (600, 170),
        (612, 205),
        (606, 232),
        (588, 246),
        (566, 238),
        (548, 262),
        (512, 300),
        (478, 262),
        (458, 238),
        (438, 247),
        (416, 234),
        (412, 205),
        (425, 170),
        (438, 146),
        (452, 122),
    ]
    throat = [(470, 240), (556, 240), (556, 300), (470, 300)]
    eyes = [[(444, 156), (470, 160), (497, 178), (494, 188), (464, 186), (448, 172)], [(580, 156), (554, 160), (527, 178), (530, 188), (560, 186), (576, 172)]]
    mouth = [(478, 234), (546, 234), (546, 253), (478, 253)]
    pics.layer("head", ["fur", "cream", "ink"], [face, throat], [[(430, 100), (594, 100), (600, 130), (430, 130)]], keep=eyes, force=[(mouth, "cream")], shade=0.25)
    box = ((-0.13, -0.26, 1.17), (0.13, 0.14, 1.45), 0.0038)
    v, f = surface(lambda p: np.maximum(skull(p), -np.maximum(p[:, 2] - lip(p), p[:, 1] + 0.106)), *box)
    v, f = largest_piece(v, f)
    v = smooth(v, f, 2)
    front = FromPictures("head", where=lambda p, n: np.ones(len(p)), limit=1.0, half=lambda z: 0 * z + 0.082)
    side = lambda p, n: edge(np.abs(n[:, 0]) - 0.62, 0.02) * (p[:, 1] > -0.196)
    flank = Over(Flat(FUR), (lambda p, n: inside(CHEEK, p[:, 1], p[:, 2], 0.0012), Flat(CREAM)))
    lips = lambda p, n: edge(0.0016 - np.abs(p[:, 2] - lip(p)), 0.0006) * (p[:, 1] < -0.106)
    inner = lambda p, n: ((np.abs(p[:, 2] - lip(p)) < 0.010) & (skull(p) < -0.0035) & (p[:, 1] < -0.09)).astype(float)
    back = lambda p, n: edge(p[:, 1] - 0.020, 0.002)
    snout = lambda p, n: edge(-ellipsoid(p, (0, -0.2170, 1.3015), (0.0195, 0.0200, 0.0155)), 0.0008)
    eye = lambda p, n: edge(0.0008 - np.maximum(np.abs(np.abs(p[:, 0]) - 0.0455) - 0.0235, np.abs(p[:, 2] - 1.3505) - 0.016), 0.001) * (p[:, 1] < -0.066) * (p[:, 1] > -0.112)
    lash = lambda p, n: ((np.abs(p[:, 0]) > 0.0665) & (np.abs(p[:, 2] - 1.352) < 0.012)).astype(float)
    paint = Over(front, (side, flank), (lips, Flat("#3a2a29")), (inner, Flat("#4a2024")), (snout, Flat("#2b1e1e")), (eye, front), (lash, Flat(FUR)), (back, Flat(FUR)))
    dense = lambda p: np.where((p[:, 1] < -0.02) & (p[:, 2] > 1.26), 3.0, 0.8)
    p = fig.add("head", v, f, paint, tris=3000, bones="Head", density=dense)
    p.shape("angry", ((0.028, -0.096, 1.374), 0.022, (-0.003, -0.006, -0.0105)), ((0.030, -0.170, 1.312), 0.018, (0.002, -0.001, 0.005)))
    p.shape("hurt", ((0.022, -0.096, 1.374), 0.020, (0, -0.002, 0.009)), ((0.070, -0.066, 1.376), 0.022, (0, 0, -0.007)), ((0.042, -0.108, 1.333), 0.014, (0, -0.002, 0.007)))
    p.shape("smile", ((0.050, -0.100, 1.325), 0.018, (0, -0.002, 0.005)))
    v, f = surface(lambda p: np.maximum(skull(p) + 0.0014 * (p[:, 1] > -0.107), np.maximum(p[:, 2] - lip(p) + 0.0008, p[:, 1] + 0.090)), *box)
    v, f = largest_piece(v, f)
    j = fig.add("jaw", smooth(v, f, 1), f, paint, tris=600, bones="Head", density=2.0)
    hinge = vec(0, -0.094, 1.290)
    j.morphs["jaw_open"] = (j.v - hinge) @ rot("x", 15).T + hinge - j.v
    # the pointed fur of the cheeks, blown up from the picture
    cheeks = [(452, 190), (452, 262), (420, 268), (380, 240), (380, 190), (410, 180)]
    ruff = pics.cutout([cheeks], ["cream"], against=["fur", "ink"])
    v, f = blown_up(ruff, lambda x, z: -0.050 + 0.75 * np.maximum(-x - 0.075, 0), 0.016, ((-0.14, -0.09, 1.25), (-0.055, 0.02, 1.35)), 0.0026, soft=0.012)
    fig.add("ruff", *largest_piece(v, f), Flat(CREAM), tris=220, mirror=True, bones="Head")
    eyelids(fig)
    ears(fig, pics)
    hair = flipped([(494, 84), (420, 128), (330, 150), (330, 330), (420, 345), (450, 400), (512, 450)]) + [(512, 450), (450, 400), (420, 345), (330, 330), (330, 150), (420, 128), (494, 84)]
    fore = [(494, 90), (430, 118), (340, 130), (330, 360), (440, 350), (462, 300), (440, 250), (410, 235), (408, 190), (440, 130)]
    pics.layer("mane", ["lock", "lock_light", "lock_dark"], [fore, flipped(fore)], [hair], against=["coat", "gold", "cream", "shirt"], shade=0)
    m = mane()
    v, f = surface(scalp, (-0.13, -0.05, 1.08), (0.13, 0.17, 1.46), 0.0048)
    # the outline seen from the front is the picture's own, blown up into a cushion
    rim = pics.cutout([fore, flipped(fore)], ["fur"], against=["coat", "gold", "cream", "shirt"], low=[])
    depth = lambda x, z: 0.016 + 1.15 * np.maximum(np.abs(x) - 0.085, 0)
    locks = blown_up(rim, depth, 0.030, ((-0.19, -0.04, 1.14), (0.19, 0.17, 1.42)))
    v, f = fuse(*m.mesh([(v, f), locks]), 0.0026)
    v, f = largest_piece(v, f)
    v = smooth(v, f, 1)
    ahead = lambda p, n: ((n[:, 1] < -0.30) & (p[:, 1] < 0.09)).astype(float)
    nape = lambda p, n: edge(p[:, 1] - 0.052 - 0.55 * np.maximum(np.abs(p[:, 0]) - 0.07, 0), 0.002) * edge(n[:, 1] - 0.45, 0.05)
    paint = Over(
        ByClump(m, [FUR, "#5f5458", LIGHT], (v, f), Flat("#5f5458")),
        (ahead, FromPictures("mane", where=lambda p, n: np.ones(len(p)))),
        (nape, FromPictures("mane", where=lambda p, n: np.zeros(len(p)))),
    )
    fig.add("mane", v, f, paint, tris=4350, soften=3, bones=["Head", "Neck", "UpperChest"], density=0.95)


def eyelids(fig):
    for s, name in ((1, "L"), (-1, "R")):
        u, w = np.meshgrid(np.linspace(-1, 1, 11), np.linspace(-1, 1, 6))
        h = np.sqrt(np.maximum(1 - u**2, 0))
        x = s * (0.0420 + 0.0205 * u.ravel())
        z = 1.3505 + 0.0125 * (w * (0.25 + 0.75 * h)).ravel() + 0.0035 * u.ravel()
        y = np.array([on_surface(skull, (a, -0.02, b), (0, -1, 0), 0.20)[1] for a, b in zip(x, z)])
        v = np.c_[x, np.maximum(y, -0.1065), z]  # not out onto the muzzle
        f = facing(v, grid_faces(6, 11), (0, 0.05, 1.35))
        shut = np.zeros_like(v)
        shut[:, 1] = -0.0090
        v[:, 1] += 0.0070
        paint = Over(Flat(FUR), (lambda p, n: edge(1.3505 - 0.0065 - p[:, 2], 0.0008), Flat(INK)))
        fig.add(f"lid.{name}", v, f, paint, bones="Head", density=0.8, morphs={"blink": shut, f"blink_{name}": shut})


def ears(fig, pics):
    outer = [(400, 128), (408, 60), (430, 14), (443, 8), (456, 20), (484, 58), (504, 86), (490, 100), (470, 110), (445, 128), (425, 140)]
    inner = [(424, 95), (428, 72), (442, 30), (456, 52), (468, 80), (470, 104), (446, 106), (438, 130), (428, 116)]
    behind = [(494, 86), (470, 45), (440, 10), (428, 4), (415, 20), (405, 70), (408, 110), (420, 138), (445, 125), (475, 108)]
    pics.layer("ear", ["fur", "cream"], [outer], [behind, flipped(behind)], marks={"fur": "#51474c"}, shade=0)
    far = lambda poly: nd.gaussian_filter((nd.distance_transform_edt(m := pics.region([poly])) - nd.distance_transform_edt(~m)).astype(np.float32), 1.6) / 2000
    e, hollow = far(outer), far(inner)
    read = lambda a, p: nd.map_coordinates(a, [pics.py(p[:, 2]) * 2, pics.px(p[:, 0]) * 2], order=1, mode="nearest")

    def field(p):
        q, c = read(e, p), read(hollow, p)
        dy = p[:, 1] - (0.012 + 0.10 * (p[:, 2] - 1.42) + 0.22 * np.maximum(np.abs(p[:, 0] + 0.072) - 0.02, 0))
        back = 0.95 * np.minimum(q, 0.032) + 0.022 * np.clip((1.47 - p[:, 2]) / 0.07, 0, 1) * np.clip(q / 0.012, 0, 1)
        front = 0.30 * np.minimum(q, 0.02) - 1.5 * np.clip(c + 0.002, 0, 0.012)
        return np.maximum(np.maximum(dy - back, -dy - front) / 1.5, -q)

    v, f = surface(field, (-0.118, -0.04, 1.375), (-0.004, 0.09, 1.52), 0.0036)
    v, f = largest_piece(v, f)
    fig.add("ear", smooth(v, f, 2), f, Over(Flat(FUR), (lambda p, n: edge(-n[:, 1] - 0.05, 0.05), FromPictures("ear"))), tris=400, mirror=True, bones=["Head", "RightEar1"], density=1.2)


# --- body ----------------------------------------------------------------------------------
TORSO = np.array(
    [
        (262, 0.046, 0.048, 0.050),
        (300, 0.052, 0.052, 0.060),
        (330, 0.062, 0.056, 0.068),
        (348, 0.100, 0.064, 0.074),
        (365, 0.124, 0.076, 0.080),
        (400, 0.128, 0.096, 0.080),
        (440, 0.120, 0.110, 0.078),
        (480, 0.108, 0.104, 0.072),
        (520, 0.099, 0.094, 0.068),
        (550, 0.095, 0.094, 0.064),
        (575, 0.100, 0.094, 0.064),
        (592, 0.095, 0.083, 0.064),
    ]
)
COATED = np.array(
    [
        (324, 0.066, 0.062, 0.078),
        (334, 0.112, 0.076, 0.090),
        (345, 0.158, 0.084, 0.094),
        (356, 0.166, 0.090, 0.096),
        (374, 0.152, 0.100, 0.098),
        (402, 0.139, 0.116, 0.100),
        (440, 0.128, 0.129, 0.099),
        (480, 0.118, 0.124, 0.094),
        (520, 0.107, 0.113, 0.088),
        (546, 0.1015, 0.107, 0.086),
        (570, 0.107, 0.107, 0.088),
        (592, 0.106, 0.108, 0.092),
        (620, 0.113, 0.114, 0.102),
        (655, 0.128, 0.127, 0.118),
        (700, 0.146, 0.143, 0.136),
        (800, 0.173, 0.168, 0.164),
        (900, 0.191, 0.189, 0.187),
        (1000, 0.209, 0.206, 0.206),
        (1100, 0.227, 0.222, 0.224),
        (1200, 0.244, 0.238, 0.240),
    ]
)


def on_body(rows, x, z, back=False):
    """Depth of the body's surface at a point, so that cloth and beads lie on it."""
    n = 2.2
    q = GROUND - np.asarray(z) * 1000
    a, d = np.interp(q, rows[:, 0], rows[:, 1]), np.interp(q, rows[:, 0], rows[:, 3 if back else 2])
    return (1 if back else -1) * d * np.maximum(1 - np.minimum(np.abs(x) / a, 1) ** n, 0) ** (1 / n)


def rows_of(t):
    u = np.linspace(0, 1, len(t))
    return [curve(u, t[:, i]) for i in range(4)]


BUTTONS = [(587, 458), (587, 511), (590, 571), (600, 628), (611, 684)]


def ring(c, r):
    return [(c[0] + r * math.cos(a), c[1] + r * math.sin(a)) for a in np.linspace(0, 6.28, 24)]


def body(fig, pics):
    beads = [(462, 300), (478, 345), (500, 365), (526, 365), (548, 345), (562, 300), (566, 330), (552, 372), (530, 396), (512, 398), (492, 396), (470, 372), (456, 330)]
    chest = [(466, 262), (558, 262), (566, 330), (572, 400), (562, 440), (562, 588), (452, 588), (452, 480), (448, 400), (458, 330)]
    pics.layer("shirt", ["shirt", "fur", "cream"], [chest], against=["coat", "gold", "trousers", "teal"], holes=[beads], force=[([(485, 405), (530, 405), (530, 480), (485, 480)], "shirt")], shade=0.8)
    py, a, front, back = rows_of(TORSO)
    v, f = loft(lambda t: (0, 0, (GROUND - py(t)) / 1000), a, front, back, 2.2, 32, 18)
    fig.add("shirt", v, f, FromPictures("shirt", where=lambda p, n: np.ones(len(p))), bones=TRUNK)
    necklace(fig)
    coat(fig, pics)
    # belt and buckle
    strap = [[(450, 594), (572, 594), (576, 628), (445, 628)]]
    pics.layer("belt", ["leather"], strap, against=["trousers", "gold", "coat"], holes=[[(482, 590), (542, 590), (542, 640), (482, 640)]], shade=0.5)
    k = curve([0, 0.15, 0.3, 0.7, 0.85, 1], [0.100, 0.1055, 0.107, 0.107, 0.1055, 0.100])
    v, f = loft(lambda t: (0, 0, (GROUND - 595 - t * 34) / 1000), k, lambda t: k(t) * 0.88, lambda t: k(t) * 0.80, 2.2, 32, 6, caps=False)
    fig.add("belt", v, f, FromPictures("belt", where=lambda p, n: np.ones(len(p))), bones="Hips")
    bz = P(0, 614.5)[2]

    def frame(p):
        x, z = p[:, 0], p[:, 2] - bz
        y = p[:, 1] + 0.098 - 2.0 * x * x
        r = lambda hx, hz, q: np.hypot(np.maximum(np.abs(x) - hx + q, 0), np.maximum(np.abs(z) - hz + q, 0)) - q
        d = np.maximum(r(0.0275, 0.0225, 0.008), -r(0.0185, 0.0140, 0.004))
        return np.minimum(smax(d, np.abs(y) - 0.005, 0.003), capsule(np.c_[x, y, z], (-0.021, -0.003, 0), (-0.011, -0.003, 0), 0.0042))

    v, f = surface(frame, (-0.034, -0.112, bz - 0.03), (0.034, -0.082, bz + 0.03), 0.0022)
    fig.add("buckle", v, f, Flat(GOLD), tris=380, bones="Hips", metal=1.0, rough=0.4)


def necklace(fig):
    loop = []
    for a in np.linspace(0, 2 * math.pi, 28, endpoint=False):
        x = 0.050 * math.sin(a)
        z = (GROUND - np.interp(math.cos(a), [-1, -0.2, 0.5, 1], [285, 300, 345, 378])) / 1000
        y = float(on_body(TORSO, min(abs(x), 0.049), z, back=math.cos(a) < 0))
        loop.append((x * (1 + 0.10 * (math.cos(a) < 0.3)), y + (-0.004 if math.cos(a) > 0 else 0.004), z))
    loop = nd.gaussian_filter1d(np.array(loop), 1.2, axis=0, mode="wrap")
    fig.add("cord", *tube(loop, 0.0042, 6, closed=True), Flat("#52301f"), bones=["UpperChest", "Neck"])
    for x, y, r, c in ((483, 369, 0.0100, "#ead8c2"), (495.5, 378, 0.0072, "#ead8c2"), (511, 382.5, 0.0115, "#2f8f98"), (528, 378, 0.0072, "#ead8c2"), (539, 369, 0.0100, "#ead8c2")):
        o = vec(*P(x, y))
        o[1] = float(on_body(TORSO, o[0], o[2])) - r * 0.75
        fig.add("bead", *surface(lambda p, o=o, r=r: ellipsoid(p, o, (r, r, r)), o - r - 0.004, o + r + 0.004, 0.0024), Flat(c), tris=60, bones="UpperChest", rough=0.5)


def coat(fig, pics):
    left = [
        (455, 298),
        (432, 298),
        (343, 342),
        (343, 376),
        (388, 440),
        (400, 500),
        (412, 545),
        (400, 590),
        (366, 690),
        (268, 1190),
        (275, 1203),
        (372, 1231),
        (384, 1231),
        (386, 1100),
        (395, 950),
        (413, 800),
        (426, 690),
        (449, 590),
        (453, 480),
        (447, 400),
    ]
    right = [
        (568, 298),
        (594, 298),
        (680, 342),
        (680, 376),
        (634, 440),
        (622, 500),
        (610, 545),
        (622, 590),
        (658, 690),
        (756, 1190),
        (748, 1203),
        (655, 1231),
        (640, 1231),
        (634, 1100),
        (625, 950),
        (610, 800),
        (598, 690),
        (571, 590),
        (561, 480),
        (564, 440),
        (572, 400),
    ]
    behind = [
        (430, 298),
        (594, 298),
        (680, 342),
        (680, 376),
        (630, 440),
        (622, 500),
        (610, 545),
        (618, 590),
        (660, 690),
        (764, 1190),
        (700, 1206),
        (545, 1218),
        (440, 1218),
        (320, 1206),
        (258, 1190),
        (364, 690),
        (404, 590),
        (414, 545),
        (402, 500),
        (394, 440),
        (343, 376),
        (343, 342),
    ]
    lapels = [
        [(465, 295), (425, 290), (395, 318), (376, 354), (422, 374), (428, 380), (384, 412), (416, 448), (434, 470), (465, 440), (465, 380)],
        [(558, 295), (600, 290), (622, 318), (650, 354), (604, 373), (590, 380), (632, 404), (592, 434), (577, 458), (556, 430), (556, 380)],
    ]
    tail = [(508, 648), (480, 690), (458, 770), (440, 830), (448, 1000), (525, 1000), (535, 1100), (570, 1115), (640, 1060), (660, 960), (640, 880), (600, 800), (550, 730)]
    hair = [(425, 300), (425, 345), (460, 410), (512, 470), (565, 410), (600, 345), (600, 300)]
    slit = [(440, 890), (440, 1220), (546, 1220), (535, 990)]
    other = ["shirt", "fur", "trousers"]
    pics.layer("coat", ["coat", "gold"], [left, right], against=other, holes=[ring(c, 15) for c in BUTTONS] + lapels)
    pics.layers["coat"]["back"] = pics.layer("coat_back", ["coat", "gold"], back=[behind], against=other, holes=[tail, hair, slit])["back"]
    py, wide, front, back = rows_of(COATED)
    heights = [324, 360, 400, 440, 470, 500, 545, 590, 650, 700, 800, 900, 1000, 1100, 1230]
    edge_r = curve(heights, [56, 60, 65, 63, 62, 62, 62, 65, 77, 88, 99, 109, 117, 125, 129])
    edge_l = curve(heights, [56, 60, 62, 54, 52, 51, 52, 58, 70, 85, 98, 110, 117, 122, 128])
    split = curve([655, 690, 740, 850, 1000, 1230], [0, 14, 31, 34, 27, 25])
    rows, cols, power = 27, 16, 2 / 2.15
    for s, name in ((-1, "R"), (1, "L")):
        g = []
        for t in np.linspace(0, 1, rows):
            q = float(py(t))
            a, df, db = float(wide(t)), float(front(t)), float(back(t))
            xe, xb = float((edge_r if s < 0 else edge_l)(q)) / 1000, float(split(q)) / 1000 if q > 655 else 0.0
            t0 = math.asin(min(xe / a, 0.98) ** (1 / power))
            t1 = math.pi - math.asin(min(xb / a, 0.98) ** (1 / power))
            for u in np.linspace(t0, t1, cols):
                x, c = a * max(math.sin(u), 0) ** power, -math.cos(u)
                y = (df if c < 0 else db) * np.sign(c) * abs(c) ** power
                k = np.clip((q - 900) / 300, 0, 1)
                hem = np.interp(x, [0.128, 0.18, 0.225, 0.244], [29, 14, 0, -12]) if c < 0 else np.interp(x, [0, 0.10, 0.18, 0.225, 0.244], [16, 14, 7, 0, -12])
                w = 0.010 * np.clip((q - 650) / 400, 0, 1) * math.sin(u * 9 + s) / (math.hypot(x, y) + 1e-9)  # soft folds
                g.append((s * (x + w * x), y + w * y, (GROUND - q - hem * k) / 1000))
        g = np.array(g)
        v, f, lining = thicken(g, facing(g, grid_faces(rows, cols), (0, 0, 0.9)), rows, cols, 0.010)
        cloth = FromPictures("coat", lambda z: np.interp(GROUND - z * 1000, COATED[:, 0], COATED[:, 1]), limit=0.95)
        into = lambda p, n: ((n[:, :2] * p[:, :2]).sum(1) < -0.35 * np.hypot(p[:, 0], p[:, 1])).astype(float)
        line = g.reshape(rows, cols, 3)[:, 0]
        brim = lambda p, n, line=line: edge(0.012 - np.abs(np.abs(p[:, 0]) - np.interp(-p[:, 2], -line[:, 2], np.abs(line[:, 0]))), 0.0006) * (p[:, 1] < 0)
        fig.add(f"coat.{name}", v, f, Over(cloth, (into, Flat(LINING)), (brim, Flat(GOLD))), bones="Coat")
        # gold edges: down the front, and round the slit for the tail
        fig.add(f"hem.{name}", *tube(g.reshape(rows, cols, 3)[1:, 0] + vec(-0.004 * s, -0.005, 0), (0.0110, 0.0070), 6, up=(0, 1, 0)), Flat(GOLD), bones="Coat")
        edge_line = g.reshape(rows, cols, 3)[py(np.linspace(0, 1, rows)) > 648][:, -1]
        fig.add(f"slit.{name}", *tube(edge_line + vec(0, -0.003, 0), (0.0085, 0.0075), 6, up=(0, 1, 0)), Flat(GOLD), bones="Coat")
    # a flap behind the slit, as in the picture, so that nothing shows through between the legs
    g = np.array([(x, float(np.interp(q, COATED[:, 0], COATED[:, 3])) - 0.016 - 0.9 * x * x, (GROUND - q) / 1000) for q in np.linspace(850, 1208, 9) for x in np.linspace(-0.062, 0.062, 5)])
    v, f, _ = thicken(g, facing(g, grid_faces(9, 5), (0, 0, 0.5)), 9, 5, 0.006)
    fig.add("flap", v, f, Flat(LINING), bones="Coat")
    for c in BUTTONS:
        x, _, z = P(*c)
        o = vec(x, float(on_body(COATED, x, z)) - 0.004, z)
        fig.add("button", *surface(lambda p, o=o: ellipsoid(p, o, (0.0098, 0.0080, 0.0098)), o - 0.014, o + 0.014, 0.0024), Flat(GOLD), tris=80, bones=TRUNK, metal=1.0, rough=0.4)
    lapel(fig, pics)
    collar(fig)


def armhole(fig):
    """Gold band round the arm hole, laid on whatever is there: the coat's shoulder or the sleeve."""
    q = np.linspace(0, 2 * math.pi, 24, endpoint=False)
    line = vec(*P(368, 383, -0.001)) + np.cos(q)[:, None] * vec(-0.0265, 0, 0.0440) + np.sin(q)[:, None] * vec(0, 0.0560, 0)
    skin = {p.name: p.v for p in fig.parts}
    near = np.concatenate([skin[n] for n in ("coat.R", "sleeve.R") if n in skin])
    d, i = cKDTree(near).query(line, k=3)
    line = nd.gaussian_filter1d(0.25 * line + 0.75 * near[i].mean(1), 1.4, axis=0, mode="wrap")
    fig.add("armhole", *tube(line, (0.0062, 0.0110), 8, (-0.85, 0, -0.5), closed=True), Flat(GOLD), mirror=True, bones=["UpperChest", "RightShoulder"])


def lapel(fig, pics):
    """The folded-back collar points: flat pieces of cloth cut to the picture's outline."""
    shapes = (
        [(458, 302), (434, 300), (404, 322), (386, 351), (425, 364), (438, 380), (396, 412), (424, 440), (446, 480), (453, 480), (448, 430), (447, 400)],
        [(566, 302), (592, 300), (612, 322), (638, 351), (602, 364), (577, 380), (620, 404), (588, 424), (570, 450), (562, 470), (561, 450), (566, 430), (571, 400)],
    )
    pics.layer("lapel", ["coat", "gold"], shapes, against=["fur", "shirt"], shade=0.6)
    for poly, name in zip(shapes, "RL"):
        m = pics.region([poly])
        e = nd.gaussian_filter((nd.distance_transform_edt(m) - nd.distance_transform_edt(~m)).astype(np.float32), 2.0) / 2000

        def field(p, e=e):
            q = nd.map_coordinates(e, [pics.py(p[:, 2]) * 2, pics.px(p[:, 0]) * 2], order=1, mode="nearest")
            y = on_body(COATED, p[:, 0], np.minimum(p[:, 2], 1.178)) - 0.009 + 0.62 * np.maximum(p[:, 2] - 1.178, 0)
            return smax(-q, np.abs(p[:, 1] - y) - 0.0055, 0.003) / 1.2

        x = pics.x(np.array(poly)[:, 0])
        v, f = surface(field, (x.min() - 0.008, -0.17, 1.035), (x.max() + 0.008, -0.03, 1.232), 0.0032)
        v, f = largest_piece(v, f)
        fig.add(f"lapel.{name}", smooth(v, f, 2), f, FromPictures("lapel", where=lambda p, n: np.ones(len(p))), tris=360, bones="UpperChest")


def collar(fig):
    th = [0, 60, 110, 150]
    top = curve(th, [(0, 0.080, 1.232), (0.060, 0.050, 1.230), (0.068, -0.004, 1.222), (0.060, -0.045, 1.214)])
    low = curve(th, [(0, 0.112, 1.186), (0.092, 0.086, 1.186), (0.120, 0.010, 1.180), (0.100, -0.066, 1.172)])
    g = []
    for t in np.linspace(0, 1, 5):
        for w in np.linspace(-150, 150, 25):
            p = top(abs(w)) + (low(abs(w)) - top(abs(w))) * t
            g.append(p * vec((1 if w >= 0 else -1), 1, 1) * vec(1 + 0.06 * math.sin(math.pi * t), 1 + 0.06 * math.sin(math.pi * t), 1))
    g = np.array(g)
    v, f, _ = thicken(g, facing(g, grid_faces(5, 25), (0, 0, 1.15)), 5, 25, 0.008)
    fig.add("collar", v, f, Flat(COAT), bones="UpperChest")
    fig.add("collar_edge", *tube(g.reshape(5, 25, 3)[-1], (0.0065, 0.0055), 6), Flat(GOLD), bones="UpperChest")


# --- arms, legs, tail --------------------------------------------------------------------------
def limbs(fig, pics):
    arm = [
        (343, 368),
        (390, 372),
        (396, 440),
        (404, 500),
        (402, 545),
        (388, 572),
        (388, 600),
        (374, 628),
        (352, 622),
        (340, 600),
        (312, 604),
        (286, 600),
        (284, 562),
        (306, 548),
        (296, 518),
        (328, 480),
        (334, 430),
    ]
    pics.layer("sleeve", ["shirt"], [arm], [flipped(arm)], against=["coat", "gold", "fur"])
    py, cx, hw, lean = table(
        [
            (0, 360, 366, 22, 6),
            (0.05, 372, 364, 28, 6),
            (0.18, 405, 362, 29, 4),
            (0.33, 450, 361, 32, 4),
            (0.46, 490, 358, 42, 6),
            (0.55, 517, 351, 49, 9),
            (0.63, 538, 352, 46, 11),
            (0.68, 550, 350, 39, 12),
            (0.72, 556, 342, 41, 12),
            (0.76, 566, 337, 49, 13),
            (0.88, 592, 335, 47, 14),
            (0.95, 606, 336, 41, 15),
            (1, 611, 337, 33, 15),
        ]
    )
    dep = curve([0, 0.06, 0.2, 0.35, 0.5, 0.6, 0.68, 0.76, 0.9, 1], [0.030, 0.050, 0.054, 0.054, 0.058, 0.058, 0.046, 0.056, 0.054, 0.036])
    v, f = loft(lambda t: vec(*P(cx(t), py(t), 0.004 - 0.010 * t)), lambda t: hw(t) / 1000, dep, dep, 2.1, 16, 23, tilt=lambda t: -math.radians(lean(t)))
    fig.add("sleeve", v, f, FromPictures("sleeve"), mirror=True, bones=["RightShoulder", "RightUpperArm", "RightLowerArm"])
    armhole(fig)
    hand(fig, pics)
    # trousers
    leg = [
        (446, 632),
        (512, 636),
        (512, 800),
        (496, 870),
        (486, 960),
        (478, 1010),
        (484, 1060),
        (466, 1100),
        (470, 1165),
        (464, 1180),
        (450, 1220),
        (456, 1255),
        (444, 1292),
        (366, 1290),
        (353, 1250),
        (366, 1225),
        (386, 1225),
        (392, 1050),
        (400, 950),
        (413, 830),
        (432, 690),
    ]
    cuff = [(350, 1212), (456, 1212), (462, 1255), (440, 1294), (352, 1290), (336, 1250)]
    pics.layer("trousers", ["trousers"], [leg], [flipped(cuff), cuff], against=["coat", "gold", "leather", "boot"])
    py, xl, xr, df, db = table(
        [
            (0, 584, 424, 520, 0.072, 0.066),
            (0.06, 604, 418, 520, 0.082, 0.074),
            (0.16, 660, 404, 520, 0.094, 0.094),
            (0.25, 720, 396, 520, 0.098, 0.104),
            (0.34, 785, 392, 518, 0.098, 0.106),
            (0.40, 820, 391, 511, 0.093, 0.100),
            (0.55, 930, 391, 489, 0.080, 0.080),
            (0.66, 1000, 389, 479, 0.068, 0.066),
            (0.74, 1055, 383, 483, 0.066, 0.062),
            (0.81, 1105, 383, 465, 0.058, 0.058),
            (0.89, 1175, 370, 466, 0.054, 0.060),
            (0.945, 1222, 363, 450, 0.052, 0.056),
            (0.97, 1250, 354, 456, 0.057, 0.062),
            (1, 1292, 372, 440, 0.040, 0.044),
        ]
    )
    v, f = loft(lambda t: vec(*P((xl(t) + xr(t)) / 2, py(t))), lambda t: (xr(t) - xl(t)) / 2000, df, db, 2.15, 18, 28)
    low = lambda p, n: ((n[:, 1] < 0) | (p[:, 2] > 0.32)).astype(float)
    fig.add("trousers", v, f, FromPictures("trousers", where=low), mirror=True, bones=["Hips", "RightUpperLeg", "RightLowerLeg"])
    boots(fig, pics)
    tail(fig)


def hand(fig, pics):
    area = [(300, 596), (366, 612), (362, 640), (320, 740), (312, 760), (326, 800), (322, 850), (296, 850), (296, 890), (300, 905), (270, 905), (246, 850), (246, 820), (262, 745), (290, 650)]
    pics.layer("arm", ["fur"], [area], [flipped(area)], against=["shirt", "coat"], marks={"fur": "#5a5054"}, shade=0)

    def field(p):
        d = chain(p, [P(332, 600, -0.004), P(323, 640, -0.006), P(305, 700, -0.010), P(288, 752, -0.014), P(280, 782, -0.016)], [0.032, 0.0305, 0.0255, 0.0190, 0.0190], 0.01)
        d = smin(d, ellipsoid(p, P(275, 812, -0.016), (0.0215, 0.037, 0.040), rot("y", -6)), 0.018)
        for i in range(4):
            y, x = -0.046 + 0.021 * i, 8 - 4.5 * i
            d = smin(d, chain(p, [P(268 + x, 832, y), P(260 + x, 872, y * 1.05 - 0.004), P(280 + x, 897, y * 0.95 - 0.006)], [0.0125, 0.0108, 0.0085]), 0.0035)
        return smin(d, chain(p, [P(286, 790, -0.034), P(309, 818, -0.054), P(311, 850, -0.060)], [0.017, 0.0125, 0.0095]), 0.010)

    m = Mass()
    for a, b, y in (((312, 640), (290, 672), 0.0), ((302, 668), (286, 700), -0.012), ((292, 712), (266, 760), -0.014), ((300, 720), (282, 762), 0.006)):  # fur at the elbow and wrist
        m.add(np.linspace(P(*a, y), P(*b, y + 0.004), 10), 0.013, 0.008, (-1, 0, 0.3), 1, belly=0.35)
    v, f = surface(field, (-0.285, -0.085, 0.595), (-0.135, 0.05, 0.94), 0.0036)
    v, f = fuse(*m.mesh([(v, f)]), 0.0028)
    v, f = largest_piece(v, f)
    fig.add("arm", smooth(v, f, 2), f, FromPictures("arm"), tris=1350, mirror=True, bones=HAND, density=1.1)
    for i in range(5):
        if i < 4:
            y, x = -0.046 + 0.021 * i, 8 - 4.5 * i
            a, b = P(279 + x, 895, y * 0.95 - 0.006), P(293 + x, 917, y * 0.9 - 0.012)
        else:
            a, b = P(311, 850, -0.060), P(316, 877, -0.064)
        t = np.linspace(0, 1, 5)
        r = 0.0078 * (1 - t**1.6) + 0.0006
        fig.add("claw", *tube(vec(*a) + (vec(*b) - vec(*a)) * t[:, None], np.c_[r, r], 6, up=(0, 1, 0)), Flat("#282022"), mirror=True, bones=f"Right{FINGERS[(i + 1) % 5]}Intermediate", rough=0.5)


def boots(fig, pics):
    front = [(356, 1282), (450, 1282), (438, 1350), (440, 1390), (432, 1430), (438, 1480), (440, 1526), (340, 1526), (343, 1490), (362, 1450), (364, 1380)]
    behind = flipped([(350, 1288), (448, 1288), (436, 1350), (438, 1390), (432, 1430), (438, 1480), (440, 1526), (340, 1526), (343, 1490), (362, 1450), (364, 1380)])
    pics.layer("boot", ["boot", "strap"], [front], [behind], against=["trousers"], shade=0.8)
    heights = [1284, 1300, 1350, 1375, 1400, 1420, 1440, 1470]
    cx, half = curve(heights, [403.5, 403, 402, 400.5, 401, 398, 399.5, 398]), curve(heights, [43, 42.5, 32.5, 35.5, 29.5, 32, 31.5, 38])

    def field(p):
        x, y, z = p.T
        q = GROUND - z * 1000
        w = half(q) / 1000
        d = (np.hypot((x - (cx(q) - 512) / 1000) / w, (y - 0.010) / (w * 1.10)) - 1) * w * 0.8
        d = np.maximum(d, np.maximum(z - 0.238, 0.050 - z))
        foot = smin(capsule(p, (-0.112, 0.030, 0.048), (-0.116, -0.050, 0.050), 0.0400, 0.042), capsule(p, (-0.117, -0.060, 0.044), (-0.119, -0.122, 0.037), 0.0430, 0.0425), 0.02)
        foot = smin(foot, capsule(p, (-0.112, 0.005, 0.10), (-0.116, -0.075, 0.055), 0.034, 0.030), 0.03)
        d = smax(smin(d, foot, 0.018), 0.012 - z, 0.004)
        flat = np.c_[x, y, 0 * z]
        sole = np.minimum(capsule(flat, (-0.112, 0.034, 0), (-0.118, -0.060, 0), 0.0425, 0.0440), capsule(flat, (-0.118, -0.060, 0), (-0.120, -0.122, 0), 0.0440, 0.0455))
        sole = smax(sole, np.abs(z - 0.011) - 0.011, 0.004)
        return np.minimum(d, np.maximum(sole, -np.maximum(np.abs(y + 0.012) - 0.018, z - 0.007)))

    v, f = surface(field, (-0.175, -0.195, -0.004), (-0.055, 0.085, 0.245), 0.0042)
    v, f = largest_piece(v, f)
    v = smooth(v, f, 2)
    v[:, 2] = np.maximum(v[:, 2], 0)
    sole = lambda p, n: edge(0.0225 - p[:, 2], 0.001)
    # the laces come from the picture on the shaft, the foot itself is one plain colour
    foot = lambda p, n: edge(0.105 - p[:, 2] - 0.5 * np.maximum(p[:, 1], 0), 0.004)
    fig.add("boot", v, f, Over(FromPictures("boot"), (foot, Flat("#5c4033")), (sole, Flat("#3a2721"))), tris=1150, mirror=True, bones=["RightLowerLeg", "RightFoot", "RightToes"])


def tail(fig):
    """A thick brush that leaves the coat through the slit and curves to one side."""
    line = curve([0, 0.18, 0.4, 0.62, 0.82, 1], [(0.0, 0.080, 0.845), (0.004, 0.165, 0.775), (-0.012, 0.225, 0.675), (-0.046, 0.262, 0.575), (-0.072, 0.280, 0.490), (-0.046, 0.292, 0.428)])
    wide = curve([0, 0.12, 0.3, 0.55, 0.8, 1], [0.024, 0.034, 0.050, 0.054, 0.038, 0.006])
    t = np.linspace(0, 1, 26)
    core = line(t)
    m = Mass()
    v, f = tube(core, np.c_[wide(t), wide(t)] * 0.86, 20, up=(1, 0, 0))
    for r, s in enumerate(np.linspace(0.04, 0.70, 6)):
        c = line(np.clip(s, 0, 1))
        along = unit(line(min(s + 0.05, 1)) - c)
        side = unit(np.cross(along, (0, 1, 0)))
        up = np.cross(side, along)
        for a in np.arange(5) * 72 + 36 * (r % 2) - 90:
            o = side * math.cos(math.radians(a)) + up * math.sin(math.radians(a))
            u = np.linspace(0, 1, 20)
            at = np.minimum(s - 0.03 + u * 0.36, 1.0)
            grow = np.interp(u, [0, 0.45, 0.8, 1], [0.66, 0.80, 0.86, 0.90])
            far = np.array([float(wide(k)) for k in at]) * grow + 0.034 * u**2.6
            w = math.radians(14) * np.sin(math.pi * u)
            turned = np.cos(w)[:, None] * o + np.sin(w)[:, None] * np.cross(along, o)
            m.add(line(at) + turned * far[:, None], float(wide(s + 0.1)) * 0.74 + 0.004, 0.015, o, (0, 1, 0, 1, 2, 0)[r], belly=0.30, root=0.8)
    v, f = fuse(*m.mesh([(v, f)]), 0.0036)
    v, f = largest_piece(v, f)
    v = smooth(v, f, 2)
    fig.add("tail", v, f, ByClump(m, [FUR, LIGHT, FUR2], (v, f), Flat(FUR2)), tris=1780, soften=3, bones="Tail", density=0.85)


def skeleton():
    joints = {
        "Hips": (0, 0.004, 0.895),
        "Spine": (0, 0.002, 0.945),
        "Chest": (0, 0.0, 1.025),
        "UpperChest": (0, 0.0, 1.105),
        "Neck": (0, 0.010, 1.195),
        "Head": (0, 0.012, 1.265),
        "RightShoulder": (-0.030, 0.0, 1.165),
        "RightUpperArm": P(374, 380),
        "RightLowerArm": P(342, 578, 0.004),
        "RightHand": P(283, 775, -0.015),
        "RightThumbProximal": P(287, 792, -0.035),
        "RightThumbIntermediate": P(309, 818, -0.054),
        "RightUpperLeg": P(455, 655),
        "RightLowerLeg": P(433, 1030, -0.006),
        "RightFoot": P(399, 1442, 0.010),
        "RightToes": P(394, 1488, -0.090),
    }
    for i, a in enumerate(FINGERS[1:]):
        y, x = -0.046 + 0.021 * i, 8 - 4.5 * i
        joints[f"Right{a}Proximal"], joints[f"Right{a}Intermediate"] = P(268 + x, 832, y), P(260 + x, 872, y * 1.05 - 0.004)

    def hang(a, t):
        q = 600 + 590 * t
        w, front, back = (np.interp(q, COATED[:, 0], COATED[:, i]) for i in (1, 2, 3))
        s, c = math.sin(math.radians(a)), -math.cos(math.radians(a))
        return (w * np.sign(s) * abs(s) ** 0.93, (front if c < 0 else back) * np.sign(c) * abs(c) ** 0.93, (GROUND - q) / 1000)

    coat_ = Curtain("Coat", "Hips", [38, 78, 122, 163, 197, 238, 282, 322], hang, links=3, blend=0.10, gap=True, above=TRUNK[:-1] + ["RightShoulder", "LeftShoulder"])
    line = [(0.0, 0.080, 0.845), (0.0, 0.190, 0.735), (-0.022, 0.240, 0.620), (-0.060, 0.272, 0.525), (-0.046, 0.292, 0.428)]
    ears_ = [(f"{s}Ear", "Head", [(x * 0.060, 0.015, 1.415), (x * 0.075, 0.020, 1.505)], 0.0, 400) for s, x in (("Left", 1), ("Right", -1))]
    return Rig(mirrored(joints), [coat_], [("Tail", "Hips", line, 0.35, 45), *ears_], stance=dict(belly=0.03))


def build(folder):
    pics = Pictures(folder, PAINTS, centre=512, ground=GROUND)
    fig = Figure(pics)
    head(fig, pics)
    body(fig, pics)
    limbs(fig, pics)
    fig.rig = skeleton()
    return fig

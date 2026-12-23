"""Mallard: short, stout, proud. Built from a front and a back picture plus the portrait for the bill."""

import math

import numpy as np
from c3d.clumps import Mass, blown_up, lay, on_surface, shingles
from c3d.figure import Figure, fuse
from c3d.paint import ByClump, Flat, FromPictures, Over, edge, inside
from c3d.pictures import Pictures
from c3d.rig import Curtain, Rig, mirrored
from c3d.shapes import capsule, chain, curve, ellipsoid, facing, grid_faces, largest_piece, loft, rot, smax, smin, smooth, spread, surface, thicken, tube, vec
from scipy import ndimage as nd

HEIGHT = 1.25  # metres, to the top of the crest
HELD = "short_sword"
STYLE = "dragonbane"  # its setting, see config/styles
ACCEPT = {"outline_front": "Andreas asked for a slightly smaller head than the picture has"}
PAINTS = {
    "brown": ["#a87048", "#6b422b", "#835638"],
    "cream": ["#e8c096", "#b6865d", "#c69e7a"],
    "white": ["#f6e3cb"],
    "ink": ["#1f110f"],
    "orange": ["#dd9126", "#c06e1b", "#eeaf4b", "#7c3d0f"],
    "navy": ["#2f3a70", "#1d1e37", "#191a2d"],
    "red": ["#b8362f", "#6d2423", "#8c2d2a"],
    "linen": ["#ecc89f", "#ac855f"],
    "check": ["#e7701a", "#b65312"],
    "leather": ["#6e3a25", "#44231a"],
    "gold": ["#dc952a", "#f0b95a"],
    "earth": ["#5e3925", "#351f16", "#3f251a"],
    "web": ["#f18a25", "#df7517", "#a9510d", "#984408"],
}
TRUNK = ["Hips", "Spine", "Chest", "UpperChest"]
HAND = ["RightLowerArm", "RightHand", "RightThumbProximal", "RightThumbIntermediate"] + [f"Right{a}{b}" for a in ("Index", "Middle", "Ring") for b in ("Proximal", "Intermediate")]
SHRINK, PIVOT = 0.90, 0.985  # the head is a little smaller than in the picture, as Andreas asked


def flipped(points):
    return [(1024 - x, y) for x, y in points]


def head_field(p):
    """The bare head under the feathers, at picture size."""
    q = p.copy()
    q[:, 0] = np.abs(q[:, 0])
    d = ellipsoid(p, (0, 0.030, 1.235), (0.176, 0.185, 0.160))
    d = smin(d, ellipsoid(p, (0, 0.016, 1.135), (0.172, 0.168, 0.108)), 0.05)
    d = smin(d, ellipsoid(q, (0.100, -0.086, 1.124), (0.080, 0.080, 0.076)), 0.045)  # cheeks
    brow = chain(q, [(0.018, -0.150, 1.232), (0.078, -0.153, 1.266), (0.135, -0.114, 1.270), (0.172, -0.050, 1.258)], [0.022, 0.029, 0.019, 0.008])
    d = smin(d, brow, 0.035)
    d = smax(d, -ellipsoid(q, (0.074, -0.200, 1.214), (0.066, 0.040, 0.027)), 0.016)
    d = smin(d, ellipsoid(q, (0.072, -0.112, 1.213), (0.052, 0.052, 0.040)), 0.005)  # eyeballs
    return smin(d, capsule(p, (0, 0.012, 1.08), (0, 0.018, 0.95), 0.108, 0.088), 0.05)


def small(p):
    """Head points at picture size -> the smaller head."""
    q = np.array(p, float)
    return (q - vec(0, 0.012, PIVOT)) * SHRINK + vec(0, 0.012, PIVOT)


def big(p):
    return (np.asarray(p, float) - vec(0, 0.012, PIVOT)) / SHRINK + vec(0, 0.012, PIVOT)


# feather tips on the outline: (tip), (root), sideways bend, half width, in picture points
FRINGE = [
    ((344, 90), (424, 152), 26, 34),
    ((303, 152), (388, 196), 24, 36),
    ((280, 198), (366, 236), 16, 34),
    ((271, 298), (352, 238), -16, 34),
    ((273, 368), (346, 292), -14, 34),
    ((299, 418), (358, 338), -10, 32),
    ((334, 436), (392, 372), -8, 30),
]


def feathers():
    """A smooth head with the picture's own outline of curved points, turned round the head."""
    m = Mass()

    def point(i, angle, side, grow=1.0, drop=0, wide=1.0, thick=0.027, long=1.08, ridge=0.35):
        tip, root, bend, width = FRINGE[i]
        a, b = np.array(root, float), np.array(tip, float)
        b = a + (b - a) * long
        t = np.linspace(-0.12, 1, 18)
        k = np.clip(t, 0, 1)
        n = np.array([-(b - a)[1], (b - a)[0]]) / np.hypot(*(b - a))
        line = a + (b - a) * t[:, None] - n * (bend * 4 * k * (1 - k))[:, None]
        u = vec(math.sin(math.radians(angle)) * side, -math.cos(math.radians(angle)), 0)
        path = u * ((511 - line[:, 0]) / 1000 * grow * (1 + 0.13 * max(u[1], 0)))[:, None] + vec(0, 0.022, 0)
        path += (np.cross((0, 0, 1), u) * side) * (0.040 * k**1.5 * (angle < 170))[:, None]
        path[:, 2] = (1490 - line[:, 1] - drop - 5 * side * (i % 2)) / 1000
        m.add(path, width / 1000 * wide, thick, path - vec(0, 0.03, 1.22), int(angle == 100 and (i + (side < 0)) % 2 == 0), root=1.0, belly=0.14, ridge=ridge)

    for s in (1, -1):
        for i in range(2, len(FRINGE)):
            point(i, 80, s, 0.93, 4)
        for i in range(len(FRINGE)):  # just behind the picture's outline, seen in the gaps
            point(i, 100, s, 0.96, 26)
    # round the back: rows of broad feathers, the upper ones over the lower ones
    around = lambda n, a: np.linspace(a, 360 - a, n)
    shingles(
        m,
        head_field,
        (0, 0.025, 1.235),
        [
            (-0.105, around(6, 102), 0.10, 0.044, 0.030, (1, 0, 1)),
            (-0.035, around(7, 96), 0.13, 0.050, 0.034, (0, 1)),
            (0.035, around(6, 100), 0.14, 0.052, 0.034, (1, 0, 0)),
            (0.100, around(5, 108), 0.14, 0.052, 0.034, (0, 0, 1)),
        ],
    )
    # crown: swept back from the forehead
    for x, dx, length, tone in ((-0.085, -0.7, 0.17, 0), (0.085, 0.7, 0.17, 1), (0.0, 0.05, 0.20, 0)):
        root = on_surface(head_field, (x * 0.55, 0.0, 1.24), vec(x, -0.03, 0.16))
        m.add(lay(head_field, root, (dx, 1.0, 0.1), length, lift=0.055, flick=0.9, sweep=0.3 * np.sign(dx)), 0.050, 0.026, (0, 0.1, 1), tone, root=0.75)
    return m


# where the cream cheek ends on the side of the head: (depth y, height z), with feather points
CHEEK = [
    (-0.30, 1.215),
    (-0.075, 1.200),
    (-0.020, 1.186),
    (0.022, 1.150),
    (-0.016, 1.154),
    (0.018, 1.112),
    (-0.022, 1.118),
    (0.006, 1.076),
    (-0.034, 1.086),
    (-0.026, 1.040),
    (-0.052, 1.030),
    (-0.040, 0.90),
    (-0.30, 0.90),
]


def eyelids(fig, pics):
    """Hidden just under the surface; the blink shape pushes them out over the eyes."""
    for s, name in ((1, "L"), (-1, "R")):
        u, w = np.meshgrid(np.linspace(-1, 1, 11), np.linspace(-1, 1, 6))
        h = np.sqrt(np.maximum(1 - u**2, 0))
        x = s * (0.075 + 0.052 * u.ravel())
        z = 1.2135 + 0.023 * (w * (0.25 + 0.75 * h)).ravel() + s * 0.006 * u.ravel() * s
        y = np.array([on_surface(head_field, (a, -0.02, b), (0, -1, 0), 0.25)[1] for a, b in zip(x, z)])
        v = np.c_[x, y, z]
        f = facing(v, grid_faces(6, 11), (0, 0.05, 1.21))
        shut = np.zeros_like(v)
        shut[:, 1] = -0.0125
        v[:, 1] += 0.007
        paint = Over(Flat("#a87048"), (lambda p, n: edge(1.2135 - 0.012 - big(p)[:, 2], 0.0015), Flat("#1f110f")))
        fig.add(f"lid.{name}", small(v), f, paint, bones="Head", density=0.8, morphs={"blink": shut * SHRINK, f"blink_{name}": shut * SHRINK})


def bill(fig):
    """Long, thick at the root, with an upturned tip, as the portrait shows it from the side."""
    long, face = 0.225, -0.138
    s = lambda p: np.clip((face - p[:, 1]) / long, -0.4, 1.2)
    px = lambda t, v: curve(t, [(1490 - q) / 1000 for q in v])
    ridge = px([-0.4, 0, 0.12, 0.30, 0.50, 0.70, 0.86, 0.95, 1.0], [276, 281, 291, 311, 329, 339, 338, 342, 352])
    rim = px([-0.4, 0, 0.10, 0.25, 0.45, 0.70, 0.90, 1.0], [366, 367, 369, 372, 373, 370, 361, 358])
    half = curve([-0.4, 0, 0.10, 0.25, 0.45, 0.65, 0.82, 0.93, 1.0], [0.120, 0.135, 0.1365, 0.124, 0.110, 0.106, 0.102, 0.078, 0.02])
    under = px([-0.4, 0, 0.2, 0.45, 0.7, 0.88], [398, 400, 401, 397, 386, 372])

    # seen from the front, the root runs up between the eyes and curls at the corners of the mouth
    root = px([0, 0.022, 0.05, 0.075, 0.100, 0.118, 0.132, 0.145], [283, 292, 314, 326, 321, 316, 321, 334])
    mid = 0.0095

    def edge_line(p):
        return rim(s(p)) - 0.004 + 3.8 * (p[:, 0] - mid) ** 2 * np.interp(s(p), [0, 0.35, 1], [1, 0.75, 0.30])

    def upper(p):
        t, x = s(p), np.abs(p[:, 0] - mid)
        w, low = half(t), edge_line(p)
        k = np.clip(x / w, 0, 1.2)
        tip = low + (ridge(t) - rim(t)) * np.maximum(1 - k**2.3, 0) ** 0.62 + 0.006
        b = np.clip((t - 0.06) / 0.42, 0, 1)
        b = b * b * (3 - 2 * b)
        top = root(x) * (1 - b) + tip * b
        d = smax(x - w, p[:, 2] - top, 0.010)
        d = smax(d, low - 0.007 - p[:, 2], 0.008)
        return np.maximum(smax(d, face - long - p[:, 1], 0.02), p[:, 1] - face - 0.05) * 0.8

    def lower(p):
        t, x = s(p), np.abs(p[:, 0] - mid)
        w = half(t) * np.interp(t, [-0.4, 0.2, 0.9], [0.92, 0.90, 0.84])
        k = np.clip(x / w, 0, 1.2)
        low = edge_line(p) - 0.004 + (under(t) - rim(t)) * np.maximum(1 - k**2.6, 0) ** 0.6
        d = smax(x - w, low - p[:, 2], 0.008)
        d = smax(d, p[:, 2] - np.minimum(edge_line(p), root(x) - 0.010) + 0.003, 0.004)
        return np.maximum(smax(d, face - long * 0.90 - p[:, 1], 0.018), p[:, 1] - face - 0.05) * 0.8

    box = ((-0.16, -0.38, 1.07), (0.16, -0.06, 1.24))

    def nostril(p, n):
        q = big(p)
        x = np.abs(q[:, 0] - mid) - 0.026
        return edge(1 - np.hypot((x + 0.35 * (q[:, 2] - 1.176)) / 0.0062, (q[:, 2] - 1.176) / 0.0105), 0.08) * (n[:, 1] < 0.3)

    line = lambda p, n: edge(edge_line(big(p)) - 0.0035 - big(p)[:, 2], 0.0012) * (n[:, 2] < 0.2)
    v, f = surface(upper, *box, 0.0034)
    v, f = largest_piece(v, f)
    gape = lambda p, n: edge(np.abs(n[:, 2]) * np.sign(big(p)[:, 2] - edge_line(big(p)) + 0.009) - 0.72, 0.03) * edge(0.005 - np.abs(big(p)[:, 2] - edge_line(big(p)) + 0.003), 0.001)
    fig.add("bill", small(smooth(v, f, 3)), f, Over(Flat("#dd9126"), (nostril, Flat("#6a340e")), (line, Flat("#7c3d0f"))), tris=1500, bones="Head", density=1.3)
    v, f = surface(lower, *box, 0.0034)
    v, f = largest_piece(v, f)
    v = small(smooth(v, f, 3))
    p = fig.add(
        "jaw", v, f, Over(Flat("#c5781f"), (lambda p, n: edge(big(p)[:, 2] - edge_line(big(p)) + 0.009, 0.0012), Flat("#7c3d0f")), (gape, Flat("#8a2f22"))), tris=700, bones="Head", density=1.0
    )
    # the throat: the root of the lower bill once more, a little smaller and dark, which stays when the bill opens
    v2, f2 = surface(lambda q: np.maximum(lower(q) + 0.0025, face - 0.035 - q[:, 1]), *box, 0.0034)
    fig.add("throat", small(v2), f2, Flat("#5c1c18"), tris=160, bones="Head", density=0.5)
    turn = rot("x", 17)
    hinge = small(vec(0, face + 0.03, 1.150))
    p.morphs["jaw_open"] = (p.v - hinge) @ turn.T + hinge - p.v


def head(fig, pics):
    whole = [(250, 30), (770, 30), (770, 440), (612, 440), (585, 470), (560, 500), (480, 500), (455, 470), (415, 440), (250, 440)]
    beak = [
        (362, 318),
        (366, 304),
        (384, 297),
        (412, 298),
        (436, 318),
        (465, 316),
        (490, 292),
        (510, 276),
        (545, 276),
        (575, 298),
        (610, 322),
        (650, 315),
        (664, 335),
        (650, 365),
        (585, 392),
        (525, 410),
        (465, 396),
        (410, 360),
        (376, 338),
    ]
    eyes = [[(376, 250), (400, 246), (470, 258), (500, 270), (496, 292), (440, 300), (400, 290)], [(548, 270), (580, 258), (650, 246), (668, 252), (650, 280), (610, 300), (556, 292)]]
    neck = [(385, 398), (655, 398), (650, 520), (385, 520)]
    root = [(405, 330), (470, 300), (515, 262), (560, 300), (630, 330), (600, 420), (430, 420)]
    behind = [(250, 30), (770, 30), (790, 300), (770, 440), (640, 425), (590, 402), (512, 392), (434, 402), (384, 425), (250, 440), (230, 300)]
    pics.layer(
        "head",
        ["brown", "cream"],
        front=[whole],
        back=[behind],
        against=["check", "red", "navy"],
        holes=[beak],
        keep=eyes,
        force=[(neck, "cream"), (root, "cream"), ([(230, 325), (790, 325), (790, 470), (230, 470)], "brown", "back")],
        marks={"brown": "#855537"},
        shade=0.0,
    )
    v, f = surface(head_field, (-0.24, -0.24, 0.93), (0.24, 0.26, 1.42), 0.0052)
    m = feathers()
    # the outline itself, crest and all, is the picture's own
    rim = pics.cutout([whole], ["brown", "cream"], against=["navy", "red", "check", "orange"], low=[])
    depth = lambda x, z: 0.012 + 0.55 * np.maximum(np.abs(x) - 0.13, 0) + 0.10 * np.maximum(z - 1.36, 0)
    base = [(v, f), blown_up(rim, depth, 0.034, ((-0.27, -0.05, 1.03), (0.27, 0.17, 1.47)), soft=0.030)]
    v, f = fuse(*m.mesh(base), 0.0026)
    v, f = largest_piece(v, f)
    v = smooth(v, f, 1)
    face = FromPictures("head", fold=0.0, where=lambda p, n: p[:, 1] < 0.6)
    tuft = lambda p, n: (n[:, 1] < -0.35) & (p[:, 1] < 0.10)
    front = lambda p, n: np.maximum(edge(np.minimum(0.035 - p[:, 1], 0.152 - np.abs(p[:, 0])), 0.002), tuft(p, n))
    cheek = lambda p, n: inside(CHEEK, p[:, 1], p[:, 2], 0.002) * (np.abs(p[:, 0]) > 0.148)
    tones = ByClump(m, ["#a87048", "#97623f"], (v, f), Over(Flat("#855537"), (lambda p, n: edge(p[:, 2] - 1.31, 0.01), Flat("#a87048"))))
    under = lambda p, n: edge(np.minimum(np.minimum(1.075 - p[:, 2], 0.150 - np.abs(p[:, 0])), 0.02 - p[:, 1]), 0.003)
    paint = Over(tones, (front, face), (cheek, Flat("#e8c096")), (under, Flat("#e8c096")))
    seen = lambda p, n, pc: paint(big(p), n, pc)
    p = fig.add("head", small(v), f, seen, tris=8000, soften=3, bones="Head", density=lambda p: np.where((p[:, 1] < -0.06) & (np.abs(p[:, 0]) < 0.17), 2.6, 1.1))
    at = lambda x, y, z: tuple(small(vec(x, y, z)))
    p.shape("angry", (at(0.050, -0.158, 1.250), 0.038, (-0.004, -0.008, -0.016)))
    p.shape("hurt", (at(0.035, -0.158, 1.250), 0.034, (0, -0.002, 0.016)), (at(0.135, -0.120, 1.268), 0.036, (0, 0, -0.012)), (at(0.075, -0.160, 1.180), 0.026, (0, -0.003, 0.012)))
    p.shape("smile", (at(0.120, -0.150, 1.160), 0.034, (0.002, -0.004, 0.014)))
    eyelids(fig, pics)
    bill(fig)


# --- body --------------------------------------------------------------------------------
ROWS = np.array(
    [
        (486, 0.120, 0.095, 0.105),
        (500, 0.152, 0.108, 0.115),
        (517, 0.198, 0.120, 0.125),
        (533, 0.240, 0.128, 0.130),
        (548, 0.243, 0.134, 0.134),
        (575, 0.226, 0.140, 0.140),
        (600, 0.214, 0.146, 0.144),
        (650, 0.203, 0.153, 0.148),
        (700, 0.196, 0.160, 0.153),
        (755, 0.200, 0.174, 0.160),
        (790, 0.216, 0.184, 0.168),
        (812, 0.213, 0.182, 0.168),
        (840, 0.196, 0.172, 0.160),
    ],
    float,
)


def chest_y(x, z):
    """Front of the jerkin at a point, so that buttons and cloth lie on it."""
    py = 1490 - np.asarray(z) * 1000
    a, d = np.interp(py, ROWS[:, 0], ROWS[:, 1]), np.interp(py, ROWS[:, 0], ROWS[:, 2])
    return -d * np.maximum(1 - np.minimum(np.abs(x) / a, 1) ** 2.35, 0) ** (1 / 2.35)


def ring(c, r):
    return [(c[0] + r * math.cos(a), c[1] + r * math.sin(a)) for a in np.linspace(0, 6.28, 24)]


def body(fig, pics):
    t = np.linspace(0, 1, len(ROWS))
    py, a, front, back = (curve(t, ROWS[:, i]) for i in range(4))
    out = [
        (330, 505),
        (262, 532),
        (262, 560),
        (296, 600),
        (312, 660),
        (316, 760),
        (290, 795),
        (318, 835),
        (706, 835),
        (735, 795),
        (708, 760),
        (712, 660),
        (728, 600),
        (762, 560),
        (762, 532),
        (695, 505),
        (620, 560),
        (400, 560),
    ]
    rear = [(330, 490)] + out[1:14] + [(762, 532), (695, 490)]
    buttons = [(531, 670), (532, 729), (532, 788)]
    scarf = [(395, 470), (632, 470), (626, 575), (612, 592), (412, 592), (398, 575)]
    pics.layer("jerkin", ["navy", "red"], [out], [rear], against=["linen", "check", "gold", "cream"], holes=[ring(c, 19) for c in buttons] + [scarf])
    v, f = loft(lambda q: (0, 0, (1490 - py(q)) / 1000), a, front, back, lambda q: np.interp(py(q), [500, 540, 720, 780], [2.4, 3.3, 3.1, 2.35]), 44, 18)
    under = lambda p, n: edge(p[:, 2] - 0.962 + 0.25 * np.maximum(-p[:, 1] - 0.10, 0), 0.001)
    fig.add("jerkin", v, f, Over(FromPictures("jerkin", spread(v)), (under, Flat("#262e58"))), bones=TRUNK)
    for c in buttons:
        x, z = float(pics.x(c[0])), float(pics.z(c[1]))
        y = float(chest_y(x, z))
        b = surface(lambda p, x=x, y=y, z=z: ellipsoid(p, (x, y - 0.004, z), (0.0155, 0.012, 0.0155)), (x - 0.02, y - 0.02, z - 0.02), (x + 0.02, y + 0.012, z + 0.02), 0.0035)
        fig.add("button", *b, Flat("#dc952a"), tris=90, bones=TRUNK, metal=1.0, rough=0.4)
    # red bands round the arm holes
    q = np.linspace(0, 2 * math.pi, 28, endpoint=False)
    z = 0.866 + 0.098 * np.cos(q)
    x = np.interp(1490 - z * 1000, [520, 548, 575, 600, 650, 700, 760], [0.226, 0.240, 0.224, 0.211, 0.200, 0.193, 0.189])
    band = tube(np.c_[x, 0.104 * np.sin(q) * (1 - 0.10 * np.cos(q)), z], (0.009, 0.013), 8, (1, 0, 0), closed=True)
    fig.add("armhole", *band, Flat("#b8362f"), mirror=True, bones=["UpperChest", "LeftShoulder"])
    # stand-up collar, red outside in front and on top, navy inside
    pics.layer(
        "collar",
        ["red", "navy"],
        [[(340, 430), (400, 440), (440, 490), (445, 565), (400, 575), (340, 500)], [(684, 430), (624, 440), (588, 490), (583, 565), (620, 575), (684, 500)]],
        [[(335, 430), (690, 430), (660, 510), (365, 510)]],
    )
    th = [0, 45, 90, 125, 150]
    top = curve(th, [(0, 0.150, 1.054), (0.120, 0.108, 1.046), (0.166, 0.0, 1.033), (0.150, -0.088, 1.022), (0.086, -0.146, 0.997)])
    low = curve(th, [(0, 0.112, 0.968), (0.090, 0.082, 0.966), (0.130, 0, 0.960), (0.120, -0.090, 0.945), (0.094, -0.140, 0.918)])
    g = []
    for r in np.linspace(0, 1, 6):
        for w in np.linspace(-150, 150, 31):
            p = low(abs(w)) + (top(abs(w)) - low(abs(w))) * r
            p[:2] *= 1 - 0.05 * math.sin(math.pi * r)
            g.append(p * vec(1 if w >= 0 else -1, 1, 1))
    g = np.array(g)
    v, f, inside = thicken(g, facing(g, grid_faces(6, 31), (0, 0, 0.98)), 6, 31, 0.014)
    rim = lambda p, n: edge(p[:, 2] - np.interp(np.degrees(np.arctan2(np.abs(p[:, 0]), p[:, 1])), th, top(np.array(th))[:, 2]) + 0.030, 0.001)
    outer = Over(Flat("#2f3a70"), (rim, Flat("#b8362f")), (lambda p, n: edge(np.degrees(np.arctan2(np.abs(p[:, 0]), p[:, 1])) - 128, 0.4), Flat("#b8362f")))
    into = lambda p, n: ((n[:, :2] * p[:, :2]).sum(1) < 0).astype(float)
    fig.add("collar", v, f, Over(outer, (into, Flat("#262e58"))), bones="UpperChest")
    kerchief(fig, pics)
    belt(fig, pics)
    skirt(fig, pics)


def kerchief(fig, pics):
    area = [
        (400, 440),
        (425, 435),
        (500, 500),
        (540, 500),
        (595, 435),
        (618, 440),
        (622, 470),
        (590, 520),
        (560, 545),
        (614, 600),
        (620, 645),
        (605, 695),
        (550, 650),
        (522, 560),
        (500, 630),
        (406, 692),
        (405, 640),
        (425, 590),
        (480, 545),
        (430, 520),
        (395, 470),
    ]
    pics.layer("scarf", ["linen", "check"], [area], [[(400, 425), (620, 425), (610, 452), (410, 452)]], against=["navy", "red", "ink"], shade=0.8)
    a = np.linspace(0, 2 * math.pi, 36, endpoint=False)
    c = np.cos(a)
    path = np.c_[0.104 * np.sin(a), 0.012 + 0.106 * c - 0.030 * (c < 0) * c**2, 1.008 + 0.034 * c]
    w = 0.026 - 0.004 * c
    fig.add("scarf", *tube(path, np.c_[w, w * 0.9], 10, closed=True), FromPictures("scarf", lambda z: 0 * z + 0.135), bones=["UpperChest", "Neck"])
    k = (float(pics.x(518)), -0.160, float(pics.z(530)))
    v, f = surface(lambda p: ellipsoid(p, k, (0.032, 0.026, 0.032)), vec(*k) - 0.04, vec(*k) + 0.04, 0.005)
    front = FromPictures("scarf", where=lambda p, n: np.ones(len(p)))
    fig.add("knot", v, f, front, tris=220, bones="UpperChest")
    # the two tails: flat cloth, thick in the middle, cut to the picture's outline
    view = pics.view["front"]
    near = pics.palette.classify(nd.uniform_filter(view.rgb, (3, 3, 1)), ["linen", "check", "navy", "red", "ink"])
    cloth = np.isin(near, pics.palette.ids(["linen", "check"])) & view.solid
    for i, poly in enumerate(([(512, 540), (480, 535), (400, 600), (400, 700), (505, 650)], [(520, 540), (580, 535), (625, 600), (620, 700), (520, 630)])):
        m = nd.binary_closing(nd.binary_opening(pics.region([poly]) & cloth, iterations=3), iterations=8)
        lab, n = nd.label(nd.binary_fill_holes(m))
        m = lab == 1 + np.argmax(nd.sum(m, lab, range(1, n + 1)))
        e = nd.gaussian_filter((nd.distance_transform_edt(m) - nd.distance_transform_edt(~m)).astype(np.float32), 2.0) / 2000

        def cloth_field(p, e=e):
            q = nd.map_coordinates(e, [pics.py(p[:, 2]) * 2, pics.px(p[:, 0]) * 2], order=1, mode="nearest")
            y = chest_y(p[:, 0], p[:, 2]) - 0.012 - 0.012 * np.clip((p[:, 2] - 0.86) / 0.08, 0, 1)
            return (np.abs(p[:, 1] - y) - 0.42 * q - 0.005 * np.clip(q / 0.006, -1, 1)) / 1.09

        xs = pics.x(np.array(poly)[:, 0])
        v, f = surface(cloth_field, (xs.min() - 0.01, -0.24, 0.775), (xs.max() + 0.01, -0.10, 0.965), 0.0050)
        v, f = largest_piece(v, f)
        fig.add(f"scarf_tail.{'RL'[i]}", smooth(v, f, 2), f, front, tris=360, bones=TRUNK)


def belt(fig, pics):
    hole = [(450, 820), (580, 820), (580, 935), (450, 935)]
    strap = [[(300, 826), (720, 826), (720, 915), (300, 915)]]
    pics.layer("belt", ["leather"], strap, strap, against=["navy", "red", "gold", "ink"], holes=[hole], shade=0.6)
    t = [0, 0.12, 0.25, 0.75, 0.88, 1]
    py, k = curve(t, [828, 830, 836, 900, 907, 909]), curve(t, [0.190, 0.2035, 0.2065, 0.2065, 0.2035, 0.190])
    v, f = loft(lambda q: (0, 0, (1490 - py(q)) / 1000), k, lambda q: k(q) * 0.925, lambda q: k(q) * 0.86, 2.35, 40, 7, caps=False)
    holes = lambda p, n: edge(0.0068 - np.hypot(np.abs(p[:, 0]) - 0.135, p[:, 2] - 0.617), 0.0007) * (p[:, 1] < 0)
    fig.add("belt", v, f, Over(FromPictures("belt", spread(v, 8)), (holes, Flat("#1f110f"))), bones="Hips")
    bx, bz = float(pics.x(515.5)), float(pics.z(878))

    def frame(p):
        x, z = p[:, 0] - bx, p[:, 2] - bz
        y = p[:, 1] + 0.201 - 0.9 * x * x
        r = lambda hx, hz, q: np.hypot(np.maximum(np.abs(x) - hx + q, 0), np.maximum(np.abs(z) - hz + q, 0)) - q
        d = np.maximum(r(0.0605, 0.055, 0.016), -r(0.038, 0.036, 0.008))
        pin = capsule(np.c_[x, y, z], (-0.050, -0.004, 0), (-0.018, -0.004, 0), 0.0085)
        return np.minimum(smax(d, np.abs(y) - 0.0095, 0.006), pin)

    v, f = surface(frame, (bx - 0.075, -0.225, bz - 0.07), (bx + 0.075, -0.17, bz + 0.07), 0.0036)
    fig.add("buckle", v, f, Flat("#dc952a"), tris=620, bones="Hips", metal=1.0, rough=0.4)


def skirt(fig, pics):
    pics.layer(
        "skirt",
        ["navy", "red"],
        [[(318, 895), (706, 895), (792, 1040), (700, 1090), (552, 1108), (512, 950), (472, 1108), (330, 1090), (232, 1040)]],
        [[(318, 895), (706, 895), (792, 1040), (645, 1086), (512, 1060), (380, 1086), (232, 1040)]],
        against=["earth", "brown", "linen"],
        holes=[[(450, 820), (580, 820), (580, 935), (450, 935)]],
    )
    rows, cols, g, half = 8, 53, [], []
    for t in np.linspace(0, 1, rows):
        hw = 0.196 + 0.083 * t**0.92
        slit = math.asin(np.interp(t, [0, 0.24, 1], [0, 0.004, 0.046]) / hw)
        for u in np.linspace(-1, 1, cols):
            s = 1 if u >= 0 else -1
            q = slit + (math.pi - slit) * (1 - abs(u))
            x, c = hw * math.sin(q), -math.cos(q)
            depth = (0.170 + 0.062 * t) if c < 0 else (0.158 + 0.077 * t)
            ax = abs(x)
            hem = np.interp(ax, [0, 0.045, 0.15, 0.24, 0.279], [1106, 1104, 1090, 1062, 1038]) if c < 0 else np.interp(ax, [0, 0.06, 0.137, 0.22, 0.279], [1057, 1066, 1083, 1062, 1038])
            g.append((s * x, depth * np.sign(c) * abs(c) ** 0.86, (1490 - (893 + (hem - 893) * t)) / 1000))
            half.append(hw)
    g = np.array(g)
    v, f, inside = thicken(g, facing(g, grid_faces(rows, cols), (0, 0, 0.6)), rows, cols, 0.013)
    cloth = FromPictures("skirt", lambda z: np.interp(z, [0.44, 0.60], [0.279, 0.196]))
    into = lambda p, n: ((n[:, :2] * p[:, :2]).sum(1) < 0).astype(float)
    fig.add("skirt", v, f, Over(cloth, (into, Flat("#5a2030"))), bones="Skirt")


def limbs(fig, pics):
    arm = [(262, 556), (300, 560), (330, 705), (290, 760), (290, 830), (262, 880), (225, 875), (160, 826), (140, 855), (98, 830), (96, 780), (130, 765), (130, 715), (165, 705), (175, 670)]
    pics.layer("sleeve", ["linen"], [arm], [flipped(arm)], against=["navy", "red", "brown"])
    k = np.array(
        [
            (0, 326, 565, 28, 30),
            (0.06, 308, 580, 44, 30),
            (0.16, 279, 610, 55, 29),
            (0.32, 250, 655, 62, 27),
            (0.48, 226, 706, 64, 25),
            (0.52, 218, 722, 70, 20),
            (0.56, 212, 738, 77, 17),
            (0.63, 206, 757, 79, 15),
            (0.67, 202, 768, 78, 14),
            (0.70, 199, 776, 86, 13),
            (0.75, 195, 790, 93, 12),
            (0.86, 186, 822, 90, 12),
            (0.95, 181, 846, 80, 13),
            (1, 179, 853, 68, 14),
        ],
        float,
    )
    cx, cy, hw, lean = (curve(k[:, 0], k[:, i]) for i in (1, 2, 3, 4))
    dep = curve([0, 0.08, 0.22, 0.5, 0.62, 0.75, 0.9, 1], [0.050, 0.074, 0.084, 0.076, 0.084, 0.094, 0.092, 0.066])
    v, f = loft(lambda t: (float(pics.x(cx(t))), 0.004 - 0.012 * t, float(pics.z(cy(t)))), lambda t: hw(t) / 1000, dep, dep, 2.1, 22, 26, tilt=lambda t: -math.radians(lean(t)))
    fig.add("sleeve", v, f, FromPictures("sleeve"), mirror=True, bones=["RightShoulder", "RightUpperArm", "RightLowerArm"])
    # forearm and hand: three fingers and a thumb
    P = lambda px, py, y=0.0: (float(pics.x(px)), y, float(pics.z(py)))

    def hand(p):
        d = chain(p, [P(178, 835, -0.006), P(170, 870, -0.010), P(156, 912, -0.014)], [0.050, 0.047, 0.041])
        d = smin(d, ellipsoid(p, P(143, 950, -0.018), (0.054, 0.032, 0.054), rot("y", -8)), 0.03)
        fingers = [
            ([P(104, 968, -0.016), P(84, 1010, -0.024), P(80, 1052, -0.040)], [0.0245, 0.0220, 0.0180]),
            ([P(127, 985, -0.020), P(114, 1036, -0.030), P(114, 1082, -0.048)], [0.0255, 0.0235, 0.0200]),
            ([P(157, 985, -0.020), P(152, 1036, -0.030), P(152, 1080, -0.048)], [0.0255, 0.0235, 0.0205]),
        ]
        for pts, r in fingers:
            d = smin(d, chain(p, pts, r, 0.01), 0.003)
        d = smin(d, chain(p, [P(178, 932, -0.030), P(204, 966, -0.052), P(212, 1008, -0.066)], [0.031, 0.026, 0.0205], 0.01), 0.016)
        # soft creases between the fingers
        for a, b in ((P(96, 990, -0.05), P(99, 1050, -0.06)), (P(134, 990, -0.05), P(133, 1060, -0.065))):
            d = smax(d, -capsule(p, a, b, 0.0075), 0.006)
        return d

    m = Mass()
    for a, b in (((128, 862), (103, 906)), ((114, 896), (92, 938))):
        m.add(np.linspace(P(*a, -0.01), P(*b, -0.012), 10), 0.020, 0.010, (-1, 0, 0.3) if a[0] < 170 else (1, 0, 0.3), 0)
    v, f = surface(hand, (-0.47, -0.12, 0.36), (-0.26, 0.06, 0.68), 0.0036)
    v, f = fuse(*m.mesh([(v, f)]), 0.0032)
    palm = [(130, 850), (205, 870), (240, 1000), (225, 1040), (190, 1030), (175, 1100), (85, 1105), (55, 1050), (60, 960)]
    pics.layer("hand", ["brown"], [palm], [flipped(palm)], against=["linen", "navy", "red"], marks={"brown": "#875839"}, shade=0)
    fig.add("hand", smooth(v, f, 2), f, FromPictures("hand"), tris=1500, mirror=True, bones=HAND, density=1.1)
    # trousers
    leg = [(262, 1040), (512, 1040), (514, 1125), (490, 1180), (470, 1240), (440, 1262), (430, 1300), (284, 1292), (282, 1258), (232, 1185)]
    pics.layer("trousers", ["earth"], [leg], [flipped(leg)], against=["navy", "red", "web"])
    k = np.array(
        [
            (0, 900, 330, 522, 0.11, 0.11),
            (0.12, 960, 300, 524, 0.135, 0.135),
            (0.3, 1040, 262, 524, 0.148, 0.150),
            (0.42, 1100, 250, 518, 0.150, 0.155),
            (0.52, 1140, 242, 505, 0.150, 0.155),
            (0.62, 1182, 234, 486, 0.146, 0.150),
            (0.72, 1215, 248, 474, 0.132, 0.138),
            (0.80, 1243, 270, 455, 0.108, 0.112),
            (0.845, 1258, 286, 436, 0.078, 0.082),
            (0.87, 1264, 281, 434, 0.079, 0.082),
            (0.96, 1290, 283, 430, 0.077, 0.080),
            (1, 1298, 300, 410, 0.055, 0.058),
        ],
        float,
    )
    py, xl, xr, df, db = (curve(k[:, 0], k[:, i]) for i in range(1, 6))
    v, f = loft(lambda t: (float(pics.x((xl(t) + xr(t)) / 2)), 0.0, float(pics.z(py(t)))), lambda t: (xr(t) - xl(t)) / 2000, df, db, 2.25, 26, 24)
    fig.add("trousers", v, f, FromPictures("trousers", spread(v, centre=v[:, 0].mean()), v[:, 0].mean()), mirror=True, bones=["Hips", "RightUpperLeg", "RightLowerLeg"])
    feet(fig, pics)
    # tail feathers under the hem at the back
    back = lambda px: -(px - 512) / 1000
    m = Mass()
    for tip, width, y, root, tone in (
        ((512, 1200), 0.040, 0.285, 512, 0),
        ((470, 1160), 0.038, 0.262, 494, 1),
        ((556, 1160), 0.038, 0.268, 530, 1),
        ((424, 1143), 0.036, 0.250, 470, 0),
        ((604, 1143), 0.036, 0.250, 554, 0),
    ):
        a, b = vec(back(root), 0.150, 0.480), vec(back(tip[0]), y, float(pics.z(tip[1])))
        t = np.linspace(0, 1, 12)[:, None]
        m.add(a + (b - a) * t + vec(0, 0.030, 0) * 4 * t * (1 - t), width, 0.017, (0, 1, 0.15), tone, belly=0.5)
    v, f = fuse(*m.mesh(), 0.0045)
    v = smooth(v, f, 2)
    fig.add("tail", v, f, ByClump(m, ["#a87048", "#8f5d3b"], (v, f)), tris=700, bones="Tail")


def feet(fig, pics):
    """Bare webbed feet, flat on the ground: three toes with claws and skin between them."""
    hip = float(pics.x(346))
    toes = [((-0.182, -0.140), 0.019), ((-0.055, -0.245), 0.020), ((0.082, -0.205), 0.019)]  # as wide as in the picture

    def foot(p):
        x, y, z = p[:, 0] - hip, p[:, 1], p[:, 2]
        q = np.c_[x, y, z]
        # web: a fan between the toes, scalloped at the front edge
        a = np.degrees(np.arctan2(x + 0.02, -y))
        reach = np.interp(a, [-70, -52, -32, -11, 6, 22, 38], [0.06, 0.212, 0.182, 0.236, 0.186, 0.208, 0.06])
        fan = np.hypot(x, y) - reach
        web = smax(fan, np.abs(z - 0.010) - 0.0065 - 0.02 * np.clip(1 - np.hypot(x, y) / 0.16, 0, 1), 0.008)
        web = np.maximum(web, y - 0.01)
        d = web
        for (tx, ty), r in toes:
            d = smin(d, chain(q, [(0, -0.008, 0.056), (tx * 0.5, ty * 0.5, 0.034), (tx * 0.93, ty * 0.93, 0.0185)], [0.030, 0.022, r - 0.001], 0.01), 0.014)
        d = smin(d, capsule(q, (0, 0.0, 0.050), (0.006, 0.062, 0.020), 0.030, 0.018), 0.02)
        shin = chain(q, [(0.004, 0.006, 0.225), (0.003, 0.006, 0.165), (0, 0.004, 0.110), (0, 0, 0.066)], [0.040, 0.033, 0.029, 0.036])
        return np.maximum(smin(d, shin, 0.026), 0.0008 - z)

    v, f = surface(foot, (hip - 0.24, -0.29, -0.004), (hip + 0.13, 0.10, 0.232), 0.0046)
    v, f = largest_piece(v, f)
    v = smooth(v, f, 2)
    v[:, 2] = np.maximum(v[:, 2], 0)
    web = lambda p, n: edge(0.0215 - p[:, 2] - 0.05 * np.clip(0.1 - np.hypot(p[:, 0] - hip, p[:, 1]), 0, 1), 0.002) * (n[:, 2] > 0.5)
    fig.add("foot", v, f, Over(Flat("#ee8a28"), (web, Flat("#dc7418"))), tris=1500, mirror=True, bones=["RightLowerLeg", "RightFoot", "RightToes"])


def skeleton():
    P = lambda px, py, y=0.0: ((px - 511.5) / 1000, y, (1490 - py) / 1000)
    joints = {
        "Hips": (0, 0.0, 0.600),
        "Spine": (0, 0.0, 0.665),
        "Chest": (0, 0.0, 0.755),
        "UpperChest": (0, 0.0, 0.850),
        "Neck": (0, 0.008, 0.965),
        "Head": (0, 0.012, 1.030),
        "RightShoulder": (-0.060, 0.0, 0.915),
        "RightUpperArm": P(322, 578),
        "RightLowerArm": P(222, 745, 0.006),
        "RightHand": P(161, 905, -0.012),
        "RightThumbProximal": P(182, 938, -0.034),
        "RightThumbIntermediate": P(204, 968, -0.053),
        "RightIndexProximal": P(158, 983, -0.020),
        "RightIndexIntermediate": P(152, 1036, -0.030),
        "RightMiddleProximal": P(128, 985, -0.020),
        "RightMiddleIntermediate": P(114, 1036, -0.030),
        "RightRingProximal": P(104, 970, -0.016),
        "RightRingIntermediate": P(84, 1012, -0.024),
        "RightUpperLeg": P(425, 925),
        "RightLowerLeg": P(362, 1185, -0.012),
        "RightFoot": P(346, 1424, 0.004),
        "RightToes": P(338, 1462, -0.100),
    }

    def hang(a, t):
        w = 0.196 + 0.083 * t**0.92
        c = -math.cos(math.radians(a))
        d = (0.170 + 0.062 * t) if c < 0 else (0.158 + 0.077 * t)
        return (w * math.sin(math.radians(a)), d * np.sign(c) * abs(c) ** 0.86, 0.590 - 0.175 * t)

    skirt_ = Curtain("Skirt", "Hips", [22, 68, 114, 160, 200, 246, 292, 338], hang, links=2, blend=0.18, quick=70, gap=True)
    tail = ("Tail", "Hips", [(0, 0.150, 0.480), (0, 0.225, 0.385), (0, 0.285, 0.295)], 0.0, 160)
    return Rig(mirrored(joints), [skirt_], [tail], stance=dict(belly=0.06, broad=1.25, apart=1.28, heel=0.075))


def build(folder):
    pics = Pictures(folder, PAINTS, centre=512, ground=1490)
    fig = Figure(pics)
    head(fig, pics)
    body(fig, pics)
    limbs(fig, pics)
    fig.rig = skeleton()
    return fig

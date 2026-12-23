"""What every human, elf, dwarf and halfling shares: a head fitted to the drawn face, eyes that blink,
expressions, hands, boots and the skeleton. A recipe adds what is special: hair, clothes and drawn strokes.
"""

import copy
import math

import numpy as np
from scipy.spatial import cKDTree

from .clumps import lay, on_surface
from .dress import boot, part_of, relax, reshape
from .figure import rounded
from .paint import Flat, Over, edge, inside
from .portrait import POINTS, Face, mouth_inside, on_skin, spread_over
from .rig import Curtain, Follow, Rig, joints_of
from .shapes import curve, ellipsoid, facing, grid_faces, largest_piece, normals, smax, smin, surface, vec

SKIN_POINTS = 13380  # points of the base body that are skin; the eyes come after them
ARM_END = ("LowerArm", "Hand", "Thumb", "Index", "Middle", "Ring", "Little")
EXPRESSIONS = {
    "smile": {"face-mouth-corner-puller": 1, "face-mouth-elevation": 0.2},
    "frown": {"face-mouth-depression": 1, "face-eyebrows-left-down": 0.6, "face-eyebrows-right-down": 0.6},
    "angry": {"face-eyebrows-left-down": 1, "face-eyebrows-right-down": 1, "face-eye-left-slit": 0.5, "face-eye-right-slit": 0.5, "face-nose-compression": 0.6},
    "surprise": {"face-eyebrows-left-up": 1, "face-eyebrows-right-up": 1, "face-eye-left-opened-up": 0.8, "face-eye-right-opened-up": 0.8},
    "hurt": {"face-eyebrows-left-inner-up": 1, "face-eyebrows-right-inner-up": 1, "face-eye-left-slit": 0.6, "face-eye-right-slit": 0.6, "face-mouth-depression": 0.6},
    "jaw_open": {"face-mouth-open": 0.8},
}


def unit(a):
    a = np.asarray(a, float)
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


class Human:
    """marks: the traced face, see portrait.POINTS. body: the mix of base bodies to start from.

    big: how much larger than life head and hands are, so that they read from the fight camera.
    build: other proportions, see dress.reshape. The head stays as fitted; only big changes its size.
    """

    def __init__(self, marks, body, big=1.09, build=None, arm=20, leg=5):
        self.big = big
        self.face = Face(marks, body)
        self.p = copy.deepcopy(self.face.person)
        before = self.p.v[POINTS["tip"]].copy()
        if build:
            reshape(self.p, build)
        relax(self.p, arm, leg)
        self.shift = self.p.v[POINTS["tip"]] - before  # the head moved with the body under it
        self.face.centre = self.face.centre + self.shift
        self.j = joints_of(self.p)
        self.pivot = self.j["Head"] + vec(0, 0.02, -0.02)
        self.neck = self.j["Neck"][2]
        self.waist = self.j["Spine"][2] + 0.015
        self.skin = self.p.v[:SKIN_POINTS]

    # the head is modelled at its fitted size, where the picture lies on it, and put on at its final size
    def grown(self, v):
        return (np.asarray(v, float) - self.pivot) * self.big + self.pivot

    def bare(self, v):
        return (np.asarray(v, float) - self.pivot) / self.big + self.pivot

    def seen(self, q):
        """Picture points for points on the finished head."""
        return self.face.project(np.where(q[:, 2:] > self.neck + 0.05, self.bare(q), q))

    def share(self, *names):
        """How much each point of the skin belongs to bones with these words in their names."""
        return part_of(self.p, *names)[:SKIN_POINTS]

    def limb(self, *names):
        """For the bones of a sleeve or a cuff: follow only the points of these parts of the body."""
        i = np.flatnonzero(self.share(*names) > 0.5)
        return Follow(self.skin[i], i)

    def grown_person(self):
        """The body with the larger head, for finding which bones each point follows."""
        p = copy.copy(self.p)
        k = np.clip((p.v[:, 2] - self.neck + 0.01) / 0.06, 0, 1)[:, None]
        p.v = p.v * (1 - k) + self.grown(p.v) * k
        return p


def head(fig, me, skin, strokes, lip="#7a3421", mouth="#5c2019", hidden=None, wide=0.13, shape=None, cover=()):
    """The head, the eyes and the eyelids.

    strokes: [(outline in picture points, colour)], laid on in this order. lip: colour of the line
    where the lips meet. hidden: skin points that hair covers from every side. shape(v): a last
    change to the points of the head, for noses and ears the base body cannot make. cover: strokes
    laid over the mouth as well, where a beard shows only the skin under the lip.
    """
    p, face, neck = me.p, me.face, me.neck
    if shape:
        p.v = shape(p.v)
        me.skin = p.v[:SKIN_POINTS]
    lips = me.lips = _lips(me)
    # the hollow behind the lips is made lower, or it comes out under a short chin
    i, middle = mouth_inside(), lips.mean(0)
    p.v[i, 2] -= (p.v[i, 2] - middle[2]) * 0.5 * np.clip((p.v[i, 1] - lips[:, 1].min() - 0.006) / 0.02, 0, 1)
    grow = np.clip((p.v[:, 2] - (neck - 0.01)) / 0.06, 0, 1)[:, None]
    big = p.v * (1 - grow) + me.grown(p.v) * grow
    keep = (part_of(p, "Head", "Jaw", "Neck", "Chest", "Shoulder") > 0.5) & (p.v[:, 2] > neck - 0.13) & (np.abs(p.v[:, 0]) < wide)
    if hidden is not None:
        keep &= ~hidden
    v, f, used = p.piece(keep)
    back = lambda q: np.where(q[:, 2:] > neck + 0.05, me.bare(q), q)

    def drawn(poly):
        return lambda q, n: inside(poly, *me.seen(q).T, 0.5) * edge(face.facing(n) - 0.15, 0.05)

    line = lambda q, n: _lip_line(back(q), n, lips)
    # what lies inside the closed mouth is dark, so that the mouth can open
    lining = np.isin(used, mouth_inside()).astype(float)
    close = (np.abs(big[used] - me.grown(middle)) < 0.20).all(1)
    inner = on_skin(big[used], f[close[f].all(1)], lining)

    def within(q, n):
        out, near = np.zeros(len(q)), (np.abs(q - me.grown(middle)) < [0.05, 0.12, 0.07]).all(1)
        out[near] = inner(q[near])
        return edge(out - 0.5, 0.08)

    paint = Over(Flat(skin), *((drawn(o), Flat(c)) for o, c in strokes), (within, Flat(mouth)), (line, Flat(lip)), *((drawn(o), Flat(c)) for o, c in cover))
    front = lambda q: np.where((q[:, 1] < -0.07) & (q[:, 2] > neck + 0.09), 3.2, 0.7)
    at = me.grown(p.v[[POINTS["tip"]]])[0]
    egg = rounded(at + vec(0, 0.115, 0.02), (0.075, 0.105, 0.125), 0.62, spare=[(at, 0.030), (me.grown(lips.mean(0)), 0.016), (at + vec(0, 0.10, -0.16), 0.075)])
    shapes = {k: p.morph(used, m) * me.big for k, m in EXPRESSIONS.items()}
    fig.add("head", big[used], f, paint, bones="body", density=front, morphs=shapes, proxy=egg)


def ears(fig, me, skin, shade, high=0.052, wide=0.036, flare=28):
    """Large simple ears in place of the fitted ones, for drawings where they stand out from the hair."""
    for s, n in ((1, "L"), (-1, "R")):
        a, b = (me.p.v[POINTS[f"ear.{k}.{n}"]] for k in ("top", "low"))
        o = (a + b) / 2 + vec(0.004 * s, 0.006, 0)
        t = math.radians(flare)
        out, back, up = vec(math.cos(t) * s, -math.sin(t), 0), vec(math.sin(t) * s, math.cos(t), 0), unit(a - b) * vec(0.3, 1, 1)
        up = unit(up - back * (up @ back))
        local = lambda q, o=o, out=out, back=back, up=up: np.c_[(q - o) @ out, (q - o) @ back, (q - o) @ up]

        def shell(q, local=local):
            p = local(q)
            low = np.clip(-p[:, 2] / (high / 2), 0, 1)
            p[:, 1] += 0.18 * high * low  # the lobe lies further forward
            d = ellipsoid(p, (0, 0, 0), (0.0105, wide / 2 * 1.05, high / 2))
            hollow = ellipsoid(p, (0.0115, -0.004, 0.004), (0.0100, wide / 2 * 0.66, high / 2 * 0.66))
            root = ellipsoid(p, (-0.008, -wide * 0.24, 0), (0.014, wide * 0.30, high * 0.34))
            return smax(smin(d, root, 0.004), -hollow, 0.003)

        deep = lambda q, n, local=local: (
            edge(1 - np.hypot((local(q)[:, 1] + 0.004 + 0.18 * high * np.clip(-local(q)[:, 2] / (high / 2), 0, 1)) / (wide / 2 * 0.56), (local(q)[:, 2] - 0.004) / (high / 2 * 0.58)), 0.03)
            * (local(q)[:, 0] > -0.002)
        )
        v, f = surface(shell, o - 0.045, o + 0.045, 0.0022)
        w = Over(Flat(skin), (deep, Flat(shade)))
        fig.add(f"ear.{n}", me.grown(v), f, lambda q, n, pc, w=w: w(me.bare(q), n, pc), tris=520, bones="Head", density=1.8)


def _lips(me):
    """The lip line on the finished body: found on the face as it was fitted, then moved along."""
    left, right = (me.p.v[POINTS[n]] - me.shift for n in ("mouth.L", "mouth.R"))
    return me.face.mouth(left, right) + me.shift


def _lip_line(a, n, lips):
    """One brush line where the lips meet, with little hooks at the corners."""
    x, z = a[:, 0], a[:, 2]
    near = (a[:, 1] < lips[:, 1].max() + 0.012) & (n[:, 1] < 0.6)
    half = np.interp(x, lips[:, 0], np.interp(np.linspace(0, 1, len(lips)), [0, 0.06, 0.5, 0.94, 1], [0.0016, 0.0013, 0.0011, 0.0013, 0.0016]))
    over = np.maximum(np.maximum(lips[0, 0] - x, x - lips[-1, 0]), 0)
    return edge(half - np.hypot(np.abs(z - np.interp(x, lips[:, 0], lips[:, 2])), over), 0.0004) * near


def eyes(fig, me, iris, lid, ink="#1f1210", white="#f7e7d2", gaze=(0.03, -0.04), size=(30, 16)):
    """Two eyeballs and the lids that close over them. size: iris and pupil, degrees from the middle."""
    p = me.p
    grow = me.grown(p.v)
    for s, name in ((1, "L"), (-1, "R")):
        _, f, used = p.piece((np.arange(len(p.v)) >= SKIN_POINTS) & (p.v[:, 0] * s > 0))
        v = grow[used]
        c = v.mean(0)
        r = np.linalg.norm(v - c, axis=1).max()
        look = unit(vec(gaze[0] * -s, -1, gaze[1]))
        off = lambda q, c=c, look=look: np.degrees(np.arccos(np.clip(unit(q - c) @ look, -1, 1)))
        ring = lambda q, n, off=off: edge(size[0] - off(q), 1.0)
        pupil = lambda q, n, off=off: edge(size[1] - off(q), 1.0)
        shine = lambda q, n, c=c, r=r: edge(0.0014 - np.linalg.norm(q - (c + r * vec(-0.22, -0.95, 0.24)), axis=1), 0.0003)
        fig.add(f"eye.{name}", v, f, Over(Flat(white), (ring, Flat(iris)), (pupil, Flat(ink)), (shine, Flat("#fff6e8"))), bones="Head", density=3.0, rough=0.35)
        _eyelid(fig, name, c, r, look, lid, ink)


def _eyelid(fig, name, c, r, gaze, skin, ink):
    """A cap that waits under the brow and rolls down over the eyeball."""
    up, down = np.meshgrid(np.radians(np.linspace(-78, 78, 11)), np.radians(np.linspace(0, 62, 6)))
    side = unit(np.cross(gaze, (0, 0, 1)))
    top = np.cross(side, gaze)

    def cap(tilt, grow):
        a = down.ravel() * np.cos(up.ravel()) ** 0.5 + math.radians(tilt)
        d = np.cos(up.ravel())[:, None] * (np.cos(a)[:, None] * gaze + np.sin(a)[:, None] * top) + np.sin(up.ravel())[:, None] * side
        return c + d * r * grow

    v, shut = cap(58, 0.985), cap(-24, 1.045)
    f = facing(v, grid_faces(6, 11), c)
    lash = spread_over(v, (np.arange(66) < 11).astype(float))
    fig.add(f"lid.{name}", v, f, Over(Flat(skin), (lambda q, n: edge(lash(q) - 0.62, 0.05), Flat(ink))), bones="Head", density=1.6, morphs={"blink": shut - v, f"blink_{name}": shut - v})


def scalp(me, hairline, nape, lift=(0.024, 0.016, 0.034), rise=0.4):
    """The skull under the hair, in fitted size: (skull field, field of the part that carries hair, its middle).

    hairline: picture points from one side of the face to the other, by rising x. nape: how far under
    the middle the hair ends behind the ears and at the back of the neck. lift: thickness of the
    hair at the sides, at the back and on top. rise: how much thicker it gets per
    metre above the drawn hairline.
    """
    top = me.skin[me.skin[:, 2] > me.j["Head"][2] + 0.07]
    c, r = (top.min(0) + top.max(0)) / 2, np.ptp(top, axis=0) / 2
    middle = vec(0, c[1], me.j["Head"][2] + 0.095)
    rz = me.skin[:, 2].max() - middle[2]
    line_x, line_y = np.array(hairline, float).T
    k = me.face.pose[3] * 1000

    def egg(q):
        d = ellipsoid(q, middle + vec(0, 0.006, 0), (r[0] + lift[0], r[1] + lift[1], rz + lift[2]))
        return smin(d, ellipsoid(q, middle + vec(0, 0.040, -0.075), (r[0] - 0.004, r[1] * 0.66, 0.075)), 0.03)

    def below(q):  # how far under the drawn hairline, and how much this is the back of the head
        at = me.face.project(q)
        return at[:, 0], (at[:, 1] - np.interp(at[:, 0], line_x, line_y)) / k, np.clip((q[:, 1] - (c[1] - r[1] * 0.45)) / 0.03, 0, 1)

    # the hair grows out of the forehead and gets thicker upwards, or it sticks out like the peak of a cap
    use = np.flatnonzero((me.skin[:, 2] > me.j["Head"][2]) & (np.abs(me.skin[:, 0]) < r[0]) & (egg(me.skin) > -0.06))
    face, out = me.skin[use], normals(me.p.v, me.p.f)[use]
    tree = cKDTree(face)

    def skull(q):
        d = egg(q)
        _, low, behind = below(q)
        i = np.flatnonzero((behind < 1) & (np.abs(d) < 0.05))
        if len(i):
            far, near = tree.query(q[i], 4)
            w = 1 / (far + 1e-4)
            skin = (((q[i, None] - face[near]) * out[near]).sum(-1) * w).sum(1) / w.sum(1)
            d[i] = smax(d[i], skin - 0.006 - rise * np.clip(-low[i], 0, 0.1) - behind[i] * 0.1, 0.012)
        return d

    def cap(q):  # hair lies on the skull, not on the face: the drawn hairline in front, the nape behind
        _, low, t = below(q)
        under = middle[2] - np.interp(q[:, 1], [c[1] - r[1] * 0.3, c[1] - 0.005, c[1] + 0.05], [-0.010, nape[0], nape[1]]) - q[:, 2]
        return np.maximum(skull(q), (low * (1 - t) + under * t) * 0.7)

    return skull, cap, middle, r


def covered(me, cap, deep=0.014):
    """Skin that hair hides from every side, so that it can be left out. cap: from scalp()."""
    return (cap(me.p.v) < -deep) & (me.p.v[:, 2] > me.j["Head"][2] + 0.02) & (np.arange(len(me.p.v)) < SKIN_POINTS)


def crown(mass, skull, middle, ways, whorl=(0, 0.30, 1), half=0.030, thick=0.016):
    """Locks over the top of the head, which a drawing never shows. ways: (degrees from straight ahead, tone, length)."""
    for a, tone, long in ways:
        way = vec(math.sin(math.radians(a)), -math.cos(math.radians(a)), 0)
        root = on_surface(skull, middle, unit(vec(*whorl) + way * 0.10), 0.3)
        mass.add(lay(skull, root, way, long, lift=0.010, sweep=0.3 * np.sign(way[0] + 0.01)), half, thick, root - middle, tone, root=0.6, belly=0.45)


def under_locks(middle, light, dark):
    """What shows between locks: dark at the sides and the back, a middle tone on top, where dark gaps look like a headband."""
    return Over(Flat(dark), (lambda q, n: edge(q[:, 2] - middle[2] - np.interp(q[:, 1] - middle[1], [-0.05, 0], [-0.01, 0.045]), 0.004), Flat(light)))


def hand(fig, me, side, paint, start=0.90, tris=1300):
    """Forearm and hand, from this far down the upper arm (1 is the elbow, 2 the wrist)."""
    p, j = me.p, me.j
    a, b, w = j[side + "UpperArm"], j[side + "LowerArm"], j[side + "Hand"]
    upper = ((p.v - a) @ unit(b - a)) / np.linalg.norm(b - a)
    lower = ((p.v - b) @ unit(w - b)) / np.linalg.norm(w - b)
    keep = (part_of(p, *(side + n for n in ARM_END)) > 0.5) & (upper > min(start, 1) if start <= 1 else lower > start - 1) & (np.arange(len(p.v)) < SKIN_POINTS)
    v, f, used = p.piece(keep)
    k = np.clip(lower[used] * 1.6 - 0.5, 0, 1)[:, None]
    v = v * (1 - k) + ((v - w) * me.big + w) * k
    fig.add(f"arm.{side[0]}", v, f, paint, bones="body", tris=tris, density=0.9)


def leg_path(me, side, down=0.62, rows=17):
    """A line down the leg to this far between ankle and knee (1 is the knee), for trousers: (points, its lower end)."""
    j = me.j
    hip, knee, ankle = j[side + "UpperLeg"], j[side + "LowerLeg"], j[side + "Foot"]
    low = ankle + (knee - ankle) * down
    pts = [hip + vec(0, 0, 0.055), hip, hip + (knee - hip) * 0.33, hip + (knee - hip) * 0.7, knee, knee + (low - knee) * 0.6, low]
    return curve(np.linspace(0, 1, 7), pts)(np.linspace(0, 1, rows)), low


def round_limb(line, radius, start, side=1):
    """Flat coordinates for drawing on a sleeve, a trouser leg or a boot: (round it, 0 in front, and height
    above start). side is 1 or -1, so that one set of strokes serves both sides, mirrored."""
    a = np.asarray(line, float)
    a = a[np.argsort(a[:, 2])]
    return lambda q: (side * radius * np.arctan2(q[:, 0] - np.interp(q[:, 2], a[:, 2], a[:, 0]), -(q[:, 1] - np.interp(q[:, 2], a[:, 2], a[:, 1]))), q[:, 2] - start)


def boot_line(me, side, low, shaft):
    """Middle and half width of a boot's shaft at any height."""
    ankle, top = me.j[side + "Foot"], low[2] - 0.012

    def line(z):
        u = np.clip((z - ankle[2]) / (top - ankle[2]), 0, 1)
        return ankle[0] + (low[0] - ankle[0]) * u, ankle[1] + 0.004 + (low[1] - ankle[1]) * u, shaft[0] + (shaft[1] - shaft[0]) * u + 0.003 * np.sin(u * 14)

    return line


def boots(me, side, low, wide=0.044, shaft=(0.043, 0.063), long=0.050, heel=0.030):
    """One boot up to just under the point low. shaft: half width at the ankle and at the top."""
    ankle, toe = me.j[side + "Foot"], me.j[side + "Toes"]
    v, f = boot(ankle, vec(toe[0] * 1.04, toe[1] - long, 0), vec(ankle[0], ankle[1] + heel, 0), low[2] - 0.012, boot_line(me, side, low, shaft), wide)
    return largest_piece(v, f)


def turndown(me, side, low, shaft, high=0.075, out=0.014, around=20):
    """The turned-down top of a boot. It closes over the trousers, so no gap shows from above."""
    line = boot_line(me, side, low, shaft)
    r = shaft[1] + np.array([-0.055, -0.004, out * 0.55, out, out * 1.25, out * 1.3, out * 0.7, -0.012])
    h = low[2] + np.array([0.016, 0.026, 0.024, 0.012, 0.030 - high * 0.8, 0.030 - high, 0.024 - high, 0.030 - high])
    a = np.linspace(0, 2 * math.pi, around, endpoint=False)
    rows = []
    for w, z in zip(r, h):
        x, y, _ = line(z)
        wave = 1 + 0.02 * np.sin(3 * a + z * 40)
        rows.append(np.c_[x + np.sin(a) * w * wave, y - np.cos(a) * w * 1.12 * wave, np.full(around, z)])
    v, f = np.concatenate(rows), grid_faces(len(rows), around, closed=True)
    return v, facing(v, f, np.array([line(low[2])[0], line(low[2])[1], low[2] - high / 2]))


def curtain(name, sheet, parent, angles, links, **more):
    """Bone chains for a hanging sheet of points (rows x columns), where the cloth itself hangs."""
    c = sheet.mean((0, 1))
    turn = np.degrees(np.arctan2(sheet[-1, :, 0] - c[0], -(sheet[-1, :, 1] - c[1]))) % 360

    def at(a, t):
        col = sheet[:, np.argmin(np.abs((turn - a + 180) % 360 - 180))]
        step = np.r_[0, np.cumsum(np.linalg.norm(np.diff(col, axis=0), axis=1))]
        return np.array([np.interp(t * step[-1], step, col[:, i]) for i in range(3)])

    q = Curtain(name, parent, angles, at, links=links, **more)
    q.centre = c
    return q


def skeleton(me, curtains=(), **more):
    """Joints of the finished body, with the larger head and hands."""
    j = dict(me.j)
    for n in ("Head", "Jaw"):
        j[n] = me.grown(j[n])
    for side in ("Left", "Right"):
        for n in j:
            if n.startswith(side) and n[len(side) :].startswith(ARM_END[2:]):
                j[n] = (j[n] - me.j[side + "Hand"]) * me.big + me.j[side + "Hand"]
    return Rig(j, curtains, person=me.grown_person(), **more)

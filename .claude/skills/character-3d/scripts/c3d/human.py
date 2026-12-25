"""What every human, elf, dwarf and halfling shares: a head fitted to the drawn face, eyes that blink,
expressions, hands, boots and the skeleton. A recipe adds what is special: hair, clothes and drawn strokes.
"""

import copy
import math

import numpy as np
from scipy.spatial import cKDTree

from .clumps import lay, on_surface
from .dress import boot, part_of, relax, reshape, rest_hands
from .figure import rounded
from .lids import painted_lids
from .paint import LIGHT, Flat, Over, edge, inside
from .pictures import rgb
from .portrait import POINTS, Beside, Face, Traced, mouth_inside, on_skin, spread_over
from .rig import Curtain, Follow, Given, Rig, joints_of
from .sculpt import Clay, ease, finer, raised
from .shapes import curve, ellipsoid, facing, grid_faces, largest_piece, normals, smax, smin, surface, tube, vec
from .strokes import Ramp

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
    traced: (jaw line, tilt, scale, more settings) for the gentle fit, see portrait.Traced. Use it for every new
    character: the older, forced fit bends the head out of shape.
    hands: settings of dress.rest_hands, for hands that hang as in life.
    """

    def __init__(self, marks, body, big=1.09, build=None, arm=20, leg=5, traced=None, hands=None):
        self.big = big
        self.face = Traced(marks, body, *traced[:3], **(traced[3] if len(traced) > 3 else {})) if traced else Face(marks, body)
        self.p = copy.deepcopy(self.face.person)
        before = self.p.v[POINTS["tip"]].copy()
        if build:
            reshape(self.p, build)
        relax(self.p, arm, leg)
        if hands is not None:
            rest_hands(self.p, **hands)
        self.shift = self.p.v[POINTS["tip"]] - before  # the head moved with the body under it
        self.face.centre = self.face.centre + self.shift
        self.beside = Beside(self.face) if hasattr(self.face, "beside_at") else None
        self.j = joints_of(self.p)
        self.pivot = self.j["Head"] + vec(0, 0.02, -0.02)
        self.lids = None  # see lids.Lids
        self.neck = self.j["Neck"][2]
        self.waist = self.j["Spine"][2] + 0.015
        self.skin = self.p.v[:SKIN_POINTS]
        self.eyes = self.p.v[[POINTS[f"eye.{a}.{b}"] for a in ("inner", "outer") for b in "LR"]].mean(0)  # the middle point for sculpting

    def set_eyes(self, radius=0.012, back=0.0, reach=(0.023, 0.0165, 0.016, 0.022)):
        """Eyeballs of true size, and lids that lie on them. The fitted face stretches the balls with it, up to half again as
        large as in life. Then the lids look flat from the front and stand out like a pouch from the side.
        radius: 12 mm in life. back: how far the front of the ball moves back. reach: how far from the middle of the eye the skin
        gives way: towards the temple, towards the nose, up and down. All at fitted size, and before sculpting."""
        v = self.p.v
        before = v.copy()
        for s in (1, -1):
            i = np.flatnonzero((np.arange(len(v)) >= SKIN_POINTS) & (v[:, 0] * s > 0))
            c = v[i].mean(0)
            old = np.median(np.linalg.norm(v[i] - c, axis=1))
            new = c + [0, radius - old + back, 0]  # the front of the ball goes back by just that much
            v[i] = new + (v[i] - c) * radius / old
            d = v[:SKIN_POINTS] - c
            far = np.hypot(d[:, 0], d[:, 2])
            way = np.c_[d[:, 0] * s, d[:, 2]] / np.maximum(far, 1e-6)[:, None]
            stop = np.sqrt((way[:, 0] * np.where(way[:, 0] > 0, reach[0], reach[1])) ** 2 + (way[:, 1] * np.where(way[:, 1] > 0, reach[2], reach[3])) ** 2)
            full = radius * (0.64 + 0.31 * np.clip(way[:, 0], 0, 1) ** 2)  # only the outer corner follows the ball all the way round, or a groove would open under the lid
            on = np.minimum(far, full)
            gone = new[1] - np.sqrt(radius**2 - on**2) - (c[1] - np.sqrt(np.maximum(old**2 - on**2, 0)))
            k = np.clip((stop - far) / np.maximum(stop - full, 1e-6), 0, 1)
            front = np.clip((old * 0.6 - d[:, 1]) / (old * 0.5), 0, 1)  # not the back of the head
            v[:SKIN_POINTS, 1] += gone * k * k * (3 - 2 * k) * front * (far < stop)
        self.skin = v[:SKIN_POINTS]
        self.face.person.v = self.face.person.v + v - before

    def clay(self):
        """Start sculpting: strokes in millimetres from the point between the eyes."""
        return Clay(self.eyes)

    def spots(self, points):
        """Places in the picture of the front -> millimetres from the point between the eyes, on the skin, for clay()."""
        from mathutils import Vector
        from mathutils.bvhtree import BVHTree

        f = self.p.f[(self.p.f < SKIN_POINTS).all(1)]
        tree, a, out = BVHTree.FromPolygons(self.p.v.tolist(), f.tolist()), self.face.pose, []
        for px, py in points:
            d = np.array([-0.30, 0.25])
            k = (1 + d / a[6]) / (a[3] * 1000)
            q = np.c_[(px - a[4]) * k, d, -(py - a[5]) * k] @ self.face.turned + self.face.centre
            hit = tree.ray_cast(Vector(q[0]), Vector(unit(q[1] - q[0])))[0]
            out.append(np.array(hit) if hit is not None else q.mean(0))
        return self.clay().local(np.array(out))[0]

    def field(self, near=6):
        """Distance to the skin of the head, negative inside: for hair and beards that lie on it."""
        v = self.fine[0] if hasattr(self, "fine") else self.skin
        n = normals(*self.fine) if hasattr(self, "fine") else normals(self.p.v, self.p.f)[:SKIN_POINTS]
        use = v[:, 2] > self.j["Neck"][2] - 0.05
        v, n = v[use], n[use]
        tree = cKDTree(v)

        def skin(q):
            far, i = tree.query(q, near, workers=-1)
            w = 1 / (far + 1e-4) ** 2
            d = ((q[:, None] - v[i]) * n[i]).sum(-1)
            return (d * w).sum(1) / w.sum(1)

        return skin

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


def head_pages(me):
    """Where the pictures of the face lie on the finished figure, for scripts/compare.py: column of its middle, row of the ground, points to the metre, yaw."""
    out, z = {}, me.j["Head"][2] + 0.05
    for name, view, yaw in (("head_front", me.face, 0), ("head_side", getattr(me, "beside", None), -90)):
        if view is not None:
            a = view.project(me.bare(np.array([[0, 0 if yaw else -0.1, h] for h in (z, z + 0.1)])))
            scale = (a[0, 1] - a[1, 1]) / 0.1
            out[name] = [round(float(q), 1) for q in (a[0, 0], a[0, 1] + z * scale, scale)] + [yaw]
    return out


def head(
    fig,
    me,
    skin,
    strokes,
    lip="#7a3421",
    mouth="#5c2019",
    hidden=None,
    wide=0.13,
    shape=None,
    cover=(),
    clay=None,
    calm=0.62,
    tris=None,
    curl=0.0,
    throat=None,
    low=0.13,
    rounds=2,
    dense=0,
    relief=None,
    grain=None,
    sheet="",
    sockets=None,
    lash="#1f1410",
    wet="#b0705a",
):
    """The head, the eyes and the eyelids.

    skin: a colour or a paint. strokes: [(outline in picture points, colour or paint)], laid on in this order. A third number makes its edge that many points soft. An outline may also be a
    function of (millimetres from the point between the eyes, normals) that gives 0..1. clay: strokes
    from me.clay(), worked into a finer copy of the head. calm: how much of the light on the face comes
    from a plain egg instead of its real shape; 0 for a sculpted head. lip: colour of the line where the lips meet. hidden: skin points that hair covers from every side. shape(v): a last
    change to the points of the head, for noses and ears the base body cannot make. cover: strokes
    laid over the mouth as well, where a beard shows only the skin under the lip. throat: where the
    chin keeps the light off, as a function of millimetres from the point between the eyes. low: how far
    under the neck joint the skin goes on, for an open shirt. rounds: how fine the sculpted copy is. relief: heights
    in metres for (points of the fitted head, normals), such as the wrinkles that likeness.Likeness reads from a picture.
    grain: the finest layer, see figure.Part. sockets: colour of the inside of the eyelids. Without it that part is left
    out, and from the side one can look past the eyeball through the head. dense: how often the faces of the model itself are
    divided by four, so that lids, lips and nostrils are round in outline too. Needs clay. lash, wet: the line of the upper
    lashes and the moist edge of the lower lid, for lids laid out with `lids.Lids`.
    """
    p, face, neck = me.p, me.face, me.neck
    if shape:
        p.v = shape(p.v)
        me.skin = p.v[:SKIN_POINTS]
    lined = np.zeros(len(p.v), bool)
    n = normals(p.v, p.f)
    for s in (1, -1):  # nobody sees the lining of the eye sockets. It is found before the sculpting, which may turn the side of the nose the same way
        ball = p.v[SKIN_POINTS:][p.v[SKIN_POINTS:, 0] * s > 0]
        d = p.v - ball.mean(0)
        far = np.linalg.norm(d, axis=1)
        lined |= (far < 1.5 * np.linalg.norm(ball - ball.mean(0), axis=1).max()) & ((n * d).sum(1) < -0.35 * far)
    if me.lids:
        lined = me.lids.ring > 9.5
    if clay:
        v, f, used = p.piece((p.v[:, 2] > neck - low - 0.02) & (np.abs(p.v[:, 0]) < wide + 0.03) & (np.arange(len(p.v)) < SKIN_POINTS))
        many = len(v)
        light = f
        laid, f = finer(v, f, rounds)
        v = _clear_of_eyes(p, clay(laid, f), soft=0.004 if rounds < 3 else 0.007)
        if relief:
            n = normals(v, f)
            v = v + n * relief(v, n)[:, None]
        if me.lids:  # they were laid out exactly before the sculpting
            hold = finer(np.c_[me.lids.hold, 0 * p.v[:, :2]][used], light, rounds, plain=True)[0][:, :1]
            v = v + (laid - v) * hold
        me.fine = v, f
        p.v[used] = me.fine[0][:many]  # the light head lies on the fine one: Blender keeps the old points in front
        me.skin = p.v[:SKIN_POINTS]
        face.person.v[used] = p.v[used] - me.shift
    if sockets and not me.lids:  # the inside of the lids runs into the eyeball instead of round it
        for s in (1, -1):
            ball = p.v[SKIN_POINTS:][p.v[SKIN_POINTS:, 0] * s > 0]
            c = ball.mean(0)
            i = np.flatnonzero(lined & (p.v[:, 0] * s > 0) & (np.arange(len(p.v)) < SKIN_POINTS))
            d = p.v[i] - c
            far = np.linalg.norm(d, axis=1)
            p.v[i] = c + d * np.minimum(1, 0.85 * np.median(np.linalg.norm(ball - c, axis=1)) / far)[:, None]
    lips = me.lips = _lips(me)
    # the hollow behind the lips is made lower and narrower, or it comes out under a short chin or through the cheeks
    i, middle = mouth_inside(), lips.mean(0)
    deep = np.clip((p.v[i, 1] - lips[:, 1].min() - 0.006) / 0.02, 0, 1)
    p.v[i, 2] -= (p.v[i, 2] - middle[2]) * 0.5 * deep
    aside = p.v[i, 0] - middle[0]
    past = np.maximum(np.abs(aside) - 0.95 * np.abs(lips[:, 0] - middle[0]).max(), 0)  # beyond the corners of the mouth
    p.v[i, 0] -= np.sign(aside) * past + (aside - np.sign(aside) * past) * 0.4 * deep
    p.v[i, 1] += past * 1.5
    grow = np.clip((p.v[:, 2] - (neck - 0.01)) / 0.06, 0, 1)[:, None]
    big = p.v * (1 - grow) + me.grown(p.v) * grow
    keep = (part_of(p, "Head", "Jaw", "Neck", "Chest", "Shoulder") > 0.5) & (p.v[:, 2] > neck - low) & (np.abs(p.v[:, 0]) < wide)
    keep &= np.arange(len(p.v)) < SKIN_POINTS  # the eyeballs are parts of their own
    if hidden is not None:
        keep &= ~hidden
    if sockets is None:
        keep &= ~lined
    v, f, used = p.piece(keep)
    own, v = (lambda a: np.asarray(a, float)[used]), big[used]  # numbers given for every point of the body -> for the points of this head
    if dense and fig.fine >= 2:
        v, f, own = _denser(me, keep, neck, low, wide, dense)
    back = lambda q: np.where(q[:, 2:] > neck + 0.05, me.bare(q), q)

    def drawn(poly, soft=0.5):
        if callable(poly):
            return lambda q, n: poly(me.clay().local(me.bare(q))[0], n)
        low, high = np.min(poly, 0) - 3, np.max(poly, 0) + 3

        def part(q, n):  # most of the head is far from any one outline, and testing it takes long
            at, out = me.seen(q), np.zeros(len(q))
            i = np.flatnonzero(((at > low) & (at < high)).all(1))
            out[i] = inside(poly, *at[i].T, soft) * edge(face.facing(n[i]) - 0.15, 0.05)
            return out

        return part

    line = lambda q, n: _lip_line(back(q), n, lips, curl)
    # what lies inside the closed mouth is dark, so that the mouth can open
    lining = own(np.isin(np.arange(len(p.v)), mouth_inside()))
    close = (np.abs(v - me.grown(middle)) < 0.20).all(1)
    inner = on_skin(v, f[close[f].all(1)], lining)

    def within(q, n):
        out, near = np.zeros(len(q)), (np.abs(q - me.grown(middle)) < [0.05, 0.12, 0.07]).all(1)
        out[near] = inner(q[near])
        return edge(out - 0.5, 0.08) * (n[:, 1] > -0.75)  # never on the lips and the skin round them

    def dull(q, n, c, seen):  # smooth cheeks would mirror the sky inside the mouth
        c, high, rough = grain(q, n, c, seen) if grain else (c, 0.0, np.full(len(q), 0.85))
        return c, high, np.maximum(rough, within(q, n))

    behind = own(lined if sockets else np.zeros(len(p.v)))
    eyes_ = behind > 0.5
    round_eyes = on_skin(v, f[(cKDTree(v[eyes_]).query(v)[0] < 0.02)[f].all(1)], behind) if eyes_.any() else None

    def behind_lids(q, n):
        out = np.zeros(len(q))
        near = cKDTree(v[eyes_]).query(q, distance_upper_bound=0.01)[0] < 0.01
        out[near] = round_eyes(q[near])
        return edge(out - 0.5, 0.1)

    flat = lambda c: c if callable(c) else Flat(c)
    lids = [(behind_lids, Flat(sockets))] if eyes_.any() else []
    if me.lids:
        lids = [(mask, flat(c)) for mask, c in painted_lids(me.lids.marks(v, f, own), lash, (sockets, wet))]
    paint = Over(flat(skin), *((drawn(o, *soft), flat(c)) for o, c, *soft in strokes), *lids, (within, Flat(mouth)), (line, Flat(lip)), *((drawn(o), flat(c)) for o, c in cover))
    front = lambda q: np.where((q[:, 1] < -0.07) & (q[:, 2] > neck + 0.09), 3.2, 0.7)
    at = me.grown(p.v[[POINTS["tip"]]])[0]
    egg = rounded(at + vec(0, 0.115, 0.02), (0.075, 0.105, 0.125), calm, spare=[(at, 0.030), (me.grown(lips.mean(0)), 0.016), (at + vec(0, 0.10, -0.16), 0.075)])
    shapes = {k: own(p.morph(np.arange(len(p.v)), m)) * me.big for k, m in EXPRESSIONS.items()}
    detail = None
    if clay:
        w = np.clip((me.fine[0][:, 2] - (neck - 0.01)) / 0.06, 0, 1)[:, None]
        fine = me.fine[0] * (1 - w) + me.grown(me.fine[0]) * w
        detail = fine, normals(fine, me.fine[1])
    spare = own((np.abs(p.v[:, 0]) < 0.062) & (p.v[:, 1] < me.j["Head"][1] - 0.02) & (p.v[:, 2] > neck + 0.05)) * (1 - 0.8 * lining)
    me.head = fig.add(
        "head",
        v,
        f,
        paint,
        bones="body",
        tris=tris,
        spare=spare,
        density=front,
        morphs=shapes,
        proxy=egg if calm else None,
        detail=detail,
        sheet=sheet,
        grain=dull,
        shade=throat and (lambda q: throat(me.clay().local(me.bare(q))[0])),
    )


def carried(me, v, above=None):
    """How places close to the skin of the face go along with every expression: for beards, moustaches and brows, which
    are parts of their own. above: only with the skin above this height, for a moustache, which stays with the upper lip."""
    skin = np.setdiff1d(np.arange(SKIN_POINTS), mouth_inside())
    q = me.grown(me.p.v[skin])
    if above is not None:
        skin, q = skin[q[:, 2] > above], q[q[:, 2] > above]
    d, j = cKDTree(q).query(v, k=8, workers=-1)
    w = 1 / (d + 0.002) ** 2
    w = (w / w.sum(1, keepdims=True))[..., None]
    return {k: (me.p.morph(skin, m)[j] * w).sum(1) * me.big for k, m in EXPRESSIONS.items()}


def _denser(me, keep, neck, low, wide, rounds):
    """The kept part of the head with faces of the sculpted copy: (points, faces, what spreads other numbers over them)."""
    p = me.p
    start, coarse, used = p.piece((p.v[:, 2] > neck - low - 0.02) & (np.abs(p.v[:, 0]) < wide + 0.03) & (np.arange(len(p.v)) < SKIN_POINTS))

    def spread(a):
        a = np.asarray(a, float)[used]
        flat = a if a.ndim == 2 else np.c_[a, a * 0, a * 0]
        out = finer(flat, coarse, rounds, plain=True)[0]
        return out if a.ndim == 2 else out[:, 0]

    f = finer(start, coarse, rounds)[1]
    held = spread(keep) > 0.999
    # which points of the sculpted copy these are: told apart by any three numbers that no two points share
    mark = np.random.default_rng(1).random((len(p.v), 3))
    whole = finer(mark[used], coarse, round(math.log(len(me.fine[1]) / len(coarse), 4)), plain=True)[0]
    v = me.fine[0][cKDTree(whole).query(spread(mark))[1]].copy()
    moved = np.zeros_like(p.v)
    moved[used] = start - me.fine[0][: len(start)]  # sockets and mouth were changed after the sculpting
    v += spread(moved)
    grow = np.clip((v[:, 2] - (neck - 0.01)) / 0.06, 0, 1)[:, None]
    v = v * (1 - grow) + me.grown(v) * grow
    f = f[held[f].all(1)]
    mine = np.unique(f)
    new = np.zeros(len(v), int)
    new[mine] = np.arange(len(mine))
    return v[mine], new[f], lambda a: spread(a)[mine]


def _clear_of_eyes(p, v, room=1.06, soft=0.004):
    """Skin in front of an eyeball stays outside it: a reshaped face can sink into the balls at the corners.

    The skin around gives way as well, over this many metres, or the ball would show as a dent in the cheek."""
    v = v.copy()
    for s in (1, -1):
        ball = p.v[SKIN_POINTS:][p.v[SKIN_POINTS:, 0] * s > 0]
        c, r = ball.mean(0), np.linalg.norm(ball - ball.mean(0), axis=1).max()
        near = np.flatnonzero(np.linalg.norm(v - c, axis=1) < 2.2 * r)
        q = v[near].copy()

        def out(q, c=c, r=r):
            d = q - c
            far = np.linalg.norm(d, axis=1)
            i = (far < room * r) & (d[:, 1] < -0.15 * r) & (far > 0.6 * r)
            return d * np.where(i, room * r / np.maximum(far, 1e-9) - 1, 0)[:, None]

        far, j = cKDTree(q).query(q, 24)
        w = np.exp(-((far / soft) ** 2))[..., None]
        for _ in range(3):
            push = out(q)
            q += push * 0.5 + 0.5 * (push[j] * w).sum(1) / w.sum(1)
        v[near] = q + out(q)
    return v


def on_face(fig, me, name, outline, colour, thick, tris=None, lift=0.0, eyes=False, **more):
    """A solid piece that lies on the face where the artist drew its outline: a brow, a scar, a moustache.

    It follows the expressions of the head. eyes: lie on the eyeballs as well, for lashes.
    """
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    face, (v, f) = me.face, me.fine
    n = normals(v, f)
    tree, near = BVHTree.FromPolygons(v.tolist(), f.tolist()), cKDTree(v)
    a = face.pose
    balls = [(q.mean(0), np.linalg.norm(q - q.mean(0), axis=1).max()) for q in (me.p.v[SKIN_POINTS:][me.p.v[SKIN_POINTS:, 0] * s > 0] for s in (1, -1))]

    def ray(px, py):
        d = np.array([-0.30, 0.25])
        k = (1 + d / a[6]) / (a[3] * 1000)
        q = np.c_[(px - a[4]) * k, d, -(py - a[5]) * k] @ face.turned + face.centre
        return q[0], unit(q[1] - q[0])

    def onto(points):
        at, out = np.zeros((len(points), 3)), np.zeros((len(points), 3))
        for i, (px, py) in enumerate(points):
            o, d = ray(px, py)
            hit = tree.ray_cast(Vector(o), Vector(d))[0]
            far = np.linalg.norm(np.array(hit) - o) if hit is not None else 9.0
            if eyes:
                for c, r in balls:
                    m = (c - o) @ d
                    h = (r + 0.0012) ** 2 - ((c - o) @ (c - o) - m * m)
                    if h > 0:
                        far = min(far, m - np.sqrt(h))
            at[i] = o + d * far
            j = near.query(at[i], 30)[1]
            out[i] = unit(n[j].sum(0))
        at = at + out * lift
        return me.grown(at), out

    v, f = raised(outline, onto, thick * me.big)
    d, j = cKDTree(me.head.v).query(v, k=4)
    w = 1 / (d + 1e-4)
    w = (w / w.sum(1, keepdims=True))[..., None]
    morphs = {k: (np.asarray(m)[j] * w).sum(1) for k, m in me.head.morphs.items()}
    morphs.update(more.pop("morphs", {}))
    return fig.add(name, v, f, Flat(colour) if isinstance(colour, str) else colour, tris=tris, bones="Head", morphs=morphs, **more)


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


def ear_hollows(me, reach=0.009):
    """How deep a point of the head lies inside an ear, in millimetres under its rim: a function of points
    in millimetres from the point between the eyes, for strokes of colour in head()."""
    made = {}

    def deep(local):
        if not made:
            v = me.fine[0]
            q = me.clay().local(v)[0]
            made["q"], made["d"] = [], []
            for s, n in ((1, "L"), (-1, "R")):
                a, b = (me.p.v[POINTS[f"ear.{k}.{n}"]] for k in ("top", "low"))
                near = np.flatnonzero((np.linalg.norm(v - (a + b) / 2, axis=1) < 0.045) & (v[:, 0] * s > np.abs((a + b) / 2)[0] - 0.012))
                p = v[near]
                out = unit(vec(s, -0.45, 0))
                h = p @ out
                flat = p - out * h[:, None]
                rim = np.array([h[i].max() for i in cKDTree(flat).query_ball_point(flat, reach)])
                up = a - b - out * ((a - b) @ out)
                long = np.linalg.norm(up)
                e = flat - ((a + b) / 2 - out * ((a + b) / 2 @ out))
                along = e @ up / long
                rim = np.where(np.hypot(along / 0.40, np.linalg.norm(e - along[:, None] * up / long, axis=1) / 0.25) < long, rim, h)  # not the skin behind it
                made["q"].append(q[near])
                made["d"].append((rim - h) * 1000)
            made["tree"], made["d"] = cKDTree(np.concatenate(made["q"])), np.concatenate(made["d"])
        far, j = made["tree"].query(local, k=4, distance_upper_bound=6)
        w = np.where(np.isfinite(far), 1 / (far + 0.3) ** 2, 0)
        return (made["d"][np.minimum(j, len(made["d"]) - 1)] * w).sum(1) / np.maximum(w.sum(1), 1e-9)

    return deep


def _lips(me):
    """The lip line on the finished body: found on the face as it was fitted, then moved along."""
    left, right = (me.p.v[POINTS[n]] - me.shift for n in ("mouth.L", "mouth.R"))
    line = me.face.mouth(left, right) + me.shift
    ok = line[:, 1] < np.median(line[:, 1]) + 0.012  # where the lips do not quite touch, the line of sight falls into the throat
    line[:, 1] = np.interp(np.arange(len(line)), np.flatnonzero(ok), line[ok, 1])
    return line


def _lip_line(a, n, lips, curl=0.0):
    """One brush line where the lips meet. curl: how far its ends turn up, for a smile."""
    x, z = a[:, 0], a[:, 2]
    near = (a[:, 1] < lips[:, 1].max() + 0.012) & (n[:, 1] < 0.6)
    half = np.interp(x, lips[:, 0], np.interp(np.linspace(0, 1, len(lips)), [0, 0.06, 0.5, 0.94, 1], [0.0016, 0.0013, 0.0011, 0.0013, 0.0016]))
    over = np.maximum(np.maximum(lips[0, 0] - x, x - lips[-1, 0]), 0)
    line = half - np.hypot(np.abs(z - np.interp(x, lips[:, 0], lips[:, 2])), over)
    if curl:
        for end, s in ((lips[0], -1), (lips[-1], 1)):
            way = np.array([0.55 * s, 1.0]) * curl
            q = np.c_[x - end[0], z - end[2]]
            t = np.clip(q @ way / (way @ way), 0, 1)
            line = np.maximum(line, 0.0011 + 0.0007 * t - np.linalg.norm(q - t[:, None] * way, axis=1))
    return edge(line, 0.0004) * near


def teeth(fig, me, colour="#b9a27c", gum="#96473c", tongue="#a54a3e", behind=0.0085, wide=0.0195, sheet=None, missing=()):
    """What an open mouth shows: two rows of teeth in their gums, and a tongue. The lower row and the tongue go down with the jaw.

    behind: how far the front teeth stand behind the line where the lips meet. wide: half the width of the rows. missing: numbers of upper
    teeth that he has lost, 0 beside the middle on his left, -1 on his right. Only the teeth shine: seen at a slant, a smooth tongue or
    cheek would mirror the sky and turn grey."""
    sheet = me.head.sheet if sheet is None else sheet
    y, z = me.lips[:, 1].min() + behind, me.lips[len(me.lips) // 2, 2]
    chin = np.flatnonzero((np.abs(me.skin[:, 0]) < 0.028) & (me.skin[:, 2] < z - 0.014) & (me.skin[:, 2] > z - 0.045) & (me.skin[:, 1] < y + 0.012))
    chin = np.setdiff1d(chin, mouth_inside())

    def jaw(v):  # the bone under the chin turns as one piece
        a = me.p.v[chin]
        b = a + me.p.morph(chin, EXPRESSIONS["jaw_open"])
        u, _, w = np.linalg.svd((a - a.mean(0)).T @ (b - b.mean(0)))
        turn = w.T @ np.diag([1, 1, np.sign(np.linalg.det(w.T @ u.T))]) @ u.T
        return {"jaw_open": ((v - a.mean(0)) @ turn.T + b.mean(0) - v) * me.big}

    arch = lambda x, back: np.stack([x, y + back + 0.030 * (np.abs(x) / wide) ** 2.4, np.zeros_like(x)], -1)
    for name, sizes, high, low, back in (("up", (8.6, 6.6, 7.6, 7.0, 6.8, 9.5), 0.0085, -0.0042, 0.0), ("low", (5.4, 5.9, 6.8, 7.0, 7.0, 10.5), -0.0105, -0.0020, 0.0018)):
        x = np.linspace(0, wide * 1.12, 400)
        long = np.r_[0, np.cumsum(np.linalg.norm(np.diff(arch(x, back), axis=0), axis=1))]
        size = np.array(sizes) / 1000 * 0.92
        middle = np.cumsum(size) - size / 2
        vs, fs, k = [], [], 0
        for s in (1, -1):
            for i, (m, w) in enumerate(zip(middle, size)):
                if name == "up" and (i if s > 0 else -1 - i) in missing:
                    continue
                at, on = np.interp(m, long, x), np.interp(m + 1e-4, long, x)
                a, b = arch(np.array([at, on]), back)
                along = unit(b - a)
                v, f = _tooth(w * 0.52, 0.0030 + 0.0012 * (i > 2), high * (1 - 0.10 * (i == 1)), low)
                out = np.cross(along, [0, 0, 1])
                v = a + v[:, :1] * along + v[:, 1:2] * out + v[:, 2:] * [0, 0, 1]
                v = (v + [0, 0, z]) * [s, 1, 1]
                vs.append(v)
                fs.append((f if s > 0 else f[:, ::-1]) + k)
                k += len(v)
        v, f = np.concatenate(vs), np.concatenate(fs)
        base = z + high * 0.52
        ivory = lambda q, n, base=base: edge((me.bare(q)[:, 2] - base) * np.sign(base - z), 0.0012)
        fig.add(
            f"teeth.{name}",
            me.grown(v),
            facing_out(v, f),
            Over(Flat(colour), (ivory, Flat("#7d6644"))),
            bones="Head",
            density=1.6,
            rough=0.3,
            sheet=sheet,
            occlude=0.7,
            morphs=jaw(v) if name == "low" else {},
        )
        x = np.linspace(-wide * 1.05, wide * 1.05, 25)
        line = arch(x, back + 0.0004) + [0, 0, z + high * 0.98]
        v, f = tube(line, 0.0046, 8)
        fig.add(f"gum.{name}", me.grown(v), f, Flat(gum), bones="Head", density=1.2, rough=0.9, sheet=sheet, occlude=0.7, morphs=jaw(v) if name == "low" else {})
    a, b = np.meshgrid(np.linspace(0, 2 * np.pi, 16, endpoint=False), np.linspace(0.04, np.pi - 0.04, 10))
    q = np.c_[(np.sin(b) * np.cos(a)).ravel(), -np.cos(b).ravel(), (np.sin(b) * np.sin(a)).ravel()]
    v = q * [0.0135, 0.021, 0.0055]
    v[:, 2] += -0.0016 * np.exp(-((v[:, 0] / 0.003) ** 2)) * (q[:, 2] > 0) + 0.003 * q[:, 1]
    v = v + [0, y + 0.0255, z - 0.0085]
    fig.add("tongue", me.grown(v), facing_out(v, grid_faces(10, 16, closed=True)), Flat(tongue), bones="Head", density=1.2, rough=0.9, sheet=sheet, occlude=0.7, morphs=jaw(v))


def _tooth(half, thick, high, low):
    """A block with round corners, narrower at the root. high, low: where root and edge lie."""
    a = np.linspace(0, 2 * np.pi, 10, endpoint=False)
    rows = ((0.0, 0.72, 0.9), (0.5, 0.95, 1.0), (0.86, 1.0, 0.75), (0.97, 0.88, 0.42), (1.0, 0.55, 0.18))
    ring = lambda w, d: np.c_[half * w * np.sign(np.cos(a)) * np.abs(np.cos(a)) ** 0.6, thick * d * np.sign(np.sin(a)) * np.abs(np.sin(a)) ** 0.7]
    v = np.concatenate([np.c_[ring(w, d), np.full(10, high + (low - high) * t)] for t, w, d in rows] + [[[0, 0, low]]])
    i = np.arange(10)
    return v, np.concatenate([grid_faces(5, 10, closed=True), np.c_[40 + i, 40 + (i + 1) % 10, 0 * i + 50, 0 * i + 50]])


def facing_out(v, f):
    """Closed pieces side by side: every one with its faces outwards."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 3]]])
    piece = connected_components(coo_matrix((np.ones(len(e)), e.T), (len(v), len(v))), False)[1]
    f = f.copy()
    for k in np.unique(piece[f[:, 0]]):
        mine = piece[f[:, 0]] == k
        c, q = v[piece == k].mean(0), v[f[mine]]
        if (np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]) * (q.mean(1) - c)).sum() < 0:
            f[mine] = f[mine][:, ::-1]
    return f


def painted_eye(c, look, nose, iris, white, ink, size):
    """An eyeball as a portrait painter lays it down: a dark ring round the iris, light that gathers low in it, two small
    lights in the pupil's edge, and a white that is never white: grey under the lid, dark to the sides, red at the nose.

    nose: which way the nose lies, 1 or -1 along x. iris: colours from the dark ring to the light part."""
    side = unit(np.cross(look, vec(0, 0, 1))) * [1, 1, 1]
    side = side * (np.sign(side[0]) or 1)
    up = np.cross(side, look) * np.sign(np.cross(side, look)[2])
    ramp, clean = Ramp(iris), np.array(rgb(white), float)

    def paint(q, n, pics):
        d = unit(q - c)
        x, z = np.degrees(np.arcsin(np.clip(d @ side, -1, 1))), np.degrees(np.arcsin(np.clip(d @ up, -1, 1)))
        off = np.degrees(np.arccos(np.clip(d @ look, -1, 1)))
        r, a = off / size[0], np.arctan2(z, x)
        t = 0.50 - 0.34 * z / size[0] + 0.10 * np.sin(a * 23 + 3 * np.sin(a * 5)) - 0.75 * np.clip((r - 0.72) / 0.28, 0, 1) - 0.25 * np.clip((0.62 - r) / 0.2, 0, 1)
        far = np.clip((np.abs(x) - 24) / 26, 0, 1)
        ball = clean * (1 - 0.42 * far - 0.30 * np.clip((z - 4) / 14, 0, 1))[:, None]
        red = np.clip((x * nose - 30) / 14, 0, 1)[:, None]
        ball = ball * (1 - red) + np.array([158, 84, 66.0]) * red
        k = edge(size[0] - off, 1.3)[:, None]
        out = ball * (1 - k) + ramp(t) * k
        k = edge(size[1] - off, 1.0)[:, None]
        out = out * (1 - k) + np.array(rgb(ink), float) * k
        for px, pz, wide, share in ((-0.16, 0.20, 0.13, 0.9), (0.24, 0.20, 0.10, 0.75)):
            k = edge(wide * size[0] - np.hypot(x - px * size[0], (z - pz * size[0]) * 1.2), 1.0)[:, None] * share
            out = out * (1 - k) + np.array([214, 222, 226.0]) * k
        return out, np.zeros(len(q), np.float32), LIGHT["front"]

    return paint


def eyes(fig, me, iris, lid, ink="#1f1210", white="#f7e7d2", gaze=(0.03, -0.04), size=(30, 16), gloss=True, turning=False, corner="#a2503f"):
    """Two eyeballs and the lids that close over them. size: iris and pupil, degrees from the middle. gloss: they mirror the light.
    iris: a colour, or a list of colours from dark to light for an eye painted like a portrait.
    turning: each eyeball gets a bone of its own, LeftEye and RightEye (see `skeleton`)."""
    p, me.balls = me.p, {}
    grow = me.grown(p.v)
    for s, name in ((1, "L"), (-1, "R")):
        old = grow[(np.arange(len(p.v)) >= SKIN_POINTS) & (p.v[:, 0] * s > 0)]
        c = old.mean(0)
        r = np.linalg.norm(old - c, axis=1).max()
        look = unit(vec(gaze[0] * -s, -1, gaze[1]))
        v, f = _ball(c, np.median(np.linalg.norm(old - c, axis=1)), look, *((14, 32, 115, size[0]) if fig.fine >= 2 and me.lids else ()))
        bone = {"L": "LeftEye", "R": "RightEye"}[name] if turning else "Head"
        if turning:
            me.balls[bone] = c
        off = lambda q, c=c, look=look: np.degrees(np.arccos(np.clip(unit(q - c) @ look, -1, 1)))
        ring = lambda q, n, off=off: edge(size[0] - off(q), 1.0)
        pupil = lambda q, n, off=off: edge(size[1] - off(q), 1.0)
        shine = lambda q, n, c=c, r=r: edge(0.0014 - np.linalg.norm(q - (c + r * vec(-0.22, -0.95, 0.24)), axis=1), 0.0003)
        paint = (
            painted_eye(c, look, -s, iris, white, ink, size)
            if isinstance(iris, list)
            else Over(Flat(white), (ring, Flat(iris if isinstance(iris, str) else iris[0])), (pupil, Flat(ink)), (shine, Flat("#fff6e8")))
        )
        fig.add(f"eye.{name}", v, f, paint, bones=bone, density=3.0, rough=(0.35 if fig.lit == "drawn" else 0.16) if gloss else 0.95, sheet=me.head.sheet, occlude=1.0 if fig.lit == "drawn" else 0.55)
        _eyelid(fig, name, c, r, look, lid, ink, me.head.sheet)
        if me.lids:  # the small red flesh in the corner at the nose
            v, f = _ball(vec(0, 0, 0), 1.0, vec(0, -1, 0), 6, 12, 100)
            v = me.grown(me.lids.corner[s]((-0.0036, -0.0001), -0.0008) + v * [0.0026, 0.0020, 0.0013])
            fig.add(f"corner.{name}", v, f, Flat(corner), bones="Head", density=2.0, rough=0.25, sheet=me.head.sheet)


def _ball(c, r, look, rows=8, around=16, far=115, iris=0):
    """The front of an eyeball, one clean surface: the base body has a second one inside, and both would show.
    iris: over this many degrees round the middle it bulges, as the clear front of an eye does."""
    side = unit(np.cross(look, vec(0, 0, 1)))
    up = np.cross(side, look)
    a, b = np.radians(np.linspace(0, far, rows + 1)[1:]), np.linspace(0, 2 * math.pi, around, endpoint=False)
    ring = np.cos(b)[:, None] * side + np.sin(b)[:, None] * up
    high = lambda t: r * (1 + (0.07 * max(0, 1 - (math.degrees(t) / iris) ** 2) if iris else 0))
    v = np.concatenate([[c + high(0) * look], *(c + high(t) * (math.cos(t) * look + math.sin(t) * ring) for t in a)])
    i = np.arange(around)
    f = np.concatenate([np.c_[0 * i, (i + 1) % around + 1, i + 1, i + 1], grid_faces(rows, around, closed=True) + 1])
    n = normals(v, f)
    return v, f if ((v - c) * n).sum() > 0 else f[:, ::-1]


def _eyelid(fig, name, c, r, gaze, skin, ink, sheet):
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
    fig.add(f"lid.{name}", v, f, Over(Flat(skin), (lambda q, n: edge(lash(q) - 0.62, 0.05), Flat(ink))), bones="Head", density=1.6, sheet=sheet, morphs={"blink": shut - v, f"blink_{name}": shut - v})


def scalp(me, hairline, nape, lift=(0.024, 0.016, 0.034), rise=0.4, deep=0.0):
    """The skull under the hair, in fitted size: (skull field, field of the part that carries hair, its middle).

    hairline: picture points from one side of the face to the other, by rising x. nape: how far under
    the middle the hair ends behind the ears and at the back of the neck. lift: thickness of the
    hair at the sides, at the back and on top. rise: how much thicker it gets per
    metre above the drawn hairline. deep: how far the middle of the skull lies under the top of the
    head; without it the middle sits near the top, which makes a flat cap.
    """
    top = me.skin[me.skin[:, 2] > me.j["Head"][2] + 0.07]
    c, r = (top.min(0) + top.max(0)) / 2, np.ptp(top, axis=0) / 2
    middle = vec(0, c[1], me.skin[:, 2].max() - deep if deep else me.j["Head"][2] + 0.095)
    rz = me.skin[:, 2].max() - middle[2]
    line_x, line_y = np.array(hairline, float).T
    k = me.face.pose[3] * 1000

    def egg(q):
        d = ellipsoid(q, middle + vec(0, 0.006, 0), (r[0] + lift[0], r[1] + lift[1], rz + lift[2]))
        return smin(d, ellipsoid(q, vec(0, c[1] + 0.040, me.j["Head"][2] + 0.020), (r[0] - 0.004, r[1] * 0.66, 0.075)), 0.03)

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
        under = me.j["Head"][2] + 0.095 - np.interp(q[:, 1], [c[1] - r[1] * 0.3, c[1] - 0.005, c[1] + 0.05], [-0.010, nape[0], nape[1]]) - q[:, 2]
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


def nails(me, side):
    """The finger nails: (middle, way out of the nail, way along the finger, half width) of each, in the finished size."""
    j, out = me.j, []
    grown = lambda q: (q - me.j[side + "Hand"]) * me.big + me.j[side + "Hand"]
    wrist = j[side + "Hand"]
    shaft = unit(j[side + "IndexProximal"] - j[side + "LittleProximal"])
    along = unit(np.mean([j[side + n + "Proximal"] for n in ARM_END[3:]], 0) - wrist)
    palm = unit(np.cross(shaft, along)) * (-1 if side == "Left" else 1)
    for n in ARM_END[2:]:
        a, b = j[side + n + "Intermediate"], j[side + n + "Distal"]
        own = me.p.v[part_of(me.p, side + n + "Distal") > 0.5]
        way = unit(b - a)
        far = ((own - b) @ way).max()
        way = unit(own[(own - b) @ way > far - 0.004].mean(0) - b)
        back = -palm if n != "Thumb" else -unit(palm * 0.55 - shaft * 0.85)
        back = unit(back - way * (back @ way))
        tip = b + way * ((own - b) @ way).max()
        near = own[np.linalg.norm(own - (tip - way * 0.010), axis=1) < 0.012]
        spot = near[np.argmax((near - tip) @ back)]
        spot = tip - way * 0.0085 + back * ((spot - tip) @ back)
        wide = np.ptp(near @ np.cross(way, back)) / 2
        out.append((grown(spot), back, way, wide * 0.72 * me.big))
    return out, palm


def _back_of_hand(me, side, palm):
    """What lies under the skin there: (the sinews, the veins, the joints of the fingers with their way and size)."""
    j = me.j
    grown = lambda q: (q - j[side + "Hand"]) * me.big + j[side + "Hand"]
    wrist = grown(j[side + "Hand"]) - palm * 0.016
    knuckle = [grown(j[side + q + "Proximal"]) for q in ARM_END[3:]]
    mid = lambda a, b, s, t: (knuckle[a] * (1 - s) + knuckle[b] * s) * t + wrist * (1 - t)
    sinews = [(wrist + (k - wrist) * 0.22 + (k - np.mean(knuckle, 0)) * 0.22, k) for k in knuckle]
    veins = [[mid(0, 1, 0.5, 0.95), mid(1, 2, 0.2, 0.62), mid(1, 2, 0.9, 0.35), mid(2, 3, 0.4, 0.05)], [mid(2, 3, 0.5, 0.92), mid(2, 3, 0.1, 0.60), mid(1, 2, 0.9, 0.35)]]
    joints = []
    for name in ARM_END[2:]:
        a, b, c = (grown(j[side + name + q]) for q in ("Proximal", "Intermediate", "Distal"))
        shaft = unit(j[side + "IndexProximal"] - j[side + "LittleProximal"])
        out = -palm if name != "Thumb" else -unit(palm * 0.55 - shaft * 0.85)
        joints += [(b, unit(c - a), 0.0095 * me.big, out), (c, unit(c - b), 0.0075 * me.big, out)]
        if name != "Thumb":
            joints.append((a, unit(b - a), 0.0100 * me.big, out))
    return sinews, veins, joints


def weathered(me, side):
    """The grain of a hand that hauled ropes for years: veins, sinews, folds over the joints and spots of the sun."""
    from .wear import Weathered

    palm = nails(me, side)[1]
    sinews, veins, joints = _back_of_hand(me, side, palm)
    lift = -palm * 0.010  # they lie under the skin of the back
    grown = lambda n: (me.j[side + n] - me.j[side + "Hand"]) * me.big + me.j[side + "Hand"]
    wrist, first, second, last, thumb = (grown(n) for n in ("Hand", "IndexProximal", "MiddleProximal", "LittleProximal", "ThumbIntermediate"))
    to = lambda a, b, t: a + (b - a) * t
    start = to(to(first, wrist, 0.22), thumb, 0.18)  # the three lines of the palm: round the ball of the thumb, across, and under the fingers
    folds = [
        [start, to(to(first, last, 0.38), wrist, 0.45), to(to(first, last, 0.40), wrist, 0.75), to(to(first, last, 0.28), wrist, 1.0)],
        [start, to(to(first, last, 0.40), wrist, 0.30), to(last, wrist, 0.48)],
        [to(first, second, 0.75), to(to(first, last, 0.55), wrist, 0.18), to(last, wrist, 0.24)],
    ]
    folds = [curve(np.linspace(0, 1, len(q)), np.array(q))(np.linspace(0, 1, 40)) for q in folds]
    return Weathered([np.array(q) + lift for q in veins], [np.array(q) + lift for q in sinews], joints, -palm, folds=folds, nails=nails(me, side)[0])


def _worn_hand(me, side, v, f, worn):
    """Knuckles, sinews and veins on the back of the hand, and the nails: how far each point moves out, in metres."""
    j = me.j
    grown = lambda q: (q - j[side + "Hand"]) * me.big + j[side + "Hand"]
    n = normals(v, f)
    list_, palm = nails(me, side)
    sinews, veins, _ = _back_of_hand(me, side, palm)
    high = np.zeros(len(v))
    back = np.clip(n @ -palm * 1.5, 0, 1)

    def line(a, b, r):
        d = b - a
        t = np.clip(((v - a) @ d) / (d @ d), 0, 1)
        e = v - a - t[:, None] * d
        e = e - (e @ palm)[:, None] * palm  # seen from the back of the hand
        return np.exp(-((np.linalg.norm(e, axis=1) / r) ** 2)) * np.sin(np.pi * np.clip(t * 0.86 + 0.10, 0, 1))

    for name in ARM_END[3:]:
        for q, size, tall in ((name + "Proximal", 0.0085, 0.0024), (name + "Intermediate", 0.0062, 0.0014)):
            at = grown(j[side + q])
            e = v - at
            e = e - (e @ palm)[:, None] * palm
            high += tall * np.exp(-((np.linalg.norm(e, axis=1) / size) ** 2)) * back * (np.linalg.norm(v - at, axis=1) < 0.03)
    for a, b in sinews:
        near = np.linalg.norm(v - (a + b) / 2, axis=1) < 0.05
        high += 0.0011 * line(a, b, 0.0050) * back * near
    for path in veins:
        for a, b in zip(path, path[1:]):
            near = np.linalg.norm(v - (a + b) / 2, axis=1) < 0.035
            high += 0.0009 * line(a - (b - a) * 0.12, b + (b - a) * 0.12, 0.0024) * back * near
    high *= worn
    for c, out, way, wide in list_:  # the nail lies in the finger tip, with a small step around it
        e = v - c
        a, b, h = e @ way / 0.0082, e @ np.cross(way, out) / wide, e @ out
        r = (np.abs(a) ** 3 + np.abs(b) ** 3) ** (1 / 3)
        on = np.clip((n @ out) * 2, 0, 1) * (np.abs(h) < 0.010)
        high += on * (0.0006 * np.exp(-(((r - 1.12) / 0.16) ** 2)) - 0.0003 * np.clip((1.0 - r) / 0.1, 0, 1))
    return high, n


def _hand_bones(me, side, v, f, coarse, used, fine):
    """How the skin of a hand follows its bones. Each finger only knows its own: by nearness alone the skin of one finger
    goes along with the next one, and webs stretch between them. At the wrist and at the middle joints the bend is spread
    over a stretch of skin that is as long as the joint is thick, shorter over the knuckle than inside the bend."""
    p, j = me.p, me.j
    names = [b for b in p.bones if b.startswith(side)]
    w = p.weights[used][:, [p.bones.index(b) for b in names]]
    w = np.c_[w, 1 - w.sum(1)]
    w = np.concatenate([finer(np.c_[w, w * 0][:, i : i + 3], coarse, fine, plain=True)[0] for i in range(0, w.shape[1], 3)], 1)[:, : len(names)]
    w = dict(zip(names, w.T))
    for b in [b for b in names if b.endswith("Distal")]:
        w[b.replace("Distal", "Intermediate")] = w[b.replace("Distal", "Intermediate")] + w.pop(b)
    grown = lambda q: (q - j[side + "Hand"]) * me.big + j[side + "Hand"]
    palm = nails(me, side)[1]
    a, b = j[side + "LowerArm"], j[side + "Hand"]
    along = unit(b - a)
    arm, hand_ = side + "LowerArm", side + "Hand"
    fingers = sum(x for n, x in w.items() if any(q in n for q in ("Thumb", "Index", "Middle", "Ring", "Little")))
    both = w[arm] + w[hand_]
    k = ease(((v - b) @ along + 0.034) / 0.056)
    k = np.maximum(k, np.clip(fingers * 4, 0, 1))
    w[arm], w[hand_] = both * (1 - k), both * k
    for n in ARM_END[2:]:
        first, then = side + n + "Proximal", side + n + "Intermediate"
        at, on, end = grown(j[first]), grown(j[then]), grown(j[side + n + "Distal"])
        way = unit(unit(on - at) + unit(end - on))
        both = w[first] + w[then]
        e = v - on
        thick = np.quantile(np.linalg.norm(e - np.outer(e @ way, way), axis=1)[(both > 0.6) & (np.abs(e @ way) < 0.004)], 0.5)
        inside = np.clip(e @ palm / thick, -1, 1)
        k = ease(e @ way / (thick * (1.25 + 0.45 * inside)) + 0.5)
        w[first], w[then] = both * (1 - k), both * k
    w = {b: x for b, x in w.items() if x.max() > 0.01}
    return Given(v, normals(v, f), w)


def hand(fig, me, side, paint, start=0.90, tris=1300, sheet="", worn=0.0, grain=None):
    """Forearm and hand, from this far down the upper arm (1 is the elbow, 2 the wrist). worn: 0 smooth to 1 with
    big knuckles, sinews and veins, as an old sailor's."""
    p, j = me.p, me.j
    a, b, w = j[side + "UpperArm"], j[side + "LowerArm"], j[side + "Hand"]
    upper = ((p.v - a) @ unit(b - a)) / np.linalg.norm(b - a)
    lower = ((p.v - b) @ unit(w - b)) / np.linalg.norm(w - b)
    keep = (part_of(p, *(side + n for n in ARM_END)) > 0.5) & (upper > min(start, 1) if start <= 1 else lower > start - 1) & (np.arange(len(p.v)) < SKIN_POINTS)
    v, f, used = p.piece(keep)
    k = np.clip(lower[used] * 1.6 - 0.5, 0, 1)[:, None]
    v = v * (1 - k) + ((v - w) * me.big + w) * k
    fine, coarse = 1 if fig.lit == "drawn" else 3 if worn else 2, f
    v, f = finer(v, f, fine)
    bones = "body" if fig.lit == "drawn" else _hand_bones(me, side, v, f, coarse, used, fine)
    if worn:
        high, n = _worn_hand(me, side, v, f, worn)
        v = v + n * high[:, None]
    fig.add(f"arm.{side[0]}", v, f, paint, bones=bones, tris=tris, density=0.9, sheet=sheet, grain=grain)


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


def boot_line(me, side, low, shaft, worn=0.003):
    """Middle and half width of a boot's shaft at any height."""
    ankle, top = me.j[side + "Foot"], low[2] - 0.012

    def line(z):
        u = np.clip((z - ankle[2]) / (top - ankle[2]), 0, 1)
        return ankle[0] + (low[0] - ankle[0]) * u, ankle[1] + 0.004 + (low[1] - ankle[1]) * u, shaft[0] + (shaft[1] - shaft[0]) * u + worn * np.sin(u * 14)

    return line


def boots(me, side, low, wide=0.044, shaft=(0.043, 0.063), long=0.050, heel=0.030, worn=0.003, plump=0.0, splay=0.0, sole=0.024, full=0.0):
    """One boot up to just under the point low. shaft: half width at the ankle and at the top. worn: waves in the leather.
    splay: how far the toe points outward, in metres."""
    ankle, toe = me.j[side + "Foot"], me.j[side + "Toes"]
    v, f = boot(
        ankle,
        vec(toe[0] * 1.04 + splay * np.sign(toe[0]), toe[1] - long, 0),
        vec(ankle[0], ankle[1] + heel, 0),
        low[2] - 0.012,
        boot_line(me, side, low, shaft, worn),
        wide,
        plump=plump,
        sole=sole,
        full=full,
    )
    return largest_piece(v, f)


def turndown(me, side, low, shaft, high=0.075, out=0.014, around=20, flare=0.0, slack=0.0):
    """The turned-down top of a boot. It closes over the trousers, so no gap shows from above. flare: how much wider it is below.
    slack: 0 for a stiff new boot, 0.3 for soft old leather."""
    line = boot_line(me, side, low, shaft)
    r = shaft[1] + np.array([-0.055, -0.004, out * 0.55, out, out * 1.25, out * 1.3, out * 0.7, -0.012])
    h = low[2] + np.array([0.016, 0.026, 0.024, 0.012, 0.030 - high * 0.8, 0.030 - high, 0.024 - high, 0.030 - high])
    r = r + flare * np.array([0, 0, 0, 0, 0.8, 1, 1, 0])
    a = np.linspace(0, 2 * math.pi, around, endpoint=False)
    rows = []
    for w, z in zip(r, h):
        x, y, _ = line(z)
        wave = 1 + 0.02 * np.sin(3 * a + z * 40)
        sag = slack * np.clip((h.max() - z) / high, 0, 1)  # old leather: the lower edge dips and swings out unevenly
        wave = wave + sag * (0.10 * np.sin(2 * a + 1.1) + 0.06 * np.sin(5 * a + 0.4 + 9 * sag))
        rows.append(np.c_[x + np.sin(a) * w * wave, y - np.cos(a) * w * 1.12 * wave, z + sag * 0.05 * (np.sin(2 * a + 2.2) + 0.5 * np.sin(3 * a))])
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
    more["extra"] = {**{b: ("Head", c) for b, c in getattr(me, "balls", {}).items()}, **(more.get("extra") or {})}
    rig = Rig(j, curtains, person=me.grown_person(), **more)
    rig.curled = getattr(me.p, "curled", {})
    return rig

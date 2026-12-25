"""The shared move library. Every move is a handful of key poses that any body can play.

Setting off, halting, drawing and putting up are worked out from the standing poses and the gaits, see steps.py.

Reading a key: hip = hips (forward, left, up) from standing; hr/ch = hips and chest (turn left, lean
forward, lean right); look = head (turn, nod); fR/fL = feet; fRr/fLr = foot (turn, heel up);
hR/hL = hands, from between the shoulders; sw/sl = where the weapon in the right/left hand points;
eR/eL = where the elbows point; two = left hand's place along a two-handed weapon; gR/gL = grip,
0 open to 1 closed. Distances are in body units, see motion.py.

Timing follows good turn-based fights: about 0.4 s from order to contact, a longer follow-through,
and a short freeze on contact. Waiting fighters stay low with bent knees.
"""

import importlib.util
import json
import math
import os

import numpy as np

from .grounded import Grounded
from .motion import Clip, V, tracks
from .photo import style_file
from .steps import change, coming_to_rest, setting_off, turning

# ready with a one-handed weapon, right foot in front
GUARD = dict(
    hip=(0, 0, -0.085),
    hr=(20, 7, 0),
    ch=(-6, 9, 0),
    look=(0, 4),
    fR=(0.24, -0.11, 0),
    fRr=(-6, 0),
    fL=(-0.26, 0.14, 0),
    fLr=(40, 0),
    hR=(0.38, -0.16, -0.16),
    sw=(0.80, 0.16, 0.50),
    hL=(0.14, 0.27, -0.22),
    sl=(0, 0, 0),
    eR=(-0.5, -0.6, -0.6),
    eL=(-0.5, 0.6, -0.6),
    gR=0.95,
    gL=0.45,
    two=0,
    edR=(0.66, 0.0, -0.75),
    heels=1,
    spinR=0,
    spinL=0,
    slackR=0,
    slackL=0,
    kR=0,
    kL=0,
    drop=(0, 0, 0, 0, 0),
)
# ready with a two-handed weapon, left foot and left hand in front
GUARD2 = dict(
    GUARD,
    hr=(-32, 7, 0),
    ch=(-8, 8, 0),
    look=(0, 4),
    fR=(-0.26, -0.13, 0),
    fRr=(-48, 0),
    fL=(0.27, 0.10, 0),
    fLr=(6, 0),
    hR=(-0.02, -0.26, -0.36),
    sw=(0.96, 0.12, 0.17),
    eR=(-0.8, -0.6, -0.2),
    eL=(-0.2, 0.5, -0.8),
    gL=0.95,
    two=0.62,
)
del GUARD2["edR"]  # a shaft has no edge
# at ease, outside a fight
EASE = dict(
    GUARD,
    hip=(0, 0, -0.012),
    hr=(4, 1, 0),
    ch=(-3, 1, 0),
    look=(0, 0),
    fR=(0.03, -0.115, 0),
    fRr=(-10, 0),
    fL=(-0.03, 0.125, 0),
    fLr=(12, 0),
    hR=(0.05, -0.27, -0.50),
    sw=(0.55, -0.10, -0.80),
    hL=(0.05, 0.27, -0.50),
    eR=(-0.7, -0.6, -0.1),
    eL=(-0.7, 0.6, -0.1),
    gR=0.9,
    gL=0.35,
    edR=(0.3, -0.7, -0.5),
)
EASE2 = dict({c: v for c, v in EASE.items() if c != "edR"}, hR=(0.20, -0.30, -0.16), sw=(0.03, -0.05, 1.0), eR=(-0.4, -0.7, -0.5))  # a spear stands beside the body


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def gait(base, stride, lift, planted, sink, lean, swing, bounce, heel, twist, arms=None, aim=None, side=0.075):
    """Walking or running on the spot. stride: ground covered per cycle, planted: share of time a foot is down.

    The foot on the ground always moves back at one steady speed, so it does not slide when the
    game moves the character forward by `stride` body units per cycle.
    """

    def foot(t):
        t %= 1.0
        half = stride * planted / 2
        if t < planted:
            u = t / planted
            x = half - stride * t
            roll = -heel[0] * (1 - smooth(u / 0.18)) + heel[1] * smooth((u - 0.62) / 0.38)
            return x, 0.0, roll
        u = (t - planted) / (1 - planted)
        m = -stride * (1 - planted)  # the foot already moves back with the ground when it lands
        x = (2 * u**3 - 3 * u * u + 1) * -half + (u**3 - 2 * u * u + u) * m + (3 * u * u - 2 * u**3) * half + (u**3 - u * u) * m
        up = lift * math.sin(math.pi * u**0.85) ** 1.2
        return x, up, heel[1] * (1 - smooth(u / 0.55)) - heel[0] * smooth((u - 0.6) / 0.4)

    def pose(t):
        k = dict(base)
        for s, at, m in (("R", t, -1), ("L", t + 0.5, 1)):
            x, up, roll = foot(at)
            k["f" + s] = V(x, m * side * (1 + 0.15 * math.sin(math.pi * up / max(lift, 1e-3))), up)
            k[f"f{s}r"] = V(m * 6, roll)
        c, s2 = math.cos(2 * math.pi * (t - 0.02)), math.cos(4 * math.pi * (t - bounce[1]))
        k["hip"] = V(0.0, -0.022 * math.sin(2 * math.pi * (t + 0.04)) * (1 if sink < 0.1 else 0.5), -sink - bounce[0] * s2)
        k["hr"] = V(twist * c, lean * 0.5, 3.0 * math.sin(2 * math.pi * (t + 0.04)))
        k["ch"] = V(-2.1 * twist * c, lean * 0.6, -3.4 * math.sin(2 * math.pi * (t + 0.04)))
        k["look"] = V(0, 2)
        if arms:
            f = swing * math.cos(2 * math.pi * t)
            if "R" in arms:
                a = arms["R"]
                k["hR"], k["eR"] = V(a[0] - f, -a[1] + 0.05 * f, a[2] + a[3] * max(-f, 0)), V(-0.9, -0.35, -0.3)
            if "L" in arms:
                a = arms["L"]
                k["hL"], k["eL"] = V(a[0] + f, a[1] - 0.05 * f, a[2] + a[3] * max(f, 0)), V(-0.9, 0.35, -0.3)
        if aim:
            b = 0.02 * s2
            k.update({c_: np.array(v, float) + (V(b, 0, b) if c_ == "hR" else 0) for c_, v in aim.items()})
        return k

    return pose


def idle(base, name, fight):
    """Standing: weight shifts slowly from one leg to the other, the head looks around a little."""
    b = {c: np.atleast_1d(np.array(v, float)) for c, v in base.items()}
    size = 1.0 if fight else 0.8

    def pose(t):
        a = math.sin(2 * math.pi * t)
        c = math.sin(4 * math.pi * t + 0.6)
        k = dict(b)
        k["hip"] = b["hip"] + V(0.004 * c, 0.024 * a * size, -0.008 * abs(a) - (0.006 * c if fight else 0))
        k["hr"] = b["hr"] + V(1.5 * a, 0.6 * c, -2.2 * a * size)
        k["ch"] = b["ch"] + V(-1.0 * a, 0.8 * c, 2.8 * a * size)
        k["look"] = b["look"] + V((4 if fight else 9) * math.sin(2 * math.pi * t - 0.9), 1.4 * c)
        k["hR"] = b["hR"] + V(0.012 * c, 0, 0.016 * c)
        k["hL"] = b["hL"] + V(0.010 * math.sin(4 * math.pi * t - 0.4), 0, 0.012 * c)
        return k

    return Clip(name, 3.6 if fight else 5.0, base=base, pose_at=pose, loop=True, breathe=0.9, face={0.0: {}, 0.55: {"blink": 0}, 0.57: {"blink": 1}, 0.595: {"blink": 0}})


# --- attacks -----------------------------------------------------------------------------------
def slash():
    """A quick cut from the right shoulder down to the left hip, one step in."""
    g = GUARD
    return {
        0.00: dict(g),
        0.16: dict(
            hip=(-0.09, 0.01, -0.13),
            hr=(-10, -2, 0),
            ch=(-28, -6, -7),
            look=(0, 3),
            hR=(-0.06, -0.32, 0.34),
            sw=(-0.72, -0.10, 0.62),
            hL=(0.40, 0.13, 0.0),
            eR=(-0.3, -1, 0),
            eL=(0, 0.7, -0.7),
            fR=(0.24, -0.11, 0.0),
        ),
        0.26: dict(hip=(0.02, 0.01, -0.12), hr=(-4, 4, 0), ch=(-32, -2, -7), hR=(-0.02, -0.31, 0.46), sw=(-0.66, -0.12, 0.76), hL=(0.32, 0.18, -0.02), fR=(0.42, -0.10, 0.075), fRr=(-4, -10)),
        0.35: dict(hip=(0.20, 0.0, -0.14), hr=(10, 11, 0), ch=(-6, 9, 0), hR=(0.38, -0.17, 0.32), sw=(0.55, -0.10, 0.85), hL=(0.06, 0.31, -0.13), fR=(0.68, -0.09, 0.012), fRr=(-4, -6)),
        0.40: dict(hip=(0.31, 0, -0.19), hr=(21, 16, 0), ch=(11, 17, 4), hR=(0.55, 0.0, 0.03), sw=(1, 0.12, 0.04), fR=(0.70, -0.09, 0), fRr=(-4, 0)),
        0.44: dict(hip=(0.34, 0, -0.215), hr=(28, 20, 0), ch=(20, 22, 5), hR=(0.46, 0.20, -0.18), sw=(0.80, 0.45, -0.42)),
        0.51: dict(hip=(0.37, 0.02, -0.26), hr=(36, 25, 0), ch=(27, 27, 6), hR=(0.24, 0.37, -0.38), sw=(0.12, 0.72, -0.68), hL=(-0.18, 0.34, -0.18), look=(4, 16)),
        0.64: dict(hip=(0.38, 0.02, -0.30), hr=(38, 28, 0), ch=(28, 30, 7), hR=(0.20, 0.38, -0.41), sw=(0.05, 0.72, -0.69), look=(3, 18)),
        0.86: dict(hip=(0.30, 0.02, -0.24), hr=(33, 21, 0), ch=(20, 23, 5), hR=(0.25, 0.30, -0.38), sw=(0.35, 0.62, -0.66), look=(1, 8), fR=(0.70, -0.09, 0), fRr=(-4, 0)),
        1.06: dict(hip=(0.12, 0.01, -0.14), hr=(25, 12, 0), ch=(4, 14, 2), hR=(0.33, 0.02, -0.28), sw=(0.72, 0.36, -0.10), hL=(0.0, 0.31, -0.24), fR=(0.42, -0.10, 0.06), fRr=(-6, -8)),
        1.30: dict(g),
    }


def heavy_slash():
    """The same cut with a long, readable wind-up. Contact at 1.05."""
    return {
        0.0: dict(GUARD),
        0.42: dict(
            hip=(-0.13, 0.02, -0.13), hr=(-20, -4, 0), ch=(-26, -8, -6), look=(0, 2), hR=(-0.02, -0.34, 0.34), sw=(-0.55, -0.10, 0.68), hL=(0.42, 0.10, 0.0), eR=(-0.3, -1, -0.1), eL=(0, 0.7, -0.7)
        ),
        0.82: dict(hip=(-0.19, 0.02, -0.18), hr=(-30, -7, 0), ch=(-38, -12, -9), hR=(-0.12, -0.31, 0.42), sw=(-0.90, -0.02, 0.22), hL=(0.46, 0.09, 0.03), fR=(0.24, -0.11, 0), fRr=(-6, 0)),
        0.91: dict(hip=(-0.04, 0.01, -0.13), hr=(-14, 0, 0), ch=(-36, -6, -8), hR=(-0.06, -0.32, 0.46), sw=(-0.85, -0.08, 0.45), hL=(0.40, 0.14, 0.0), fR=(0.36, -0.10, 0.07), fRr=(-4, -10)),
        0.98: dict(hip=(0.14, 0, -0.12), hr=(4, 8, 0), ch=(-20, 2, -4), hR=(0.16, -0.26, 0.48), sw=(-0.25, -0.15, 1), hL=(0.18, 0.27, -0.08), fR=(0.62, -0.09, 0.05), fRr=(-4, -12)),
        1.02: dict(hip=(0.25, 0, -0.17), hr=(14, 14, 0), ch=(0, 12, 2), hR=(0.46, -0.13, 0.24), sw=(0.75, -0.05, 0.70), hL=(0.02, 0.33, -0.15), fR=(0.70, -0.09, 0), fRr=(-4, 0)),
        1.05: dict(hip=(0.32, 0, -0.20), hr=(21, 16, 0), ch=(11, 17, 4), hR=(0.55, 0.0, 0.02), sw=(1, 0.12, 0.02)),
        1.09: dict(hip=(0.35, 0, -0.22), hr=(28, 20, 0), ch=(20, 22, 5), hR=(0.46, 0.20, -0.18), sw=(0.80, 0.45, -0.42)),
        1.16: dict(hip=(0.38, 0.02, -0.27), hr=(37, 25, 0), ch=(28, 28, 6), hR=(0.24, 0.38, -0.40), sw=(0.12, 0.72, -0.70), hL=(-0.18, 0.34, -0.18), look=(4, 18)),
        1.32: dict(hip=(0.39, 0.02, -0.32), hr=(39, 29, 0), ch=(29, 31, 7), hR=(0.20, 0.38, -0.43), sw=(0.05, 0.72, -0.70), look=(3, 20)),
        1.80: dict(hip=(0.37, 0.02, -0.29), hr=(36, 25, 0), ch=(26, 27, 6), hR=(0.24, 0.36, -0.41), sw=(0.18, 0.68, -0.68), hL=(-0.12, 0.34, -0.24), look=(1, 8), fR=(0.70, -0.09, 0), fRr=(-4, 0)),
        2.15: dict(hip=(0.18, 0.01, -0.17), hr=(27, 14, 0), ch=(6, 16, 3), hR=(0.30, 0.10, -0.33), sw=(0.62, 0.40, -0.45), fR=(0.44, -0.10, 0.06), fRr=(-6, -8)),
        2.50: dict(GUARD),
    }


def thrust():
    """Two-handed: the spear is drawn back, then the whole body goes in behind the point."""
    g = GUARD2
    return {
        0.00: dict(g),
        0.18: dict(hip=(-0.13, -0.02, -0.14), hr=(-46, 3, 0), ch=(-14, 4, 3), hR=(-0.28, -0.24, -0.26), sw=(0.98, 0.14, 0.10), two=0.70, fL=(0.27, 0.10, 0.0), look=(0, 5)),
        0.28: dict(hip=(0.02, 0, -0.12), hr=(-40, 8, 0), ch=(-14, 6, 2), hR=(-0.24, -0.23, -0.24), sw=(0.99, 0.10, 0.08), fL=(0.46, 0.09, 0.07), fLr=(4, -10)),
        0.36: dict(hip=(0.24, 0.02, -0.18), hr=(-14, 15, 0), ch=(4, 12, 0), hR=(0.14, -0.20, -0.18), sw=(1, 0.05, 0.06), fL=(0.70, 0.08, 0.008), fLr=(4, -5), two=0.52),
        0.40: dict(hip=(0.33, 0.02, -0.215), hr=(2, 19, 0), ch=(14, 15, 0), hR=(0.36, -0.14, -0.13), sw=(1, 0.02, 0.05), two=0.42, fL=(0.72, 0.08, 0), fLr=(4, 0), fR=(-0.26, -0.13, 0), fRr=(-48, 0)),
        0.48: dict(hip=(0.37, 0.02, -0.24), hr=(8, 22, 0), ch=(18, 18, 0), hR=(0.40, -0.12, -0.14), sw=(1, 0.0, 0.02), two=0.40, fRr=(-48, 22), look=(2, 8)),
        0.62: dict(hip=(0.37, 0.02, -0.245), hr=(8, 22, 0), ch=(18, 18, 0), hR=(0.39, -0.12, -0.15), sw=(1, 0.0, 0.01), two=0.40),
        0.80: dict(hip=(0.26, 0.0, -0.20), hr=(-14, 14, 0), ch=(2, 12, 2), hR=(0.02, -0.22, -0.26), sw=(0.98, 0.08, 0.10), two=0.58, fL=(0.72, 0.08, 0), fLr=(4, 0), fRr=(-48, 6)),
        1.02: dict(hip=(0.09, 0, -0.13), hr=(-28, 9, 0), ch=(-6, 9, 0), hR=(-0.02, -0.25, -0.34), fL=(0.46, 0.09, 0.055), fLr=(6, -8), fRr=(-48, 0), two=0.62),
        1.26: dict(g),
    }


def shot():
    """Drawing and loosing a bow held in the left hand. The arrow leaves at 0.95."""
    side = dict(
        GUARD,
        hip=(0, 0, -0.055),
        hr=(-66, 2, 0),
        ch=(-14, 2, 0),
        look=(0, 1),
        fL=(0.20, 0.05, 0),
        fLr=(-28, 0),
        fR=(-0.20, -0.06, 0),
        fRr=(-84, 0),
        hL=(0.42, 0.10, -0.22),
        sl=(0.25, 0.35, 0.9),
        eL=(-0.2, 0.9, -0.4),
        hR=(0.24, -0.02, -0.26),
        sw=(0, 0, 0),
        eR=(-0.3, -0.9, -0.2),
        gL=0.95,
        gR=0.75,
    )
    return {
        0.00: dict(side),
        0.28: dict(hL=(0.60, 0.12, 0.10), sl=(0.06, 0.10, 1), hR=(0.40, 0.05, 0.10), eR=(-0.3, -0.9, 0.3), ch=(-12, -2, 0), look=(0, 0)),
        0.60: dict(hL=(0.66, 0.13, 0.14), sl=(0.02, 0.03, 1), hR=(0.04, -0.12, 0.13), eR=(-0.8, -0.5, 0.35), hip=(-0.015, 0, -0.06), ch=(-16, -3, 0)),
        0.93: dict(hL=(0.665, 0.13, 0.145), sl=(0.02, 0.03, 1), hR=(0.015, -0.13, 0.13), hip=(-0.02, 0, -0.06), gR=0.75),
        0.98: dict(hL=(0.655, 0.16, 0.13), sl=(0.12, 0.03, 0.98), hR=(-0.09, -0.24, 0.14), gR=0.15, ch=(-22, -4, 0)),
        1.35: dict(hL=(0.64, 0.15, 0.10), sl=(0.18, 0.05, 0.96), hR=(-0.10, -0.26, 0.10), gR=0.25, look=(0, 0), ch=(-20, -3, 0)),
        1.80: dict(side),
    }


def cast():
    """A spell: gather between the hands, then throw it forward with the left palm. Release at 0.80."""
    return {
        0.00: dict(GUARD),
        0.30: dict(
            hip=(-0.05, 0.01, -0.12),
            hr=(14, 9, 0),
            ch=(-4, 10, 0),
            look=(0, 14),
            hL=(0.26, 0.09, -0.16),
            eL=(-0.2, 0.9, -0.5),
            gL=0.35,
            hR=(0.18, -0.26, -0.24),
            sw=(0.55, -0.55, 0.62),
            eR=(-0.4, -0.9, -0.2),
        ),
        0.58: dict(hip=(-0.12, 0.02, -0.10), hr=(34, -4, 0), ch=(20, -9, 5), look=(-4, -4), hL=(-0.06, 0.36, 0.26), eL=(-0.5, 0.8, 0.1), gL=0.55, hR=(0.28, -0.24, -0.06), sw=(0.45, -0.50, 0.74)),
        0.70: dict(hip=(0.02, 0.01, -0.13), hr=(18, 5, 0), ch=(8, 2, 2), hL=(0.18, 0.24, 0.30), gL=0.25),
        0.80: dict(hip=(0.16, 0, -0.17), hr=(-14, 14, 0), ch=(-26, 13, 0), look=(0, 3), hL=(0.66, 0.06, 0.12), eL=(-0.2, 0.8, -0.5), gL=0.0, hR=(-0.16, -0.36, -0.16), sw=(-0.10, -0.80, 0.55)),
        0.90: dict(hip=(0.18, 0, -0.18), hr=(-17, 16, 0), ch=(-28, 14, 0), hL=(0.67, 0.05, 0.10), gL=0.0),
        1.15: dict(hip=(0.17, 0, -0.17), hr=(-15, 14, 0), ch=(-24, 13, 0), hL=(0.65, 0.07, 0.08), gL=0.1),
        1.65: dict(GUARD),
    }


def parry(g, two):
    """The other one misses: the weapon meets the blow in front of the body and throws it aside. Contact at 0.16."""
    b, f = ("fR", "fL") if two else ("fL", "fR")  # back foot, front foot
    m = -1 if two else 1
    spot, hip, hr, ch = np.array(g[b], float), np.array(g["hip"], float), np.array(g["hr"], float), np.array(g["ch"], float)
    keys = dict(
        hip={0.04: hip, 0.16: hip + V(-0.055, 0.010 * m, -0.030), 0.26: hip + V(-0.075, 0.014 * m, -0.040), 0.50: hip + V(-0.015, 0, -0.010), 0.85: hip},
        hr={0.04: hr, 0.16: hr + V(9, -3, -2), 0.30: hr + V(5, -2, -1), 0.80: hr},
        ch={0.04: ch, 0.16: ch + V(14, -6, -5), 0.24: ch + V(15, -7, -5), 0.42: ch + V(-8, 0, 1), 0.85: ch},
    )
    keys[b] = {0.04: spot, 0.11: spot + V(-0.03, 0, 0.035), 0.18: spot + V(-0.06, 0, 0), 0.48: spot + V(-0.06, 0, 0), 0.57: spot + V(-0.03, 0, 0.035), 0.67: spot}
    if two:  # the shaft swings up across the body
        keys.update(
            hR={0.02: g["hR"], 0.14: (0.10, -0.30, -0.22), 0.20: (0.09, -0.30, -0.20), 0.34: (0.08, -0.22, -0.30), 0.85: g["hR"]},
            sw={0.02: g["sw"], 0.14: (0.62, 0.50, 0.62), 0.20: (0.56, 0.58, 0.60), 0.34: (0.90, -0.16, 0.36), 0.46: (0.94, -0.14, 0.24), 0.85: g["sw"]},
        )
    else:
        keys.update(
            hR={0.02: g["hR"], 0.14: (0.36, 0.08, 0.02), 0.20: (0.30, 0.09, 0.03), 0.34: (0.38, -0.22, -0.06), 0.46: (0.40, -0.28, -0.12), 0.85: g["hR"]},
            sw={0.02: g["sw"], 0.14: (0.16, 0.30, 0.94), 0.20: (0.02, 0.42, 0.90), 0.34: (0.62, -0.35, 0.70), 0.46: (0.78, -0.32, 0.54), 0.80: g["sw"]},
            edR={0.02: g["edR"], 0.15: (0.60, 0.75, 0.0), 0.24: (0.60, 0.75, 0.0), 0.44: (0.40, -0.75, -0.45), 0.80: g["edR"]},
        )
    return tracks(**keys)


# --- being hit and falling ---------------------------------------------------------------------------
def hurt(g, two):
    """Contact at 0.10: whiplash, two steps back that were not planned, the knees give, and then back to the old place."""
    t = 0.10
    m = -1 if two else 1  # which side is in front
    a, b = ("fL", "fR") if two else ("fR", "fL")  # front foot, back foot
    k = {
        0.0: dict(g),
        t: dict(ch=(0, -3, -2), hip=(-0.06, 0, -0.09)),
        t + 0.05: dict(hip=(-0.17, -0.03 * m, -0.09), hr=(32 * m, -18, -8 * m), ch=(24 * m, -20, -14 * m), look=(4, -6)),
        t + 0.11: dict(look=(34 * m, -28), hip=(-0.20, -0.03 * m, -0.10), hr=(34 * m, -16, -8 * m), ch=(22 * m, -18, -12 * m)),
        t + 0.24: dict(hip=(-0.35, 0.03 * m, -0.20), hr=(30 * m, 4, 6 * m), ch=(12 * m, 4, 10 * m), look=(18 * m, 2)),
        t + 0.36: dict(hip=(-0.42, -0.02 * m, -0.15), hr=(20 * m, 16, -6 * m), ch=(2, 24, -6 * m), look=(-6 * m, 30)),
        t + 0.48: dict(hip=(-0.44, 0.05 * m, -0.27), hr=(26 * m, 26, 8 * m), ch=(8 * m, 28, 12 * m), look=(2, 30)),
        t + 0.64: dict(hip=(-0.455, 0.02 * m, -0.33), hr=(23 * m, 30, 3 * m), ch=(5 * m, 30, 8 * m), look=(-2, 32)),
        t + 1.05: dict(hip=(-0.43, 0.03 * m, -0.24), hr=(24 * m, 22, 4 * m), ch=(4 * m, 22, 7 * m), look=(-2, 8)),
        t + 1.36: dict(hip=(-0.24, 0.01 * m, -0.14), hr=(g["hr"][0], 12, 0), ch=(g["ch"][0], 13, 2 * m), look=(0, 4)),
        t + 1.80: dict(hip=g["hip"], hr=g["hr"], ch=g["ch"], look=g["look"]),
    }
    fa, fb = np.array(g[a], float), np.array(g[b], float)
    ya, yb = g[a + "r"][0], g[b + "r"][0]
    back = V(-0.42, 0, 0)
    for s, v in {
        t: {a: fa, b: fb},
        t + 0.11: {b: fb + V(-0.18, 0.02 * m, 0.09), b + "r": (yb, 16), a: fa, a + "r": (ya, 0)},
        t + 0.24: {b: fb + back, b + "r": (yb, 0), a: fa, a + "r": (ya, 0)},
        t + 0.36: {a: fa + back * 0.5 + V(0, 0, 0.09), a + "r": (ya, 14)},
        t + 0.48: {a: fa + back, a + "r": (ya, 0)},
        t + 1.08: {a: fa + back, a + "r": (ya, 0)},  # the front foot goes first, the other one follows
        t + 1.21: {a: fa + back * 0.5 + V(0, 0, 0.055), a + "r": (ya, -4)},
        t + 1.34: {a: fa, a + "r": (ya, 0), b: fb + back, b + "r": (yb, 0)},
        t + 1.48: {b: fb + back * 0.5 + V(0, 0, 0.055), b + "r": (yb, 12)},
        t + 1.62: {b: fb, b + "r": (yb, 0)},
    }.items():
        k.setdefault(s, {}).update({c: tuple(x) for c, x in v.items()})
    if two:
        k[t + 0.05].update(hR=(0.02, -0.34, -0.10), sw=(0.80, 0.30, 0.52), two=0.62)
        k[t + 0.11].update(hR=(0.04, -0.36, -0.06), sw=(0.70, 0.32, 0.66))
        k[t + 0.36].update(hR=(0.0, -0.28, -0.30), sw=(0.82, 0.30, 0.10))
        k[t + 0.64].update(hR=(0.06, -0.26, -0.34), sw=(0.88, 0.28, -0.12))
        k[t + 1.80].update(hR=g["hR"], sw=g["sw"], two=g["two"])
    else:
        k[t + 0.05].update(hR=(0.20, -0.50, 0.10), sw=(0.10, -0.75, 0.70), hL=(0.02, 0.55, 0.10))
        k[t + 0.11].update(hR=(0.10, -0.54, 0.02), sw=(-0.10, -0.80, 0.45), hL=(0.06, 0.50, 0.02))
        k[t + 0.24].update(hR=(0.12, -0.46, -0.24), sw=(0.30, -0.60, -0.40), hL=(0.22, 0.12, -0.20), eL=(-0.2, 0.9, -0.3))
        k[t + 0.36].update(hR=(0.26, -0.36, -0.34), sw=(0.70, -0.35, -0.50), hL=(0.18, 0.02, -0.29))
        k[t + 0.64].update(hR=(0.24, -0.30, -0.40), sw=(0.62, -0.16, -0.66))
        k[t + 1.05].update(hR=(0.26, -0.28, -0.36), sw=(0.70, -0.10, -0.50), hL=(0.18, 0.02, -0.29))
        k[t + 1.80].update(hR=g["hR"], sw=g["sw"], hL=g["hL"], eL=g["eL"])
    return k


def fall(g, two):
    """Contact at 0.10: the legs go, the knees hit the ground, the body tips onto its face and side."""
    t = 0.10
    k = {
        0.0: dict(g),
        t: dict(ch=(0, -3, -2), hip=(-0.05, 0, -0.10), hR=g["hR"], sw=g["sw"], hL=g["hL"], fR=g["fR"], fRr=g["fRr"], fL=g["fL"], fLr=g["fLr"], gR=0.95, two=g["two"]),
        t + 0.05: dict(hip=(-0.13, -0.02, -0.10), hr=(28, -14, -6), ch=(22, -20, -12), look=(6, -8), hR=(0.24, -0.48, 0.06), sw=(0.20, -0.70, 0.70), hL=(0.04, 0.52, 0.06), two=0),
        t + 0.13: dict(look=(26, -26), hip=(-0.17, -0.01, -0.13), hR=(0.14, -0.50, -0.08), sw=(0.10, -0.80, 0.10)),
        t + 0.36: dict(
            hip=(-0.20, 0, -0.20),
            hr=(20, -2, 4),
            ch=(8, 4, 8),
            look=(6, 18),
            limp=0.3,
            hroll=6,
            hR=(0.06, -0.36, -0.46),
            sw=(0.30, -0.35, -0.80),
            hL=(0.08, 0.26, -0.46),
            eL=(-0.7, 0.5, -0.3),
            eR=(-0.7, -0.5, -0.3),
            fL=(-0.34, 0.14, 0),
            fLr=(36, 30),
            fR=(0.10, -0.11, 0),
            fRr=(-6, 6),
            gR=0.7,
        ),
        t + 0.50: dict(fR=(-0.18, -0.12, 0.07), fRr=(-8, 40), fL=(-0.42, 0.135, 0.04), fLr=(26, 52)),
        t + 0.66: dict(
            hip=(-0.06, 0, -0.44),
            hr=(12, 6, 4),
            ch=(2, 12, 8),
            look=(4, 20),
            limp=1,
            hroll=10,
            fL=(-0.50, 0.13, 0),
            fLr=(18, 72),
            fR=(-0.46, -0.13, 0),
            fRr=(-10, 72),
            hR=(-0.04, -0.34, -0.44),
            sw=(0.55, -0.45, -0.35),
            hL=(-0.02, 0.30, -0.45),
            gR=0.55,
            gL=0.4,
        ),
        t + 0.74: dict(hip=(-0.05, 0, -0.462), hr=(12, 13, 4), ch=(2, 24, 8), look=(4, 40), hR=(0.10, -0.32, -0.50), hL=(0.12, 0.26, -0.50)),
        t + 0.86: dict(hip=(-0.05, 0, -0.445), hr=(12, 9, 5), ch=(2, 18, 10), look=(4, 32), hR=(0.03, -0.32, -0.50), hL=(0.05, 0.27, -0.50)),
        t + 1.10: dict(hip=(-0.02, 0.0, -0.445), hr=(16, 14, 9), ch=(8, 22, 14), look=(6, 38), hroll=16, hR=(0.10, -0.32, -0.49), hL=(0.04, 0.27, -0.49)),
        t + 1.34: dict(
            drop=(0, 0, 0, 0, 0),
            hip=(0.15, 0.01, -0.56),
            hr=(20, 48, 14),
            ch=(10, 15, 10),
            look=(12, 24),
            hR=(0.02, -0.42, -0.34),
            sw=(0.62, -0.50, -0.10),
            hL=(-0.14, 0.40, -0.36),
            fL=(-0.50, 0.13, 0),
            fLr=(14, 78),
            fR=(-0.46, -0.13, 0.03),
            fRr=(-12, 78),
        ),
        t + 1.47: dict(
            drop=(0.6, 0.2, 0.3, 0.4, 0.4),
            hip=(0.28, 0.02, -0.77),
            hr=(18, 84, 10),
            ch=(6, 4, 4),
            look=(40, 4),
            hR=(0.10, -0.52, 0.12),
            sw=(0.70, -0.64, 0.10),
            hL=(-0.40, 0.34, 0.02),
            hroll=0,
            gR=0.45,
            slackL=0,
            slackR=0,
            kR=-30,
        ),
        t + 1.54: dict(hip=(0.305, 0.02, -0.72), hr=(18, 77, 13), ch=(5, -5, 6), look=(44, -12), hR=(0.24, -0.50, 0.0), sw=(0.72, -0.66, 0.03), hL=(-0.42, 0.34, 0.0)),
        t + 1.64: dict(
            drop=(0.9, 0.7, 0.8, 0.9, 0.9),
            hip=(0.31, 0.02, -0.77),
            hr=(18, 85, 9),
            ch=(4, 3, 4),
            look=(50, 2),
            hR=(0.27, -0.49, -0.08),
            sw=(0.73, -0.66, 0.0),
            hL=(-0.42, 0.33, -0.06),
            slackL=0.5,
            slackR=0.6,
            kR=-66,
        ),
        t + 1.80: dict(  # nothing holds him any more: one leg lies straight, the other has fallen open
            drop=(1, 1, 1, 1, 1),
            hip=(0.32, 0.02, -0.775),
            hr=(18, 86, 8),
            ch=(4, 2, 3),
            look=(52, 0),
            slackL=1,
            slackR=1,
            hR=(0.28, -0.49, -0.08),
            hL=(-0.42, 0.33, -0.07),
            fL=(-0.46, 0.12, 0.0),
            fLr=(18, 86),
            fR=(-0.14, -0.27, 0.0),
            fRr=(-24, 60),
        ),
    }
    if two:  # the other foot is in front
        k[t + 0.36].update(fR=(-0.34, -0.14, 0), fRr=(-46, 30), fL=(0.12, 0.11, 0), fLr=(6, 6))
        k[t + 0.50].update(fL=(-0.18, 0.12, 0.07), fLr=(8, 40), fR=(-0.42, -0.135, 0.04), fRr=(-28, 52))
    return k


def of(recipe, weapon, style):
    """The moves of one character: its own, if its folder has a moves.py with a library(), or else the set of its setting."""
    own = os.path.join(recipe, "moves.py")
    if os.path.exists(own):
        spec = importlib.util.spec_from_file_location("own_moves", own)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return complete(m.library(), weapon)
    with open(style_file(style)) as f:
        return library(weapon, json.load(f).get("moves", "lively"))


def complete(clips, weapon):
    """A bow and spells only have lively moves so far. Whoever has none of his own takes those."""
    have = {c.name for c in clips}
    return clips + [c for c in library(weapon) if c.name in ("shoot", "cast") and c.name not in have]


def library(weapon="one_hand", manner="lively"):
    """All clips for a character who carries this kind of weapon: one_hand, two_hand. manner: "grounded" for a grim
    setting, see grounded.py; it has no moves for two hands yet, so those stay lively."""
    two = weapon == "two_hand"
    if manner == "grounded" and not two:
        return complete(Grounded().library(), weapon)
    guard, ease = (GUARD2, EASE2) if two else (GUARD, EASE)
    steps = {"L": (0.04, 0.42), "R": (0.40, 0.80)}
    other = {"R": (0.04, 0.42), "L": (0.40, 0.80)}
    carry = dict(hR=(0.02, -0.30, -0.42), sw=(0.94, 0.06, 0.26), eR=(-0.8, -0.6, -0.1), sl=(0, 0, 0))
    wince = {0.0: {}, 0.10: {}, 0.16: {"blink": 0.8, "hurt": 1, "jaw_open": 0.7}, 0.6: {"hurt": 0.8, "blink": 0.1, "jaw_open": 0.2}, 1.8: {}}
    grit = lambda t, end: {0.0: {}, t - 0.2: {"angry": 0.6}, t: {"angry": 1, "jaw_open": 0.35}, t + 0.3: {"angry": 0.8}, end: {}}
    hold = {} if two else {"L": (0.03, 0.25, -0.46, 0.10)}
    walking, running = dict(seconds=1.06, stride=1.02, down=0.62), dict(seconds=0.68, stride=1.85, down=0.34)
    walk = gait(
        dict(ease, **carry),
        walking["stride"],
        0.075,
        walking["down"],
        0.025,
        4,
        0.17,
        (0.014, 0.10),
        (16, 34),
        6,
        arms=dict(hold, **({} if two else {"R": (0.03, 0.25, -0.46, 0.10)})),
        aim=carry if two else dict(sw=(0.75, -0.06, -0.50)),
    )
    run = gait(
        dict(guard, **carry),
        running["stride"],
        0.20,
        running["down"],
        0.085,
        15,
        0.27,
        (0.026, 0.02),
        (4, 48),
        10,
        arms=dict(hold, **({} if two else {"R": (0.10, 0.25, -0.24, 0.16)})),
        aim=dict(hR=(0.02, -0.21, -0.35), sw=(0.86, 0.42, 0.28), eR=(-0.8, -0.6, -0.1), two=0.42) if two else dict(sw=(0.80, 0.10, 0.45)),
    )
    clips = [
        idle(ease, "idle", False),
        idle(guard, "guard", True),
        Clip("walk", walking["seconds"], base=ease, pose_at=walk, loop=True, breathe=0, speed=walking["stride"] / walking["seconds"]),
        Clip("run", running["seconds"], base=guard, pose_at=run, loop=True, breathe=0, speed=running["stride"] / running["seconds"], face={0.0: {"angry": 0.4}}),
        Clip("turn_left", 0.70, base=guard, pose_at=turning(guard, 90, steps), breathe=0),
        Clip("turn_right", 0.70, base=guard, pose_at=turning(guard, -90, other), breathe=0),
        Clip("idle_turn_left", 0.95, base=ease, pose_at=turning(ease, 90, steps), breathe=0),
        Clip("idle_turn_right", 0.95, base=ease, pose_at=turning(ease, -90, other), breathe=0),
    ]
    front, back = ("L", "R") if two else ("R", "L")  # feet of the guard
    to_run = {front: (0.52, (0.085, 0.20), 9.0, 0.70), back: (0.60, (0.10, 0.12), 9.0, 0.90)}  # by the foot that goes first
    name = lambda what, foot: what + ("_left" if foot == "L" else "")
    for foot, rest_, how, move, (seconds, first, lean, pace) in (("R", ease, walking, walk, (0.60, (0.045, 0.22), 1.5, 0.75)), *((f, guard, running, run, to_run[f]) for f in "RL")):
        pose, come = setting_off(rest_, move, how, seconds, "L" if foot == "R" else "R", first, lean, pace)
        clips.append(Clip(name("walk_start" if move is walk else "run_start", foot), seconds, base=rest_, pose_at=pose, breathe=0, go=come, pace=pace))
    for foot, rest_, how, move, (seconds, back_, pace) in (
        ("R", ease, walking, walk, (0.80, -1.0, 0.75)),
        ("L", ease, walking, walk, (0.80, -1.0, 0.75)),
        (back, guard, running, run, (0.66, -5.0, 0.70)),
    ):
        pose, come = coming_to_rest(rest_, move, how, seconds, 0.0 if foot == "R" else 0.5, 0.62, back_, pace)
        clips.append(Clip(name("walk_stop" if move is walk else "run_stop", foot), seconds, base=rest_, pose_at=pose, breathe=0, go=come, pace=pace))
    up = {} if two else {"hR": {0.42: (0.34, -0.30, -0.02), 0.62: (0.44, -0.14, -0.10)}, "sw": {0.40: (0.50, -0.55, 0.62), 0.62: (0.92, 0.16, 0.30)}}
    down = {} if two else {"hR": {0.46: (0.26, -0.34, -0.26)}, "sw": {0.46: (0.80, -0.40, -0.10)}}
    clips += [
        Clip("draw", 0.85, change(ease, guard, 0.85, back + front, up), ease, breathe=0.5),
        Clip("rest", 1.15, change(guard, ease, 1.15, front + back, down), guard, breathe=0.5),
        Clip("parry", 0.95, parry(guard, two), guard, stop=(0.16, 0.05), hit=0.16, breathe=0.5, face=grit(0.18, 0.8)),
    ]
    if two:
        clips.append(Clip("attack", 1.36, thrust(), GUARD2, stop=(0.40, 0.08), hit=0.40, face=grit(0.40, 1.2)))
    else:
        clips.append(Clip("attack", 1.40, slash(), GUARD, stop=(0.40, 0.08), hit=0.40, cuts=(0.28, 0.58), face=grit(0.40, 1.2)))
        clips.append(Clip("heavy_attack", 2.62, heavy_slash(), GUARD, stop=(1.05, 0.10), hit=1.05, cuts=(0.93, 1.22), face=grit(1.05, 2.3)))
    clips += [
        Clip("shoot", 1.80, shot(), GUARD, hit=0.95, holds={"left": "bow"}, face={0.0: {}, 0.5: {"angry": 0.5}, 1.0: {"angry": 0.5}, 1.6: {}}),
        Clip("cast", 1.65, cast(), GUARD, hit=0.80, holds={} if not two else {"right": ""}, face=grit(0.80, 1.5)),
        Clip("hit", 2.05, hurt(guard, two), guard, hit=0.10, face=wince),
        Clip(
            "die",
            2.30,
            fall(guard, two),
            guard,
            hit=0.10,
            breathe=0,
            face={0.0: {}, 0.16: {"hurt": 1, "blink": 0.6, "jaw_open": 0.8}, 0.8: {"hurt": 0.6, "blink": 0.4, "jaw_open": 0.4}, 1.5: {"blink": 1, "jaw_open": 0.25}},
        ),
    ]
    return clips

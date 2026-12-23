"""Human bodies, heads and hands from the CC0 MakeHuman base body (assets/people.npz).

Person({"caucasian-male-young": 1, "nose-scale-vert-decr": 0.4}) mixes named shapes and gives a
clean, animation-ready head and hands in metres, with joints and skin weights. Clothes and hair
go on top. `shapes()` lists every name.
"""

import os

import numpy as np

_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "people.npz")
_data = {}


def data():
    if not _data:
        with np.load(_FILE) as z:
            _data.update({k: z[k] for k in z.files})
    return _data


def shapes():
    return [str(n) for n in data()["names"]]


def delta(name):
    """How one shape moves the points: (point numbers, movement in metres)."""
    d = data()
    k = shapes().index(name)
    a, b = d["start"][k], d["start"][k + 1]
    return d["index"][a:b], d["delta"][a:b] / 2e4


class Person:
    def __init__(self, mix):
        d = data()
        self.v = d["v"].astype(float).copy()
        self.f = d["f"].astype(int)
        joint = d["joint"].astype(float).copy()
        names = shapes()
        for n, w in mix.items():
            i, m = delta(n)
            self.v[i] += m * w
            joint += d["joint_delta"][names.index(n)] / 2e4 * w
        ground = self.v[:13380, 2].min()
        self.v[:, 2] -= ground
        joint[:, 2] -= ground
        self.joint = {str(n): joint[k] for k, n in enumerate(d["joints"])}
        self.weights = d["weights"] / 255.0
        self.bones = [str(b) for b in d["bones"]]
        self.height = float(self.v[:13380, 2].max())

    def piece(self, keep):
        """The faces whose points are all kept: (vertices, faces, point numbers)."""
        f = self.f[keep[self.f].all(1)]
        used = np.unique(f)
        new = np.zeros(len(self.v), int)
        new[used] = np.arange(len(used))
        return self.v[used], new[f], used

    def morph(self, used, mix):
        """The same expression for a piece from piece(): movement per kept point."""
        out = np.zeros_like(self.v)
        for n, w in mix.items():
            i, m = delta(n)
            out[i] += m * w
        return out[used]

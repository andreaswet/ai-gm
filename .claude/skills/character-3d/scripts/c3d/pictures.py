"""The character's pictures, and how to get clean paint out of them.

A painted picture holds two things at once: what colour a material is, and how light falls on it.
The game does its own lighting, so the two are taken apart here:

* the colour of each material goes into the colour texture, flat and with sharp edges;
* the painted shadows become a tilt of the surface, so the same shapes fall into shadow in the
  game when the light comes from the side the painter chose, and light up when it moves.
"""

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd
from skimage.color import rgb2lab

UP = 2  # work at twice the picture size so that edges stay sharp


def rgb(c):
    return tuple(int(c[i : i + 2], 16) for i in (1, 3, 5)) if isinstance(c, str) else tuple(c)


def lab(c):
    return rgb2lab(np.asarray(c, np.float32)[None] / 255.0)[0]


class Palette:
    """name -> [true colour, how the painter shades it, ...]. Only the first ends up on the model."""

    def __init__(self, paints):
        self.names = list(paints)
        self.true = np.array([rgb(v[0]) for v in paints.values()], np.float32)
        self.shades = np.array([rgb(c) for v in paints.values() for c in v], np.float32)
        self.owner = np.array([i for i, v in enumerate(paints.values()) for _ in v])
        self.lab = lab(self.shades)
        self.weight = np.array([0.55, 1.0, 1.0])  # hue counts for more than lightness
        self.table = {}

    def ids(self, names):
        return [self.names.index(n) for n in names]

    def classify(self, image, only=None):
        """Nearest paint for every pixel (index into names), looked up in a table of 64 steps per channel."""
        only = tuple(self.names if only is None else only)
        if only not in self.table:
            c = (np.stack(np.meshgrid(*[np.arange(64)] * 3, indexing="ij"), -1).reshape(-1, 3) * 4 + 2).astype(np.float32)
            use = np.flatnonzero(np.isin(self.owner, self.ids(only)))
            d = (((lab(c)[:, None] - self.lab[use]) * self.weight) ** 2).sum(2)
            self.table[only] = self.owner[use[d.argmin(1)]].astype(np.int16)
        q = np.clip(image, 0, 255).astype(np.int32) >> 2
        return self.table[only][(q[..., 0] << 12) | (q[..., 1] << 6) | q[..., 2]]


def tidy(labels, sigma=1.6):
    """Majority vote among neighbours: takes out specks and evens the outlines."""
    ids = np.unique(labels)
    if len(ids) == 1:
        return labels
    score = np.stack([nd.gaussian_filter((labels == i).astype(np.float32), sigma) for i in ids])
    return ids[score.argmax(0)]


class View:
    def __init__(self, path, palette):
        im = Image.open(path).convert("RGBA")
        self.width, self.height = im.size
        big = im.resize((im.width * UP, im.height * UP), Image.LANCZOS)
        a = np.asarray(big)
        self.solid = nd.binary_opening(a[..., 3] > 140, iterations=1)
        # colours right at the cut-out edge are mixed with whatever was behind it
        core = nd.binary_erosion(self.solid, iterations=3)
        near = nd.distance_transform_edt(~core, return_distances=False, return_indices=True)
        self.rgb = a[..., :3][near[0], near[1]]


class Pictures:
    """All views at one scale: `scale` picture points are one unit, `centre` is x=0, `ground` is z=0."""

    def __init__(self, folder, paints, centre=512, ground=1490, scale=1000.0, views=("front", "back")):
        self.palette = Palette(paints)
        self.centre, self.ground, self.scale = centre, ground, scale
        self.view = {}
        for n in views:
            self.view[n] = View(f"{folder}/{n}.png", self.palette)
        self.layers = {}

    # picture points <-> space
    def x(self, px):
        return (np.asarray(px, float) - self.centre) / self.scale

    def z(self, py):
        return (self.ground - np.asarray(py, float)) / self.scale

    def px(self, x, view="front"):
        return self.centre + np.asarray(x, float) * self.scale * (1 if view == "front" else -1)

    def py(self, z):
        return self.ground - np.asarray(z, float) * self.scale

    def region(self, polygons, view="front"):
        v = self.view[view]
        im = Image.new("L", (v.width * UP, v.height * UP))
        d = ImageDraw.Draw(im)
        for p in polygons:
            d.polygon([(x * UP, y * UP) for x, y in p], fill=1)
        return np.asarray(im) > 0

    def layer(self, name, paints, front=None, back=None, against=(), holes=(), keep=(), force=(), marks=None, shade=1.0):
        """Everything one part needs from the pictures.

        front, back: polygons that hold the part. paints: which materials it is made of.
        against: other materials inside the polygons that do not belong to it.
        holes: polygons that belong to something lying on top. keep: polygons whose painted
        detail is copied as it is (eyes, embroidery). force: (polygon, paint) or (polygon, paint,
        view) settles a spot the picture gets wrong for this model; the front unless it says so. marks: {paint: colour} draws the painter's
        darker shapes in that paint as a second flat colour, for strokes that belong to the
        drawing itself, such as the feather strokes on a head. Outside its own pixels the layer goes on
        with the nearest colour, so no neighbour's colour can bleed in.
        """
        pal = self.palette
        out = {}
        for view, polys in (("front", front), ("back", back)):
            if polys is None:
                continue
            v = self.view[view]
            own = self.region(polys, view) & v.solid
            if against:
                ys, xs = np.nonzero(own)
                b = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
                near = pal.classify(nd.uniform_filter(v.rgb[b], (3, 3, 1)), list(paints) + list(against))
                own[b] &= nd.binary_opening(np.isin(near, pal.ids(paints)), iterations=2)
            if holes:
                own &= ~self.region(holes, view)
            if own.sum() < 60:
                raise ValueError(f"layer {name}: almost no {paints} in the {view} picture")
            y, x = np.nonzero(own)
            pad = 60 * UP
            box = (slice(max(y.min() - pad, 0), y.max() + pad), slice(max(x.min() - pad, 0), x.max() + pad))
            own_, src = own[box], v.rgb[box]
            lab_ = pal.classify(nd.gaussian_filter(src, (1.2, 1.2, 0)), paints)
            near = nd.distance_transform_edt(~own_, return_distances=False, return_indices=True)
            lab_ = tidy(lab_[near[0], near[1]])
            settled = [k[:2] for k in force if (k[2] if len(k) > 2 else "front") == view]
            for poly, paint in settled:
                lab_ = np.where(self.region([poly], view)[box], pal.names.index(paint), lab_)
            flat = pal.true[lab_]
            lum = src.astype(np.float32)[near[0], near[1]] @ np.array([0.3, 0.59, 0.11], np.float32)
            base = flat @ np.array([0.3, 0.59, 0.11], np.float32)
            dark = np.clip(1 - lum / np.maximum(base, 1), 0, 0.7)
            for poly, _ in settled:
                dark = np.where(self.region([poly], view)[box], 0, dark)
            dark = nd.median_filter(dark, 5) * np.exp(-nd.distance_transform_edt(~own_) / (6 * UP))
            for paint, tone in (marks or {}).items():
                m = tidy(((lab_ == pal.names.index(paint)) & (dark > 0.13)).astype(int), 2.0) > 0
                flat = np.where(m[..., None], np.array(rgb(tone), np.float32), flat)
                dark = np.where(lab_ == pal.names.index(paint), 0, dark)
            image = nd.gaussian_filter(flat, (0.8, 0.8, 0))
            if keep:
                k = self.region(keep, view)[box]
                k = nd.gaussian_filter(k.astype(np.float32), 2.0)[..., None]
                image = image * (1 - k) + src * k
                dark = dark * (1 - k[..., 0])
            out[view] = dict(image=image.astype(np.float32), dark=(nd.gaussian_filter(dark, 1.0) * shade).astype(np.float32), paint=lab_, own=own_, off=(box[0].start, box[1].start))
        self.layers[name] = out
        return out

    def cutout(self, polygons, paints, against=(), view="front", low=(), holes=()):
        """The outline of something in a picture, ready to be blown up into a solid shape.

        Returns two functions of x and z: how far inside the outline a point lies (negative
        outside), and 0..1 for how much of its surroundings has one of the paints in low, so that
        the painter's dark gaps between locks of hair can be pressed in. Gaps inside the outline are
        closed; holes: polygons that must stay open.
        """
        v = self.view[view]
        near = self.palette.classify(nd.uniform_filter(v.rgb, (3, 3, 1)), list(paints) + list(against))
        m = self.region(polygons, view) & v.solid & np.isin(near, self.palette.ids(paints))
        m = nd.binary_opening(nd.binary_fill_holes(nd.binary_closing(m, iterations=3)), iterations=2)
        part, n = nd.label(m)
        size = nd.sum(m, part, range(1, n + 1))
        m = np.isin(part, 1 + np.flatnonzero(size > 0.03 * size.max()))
        if holes:
            m &= ~self.region(holes, view)
        far = nd.distance_transform_edt(m) - nd.distance_transform_edt(~m)
        far = nd.gaussian_filter(far.astype(np.float32), 1.5) / (UP * self.scale)
        press = nd.gaussian_filter((m & np.isin(near, self.palette.ids(low))).astype(np.float32), 5.0)
        read = lambda a, x, z: nd.map_coordinates(a, [self.py(z) * UP, self.px(x, view) * UP], order=1, mode="nearest")
        return (lambda x, z: read(far, x, z)), (lambda x, z: read(press, x, z))

    def _at(self, layer, view, key, px, py, order=1):
        d = self.layers[layer].get(view)
        if d is None:  # the other side stands in for a missing one
            view = "back" if view == "front" else "front"
            d = self.layers[layer][view]
        a = d[key]
        c = [np.clip(np.asarray(py) * UP - d["off"][0], 0, a.shape[0] - 1), np.clip(np.asarray(px) * UP - d["off"][1], 0, a.shape[1] - 1)]
        if a.ndim == 3:
            return np.stack([nd.map_coordinates(a[..., i], c, order=order) for i in range(3)], 1)
        return nd.map_coordinates(a, c, order=order)

    def colour(self, layer, view, px, py):
        return self._at(layer, view, "image", px, py)

    def dark(self, layer, view, px, py):
        return self._at(layer, view, "dark", px, py)

    def paint_at(self, layer, view, px, py):
        return self._at(layer, view, "paint", px, py, order=0).astype(int)

"""Get a picture ready, and read places off it.

python prepare.py drawing.webp pictures/dwarf/front.png [--high 1400]
    Cuts out a plain background if the picture has none removed, and enlarges small pictures.

python prepare.py --grid pictures/dwarf/front.png look.jpg [--box 500,60,1000,360] [--every 20]
    An enlarged piece with numbered lines, for reading picture points for a recipe.

python prepare.py --colours pictures/dwarf/front.png [--box 500,60,1000,360] [--count 12]
    The main colours of the picture or a piece of it, most common first, for the recipe's PAINTS.
"""

import argparse

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as nd


def cut_out(im):
    """Alpha for a figure on a plain background: whatever joins the border and has the border's colour."""
    a = np.asarray(im.convert("RGBA")).copy()
    if a[..., 3].min() < 40:
        return im.convert("RGBA")
    c = a[..., :3].astype(int)
    rim = np.concatenate([c[0], c[:, 0], c[:, -1]])
    ground = np.median(rim, 0)
    plain = np.abs(c - ground).sum(2) < 36
    part, _ = nd.label(plain)
    ids = np.unique(np.concatenate([part[0], part[:, 0], part[:, -1]]))
    back = np.isin(part, ids[ids > 0])
    if not 0.05 < back.mean() < 0.95:
        raise SystemExit("The background is not plain. Remove it first, or ask for the picture on plain grey.")
    a[..., 3] = np.clip(nd.gaussian_filter((~nd.binary_dilation(back, iterations=1)).astype(float), 0.8) * 255, 0, 255)
    return Image.fromarray(a)


def grid(path, out, box=None, every=20, wide=1500):
    im = Image.open(path).convert("RGBA")
    page = Image.new("RGBA", im.size, (150, 156, 164, 255))
    page.alpha_composite(im)
    x0, y0, x1, y1 = box or (0, 0, *im.size)
    k = wide / (x1 - x0)
    page = page.convert("RGB").crop((x0, y0, x1, y1)).resize((wide, round((y1 - y0) * k)), Image.LANCZOS)
    d = ImageDraw.Draw(page, "RGBA")
    font = ImageFont.load_default(size=15)
    for n in range(-(-x0 // every) * every, x1, every):
        bold = n % (every * 5) == 0
        d.line([((n - x0) * k, 0), ((n - x0) * k, page.height)], fill=(255, 255, 255, 170 if bold else 60))
        d.text(((n - x0) * k + 2, 1), str(n), fill="white", font=font, stroke_width=2, stroke_fill="black")
    for n in range(-(-y0 // every) * every, y1, every):
        bold = n % (every * 5) == 0
        d.line([(0, (n - y0) * k), (page.width, (n - y0) * k)], fill=(255, 255, 255, 170 if bold else 60))
        d.text((1, (n - y0) * k + 1), str(n), fill="white", font=font, stroke_width=2, stroke_fill="black")
    page.save(out, quality=92)


def colours(path, box=None, count=12):
    from scipy.cluster.vq import kmeans2
    from skimage.color import rgb2lab

    im = Image.open(path).convert("RGBA")
    a = np.asarray(im.crop(box) if box else im)
    p = a[..., :3][a[..., 3] > 250].astype(float)
    p = p[np.random.default_rng(0).choice(len(p), min(40000, len(p)), False)]
    _, which = kmeans2(rgb2lab(p[None] / 255)[0], count, seed=1, minit="++")
    found = [((which == i).mean(), np.median(p[which == i], 0).astype(int)) for i in range(count) if (which == i).any()]
    for share, c in sorted(found, key=lambda q: -q[0]):
        print(f"{share * 100:5.1f} %  #{c[0]:02x}{c[1]:02x}{c[2]:02x}")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("picture")
    a.add_argument("out", nargs="?")
    a.add_argument("--high", type=int, default=1400)
    a.add_argument("--grid", action="store_true")
    a.add_argument("--colours", action="store_true")
    a.add_argument("--count", type=int, default=12)
    a.add_argument("--box")
    a.add_argument("--every", type=int, default=20)
    a = a.parse_args()
    box = [int(x) for x in a.box.split(",")] if a.box else None
    if a.colours:
        colours(a.picture, box, a.count)
    elif a.grid:
        grid(a.picture, a.out, box, a.every)
    else:
        im = cut_out(Image.open(a.picture))
        if im.height < a.high:
            im = im.resize((round(im.width * a.high / im.height), a.high), Image.LANCZOS)
        im.save(a.out)
        print(im.size)

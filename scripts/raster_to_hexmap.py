"""Turn raster map data into a world map file for a setting pack (D-217, #858).

Reads a folder of whole-frame grids in a Lambert conformal conic projection (``grid.json``
with the projection, origin and pixel size, and ``grid_<layer>.npy`` arrays: land, dem,
shallow, reef, cover1716), the hex layout (``hex_layout.json``), named outlines (GeoJSON,
longitude and latitude) and a CSV of pack place IDs with ``id,lat,lon``. Writes the TOML
map file that ``aigm.core.worldmap`` loads, and beside it the fine chart ships sail on
(``.terrain``, D-238). No map data lives in the repo: point it at the private files under
``AIGM_DATA_DIR``.

Needs numpy, which the game itself does not: ``pip install numpy``.

    python scripts/raster_to_hexmap.py GRID_DIR OUTLINES.geojson PLACES.csv OUT.toml \\
        --name "The Caribbean"
"""

import argparse
import csv
import json
import math
import re
import zlib
from collections.abc import Iterable
from pathlib import Path

import numpy as np

MILES_M = 1609.344
SQRT3 = math.sqrt(3)

# A hex holding a listed place keeps its land however little there is, so a port on a
# small island stays a port. Map characters: water first, then land by ESA WorldCover
# class, then height.
LANDS = {
    "~": ("sea", True, 1),
    ",": ("shallows", True, 1),
    "%": ("reef", True, 4),
    "f": ("forest", False, 2),
    "s": ("scrub", False, 1),
    "g": ("grassland", False, 1),
    "c": ("farmland", False, 1),
    "t": ("town", False, 1),
    "b": ("sand", False, 1),
    "w": ("marsh", False, 2),
    "m": ("mangrove", False, 3),
    "h": ("hills", False, 2),
    "M": ("mountains", False, 3),
}
COVER = {10: "f", 20: "s", 30: "g", 40: "c", 50: "t", 60: "b", 90: "w", 95: "m"}
LAND_SHARE = 0.5
"""A hex is land when at least this share of it is land."""
SHALLOW_SHARE = 0.5
REEF_SHARE = 0.04
"""Reefs are thin lines, so a little reef in a hex makes it a reef hex."""
HILLS_M, MOUNTAINS_M = 300, 1000
BANK_SHARE = 0.3


class Lcc:
    """Lambert conformal conic on WGS84 (Snyder, Map Projections, 15-1 to 15-10)."""

    A, E = 6378137.0, math.sqrt(0.00669437999014)

    def __init__(self, crs: str) -> None:
        p = {
            k: float(v)
            for k, v in re.findall(r"\+(lat_1|lat_2|lat_0|lon_0|x_0|y_0)=([-\d.eE+]+)", crs)
        }
        self.x0, self.y0 = p.get("x_0", 0.0), p.get("y_0", 0.0)
        self.lon0 = math.radians(p["lon_0"])
        p1, p2, p0 = (math.radians(p[k]) for k in ("lat_1", "lat_2", "lat_0"))
        m1, m2 = self._m(p1), self._m(p2)
        t1, t2, t0 = self._t(p1), self._t(p2), self._t(p0)
        if math.isclose(p1, p2):  # one standard parallel (tangent cone)
            self.n = math.sin(p1)
        else:
            self.n = (math.log(m1) - math.log(m2)) / (math.log(t1) - math.log(t2))
        self.f = m1 / (self.n * t1**self.n)
        self.rho0 = self.A * self.f * t0**self.n

    def _m(self, phi: float) -> float:
        return math.cos(phi) / math.sqrt(1 - (self.E * math.sin(phi)) ** 2)

    def _t(self, phi: float) -> float:
        es = self.E * math.sin(phi)
        return math.tan(math.pi / 4 - phi / 2) / ((1 - es) / (1 + es)) ** (self.E / 2)

    def forward(self, lon: float, lat: float) -> tuple[float, float]:
        rho = self.A * self.f * self._t(math.radians(lat)) ** self.n
        theta = self.n * (math.radians(lon) - self.lon0)
        return self.x0 + rho * math.sin(theta), self.y0 + self.rho0 - rho * math.cos(theta)


class Hexes:
    """Flat-topped hexes in odd-q offset, hex (0, 0) centred on the grid's north-west corner."""

    def __init__(self, origin: tuple[float, float], radius: float) -> None:
        self.ox, self.oy = origin
        self.r = radius

    def of(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The (column, row) of each projected point."""
        px, py = (x - self.ox) / self.r, (self.oy - y) / self.r  # y grows southward
        q = 2 / 3 * px
        r = -1 / 3 * px + SQRT3 / 3 * py
        s = -q - r
        rq, rr, rs = np.round(q), np.round(r), np.round(s)
        dq, dr, ds = abs(rq - q), abs(rr - r), abs(rs - s)
        fix_q = (dq > dr) & (dq > ds)
        fix_r = ~fix_q & (dr > ds)
        rq = np.where(fix_q, -rr - rs, rq)
        rr = np.where(fix_r, -rq - rs, rr)
        col = rq.astype(int)
        return col, (rr + (col - (col & 1)) // 2).astype(int)

    def centre(self, col: int, row: int) -> tuple[float, float]:
        return self.ox + col * 1.5 * self.r, self.oy - (row + 0.5 * (col & 1)) * SQRT3 * self.r


def _inside(px: np.ndarray, py: np.ndarray, ring: list[tuple[float, float]]) -> np.ndarray:
    """Even-odd test of points against one polygon ring."""
    hit = np.zeros(px.shape, dtype=bool)
    n = len(ring)
    for i in range(n):
        (x1, y1), (x2, y2) = ring[i], ring[(i + 1) % n]
        crosses = (y1 > py) != (y2 > py)
        with np.errstate(divide="ignore", invalid="ignore"):
            at = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
        hit ^= crosses & (px < at)
    return hit


def _polygons(geometry: dict) -> list[list[list[list[float]]]]:
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"]]
    if geometry["type"] == "MultiPolygon":
        return geometry["coordinates"]
    return []


def chart(layer: dict[str, np.ndarray], cover: np.ndarray) -> np.ndarray:
    """The map character of every pixel (D-238). Water that doesn't join the largest sea,
    such as a lake, or lies outside the frame counts as marsh, so a ship can reach all the
    water on the chart."""
    land = layer["land"].astype(bool)
    sea = _largest(~land & layer["inframe"].astype(bool) if "inframe" in layer else ~land)
    cells = np.full(land.shape, ord("s"), dtype=np.uint8)
    for cls, char in COVER.items():
        cells[cover == cls] = ord(char)
    cells[~land] = ord("w")
    cells[sea] = ord("~")
    cells[sea & layer["shallow"].astype(bool)] = ord(",")
    cells[sea & layer["reef"].astype(bool)] = ord("%")
    return cells


def _largest(water: np.ndarray) -> np.ndarray:
    """The largest body of ``water``, joined side to side."""
    left, best = water.copy(), np.zeros_like(water)
    while left.any():
        body = np.zeros_like(water)
        body[tuple(np.argwhere(left)[0])] = True
        while True:
            grown = body.copy()
            for axis in (0, 1):
                for flip in (1, -1):
                    # Sweep the whole body across the grid, stopping at land.
                    lines = np.moveaxis(grown, axis, 0)[::flip]
                    open_ = np.moveaxis(left, axis, 0)[::flip]
                    for i in range(1, len(lines)):
                        lines[i] |= lines[i - 1] & open_[i]
            if (grown == body).all():
                break
            body = grown
        left &= ~body
        if body.sum() > best.sum():
            best = body
        if best.sum() >= left.sum():
            break
    return best


def convert(
    grid_dir: Path, outlines: Path, places: Path, name: str, terrain: Path | None = None
) -> str:
    grid = json.loads((grid_dir / "grid.json").read_text())
    layout = json.loads((grid_dir / "hex_layout.json").read_text())
    proj, px_m = Lcc(grid["crs"]), float(grid["px_m"])
    hexes = Hexes(tuple(grid["origin"]), float(layout["corner_radius_m"]))
    layer = {k: np.load(grid_dir / f"grid_{k}.npy") for k in ("land", "dem", "shallow", "reef")}
    if (grid_dir / "grid_inframe.npy").is_file():
        layer["inframe"] = np.load(grid_dir / "grid_inframe.npy")
    cover = np.load(grid_dir / "grid_cover1716.npy")
    h, w = layer["land"].shape
    cols = (np.arange(w) + 0.5) * px_m + hexes.ox
    rows = hexes.oy - (np.arange(h) + 0.5) * px_m
    xs, ys = np.meshgrid(cols, rows)
    hc, hr = hexes.of(xs, ys)
    width, height = int(hc.max()) + 1, int(hr.max()) + 1
    key = (hc * height + hr).ravel()
    size = width * height

    def share(mask: np.ndarray) -> np.ndarray:
        return np.bincount(key, mask.ravel().astype(float), size) / np.maximum(
            np.bincount(key, minlength=size), 1
        )

    land, shallow, reef = share(layer["land"]), share(layer["shallow"]), share(layer["reef"])
    on_land = layer["land"].ravel()
    height_m = np.bincount(key[on_land], layer["dem"].ravel()[on_land], size) / np.maximum(
        np.bincount(key[on_land], minlength=size), 1
    )
    votes = {
        char: np.bincount(key, (cover == cls).ravel() & on_land, size)
        for cls, char in COVER.items()
    }
    chars = np.array(list(votes))
    best = chars[np.argmax(np.stack(list(votes.values())), axis=0)]

    spots = {}
    with places.open(newline="", encoding="utf-8") as source:
        for row in csv.DictReader(source):
            x, y = proj.forward(float(row["lon"]), float(row["lat"]))
            (spot,) = _hex_of(hexes, x, y)
            if 0 <= spot[0] < width and 0 <= spot[1] < height:
                spots[row["id"].strip()] = spot
    held = {c * height + r for c, r in spots.values()}

    def char_at(i: int) -> str:
        if land[i] >= LAND_SHARE or (i in held and land[i] > 0):  # a port keeps its land
            if height_m[i] >= MOUNTAINS_M:
                return "M"
            if height_m[i] >= HILLS_M:
                return "h"
            return str(best[i]) if any(v[i] for v in votes.values()) else "s"
        if reef[i] >= REEF_SHARE:
            return "%"
        return "," if shallow[i] >= SHALLOW_SHARE else "~"

    map_rows = ["".join(char_at(c * height + r) for c in range(width)) for r in range(height)]

    features = []
    pixels = np.bincount(key, minlength=size)
    for item in json.loads(outlines.read_text())["features"]:
        props, geometry = item["properties"], item["geometry"]
        fname, kind = props.get("name"), props.get("kind")
        if not fname or not kind:
            continue
        found: set[tuple[int, int]] = set()
        bank = np.zeros(size, dtype=np.int64)
        if geometry["type"] == "Point":
            x, y = proj.forward(*geometry["coordinates"])
            reach = float(props.get("radius_km", 25)) * 1000
            for c in range(width):
                for r in range(height):
                    cx, cy = hexes.centre(c, r)
                    if math.hypot(cx - x, cy - y) <= reach:
                        found.add((c, r))
        if geometry["type"] in ("LineString", "MultiLineString"):
            lines = geometry["coordinates"]
            for line in [lines] if geometry["type"] == "LineString" else lines:
                points = [proj.forward(lon, lat) for lon, lat in line]
                for (x1, y1), (x2, y2) in zip(points, points[1:], strict=False):
                    steps = max(1, int(math.hypot(x2 - x1, y2 - y1) / px_m))
                    for k in range(steps + 1):
                        x, y = x1 + (x2 - x1) * k / steps, y1 + (y2 - y1) * k / steps
                        found |= set(_hex_of(hexes, x, y))
        for polygon in _polygons(geometry):
            ring = [proj.forward(lon, lat) for lon, lat in polygon[0]]
            rx, ry = zip(*ring, strict=True)
            c0, c1 = int((min(rx) - hexes.ox) / px_m), int((max(rx) - hexes.ox) / px_m) + 1
            r0, r1 = int((hexes.oy - max(ry)) / px_m), int((hexes.oy - min(ry)) / px_m) + 1
            c0, r0, c1, r1 = max(c0, 0), max(r0, 0), min(c1, w), min(r1, h)
            if c0 >= c1 or r0 >= r1:
                continue
            inside = _inside(xs[r0:r1, c0:c1], ys[r0:r1, c0:c1], ring)
            for hole in polygon[1:]:  # interior rings are not part of the shape
                hole_ring = [proj.forward(lon, lat) for lon, lat in hole]
                inside &= ~_inside(xs[r0:r1, c0:c1], ys[r0:r1, c0:c1], hole_ring)
            sub = hc[r0:r1, c0:c1], hr[r0:r1, c0:c1]
            if kind == "bank":  # share of each hex, summed over all of the bank's parts
                bank += np.bincount((sub[0] * height + sub[1])[inside], minlength=size)
                continue
            pick = inside
            if any(word in kind for word in ("island", "cay")):  # land: its land pixels
                pick = inside & layer["land"][r0:r1, c0:c1]
                if not pick.any():  # no land pixel: the hexes it covers
                    pick = inside
            if pick.any():
                found |= {(int(c), int(r)) for c, r in zip(sub[0][pick], sub[1][pick], strict=True)}
            else:  # smaller than a pixel: its middle's hex, for each part of a group
                found |= set(_hex_of(hexes, sum(rx) / len(rx), sum(ry) / len(ry)))
        if bank.any():
            covered = np.nonzero(bank >= BANK_SHARE * np.maximum(pixels, 1))[0]
            found |= {(int(i) // height, int(i) % height) for i in covered}
        found = {(c, r) for c, r in found if 0 <= c < width and 0 <= r < height}
        if found:
            features.append((fname, kind, sorted(found)))

    fine = None
    if terrain is not None:
        cells = chart(layer, cover)
        terrain.write_bytes(zlib.compress(cells.tobytes(), 9))
        fine = (terrain.name, w, h, round(px_m), "".join(map(chr, np.unique(cells))))
    return _toml(name, layout, map_rows, features, spots, fine)


def _hex_of(hexes: Hexes, x: float, y: float) -> list[tuple[int, int]]:
    c, r = hexes.of(np.array([x]), np.array([y]))
    return [(int(c[0]), int(r[0]))]


def _toml(
    name: str,
    layout: dict,
    rows: list[str],
    features: Iterable[tuple[str, str, list[tuple[int, int]]]],
    spots: dict[str, tuple[int, int]],
    fine: tuple[str, int, int, int, str] | None = None,
) -> str:
    miles = round(float(layout["corner_radius_m"]) * SQRT3 / MILES_M, 3)  # across the flats
    out = [
        "# Made by scripts/raster_to_hexmap.py from private map data (D-217, #858).",
        f"name = {json.dumps(name)}",
        f"hex_size = {miles:g}",
        'unit = "miles"',
        "rows = [",
        *(f'  "{row}",' for row in rows),
        "]",
        "",
        "[lands]",
        *(
            f'"{c}" = {{ type = "{t}"'
            + (", water = true" if wet else "")
            + (f", cost = {cost}" if cost > 1 else "")
            + " }"
            for c, (t, wet, cost) in LANDS.items()
            if any(c in row for row in rows) or (fine and c in fine[4])
        ),
    ]
    if fine:
        file, width, height, cell, _ = fine
        out += [
            "",
            "[terrain]",
            f"file = {json.dumps(file)}",
            f"width = {width}",
            f"height = {height}",
            f"cell_metres = {cell}",
            f"unit_metres = {MILES_M}",
        ]
    for fname, kind, found in features:
        hexes = ", ".join(f"[{c}, {r}]" for c, r in found)
        out += [
            "",
            "[[features]]",
            f"name = {json.dumps(fname)}",
            f'kind = "{kind}"',
            f"hexes = [{hexes}]",
        ]
    out += ["", "[places]", *(f"{pid} = [{c}, {r}]" for pid, (c, r) in spots.items())]
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("grid_dir", type=Path)
    parser.add_argument("outlines", type=Path)
    parser.add_argument("places", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--name", default="World map")
    args = parser.parse_args()
    terrain = args.out.with_suffix(".terrain")
    made = convert(args.grid_dir, args.outlines, args.places, args.name, terrain)
    args.out.write_text(made)


if __name__ == "__main__":
    main()

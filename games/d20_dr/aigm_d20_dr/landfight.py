"""A land fight's place from above, as the AI reads it and the play page draws it (D-432).

Feet from the top left corner, down the page, as screens count; the rules count up from the
lower left (:mod:`aigm_d20_dr.ground`).
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from html import escape
from typing import TYPE_CHECKING

from aigm.core import GameState, entity_title
from aigm.pipeline.own import BoardArea, BoardData, BoardPiece, OwnBoard
from aigm.ruleset import Action
from aigm_d20_dr import panel
from aigm_d20_dr.chart import SeaChart
from aigm_d20_dr.crew import deckhands
from aigm_d20_dr.ground import UNIT, Ground, Point, Shape
from aigm_d20_dr.sheet import Changes

if TYPE_CHECKING:
    from aigm_d20_dr import D20DR

KINDS = {
    "wall": "blocks the way and shots",
    "low": "gives cover, can be climbed",
    "slow": "hard ground or water: walking costs double",
}
MARGIN, LEAST, SNAP = 8, 60, 10
"""Feet kept free round everyone, the narrowest view, and what its edges are rounded to."""
BAR = 10
"""Feet the scale bar is long."""
DISC, LETTERS = 32, 24
"""A piece's half width and the letters' height go this many times into the view's side."""
View = tuple[int, int, int]
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Scene:
    title: str
    ground: Ground
    names: dict[str, str]
    actor: str | None
    """Whose turn it is; ``None`` when any of several could act."""
    left: int
    """Feet the actor can still walk."""
    details: dict[str, str]
    """How each one is and how far off, as the fight panel says it."""
    allies: tuple[str, ...] = ()
    """The companions and crew."""
    crew: tuple[str, ...] = ()

    def states(self, eid: str) -> tuple[str, ...]:
        """For an ally, whose detail tells the order, also what they stand on or behind."""
        posture = self.ground.posture(eid, eid) if eid in self.allies else ""
        return tuple(filter(None, (self.details.get(eid), posture)))


class Charts(SeaChart):
    """The boards of this game's fights: a sea fight's hexes, or a land fight's place."""

    def __init__(self, rules: D20DR) -> None:
        self.rules = rules

    def board_text(self, state: GameState) -> str | None:
        if (sea := super().board_text(state)) is not None:
            return sea
        scene = scene_of(self.rules, state)
        return text(scene) if scene is not None else None

    def board(self, state: GameState) -> OwnBoard | None:
        if (sea := super().board(state)) is not None:
            return sea
        scene = scene_of(self.rules, state)
        return own_board(scene) if scene is not None else None


def scene_of(rules: D20DR, state: GameState) -> Scene | None:
    """The land fight in progress in a place with shapes, or ``None``."""
    plain = state.to_json()
    fight_now = panel.person_fight(plain)
    if fight_now is None or "place" not in fight_now:
        return None
    party = panel.party_here(plain, rules.heroes(plain)[0])
    changes = Changes(plain)
    ground = rules.ground(changes, fight_now, party)
    if ground is None:
        return None
    able = [
        p for p in party if p in ground.at and not rules.cannot_act(Action("freeform", p), plain)
    ]
    actor = able[0] if len(able) == 1 else None
    seen = panel.panel(rules, actor or party[0], plain)
    names = {e: entity_title(changes[e]) or e for e in ground.standing()}
    return Scene(
        entity_title(changes[fight_now["place"]]) or "The fight",
        ground,
        names,
        actor,
        rules.steps_left(changes, ground, actor) if actor else 0,
        {row.id: row.detail for row in seen.rows} if seen else {},
        tuple(e for e in fight_now.get("allies") or () if e in names),
        tuple(e for e in deckhands(changes) if e in names),
    )


def text(scene: Scene) -> str:
    """The place in words for the AI: who is where, and what stands there."""

    def told(eid: str) -> str:
        return ("an ally, " if eid in scene.allies else "") + ", ".join(scene.states(eid))

    who = "; ".join(f"{name} ({eid}): {told(eid)}" for eid, name in _named(scene))
    things = "; ".join(f"{name}: {KINDS[kind]}" for name, kind in _things(scene).items())
    return f"{scene.title}, distances in {UNIT}. {who}." + (f" There: {things}." if things else "")


def _named(scene: Scene) -> list[tuple[str, str]]:
    return list(scene.names.items())


def _things(scene: Scene) -> dict[str, str]:
    """What has a name there, and its kind."""
    out = {name: "slow" for name, _ in scene.ground.place.slow}
    for thing in scene.ground.place.things:
        out[thing.name] = "wall" if thing.wall else "low" if thing.low else "slow"
    return out


def own_board(scene: Scene) -> OwnBoard:
    data = _data(scene)
    return OwnBoard(scene.title, _svg(data), data.legend, data)


def _marks(scene: Scene) -> dict[str, str]:
    """One letter each, with a number for those who share it."""
    firsts = [name[:1].upper() for name in scene.names.values()]
    counts: dict[str, int] = {}
    out = {}
    for eid, name in scene.names.items():
        first = name[:1].upper()
        counts[first] = counts.get(first, 0) + 1
        out[eid] = f"{first}{counts[first]}" if firsts.count(first) > 1 else first
    return out


def _data(scene: Scene) -> BoardData:
    ground, place = scene.ground, scene.ground.place
    wide, deep = place.size
    marks = _marks(scene)
    pieces = tuple(
        BoardPiece(
            eid,
            name,
            marks[eid],
            eid in ground.party,
            (ground.at[eid][0], deep - ground.at[eid][1]),
            current=eid == scene.actor,
            states=scene.states(eid),
            helper=eid in scene.allies,
        )
        for eid, name in scene.names.items()
    )
    shapes = [(name, "slow", shape) for name, shape in place.slow]
    kinds = _things(scene)
    # Lower things first, so that nothing hides under what it stands in.
    shapes += [(t.name, kinds[t.name], t.shape) for t in sorted(place.things, key=_height)]
    areas = tuple(
        BoardArea(name.capitalize(), kind, tuple((x, deep - y) for x, y in shape))
        for name, kind, shape in shapes
    )
    walk = ground.spots(scene.actor, scene.left) if scene.actor and scene.left else {}
    reach = tuple(
        BoardArea("", "reach", tuple((x, deep - y) for x, y in loop)) for loop in outline(walk)
    )
    view = _view([p.at for p in pieces] + [(x, deep - y) for x, y in walk], wide, deep)
    seen = {a.kind for a in areas}
    kinds_of = {"crew" if e in scene.crew else "companions" for e in scene.allies}
    helpers = [("helper", " and ".join(sorted(kinds_of)))] if kinds_of else []
    legend = [("party", "party"), *helpers, ("foe", "foes")]
    legend += [(kind, words) for kind, words in KINDS.items() if kind in seen]
    if reach and scene.actor is not None:
        legend.append(("reach", f"{scene.names[scene.actor]} can walk here this turn"))
    return BoardData(
        scene.title,
        "free",
        wide,
        deep,
        (),
        pieces,
        areas=areas + reach,
        labels=_labels(areas, pieces, view, (0, 0, max(wide, deep))),
        view=view,
        scale=(BAR, f"{BAR} {UNIT}"),
        legend=tuple(legend),
    )


def _height(thing: object) -> float:
    return float(getattr(thing, "height", 0))


def _view(spots: list[Point], wide: int, deep: int) -> View:
    """The square part of the place where the action is: its left, top and side."""
    if not spots:
        return 0, 0, max(wide, deep)
    left, right = min(x for x, _ in spots) - MARGIN, max(x for x, _ in spots) + MARGIN
    top, low = min(y for _, y in spots) - MARGIN, max(y for _, y in spots) + MARGIN
    side = SNAP * math.ceil(max(LEAST, right - left, low - top) / SNAP)

    def start(a: int, b: int, whole: int) -> int:
        middle = SNAP * round((a + b - side) / 2 / SNAP)
        middle = min(middle, a) if middle > a else max(middle, b - side)
        return max(0, min(middle, whole - side))

    return start(left, right, wide), start(top, low, deep), side


def outline(spots: Collection[Point]) -> list[tuple[tuple[float, float], ...]]:
    """The edges round a set of whole feet, each a foot square round its middle, with the
    steps of a slanting edge drawn straight."""
    edges: dict[Point, list[Point]] = {}
    for x, y in spots:
        for (ax, ay), (bx, by), (nx, ny) in (
            ((0, 0), (1, 0), (0, -1)),
            ((1, 0), (1, 1), (1, 0)),
            ((1, 1), (0, 1), (0, 1)),
            ((0, 1), (0, 0), (-1, 0)),
        ):
            if (x + nx, y + ny) not in spots:
                edges.setdefault((x + ax, y + ay), []).append((x + bx, y + by))
    loops = []
    while edges:
        start = here = min(edges)  # a corner
        loop = [start]
        while True:
            nexts = edges[here]
            to = nexts.pop()
            if not nexts:
                del edges[here]
            if len(loop) > 1 and _straight(loop[-2], loop[-1], to):
                loop.pop()
            if to == start:
                break
            loop.append(to)
            here = to
        half = len(loop) // 2
        smooth = _smooth(loop[: half + 1])[:-1] + _smooth([*loop[half:], start])[:-1]
        loops.append(tuple((x - 0.5, y - 0.5) for x, y in smooth))
    return loops


def _smooth(line: list[Point]) -> list[Point]:
    """The line without the corners that lie within a step of a straight one."""
    (ax, ay), (bx, by) = line[0], line[-1]
    far = math.hypot(bx - ax, by - ay) or 1.0
    off = [abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / far for x, y in line]
    worst = max(range(len(line)), key=off.__getitem__)
    if off[worst] <= 0.75:
        return [line[0], line[-1]]
    return _smooth(line[: worst + 1])[:-1] + _smooth(line[worst:])


def _straight(a: Point, b: Point, c: Point) -> bool:
    return (a[0] == b[0] == c[0]) or (a[1] == b[1] == c[1])


def _path(area: BoardArea) -> str:
    return "M" + "L".join(f"{x:g} {y:g}" for x, y in area.shape) + "z"


def _svg(data: BoardData) -> str:
    """The view for the old play page; the new screens draw the same data themselves."""
    assert data.view is not None and data.scale is not None
    left, top, side = data.view
    size, letters = side / DISC, side / LETTERS
    told = [f"{p.name}: {', '.join(p.states)}" for p in data.pieces]
    words = dict(data.legend)
    told += dict.fromkeys(f"{a.name}: {words[a.kind]}" for a in data.areas if a.name)
    parts = [
        f'<svg class="board-svg free" viewBox="{left} {top} {side} {side}" role="img" '
        f'style="font-size:{letters:.2f}px" aria-labelledby="land-title land-desc">',
        f'<title id="land-title">{escape(data.title)}</title>',
        f'<desc id="land-desc">{escape(". ".join(told))}.</desc>',
        '<defs><pattern id="land-hatch" width="3" height="3" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)"><path class="b-hatch" d="M0 0v3"/></pattern></defs>',
        f'<rect class="b-open" width="{data.width}" height="{data.height}"/>',
    ]
    for kind in ("slow", "low", "wall", "reach"):
        path = "".join(_path(a) for a in data.areas if a.kind == kind)
        if path:
            fill = ' fill="url(#land-hatch)"' if kind == "slow" else ""
            parts.append(f'<path class="b-{kind}"{fill} fill-rule="evenodd" d="{path}"/>')
    bar, bar_words = data.scale
    x, y = left + side / 30, top + side * 29 / 30
    parts.append(f'<path class="b-bar" d="M{x:.1f} {y:.1f}h{bar}"/>')
    parts.append(
        f'<text class="b-name" x="{x:.1f}" y="{y - size / 2:.1f}">{escape(bar_words)}</text>'
    )
    for name, at in data.labels:
        parts.append(
            f'<text class="b-name" x="{at[0]:.1f}" y="{at[1]:.1f}" '
            f'text-anchor="middle">{escape(name)}</text>'
        )
    spots = _apart([p.at for p in data.pieces], 2 * size)
    for p, at in sorted(zip(data.pieces, spots, strict=True), key=lambda row: row[0].current):
        cls = ("b-party" if p.party else "b-foe") + (" b-now" if p.current else "")
        (px, py), r = (round(at[0], 2), round(at[1], 2)), size
        body = (
            f'<path class="{cls}" d="M{px} {py - 1.4 * r:.2f}l{1.4 * r:.2f} {1.4 * r:.2f}'
            f'-{1.4 * r:.2f} {1.4 * r:.2f}-{1.4 * r:.2f}-{1.4 * r:.2f}z"/>'
            if p.helper
            else f'<circle class="{cls}" cx="{px}" cy="{py}" r="{r:.2f}"/>'
            if p.party
            else f'<rect class="{cls}" x="{px - r:.2f}" y="{py - r:.2f}" width="{2 * r:.2f}" '
            f'height="{2 * r:.2f}"/>'
        )
        parts.append(
            f'<g class="b-marker"><title>{escape(p.name)}</title>{body}'
            f'<text class="b-mark" x="{px}" y="{py + letters * 0.35:.2f}" '
            f'text-anchor="middle">{escape(p.mark)}</text></g>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _apart(spots: Sequence[tuple[float, float]], gap: float) -> list[tuple[float, float]]:
    """Where to draw pieces that would cover each other: pushed along the line between them."""
    out = list(spots)
    for _ in range(8):
        for i, (ax, ay) in enumerate(out):
            for j in range(i):
                bx, by = out[j]
                dx, dy = ax - bx or 0.01, ay - by
                over = gap - max(abs(dx), abs(dy))
                if over > 0:
                    push = over / 2 / max(abs(dx), abs(dy))
                    ax, ay = ax + dx * push, ay + dy * push
                    out[j] = bx - dx * push, by - dy * push
            out[i] = ax, ay
    return out


def _labels(
    areas: Sequence[BoardArea], pieces: Sequence[BoardPiece], view: View, whole: View
) -> tuple[tuple[str, tuple[float, float]], ...]:
    """Each named thing once, with where its name goes: the middle of its largest part in
    ``view``, or just above or below that part when somebody stands there."""
    out: dict[str, tuple[float, float]] = {}
    letters = view[2] / LETTERS
    for left, top, side in (view, whole):
        best: dict[str, tuple[float, Box]] = {}
        for area in areas:
            if area.name in out:
                continue
            box = _box(area.shape, (left, top, side))
            size = (box[2] - box[0]) * (box[3] - box[1])
            if size > best.get(area.name, (0.0,))[0]:
                best[area.name] = size, box
        for name, (_, (x1, y1, x2, y2)) in best.items():
            wide = letters * len(name) * 0.3
            middle = min(max((x1 + x2) / 2, left + wide), left + side - wide)
            spots = [(middle, (y1 + y2) / 2), (middle, y1 - letters), (middle, y2 + letters * 1.4)]
            reach = view[2] / DISC
            free = (
                (x, y)
                for x, y in spots
                if top + letters < y < top + side
                and not any(
                    abs(p.at[0] - x) < wide + reach and abs(p.at[1] - y) < reach + letters / 2
                    for p in pieces
                )
            )
            out[name] = next(free, spots[0])
    return tuple(out.items())


def _box(shape: Shape, view: View) -> Box:
    """The part in ``view`` of the box round a shape: left, top, right and bottom."""
    left, top, side = view
    xs = [min(max(x, left), left + side) for x, _ in shape]
    ys = [min(max(y, top), top + side) for _, y in shape]
    return min(xs), min(ys), max(xs), max(ys)

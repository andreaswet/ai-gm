"""The fight board as an SVG picture for the play page (D-120).

Each floor is its own picture, the highest on top of the page (#933). The grid comes from the
board's text; colours come from the page's theme through CSS
classes, so the light and dark themes both work. With artwork, the picture is drawn under
the squares and only walls' outlines, the reachable squares and the markers go on top.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from markupsafe import Markup, escape

from aigm.session import (
    FACINGS,
    FALLEN,
    Board,
    BoardView,
    HexView,
    Square,
    at_floor,
    column_name,
    floor_of,
    hex_distance,
    parse_square,
    square_name,
)

CELL = 44
EDGE = 24
"""Room for the column letters above and the row numbers to the left."""


@dataclass(frozen=True)
class FloorView:
    """One floor of a board on the play page."""

    svg: Markup
    title: str
    """What the floor's fold says: ``Floor 1 · height 4 · 3 here``."""
    label: str
    """Its name for a screen reader, when it scrolls."""
    busy: bool
    """Whether someone stands on it or can walk there: it starts open."""


@dataclass(frozen=True)
class _Frame:
    """The part of a floor that is drawn: an upper floor is cropped to what is there."""

    floor: int
    left: int
    top: int
    width: int
    height: int
    base: int
    """The height most squares of an upper floor have; the others show their number."""


@dataclass(frozen=True)
class Face:
    """The picture that stands for a character."""

    url: str
    own: bool
    """Uploaded for this campaign (D-066), not a look from the library (D-358)."""


def board_floors(
    view: BoardView, picture_url: str | None = None, portraits: Mapping[str, Face] | None = None
) -> list[FloorView]:
    """The board's floors, the highest first, as they lie above each other (#933)."""
    out = []
    for floor in range(view.board.top_floor, -1, -1):
        frame = _frame(view.board, floor)
        here = sum(floor_of(m.square) == floor for m in view.markers)
        parts = [f"Floor {floor}" if floor else "Lowest floor"]
        if frame.base:
            parts.append(f"height {frame.base}")
        parts.append(f"{here} here" if here else "no one here")
        out.append(
            FloorView(
                board_svg(view, picture_url if not floor else None, portraits, frame),
                " · ".join(parts),
                f"Fight board, {parts[0].lower()}, scrolls"
                if view.board.floors
                else "Fight board, scrolls",
                bool(here) or any(floor_of(sq) == floor for sq in view.reach),
            )
        )
    return out


def _frame(board: Board, floor: int) -> _Frame:
    if not floor:
        return _Frame(0, 0, 0, board.width, board.height, 0)
    squares = [
        (x, y)
        for y in range(board.height)
        for x in range(board.width)
        if board.char(at_floor(x, y, floor)) is not None
    ] or [(0, 0)]
    xs, ys = [x for x, _ in squares], [y for _, y in squares]
    levels = Counter(board.level(at_floor(x, y, floor)) for x, y in squares)
    left, top = min(xs), min(ys)
    base = levels.most_common(1)[0][0]
    return _Frame(floor, left, top, max(xs) - left + 1, max(ys) - top + 1, base)


def board_svg(
    view: BoardView,
    picture_url: str | None = None,
    portraits: Mapping[str, Face] | None = None,
    frame: _Frame | None = None,
) -> Markup:
    """One floor of the board with its markers, the current actor ringed and reachable
    squares shaded.

    ``portraits`` maps a marker's id to its picture (D-153): that marker
    shows the picture, with its mark as a small badge so look-alikes stay apart."""
    portraits = portraits or {}
    board = view.board
    frame = frame or _frame(board, 0)
    width, height = frame.width * CELL + EDGE, frame.height * CELL + EDGE
    ids = f"-{frame.floor}" if frame.floor else ""  # each floor is its own picture
    style = f"--cols: {frame.width}"
    if frame.floor:  # squares as large as on the lowest floor
        style += f"; --wide: {board.width}; --share: {width / (board.width * CELL + EDGE):.4f}"
    rim = 3 if board.edges or board.floors else 0  # room for a line on the board's own edge
    markers = [(i, m) for i, m in enumerate(view.markers) if floor_of(m.square) == frame.floor]
    parts = [
        f'<svg class="board-svg" style="{style}" '
        f'viewBox="0 0 {width + rim} {height + rim}" '
        f'role="img" aria-labelledby="board-title{ids} board-desc{ids}">',
        f'<title id="board-title{ids}">{escape(board.name)}'
        f"{f', floor {frame.floor}' if frame.floor else ''}</title>",
        f'<desc id="board-desc{ids}">{escape(_description(view, frame))}</desc>',
        _patterns(ids),
        f'<g transform="translate({EDGE - frame.left * CELL} {EDGE - frame.top * CELL})">',
        _focus(view),
    ]
    if picture_url is not None:
        parts.append(
            f'<image href="{escape(picture_url)}" x="0" y="0" width="{board.width * CELL}" '
            f'height="{board.height * CELL}" preserveAspectRatio="none"/>'
        )
    parts.extend(_squares(board, view, picture_url is not None, frame.floor, ids))
    parts.extend(_lines(board, frame.floor))
    parts.extend(_things(board, frame.floor))
    parts.extend(
        _marker(m.mark, m.square, m.party, m.current, m.name, portraits.get(m.id), index)
        for index, m in markers
    )
    parts.extend(
        f'<text class="b-height" x="{sq[0] * CELL + 4}" y="{sq[1] * CELL + 15}">'
        f"{board.level(sq)}</text>"
        for sq in _numbered(board, frame)
    )
    parts.append("</g>")
    # The letters and numbers come last: on a scrolled board they stay in view, on a band.
    parts.append(f'<g class="b-cols"><rect class="b-band" width="{width}" height="{EDGE}"/>')
    parts.extend(
        f'<text class="b-label" x="{EDGE + x * CELL + CELL / 2}" y="{EDGE - 7}" '
        f'text-anchor="middle">{column_name(frame.left + x)}</text>'
        for x in range(frame.width)
    )
    parts.append(f'</g><g class="b-rows"><rect class="b-band" width="{EDGE}" height="{height}"/>')
    parts.extend(
        f'<text class="b-label" x="{EDGE - 6}" y="{EDGE + y * CELL + CELL / 2 + 4}" '
        f'text-anchor="end">{frame.top + y + 1}</text>'
        for y in range(frame.height)
    )
    parts.append(f'</g><rect class="b-band b-corner" width="{EDGE}" height="{EDGE}"/></svg>')
    return Markup("".join(parts))


def _focus(view: BoardView) -> str:
    """An unseen square where the action is, so every floor can scroll to the same spot."""
    who = next((m for m in view.markers if m.current), None)
    who = who or next((m for m in view.markers if m.party), None)
    if who is None:
        return ""
    x, y = who.square[0] * CELL, who.square[1] * CELL
    return f'<rect class="b-focus" x="{x}" y="{y}" width="{CELL}" height="{CELL}" fill="none"/>'


def _floor_squares(board: Board, floor: int) -> Iterator[Square]:
    for y in range(board.height):
        for x in range(board.width):
            square = at_floor(x, y, floor)
            if board.char(square) is not None:
                yield square


def _numbered(board: Board, frame: _Frame) -> list[Square]:
    """The open squares whose height isn't the usual one on this floor."""
    return [
        sq
        for sq in _floor_squares(board, frame.floor)
        if board.is_open(sq) and board.level(sq) != frame.base
    ]


# What each kind of thing looks like, drawn once here for both the board and its legend. The
# rules' kinds have a mark each; any other name gets the last one.
EDGE_MARKS = {
    "wall": '<path class="b-line b-thick" d="M0 0H44"/>',
    "half_wall": '<path class="b-line b-thick" stroke-dasharray="7 4" d="M0 0H44"/>',
    "rail": '<path class="b-line" d="M0 0H44"/><circle class="b-dot" cx="5" cy="0" r="4"/>'
    '<circle class="b-dot" cx="39" cy="0" r="4"/>',
    "door": '<path class="b-line b-thick" d="M0 0H9M35 0H44"/>'
    '<rect class="b-door-leaf b-ringed" x="9" y="-4" width="26" height="8" rx="2"/>',
    "open_door": '<path class="b-line b-thick" d="M0 0H9M35 0H44"/>'
    '<rect class="b-door-leaf b-ringed" x="5" y="-4" width="8" height="22" rx="2"/>',
    "window": '<path class="b-line b-thick" d="M0 0H9M35 0H44"/>'
    '<path class="b-line" d="M9 -2.5H35M9 2.5H35"/>',
    "": '<path class="b-line b-soft" d="M0 0H44"/>',
}
THING_MARKS = {
    "wall": '<rect class="b-shape b-thick" x="6" y="6" width="32" height="32" rx="2"/>'
    '<path class="b-shape b-thick" d="M7 7L37 37M37 7L7 37"/>',
    "half_wall": '<rect class="b-shape b-thick" x="6" y="6" width="32" height="32" rx="3"/>',
    "tree": '<circle class="b-shape" cx="22" cy="22" r="18"/>'
    '<circle class="b-dot" cx="22" cy="22" r="4"/>',
    "bush": '<circle class="b-shape" cx="22" cy="22" r="18" stroke-dasharray="4 4"/>',
    "": '<path class="b-shape" d="M22 4L40 22L22 40L4 22Z"/>',
}
BODY = (
    '<circle class="b-line b-soft" cx="13" cy="22" r="4"/>'
    '<path class="b-line b-soft" d="M17 22H27M21 16V28M27 22L36 17M27 22L36 27"/>'
)
STEPS = '<path class="b-step" d="M8 9H29M8 17H29M8 25H36M8 33H36"/>'
UP, DOWN = "M37 17V4M32.5 8.5L37 4L41.5 8.5", "M37 4V17M32.5 12.5L37 17L41.5 12.5"


def _look(marks: Mapping[str, str], board: Board, name: str) -> str:
    kind = board.kind(name) or ""
    return kind if kind in marks else ""


def _lines(board: Board, floor: int) -> list[str]:
    """What stands on the lines between squares, the ledges and a floor's own edge."""
    ledges, rims = [], []
    for square in _floor_squares(board, floor):
        x, y = square[0] * CELL, square[1] * CELL
        for dx, dy, line in (
            (0, -1, f"M{x} {y}h{CELL}"),
            (-1, 0, f"M{x} {y}v{CELL}"),
            (0, 1, f"M{x} {y + CELL}h{CELL}"),
            (1, 0, f"M{x + CELL} {y}v{CELL}"),
        ):
            other = at_floor(square[0] + dx, square[1] + dy, floor)
            if board.char(other) is None:
                rims.append(line)
            elif dx + dy < 0 and _is_ledge(board, square, other):
                ledges.append(line)
    out = [f'<path class="b-ledge" d="{"".join(ledges)}"/>'] if ledges else []
    if floor and rims:
        out.append(f'<path class="b-rim" d="{"".join(rims)}"/>')
    for (square, side), name in board.edges.items():
        if floor_of(square) == floor:
            turn = " rotate(90)" if side == "w" else ""
            out.append(
                f'<g transform="translate({square[0] * CELL} {square[1] * CELL}){turn}">'
                f"<title>{escape(_words(name))}</title>"
                f"{EDGE_MARKS[_look(EDGE_MARKS, board, name)]}</g>"
            )
    return out


def _is_ledge(board: Board, a: Square, b: Square) -> bool:
    """Whether the ground jumps two levels or more between two squares side by side."""
    return board.is_open(a) and board.is_open(b) and abs(board.level(a) - board.level(b)) > 1


def _things(board: Board, floor: int) -> list[str]:
    """The bodies and objects on this floor, and the ends of its ladders and stairs."""
    marks = [(sq, BODY) for sq, _ in _bodies(board)]
    marks += [
        (sq, THING_MARKS[_look(THING_MARKS, board, thing.name)])
        for sq, thing in board.objects.items()
    ]
    for link in board.links:
        for here, there in ((link.a, link.b), (link.b, link.a)):
            rise = board.level(there) - board.level(here)
            arrow = (UP if rise >= 0 else "") + (DOWN if rise <= 0 else "")
            marks.append((here, f'{STEPS}<path class="b-line" d="{arrow}"/>'))
    return [
        f'<g transform="translate({sq[0] * CELL} {sq[1] * CELL})" pointer-events="none">{mark}</g>'
        for sq, mark in marks
        if floor_of(sq) == floor
    ]


def _bodies(board: Board) -> list[tuple[Square, str]]:
    """Where the dead of earlier fights here lie, by name."""
    fallen = [(parse_square(c.at), c.name or c.who) for c in board.changes if c.what == FALLEN]
    return [(square, name) for square, name in fallen if square is not None]


def _words(name: str) -> str:
    return name.replace("_", " ")


def board_legend(board: Board) -> list[tuple[Markup, str]]:
    """The marks this board uses beyond its grounds, each with the names that share it."""

    def picture(mark: str, drop: int = 0) -> Markup:
        moved = f'<g transform="translate(0 {drop})">{mark}</g>'
        return Markup(  # noqa: S704 - only the fixed marks above
            f'<svg class="b-marks key-mark" viewBox="-2 -2 48 48" aria-hidden="true">{moved}</svg>'
        )

    floors = range(board.top_floor + 1)
    squares = [sq for n in floors for sq in _floor_squares(board, n)]
    out = []
    if any(_numbered(board, _frame(board, n)) for n in floors):
        out.append((Markup('<b class="key-number">3</b>'), "height in half squares"))
    if any(
        _is_ledge(board, sq, other)
        for sq in squares
        for other in (
            at_floor(sq[0] - 1, sq[1], floor_of(sq)),
            at_floor(sq[0], sq[1] - 1, floor_of(sq)),
        )
        if board.char(other) is not None
    ):
        out.append((picture('<path class="b-ledge" d="M0 0H44"/>', 22), "ledge"))
    if board.floors:
        out.append((picture('<path class="b-rim" d="M0 0H44"/>', 22), "edge of the floor"))
    things = [thing.name for thing in board.objects.values()]
    for marks, names, drop in ((EDGE_MARKS, board.edges.values(), 22), (THING_MARKS, things, 0)):
        for look, mark in marks.items():
            shared = sorted({_words(n) for n in names if _look(marks, board, n) == look})
            if shared:
                out.append((picture(mark, drop), ", ".join(shared)))
    if _bodies(board):
        out.append((picture(BODY), "body"))
    if board.links:
        names = ", ".join(sorted({_words(link.name) for link in board.links}))
        out.append((picture(f'{STEPS}<path class="b-line" d="{UP}"/>'), names))
    return out


def board_list(board: Board) -> list[tuple[str, str]]:
    """Every object, ladder, stair and body by name, with its squares."""
    found: dict[str, list[str]] = {}
    for sq, thing in sorted(board.objects.items(), key=lambda t: (floor_of(t[0]), t[0][1], t[0])):
        hp = f" ({thing.hp} HP)" if thing.hp is not None else ""
        found.setdefault(_words(thing.name), []).append(square_name(sq) + hp)
    for link in board.links:
        way = f"{square_name(link.a)} to {square_name(link.b)}"
        found.setdefault(_words(link.name), []).append(way)
    lying: dict[str, list[str]] = {}
    for sq, name in _bodies(board):
        lying.setdefault(f"Body of {name}", []).append(square_name(sq))
    rows = [*sorted(found.items()), *sorted(lying.items())]
    return [(name, ", ".join(places)) for name, places in rows]


def plain_svg(board: Board) -> Markup:
    """The bare grid, square for square, to restyle as artwork (D-120): no labels, no marks."""
    width, height = board.width * CELL, board.height * CELL
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width * 2}" height="{height * 2}">',
        "<style>.b-open{fill:#f6ecd6}.b-wall{fill:#3a2e25}.b-door{fill:#8a5a2b}"
        ".b-ascent{fill:#cbb994}.b-tag{fill:#e2d3b0}.b-grid{stroke:#b9a782;stroke-width:1;"
        "fill:none}</style>",
    ]
    parts.extend(_squares(board, None, False))
    parts.append("</svg>")
    return Markup("".join(parts))


def _squares(
    board: Board, view: BoardView | None, art: bool, floor: int = 0, ids: str = ""
) -> list[str]:
    out = []
    bodies = _bodies(board)
    ways: dict[Square, list[str]] = {}
    for link in board.links:
        ways.setdefault(link.a, []).append(f"{_words(link.name)} to {square_name(link.b)}")
        ways.setdefault(link.b, []).append(f"{_words(link.name)} to {square_name(link.a)}")
    for square in _floor_squares(board, floor):
        tag, ground = board.tag(square), board.kind(board.tag(square))
        kind = "wall" if board.char(square) == "#" else tag if tag in ("door", "ascent") else "open"
        cls = f"b-{kind}" + (" b-tag" if tag not in (None, "door", "ascent") else "")
        if art:  # the picture alone shows the walls
            cls = "b-art-wall" if kind == "wall" else "b-art"
        facts = [_words(tag)] if tag else []
        if kind != "wall" and (level := board.level(square)):
            facts.append(f"height {level}")
        if (thing := board.objects.get(square)) is not None:
            facts.append(_words(thing.name) + (f" ({thing.hp} HP)" if thing.hp else ""))
        facts += [f"body of {name}" for at, name in bodies if at == square]
        facts += ways.get(square, [])
        title = (
            f"<title>{square_name(square)}{': ' if facts else ''}{escape(', '.join(facts))}</title>"
        )
        px, py = square[0] * CELL, square[1] * CELL
        out.append(
            f'<rect class="{cls}" x="{px}" y="{py}" width="{CELL}" height="{CELL}">{title}</rect>'
        )
        if ground in ("rough", "water") and not art:
            pattern = "b-hatch" if ground == "rough" else "b-waves"
            out.append(
                f'<rect x="{px}" y="{py}" width="{CELL}" height="{CELL}" '
                f'fill="url(#{pattern}{ids})" pointer-events="none"/>'
            )
        if kind == "door" and not art:
            out.append(
                f'<rect class="b-door-leaf" x="{px + 8}" y="{py + CELL / 2 - 5}" '
                f'width="{CELL - 16}" height="10" rx="2"/>'
            )
        if kind == "ascent" and not art:
            out.extend(
                f'<line class="b-step" x1="{px + 8}" x2="{px + CELL - 8}" '
                f'y1="{py + i}" y2="{py + i}"/>'
                for i in range(9, CELL - 4, 8)
            )
        if view is not None and square in view.reach:
            out.append(f'<rect class="b-reach" x="{px}" y="{py}" width="{CELL}" height="{CELL}"/>')
        out.append(f'<rect class="b-grid" x="{px}" y="{py}" width="{CELL}" height="{CELL}"/>')
    return out


def _marker(
    mark: str,
    square: Square,
    party: bool,
    current: bool,
    name: str,
    portrait: Face | None = None,
    index: int = 0,
) -> str:
    cx, cy = square[0] * CELL + CELL / 2, square[1] * CELL + CELL / 2
    title = f"<title>{escape(name)} at {square_name(square)}</title>"
    ring = f'<circle class="b-current" cx="{cx}" cy="{cy}" r="{CELL / 2 - 2}"/>' if current else ""
    role = "b-party" if party else "b-foe"
    if party:
        outline = f'cx="{cx}" cy="{cy}" r="{CELL / 2 - 7}"'
        tag = "circle"
    else:
        side = CELL - 14
        outline = f'x="{cx - side / 2}" y="{cy - side / 2}" width="{side}" height="{side}" rx="4"'
        tag = "rect"
    if portrait is None:
        shape = f'<{tag} class="{role}" {outline}/>'
        text = (
            f'<text class="b-mark" x="{cx}" y="{cy + 5}" text-anchor="middle">{escape(mark)}</text>'
        )
        return f'<g class="b-marker">{title}{ring}{shape}{text}</g>'
    # The picture fills the role's shape, which is drawn again on top as its outline; the
    # mark sits on a badge in the role's colour across the shape's bottom edge.
    clip = f"b-clip-{index}"
    half = CELL / 2 - 7
    left, top, wide, high = cx - half, cy - half, half * 2, half * 2
    if not portrait.own:  # a whole figure: only its head fills the shape, as in theme.css
        wide = round(half * 2 / 0.48)
        high = round(wide * 1.5)
        left, top = round(left - 0.26 * wide), round(top - 0.01 * high)
    picture = (
        f'<clipPath id="{clip}"><{tag} {outline}/></clipPath>'
        f'<image href="{escape(portrait.url)}" x="{left}" y="{top}" width="{wide}" '
        f'height="{high}" preserveAspectRatio="xMidYMid slice" clip-path="url(#{clip})"/>'
        f'<{tag} class="{role} b-outline" {outline}/><{tag} class="b-edge" {outline}/>'
    )
    width = 14 + 10 * len(mark)
    badge = (
        f'<rect class="{role}" x="{cx - width / 2}" y="{cy + half - 10}" width="{width}" '
        f'height="19" rx="9.5"/>'
        f'<text class="b-mark b-badge" x="{cx}" y="{cy + half + 5}" text-anchor="middle">'
        f"{escape(mark)}</text>"
    )
    return f'<g class="b-marker">{title}{ring}{picture}{badge}</g>'


def _patterns(ids: str = "") -> str:
    return (
        f'<defs><pattern id="b-hatch{ids}" width="8" height="8" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)"><line class="b-hatch" x1="0" y1="0" x2="0" y2="8"/>'
        f'</pattern><pattern id="b-waves{ids}" width="22" height="11" '
        'patternUnits="userSpaceOnUse"><path class="b-wave" d="M0 6q5.5 -5 11 0t11 0"/>'
        "</pattern></defs>"
    )


def _description(view: BoardView, frame: _Frame) -> str:
    where = "; ".join(
        f"{m.name} at {square_name(m.square)}{' (acting now)' if m.current else ''}"
        for m in view.markers
        if floor_of(m.square) == frame.floor
    )
    size = f"{frame.width} by {frame.height} squares of {view.size} {view.unit}."
    return f"{size} {where}." if where or not frame.floor else size


def board_tags(board: Board) -> list[tuple[str, str]]:
    """The names of this board's grounds and how each is drawn, for the legend."""
    looks = {"rough": "rough", "water": "water"}
    return [
        (_words(tag), looks.get(board.kind(tag) or "", "tag"))
        for tag in sorted(set(board.tags.values()))
    ]


HEX = 22
"""A hex's centre-to-corner size on the play page."""


def _hex_centre(col: int, row: int) -> tuple[float, float]:
    tall = math.sqrt(3) * HEX
    return EDGE + HEX + 1.5 * HEX * col, EDGE + tall * (row + 0.5 * (col & 1)) + tall / 2


def _ground(view: HexView, at: tuple[int, int]) -> str:
    """What fills a hex, in the player's words, or "" for open water."""
    tag = view.board.tag(at)
    return tag.replace("_", " ") if tag else "" if view.board.is_open(at) else "rocks"


def hex_grounds(view: HexView) -> list[str]:
    """What the board has besides open water, for the legend: land first, rocks last."""
    found = {_ground(view, at) for at in view.board.hexes()} - {""}
    return sorted(found, key=lambda name: (name == "rocks", name != "land", name))


def _listed(name: str, view: HexView, near: tuple[int, int]) -> str:
    """Where ``name`` is, hex by hex, or only the hexes nearest to ``near`` when it's a lot."""
    spots = [at for at in view.board.hexes() if _ground(view, at) == name]
    if len(spots) <= 12:
        return f"{name.capitalize()} at {', '.join(map(square_name, spots))}"
    close = sorted(spots, key=lambda at: hex_distance(near, at))[:6]
    return (
        f"{name.capitalize()} on {len(spots)} hexes, nearest {', '.join(map(square_name, close))}"
    )


def hex_svg(view: HexView) -> Markup:
    """A hex-board fight (D-123): flat-topped hexes, each marker with a line to its bow."""
    board = view.board
    tall = math.sqrt(3) * HEX
    width = EDGE + HEX * (1.5 * board.width + 0.5) + 2
    height = EDGE + tall * (board.height + 0.5) + 2
    where = "; ".join(
        f"{m.name} at {square_name(m.hex)} facing {FACINGS[m.facing % 6]}" for m in view.markers
    )
    ours = next((m.hex for m in view.markers if m.party), (0, 0))
    marks = [f"{_listed(name, view, ours)}." for name in hex_grounds(view) if name != "land"]
    told = ["North is up.", f"{where}.", *marks, view.note]
    parts = [
        f'<svg class="board-svg" viewBox="0 0 {width:.0f} {height:.0f}" role="img" '
        'aria-labelledby="hex-title hex-desc">',
        '<title id="hex-title">Sea fight</title>',
        f'<desc id="hex-desc">{escape(" ".join(filter(None, told)))}</desc>',
        '<defs><pattern id="b-shore-sea" width="8" height="8" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)"><rect class="b-shore-ground" width="8" height="8"/>'
        '<line class="b-shore-line" x1="0" y1="0" x2="0" y2="8"/></pattern></defs>',
    ]
    for x in range(board.width):
        cx, _ = _hex_centre(x, 0)
        parts.append(
            f'<text class="b-label" x="{cx:.1f}" y="{EDGE - 7}" text-anchor="middle">'
            f"{chr(ord('A') + x)}</text>"
        )
    for y in range(board.height):
        _, cy = _hex_centre(0, y)
        parts.append(
            f'<text class="b-label" x="{EDGE - 6}" y="{cy + 4:.1f}" '
            f'text-anchor="end">{y + 1}</text>'
        )
    for y in range(board.height):
        for x in range(board.width):
            cx, cy = _hex_centre(x, y)
            corners = " ".join(
                f"{cx + HEX * math.cos(math.radians(a)):.1f},"
                f"{cy + HEX * math.sin(math.radians(a)):.1f}"
                for a in range(0, 360, 60)
            )
            ground = _ground(view, (x, y))
            cls = {"": "b-open", "rocks": "b-wall", "land": "b-land", "reef": "b-open"}
            fill = ' fill="url(#b-shore-sea)"' if ground == "land" else ""
            title = square_name((x, y)) + (f": {ground}" if ground else "")
            parts.append(
                f'<polygon class="{cls.get(ground, "b-tag")} b-hex"{fill} points="{corners}">'
                f"<title>{escape(title)}</title></polygon>"
            )
            if ground == "reef":
                parts.append(
                    f'<circle class="b-reef" cx="{cx:.1f}" cy="{cy:.1f}" r="10" '
                    'pointer-events="none"/>'
                )
    for m in view.markers:
        cx, cy = _hex_centre(*m.hex)
        angle = math.radians(m.facing * 60)
        bx, by = cx + (HEX - 3) * math.sin(angle), cy - (HEX - 3) * math.cos(angle)
        cls = "b-party" if m.party else "b-foe"
        parts.append(
            f'<g class="b-marker"><title>{escape(m.name)} at {square_name(m.hex)}, facing '
            f"{FACINGS[m.facing % 6]}</title>"
            f'<line class="b-bow" x1="{cx:.1f}" y1="{cy:.1f}" x2="{bx:.1f}" y2="{by:.1f}"/>'
            f'<circle class="{cls}" cx="{cx:.1f}" cy="{cy:.1f}" r="{HEX * 0.55:.1f}"/>'
            f'<text class="b-mark" x="{cx:.1f}" y="{cy + 5:.1f}" text-anchor="middle">'
            f"{escape(m.mark)}</text></g>"
        )
    parts.append("</svg>")
    return Markup("".join(parts))

"""The fight board as an SVG picture for the play page (D-120).

The grid comes from the board's text; colours come from the page's theme through CSS
classes, so the light and dark themes both work. With artwork, the picture is drawn under
the squares and only walls' outlines, the reachable squares and the markers go on top.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from markupsafe import Markup, escape

from aigm.session import FACINGS, Board, BoardView, HexView, column_name, square_name

CELL = 44
EDGE = 24
"""Room for the column letters above and the row numbers to the left."""


def board_svg(
    view: BoardView, picture_url: str | None = None, portraits: Mapping[str, str] | None = None
) -> Markup:
    """The board with its markers, the current actor ringed and reachable squares shaded.

    ``portraits`` maps a marker's id to its uploaded portrait's URL (D-153): that marker
    shows the picture, with its mark as a small badge so look-alikes stay apart."""
    portraits = portraits or {}
    board = view.board
    width, height = board.width * CELL, board.height * CELL
    parts = [
        f'<svg class="board-svg" style="--cols: {board.width}" '
        f'viewBox="0 0 {width + EDGE} {height + EDGE}" '
        f'role="img" aria-labelledby="board-title board-desc">',
        f'<title id="board-title">{escape(board.name)}</title>',
        f'<desc id="board-desc">{escape(_description(view))}</desc>',
        _patterns(),
    ]
    for x in range(board.width):
        parts.append(
            f'<text class="b-label" x="{EDGE + x * CELL + CELL / 2}" y="{EDGE - 7}" '
            f'text-anchor="middle">{column_name(x)}</text>'
        )
    for y in range(board.height):
        parts.append(
            f'<text class="b-label" x="{EDGE - 6}" y="{EDGE + y * CELL + CELL / 2 + 4}" '
            f'text-anchor="end">{y + 1}</text>'
        )
    parts.append(f'<g transform="translate({EDGE} {EDGE})">')
    if picture_url is not None:
        parts.append(
            f'<image href="{escape(picture_url)}" x="0" y="0" width="{width}" '
            f'height="{height}" preserveAspectRatio="none"/>'
        )
    parts.extend(_squares(board, view, art=picture_url is not None))
    parts.extend(
        _marker(m.mark, m.square, m.party, m.current, m.name, portraits.get(m.id), index)
        for index, m in enumerate(view.markers)
    )
    parts.append("</g></svg>")
    return Markup("".join(parts))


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
    parts.extend(_squares(board, None, art=False))
    parts.append("</svg>")
    return Markup("".join(parts))


def _squares(board: Board, view: BoardView | None, art: bool) -> list[str]:
    out = []
    for y, row in enumerate(board.rows):
        for x, char in enumerate(row):
            tag = board.tag((x, y))
            kind = "wall" if char == "#" else tag if tag in ("door", "ascent") else "open"
            cls = f"b-{kind}" + (" b-tag" if tag not in (None, "door", "ascent") else "")
            if art:  # the picture alone shows the walls
                cls = "b-art-wall" if kind == "wall" else "b-art"
            title = f"<title>{square_name((x, y))}{f': {escape(tag)}' if tag else ''}</title>"
            px, py = x * CELL, y * CELL
            out.append(
                f'<rect class="{cls}" x="{px}" y="{py}" width="{CELL}" height="{CELL}">'
                f"{title}</rect>"
            )
            if tag == "rough" and not art:
                out.append(
                    f'<rect x="{px}" y="{py}" width="{CELL}" height="{CELL}" fill="url(#b-hatch)"/>'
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
            if view is not None and (x, y) in view.reach:
                out.append(
                    f'<rect class="b-reach" x="{px}" y="{py}" width="{CELL}" height="{CELL}"/>'
                )
            out.append(f'<rect class="b-grid" x="{px}" y="{py}" width="{CELL}" height="{CELL}"/>')
    return out


def _marker(
    mark: str,
    square: tuple[int, int],
    party: bool,
    current: bool,
    name: str,
    portrait: str | None = None,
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
    picture = (
        f'<clipPath id="{clip}"><{tag} {outline}/></clipPath>'
        f'<image href="{escape(portrait)}" x="{cx - half}" y="{cy - half}" width="{half * 2}" '
        f'height="{half * 2}" preserveAspectRatio="xMidYMid slice" clip-path="url(#{clip})"/>'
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


def _patterns() -> str:
    return (
        '<defs><pattern id="b-hatch" width="8" height="8" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)"><line class="b-hatch" x1="0" y1="0" x2="0" y2="8"/>'
        "</pattern></defs>"
    )


def _description(view: BoardView) -> str:
    where = "; ".join(
        f"{m.name} at {square_name(m.square)}{' (acting now)' if m.current else ''}"
        for m in view.markers
    )
    return f"{view.board.width} by {view.board.height} squares of {view.size} {view.unit}. {where}."


def board_tags(board: Board) -> list[str]:
    """The terrain tags this board uses, for the legend."""
    return sorted(set(board.tags.values()))


HEX = 22
"""A hex's centre-to-corner size on the play page."""


def _hex_centre(col: int, row: int) -> tuple[float, float]:
    tall = math.sqrt(3) * HEX
    return EDGE + HEX + 1.5 * HEX * col, EDGE + tall * (row + 0.5 * (col & 1)) + tall / 2


def hex_svg(view: HexView) -> Markup:
    """A hex-board fight (D-123): flat-topped hexes, each marker with a line to its bow."""
    board = view.board
    tall = math.sqrt(3) * HEX
    width = EDGE + HEX * (1.5 * board.width + 0.5) + 2
    height = EDGE + tall * (board.height + 0.5) + 2
    where = "; ".join(
        f"{m.name} at {square_name(m.hex)} facing {FACINGS[m.facing % 6]}" for m in view.markers
    )
    parts = [
        f'<svg class="board-svg" viewBox="0 0 {width:.0f} {height:.0f}" role="img" '
        'aria-labelledby="hex-title hex-desc">',
        '<title id="hex-title">Sea fight</title>',
        f'<desc id="hex-desc">{escape(where)}. {escape(view.note)}</desc>',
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
            cls = "b-open" if board.is_open((x, y)) else "b-wall"
            parts.append(
                f'<polygon class="{cls} b-hex" points="{corners}">'
                f"<title>{square_name((x, y))}</title></polygon>"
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

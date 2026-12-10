"""The fight board as an SVG picture for the play page (D-120).

The grid comes from the board's text; colours come from the page's theme through CSS
classes, so the light and dark themes both work. With artwork, the picture is drawn under
the squares and only walls' outlines, the reachable squares and the markers go on top.
"""

from __future__ import annotations

from markupsafe import Markup, escape

from aigm.session import Board, BoardView, square_name

CELL = 44
EDGE = 24
"""Room for the column letters above and the row numbers to the left."""


def board_svg(view: BoardView, picture_url: str | None = None) -> Markup:
    """The board with its markers, the current actor ringed and reachable squares shaded."""
    board = view.board
    width, height = board.width * CELL, board.height * CELL
    parts = [
        f'<svg class="board-svg" viewBox="0 0 {width + EDGE} {height + EDGE}" '
        f'role="img" aria-labelledby="board-title board-desc">',
        f'<title id="board-title">{escape(board.name)}</title>',
        f'<desc id="board-desc">{escape(_description(view))}</desc>',
        _patterns(),
    ]
    for x in range(board.width):
        parts.append(
            f'<text class="b-label" x="{EDGE + x * CELL + CELL / 2}" y="{EDGE - 7}" '
            f'text-anchor="middle">{chr(ord("A") + x)}</text>'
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
    parts.extend(_marker(m.mark, m.square, m.party, m.current, m.name) for m in view.markers)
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
            if art and kind != "wall":
                cls = "b-art"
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


def _marker(mark: str, square: tuple[int, int], party: bool, current: bool, name: str) -> str:
    cx, cy = square[0] * CELL + CELL / 2, square[1] * CELL + CELL / 2
    title = f"<title>{escape(name)} at {square_name(square)}</title>"
    ring = f'<circle class="b-current" cx="{cx}" cy="{cy}" r="{CELL / 2 - 2}"/>' if current else ""
    if party:
        shape = f'<circle class="b-party" cx="{cx}" cy="{cy}" r="{CELL / 2 - 7}"/>'
    else:
        side = CELL - 14
        shape = (
            f'<rect class="b-foe" x="{cx - side / 2}" y="{cy - side / 2}" width="{side}" '
            f'height="{side}" rx="4"/>'
        )
    text = f'<text class="b-mark" x="{cx}" y="{cy + 5}" text-anchor="middle">{escape(mark)}</text>'
    return f'<g class="b-marker">{title}{ring}{shape}{text}</g>'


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
    return f"{view.board.width} by {view.board.height} squares of {view.size} m. {where}."


def board_tags(board: Board) -> list[str]:
    """The terrain tags this board uses, for the legend."""
    return sorted(set(board.tags.values()))

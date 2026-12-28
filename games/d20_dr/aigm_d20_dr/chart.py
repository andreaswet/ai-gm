"""A sea fight's hex board, as the AI reads it and the play page draws it (D-123, D-399).

Colours come from the page's theme through CSS classes, so the light and dark themes both
work.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from html import escape

from aigm.core import GameState, entity_title
from aigm.core.weather import Weather, made
from aigm.pipeline.own import BoardCell, BoardData, BoardPiece, OwnBoard, OwnSystems
from aigm_d20_dr import seafight
from aigm_d20_dr.hexes import FACINGS, Hex, HexBoard, describe, hex_name, parse_hex
from aigm_d20_dr.ships import HARMS

EDGE = 24
"""Room for the column letters above and the row numbers to the left."""
HEX = 22
"""A hex's centre-to-corner size on the play page."""


WINDS = {-1: 0.1, 0: 0.25, 1: 0.45}
"""How hard the wind blows, from 0 to 1, by what it does to the ships' speed."""


@dataclass(frozen=True)
class Ship:
    id: str
    name: str
    party: bool
    """Whether it is the player's side."""
    hex: Hex
    facing: int
    states: tuple[str, ...] = ()
    """Damage anyone can see on it (D-425): torn sails, fire, a leak."""

    @property
    def seen(self) -> str:
        """Its name, and what is wrong with it."""
        return self.name + (f" ({', '.join(self.states)})" if self.states else "")

    @property
    def mark(self) -> str:
        return self.name[:1].upper()


@dataclass(frozen=True)
class Sea:
    """The sea fight in progress: its board, the ships still on it, and the wind."""

    board: HexBoard
    markers: tuple[Ship, ...]
    note: str


def sea_of(state: GameState) -> Sea | None:
    """The sea fight in progress, or ``None``."""
    fight = state.fight
    if not isinstance(fight, dict) or not fight.get("sea"):
        return None
    ships = []
    for sid, spot in fight.get("ships", {}).items():
        at = parse_hex(str(spot["at"]))
        if at is None or spot.get("sunk") or spot.get("gone"):
            continue
        attrs = state.entities[sid].attrs if sid in state.entities else {}
        name = entity_title(attrs) if attrs else ""
        held = attrs.get("ship") or {}
        states = tuple(HARMS[h] for h in held.get("harm", ()))
        ours = sid == fight.get("party_ship")
        ships.append(Ship(sid, name or sid, ours, at, int(spot.get("facing", 0)), states))
    note = ""
    if "wind" in fight:
        note = f"{seafight.wind_note(fight)}."
    return Sea(HexBoard.from_json(fight["board"]), tuple(ships), note)


class SeaChart(OwnSystems):
    def weather(self, state: GameState) -> Weather | None:
        """A sea fight's own weather, when the pack plays with the wind rules (D-123)."""
        fight = state.fight
        if not isinstance(fight, dict) or not fight.get("sea") or "wind" not in fight:
            return None
        rolled, side = fight.get("weather") or {}, int(fight["wind"]) % 6 * 60
        text = seafight.wind_note(fight)
        text = text[0].lower() + text[1:]
        if sky := rolled.get("sky"):  # the climate's, with the wind where the rules have it
            off = abs((sky["wind_from"] - side + 180) % 360 - 180)
            at = sky["wind_from"] if off <= seafight.VEERS else side
            return Weather(**{**sky, "text": text, "wind_from": at})
        speed = int(rolled.get("speed") or 0)
        kind = seafight.sky_kind(rolled)
        wind = 0.0 if seafight.becalmed(rolled) else WINDS[max(-1, min(1, speed))]
        return replace(made(kind, wind, side), text=text)

    def board_text(self, state: GameState) -> str | None:
        sea = sea_of(state)
        if sea is None:
            return None
        markers = {s.id: (s.hex, s.facing) for s in sea.markers}
        text = describe(sea.board, markers, {s.id: s.seen for s in sea.markers})
        return text + (f"\n{sea.note}" if sea.note else "")

    def board(self, state: GameState) -> OwnBoard | None:
        sea = sea_of(state)
        if sea is None:
            return None
        legend = [("party", "party"), ("foe", "foes"), ("wall", "rocks")]
        legend += [("", "the line points to the bow"), *([("", sea.note)] if sea.note else [])]
        return OwnBoard("Sea fight", _svg(sea), tuple(legend), _data(sea))


def _data(sea: Sea) -> BoardData:
    board = sea.board
    cells = []
    for y in range(board.height):
        for x in range(board.width):
            if not board.is_open((x, y)):
                cells.append(BoardCell((x, y), "wall"))
            elif name := board.tag((x, y)):
                cells.append(BoardCell((x, y), "ground", name))
    pieces = tuple(
        BoardPiece(s.id, s.name, s.mark, s.party, s.hex, s.facing % 6, states=s.states)
        for s in sea.markers
    )
    return BoardData(
        "Sea fight", "hex", board.width, board.height, tuple(cells), pieces, note=sea.note
    )


def _hex_centre(col: int, row: int) -> tuple[float, float]:
    tall = math.sqrt(3) * HEX
    return EDGE + HEX + 1.5 * HEX * col, EDGE + tall * (row + 0.5 * (col & 1)) + tall / 2


def _svg(sea: Sea) -> str:
    """A hex-board fight (D-123): flat-topped hexes, each marker with a line to its bow."""
    board = sea.board
    tall = math.sqrt(3) * HEX
    width = EDGE + HEX * (1.5 * board.width + 0.5) + 2
    height = EDGE + tall * (board.height + 0.5) + 2
    where = "; ".join(
        f"{m.seen} at {hex_name(m.hex)} facing {FACINGS[m.facing % 6]}" for m in sea.markers
    )
    parts = [
        f'<svg class="board-svg" viewBox="0 0 {width:.0f} {height:.0f}" role="img" '
        'aria-labelledby="hex-title hex-desc">',
        '<title id="hex-title">Sea fight</title>',
        f'<desc id="hex-desc">{escape(where)}. {escape(sea.note)}</desc>',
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
                f"<title>{hex_name((x, y))}</title></polygon>"
            )
    for m in sea.markers:
        cx, cy = _hex_centre(*m.hex)
        angle = math.radians(m.facing * 60)
        bx, by = cx + (HEX - 3) * math.sin(angle), cy - (HEX - 3) * math.cos(angle)
        cls = "b-party" if m.party else "b-foe"
        parts.append(
            f'<g class="b-marker"><title>{escape(m.seen)} at {hex_name(m.hex)}, facing '
            f"{FACINGS[m.facing % 6]}</title>"
            f'<line class="b-bow" x1="{cx:.1f}" y1="{cy:.1f}" x2="{bx:.1f}" y2="{by:.1f}"/>'
            f'<circle class="{cls}" cx="{cx:.1f}" cy="{cy:.1f}" r="{HEX * 0.55:.1f}"/>'
            f'<text class="b-mark" x="{cx:.1f}" y="{cy + 5:.1f}" text-anchor="middle">'
            f"{escape(m.mark)}</text></g>"
        )
    parts.append("</svg>")
    return "".join(parts)

"""What other ships carry: the GM picks it, code counts it (D-264, D-268).

While the goods of a ship in sight or a captured ship are unknown, the extractor picks them in
``cargo_found``, and the ruleset checks them against its list and the ship's own slots. The
narrator hears how low a ship in sight rides and, once they are picked, what goods she
carries, so it can hint at them; aboard a captured ship it shows them.
"""

from __future__ import annotations

from string import Template

from aigm.core import GameState
from aigm.ruleset import JSON, CargoHolds, ShipHold, StateDelta

CARGO = "cargo_found"
CARGO_SCHEMA: JSON = {
    "type": "array",
    "description": "Every kind of goods in the hold of each ship listed under Ships' holds, "
    "as the narration shows it. Where it shows too little, pick goods that suit the ship, "
    "whose she is and where she was bound. Goods only, never people. An empty list only when "
    "her hold may be empty and is.",
    "items": {
        "type": "object",
        "required": ["ship", "goods", "slots"],
        "properties": {
            "ship": {"type": "string", "description": "The ship's ID, as listed."},
            "goods": {
                "type": "string",
                "description": "What it is: a name from the list of trade goods, or one to "
                "four plain words when there is no list.",
            },
            "slots": {"type": "integer", "description": "How many cargo slots it fills."},
        },
    },
}


def _holds(state: GameState, ruleset: object) -> tuple[ShipHold, ...]:
    return ruleset.ship_holds(state.to_json()) if isinstance(ruleset, CargoHolds) else ()


def holds_brief(state: GameState, ruleset: object, seen: str, aboard: str, find: str) -> str:
    """The narrator's lines on the ships' holds: ``seen`` for a ship in sight, ``aboard`` for a
    captured one whose goods are known, ``find`` for one whose goods it may still show."""
    out = ""
    for ship in _holds(state, ruleset):
        guide = seen if not ship.captured else find if ship.waits else aboard
        goods = ship.goods or "not known yet, so say nothing of it"
        out += "\n" + Template(guide).substitute(
            name=ship.name, kind=ship.kind, rides=ship.rides, goods=goods, slots=_slots(ship)
        )
    return out


def holds_report(state: GameState, ruleset: object, guide: str) -> str:
    """The extractor's part on the ships whose goods are still to pick, or nothing."""
    waits = [ship for ship in _holds(state, ruleset) if ship.waits]
    if not waits or not isinstance(ruleset, CargoHolds):
        return ""
    rows = [
        f"- {s.ship}: {s.name} ({s.kind}), {_slots(s)} filled." + (f" {s.tends}" * bool(s.tends))
        for s in waits
    ]
    goods = [f"- {name}" + f": {text}" * bool(text) for name, text in ruleset.trade_goods().items()]
    listed = "\n\nThe trade goods, and no others:\n" + "\n".join(goods) if goods else ""
    return "\n\n" + Template(guide).substitute(ships="\n".join(rows)) + listed


def _slots(ship: ShipHold) -> str:
    return f"{'exactly' if ship.exact else 'at most'} {ship.waits} cargo slots"


def cargo_deltas(
    report: object, state: GameState, ruleset: object
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """The goods reported this turn, laid in the ships' holds, and what was refused."""
    rows = report.get(CARGO) if isinstance(report, dict) else None
    if not isinstance(rows, list) or not isinstance(ruleset, CargoHolds):
        return [], []
    deltas, refused = ruleset.fill_holds(state.to_json(), rows)
    return deltas, [(rows, why) for why in refused]

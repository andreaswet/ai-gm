"""The parts of ``tests/test_bonds.py`` that play with the d20 rules."""

from __future__ import annotations

from pathlib import Path

from aigm.core import GameState
from aigm.dice import Dice
from aigm.pipeline.bonds import (
    new_bond,
)
from aigm.ruleset import Action
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"


# The sixth session-end question (house rule, D-102).

RULES = D20(load_rules_pack(SAMPLE))


def test_a_changed_bond_gives_both_pcs_a_mark_at_session_end() -> None:
    def pc(name: str, **more: object) -> dict:
        sheet = RULES.new_character({"name": name})
        return {"kind": "character", **sheet, "session": {"n": 1, "since": 0}, **more}

    changed = {**new_bond("", 30), "changed": 4}
    state = GameState.from_json(
        {
            "turn": 9,
            "party": ["kara", "bren", "ola"],
            "scene": {"present": ["kara", "bren", "ola"]},
            "entities": {
                "kara": pc("Kara", bonds={"bren": changed}),
                "bren": pc("Bren"),
                "ola": pc("Ola", bonds={"kara": {**new_bond(), "changed": None}}),
            },
        }
    ).to_json()
    params = {"obstacle": [], "gave_in": [], "overcame": [], "reason": "a long road"}
    result = RULES.resolve(Action("end_session", "kara", params), state, Dice(1))
    rows = {row["id"]: row for row in result.details["session_end"]["rows"]}
    bond_yes = "a bond with another player character changed"
    assert bond_yes in rows["kara"]["yes"] and bond_yes in rows["bren"]["yes"]
    assert bond_yes not in rows["ola"]["yes"]
    assert rows["kara"]["marks"] == rows["ola"]["marks"] + 1
    assert RULES.session_of("kara", state) == 1

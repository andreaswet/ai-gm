"""d20 character creation, step by step (D-055, issue #223)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import CharacterCreation, CreationError, StateDelta
from aigm.rulesets.d20 import D20

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


def _open(draft: dict) -> dict[str, int]:
    return {s.id: s.open for s in RS.creation_steps(draft)}


def test_every_step_in_order_and_open_counts() -> None:
    assert isinstance(RS, CharacterCreation)
    steps = [s.id for s in RS.creation_steps({})]
    assert steps == [
        "kin", "profession", "age", "name", "attributes", "derived",
        "skills", "ability", "weakness", "gear", "memento", "look",
    ]  # fmt: skip
    assert sum(_open({}).values()) == 11  # every step but the derived ratings
    draft = {"profession": "ferryhand", "age": "adult"}
    assert _open(draft)["skills"] == 6  # four from the profession plus two for an adult


def test_choices_by_hand_and_refusals() -> None:
    dice = Dice(3)
    draft: dict = {}
    for step, choice in (
        ("kin", "marsh-folk"), ("profession", "ferryhand"), ("age", "young"),
        ("name", "  Orrin   Reed "), ("attributes", "roll"), ("attributes", "swap:MIG:FIN"),
        ("ability", "River-wise"), ("weakness", "none"), ("gear", "kit2"),
        ("memento", "A cracked whistle"), ("look", "Short and sunburnt"),
    ):  # fmt: skip
        draft = RS.apply_creation_choice(draft, step, choice, dice)
    assert draft["name"] == "Orrin Reed"
    with pytest.raises(CreationError, match="once"):
        RS.apply_creation_choice(draft, "attributes", "swap:GRT:WIT", dice)
    with pytest.raises(CreationError, match="already rolled"):
        RS.apply_creation_choice(draft, "attributes", "roll", dice)
    with pytest.raises(CreationError, match="not an option"):
        RS.apply_creation_choice(draft, "kin", "sky-folk", dice)
    draft = RS.apply_creation_choice(draft, "skills", "Sneaking", dice)  # the one extra
    with pytest.raises(CreationError, match="outside the profession"):
        RS.apply_creation_choice(draft, "skills", "Blades", dice)
    for skill in ("Swimming", "Lifting", "Noticing", "Tracking"):
        draft = RS.apply_creation_choice(draft, "skills", skill, dice)
    with pytest.raises(CreationError, match="only 5 skills"):
        RS.apply_creation_choice(draft, "skills", "Mending", dice)
    with pytest.raises(CreationError, match="up to"):
        RS.apply_creation_choice(draft, "look", "word " * 31, dice)
    sheet = RS.finish(draft)
    assert sheet["weapon"] == "Spear" and "armor" not in sheet and sheet["items"]
    assert sheet["abilities"] == ["Reed-sense", "River-wise"] and "weakness" not in sheet
    rolled = draft["rolled"]
    assert sheet["FIN"] == min(20, rolled["FIN"] + 1) and sheet["WIT"] == max(1, rolled["WIT"] - 1)
    assert sheet["skills"]["Sneaking"] == 2 * RS.pack.base(sheet["FIN"])


def test_a_new_profession_clears_what_depended_on_it() -> None:
    draft = {"profession": "ferryhand", "age": "adult", "skills": ["Swimming"], "ability": "x"}
    new = RS.apply_creation_choice(draft, "profession", "drifter", Dice(1))
    assert "skills" not in new and "ability" not in new


def test_roll_the_rest_is_seeded_logged_and_valid() -> None:
    dice = Dice(7)
    draft = RS.roll_rest({"name": "Hedda", "kin": "hill-folk"}, dice)
    assert draft["name"] == "Hedda" and draft["kin"] == "hill-folk"
    assert not any(_open(draft).values())
    assert RS.roll_rest({"name": "Hedda", "kin": "hill-folk"}, Dice(7)) == draft
    assert sum(r.label.endswith(" roll") for r in dice.log) == len(RS.pack.attributes)
    sheet = RS.finish(draft)
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(sheet, RS.character_schema())
    with pytest.raises(CreationError, match="still open"):
        RS.finish({"name": "Hedda"})


def test_a_kit_gives_items_kept_by_code() -> None:
    draft = RS.roll_rest({"name": "Hedda"}, Dice(2))
    items = RS.finish(draft).get("items")
    assert items is None or all(n == 1 for n in items.values())
    assert RS.validate_delta(StateDelta("set", "pc", "items", {"Rope": 2}), {})
    assert not RS.validate_delta(StateDelta("set", "pc", "items", {"Rope": 0}), {})

"""Fight gaps: a lone hero, crowds, side changes and what can fight (issue #227)."""

from __future__ import annotations

from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.pipeline.companions import COMPANION, companion_deltas
from aigm.pipeline.intent import _parse_foes
from aigm.ruleset import Action, Foe
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import fight as fights

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
FOES = ("a", "b", "c", "d")


def _foe(name: str, **more: object) -> dict:
    return {
        "kind": "character",
        "name": name,
        "hp": 6,
        "max_hp": 6,
        "attack": 1,
        "damage": 2,
        **more,
    }


def _state(*foes: str, **extra: dict) -> dict:
    entities = {
        "pc": {"kind": "character", **RS.new_character({"name": "Wren"})},
        **{f: _foe(f.upper()) for f in foes},
        **extra,
    }
    return {
        "scene": {"location": None, "present": list(entities), "summary": ""},
        "entities": entities,
    }


def _attackers(state: dict, *foes: str, seed: int = 1) -> set[str]:
    action = Action("freeform", "pc", foes=tuple(Foe(f, "normal") for f in foes))
    result = RS.resolve_attacks(action, None, state, Dice(seed))
    return {a["attacker"] for a in result.details["attacks"]}


def test_a_lone_hero_faces_at_most_two_attackers_a_round() -> None:
    assert len(_attackers(_state(*FOES), *FOES)) == 2
    friend = {"kind": "character", "name": "Brannoc", "hp": 9, "companion": True}
    assert len(_attackers(_state(*FOES, friend=friend), *FOES)) == 4


def test_at_most_five_foes_attack_in_a_crowd() -> None:
    crowd = tuple("abcdefg")
    friend = {"kind": "character", "name": "Brannoc", "hp": 9, "companion": True}
    assert len(_attackers(_state(*crowd, friend=friend), *crowd)) == 5


def test_no_accidental_side_changes() -> None:
    # People who hit a monster don't become the party's foes, unless the player attacks them.
    state = _state("bear", "smith")
    state["entities"]["bear"]["creature"] = "animal"
    state["fight"] = fights.join(None, ["pc", "bear"], ["pc"], Dice(1))
    hit = Action("freeform", "pc", foes=(Foe("bear"), Foe("smith")))
    assert RS._newcomers(hit, state, list(hit.foes)) == [Foe("bear")]
    attack = Action("attack", "pc", {"target": "smith"}, foes=hit.foes)
    assert RS._newcomers(attack, state, list(hit.foes)) == list(hit.foes)
    # Someone who looked on while the party fought a person who left doesn't turn on them.
    state = _state("orc", "imp", "rat")
    state["fight"] = {**fights.join(None, ["pc", "orc"], ["pc"], Dice(1)), "bystanders": ["imp"]}
    state["scene"]["present"] = ["pc", "imp", "rat"]
    named = [Foe("imp"), Foe("rat")]  # the rat has just arrived: a new fight
    assert RS._newcomers(Action("freeform", "pc"), state, named) == [Foe("rat")]


def test_only_characters_outside_the_party_fight() -> None:
    state = GameState(scene=Scene("road", ["pc", "goblin", "knife", "brannoc"]))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.party = ["pc"]
    state.add(Entity("goblin", "character", {"name": "Goblin"}))
    state.add(Entity("knife", "item", {"name": "Rusty knife"}))
    state.add(Entity("brannoc", "character", {"name": "Brannoc", COMPANION: True}))
    named = {"foes": [{"id": "goblin"}, {"id": "knife"}, {"id": "brannoc"}]}
    assert [f.id for f in _parse_foes(named, state, "pc", 1)] == ["goblin"]
    betrayal = {**named, "params": {"target": "brannoc"}}
    assert [f.id for f in _parse_foes(betrayal, state, "pc", 1)] == ["goblin", "brannoc"]


def test_nobody_joins_the_party_during_a_fight() -> None:
    state = GameState(scene=Scene("road", ["pc", "wolf"]))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("wolf", "character", {"name": "Wolf"}))
    join = {"id": "wolf", "agreed_by": "pc", "approves": "a", "disapproves": "b", "goal": "c"}
    assert companion_deltas({"joins": [join]}, state, ["pc"])[0]
    state.fight = {"round": 1}
    deltas, bad = companion_deltas({"joins": [join]}, state, ["pc"])
    assert deltas == [] and bad[0][1] == "nobody joins during a fight"

"""Foe sheet rules beyond the attack table (D-109, issue #421): fearless foes, who can be
persuaded, regeneration, flocks, cowards, sunlight and damage only fire or magic gets past.
Uses the made-up sample foes only."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20, STRETCH, _Changes, monsters
from aigm_d20 import fear as fears
from aigm_d20 import fight as fights
from aigm_d20.pack import load_rules_pack

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, Resolution, RulesPackError, StateDelta

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _sheet(kind: str) -> dict:
    """A foe with its sheet copied, as on its first fight."""
    state = {"entities": {"foe": {"kind": "character", "name": kind.title()}}}
    changes = _Changes(state)
    RS._copy_sheet(changes, "foe", kind, RS.pack.foes[kind])
    return {"kind": "character", "name": kind.title(), **changes["foe"]}


def _state(foe: dict, fight: bool = True) -> dict:
    state = {
        "scene": {"location": None, "present": ["pc", "foe"], "summary": ""},
        "entities": {"pc": {"kind": "character", **RS.new_character({"name": "Wren"})}, "foe": foe},
        "party": ["pc"],
    }
    if fight:
        state["fight"] = {
            **fights.join(None, ["pc", "foe"], ["pc"], Dice(1)),
            "cards": {"foe": 1, "pc": 2},
        }
    return state


def test_a_fearless_foe_is_never_scared() -> None:
    bones = _sheet("barrow-bones")
    assert bones["fearless"] and not fears._susceptible(bones)
    assert fears._susceptible(_sheet("cutpurse"))


def test_persuasion_can_be_refused_or_take_a_bane() -> None:
    def plead(foe: dict) -> Resolution:
        params = {"skill": "Pleading", "opponent": {"id": "foe", "skill": "RES"}}
        return RS.resolve(Action("test", "pc", params), _state(foe, fight=False), Dice(5))

    assert "can't be persuaded" in plead(_sheet("barrow-bones")).details["refused"]
    assert "refused" in plead(_sheet("mist-shade")).details  # a monster, as before
    troll = plead(_sheet("moss-troll"))
    assert "refused" not in troll.details
    assert "Moss-Troll is hard to persuade" in troll.details["banes"]
    assert RS.validate_delta(StateDelta("set", "foe", "persuadable", "bane"), {})


def test_a_regenerating_foe_heals_on_its_turn() -> None:
    troll = {**_sheet("moss-troll"), "hp": 10}
    changes = _Changes(_state(troll))
    assert monsters.regenerate(RS, changes, "foe", Scripted(3)) == "Moss-Troll regenerates 3 HP"
    assert changes["foe"]["hp"] == 13
    changes["foe"]["hp"] = 0
    assert monsters.regenerate(RS, changes, "foe", Scripted(3)) is None  # not once it's down
    result = RS.resolve_attacks(
        Action("freeform", "pc", foes=(Foe("foe"),)), None, _state(troll), Scripted(4, 1)
    )
    hp = [d.value for d in result.deltas if d.target == "foe" and d.path == "hp"]
    assert hp[0] == 14


def test_a_flock_is_one_foe_whose_ferocity_follows_its_members() -> None:
    swarm = _sheet("rook-swarm")
    assert (swarm["hp"], swarm["max_hp"], swarm["flock_hp"], swarm["ferocity"]) == (20, 20, 5, 4)
    state = _state(swarm)
    changes = _Changes(state)
    RS._hurt(changes, "foe", 9, False, True, [])
    assert changes["foe"]["hp"] == 15  # one blow fells one member at most
    RS._hurt(changes, "foe", 2, False, True, [])
    assert monsters.members(changes["foe"]) == 3
    fight = monsters.flock_cards({**state["fight"], "ferocity": {"foe": 4}}, changes)
    assert fight["ferocity"] == {"foe": 3} and changes["foe"]["ferocity"] == 3
    changes["foe"]["hp"] = 4
    assert monsters.flock_cards(fight, changes)["ferocity"] == {}


def test_a_cowardly_foe_flees_at_half_without_asking() -> None:
    swarm = {**_sheet("rook-swarm"), "hp": 10}
    action = Action("freeform", "pc", foes=(Foe("foe"),))
    assert RS.foe_target(action, Resolution(True, ""), _state(swarm), Dice(1), "before") is None
    result = RS.resolve_attacks(action, None, _state(swarm), Dice(1))
    assert result.details["gave_up"][0]["how"] == "flee"
    assert not result.details["attacks"]
    assert not monsters.cowardly({**swarm, "hp": 11})


def test_sunlight_is_a_gm_call_and_a_bane_on_every_roll() -> None:
    state = _state(_sheet("barrow-bones"), fight=False)
    call = Action("sunlight", "pc", {"targets": ["foe"], "where": "in", "reason": "noon"})
    assert RS.cannot_act(call, state) is None
    result = RS.resolve(call, state, Dice(1))
    assert StateDelta("set", "foe", "in_sun", True) in result.deltas
    bones = {**state["entities"]["foe"], "in_sun": True}
    assert "direct sunlight" in RS._condition_banes(bones, "MIG")
    assert "direct sunlight" not in RS._condition_banes(_sheet("barrow-bones"), "MIG")


def test_the_sun_burns_by_the_stretch_or_turns_a_troll_to_stone() -> None:
    bones = {**_sheet("barrow-bones"), "in_sun": True}
    changes = _Changes(_state(bones, fight=False))
    lines = monsters.elapse(RS, _state(bones, fight=False), changes, STRETCH, Scripted(2))
    assert lines == ["Barrow-Bones takes 2 damage from the sun"] and changes["foe"]["hp"] == 4
    troll = {**_sheet("moss-troll"), "in_sun": True, "hp": 3}
    state = _state(troll)
    changes = _Changes(state)
    lines = monsters.upkeep(RS, state, changes, Scripted(5), [])
    assert lines == ["Moss-Troll takes 5 damage from the sun and turns to stone"]
    assert changes["foe"]["dead"] and changes["foe"]["stone"]
    assert monsters.upkeep(RS, _state(bones), _Changes(_state(bones)), Dice(1), []) == []


def test_only_fire_or_magic_gets_past_a_shade() -> None:
    shade = _sheet("mist-shade")
    assert RS._resisted(shade, "slash", 8) == 0
    assert RS._resisted(shade, "fire", 8) == 8
    assert RS._resisted(shade, None, 8, magic=True) == 8
    wight = {"resist": ["weapons"], "harmed_by": ["fire"]}
    assert RS._resisted(wight, "slash", 7) == 4
    assert RS._resisted(wight, "fire", 7) == 7
    assert RS._resisted(wight, "slash", 7, magic=True) == 7


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ('persuadable = "bane"', 'persuadable = "maybe"', "persuadable must be"),
        ('sunlight = "stone"', 'sunlight = "ash"', "sunlight must be one of"),
        ("flock = 4", "flock = 1", "flock must be a whole number"),
        ("[sunlight]\ndamage = [1, 6]\n", "", "needs \\[sunlight\\] damage"),
    ],
)
def test_a_bad_sheet_is_refused(tmp_path: Path, old: str, new: str, error: str) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    assert old in text
    (tmp_path / "rules.toml").write_text(text.replace(old, new, 1))
    with pytest.raises(RulesPackError, match=error):
        load_rules_pack(tmp_path)

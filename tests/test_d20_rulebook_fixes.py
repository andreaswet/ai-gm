"""Small rulebook fixes in the d20 ruleset (issue #201): unarmed attacks, NPC attributes,
toppling and persuading monsters, passive rolls and group attempts."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice, Roll
from aigm.llm import Completion, FakeProvider, Pricing, PromptTemplate
from aigm.memory import RetrievedMemory
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, TurnResult
from aigm.ruleset import Action, Foe, IntentError, Pick, Resolution, StateDelta
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import fight as fights

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
PROMPTS = TurnPrompts(
    intent=PromptTemplate("Intent.", "$action_schema\n[$actor @ $scene] $player_input"),
    narrator=PromptTemplate("Narrate.", "Facts: $brief\n$memory\n$scene\n$player_input"),
    extractor=PromptTemplate("Extract.", "$entities\n$scene\n$narration"),
    judge=PromptTemplate("Judge.", "$question [$option] $answer"),
    foe=PromptTemplate("Foe.", "$foe: $targets\n$log"),
)


class _Memory:
    def save_turn(self, event, entities, *, tokens=0, cost=0.0, narrator_input=None) -> None:
        pass

    def retrieve(self, scene: Scene, query: str, k: int) -> RetrievedMemory:
        return RetrievedMemory((), ())

    def recent_events(self, limit: int, offset: int = 0) -> list:
        return []


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _fight(**orc: object) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    foe = {"kind": "character", "name": "Orc", "hp": 12, "max_hp": 12, "attack": 20, "damage": 4}
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "fight": fight,
        "entities": {
            "pc": {"kind": "character", **RS.new_character({"name": "Wren"})},
            "orc": {**foe, **orc},
        },
    }


def _calm(**npc: object) -> dict:
    """Three player characters and an NPC in a quiet scene."""
    chars = {
        eid: {"kind": "character", **RS.new_character({"name": name})}
        for eid, name in (("pc", "Wren"), ("pc2", "Bo"), ("pc3", "Ida"))
    }
    chars["npc"] = {"kind": "character", "name": "Guard", "hp": 12, "max_hp": 12, **npc}
    return {
        "scene": {"location": None, "present": [*chars], "summary": ""},
        "party": ["pc", "pc2", "pc3"],
        "entities": chars,
    }


def _test(**params: object) -> Action:
    return Action("test", "pc", params)


# --- 1. Unarmed attacks ---


def test_a_character_with_nothing_in_hand_attacks_unarmed() -> None:
    state = _fight()
    del state["entities"]["pc"]["weapon"]
    # Brawling uses MIG 11: base chance 6. Rolls 5, the d3 gives 2, the MIG d4 bonus 3.
    result = RS.resolve(RS.press("pc", "attack", "orc", state), state, Scripted(5, 2, 3))
    assert result.success and result.details["skill"] == "Brawling"
    assert result.details["attack"]["damage"] == 5
    again = RS.resolve(RS.press("pc", "attack", "orc", state), state, Dice(3))
    assert again == RS.resolve(RS.press("pc", "attack", "orc", state), state, Dice(3))


def test_unarmed_blunt_damage_meets_the_armors_bonus() -> None:
    state = _fight(armor="Leather")  # 1, and 2 more against blunt
    del state["entities"]["pc"]["weapon"]
    result = RS.resolve(RS.press("pc", "attack", "orc", state), state, Scripted(5, 3, 4))
    assert result.details["attack"]["damage"] == 7 - 3


def test_unarmed_cannot_parry() -> None:
    state = _fight()
    del state["entities"]["pc"]["weapon"]
    state["fight"] = {**state["fight"], "cards": {"pc": 2, "orc": 1}}  # the orc goes first
    action = Action("hold", "pc", foes=(Foe("orc"),))
    offered = RS.defence_choices(action, Resolution(True, ""), state, Scripted(5), phase="before")
    choices = {c.id: c for c in offered}
    assert not choices["parry"].enabled and "no weapon" in choices["parry"].reason
    assert choices["dodge"].enabled


def test_the_unarmed_entry_is_never_a_weapon_in_hand() -> None:
    state = _fight()
    state["entities"]["pc"]["weapon"] = "Fists"
    state["fight"] = {**state["fight"], "cards": {"pc": 2, "orc": 1}}
    action = Action("hold", "pc", foes=(Foe("orc"),))
    offered = RS.defence_choices(action, Resolution(True, ""), state, Scripted(5), phase="before")
    assert not {c.id: c for c in offered}["parry"].enabled
    dice = Scripted(20, 1)
    result = RS.resolve(RS.press("pc", "attack", "orc", state), state, dice)
    assert dice.log[-1].sides == 1 and [d.path for d in result.deltas] == ["marks"]
    assert not RS.validate_delta(StateDelta("set", "pc", "weapon", "Fists"), state)
    assert RS.validate_delta(StateDelta("set", "pc", "weapon", "Club"), state)


def test_an_unarmed_mishap_never_damages_or_drops_a_weapon() -> None:
    state = _fight()
    del state["entities"]["pc"]["weapon"]
    dice = Scripted(20, 1)
    result = RS.resolve(RS.press("pc", "attack", "orc", state), state, dice)
    assert result.details["mishap"] == RS.pack.mishaps[0].text
    assert dice.log[-1].sides == 1  # drawn from the one mishap that harms no weapon
    assert [d.path for d in result.deltas] == ["marks"]  # only the demon's mark (D-097)


# --- 2. NPC attributes ---


@pytest.mark.parametrize(
    ("sheet", "attribute", "chance"),
    [
        ({}, "GRT", 12),  # the HP attribute, from max HP
        ({"max_wp": 7}, "RES", 7),  # the WP attribute, from max WP
        ({"damage_bonus": 4}, "MIG", 13),  # a damage-bonus attribute, from the bonus die
        ({}, "FIN", 9),  # no damage bonus on the sheet: none
        ({}, "WIT", 9),  # anything else: the pack's default
        ({"WIT": 15}, "WIT", 15),  # on the sheet: as written
        ({}, "Noticing", 5),  # a skill not on the sheet still uses npc_skill
    ],
)
def test_an_npc_rolls_an_attribute_it_lacks_by_the_packs_rule(
    sheet: dict, attribute: str, chance: int
) -> None:
    state = _calm(**sheet)
    opponent = {"id": "npc", "skill": attribute}
    result = RS.resolve(_test(skill="Sneaking", opponent=opponent), state, Dice(2))
    assert result.details["opponent"]["target"] == chance


def test_a_pack_without_npc_rules_keeps_the_npc_skill_default() -> None:
    plain = D20(replace(RS.pack, npc=None))
    action = _test(skill="Sneaking", opponent={"id": "npc", "skill": "GRT"})
    assert plain.resolve(action, _calm(), Dice(2)).details["opponent"]["target"] == 5


# --- 3. Toppling a monster ---


def test_a_monster_keeps_its_feet_on_the_packs_fixed_number() -> None:
    topple = Action("attack", "pc", {"target": "orc", "topple": True})
    monster = RS.resolve(topple, _fight(creature="monster"), Dice(4))
    assert monster.details["foe_roll"]["target"] == RS.pack.npc.monster_evade == 13
    person = RS.resolve(topple, _fight(), Dice(4))
    assert person.details["foe_roll"]["target"] == RS.pack.npc_skill


# --- 4. Monsters can't be persuaded ---


def test_persuading_a_monster_fails_without_a_roll() -> None:
    action = _test(skill="Pleading", opponent={"id": "npc", "skill": "RES"})
    dice = Dice(5)
    result = RS.resolve(action, _calm(creature="monster"), dice)
    assert not result.success and dice.log == [] and result.deltas == []
    assert "can't be persuaded" in result.details["refused"]
    assert "can't be persuaded" in RS.narration_brief(result)
    assert RS.choices(action, result, _calm(creature="monster")) == []  # nothing to push


def test_a_persuadable_monster_or_a_person_rolls_as_usual() -> None:
    action = _test(skill="Pleading", opponent={"id": "npc", "skill": "RES"})
    for sheet in ({"creature": "monster", "persuadable": True}, {"creature": "humanoid"}):
        dice = Dice(5)
        result = RS.resolve(action, _calm(**sheet), dice)
        assert "refused" not in result.details and len(dice.log) == 2


def test_only_code_can_make_a_monster_persuadable() -> None:
    state = _calm()
    assert not RS.validate_delta(StateDelta("create", "npc", "persuadable", True), state)
    assert RS.validate_delta(StateDelta("set", "npc", "persuadable", True), state)
    assert not RS.validate_delta(StateDelta("set", "npc", "persuadable", "yes"), state)
    assert RS.validate_delta(StateDelta("set", "npc", "damage_bonus", 4), state)
    assert not RS.validate_delta(StateDelta("set", "npc", "damage_bonus", -1), state)


# --- 5. Passive rolls ---


def test_a_passive_roll_offers_no_push_and_takes_no_help() -> None:
    state = _calm()
    passive = _test(skill="Noticing", passive=True, helper="pc2")
    result = RS.resolve(passive, state, Scripted(19))
    assert not result.success and result.details["passive"] is True
    assert "helper" not in result.details and result.details["boons"] == []
    assert RS.choices(passive, result, state) == []
    active = _test(skill="Noticing")
    assert [c.id for c in RS.choices(active, RS.resolve(active, state, Scripted(19)), state)] == [
        "push"
    ]


def test_a_passive_roll_is_made_by_each_character_alone() -> None:
    with pytest.raises(IntentError, match="on their own"):
        RS.resolve(_test(skill="Noticing", passive=True, group=["pc2"]), _calm(), Dice(1))


# --- 6. Group attempts ---


def test_one_failure_gives_the_whole_group_away() -> None:
    state = _calm()
    action = _test(skill="Sneaking", group=["pc2", "pc3"])  # Sneaking 16 for each
    result = RS.resolve(action, state, Scripted(3, 18, 4))
    assert not result.success and result.details["acting"] == ["pc2", "pc3"]
    assert [r["success"] for r in result.details["group"]] == [False, True]
    brief = RS.narration_brief(result)
    assert "Bo fails" in brief and "whole group away" in brief
    assert RS.choices(action, result, state) == []  # the lead's own roll succeeded
    clean = RS.resolve(action, state, Scripted(3, 5, 4))
    assert clean.success and "whole group" not in clean.summary


def test_a_group_roll_against_an_opponent_uses_the_opponents_one_roll() -> None:
    action = _test(skill="Sneaking", group=["pc2"], opponent={"id": "npc", "skill": "Noticing"})
    # Wren 3, the guard 2 (a success under 5), Bo 6: Bo's success is above the guard's.
    result = RS.resolve(action, _calm(), Scripted(3, 2, 6))
    assert not result.success and not result.details["group"][0]["success"]
    dice = Dice(8)
    assert RS.resolve(action, _calm(), dice) == RS.resolve(action, _calm(), Dice(8))


def test_a_pushed_lead_roll_can_still_carry_the_group() -> None:
    state = _calm()
    action = _test(skill="Sneaking", group=["pc2"])
    first = RS.resolve(action, state, Scripted(18, 4))
    assert not first.success
    pushed = RS.choose(action, first, Pick("push", "worn", "I crawl"), state, Scripted(2))
    assert pushed.success and "whole group gets through" in pushed.summary
    bo_failed = RS.resolve(action, state, Scripted(18, 19))
    again = RS.choose(action, bo_failed, Pick("push", "worn", "I crawl"), state, Scripted(2))
    assert not again.success and "whole group away" in again.summary


@pytest.mark.parametrize(
    ("group", "match"),
    [(["npc"], "isn't a player character"), (["pc"], "can't be"), ("pc2", "list")],
)
def test_a_group_has_only_other_player_characters(group: object, match: str) -> None:
    with pytest.raises(IntentError, match=match):
        RS.resolve(_test(skill="Sneaking", group=group), _calm(), Dice(1))


def test_a_group_member_must_be_able_to_act() -> None:
    action = _test(skill="Sneaking", group=["pc2"])
    for sheet, match in (({"dead": True, "hp": 0}, "dead"), ({"hp": 0}, "0 HP")):
        state = _calm()
        state["entities"]["pc2"].update(sheet)
        with pytest.raises(IntentError, match=match):
            RS.resolve(action, state, Dice(1))


def test_a_group_roll_is_not_for_fights_or_open_rolls() -> None:
    fight = fights.join(None, ["pc", "pc2", "npc"], ["pc", "pc2"], Dice(1))
    state = {**_calm(), "fight": {**fight, "cards": {"pc": 1, "pc2": 2, "npc": 3}}}
    with pytest.raises(IntentError, match="fights"):
        RS.resolve(_test(skill="Sneaking", group=["pc2"]), state, Dice(1))
    race = {"id": "npc", "skill": "FIN", "open": True}
    with pytest.raises(IntentError, match="open"):
        RS.resolve(_test(skill="Sneaking", group=["pc2"], opponent=race), _calm(), Dice(1))


def test_the_narrator_is_not_told_group_members_did_nothing() -> None:
    state = GameState(scene=Scene(location=None, present=["pc", "pc2", "pc3"], summary=""))
    for eid, name in (("pc", "Wren"), ("pc2", "Bo"), ("pc3", "Ida")):
        state.add(Entity(eid, "character", RS.new_character({"name": name})))
    state.party = ["pc", "pc2", "pc3"]
    intent = {"kind": "test", "actor": "pc", "params": {"skill": "Sneaking", "group": ["pc2"]}}

    def done(text: str) -> Completion:
        return Completion(text, Pricing(1, 2).usage(1, 1))

    providers = Providers(
        intent=FakeProvider([done(json.dumps({**intent, "foes": []}))]),
        narrator=FakeProvider([done("Prose.")]),
        extractor=FakeProvider([done(json.dumps({"deltas": []}))]),
    )
    result = TurnPipeline(RS, providers, _Memory(), PROMPTS, "pc").run("we sneak", state, 1)
    assert isinstance(result, TurnResult)  # no push waiting: the lead succeeded
    sent = providers.narrator.calls[0].messages[1]["content"]
    assert "did not act this turn: Ida (pc3). They stay" in sent


def test_the_test_schema_describes_passive_and_group() -> None:
    params = RS.action_schema()["oneOf"][0]["properties"]["params"]["properties"]
    assert "can't be pushed" in params["passive"]["description"]
    assert "one failure fails them all" in params["group"]["description"]
    assert "resists with RES" in params["opponent"]["description"]

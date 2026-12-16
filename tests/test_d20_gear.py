"""Pack-driven gear and the d20 skill cap (issue #200)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from aigm.core import FIGHT_TARGET
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.ruleset import JSON, Action, Foe, IntentError, Pick, RulesPackError, StateDelta
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import load_rules_pack
from aigm.session import CampaignSession, WaitingView

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
PACK = load_rules_pack(SAMPLE)
RULES = D20(PACK)


def _state() -> JSON:
    return {
        "scene": {"present": ["player", "foe"]},
        "fight": {
            **fights.join(None, ["player", "foe"], ["player"], Dice(1)),
            "cards": {"player": 1, "foe": 2},
        },
        "entities": {
            "player": {
                **RULES.new_character({"name": "Wren"}),
                "kind": "character",
                "weapon": "Hookblade",
            },
            "foe": {
                "kind": "character",
                "name": "Rook",
                "creature": "monster",
                "hp": 30,
                "max_hp": 30,
                "attack": 1,
                "damage": 4,
                "armor": "Leather",
                "helmet": "Visor",
            },
        },
    }


@pytest.mark.parametrize(("seed", "critical"), [(2, False), (3, True)])
def test_two_dice_attacks_replay_from_button_or_typed_intent(
    tmp_path: Path, seed: int, critical: bool
) -> None:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "fight.sqlite3"
    usage = Usage(1, 1, 0)
    intent_reply = (
        [
            Completion(
                '{"kind":"attack","params":{"target":"foe","damage_type":"blunt"},'
                '"foes":[{"id":"foe"}]}',
                usage,
            )
        ]
        if critical
        else []
    )
    intent = FakeProvider([*intent_reply, Completion('{"target":"take"}', usage)])

    def providers(_text: str) -> Providers:
        return Providers(
            intent,
            FakeProvider([Completion("Wren swings the hookblade.", usage)]),
            FakeProvider([Completion('{"deltas":[]}', usage)]),
        )

    CampaignSession.create(
        path, "d20", "Wren", seed, providers_factory=providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (initial,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = {**json.loads(initial), **_state()}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    session = CampaignSession.open(path, providers_factory=providers, data_dir=data)
    if critical:
        result = session.start_turn("I strike Rook with the blunt side of my hookblade.")
        assert len(intent.calls) == 2  # player intent and the foe's defence
        prompt = intent.calls[0].messages[-1]["content"]
        assert "Hookblade" in prompt and "damage_type" in prompt
    else:
        attack = next(button for button in session.panel().buttons if button.id == "attack")
        assert [label for _, label in attack.options] == ["Rook (slash)", "Rook (blunt)"]
        result = session.press_turn("attack", attack.options[1][0])
        assert len(intent.calls) == 1  # only the foe's defence
    assert "dodge" in intent.calls[-1].json_schema["properties"]["target"]["enum"]
    while isinstance(result, WaitingView):
        result = session.choose(None)
    damage_rolls = [r for r in result.rolls if r.label in ("Wren damage", "Wren critical")]
    assert [(r.sides, len(r.results)) for r in damage_rolls] == [(5, 2)] * (1 + critical)
    bonus = next(r for r in result.rolls if r.label == "Wren damage bonus")
    rolled = sum(sum(r.results) for r in damage_rolls) + sum(bonus.results)
    assert result.attacks[0].damage == max(0, rolled - 5)
    assert ("Damage type", "blunt") in result.slip
    with MemoryStore(path) as store:
        (event,) = store.iter_events()
        _, _, player, before = store.load_campaign()
    assert event.action.params["damage_type"] == "blunt"
    with MemoryStore(tmp_path / "replay.sqlite3") as store:
        again = replay(
            event,
            before,
            ruleset=session.ruleset,
            memory=store,
            prompts=TurnPrompts.load(),
            player_id=player,
        )
    assert again.event.rolls == event.rolls
    assert again.event.resolution == event.resolution


def test_a_multi_type_strike_requires_a_valid_choice_before_rolling() -> None:
    state = _state()
    dice = Dice(2)
    for params in ({}, {"damage_type": "pierce"}):
        action = Action("attack", "player", {"target": "foe", **params})
        with pytest.raises(IntentError, match="choose a damage type"):
            RULES.resolve(action, state, dice)
    assert not dice.log
    with pytest.raises(IntentError, match="pick one"):
        RULES.press("player", "attack", "foe", state)

    def damage(kind: str) -> int:
        action = Action("attack", "player", {"target": "foe", "damage_type": kind})
        return RULES.resolve(action, state, Dice(2)).details["attack"]["damage"]

    assert damage("slash") - damage("blunt") == 2


def test_critical_extra_attack_keeps_the_type_and_uses_weapon_reach() -> None:
    state = _state()
    state["entities"]["other"] = {**state["entities"]["foe"], "name": "Other"}
    state["scene"]["present"].append("other")
    state["fight"] = fights.join(None, ["player", "foe", "other"], ["player"], Dice(1))
    state["fight"]["cards"] = {"player": 1, "foe": 2, "other": 3}
    state["fight"] = fights.with_distance(state["fight"], "other", 4)
    action = Action("attack", "player", {"target": "foe", "damage_type": "blunt"})
    result = RULES.resolve(action, state, Dice(31))
    assert result.details["crit"]
    extra = next(c for c in RULES.choices(action, result, state) if c.id == "crit_attack")
    assert extra.enabled and extra.options == (("other", "Other"),)
    dice = Dice(2)
    chosen = RULES.choose(action, result, Pick("crit_attack", "other"), state, dice)
    assert chosen.details["attack"]["damage"] == max(
        0, result.details["weapon_dice"] + result.details["extra"] - 5
    )
    assert chosen.details["free_attack"]["damage"] == max(
        0, sum(sum(r.results) for r in dice.log[1:]) - 5
    )


def test_armor_and_helmet_banes_name_each_piece_and_only_affect_the_listed_skill() -> None:
    state = _state()
    plate = replace(PACK.armor["Plate"], bane=("Noticing",))
    rules = D20(replace(PACK, armor={**PACK.armor, "Plate": plate}))
    state["entities"]["player"].update(armor="Plate", helmet="Visor")
    dice = Dice(2)
    result = rules.resolve(Action("test", "player", {"skill": "Noticing"}), state, dice)
    assert result.details["slip"][:2] == [["Bane", "Plate armor"], ["Bane", "Visor helmet"]]
    assert len(dice.log[0].results) == 3
    for skill in ("WIT", "Stories"):
        result = rules.resolve(Action("test", "player", {"skill": skill}), state, Dice(2))
        assert not result.details["banes"]
    result = rules.resolve(Action("test", "player", {"skill": "Slings"}), state, Dice(2))
    assert result.details["banes"] == ["Visor helmet"]


def test_gear_banes_apply_to_the_group_member_wearing_it() -> None:
    state = _state()
    state["fight"] = None
    state["party"] = ["player", "ally"]
    state["scene"]["present"].append("ally")
    state["entities"]["ally"] = {
        **RULES.new_character({"name": "Ash"}),
        "kind": "character",
        "helmet": "Visor",
    }
    dice = Dice(2)
    action = Action("test", "player", {"skill": "Noticing", "group": ["ally"]})
    result = RULES.resolve(action, state, dice)
    assert [len(roll.results) for roll in dice.log] == [1, 2]
    assert ["Bane", "Ash: Visor helmet"] in result.details["slip"]


@pytest.mark.parametrize("unarmed", [False, True])
def test_weapon_reach_and_no_bonus_are_used_in_attacks(unarmed: bool) -> None:
    name = "Fists" if unarmed else "Hookblade"
    weapon = replace(PACK.weapons[name], reach=4, types=("slash", "blunt"), no_damage_bonus=True)
    rules = D20(replace(PACK, weapons={**PACK.weapons, name: weapon}))
    state = _state()
    if unarmed:
        del state["entities"]["player"]["weapon"]
    state["fight"] = fights.with_distance(state["fight"], "foe", 14)
    attack = next(
        button for button in rules.panel("player", state).buttons if button.id == "attack"
    )
    action = rules.press("player", "attack", attack.options[0][0], state)
    assert action.params["damage_type"] == "slash"
    dice = Dice(2)
    result = rules.resolve(action, state, dice)
    fight = next(d.value for d in result.deltas if d.target == FIGHT_TARGET)
    assert fights.distance(fight, "foe") == 4
    assert len(dice.log) == 2
    state["fight"] = fights.with_distance(state["fight"], "foe", 15)
    with pytest.raises(IntentError, match="out of reach"):
        rules.resolve(action, state, Dice(2))


def test_a_weapon_that_cannot_parry_disables_the_reaction() -> None:
    state = _state()
    state["fight"]["cards"] = {"player": 2, "foe": 1}
    action = Action("hold", "player", foes=(Foe("foe"),))
    state["entities"]["foe"]["attack"] = 20
    state["entities"]["foe"]["creature"] = "humanoid"  # a monster's blow is never parried
    parry, dodge, _ = RULES.defence_choices(action, None, state, Dice(2), phase="before")
    assert not parry.enabled and "cannot parry" in parry.reason
    assert dodge.enabled


def test_skill_schema_and_deltas_use_the_pack_cap() -> None:
    rules = D20(replace(PACK, base_chance=((16, 11),)))
    sheet = rules.new_character({})
    assert sheet["skills"]["Blades"] == 16
    assert rules.character_schema()["properties"]["skills"]["properties"]["Blades"]["maximum"] == 16
    state = {"entities": {"player": sheet}}
    for path, accepted, rejected in (
        ("skills", {"Blades": 16}, {"Blades": 17}),
        ("skills.Blades", 16, 17),
    ):
        assert rules.validate_delta(StateDelta("set", "player", path, accepted), state)
        assert not rules.validate_delta(StateDelta("set", "player", path, rejected), state)
        # only code writes skills: a model's create is refused (issue #315)
        assert not rules.validate_delta(StateDelta("create", "player", path, accepted), state)
    assert not rules.validate_delta(StateDelta("add", "player", "skills.Blades", 1), state)
    sheet["skills"]["Blades"] = 15
    assert rules.validate_delta(StateDelta("add", "player", "skills.Blades", 1), state)
    assert rules.validate_delta(StateDelta("set", "player", "helmet", "Visor"), state)
    assert not rules.validate_delta(StateDelta("set", "player", "helmet", "Leather"), state)


def test_legacy_gear_fields_still_load(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    start, end = text.index("[weapons.Hookblade]"), text.index("[armor.Leather]")
    text = text[:start] + text[end:]
    start, end = text.index("[helmets.Visor]"), text.index("[death]")
    text = text[:start] + text[end:]
    (tmp_path / "rules.toml").write_text(text)
    pack = load_rules_pack(tmp_path)
    assert pack.weapons["Sword"].damage == (1, 8)
    assert pack.weapons["Sword"].types == ("slash",)
    assert not pack.helmets and not pack.armor["Leather"].bane
    assert "helmet" not in D20(pack).new_character({})


def test_a_pack_can_equip_a_helmet_on_the_starting_sheet(tmp_path: Path) -> None:
    text = (
        (SAMPLE / "rules.toml")
        .read_text()
        .replace('armor = "Leather"', 'armor = "Leather"\nhelmet = "Visor"')
    )
    (tmp_path / "rules.toml").write_text(text)
    rules = D20(load_rules_pack(tmp_path))
    assert rules.new_character({})["helmet"] == "Visor"
    assert rules.character_schema()["properties"]["helmet"]["enum"] == [
        "Visor",
        "Greathelm",
        None,
    ]


@pytest.mark.parametrize(
    ("valid", "invalid"),
    [
        ("damage = [2, 5]", "damage = [0, 5]"),
        ('types = ["slash", "blunt"]', 'types = ["slash", "slash"]'),
        ('types = ["slash", "blunt"]', 'types = ["slash"]\ntype = "blunt"'),
        ("grip = 2", "grip = true"),
        ("reach = 4", "reach = -1"),
        ("durability = 9", "durability = 0"),
        ("no_parry = true", 'no_parry = "yes"'),
        ('bane = ["Sneaking"]', 'bane = ["MIG"]'),
        ('bane = ["Noticing", "Slings"]', 'bane = "Slings"'),
        ("metal = true", "metal = 1"),
        ('weapon = "Sword"', 'weapon = "Sword"\nhelmet = "Leather"'),
    ],
)
def test_malformed_gear_is_rejected_at_load(tmp_path: Path, valid: str, invalid: str) -> None:
    text = (SAMPLE / "rules.toml").read_text().replace(valid, invalid)
    (tmp_path / "rules.toml").write_text(text)
    with pytest.raises(RulesPackError):
        load_rules_pack(tmp_path)

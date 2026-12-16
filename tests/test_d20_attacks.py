"""Attacks and damage in the d20 ruleset: weapons, armor, criticals, mishaps, topple, the
defence pause and the dice panel's cards (D-035, D-036, D-065)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import FIGHT_TARGET
from aigm.dice import Dice, Roll
from aigm.ruleset import (
    Action,
    CardDie,
    CardHealth,
    CardPart,
    CardVersus,
    Foe,
    IntentError,
    Pick,
    Resolution,
    RulesPackError,
)
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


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


def _state(**orc: object) -> dict:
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


def _attack(state: dict, dice: Dice, option: str = "orc", button: str = "attack"):
    return RS.resolve(RS.press("pc", button, option, state), state, dice)


def _hp_after(result, eid: str = "orc") -> int:
    (delta,) = [d for d in result.deltas if d.target == eid and d.path == "hp"]
    return delta.value


def test_a_hit_does_the_weapons_die_plus_the_bonus_die() -> None:
    # Wren: Blades 12; MIG 11 gives a d4 bonus. Rolls 5 against 12, the d8 gives 4, the d4 3.
    result = _attack(_state(), Scripted(5, 4, 3))
    assert result.success and _hp_after(result) == 12 - 7
    assert result.details["attack"] == {"name": "Wren", "target": "Orc", "hit": True, "damage": 7}
    assert "hits Orc for 7 damage" in result.summary
    miss = _attack(_state(), Scripted(15))
    assert not miss.success and miss.deltas == [] and miss.details["attack"]["damage"] == 0


def test_the_same_seed_gives_the_same_attack() -> None:
    first, second = (_attack(_state(), Dice(7)) for _ in range(2))
    assert first == second


def test_armor_takes_off_its_value_plus_its_bonus_against_a_damage_type() -> None:
    assert _hp_after(_attack(_state(armor="Plate"), Scripted(5, 4, 3))) == 12 - 4  # 7 less 3
    leather = _state(armor="Leather")  # 1, and 2 more against blunt
    assert _hp_after(_attack(leather, Scripted(5, 4, 3))) == 12 - 6  # slash: 7 less 1
    leather["entities"]["pc"]["weapon"] = "Club"
    assert _hp_after(_attack(leather, Scripted(5, 4, 3))) == 12 - 4  # blunt: 7 less 3
    result = _attack(_state(armor="Plate"), Scripted(5, 1, 1))  # 2, less 3: nothing gets through
    assert result.success and result.details["attack"]["damage"] == 0 and _hp_after(result) == 12


def test_a_heavy_or_damaged_weapon_gives_a_bane_and_under_half_it_cannot_be_used() -> None:
    state = _state()
    state["entities"]["pc"]["weapon"] = "Greataxe"  # needs MIG 14, Wren has 11
    assert _attack(state, Scripted(5, 12, 4, 3)).details["slip"][0] == [
        "Bane",
        "a weapon too heavy for them",
    ]
    state["entities"]["pc"]["MIG"] = 5  # under half of 14 less 2 for holding it in both hands
    with pytest.raises(IntentError, match="not strong enough"):
        RS.resolve(Action("attack", "pc", {"target": "orc"}), state, Scripted(5))
    buttons = {b.id: b for b in RS.panel("pc", state).buttons}
    assert not buttons["attack"].enabled and not buttons["topple"].enabled
    assert "not strong enough" in buttons["attack"].reason
    with pytest.raises(IntentError, match="not strong enough"):
        RS.press("pc", "attack", "orc", state)
    state = _state()
    state["entities"]["pc"]["weapon_damaged"] = True
    assert ["Bane", "a damaged weapon"] in _attack(state, Scripted(5, 12, 4, 3)).details["slip"]


def test_a_prone_foe_gives_a_boon_and_an_extra_die_of_damage() -> None:
    state = _state(hp=20, max_hp=20)
    state["fight"] = fights.with_prone(state["fight"], "orc", True)
    result = _attack(state, Scripted(5, 14, 4, 3, 6))  # a boon keeps the lower die: 5
    assert ["Boon", "Orc is prone"] in result.details["slip"] and result.success
    assert result.details["attack"]["damage"] == 4 + 3 + 6


def test_a_critical_hit_doubles_the_dice_unless_a_piercing_weapon_ignores_armor() -> None:
    state = _state(hp=20, max_hp=20, armor="Plate")
    action = RS.press("pc", "attack", "orc", state)
    # A natural 1: the d8 (4) is rolled twice (6), then the d4 bonus (3), less Plate's 3.
    result = RS.resolve(action, state, Scripted(1, 4, 6, 3))
    assert result.details["crit"] and _hp_after(result) == 20 - 10  # also the skipped default
    offered = RS.choices(action, result, state)
    assert [(c.id, c.enabled) for c in offered] == [
        ("crit_damage", True),
        ("crit_attack", False),
        ("crit_armor", False),
    ]
    assert "piercing" in offered[2].reason
    # Double dice is what Continue does, so the page shows it in Continue's place (#451).
    assert [c.default for c in offered] == [True, False, False]
    double = RS.choose(action, result, Pick("crit_damage"), state, Scripted())
    assert _hp_after(double) == 20 - 10 and double.details["attack"]["damage"] == 10
    assert RS.choices(action, double, state) == []
    with pytest.raises(IntentError, match="piercing"):
        RS.choose(action, result, Pick("crit_armor"), state, Scripted())
    state["entities"]["pc"]["weapon"] = "Spear"
    result = RS.resolve(action, state, Scripted(1, 4, 6, 3))
    assert RS.choices(action, result, state)[2].enabled
    through = RS.choose(action, result, Pick("crit_armor"), state, Scripted())
    assert _hp_after(through) == 20 - 7  # single dice, no armor
    with pytest.raises(IntentError):
        RS.choose(action, result, Pick("push"), state, Scripted())


def test_a_natural_20_draws_a_mishap_from_the_pack() -> None:
    state = _state()
    result = _attack(state, Scripted(20, 2))  # the second mishap: the weapon is damaged
    assert not result.success and result.details["mishap"] == "the weapon is damaged"
    assert [(d.target, d.path, d.value) for d in result.deltas] == [
        ("pc", "weapon_damaged", True),
        ("pc", "marks", ["Blades"]),  # a demon marks the skill (D-099)
    ]
    assert "a mishap" in RS.narration_brief(result)
    dropped = _attack(state, Scripted(20, 3))  # the third: the weapon flies from their hand
    assert [(d.path, d.value) for d in dropped.deltas] == [
        ("dropped_weapon", "Sword"),
        ("weapon", None),
        ("marks", ["Blades"]),
    ]
    plain = _attack(state, Scripted(20, 1))
    assert [d.path for d in plain.deltas] == ["marks"] and plain.details["mishap"]


def test_topple_is_the_weapon_skill_against_evading_and_standing_up_is_free() -> None:
    state = _state()
    won = _attack(state, Scripted(3, 18), button="topple")  # Blades 12 vs the orc's 5
    assert won.success and "topples Orc" in won.summary
    (delta,) = won.deltas
    assert fights.is_prone(delta.value, "orc")
    lost = _attack(state, Scripted(20, 3), button="topple")
    assert not lost.success and [d.path for d in lost.deltas] == ["marks"]
    state["fight"] = {**delta.value, "cards": {"pc": 2, "orc": 1}}
    action = Action("hold", "pc", foes=(Foe("orc"),))
    result = RS.resolve_attacks(action, None, state, Scripted(15))
    assert result.details["stood"] == ["Orc"] and len(result.details["attacks"]) == 1
    after = [d for d in result.deltas if d.target == FIGHT_TARGET][-1].value
    assert not fights.is_prone(after, "orc")
    assert "gets back on its feet" in RS.narration_brief(result)


def test_attacks_are_refused_out_of_reach_without_a_weapon_or_at_a_non_foe() -> None:
    far = _state()
    far["fight"] = fights.with_distance(far["fight"], "orc", 20)  # 10 m of movement + 2 m reach
    for action in (
        Action("attack", "pc", {"target": "orc"}),  # out of reach
        Action("attack", "pc", {"target": "pc"}),  # not a foe
    ):
        with pytest.raises(IntentError):
            RS.resolve(action, far if action.params["target"] == "orc" else _state(), Dice(1))
    unarmed = _state()
    del unarmed["entities"]["pc"]["weapon"]
    fistless = D20(replace(RS.pack, unarmed=None))  # a pack without an unarmed attack
    with pytest.raises(IntentError, match="no weapon"):
        fistless.resolve(Action("attack", "pc", {"target": "orc"}), unarmed, Dice(1))
    panel = RS.panel("pc", far)
    buttons = {b.id: b for b in panel.buttons}
    assert not buttons["attack"].enabled and "closer" in buttons["attack"].reason
    assert not buttons["topple"].enabled
    assert not {b.id: b for b in fistless.panel("pc", unarmed).buttons}["attack"].enabled
    assert "no weapon" in {b.id: b for b in fistless.panel("pc", unarmed).buttons}["attack"].reason


def test_a_foe_dropped_to_zero_ends_the_fight_and_the_player_wins() -> None:
    state = _state(hp=3)
    action = RS.press("pc", "attack", "orc", state)
    first = RS.resolve(action, state, Scripted(5, 6, 1))
    after = {
        **state,
        "entities": {**state["entities"], "orc": {**state["entities"]["orc"], "hp": 0}},
    }
    result = RS.resolve_attacks(action, first, after, Dice(1))
    assert result.details["outcome"] == "won" and result.details["attacks"] == []


def _foe_hits(state: dict, *picks: str, ask: bool = False, dice: Dice | None = None):
    """The orc's attack hits (its chance is 20; roll 5), then a damage die of 4."""
    action = Action("hold", "pc", foes=(Foe("orc"),))
    base = _with_picks(picks)
    dice = dice or Scripted(5, 4, 1, 1, 1, 1, 1, 1)
    if ask:
        return action, RS.defence_choices(action, base, state, dice, phase="before")
    return action, RS.resolve_attacks(action, base, state, dice, phase="before")


def _with_picks(picks: tuple[str, ...]) -> Resolution:
    return Resolution(
        True,
        "",
        details={"picks": [{"choice": p, "option": None, "phase": "before"} for p in picks]},
    )


def _with_steps(*picks: str) -> Resolution:
    """Picks in order; "step:2" is a move of 2 m after a good defence."""
    rows = []
    for p in picks:
        choice, _, option = p.partition(":")
        rows.append({"choice": choice, "option": option or None, "phase": "before"})
    return Resolution(True, "", details={"picks": rows})


def _order(state: dict) -> dict:
    """The orc acts, whatever cards were dealt."""
    state["fight"] = {**state["fight"], "cards": {"pc": 2, "orc": 1}}
    return state


def test_a_hit_on_the_player_character_offers_parry_dodge_and_take_it() -> None:
    state = _order(_state())
    _, offered = _foe_hits(state, ask=True)
    assert [(c.id, c.enabled) for c in offered] == [
        ("parry", True),
        ("dodge", True),
        ("take", True),
    ]
    assert [c.default for c in offered] == [False, False, True]  # a skipped defence takes it
    _, none = _foe_hits(_order(_state(attack=1)), ask=True, dice=Scripted(15))  # a miss
    assert none == []
    unarmed = _order(_state())
    del unarmed["entities"]["pc"]["weapon"]
    _, offered = _foe_hits(unarmed, ask=True)
    parry = offered[0]
    assert not parry.enabled and "no weapon" in parry.reason


def test_take_it_lands_the_blow_less_armor_and_a_parry_or_dodge_can_stop_it() -> None:
    _, taken = _foe_hits(_order(_state()), "take")
    assert taken.details["attacks"][0]["damage"] == 3  # 4, less Leather's 1
    assert taken.foe_attacks[0].hit
    # Parry rolls Blades 12: 3 succeeds.
    _, parried = _foe_hits(_order(_state()), "parry", dice=Scripted(5, 3))
    row = parried.details["attacks"][0]
    assert row["defended"] and row["defence"] == "parry" and row["damage"] == 0
    assert not parried.foe_attacks[0].hit
    assert "parry succeeds" in RS.narration_brief(parried)
    # Dodge rolls Evading 8 (FIN 14 gives a base of 8): 15 fails and the blow lands.
    _, dodged = _foe_hits(_order(_state()), "dodge", dice=Scripted(5, 15, 4))
    assert (
        not dodged.details["attacks"][0]["defended"] and dodged.details["attacks"][0]["damage"] == 3
    )
    assert "dodge fails" in RS.narration_brief(dodged)


def test_the_pack_must_name_known_weapons_and_armor(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    for bad in (
        text.replace('weapon = "Sword"', 'weapon = "Spoon"'),
        text.replace('skill = "Blades"\ndamage = 8', 'skill = "Cooking"\ndamage = 8'),
        text.replace("value = 1", "value = 0"),
        text.replace(
            '{ text = "the weapon is damaged", effect = "damaged" }',
            '{ text = "x", effect = "boom" }',
        ),
    ):
        folder = tmp_path / "bad"
        folder.mkdir(exist_ok=True)
        (folder / "rules.toml").write_text(bad)
        with pytest.raises(RulesPackError):
            load_rules_pack(folder)
    assert load_rules_pack(SAMPLE).weapons["Greataxe"].requires == 14


def test_a_damaged_or_heavy_weapon_is_a_bane_on_the_parry_too() -> None:
    state = _order(_state())
    state["entities"]["pc"]["weapon_damaged"] = True
    # Parry Blades 12 with a bane keeps the higher of two dice: 3 and 19 fails.
    _, parried = _foe_hits(state, "parry", dice=Scripted(5, 3, 19, 4))
    assert not parried.details["attacks"][0]["defended"]
    state["entities"]["pc"]["weapon_damaged"] = False
    _, dodged = _foe_hits(state, "dodge", dice=Scripted(5, 3))  # a dodge has no weapon bane
    assert dodged.details["attacks"][0]["defended"]


def test_only_a_natural_1_stops_a_critical_hit() -> None:
    state = _order(_state())
    _, offered = _foe_hits(state, ask=True, dice=Scripted(1))
    assert "only a 1" in offered[0].hint
    _, parried = _foe_hits(_order(_state()), "parry", dice=Scripted(1, 3, 4, 4))
    assert not parried.details["attacks"][0]["defended"]  # 3 would stop a plain hit
    assert parried.details["attacks"][0]["damage"] == 8 - 1
    _, dragon = _foe_hits(_order(_state()), "parry", dice=Scripted(1, 1))
    assert dragon.details["attacks"][0]["defended"]


def test_a_foe_within_a_move_is_attacked_after_closing_in() -> None:
    state = _state()
    state["fight"] = fights.with_distance(state["fight"], "orc", 8)  # 10 m move, 2 m reach
    result = _attack(state, Scripted(5, 4, 3))
    moved = [d for d in result.deltas if d.target == FIGHT_TARGET]
    assert result.success and fights.distance(moved[0].value, "orc") == 0
    assert _hp_after(result) == 12 - 7


def test_a_dropped_weapon_can_be_picked_up_with_an_action() -> None:
    state = _state()
    assert not {b.id: b for b in RS.panel("pc", state).buttons}["pick_up"].enabled
    dropped = _attack(state, Scripted(20, 3))
    for delta in dropped.deltas:
        state["entities"]["pc"][delta.path] = delta.value
    buttons = {b.id: b for b in RS.panel("pc", state).buttons}
    assert buttons["pick_up"].enabled and buttons["attack"].enabled  # unarmed now
    picked = RS.resolve(RS.press("pc", "pick_up", None, state), state, Dice(1))
    assert [(d.path, d.value) for d in picked.deltas] == [
        ("weapon", "Sword"),
        ("dropped_weapon", None),
    ]
    with pytest.raises(IntentError):
        RS.resolve(Action("pick_up", "pc"), _state(), Dice(1))


def _two_orcs() -> dict:
    state = _order(_state())
    state["entities"]["orc2"] = {**state["entities"]["orc"], "name": "Orc Two"}
    state["scene"]["present"].append("orc2")
    state["fight"] = {
        **state["fight"],
        "fighters": [*state["fight"]["fighters"], "orc2"],
        "cards": {"pc": 3, "orc": 1, "orc2": 2},
    }
    return state


def test_a_parry_or_dodge_spends_the_action_so_only_one_per_round() -> None:
    action = Action("hold", "pc", foes=(Foe("orc"), Foe("orc2")))
    picks = _with_steps("parry", "step:0")
    # The orc could wait for orc two (D-049); the AI as GM has it attack.
    picks.details["targets"] = [{"foe": "orc", "target": "pc", "phase": "before"}]
    # Orc hits (5), parry succeeds (3); orc two hits (5): no reaction left.
    offered = RS.defence_choices(action, picks, _two_orcs(), Scripted(5, 3, 5), phase="before")
    # No reaction left: only Take it is offered (issue #619).
    assert [(c.id, c.enabled) for c in offered] == [("take", True)]
    both = RS.resolve_attacks(
        action,
        _with_steps("parry", "step:0", "dodge"),
        _two_orcs(),
        Scripted(5, 3, 5, 4),
        phase="before",
    )
    rows = both.details["attacks"]
    assert rows[0]["defended"] and not rows[1]["defended"] and rows[1]["damage"] == 3


def _moved(state: dict, action: bool = False) -> dict:
    """Wren has used all her movement this turn (and her action, with ``action``)."""
    turn = {"pc": "pc", "moved": 10, "action": action, "dash": False, "free": []}
    state["fight"] = {**state["fight"], "turn": turn}
    return state


def test_after_attacking_there_is_no_parry_or_dodge_left() -> None:
    action = Action("attack", "pc", {"target": "orc"}, foes=(Foe("orc"),))
    offered = RS.defence_choices(action, _with_picks(()), _order(_moved(_state())), Scripted(5))
    assert [c.id for c in offered] == ["take"]
    # With movement left the turn goes on (D-056): the orc doesn't strike yet.
    assert RS.defence_choices(action, _with_picks(()), _order(_state()), Scripted(5)) == []


def test_a_skipped_defence_pause_takes_the_blow() -> None:
    action = Action("hold", "pc", foes=(Foe("orc"),))
    skipped = Resolution(
        True, "", details={"picks": [{"choice": None, "option": None, "defence": True}]}
    )
    result = RS.resolve_attacks(action, skipped, _order(_state()), Scripted(5, 4))
    assert result.details["attacks"][0]["damage"] == 3


def test_closing_in_to_attack_moves_only_the_packs_meters() -> None:
    state = _state()
    state["fight"] = fights.with_distance(state["fight"], "orc", 12)  # a 10 m move leaves 2 m
    result = _attack(state, Scripted(5, 4, 3))
    moved = [d for d in result.deltas if d.target == FIGHT_TARGET]
    assert result.success and fights.distance(moved[0].value, "orc") == 2


def test_a_character_already_down_gets_no_defence_pause() -> None:
    state = _two_orcs()
    state["entities"]["pc"]["hp"] = 1
    action = Action("hold", "pc", foes=(Foe("orc"), Foe("orc2")))
    take = _with_picks(("take",))
    # Orc hits (5), the blow is taken (d2: 2, less 1 = 1): Wren is down. Orc two hits (5).
    offered = RS.defence_choices(action, take, state, Scripted(5, 2, 5), phase="before")
    assert offered == []
    result = RS.resolve_attacks(action, take, state, Scripted(5, 2, 5, 2), phase="before")
    rows = result.details["attacks"]
    assert [r["defence"] for r in rows] == [None, None] and not rows[1]["defended"]


def _two_foes(**second: object) -> dict:
    state = _state()
    fight = fights.join(None, ["pc", "orc", "imp"], ["pc"], Dice(1))
    state["fight"] = fight
    state["scene"]["present"] = ["pc", "orc", "imp"]
    state["entities"]["imp"] = {
        "kind": "character", "name": "Imp", "hp": 9, "max_hp": 9, "attack": 20, "damage": 2,
        **second,
    }  # fmt: skip
    return state


def test_a_critical_hit_can_trade_for_a_free_attack_on_another_foe() -> None:
    state = _two_foes()
    action = RS.press("pc", "attack", "orc", state)
    result = RS.resolve(action, state, Scripted(1, 4, 6, 3))
    extra = {c.id: c for c in RS.choices(action, result, state)}["crit_attack"]
    assert extra.enabled and [o[0] for o in extra.options] == ["imp"]
    done = RS.choose(action, result, Pick("crit_attack", "imp"), state, Scripted(5, 4, 3))
    free = done.details["free_attack"]
    assert free["hit"] and free["target"] == "Imp" and not done.details["crit"]
    assert _hp_after(done, "imp") == 9 - 7  # d8 4 + d4 3, no armor
    assert _hp_after(done) == 12 - 7 and done.details["attack"]["damage"] == 7  # not doubled
    assert RS.choices(action, done, state) == []  # no further critical pick
    missed = RS.choose(action, result, Pick("crit_attack", "imp"), state, Scripted(19))
    assert not missed.details["free_attack"]["hit"]
    assert not [d for d in missed.deltas if d.target == "imp" and d.path == "hp"]
    fumbled = RS.choose(action, result, Pick("crit_attack", "imp"), state, Scripted(20, 1))
    assert fumbled.details["free_attack"]["mishap"]
    assert "a mishap" in RS.narration_brief(fumbled)
    with pytest.raises(IntentError):
        RS.choose(action, result, Pick("crit_attack", "orc"), state, Scripted())


def test_shove_needs_a_strength_bonus_at_least_the_targets() -> None:
    state = _state(MIG=11)  # the same bonus die as Wren's
    action = RS.press("pc", "attack", "orc", state)
    result = RS.resolve(action, state, Scripted(5, 4, 3))
    assert "shove" in [c.id for c in RS.choices(action, result, state)]
    before = fights.distance(state["fight"], "orc")
    shoved = RS.choose(action, result, Pick("shove", "farther"), state, Scripted())
    fight = [d.value for d in shoved.deltas if d.target == FIGHT_TARGET][-1]
    assert fights.distance(fight, "orc") == before + 2 and shoved.details["shoved"] == "Orc"
    assert "shove" not in [c.id for c in RS.choices(action, shoved, state)]
    # A foe with no strength can't be shoved; a stronger one can't either.
    plain = _state()
    result = RS.resolve(action, plain, Scripted(5, 4, 3))
    assert "shove" not in [c.id for c in RS.choices(action, result, plain)]
    strong = _state(MIG=17)
    result = RS.resolve(action, strong, Scripted(5, 4, 3))
    assert "shove" not in [c.id for c in RS.choices(action, result, strong)]


def test_double_dice_ends_the_pause_as_continue_does_even_with_a_shove_open() -> None:
    state = _state(MIG=11, hp=20, max_hp=20)
    action = RS.press("pc", "attack", "orc", state)
    result = RS.resolve(action, state, Scripted(1, 4, 6, 3))  # a critical hit, the orc stands
    offered = [c.id for c in RS.choices(action, result, state)]
    assert offered[0] == "crit_damage" and "shove" in offered
    # The default button stands in for Continue (D-163): no second pause offers Shove again.
    double = RS.choose(action, result, Pick("crit_damage"), state, Scripted())
    assert RS.choices(action, double, state) == []


def test_a_turn_that_is_over_leaves_no_parry_or_dodge_even_after_a_move_or_a_hold() -> None:
    for kind in ("hold", "move"):
        action = Action(kind, "pc", foes=(Foe("orc"),))
        state = _order(_moved(_state(), action=True))
        offered = RS.defence_choices(action, _with_picks(()), state, Scripted(5))
        assert [c.id for c in offered] == ["take"], kind


def test_find_weak_spot_needs_a_piercing_weapon_and_ignores_armor_at_a_bane() -> None:
    state = _state(armor="Plate")
    action = Action("attack", "pc", {"target": "orc", "weak_spot": True})
    with pytest.raises(IntentError, match="piercing"):
        RS.resolve(action, state, Dice(1))
    state["entities"]["pc"]["weapon"] = "Spear"
    # Blades 12 with a bane keeps the higher of 5 and 9: a hit. d8 4 and d4 3, no armor taken.
    result = RS.resolve(action, state, Scripted(5, 9, 4, 3))
    assert ["Bane", "Weak spot"] in result.details["slip"]
    assert result.details["attack"]["damage"] == 7 and _hp_after(result) == 12 - 7
    assert "weak spot" in RS.narration_brief(result)
    plain = RS.resolve(Action("attack", "pc", {"target": "orc"}), state, Scripted(5, 4, 3))
    assert plain.details["attack"]["damage"] == 7 - 3  # Plate takes 3 off an ordinary blow
    missed = RS.resolve(action, state, Scripted(5, 15))
    assert not missed.success


def test_a_toppling_weapon_gives_a_boon_to_topple() -> None:
    state = _state()
    state["entities"]["pc"]["weapon"] = "Club"
    result = RS.resolve(
        Action("attack", "pc", {"target": "orc", "topple": True}), state, Scripted(15, 4, 19)
    )
    assert ["Boon", "Toppling weapon"] in result.details["slip"]
    assert result.details["topple"]  # the boon keeps the lower of 15 and 4
    state["entities"]["pc"]["weapon"] = "Sword"
    result = RS.resolve(
        Action("attack", "pc", {"target": "orc", "topple": True}), state, Scripted(15, 19)
    )
    assert ["Boon", "Toppling weapon"] not in result.details["slip"]


def test_a_dragon_on_a_parry_counterattacks_unless_the_foe_rolled_one_too() -> None:
    state = _order(_state())
    # The orc hits (5); the parry rolls a 1; the counter is a d8 (4) and a d4 (3).
    _, result = _foe_hits(state, "parry", dice=Scripted(5, 1, 4, 3))
    row = result.details["attacks"][0]
    assert row["defended"] and row["counter"] == 7
    assert _hp_after(result, "orc") == 12 - 7
    assert "counterattacks" in RS.narration_brief(result)
    plain = _foe_hits(_order(_state()), "parry", dice=Scripted(5, 3))[1]
    assert plain.details["attacks"][0]["counter"] is None  # a plain success
    both = _foe_hits(_order(_state()), "parry", dice=Scripted(1, 1, 4, 4))[1]
    assert both.details["attacks"][0]["counter"] is None  # a critical hit: only a 1 parries it
    dodge = _foe_hits(_order(_state()), "dodge", dice=Scripted(5, 1, 4, 3))[1]
    assert dodge.details["attacks"][0]["counter"] is None  # only a parry counterattacks


def replace_details(resolution: Resolution, **more: object) -> Resolution:
    return Resolution(
        resolution.success,
        resolution.summary,
        resolution.deltas,
        {**resolution.details, **more},
    )


def test_a_failed_attack_can_be_pushed_for_one_new_try() -> None:
    state = _state()
    action = Action("attack", "pc", {"target": "orc"})
    missed = RS.resolve(action, state, Scripted(15))  # Blades 12: a miss
    (push,) = RS.choices(action, missed, state)
    assert push.id == "push" and "worn" in dict(push.options)
    pushed = RS.choose(
        action, missed, Pick("push", "worn", "one more try"), state, Scripted(5, 4, 3)
    )
    assert pushed.success and pushed.details["attack"]["damage"] == 7
    assert pushed.details["pushed"]["condition"] == "worn" and _hp_after(pushed) == 12 - 7
    assert any(d.path == "conditions" and d.value == "worn" for d in pushed.deltas)
    assert RS.choices(action, pushed, state) == []  # only one push
    earlier = replace_details(missed, attacks=[{"attacker": "x"}], harm=[{"name": "Wren"}])
    kept = RS.choose(action, earlier, Pick("push", "worn", "z"), state, Scripted(5, 4, 3))
    assert kept.details["attacks"] == [{"attacker": "x"}] and kept.details["harm"] == [
        {"name": "Wren"}
    ]
    brief = RS.narration_brief(pushed)
    assert "first try failed" in brief and "one more try" in brief and "worn" in brief
    again = RS.choose(action, missed, Pick("push", "worn", "x"), state, Scripted(16))
    assert not again.success and RS.choices(action, again, state) == []
    with pytest.raises(IntentError):
        RS.choose(action, missed, Pick("push", "nonsense", "x"), state, Scripted(5))


def test_a_hit_or_a_natural_20_offers_no_push() -> None:
    state = _state()
    action = Action("attack", "pc", {"target": "orc"})
    hit = RS.resolve(action, state, Scripted(5, 4, 3))
    assert "push" not in [c.id for c in RS.choices(action, hit, state)]
    demon = RS.resolve(action, state, Scripted(20, 1))
    assert RS.choices(action, demon, state) == []


def test_a_failed_topple_can_be_pushed_but_keeps_the_foes_roll() -> None:
    state = _state()
    action = Action("attack", "pc", {"target": "orc", "topple": True})
    # Blades 12: a 15 fails; the foe's Evade roll of 3 succeeds.
    lost = RS.resolve(action, state, Scripted(15, 3))
    assert not lost.success
    (push,) = RS.choices(action, lost, state)
    # Only the player's dice are rolled again: 4 beats nothing against the foe's 3.
    still = RS.choose(action, lost, Pick("push", "worn", "again"), state, Scripted(4, 18))
    assert not still.success and still.details["pushed"]["condition"] == "worn"
    assert RS.choices(action, still, state) == []
    won = RS.choose(action, lost, Pick("push", "worn", "again"), state, Scripted(2))
    assert won.success and any(d.target == FIGHT_TARGET for d in won.deltas)


def test_a_topple_the_player_rolled_well_but_lost_cannot_be_pushed() -> None:
    state = _state()
    action = Action("attack", "pc", {"target": "orc", "topple": True})
    lost = RS.resolve(action, state, Scripted(4, 3))  # 4 succeeds but the foe's 3 is better
    assert not lost.success and RS.choices(action, lost, state) == []


def test_the_pushed_condition_is_a_bane_on_a_later_critical_extra_attack() -> None:
    state = _two_foes()
    action = Action("attack", "pc", {"target": "orc"})
    missed = RS.resolve(action, state, Scripted(15))
    # The push re-roll: a natural 1 (a critical hit), a d8, a d4 and the doubled d8.
    pushed = RS.choose(action, missed, Pick("push", "worn", "z"), state, Scripted(1, 4, 6, 3))
    assert pushed.details["crit"]
    # Worn (MIG) is a bane on Blades (MIG): two d20 are rolled for the extra attack (3, 19: a miss).
    extra = RS.choose(action, pushed, Pick("crit_attack", "imp"), state, Scripted(3, 19))
    assert not extra.details["free_attack"]["hit"]


def test_a_good_parry_or_dodge_lets_the_player_move_up_to_two_or_four_metres() -> None:
    def pause(*picks: str, distance: int = 2, defence: str = "parry", dice=None):
        state = _order(_state())
        state["fight"] = fights.with_distance(state["fight"], "orc", distance)
        action = Action("hold", "pc", foes=(Foe("orc"),))
        base = _with_steps(*picks)
        dice = dice or Scripted(5, 3)
        return action, state, base, RS.defence_choices(action, base, state, dice, phase="before")

    # The orc hits (5); the parry succeeds (3): a move is offered, 4 m either way for a parry.
    _, _, _, offered = pause("parry")
    (move,) = offered
    assert move.id == "step" and [v for v, _ in move.options] == ["-2", "0", "2", "4"]
    assert "(4 m apart)" in dict(move.options)["2"]
    _, _, _, offered = pause("dodge", dice=Scripted(5, 3))
    assert [v for v, _ in offered[0].options] == ["-2", "0", "2"]  # a dodge: 2 m
    # A failed parry offers no move.
    _, _, _, offered = pause("parry", dice=Scripted(5, 15))
    assert offered == [] or offered[0].id != "step"
    # The pick moves the orc's distance; a skipped pick means none.
    action, state, base, _ = pause("parry", "step:2")
    result = RS.resolve_attacks(action, base, state, Scripted(5, 3), phase="before")
    fight = [d.value for d in result.deltas if d.target == FIGHT_TARGET][-1]
    assert fights.distance(fight, "orc") == 4 and result.details["attacks"][0]["step"] == 2
    skipped = _with_steps("parry")
    skipped.details["picks"].append(
        {"choice": None, "option": None, "asked": ["step"], "defence": True, "phase": "before"}
    )
    result = RS.resolve_attacks(action, skipped, state, Scripted(5, 3), phase="before")
    fight = [d.value for d in result.deltas if d.target == FIGHT_TARGET][-1]
    assert fights.distance(fight, "orc") == 2 and "step" in result.details["attacks"][0]


# The dice panel's cards (D-065)


def test_a_player_hit_shows_the_roll_the_target_number_the_damage_and_hp() -> None:
    # Wren: Blades 12 with a broadsword; rolls 5, the d8 gives 4, the d4 bonus 3; Leather 1.
    (card,) = RS.roll_cards(_attack(_state(armor="Leather"), Scripted(5, 4, 3)))
    assert (card.title, card.outcome, card.good) == ("Wren → Orc", "Hit", True)
    assert card.parts[0] == CardPart("Blades roll", "5", (("d20", "5"),))
    assert card.versus == CardVersus("5", "12", "made it by 7", True)
    damage = card.parts[-1]
    assert damage.label == "Damage" and damage.total.startswith("6")
    assert ("Damage bonus", "+3") in damage.lines and ("Armor", "-1") in damage.lines
    assert card.health == (CardHealth("Orc", 12, 6, 12),)


def test_a_miss_and_a_boon_show_every_die_and_which_was_kept() -> None:
    (card,) = RS.roll_cards(_attack(_state(), Scripted(15)))
    assert (card.outcome, card.good, card.health) == ("Miss", False, ())
    assert card.versus is not None and card.versus.margin == "missed by 3"
    result = _attack(_state(), Scripted(17, 15))
    result.details.update(roll=15, dice=[17, 15], boons=["Orc is prone"])
    lines = RS.roll_cards(result)[0].parts[0].lines
    assert lines[0] == ("2 d20s rolled", "17, 15") and ("Boon", "Orc is prone") in lines
    assert lines[-1] == ("Kept the lowest", "15")
    result.details.update(roll=17, boons=[], banes=["Orc is far"])
    assert RS.roll_cards(result)[0].parts[0].lines[-1] == ("Kept the highest", "17")


def test_the_players_own_cards_name_their_dice_and_a_foes_do_not() -> None:
    """D-155: the d20 and each damage die as they landed; an old save shows the kept d20."""
    result = _attack(_state(armor="Leather"), Scripted(5, 4, 3))
    (card,) = RS.roll_cards(result)
    assert card.dice == (CardDie(20, 5), CardDie(8, 4), CardDie(4, 3))
    del result.details["damage_dice"]
    assert RS.roll_cards(result)[0].dice == (CardDie(20, 5),)
    result.details.update(dice=[17, 5, "junk"], damage_dice=[[8, 4], "junk", [6]])
    assert RS.roll_cards(result)[0].dice == (CardDie(20, 17), CardDie(20, 5), CardDie(8, 4))
    (miss,) = RS.roll_cards(_attack(_state(), Scripted(15)))
    assert miss.dice == (CardDie(20, 15),)
    _, taken = _foe_hits(_order(_state()), "take")
    assert RS.roll_cards(taken)[0].dice == ()


def test_a_foe_attack_shows_the_defence_roll_and_the_hp_it_cost() -> None:
    _, taken = _foe_hits(_order(_state()), "take")
    (card,) = RS.roll_cards(taken)
    assert (card.title, card.outcome) == ("Orc → Wren", "Hit")
    assert card.versus == CardVersus("5", "20", "made it by 15", True)
    hp = taken.details["attacks"][0]["hp_before"]
    assert card.health == (CardHealth("Wren", hp, hp - 3, card.health[0].most),)
    _, parried = _foe_hits(_order(_state()), "parry", dice=Scripted(5, 3))
    (card,) = RS.roll_cards(parried)
    assert card.outcome == "Stopped" and card.parts[1].label == "Wren's parry"
    assert "Wren stops the blow with a parry." in card.notes


def test_a_test_card_names_the_skill_and_the_margin() -> None:
    state = _state()
    del state["fight"]
    action = Action("test", "pc", {"skill": "Climbing"})
    (card,) = RS.roll_cards(RS.resolve(action, state, Scripted(1)))
    assert (card.title, card.outcome, card.good) == ("Climbing", "Success", True)
    assert card.versus is not None and card.versus.margin == "natural 1, a special success"


def test_an_old_save_without_the_new_facts_still_gets_cards() -> None:
    old = Resolution(
        True,
        "",
        details={
            "roll": 4,
            "attack": {"name": "Wren", "target": "Orc", "hit": True, "damage": 2},
            "attacks": [{"name": "Orc", "hit": False, "damage": 0}, "junk"],
            "defender": "Wren",
            "harm": [{"name": "Orc"}],
        },
    )
    own, foe = RS.roll_cards(old)
    assert own.versus is None and own.health == () and foe.title == "Orc → Wren"
    assert RS.roll_cards(Resolution(True, "", details={"attacks": "junk", "roll": "x"})) == []


def test_foe_attack_cards_come_after_the_players_own() -> None:
    own = _attack(_state(), Scripted(5, 4, 3))
    _, taken = _foe_hits(_order(_state()), "take")
    taken.details["attacks"][0]["phase"] = "after"
    both = Resolution(True, "", details={**taken.details, **own.details})
    assert [c.title for c in RS.roll_cards(both)] == ["Wren → Orc", "Orc → Wren"]


def test_foes_who_acted_first_have_their_cards_first() -> None:
    own = _attack(_state(), Scripted(5, 4, 3))
    _, taken = _foe_hits(_order(_state()), "take")
    assert taken.details["attacks"][0]["phase"] == "before"
    both = Resolution(True, "", details={**taken.details, **own.details})
    assert [c.title for c in RS.roll_cards(both)] == ["Orc → Wren", "Wren → Orc"]


def test_resistance_shows_in_the_damage_lines() -> None:
    (card,) = RS.roll_cards(_attack(_state(resist=["slash"]), Scripted(5, 4, 3)))
    assert card.parts[-1].total.startswith("4")
    assert ("Resistance or immunity", "-3") in card.parts[-1].lines

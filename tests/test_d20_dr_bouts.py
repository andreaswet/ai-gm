"""Class features that read how a fight has gone in d20_dr (D-360, issue #1159)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.ruleset import ALLY, Action, CardPart, Foe
from aigm.rulesets.d20_dr import D20DR, bouts, with_rules_pack, worn

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"


class Script(Dice):
    """Dice that show the given numbers in order, then fall back to seeded rolls."""

    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if self.values:
            return tuple(self.values.pop(0) for _ in range(count))
        return super().roll(count, sides, label)


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, *others: str, fight: dict | None = None, **pc: object) -> dict:
    """The hero against one foe and ``others``, in a fight in its second round."""
    hero = {"kind": "character", **rs.new_character({"name": "Hero"}), "hp": 9, "max_hp": 9, **pc}
    foe = {"kind": "character", "name": "Foe", "hp": 30, "max_hp": 30, "armor": 0}
    entities = {"pc": hero, **{e: {**foe, "name": e.title()} for e in ("foe", *others)}}
    now = {"round": 2, "first": "pcs", "foes": ["foe", *others], **(fight or {})}
    scene = {"location": "here", "present": list(entities)}
    return {"entities": entities, "party": ["pc"], "scene": scene, "turn": 1, "fight": now}


def _attack(rs: D20DR, state: dict, *dice: int, target: str = "foe"):
    return rs.resolve(Action("attack", "pc", {"target": target}), state, Script(*dice))


def _do(state: dict, result):
    """Put what a resolution changed in the state, as the turn does."""
    for d in result.deltas:
        if d.target == "@fight":
            state["fight"] = d.value
        elif not d.target.startswith("@"):
            who, (path, *more) = state["entities"][d.target], d.path.split(".", 1)
            if more:
                who[path] = {**who[path], more[0]: d.value}
            elif d.op == "remove":
                who.pop(path)
            else:
                who[path] = d.value
    return result


def test_a_lower_number_is_a_critical_hit_both_ways(rs):
    state = _state(rs, "other", weapon="Club", features=["sharp temper"], agility=-9)
    result = _attack(rs, state, 19, 3)
    assert result.player_attack.damage == 6
    assert "critical" in result.summary
    assert ("Critical", "×2") in rs.roll_cards(result)[0].parts[1].lines
    plain = _state(rs, "other", weapon="Club")
    assert _attack(rs, plain, 19, 3).player_attack.damage == 3
    # Defending, the same number gives the free attack of a natural 20.
    action = Action("test", "pc", {}, (Foe("foe"), Foe("other")))
    struck = rs.resolve_attacks(action, None, state, Script(19))
    assert "strikes back" in " ".join(struck.details["notes"])
    after = rs.resolve_attacks(action, None, plain, Script(19))
    assert "strikes back" not in " ".join(after.details.get("notes", []))


def test_the_chance_shown_counts_a_lower_critical_number(rs):
    state = _state(rs, weapon="Club", features=["sharp temper"], strength=-3)
    state["entities"]["foe"]["dr_to_hit"] = 30
    assert rs.hit_chance("pc", "attack", "foe", state).percent == 10


def test_a_duel_adds_damage_only_one_against_one(rs):
    alone = _state(rs, weapon="Club", features=["sharp temper"])
    result = _attack(rs, alone, 15, 3)
    assert result.player_attack.damage == 4
    (card,) = rs.roll_cards(result)
    assert card.parts[1] == CardPart("Damage", "4", (("d4", "3"), ("sharp temper", "+1")))
    two = _state(rs, "other", weapon="Club", features=["sharp temper"])
    assert _attack(rs, two, 15, 3).player_attack.damage == 3
    two["entities"]["other"]["hp"] = 0
    assert _attack(rs, two, 15, 3).player_attack.damage == 4
    helped = _state(rs, weapon="Club", features=["sharp temper"])
    helped["entities"]["mate"] = {"kind": "character", "name": "Mate", "hp": 5, ALLY: True}
    assert _attack(rs, helped, 15, 3).player_attack.damage == 3


def test_a_foe_an_ally_struck_is_easier_to_hit_for_one_turn(rs):
    state = _state(rs, weapon="Club", features=["jackal"])
    assert _attack(rs, state, 15, 1).details["test"]["dr"] == 12
    state["entities"]["mate"] = {"kind": "character", "name": "Mate", "hp": 5, ALLY: True}
    action = Action("attack", "pc", {"target": "foe"}, (Foe("foe"),))
    done = _do(state, rs.resolve(action, state, Script(15, 1)))
    _do(state, rs.resolve_attacks(action, done, state, Dice(3)))
    assert state["fight"]["round"] == 3
    again = _attack(rs, state, 15, 1)
    assert again.details["test"]["dr"] == 10 and ["jackal", "DR -2"] in again.details["slip"]
    assert ("jackal", "DR −2") in rs.roll_cards(again)[0].parts[0].lines
    hero = {**state["entities"]["pc"], "name": "Second", "features": []}
    state["entities"]["second"], state["party"] = hero, ["pc", "second"]
    _do(state, _attack(rs, state, 15, 1))
    assert _attack(rs, state, 15, 1).details["test"]["dr"] == 12  # made use of already
    second = Action("attack", "second", {"target": "foe"})
    _do(state, rs.resolve(second, state, Script(5)))  # a miss is a blow as well
    state["fight"]["round"] += 1
    assert _attack(rs, state, 15, 1).details["test"]["dr"] == 10
    state["fight"]["round"] += 3
    assert _attack(rs, state, 15, 1).details["test"]["dr"] == 12


def test_a_free_attack_in_defence_uses_up_an_allys_blow(rs):
    helped = {"set_on": {"foe": {"mate": {"round": 2, "seen": []}}}, "first": "foes"}
    state = _state(rs, weapon="Club", features=["jackal"], fight=helped)
    assert _attack(rs, state, 15, 1).details["test"]["dr"] == 10
    wait = Action("test", "pc", {}, (Foe("foe"),))
    _do(state, rs.resolve_attacks(wait, None, state, Script(20, 11, 3), "before"))
    assert state["entities"]["foe"]["hp"] == 27  # 11 is a hit at DR 10 only
    assert _attack(rs, state, 15, 1).details["test"]["dr"] == 12


def test_a_mark_shot_at_before_is_easier_and_later_hurts_more(rs):
    state = _state(rs, "other", weapon="Throwing stars", features=["patient shot"])
    first = _do(state, _attack(rs, state, 2))
    assert first.details["test"]["dr"] == 12
    assert _attack(rs, state, 10, 1).details["test"]["dr"] == 8  # a miss counts as well
    assert _attack(rs, state, 10, 1, target="other").details["test"]["dr"] == 12
    assert _attack(rs, state, 10, 1).player_attack.damage == 1
    state["entities"]["pc"]["features"] = ["patient shot"] * 2
    twice = _attack(rs, state, 10, 1, 4)
    assert twice.details["test"]["dr"] == 8 and twice.player_attack.damage == 5


@pytest.mark.parametrize("phase", ["before", "after"])
def test_a_free_shot_in_defence_counts_as_a_shot_too(rs, phase):
    first = {"first": "foes" if phase == "before" else "pcs"}
    state = _state(rs, weapon="Throwing stars", features=["patient shot"], fight=first)
    wait = Action("test", "pc", {}, (Foe("foe"),))
    _do(state, rs.resolve_attacks(wait, None, state, Script(20, 2), phase))
    assert state["entities"]["foe"]["hp"] == 30  # it missed
    assert _attack(rs, state, 10, 1).details["test"]["dr"] == 8


def test_each_foe_brought_down_adds_damage_until_it_goes_quiet(rs):
    state = _state(rs, "other", "third", weapon="Club", features=["red mist"])
    for eid in ("foe", "other"):
        state["entities"][eid]["hp"] = 1
        _do(state, _attack(rs, state, 15, 1, target=eid))
    assert _attack(rs, state, 15, 1, target="third").player_attack.damage == 5
    state["fight"]["round"] += bouts.QUIET
    assert _attack(rs, state, 15, 1, target="third").player_attack.damage == 5
    state["fight"]["round"] += 1
    assert _attack(rs, state, 15, 1, target="third").player_attack.damage == 1


def test_a_foe_brought_down_by_magic_counts_too(rs):
    state = _state(rs, "other", weapon="Club", features=["red mist"], spirit=3)
    state["entities"]["foe"]["hp"] = 1
    state["entities"]["pc"].update({"class": "hexer", "_spells": {"Bone bolt": 1}})
    cast = Action("cast_spell", "pc", {"spell": "Bone bolt", "targets": ["foe"]})
    done = _do(state, rs.resolve(cast, state, Script(6, 15, 4, 4)))
    assert state["entities"]["foe"]["hp"] == 0
    _do(state, rs.resolve_attacks(cast, done, state, Dice(6)))
    assert _attack(rs, state, 15, 1, target="other").player_attack.damage == 3


def test_only_the_first_of_two_attacks_uses_an_allys_blow(rs):
    helped = {"set_on": {"foe": {"mate": {"round": 2, "seen": []}}}}
    skills, second = ["jackal", "two clubs"], {"Club": 1}
    state = _state(rs, weapon="Club", items=second, features=skills, fight=helped)
    result = _attack(rs, state, 5, 11)
    assert result.details["test"]["dr"] == 10
    assert result.details["more"] == ["Next attack: d20 11 +0 vs DR 12, miss."]


def test_harmful_magic_sets_an_ally_on_too(rs):
    state = _state(rs, weapon="Club", features=["jackal"])
    mage = {**state["entities"]["pc"], "name": "Mage", "features": [], "spirit": 3}
    state["entities"]["mage"] = {**mage, "class": "hexer", "_spells": {"Bone bolt": 1}}
    state["party"] = ["pc", "mage"]
    cast = Action("cast_spell", "mage", {"spell": "Bone bolt", "targets": ["foe"]})
    done = _do(state, rs.resolve(cast, state, Script(6, 15, 4, 4)))
    _do(state, rs.resolve_attacks(cast, done, state, Dice(6)))
    assert _attack(rs, state, 15, 1).details["test"]["dr"] == 10


def test_one_shot_loads_one_gun(rs):
    gun = "Hand cannon"
    state = _state(rs, weapon=gun, items={gun: 2, "shot": 2}, features=["gun belt"], loaded=[gun])
    reload = Action("reload", "pc", {})
    assert _do(state, rs.resolve(reload, state, Script())).success
    refused = rs.resolve(reload, state, Script())
    assert not refused.success and "no shot left" in refused.summary
    button = next(b for b in rs.panel("pc", state).buttons if b.id == "reload")
    assert not button.enabled


def test_a_foe_brought_down_twice_over_counts_once():
    fight = bouts.killed({"round": 1}, "pc", "foe")
    assert bouts.killed(fight, "pc", "foe") == fight


def test_iron_fists_hit_harder_and_never_fumble(rs):
    state = _state(rs, "other", features=["iron fists"], luck=1)
    assert _attack(rs, state, 15, 3, 4).player_attack.damage == 7
    miss = _attack(rs, state, 1)
    assert "fumble" not in miss.summary and not miss.success
    options = {o for c in rs.choices(Action("attack", "pc", {}), miss, state) for o, _ in c.options}
    assert options == {"reroll", "dr"}
    state["entities"]["pc"]["weapon"] = "Club"
    assert "fumble" in _attack(rs, state, 1).summary


def test_a_thick_hide_counts_as_armor_and_never_adds_to_it(rs):
    foe = Action("test", "pc", {}, (Foe("foe"),))

    def soaked(**pc: object) -> list[int]:
        state = _state(rs, features=["thick hide"], agility=-9, **pc)
        dice = Dice(6)
        rs.resolve_attacks(foe, None, state, dice)
        return [r.sides for r in dice.log if r.label == "Hero armor"]

    assert soaked() == [2]
    assert soaked(armor=2) == [4]


def test_foes_close_by_lose_heart_sooner(rs):
    def fled(*features: str) -> bool:
        state = _state(rs, weapon="Club", features=list(features))
        state["entities"]["foe"].update({"hp": 5, "morale": 7})
        action = Action("attack", "pc", {"target": "foe"}, (Foe("foe"),))
        done = _do(state, rs.resolve(action, state, Script(2)))
        after = rs.resolve_attacks(action, done, state, Script(3, 3, 1))  # 2d6 is 6, then flees
        return any(d.path == "fled" and d.value is True for d in after.deltas)

    assert not fled()
    assert fled("foul look")


def test_a_club_in_each_hand_strikes_twice_and_the_second_is_sure(rs):
    state = _state(rs, weapon="Club", items={"Club": 1}, features=["two clubs"])
    result = _attack(rs, state, 15, 1, 4)
    assert result.player_attack.damage == 5
    assert result.details["more"] == ["Next attack: sure to land, hit for 4."]
    missed = _attack(rs, state, 5, 15, 4)
    assert missed.details["more"] == ["Next attack: d20 15 +0 vs DR 12, hit for 4."]
    state["entities"]["pc"]["items"] = {}
    assert not _attack(rs, state, 15, 1).details["more"]


def test_several_guns_are_loaded_one_by_one_and_fired_in_one_turn(rs):
    gun = "Hand cannon"
    state = _state(rs, weapon=gun, items={gun: 2, "shot": 5}, features=["gun belt"], loaded=[gun])

    labels = [b.label for b in rs.panel("pc", state).buttons if b.id == "reload"]
    assert labels == ["Reload another"]
    for _ in range(2):
        assert _do(state, rs.resolve(Action("reload", "pc", {}), state, Dice(1))).success
    assert worn.spares(state["entities"]["pc"], gun) == (2, 0)
    assert not rs.resolve(Action("reload", "pc", {}), state, Dice(1)).success
    assert "reload" not in [b.id for b in rs.panel("pc", state).buttons]
    fired = _do(state, _attack(rs, state, 15, 1, 1, 15, 1, 1, 15, 1, 1))
    assert len(fired.details["more"]) == 2 and fired.player_attack.damage == 6
    hero = state["entities"]["pc"]
    assert hero["loaded"] == [] and worn.spares(hero, gun) == (0, 2)
    assert hero["items"]["shot"] == 2


def test_a_luck_spend_plays_the_same_attacks_again(rs):
    state = _state(rs, weapon="Club", items={"Club": 1}, features=["two clubs"], luck=2)
    action = Action("attack", "pc", {"target": "foe"})
    dice = Dice(4)
    first = rs.resolve(action, state, dice)
    assert first == rs.resolve(action, state, Dice(4))


@pytest.mark.parametrize(
    "line", ["crit_from = 21", 'morale = "low"', "armor = 4", 'unarmed = "many"']
)
def test_a_feature_with_a_number_that_cannot_be_is_refused(rs, line, tmp_path):
    import shutil

    from aigm.ruleset import RulesPackError

    folder = tmp_path / "rules"
    shutil.copytree(SAMPLE, folder)
    text = (folder / "rules.toml").read_text()
    (folder / "rules.toml").write_text(text.replace("crit_from = 19", line))
    with pytest.raises(RulesPackError):
        with_rules_pack(folder)

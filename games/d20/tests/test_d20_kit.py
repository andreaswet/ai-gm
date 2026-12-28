"""Special arrows, oils, fittings and refitting armor (D-140, issue #600). Made-up items on
the sample pack."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20, _Changes, kit, lasting
from aigm_d20 import fight as fights
from aigm_d20.pack import load_rules_pack

from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, StateDelta

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
EXTRA = """
[items.Quiver]
[items."Bolt case"]
holds = 2
[items."Stone quiver"]
ammo = "Quiver"
armor_plus = 1
[items."Awl bolt"]
ammo = "Quiver"
shot = { holder = "Bolt case", features = ["penetrating"] }
[items."Pin bolt"]
ammo = "Quiver"
shot = { holder = "Bolt case", hit = 1, harm = -1 }
[items."Torch bolt"]
ammo = "Quiver"
shot = { holder = "Bolt case", type = "fire", hit = -1, lit = true }
[items."Knob bolt"]
ammo = "Quiver"
shot = { holder = "Bolt case", type = "blunt", stun = true }
[items."Barb bolt"]
ammo = "Quiver"
shot = { holder = "Bolt case", barbed = true }
[items."Salamander grease"]
oil = { armor = 5, against = "fire" }
[items."Lacquer"]
oil = { armor = 1, nonmetal = true }
[items."Otter fat"]
oil = { clears = "Sneaking" }
[items."Pitch"]
oil = { weapon = "fire", rounds = [1, 6] }
[items."Boss spike"]
fitting = { on = "shield", requires = 1, damage = 1 }
[items."Wrist chain"]
fitting = { on = "weapon", chain = true }
"""


class Scripted(Dice):
    """Dice that roll the given results in order, then 2s."""

    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        rolled = tuple(self._results.pop(0) if self._results else 2 for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


@pytest.fixture(scope="module")
def rules(tmp_path_factory: pytest.TempPathFactory) -> D20:
    folder = tmp_path_factory.mktemp("pack")
    text = (SAMPLE / "rules.toml").read_text().replace("[gear]\n", "[gear]\nrefit = true\n", 1)
    text = text.replace("[combat]\n", '[combat]\ncrafting_skill = "Mending"\n', 1)
    (folder / "rules.toml").write_text(text + EXTRA)
    return D20(load_rules_pack(folder))


def _state(rules: D20, weapon: str = "Crossbow", **pc: object) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    foe = {"kind": "character", "name": "Orc", "hp": 12, "max_hp": 12, "attack": 20, "damage": 4}
    me = {"kind": "character", **rules.new_character({"name": "Wren"}), "weapon": weapon}
    me.update(skills={**me["skills"], "Slings": 18, "Blades": 18}, **pc)
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "party": ["pc"],
        "fight": {**fights.with_distance(fight, "orc", 6), "cards": {"pc": 1, "orc": 2}},
        "entities": {"pc": me, "orc": foe},
    }


def _shoot(rules: D20, state: dict, dice: Dice, **params: object):
    return rules.resolve(Action("attack", "pc", {"target": "orc", **params}), state, dice)


def _items(result) -> dict:
    return next(d.value for d in reversed(result.deltas) if d.path == "items")


def test_a_special_shot_has_its_features_and_is_used_up(rules: D20) -> None:
    state = _state(rules, items={"Quiver": 1, "Bolt case": 1, "Awl bolt": 2})
    state["entities"]["orc"]["armor"] = "Plate"
    result = _shoot(rules, state, Scripted(3), ammo="Awl bolt")
    assert result.details["shot"] == "Awl bolt"
    assert _items(result)["Awl bolt"] == 1
    awl = kit.shot_weapon(rules.pack.weapons["Crossbow"], rules.pack.items["Awl bolt"].shot, 0)
    assert rules._armor_against({"armor": "Plate"}, "pierce", awl, 0, 1) == 1  # halved
    plain = _shoot(rules, state, Scripted(3))
    assert "shot" not in plain.details  # plain ammo is not counted


def test_a_balanced_shot_aids_the_aim_but_not_the_damage(rules: D20) -> None:
    state = _state(rules, items={"Quiver": 1, "Bolt case": 1, "Pin bolt": 1})
    result = _shoot(rules, state, Scripted(3), ammo="Pin bolt")
    assert "Pin bolt" in result.details["boons"]
    pin = kit.shot_weapon(rules.pack.weapons["Crossbow"], rules.pack.items["Pin bolt"].shot, 0)
    assert pin.damage_boon == -1
    assert "Awl bolt" not in _items(result) and "Pin bolt" not in _items(result)


def test_special_shots_need_their_holder_and_room_in_it(rules: D20) -> None:
    state = _state(rules, items={"Quiver": 1, "Awl bolt": 1})
    with pytest.raises(IntentError, match="Bolt case"):
        _shoot(rules, state, Scripted(3), ammo="Awl bolt")
    assert kit.overfull(rules, {"Bolt case": 1, "Awl bolt": 3}) == "Bolt case holds only 2 of them"
    assert kit.overfull(rules, {"Bolt case": 2, "Awl bolt": 3}) is None


def test_special_shots_past_the_holders_room_are_packed_away_not_a_block(rules: D20) -> None:
    # Issue #621: one Bolt case (holds 2) and 3 Awl bolts still shoots.
    state = _state(rules, items={"Quiver": 1, "Bolt case": 1, "Awl bolt": 3})
    result = _shoot(rules, state, Scripted(3), ammo="Awl bolt")
    assert result.details["shot"] == "Awl bolt" and _items(result)["Awl bolt"] == 2


def test_the_last_special_shots_are_used_when_no_plain_ammo_is_left(rules: D20) -> None:
    state = _state(rules, items={"Bolt case": 1, "Awl bolt": 1})
    result = _shoot(rules, state, Scripted(3))
    assert result.details["shot"] == "Awl bolt" and "Awl bolt" not in _items(result)


def test_a_fire_shot_must_be_lit_and_burns(rules: D20) -> None:
    state = _state(rules, items={"Quiver": 1, "Bolt case": 1, "Torch bolt": 1})
    with pytest.raises(IntentError, match="fire at hand"):
        _shoot(rules, state, Scripted(3), ammo="Torch bolt")
    result = _shoot(rules, state, Scripted(3), ammo="Torch bolt", fire_near=True)
    assert result.details["damage_type"] == "fire"
    assert "Torch bolt" in result.details["banes"]


def test_a_stunning_shot_costs_the_target_an_action_not_hp(rules: D20) -> None:
    state = _state(rules, items={"Quiver": 1, "Bolt case": 1, "Knob bolt": 1})
    # hit 3; crossbow 2d5 -> 5, 5; stun roll 1 against 10; the orc's roll 20 fails
    result = _shoot(rules, state, Scripted(3, 5, 5, 1, 20), ammo="Knob bolt")
    assert StateDelta("set", "orc", "hp", 12) in result.deltas  # unhurt
    fight = next(d.value for d in reversed(result.deltas) if d.path == "" and d.target == "@fight")
    assert "orc" in fight.get("reacted", []) + fight.get(lasting.STUNNED, [])
    stun = [text for kind, text in result.details["slip"] if kind == "Stun"]
    assert stun == [
        "the shot rolls 1 against 10; Orc rolls 20 against GRT 12, and is stunned, "
        "losing their next action"
    ]  # one readable line (issue #622)


def test_a_barbed_shot_sticks_hurts_on_the_move_and_reels(rules: D20) -> None:
    state = _state(rules, items={"Quiver": 1, "Bolt case": 1, "Barb bolt": 1})
    result = _shoot(rules, state, Scripted(3, 5, 5), ammo="Barb bolt")
    assert StateDelta("set", "orc", kit.BARBED, "pc") in result.deltas
    state["entities"]["orc"][kit.BARBED] = "pc"
    reeled = rules.resolve(Action("reel", "pc", {"target": "orc"}), state, Scripted(1, 20))
    assert reeled.success and "tears at Orc for 1 damage" in reeled.summary
    assert StateDelta("set", "orc", "hp", 11) in reeled.deltas
    state["entities"]["pc"][kit.BARBED] = "orc"
    pulled = rules.resolve(Action("pull_barb", "pc", {}), state, Dice(1))
    assert pulled.deltas == [StateDelta("set", "pc", kit.BARBED, None)]
    changes = _Changes(state)
    assert kit.barb_hurt(rules, changes, "pc", True, []) is not None
    assert changes["pc"]["hp"] == state["entities"]["pc"]["hp"] - 1


def test_cheap_stone_heads_count_armor_one_more(rules: D20) -> None:
    state = _state(rules, items={"Stone quiver": 1})
    state["entities"]["orc"]["armor"] = "Leather"
    result = _shoot(rules, state, Scripted(3, 5, 5))
    assert result.details["armor"] == 2


def test_armor_oils_work_for_a_stretch(rules: D20) -> None:
    state = _state(rules, armor="Leather", items={"Salamander grease": 1, "Lacquer": 1})
    state["fight"] = None
    oiled = rules.resolve(Action("use_item", "pc", {"item": "Salamander grease"}), state, Dice(1))
    entry = next(d.value for d in oiled.deltas if d.path == kit.OILED)
    state["entities"]["pc"][kit.OILED] = entry
    pc = state["entities"]["pc"]
    assert rules._armor(pc, "fire") == 6 and rules._armor(pc, "slash") == 1
    changes = _Changes(state)
    assert kit.expire(rules, changes, entry[0]["until"]) == [
        "The Salamander grease on Wren wears off"
    ]
    pc["armor"] = "Plate"
    with pytest.raises(IntentError, match="isn't metal"):
        rules.resolve(Action("use_item", "pc", {"item": "Lacquer"}), state, Dice(1))


def test_an_oil_can_clear_a_worn_armors_bane(rules: D20) -> None:
    pc = _state(rules, armor="Plate")["entities"]["pc"]
    assert any("Plate" in b for b in rules._condition_banes(pc, "FIN", "Sneaking"))
    pc[kit.OILED] = [{"item": "Otter fat", "until": 90, "armor": "Plate"}]
    assert not any("Plate" in b for b in rules._condition_banes(pc, "FIN", "Sneaking"))


def test_a_burning_weapon_deals_fire_then_chars_a_wooden_one(rules: D20) -> None:
    state = _state(rules, weapon="Club", items={"Pitch": 1, "Tinderbox": 1})
    lit = rules.resolve(Action("use_item", "pc", {"item": "Pitch"}), state, Scripted(2))
    flame = next(d.value for d in lit.deltas if d.path == kit.FLAMING)
    assert flame == {"weapon": "Club", "type": "fire", "left": 2}
    state["entities"]["pc"][kit.FLAMING] = flame
    hit = _shoot(rules, state, Scripted(3))
    assert hit.details["damage_type"] == "fire"
    changes = _Changes(state)
    kit.upkeep(rules, state, changes, Dice(1), [])
    assert changes["pc"][kit.FLAMING]["left"] == 1
    state["entities"]["pc"][kit.FLAMING] = {**flame, "left": 1}
    changes = _Changes(state)
    lines = kit.upkeep(rules, state, changes, Dice(1), [])
    assert "Club" in changes["pc"]["broken_weapons"] and "charred" in lines[-1]


def test_a_demon_with_a_burning_weapon_sets_the_wielder_alight(rules: D20) -> None:
    state = _state(rules, weapon="Club")
    state["entities"]["pc"][kit.FLAMING] = {"weapon": "Club", "type": "fire", "left": 3}
    missed = _shoot(rules, state, Scripted(20, 1))
    burn = next(d.value for d in missed.deltas if d.path == kit.BURNING)
    state["entities"]["pc"][kit.BURNING] = burn
    changes = _Changes(state)
    lines = kit.upkeep(rules, state, changes, Scripted(4), [])
    assert "Wren burns for 4 damage" in lines


def test_a_shield_spike_adds_damage_and_strength_need(rules: D20) -> None:
    state = _state(rules, weapon="Sword", shield="Buckler", items={"Boss spike": 1})
    fixed = rules.resolve(Action("use_item", "pc", {"item": "Boss spike"}), state, Dice(1))
    assert StateDelta("set", "pc", kit.FITTED, {"Buckler": ["Boss spike"]}) in fixed.deltas
    pc = state["entities"]["pc"]
    pc[kit.FITTED] = {"Buckler": ["Boss spike"]}
    spiked, more = kit.fitted(rules, pc, "Buckler", rules.pack.weapons["Buckler"])
    assert more == 1 and spiked.requires == rules.pack.weapons["Buckler"].requires + 1
    spiked_bash = _shoot(rules, state, Scripted(3), shield=True)
    pc[kit.FITTED] = None
    bash = _shoot(rules, state, Scripted(3), shield=True)
    assert spiked_bash.details["extra"] == bash.details["extra"] + 1


def test_a_chained_weapon_cannot_be_thrown_nor_flung_far(rules: D20) -> None:
    state = _state(rules, weapon="Javelin", **{kit.FITTED: {"Javelin": ["Wrist chain"]}})
    with pytest.raises(IntentError, match="chained"):
        _shoot(rules, state, Scripted(3), ranged=True)
    assert kit.chained(rules, state["entities"]["pc"], "Javelin")


def test_armor_for_another_body_is_refitted_before_it_is_worn(rules: D20) -> None:
    state = _state(rules, armor=None, items={"Plate": 1}, crafting_tools=True)
    state["fight"] = None
    put_on = {"slot": "armor", "item": "Plate"}
    misfit = rules.resolve(Action("put_on", "pc", {**put_on, "misfit": True}), state, Dice(1))
    assert not misfit.success and misfit.deltas == [
        StateDelta("set", "pc", kit.UNFITTED, ["Plate"])
    ]
    state["entities"]["pc"][kit.UNFITTED] = ["Plate"]
    with pytest.raises(IntentError, match="refitted"):
        rules.resolve(Action("put_on", "pc", put_on), state, Dice(1))
    refit = rules.resolve(Action("repair", "pc", {"item": "Plate"}), state, Scripted(1))
    assert refit.success and "refits the Plate over a shift" in refit.summary
    assert StateDelta("set", "pc", kit.UNFITTED, None) in refit.deltas


@pytest.mark.parametrize(
    "bad",
    [
        '[items.X]\nshot = { features = ["sharp"] }',
        "[items.X]\nshot = { hit = 2 }",
        "[items.X]\noil = { }",
        '[items.X]\noil = { weapon = "fire" }',
        '[items.X]\nfitting = { on = "helmet" }',
    ],
)
def test_malformed_kit_rows_are_rejected(tmp_path: Path, bad: str) -> None:
    (tmp_path / "rules.toml").write_text((SAMPLE / "rules.toml").read_text() + "\n" + bad + "\n")
    with pytest.raises(ValueError):
        load_rules_pack(tmp_path)


def test_a_stunning_crit_cannot_pierce_harm_back_in(rules: D20) -> None:
    state = _state(rules, items={"Quiver": 1, "Bolt case": 1, "Knob bolt": 1})
    result = _shoot(rules, state, Scripted(1, 5, 5, 5, 5, 1, 20), ammo="Knob bolt")
    act = Action("attack", "pc", {"target": "orc", "ammo": "Knob bolt"})
    pierce = [c for c in rules.choices(act, result, state) if c.id == "crit_armor"]
    assert pierce and not pierce[0].enabled


def test_a_shot_that_must_be_lit_is_chosen_last(rules: D20) -> None:
    state = _state(rules, items={"Bolt case": 1, "Torch bolt": 1, "Awl bolt": 1})
    assert _shoot(rules, state, Scripted(3, 5, 5)).details.get("shot") == "Awl bolt"


def test_no_reeling_in_a_fallen_foe(rules: D20) -> None:
    state = _state(rules, items={"Quiver": 1})
    state["entities"]["orc"].update({kit.BARBED: "pc", "hp": 0, "dead": True})
    with pytest.raises(IntentError, match="barbed line"):
        rules.resolve(Action("reel", "pc", {"target": "orc"}), state, Scripted(1, 20))


def test_a_fitting_goes_on_once_and_leaves_with_its_shield(rules: D20) -> None:
    state = _state(rules, weapon="Sword", shield="Buckler", items={"Boss spike": 1})
    state["entities"]["pc"][kit.FITTED] = {"Buckler": ["Boss spike"]}
    with pytest.raises(IntentError, match="already has"):
        rules.resolve(Action("use_item", "pc", {"item": "Boss spike"}), state, Dice(1))
    gone = kit.tidy({**state["entities"]["pc"], "shield": None}, "pc")
    assert gone == [StateDelta("set", "pc", kit.FITTED, None)]


def test_an_armor_oil_stays_with_its_armor(rules: D20) -> None:
    pc = _state(rules, armor="Plate")["entities"]["pc"]
    pc[kit.OILED] = [{"item": "Otter fat", "until": 90, "armor": "Leather"}]
    assert any("Plate" in b for b in rules._condition_banes(pc, "FIN", "Sneaking"))


def test_a_barb_comes_out_when_the_fight_ends(rules: D20) -> None:
    from aigm_d20 import _Changes, _fight_marks_end

    state = _state(rules)
    state["entities"]["orc"][kit.BARBED] = "pc"
    changes = _Changes(state)
    _fight_marks_end(changes, state["fight"])
    assert StateDelta("set", "orc", kit.BARBED, None) in changes.deltas

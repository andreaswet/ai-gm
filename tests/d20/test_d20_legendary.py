"""Special finds with several powers, and legendary items as pack cards (D-140, issue #601).
Made-up items on the sample pack."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20 import D20, _Changes, abilities, hazards, lasting
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20 import treasure as deck
from aigm.rulesets.d20.finds import FINDS, IN_USE
from aigm.rulesets.d20.hoard import draw_deltas, named_deltas

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
GRAVE = {
    "card": "grave",
    "category": "weapon",
    "item": "Sword",
    "effect": "damage_bonus",
    "more": [
        {"effect": "slayer", "against": "undead", "dice": [1, 10]},
        {"effect": "life_drain", "dice": [1, 2]},
        {"effect": "immune", "immune": "Marsh ague"},
        {"effect": "skill_bane", "skill": "Sneaking"},
        {"effect": "ability", "ability": "Stout"},
    ],
}
SPEAR = {"card": "spear", "category": "weapon", "item": "Javelin", "effect": "recall", "wp": 2}
STING = {
    "card": "sting",
    "category": "weapon",
    "item": "Dirk",
    "effect": "poison",
    "poison": "Stiffroot",
}
HELM = {
    "card": "helm",
    "category": "armor",
    "item": "Leather",
    "effect": "armor_bonus",
    "more": [{"effect": "bound_spell", "spell": "Tide shell", "power": 2}],
}
FOUND = {"Gravewarden": GRAVE, "Homing spear": SPEAR, "Sting": STING, "Tidecoat": HELM}


class Scripted(Dice):
    """Dice that roll the given results in order, then seeded ones."""

    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)
        self.rng = random.Random(7)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        rolled = tuple(
            self._results.pop(0) if self._results else self.rng.randint(1, sides)
            for _ in range(count)
        )
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _state(**pc: object) -> dict:
    wren = {"kind": "character", **RS.new_character({"name": "Wren"}), **pc}
    wren["skills"] = {**wren["skills"], "Blades": 18}
    bones = {
        "kind": "character", "name": "Bones", "hp": 6, "max_hp": 6, "attack": 20, "damage": 2,
        "nature": ["undead"],
    }  # fmt: skip
    fight = fights.join(None, ["pc", "bones"], ["pc"], Dice(1))
    return {
        "scene": {"location": None, "present": ["pc", "bones"], "summary": ""},
        "party": ["pc"],
        "entities": {"pc": wren, "bones": bones},
        "campaign": {FINDS: {k: {**v, "name": k, "history": "Old."} for k, v in FOUND.items()}},
        "fight": {**fight, "cards": {"pc": 1, "bones": 2}},
    }


def _wield(state: dict, item: str) -> dict:
    result = RS.resolve(Action("pick_up", "pc", {"item": item}), state, Dice(1))
    for d in result.deltas:
        if d.target == "pc":
            state["entities"]["pc"][d.path] = d.value
    return state["entities"]["pc"]


def test_a_find_may_stack_powers_and_code_checks_each() -> None:
    assert RS.check_find(GRAVE) is None
    twice = {**GRAVE, "more": [*GRAVE["more"], {"effect": "life_drain", "dice": [1, 4]}]}
    assert RS.check_find(twice) == "no effect twice on one item"
    off = {**GRAVE, "more": [{"effect": "store_wp"}]}
    assert "may only have" in RS.check_find(off)
    blind = {**GRAVE, "more": [{"effect": "slayer", "against": "elves", "dice": [1, 10]}]}
    assert "foe nature" in RS.check_find(blind)
    bare = {**SPEAR}
    del bare["wp"]
    assert RS.check_find(bare) == "recall names wp"
    glow = {"card": "g", "category": "armor", "item": "Leather", "effect": "skill_bane"}
    assert "skill" in RS.check_find({**glow, "skill": "Juggling"})
    assert RS.check_find({**glow, "skill": "Sneaking"}) is None
    spells = {**HELM, "effect": "spell", "spell": "Tide shell"}
    spells["more"] = [{"effect": "spell", "spell": "Tide shell"}]
    assert RS.check_find(spells) is not None


def test_the_ai_may_stack_word_powers_but_never_numbers() -> None:
    worn = {"card": "w", "category": "worn", "item": None, "effect": None}
    ok = {**worn, "item": "Ring", "effect": "store_wp", "more": [{"effect": "skill_boon"}]}
    assert "skill" in RS.check_find(ok)
    ok["more"] = [{"effect": "skill_boon", "skill": "Sneaking"}]
    assert RS.check_find(ok) is None
    found = {"store_wp": ok}
    assert deck.item_boons({"items": {"store_wp": 1}}, "Sneaking", found) == ["store_wp"]
    assert deck.stored(ok) == deck.STORE


def test_a_slaying_blade_bites_harder_on_its_foes_and_drains_life() -> None:
    state = _state(weapon=None, items={"Gravewarden": 1}, hp=5)
    wren = _wield(state, "Gravewarden")
    assert [p["effect"] for p in wren[IN_USE]["weapon"]["powers"]][:2] == ["damage_bonus", "slayer"]
    dice = Scripted(3)
    hit = RS.resolve(Action("attack", "pc", {"target": "bones"}), state, dice)
    assert any(r.label == "Wren Gravewarden" for r in dice.log)  # the slayer's die
    assert any(s[0] == "Gravewarden" and "drains" in s[1] for s in hit.details["slip"])
    healed = next(d.value for d in hit.deltas if d.target == "pc" and d.path == "hp")
    assert healed > 5
    plain = _state(weapon=None, items={"Gravewarden": 1})
    _wield(plain, "Gravewarden")
    plain["entities"]["bones"]["nature"] = []
    dice = Scripted(3)
    RS.resolve(Action("attack", "pc", {"target": "bones"}), plain, dice)
    assert not any(r.label == "Wren Gravewarden" for r in dice.log)


def test_a_held_find_grants_its_ability_bane_and_immunity() -> None:
    state = _state(weapon=None, items={"Gravewarden": 1})
    wren = _wield(state, "Gravewarden")
    assert "Stout" in [a.name for a in abilities.held(RS.pack.abilities, wren)]
    assert "Gravewarden" in RS._condition_banes(wren, "FIN", "Sneaking")
    changes = _Changes(state)
    row = hazards.expose(RS, changes, "pc", "Marsh ague", Dice(1))
    assert "kept safe from Marsh ague by Gravewarden" in row["line"]


def test_a_poisoned_blade_poisons_on_a_hit() -> None:
    state = _state(weapon=None, items={"Sting": 1})
    state["entities"]["bones"]["hp"] = 20
    _wield(state, "Sting")
    hit = RS.resolve(Action("attack", "pc", {"target": "bones"}), state, Scripted(3))
    assert any(s[0] == "Sting" for s in hit.details["slip"])


def test_a_bound_spell_works_while_the_armor_is_worn() -> None:
    state = _state(armor=None, items={"Tidecoat": 1})
    result = RS.resolve(
        Action("put_on", "pc", {"slot": "armor", "item": "Tidecoat"}), state, Dice(1)
    )
    for d in result.deltas:
        if d.target == "pc":
            state["entities"]["pc"][d.path] = d.value
    wren = state["entities"]["pc"]
    assert [e["spell"] for e in lasting.running(wren)] == ["Tide shell"]
    assert lasting.entries(wren) == []  # never written to the sheet
    assert RS._armor(wren, "slash") == 1 + 1 + 2  # leather, +1, the shell at power 2
    wren["armor"] = None
    assert lasting.running(wren) == []


def test_a_recalled_weapon_flies_back_to_hand_once_a_round() -> None:
    state = _state(weapon=None, items={"Homing spear": 1})
    wren = _wield(state, "Homing spear")
    wren.update(weapon=None, dropped_weapon="Javelin", weapon_away=12)
    back = RS.resolve(Action("recall", "pc", {}), state, Dice(1))
    sets = {d.path: d.value for d in back.deltas}
    assert sets["weapon"] == "Javelin" and sets["weapon_away"] is None
    assert sets["wp"] == wren["wp"] - 2
    wren.update(dropped_weapon="Javelin", weapon=None, recalled=state["fight"]["round"])
    with pytest.raises(IntentError, match="once a round"):
        RS.resolve(Action("recall", "pc", {}), state, Dice(1))


def test_a_legendary_card_keeps_its_own_name_and_history(tmp_path: Path) -> None:
    text = (
        (SAMPLE / "rules.toml").read_text()
        + """
[[treasures]]
id = "legend"
special = true
category = "weapon"
item = "Javelin"
effect = "recall"
wp = 2
name = "Homing spear"
history = "Thrown by a storm-rider, it always came back."
more = [{ effect = "slayer", against = "undead", dice = [1, 6] }]
"""
    )
    (tmp_path / "rules.toml").write_text(text)
    rules = registry.load("d20", tmp_path)
    place = Entity("hall", "place", {"treasure": 1})
    state = GameState(scene=Scene(location="hall", present=()), entities={"hall": place})
    deltas = draw_deltas(state, rules, Scripted(1))
    record = next(d.value for d in deltas if d.path == "")[FINDS]
    legend = record["Homing spear"]
    assert legend["name"] == "Homing spear" and legend["wp"] == 2
    assert legend["more"][0]["effect"] == "slayer"
    lines = rules.find_lines(legend, {})
    assert "Flies back to hand for 2 WP" in lines.effect
    assert "+1d6 damage against undead" in lines.effect


def test_the_ai_names_its_stacked_powers_when_the_card_leaves_them_open() -> None:
    open_card = {"card": "o", "category": "weapon", "item": None, "effect": None}
    state = GameState(
        scene=Scene(location="hall", present=("pc",)),
        entities={
            "pc": Entity("pc", "character", {"items": {"unusual weapon": 1}}),
            "hall": Entity("hall", "place", {}),
        },
        campaign={FINDS: {"unusual weapon": {**open_card, "name": None, "history": None}}},
    )
    report = {
        "named_finds": [
            {
                "item": "unusual weapon",
                "name": "Bonebiter",
                "history": "Forged for the barrow wars.",
                "base": "Sword",
                "effect": "damage_bonus",
                "more": [{"effect": "ability", "ability": "Stout"}],
            }
        ]
    }
    deltas, bad = named_deltas(report, state, ["pc"], RS)
    assert bad == []
    record = next(d.value for d in deltas if d.path == "")[FINDS]
    assert record["Bonebiter"]["more"] == [{"effect": "ability", "ability": "Stout"}]
    numbers = {**report["named_finds"][0], "more": [{"effect": "slayer", "against": "undead"}]}
    _, refused = named_deltas({"named_finds": [numbers]}, state, ["pc"], RS)
    assert refused and "slayer names" in refused[0][1]


def test_a_power_with_numbers_must_name_them_even_while_the_card_is_open() -> None:
    open_card = {"card": "bare", "category": "weapon", "effect": "slayer"}
    assert "against" in (deck.check(open_card, _known(), whole=False) or "")


def test_effects_read_only_first_are_never_stacked() -> None:
    spell = {**GRAVE, "more": [{"effect": "spell", "spell": "Tide shell"}]}
    assert "first effect" in (RS.check_find(spell) or "")


def test_a_hold_spell_cannot_be_bound() -> None:
    hold = {**HELM, "more": [{"effect": "bound_spell", "spell": "Kelp snare", "power": 1}]}
    assert "bound" in (RS.check_find(hold) or "")
    assert RS.check_find(HELM) is None


def test_a_poisoned_blade_does_not_poison_the_slain() -> None:
    state = _state(weapon=None, items={"Sting": 1})
    state["entities"]["bones"]["hp"] = 1
    _wield(state, "Sting")
    hit = RS.resolve(Action("attack", "pc", {"target": "bones"}), state, Scripted(3))
    assert not any(s[0] == "Sting" for s in hit.details["slip"])


def test_a_recall_mark_ends_with_the_fight() -> None:
    from aigm.rulesets.d20 import _fight_marks_end, gear

    state = _state()
    state["entities"]["pc"][gear.RECALLED] = 1
    changes = _Changes(state)
    _fight_marks_end(changes, state["fight"])
    assert any(d.path == gear.RECALLED and d.value is None for d in changes.deltas)


def _known() -> deck.Known:
    pack = RS.pack
    natures = {n for f in pack.foes.values() for n in f.nature}
    return deck.Known(pack.weapons, pack.armor, pack.spells, pack.skills, natures=natures)

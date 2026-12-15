"""Lasting, resisted, dispel and reaction spells (D-101, issue #386)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, IntentError, Resolution
from aigm.rulesets.d20 import D20, STRETCH, lasting
from aigm.rulesets.d20 import fight as fights

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


class Scripted(Dice):
    """Rolls in order; after the script, seeded rolls."""

    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


SPELLS = [
    "Tide shell", "Quick current", "Sure stroke", "Ember fists", "Kelp snare", "Lull",
    "Bidding", "Still mind", "Unweave", "Spray shield", "Brine dart",
]  # fmt: skip


def _foe(name: str, **extra: object) -> dict:
    sheet = {
        "kind": "character",
        "name": name,
        "foe_kind": "cutpurse",
        "creature": "humanoid",
        "hp": 10,
        "max_hp": 10,
        "wp": 6,
        "max_wp": 6,
        "skills": {"Evading": 12, "Swimming": 8, "Blades": 15},
        "weapon": "Club",
        "MIG": 10,
        "RES": 10,
    }
    return {**sheet, **extra}


def _state(fight: bool = False, **pc: object) -> dict:
    sheet = RS.new_character({"name": "Wren"})
    mage = {
        **sheet,
        "kind": "character",
        "skills": {**sheet["skills"], "Tidecraft": 15, "Emberlore": 15},
        "spells": SPELLS,
        "prepared": SPELLS,
        "items": {"Spellbook": 1},
        "wp": 15,
        "max_wp": 15,
        **pc,
    }
    state: dict = {
        "scene": {"location": None, "present": ["pc", "foe1"], "summary": ""},
        "entities": {"pc": mage, "foe1": _foe("Foe1")},
        "party": ["pc"],
        "clock": 0,
    }
    if fight:
        made = fights.join(None, ["pc", "foe1"], ["pc"], Dice(1))
        state["fight"] = {**made, "cards": {"pc": 1, "foe1": 2}, "distance": {"foe1": 4}}
    return state


def _then(state: dict, result: Resolution) -> dict:
    """``state`` after the result's deltas (sets, adds and the clock)."""
    from aigm.rulesets.d20 import _applied

    out = _applied(state, list(result.deltas))
    for d in result.deltas:
        if d.op == "add" and d.target == "@clock":
            out = {**out, "clock": out.get("clock", 0) + d.value}
        elif d.op == "add" and d.target in out["entities"]:
            char = out["entities"][d.target]
            out["entities"] = {
                **out["entities"],
                d.target: {**char, d.path: [*char.get(d.path, []), d.value]},
            }
    return out


def _cast(state: dict, dice: Dice, spell: str, **params: object) -> Resolution:
    return RS.resolve(Action("cast", "pc", {"spell": spell, **params}), state, dice)


def test_an_armor_boost_lasts_a_stretch() -> None:
    state = _state()
    base = RS._armor(state["entities"]["pc"], None)
    state = _then(state, _cast(state, Scripted(5), "Tide shell", power=2))
    (entry,) = lasting.entries(state["entities"]["pc"])
    assert entry["until"] == STRETCH and RS._armor(state["entities"]["pc"], None) == base + 2
    waited = RS.resolve(
        Action("pass_time", "pc", {"unit": "stretch", "reason": "waiting"}), state, Dice(1)
    )
    state = _then(state, waited)
    assert lasting.entries(state["entities"]["pc"]) == []
    assert any("Tide shell on Wren ends" in line for line in waited.details["hazard_lines"])


def test_movement_boost_and_unarmed_dice() -> None:
    state = _then(_state(fight=True), _cast(_state(fight=True), Scripted(5), "Quick current"))
    pc = state["entities"]["pc"]
    assert RS._movement(pc) == RS.pack.movement + 4
    state = _then(state, _cast(state, Scripted(5), "Ember fists"))
    fists = RS.pack.weapons[RS.pack.unarmed]
    _, _, extra = RS._weapon_damage(
        state["entities"]["pc"], fists, Scripted(1, 6), "Wren", False, False
    )
    assert extra >= 6


def test_a_skill_boon_ends_when_the_caster_acts_again() -> None:
    state = _then(_state(), _cast(_state(), Scripted(5), "Sure stroke"))
    test = RS.resolve(
        Action("test", "pc", {"skill": "Swimming", "reason": "across"}), state, Scripted(5, 5)
    )
    assert "Sure stroke" in test.details["boons"]
    after = _then(state, test)
    assert lasting.entries(after["entities"]["pc"]) == []
    assert test.details["concentration_lost"] == ["Sure stroke on Wren ends"]


def test_damage_breaks_concentration() -> None:
    from aigm.rulesets.d20 import _Changes

    state = _then(_state(), _cast(_state(), Scripted(5), "Sure stroke"))
    changes = _Changes(state)
    RS._hurt(changes, "pc", 2, True, False, [])
    assert changes["pc"][lasting.LASTING] == []


def test_a_hold_stops_movement_until_broken() -> None:
    state = _state(fight=True)
    state = _then(state, _cast(state, Scripted(5), "Kelp snare", target="foe1"))
    foe = state["entities"]["foe1"]
    assert lasting.held(foe) and RS._left(state["fight"], "foe1", foe) == 0
    # power 1: a boon; both dice fail against MIG 10
    tried = RS.resolve(Action("break_free", "foe1"), {**state, "fight": None}, Scripted(15, 16))
    assert not tried.success
    freed = RS.resolve(Action("break_free", "foe1"), {**state, "fight": None}, Scripted(15, 4))
    assert freed.success and _then(state, freed)["entities"]["foe1"][lasting.LASTING] == []
    with pytest.raises(IntentError, match="isn't held"):
        RS.resolve(Action("break_free", "pc"), {**state, "fight": None}, Dice(1))


def test_a_hold_fought_off_each_turn() -> None:
    from aigm.rulesets.d20 import ROUND, _Changes

    entry = {
        "spell": "Kelp snare", "effect": "hold", "power": 2, "caster": "pc", "until": None,
        "skill": "MIG", "escape": "turn",
    }  # fmt: skip
    state = _state()
    state["entities"]["foe1"][lasting.LASTING] = [entry]
    changes = _Changes(state)
    lines = lasting.expire(RS, changes, ROUND, ROUND, Scripted(3), ["pc"])
    assert lines == ["Foe1 breaks free of Kelp snare"]


def test_sleep_is_resisted_or_lasts_until_a_blow() -> None:
    state = _state(fight=True)
    # power 1 gives the target a boon: two dice, both over RES 10
    slept = _cast(state, Scripted(5, 15, 16), "Lull", target="foe1")
    state = _then(state, slept)
    assert state["entities"]["foe1"]["asleep"]["spell"] == "Lull"
    assert not fights.can_fight(state["fight"], "foe1", state["entities"]["foe1"])
    hit = _cast(state, Scripted(5, 3, 3), "Brine dart", target="foe1")
    assert _then(state, hit)["entities"]["foe1"]["asleep"] is None
    resisted = _cast(_state(), Scripted(5, 4, 18), "Lull", target="foe1")
    row = resisted.details["spell_rows"][0]
    assert row["resisted"] and row["condition"] == "muddled"
    assert "Foe1 resists the spell, but is left muddled." in RS.narration_brief(resisted)


def test_control_costs_the_next_turn() -> None:
    state = _state(fight=True)
    done = _cast(state, Scripted(5, 15, 16), "Bidding", target="foe1")
    assert "foe1" in _then(state, done)["fight"]["reacted"]
    state["fight"]["acted"] = ["foe1"]
    late = _then(state, _cast(state, Scripted(5, 15, 16), "Bidding", target="foe1"))
    assert late["fight"]["stunned"] == ["foe1"]
    assert fights.next_round(late["fight"], Dice(1))["reacted"] == ["foe1"]


def test_a_ward_weakens_hostile_spells() -> None:
    state = _state()
    state["entities"]["foe1"][lasting.LASTING] = [
        {"spell": "Still mind", "effect": "ward", "power": 1, "caster": "foe1", "until": None}
    ]
    stopped = _cast(state, Scripted(5), "Brine dart", target="foe1")
    assert "ward" in stopped.details["spell_rows"][0]["note"]
    weakened = _cast(state, Scripted(5, 4, 4), "Brine dart", target="foe1", power=2)
    assert weakened.details["spell_rows"][0]["raw"] == 8  # 2 dice, not 3


def test_dispel_ends_the_strongest_spell_it_can() -> None:
    state = _state()
    state["entities"]["foe1"][lasting.LASTING] = [
        {"spell": "Tide shell", "effect": "boost", "power": 1, "caster": "x", "until": None,
         "boost": "armor", "amount": 1, "boosts": []},
        {"spell": "Still mind", "effect": "ward", "power": 3, "caster": "x", "until": None},
    ]  # fmt: skip
    ended = _then(state, _cast(state, Scripted(5), "Unweave", target="foe1", power=2))
    (left,) = lasting.entries(ended["entities"]["foe1"])
    assert left["spell"] == "Still mind"
    state["entities"]["foe1"]["asleep"] = {"until": None, "spell": "Lull", "power": 1}
    state["entities"]["foe1"][lasting.LASTING] = []
    woke = _then(state, _cast(state, Scripted(5), "Unweave", target="foe1"))
    assert woke["entities"]["foe1"]["asleep"] is None


def _foe_turn_state() -> dict:
    state = _state(fight=True)
    state["fight"] = {**state["fight"], "cards": {"foe1": 1, "pc": 2}, "distance": {"foe1": 0}}
    return state


HOLD = Action("hold", "pc", foes=(Foe("foe1"),))


def test_a_reaction_spell_softens_a_blow() -> None:
    state = _foe_turn_state()
    at_pc = Resolution(
        True, "", [], {"targets": [{"foe": "foe1", "target": "pc", "phase": "before"}]}
    )
    for seed in range(40):
        offered = RS.defence_choices(HOLD, at_pc, state, Dice(seed), phase="before")
        if offered:
            break
    choices = {c.id: c for c in offered}
    assert choices["spell:Spray shield"].enabled
    rows = [{"choice": "spell:Spray shield", "option": None, "text": "", "phase": "before"}]
    base = Resolution(True, "", [], {"picks": rows, "targets": at_pc.details["targets"]})
    plain = Resolution(True, "", [], {"picks": [], "targets": at_pc.details["targets"]})
    taken = RS.resolve_attacks(HOLD, plain, state, Dice(seed), phase="before")
    softened = RS.resolve_attacks(HOLD, base, state, Dice(seed), phase="before")
    slip = softened.details["defence_slip"]
    cut = next(int(v.split()[3]) for k, v in slip if v.startswith("Spray shield takes"))
    before = taken.details["attacks"][0]["damage"]
    assert softened.details["attacks"][0]["damage"] == max(0, before - cut)


def test_a_blow_a_reaction_spell_absorbs_whole_does_not_wound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dataclasses import replace

    from aigm.rulesets.d20 import equipment

    club = RS.pack.weapons["Club"]
    monkeypatch.setitem(RS.pack.weapons, "Club", replace(club, wounding=True))  # D-140
    state = _foe_turn_state()
    at_pc = {"targets": [{"foe": "foe1", "target": "pc", "phase": "before"}]}
    rows = [{"choice": "spell:Spray shield", "option": None, "text": "", "phase": "before"}]
    base = Resolution(True, "", [], {"picks": rows, **at_pc})
    seen = False
    for seed in range(200):
        if not RS.defence_choices(
            HOLD, Resolution(True, "", [], at_pc), state, Dice(seed), "before"
        ):
            continue
        softened = RS.resolve_attacks(HOLD, base, state, Dice(seed), phase="before")
        attack = softened.details["attacks"][0]
        if attack.get("softened") and attack["damage"] == 0:
            assert not any(d.path == equipment.BLEEDING for d in softened.deltas)
            seen = True
            break
    assert seen

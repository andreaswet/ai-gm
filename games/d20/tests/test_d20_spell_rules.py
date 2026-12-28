"""The finer spell rules (issue #419)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20, SHIFT, _Changes, arcana, hazards, lasting, needs, roll_under
from aigm_d20 import fight as fights

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, Resolution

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


SPELLS = [
    "Stone hide", "Long stride", "Keen edge", "Hoarfrost", "Share strength", "Breaker",
    "Set in stone", "Fill the shell", "Knot the current", "Tide shell", "Turn back the tide",
]  # fmt: skip


def _state(fight: bool = False, **pc: object) -> dict:
    sheet = RS.new_character({"name": "Wren"})
    mage = {
        **sheet,
        "kind": "character",
        "RES": 12,
        "skills": {**sheet["skills"], "Tidecraft": 15, "Emberlore": 15},
        "spells": SPELLS,
        "prepared": SPELLS,
        "items": {"Spellbook": 1, "Sea glass": 1},
        "wp": 15,
        "max_wp": 15,
        **pc,
    }
    foe = {
        "kind": "character",
        "name": "Rook",
        "foe_kind": "cutpurse",
        "creature": "humanoid",
        "hp": 20,
        "max_hp": 20,
        "wp": 8,
        "max_wp": 8,
        "MIG": 10,
        "skills": {"Evading": 10},
        "weapon": "Club",
    }
    state: dict = {
        "scene": {"location": None, "present": ["pc", "rook", "hound"], "summary": ""},
        "entities": {
            "pc": mage,
            "rook": foe,
            "hound": {**foe, "name": "Hound", "creature": "animal"},
        },
        "party": ["pc"],
        "clock": 0,
    }
    if fight:
        made = fights.join(None, ["pc", "rook", "hound"], ["pc"], Dice(1))
        state["fight"] = {**made, "cards": {"pc": 1, "rook": 2, "hound": 3}}
    return state


def _cast(state: dict, dice: Dice, spell: str, **params: object) -> Resolution:
    return RS.resolve(Action("cast", "pc", {"spell": spell, **params}), state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def _with(state: dict, eid: str, result: Resolution) -> dict:
    sheet = dict(state["entities"][eid])
    sheet.update({p: v for (t, p), v in _sets(result).items() if t == eid})
    return sheet


def test_sparing_someone_in_an_area_gives_a_bane() -> None:
    result = _cast(_state(), Scripted(5, 5), "Breaker", targets=["rook"], sparing=True)
    assert "sparing someone in the area" in result.details["banes"]


def test_transfer_works_only_on_humanoids() -> None:
    state = _state(wp=6)
    animal = _cast(state, Scripted(5, 3), "Share strength", target="hound")
    assert "works only on humanoid" in animal.details["spell_rows"][0]["note"]
    person = _cast(state, Scripted(5, 3), "Share strength", target="rook", direction="take")
    assert person.details["spell_rows"][0]["moved"] == 3


def test_armor_that_does_not_stack_and_doubled_movement() -> None:
    state = _state()
    hide = _with(state, "pc", _cast(state, Scripted(5), "Stone hide", power=2))
    entry = lasting.entries(hide)[0]
    assert entry["base"] == 2 and entry["instead"]
    assert RS._armor(hide, None) == 6  # 2 + 2 a level, no armor worn
    assert lasting.armor(hide, 8) == 8  # heavier armor worn: only the highest counts
    tide = {
        **hide,
        lasting.LASTING: [
            *lasting.entries(hide),
            {"spell": "Tide shell", "effect": "boost", "boost": "armor", "amount": 1, "power": 1},
        ],
    }
    assert lasting.armor(tide, 8) == 9  # a stacking boost still adds  # fmt: skip
    plain = RS._movement(state["entities"]["pc"])
    strider = _with(state, "pc", _cast(state, Scripted(5), "Long stride"))
    assert RS._movement(strider) == 2 * plain


def test_an_enchanted_weapon_widens_the_dragon() -> None:
    state = _state(weapon="Sword")
    keen = _with(state, "pc", _cast(state, Scripted(5), "Keen edge", power=2))
    assert lasting.dragon(keen, "Sword") == 3 and lasting.dragon(keen, "Club") == 1
    roll = roll_under(10, [], [], Scripted(3), "attack", lasting.dragon(keen, "Sword"))
    assert roll.natural == 1 and roll.success
    bare = _cast(_state(weapon=None), Scripted(5), "Keen edge")
    assert "holds no weapon" in bare.details["spell_rows"][0]["note"]


def test_frost_takes_wp_chills_and_freezes_humanoids() -> None:
    state = _state(fight=True)
    # roll 5; Rook: 4 damage, 3 WP; Hound: 2 damage, 2 WP. Power 2 adds no dice.
    result = _cast(state, Scripted(5, 4, 3, 2, 2), "Hoarfrost", targets=["rook", "hound"],
                   power=2)  # fmt: skip
    sets = _sets(result)
    assert sets[("rook", "hp")] == 16 and sets[("rook", "wp")] == 5
    assert sets[("rook", "cold")] == {"next": None, "failed": True}
    rook = _with(state, "rook", result)
    assert hazards.cannot_act(rook) == "Rook is frozen in place by a spell"
    assert needs.no_healing(rook) == ("hp", "wp", "conditions")
    assert ("hound", lasting.LASTING) not in sets  # animals aren't frozen
    assert "frozen in place" in RS.narration_brief(result)
    # a free MIG roll each turn breaks it
    changes = _Changes({**state, "entities": {**state["entities"], "rook": rook}})
    lines = lasting.expire(RS, changes, 1, 1, Scripted(3), ["pc"])
    assert "Rook breaks free of Hoarfrost" in lines


def test_a_chill_alone_is_not_a_cold_roll() -> None:
    chilled = {**_state()["entities"]["pc"], "cold": {"next": None, "failed": True}}
    changes = _Changes({"entities": {"pc": chilled}, "clock": 0})
    assert needs._cold(RS, changes, "pc", SHIFT * 3, Scripted()) == []


def test_charged_wp_fades_after_a_shift_unless_made_permanent() -> None:
    state = _state()
    filled = _cast(state, Scripted(5), "Fill the shell", item="Sea glass", amount=4)
    pc = _with(state, "pc", filled)
    assert pc[arcana.FADES] == {"Sea glass": SHIFT}
    changes = _Changes({**state, "entities": {**state["entities"], "pc": pc}})
    assert arcana.expire(changes, SHIFT) == ["The WP stored in the Sea glass fade"]
    assert changes["pc"][arcana.STORES] == {}
    kept = _cast({**state, "entities": {**state["entities"], "pc": pc}}, Scripted(5),
                 "Set in stone", item="Sea glass", power=3)  # fmt: skip
    after = _with(state, "pc", kept) | {arcana.STORES: pc[arcana.STORES]}
    assert after[arcana.FADES] == {"Sea glass": None}
    changes = _Changes({**state, "entities": {**state["entities"], "pc": after}})
    assert arcana.expire(changes, SHIFT * 10) == []


def test_permanence_costs_will_and_must_match_the_power() -> None:
    state = _state()
    state["entities"]["rook"][lasting.LASTING] = [
        {"spell": "Tide shell", "effect": "boost", "power": 2, "caster": "pc", "until": 99,
         "boost": "armor", "amount": 1, "boosts": []}]  # fmt: skip
    with pytest.raises(IntentError, match="power level, 2"):
        _cast(state, Scripted(5), "Set in stone", target="rook", keep="Tide shell", power=1)
    result = _cast(state, Scripted(5), "Set in stone", target="rook", keep="Tide shell", power=2)
    sets = _sets(result)
    assert sets[("pc", "RES")] == 11 and sets[("pc", "max_wp")] == 14
    assert "gives up some of their will" in RS.narration_brief(result)


def test_a_permanent_binding_is_not_used_up() -> None:
    table = {"Sea glass": {"spell": "Tide shell", "power": 1}}
    state = _state(**{arcana.BOUND: table})
    kept = _cast(state, Scripted(5), "Set in stone", item="Sea glass", power=1)
    bound = _sets(kept)[("pc", arcana.BOUND)]
    assert bound["Sea glass"]["permanent"]
    again = _state(**{arcana.BOUND: bound})
    used = _cast(again, Dice(1), "Tide shell", from_item="Sea glass")
    assert used.success and ("pc", arcana.BOUND) not in _sets(used)


def test_level_dice_follow_wards_and_extra_targets() -> None:  # issue #458 review
    from dataclasses import replace

    from aigm_d20 import D20

    dart = replace(
        RS.pack.spells["Brine dart"],
        dice=None,
        level_dice=((4, 1), (8, 1), (12, 1)),
        defence="none",
        extra_targets=True,
    )
    rs = D20(replace(RS.pack, spells={**RS.pack.spells, "Brine dart": dart}))

    def hits(state: dict, **params: object) -> dict:
        action = Action("cast", "pc", {"spell": "Brine dart", **params})
        result = rs.resolve(action, state, Scripted(5))
        return {r["id"]: r.get("damage") for r in result.details["spell_rows"]}

    state = _state(spells=[*SPELLS, "Brine dart"], prepared=[*SPELLS, "Brine dart"])
    assert hits(state, target="rook", power=2) == {"rook": 8}
    both = hits(state, target="rook", also=["hound"], power=2)
    assert both == {"rook": 4, "hound": 4}  # the second level went on a second target
    state["entities"]["rook"][lasting.LASTING] = [
        {"spell": "Tide shell", "effect": "ward", "power": 1, "caster": "rook", "until": 99}
    ]
    assert hits(state, target="rook", power=2) == {"rook": 4}  # the ward lowers the level

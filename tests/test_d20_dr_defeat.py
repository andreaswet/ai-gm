"""What foes do once every hero is down but alive (D-278, #997)."""

from __future__ import annotations

import copy

import pytest
from test_d20_dr_ground import SAMPLE, _state

from aigm.dice import Dice
from aigm.ruleset import ITEM_NAMES, ITEM_WEAR, Action, Foe, Resolution
from aigm.rulesets.d20_dr import D20DR, defeat, sheet, with_rules_pack
from aigm.rulesets.d20_dr.sheet import DAY, Changes, is_out

FOES = (Foe("foe"),)
PURPOSES = {
    defeat.ROBBED: "to rob travelers of their silver",
    defeat.PRISONER: "to capture the heroes for the governor",
    defeat.RANSOMED: "to hold them for a ransom",
    defeat.LEFT: "to avenge their captain",
}


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _beaten(rs: D20DR, *, mate: dict | None = None, **foe) -> dict:
    """Hero and Mate lie knocked out, and Thug stands."""
    state = _state(rs, "A1", "B1")
    del state["fight"]["board"]
    gear = {"items": {"Rope": 1, "Torch": 2}, "coins": {"silver": 30}, "weapon": "Club"}
    state["entities"]["pc"] |= {"hp": 3, "out_until": 5, **gear}
    state["entities"]["mate"] = {
        **state["entities"]["pc"],
        "name": "Mate",
        "items": {"Rope": 1},
        "out_until": 3,
        **(mate or {}),
    }
    state["entities"]["foe"] |= foe
    state["party"] = ["pc", "mate"]
    state["scene"] = {"location": "road", "present": ["pc", "mate", "foe"]}
    return state


def _round(rs: D20DR, state: dict, seed: int = 1) -> tuple[dict, Resolution]:
    stub = Action("freeform", "pc", foes=FOES)
    told = rs.resolve_attacks(stub, Resolution(True, ""), state, Dice(seed), "after")
    after = copy.deepcopy(state)
    for delta in told.deltas:
        if delta.target == "@fight":
            after["fight"] = delta.value
        elif delta.target == "@clock":
            after["clock"] += delta.value
        elif delta.target == "@scene" and delta.op == "remove":
            after["scene"][delta.path].remove(delta.value)
        else:
            assert delta.op == "set"
            after["entities"][delta.target][delta.path] = delta.value
    return after, told


def _with(rs: D20DR, what: str) -> dict:
    """Beaten by foes who came for ``what``, on the first seed that gives it."""
    state = _beaten(rs, foe_purpose=PURPOSES[what])
    for seed in range(40):
        boss, got = defeat._pick(Changes(state), ["foe"], Dice(seed))
        if got == what:
            after, told = _round(rs, state, _seed_for(state, what))
            assert boss == "foe" and "Nobody on the party's side" in " ".join(told.details["notes"])
            return after
    raise AssertionError(what)


def _seed_for(state: dict, what: str) -> int:
    return next(s for s in range(99) if defeat._pick(Changes(state), ["foe"], Dice(s))[1] == what)


def _up(state: dict) -> list[str]:
    return [p for p in state["party"] if not is_out(state["entities"][p], state["clock"])]


def test_robbed_loses_the_pack_and_the_purse_but_not_what_is_in_hand(rs) -> None:
    after = _with(rs, defeat.ROBBED)
    pc, mate, foe = (after["entities"][e] for e in ("pc", "mate", "foe"))
    assert pc["items"] == mate["items"] == {} and pc["weapon"] == "Club"
    assert pc["coins"]["silver"] == mate["coins"]["silver"] == 0
    assert foe["coins"] == {"silver": 60} and foe["items"] == {"Rope": 2, "Torch": 2}
    assert after["fight"] is None and "foe" not in after["scene"]["present"]
    assert _up(after) == ["mate"] and after["clock"] == 3  # the first to wake


def test_what_is_stolen_keeps_its_wear_and_its_name(rs) -> None:
    state = _beaten(rs, foe_purpose=PURPOSES[defeat.ROBBED])
    known = {ITEM_WEAR: {"Rope": [1]}, ITEM_NAMES: {"Rope": "Old Bess"}}
    state["entities"]["pc"] |= known
    after, _ = _round(rs, state, _seed_for(state, defeat.ROBBED))
    pc, foe = after["entities"]["pc"], after["entities"]["foe"]
    assert {f: foe[f] for f in known} == known and not pc[ITEM_WEAR] and not pc[ITEM_NAMES]


@pytest.mark.parametrize("creature", ["animal", "monster"])
def test_a_beast_without_a_sheet_of_its_own_takes_nothing_either(rs, creature) -> None:
    state = _beaten(rs)
    state["entities"]["foe"] = {"kind": "character", "name": "Wolf"}
    changes = Changes(state)
    rs._first_fight(changes, Foe("foe", creature=creature), Dice(1))
    assert {defeat._pick(changes, ["foe"], Dice(s))[1] for s in range(30)} == {defeat.LEFT}


def test_taken_prisoner_until_the_captor_falls_or_is_left_behind(rs) -> None:
    after = _with(rs, defeat.PRISONER)
    held = {"by": "foe", "at": "road"}
    assert [after["entities"][p]["captive"] for p in after["party"]] == [held, held]
    assert after["fight"] is None and "foe" in after["scene"]["present"] and _up(after)
    assert rs.upkeep(after, Dice(1)) is None  # nothing has changed yet
    down = copy.deepcopy(after)
    down["entities"]["foe"]["hp"] = 0
    fled = copy.deepcopy(after)
    fled["scene"] = {"location": "wood", "present": ["pc", "mate"]}
    moved = copy.deepcopy(after)
    moved["scene"] = {"location": "cell", "present": ["pc", "mate", "foe"]}
    assert rs.upkeep(moved, Dice(1)) is None
    for state in (down, fled):
        freed = rs.upkeep(state, Dice(1))
        loose = [(d.target, d.value) for d in freed.deltas if d.path == "captive"]
        assert loose == [("pc", None), ("mate", None)]


def test_ransomed_costs_days_and_silver_and_no_more_than_they_have(rs) -> None:
    after = _with(rs, defeat.RANSOMED)
    days = after["clock"] // DAY
    assert 1 <= days <= 6 and _up(after) == ["pc", "mate"]
    paid = min(60, days * defeat.RANSOM)
    assert after["entities"]["foe"]["coins"] == {"silver": paid}
    assert sum(after["entities"][p]["coins"]["silver"] for p in after["party"]) == 60 - paid
    assert bool(after["entities"]["pc"]["items"]) is (days * defeat.RANSOM <= 60)
    assert "foe" not in after["scene"]["present"]


def test_left_for_dead_keeps_everything(rs) -> None:
    after = _with(rs, defeat.LEFT)
    assert after["entities"]["pc"]["items"] == {"Rope": 1, "Torch": 2}
    assert "coins" not in after["entities"]["foe"] and _up(after) == ["mate"]


@pytest.mark.parametrize(
    "foe", [{"creature": "animal"}, {"creature": "monster"}, {"name": "Zombie"}]
)
def test_beasts_and_the_dead_take_nothing_and_nobody(rs, foe) -> None:
    state = _beaten(rs, foe_purpose=PURPOSES[defeat.PRISONER], **foe)
    assert {defeat._pick(Changes(state), ["foe"], Dice(s))[1] for s in range(30)} == {defeat.LEFT}


def test_the_purpose_weighs_most_and_the_same_seed_gives_the_same(rs) -> None:
    for what, purpose in PURPOSES.items():
        state = _beaten(rs, foe_purpose=purpose)
        got = [defeat._pick(Changes(state), ["foe"], Dice(s))[1] for s in range(60)]
        assert max(set(got), key=got.count) == what and len(set(got)) > 1
    assert _round(rs, state, 7) == _round(rs, state, 7)


def test_the_dead_stay_dead_and_nothing_is_taken_twice(rs) -> None:
    state = _beaten(rs, mate={"dead": True}, foe_purpose=PURPOSES[defeat.ROBBED])
    seed = _seed_for(state, defeat.ROBBED)
    after, _ = _round(rs, state, seed)
    assert after["entities"]["mate"]["dead"] and after["entities"]["mate"]["items"] == {"Rope": 1}
    assert _up(after)[0] == "pc" or after["clock"] == 5
    again = {**after, "fight": state["fight"], "clock": 0}
    again["scene"]["present"].append("foe")
    twice, _ = _round(rs, again, seed)
    assert twice["entities"]["foe"]["items"] == after["entities"]["foe"]["items"]
    assert twice["entities"]["foe"]["coins"] == {"silver": 30}


def test_a_foe_on_the_run_robs_nobody(rs) -> None:
    state = _beaten(rs, foe_purpose=PURPOSES[defeat.ROBBED])
    state["fight"]["aims"] = {"foe": {"aim": "run", "ran": True}}
    after, told = _round(rs, state, _seed_for(state, defeat.ROBBED))
    assert after["fight"] is None and after["entities"]["foe"]["fled"] is True
    assert after["entities"]["pc"]["items"] == state["entities"]["pc"]["items"]
    assert not any("Nobody on the party's side" in n for n in told.details["notes"])


def test_the_fight_goes_on_while_anyone_can(rs) -> None:
    for mate in ({"out_until": 0}, {"dead": True, "out_until": 0}):
        state = _beaten(rs, mate=mate)
        if mate.get("dead"):
            state["entities"]["pal"] = {"kind": "character", "companion": True, "hp": 4}
            state["scene"]["present"].append("pal")
        assert _round(rs, state)[0]["fight"] is not None
    everyone = _beaten(rs, mate={"dead": True})
    everyone["entities"]["pc"]["dead"] = True
    assert _round(rs, everyone)[0]["fight"] is not None  # the campaign's end is not ours


def _dawns(rs: D20DR, days: int, **foe) -> tuple[dict, list[str]]:
    """The foe after an upkeep now and one ``days`` later, and what the second one told."""
    state = {
        "entities": {
            "pc": {"kind": "character", "name": "Hero", "hp": 1, "max_hp": 9},
            "foe": {"kind": "character", "name": "Thug", "hp": 0, "max_hp": 6} | foe,
        },
        "party": ["pc"],
        "scene": {"location": None, "present": ["pc", "foe"]},
        "clock": DAY // 2,
    }
    told: list[str] = []
    for clock in (DAY // 2, DAY // 2 + days * DAY):
        state["clock"] = clock
        done = rs.upkeep(state, Dice(3))
        told = done.details["notes"] if done else []
        for delta in done.deltas if done else ():
            assert rs.validate_delta(delta, state)
            state["entities"][delta.target][delta.path] = delta.value
    assert state["entities"]["pc"]["hp"] == 1  # a hero needs a rest
    return state["entities"]["foe"], told


def test_the_beaten_get_up_again_at_dawn(rs) -> None:
    assert _dawns(rs, 0)[0]["hp"] == 0  # not before one
    foe, told = _dawns(rs, 1)
    assert foe["hp"] > 0 and told == ["Thug is back on their feet."]
    whole, _ = _dawns(rs, 30)
    assert whole["hp"] == 6


@pytest.mark.parametrize(
    "foe", [{"dead": True}, {"name": "Skeleton"}, {"bleeding": {"dies_at": 99 * DAY}}]
)
def test_the_dead_and_the_bleeding_do_not_mend(rs, foe) -> None:
    assert _dawns(rs, 3, **foe)[0]["hp"] == 0


def test_a_wound_is_counted_from_the_day_it_was_dealt(rs) -> None:
    """Whole again by other means, then hurt long after: no old dawns are paid out."""
    whole, _ = _dawns(rs, 3, hp=6, _mended=0)
    assert whole["_mended"] is None


def test_no_one_mends_in_a_fight(rs) -> None:
    foe = {"kind": "character", "name": "Thug", "hp": 1, "max_hp": 6, "_mended": 0}
    pc = {"kind": "character", "name": "Hero", "hp": 9, "max_hp": 9}
    state = {
        "entities": {"pc": pc, "foe": foe},
        "party": ["pc"],
        "scene": {"location": None, "present": ["pc", "foe"]},
        "clock": 2 * DAY,
        "fight": {"first": "pcs", "round": 1},
    }
    done = rs.upkeep(state, Dice(1))
    assert done is None or not any(d.path == "hp" for d in done.deltas)


def test_the_night_right_after_a_fight_counts(rs) -> None:
    """The wound notes its day, so a first action that sleeps past dawn already heals."""
    state = {
        "entities": {"foe": {"kind": "character", "name": "Thug", "hp": 4, "max_hp": 6}},
        "clock": DAY - 600,
    }
    hurt = Changes(state)
    sheet.take_damage(hurt, "foe", 4, Dice(1), rs.pack, pc=False)
    foe = hurt["foe"]
    assert (foe["hp"], foe["_mended"]) == (0, 0)
    after = {**state, "entities": {"foe": foe}, "clock": DAY + 600, "party": ["pc"]}
    done = rs.upkeep(after, Dice(1))
    assert next(d.value for d in done.deltas if d.path == "hp") > 0


def test_a_new_wound_starts_its_own_count(rs) -> None:
    foe = {"kind": "character", "name": "Thug", "hp": 6, "max_hp": 6, "_mended": 0}
    hurt = Changes({"entities": {"foe": foe}, "clock": 9 * DAY})
    sheet.take_damage(hurt, "foe", 2, Dice(1), rs.pack, pc=False)
    assert hurt["foe"]["_mended"] == 9


def test_a_dawn_on_the_road_heals_before_the_next_action(rs) -> None:
    """A walk moves the clock after the upkeep, and the next action may start a fight."""
    mate = {"kind": "character", "name": "Mate", "hp": 0, "max_hp": 6, "_mended": 0}
    state = {
        "entities": {"mate": mate},
        "party": ["pc"],
        "scene": {"location": None, "present": ["pc", "mate"]},
        "clock": DAY + 600,
    }
    done = rs.catch_up(state, Dice(1))
    assert next(d.value for d in done.deltas if d.path == "hp") > 0
    assert done.details["notes"] == ["Mate is back on their feet."]
    assert rs.catch_up({**state, "fight": {"first": "pcs", "round": 1}}, Dice(1)) is None

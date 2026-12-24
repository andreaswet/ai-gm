"""Whom a foe goes for, and why (D-271, #989), with and without a fight board."""

from __future__ import annotations

import copy

import pytest
from test_d20_dr_ground import SAMPLE, Script, _state, _where

from aigm.dice import Dice
from aigm.ruleset import Action, Foe, Pick, Resolution
from aigm.rulesets.d20_dr import D20DR, targets, with_rules_pack
from aigm.rulesets.d20_dr.sheet import Changes, heal

FOES = (Foe("foe"),)
GRID = "P" + "." * 13 + "F"


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _two(rs: D20DR, board: bool, pc="A1", mate="C1", foe="B1", **mate_sheet) -> dict:
    """Hero acts, Mate is there too; on the board both start next to the foe."""
    state = _state(rs, pc, foe)
    state["entities"]["mate"] = {
        "kind": "character",
        **rs.new_character({"name": "Mate"}),
        **{"hp": 30, "max_hp": 30, **mate_sheet},
    }
    state["party"] = ["pc", "mate"]
    state["scene"] = {"present": ["pc", "mate", "foe"]}
    if board:
        state["fight"]["board"]["at"]["mate"] = [ord(mate[0]) - ord("A"), int(mate[1:]) - 1]
    else:
        del state["fight"]["board"]
    return state


def _struck(rs, state, action=None, base=None, seed=5) -> tuple[list[str], Resolution]:
    action = action or Action("freeform", "pc", foes=FOES)
    told = rs.resolve_attacks(action, base or Resolution(True, ""), state, Dice(seed), "after")
    return [row.get("target", "Hero") for row in told.details["attacks"]], told


both = pytest.mark.parametrize("board", [True, False], ids=["board", "no board"])


@both
def test_with_nothing_to_choose_by_it_strikes_who_acts(rs, board):
    struck, told = _struck(rs, _two(rs, board))
    assert struck == ["Hero"]
    assert not any("goes for" in note for note in told.details.get("notes", ()))


@both
def test_it_turns_on_whoever_hurt_it_last(rs, board):
    state = _two(rs, board)
    hit = Resolution(True, "", details={"hurt": ["foe"]})
    _, told = _struck(rs, state, Action("attack", "mate", {"target": "foe"}, FOES), hit)
    state["fight"] = [d for d in told.deltas if d.target == "@fight"][-1].value
    struck, told = _struck(rs, state)  # the next turn is Hero's
    assert struck == ["Mate"]
    assert "Thug goes for Mate, who hurt it last." in told.details["notes"]


def test_an_action_says_whom_it_hurt_and_healing_a_foe_does_not_count(rs):
    state = _two(rs, False)
    state["entities"]["pc"]["weapon"] = "Club"
    blow = Action("attack", "pc", {"target": "foe"}, FOES)
    hits = [rs.resolve(blow, state, Dice(seed)) for seed in range(12)]
    assert all((r.details.get("hurt") == ["foe"]) is r.success for r in hits)
    assert len({r.success for r in hits}) == 2
    state["entities"]["foe"]["hp"] = 10
    changes = Changes(state)
    heal(changes, "foe", 6)
    assert targets.hurt(state, changes, Resolution(True, "", changes.deltas)) == []


@both
def test_it_goes_for_who_used_magic_the_turn_before(rs, board):
    state = _two(rs, board)
    _, told = _struck(rs, state, Action("pray", "mate", {}, FOES))
    state["fight"] = [d for d in told.deltas if d.target == "@fight"][-1].value
    state["fight"]["first"] = "foes"  # so they act before Hero does anything
    stub = Action("freeform", "pc", foes=FOES)
    first = rs.resolve_attacks(stub, Resolution(True, ""), state, Dice(5), "before")
    assert [row.get("target") for row in first.details["attacks"]] == ["Mate"]
    assert "Thug goes for Mate, who just used magic." in first.details["notes"]
    _, told = _struck(rs, {**state, "fight": {**state["fight"], "foes_done": True}})
    assert "cast" not in [d for d in told.deltas if d.target == "@fight"][-1].value


@both
def test_it_goes_for_who_is_badly_wounded_but_not_for_the_fallen(rs, board):
    struck, told = _struck(rs, _two(rs, board, hp=10))
    assert struck == ["Mate"]
    assert "Thug goes for Mate, who is badly wounded." in told.details["notes"]
    assert _struck(rs, _two(rs, board, hp=0))[0] == ["Hero"]
    assert _struck(rs, _two(rs, board, hp=10, out_until=600))[0] == ["Hero"]


def test_it_strikes_who_is_beside_it_before_walking_to_who_acts(rs):
    state = _two(rs, True, pc="A1", foe="E1", mate="F1")
    struck, told = _struck(rs, state)
    assert struck == ["Mate"]
    assert "Thug goes for Mate, who is right beside it." in told.details["notes"]


def test_it_never_holds_out_for_someone_it_cannot_reach(rs):
    state = _two(rs, True, pc="A1", foe="B1", mate="O1", hp=1)
    state["fight"]["hurt"] = {"foe": "mate"}
    struck, told = _struck(rs, state)
    assert struck == ["Hero"] and not any("goes for" in n for n in told.details.get("notes", ()))
    assert _where(state, "foe") == "B1"


@both
def test_the_same_seed_gives_the_same_targets(rs, board):
    state = _two(rs, board, hp=10)
    assert _struck(rs, copy.deepcopy(state)) == _struck(rs, copy.deepcopy(state))


@both
def test_striking_back_counts_as_hurting_it(rs, board):
    state = _two(rs, board, hp=10, weapon="Club")
    state["fight"]["hurt"] = {"foe": "pc"}
    state["entities"]["pc"]["out_until"] = 600  # so it strikes Mate
    for first, phase in (("pcs", "after"), ("foes", "before")):
        fight = {**state["fight"], "first": first}
        stub = Action("freeform", "pc", foes=FOES)
        told = rs.resolve_attacks(
            stub, Resolution(True, ""), {**state, "fight": fight}, Script(20, 15, 3), phase
        )
        assert "strikes back: hit" in " ".join(told.details["notes"])
        assert [d for d in told.deltas if d.target == "@fight"][-1].value["hurt"] == {"foe": "mate"}


def test_a_luck_reroll_that_misses_forgets_the_hit(rs):
    state = _two(rs, False)
    state["entities"]["pc"].update(weapon="Club", luck=2)
    blow = Action("attack", "pc", {"target": "foe"}, FOES)
    hit = rs.resolve(blow, state, Script(15, 3))
    assert hit.details["hurt"] == ["foe"]
    again = rs.choose(blow, hit, Pick("luck", "reroll"), state, Script(2))
    assert not again.success and "hurt" not in again.details


@both
@pytest.mark.parametrize("lead_hits", [True, False])
def test_an_attack_beside_the_leads_is_remembered(rs, board, lead_hits):
    also = [
        {"actor": "mate", "kind": "attack", "success": True, "summary": "", "hurt": ["foe"]},
        {"actor": "mate", "kind": "pray", "success": True, "summary": ""},
    ]
    details = {"also": also, **({"hurt": ["foe"]} if lead_hits else {})}
    blow = Action("attack", "pc", {"target": "foe"}, FOES)
    struck, told = _struck(rs, _two(rs, board), blow, Resolution(lead_hits, "", details=details))
    assert struck == ["Mate"]
    fight = [d for d in told.deltas if d.target == "@fight"][-1].value
    assert (fight["hurt"], fight["cast"]) == ({"foe": "mate"}, ["mate"])


@both
def test_a_companions_prayer_or_blow_does_not_hide_the_heros(rs, board):
    row = {"actor": "pal", "kind": "pray", "success": True, "summary": "", "hurt": ["foe"]}
    done = Resolution(True, "", details={"hurt": ["foe"], "also": [row]})
    state = _two(rs, board, hp=10)  # badly wounded, so Mate is the one it would turn to
    struck, told = _struck(rs, state, Action("pray", "pc", {}, FOES), done)
    fight = [d for d in told.deltas if d.target == "@fight"][-1].value
    assert struck == ["Hero"]
    assert (fight["hurt"], fight["cast"]) == ({"foe": "pc"}, ["pc"])

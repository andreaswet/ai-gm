"""Where a foe wants to stand on a fight board (D-310, #917)."""

from __future__ import annotations

import copy

import pytest
from test_d20_dr_ground import FIELD, SAMPLE, Script, _apply, _press, _state, _where

from aigm.core.board import parse_square
from aigm.dice import Dice
from aigm.ruleset import FOE_AIM, FOE_BREAKS, Action, Foe, Resolution
from aigm.rulesets.d20_dr import D20DR, with_rules_pack

# The sample pack: squares of 4 feet, 5 squares a round, so foes keep 2 squares away.
WIDE = "\n".join([FIELD] * 3)
GUN = {"attacks": [{"name": "Hand cannon", "damage": "d4", "gun": True}, {"name": "Kick"}]}


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _more(state: dict, **others: tuple[str, dict]) -> dict:
    """``state`` with more foes: a name, where each stands and its sheet."""
    for eid, (at, sheet) in others.items():
        thug = {"kind": "character", "name": eid.title(), "hp": 20, "max_hp": 20, "armor": 0}
        state["entities"][eid] = thug | sheet
        state["fight"]["board"]["at"][eid] = list(parse_square(at))
        state["fight"]["foes"].append(eid)
    return state


def _foes(rs, state, dice=None) -> tuple[dict, list[str], Resolution]:
    """The end of the hero's turn and the foes' part of the round."""
    action = Action("freeform", "pc", foes=tuple(Foe(f) for f in state["fight"]["foes"]))
    told = rs.resolve_attacks(action, Resolution(True, ""), state, dice or Dice(5), "after")
    return _apply(state, told), told.details.get("notes", []), told


def _aim(state: dict, eid: str = "foe") -> str:
    return state["fight"]["aims"][eid]["aim"]


def test_a_foe_with_a_blade_closes_in(rs):
    state, notes, told = _foes(rs, _state(rs, "A2", "E2", WIDE))
    assert _aim(state) == "close_in" and _where(state, "foe") == "B2"
    assert "Thug closes in on Hero." in notes and len(told.details["attacks"]) == 1


def test_a_shooter_backs_off_when_a_hero_closes_in_and_still_shoots(rs):
    state, notes, told = _foes(rs, _state(rs, "D2", "E2", WIDE, foe=GUN))
    assert _aim(state) == "keep_distance" and "Thug backs away." in notes
    assert _where(state, "foe") == "F2"  # two squares off, so the hero can catch it again
    assert [a["with"] for a in told.details["attacks"]] == ["Hand cannon"]
    again, notes, _ = _foes(rs, state)
    assert _where(again, "foe") == "F2" and not any("backs" in n for n in notes)


def test_a_shooter_in_a_corner_fights_where_it_stands(rs):
    state, _, told = _foes(rs, _state(rs, "N1", "O1", foe=GUN))
    assert _where(state, "foe") == "O1" and len(told.details["attacks"]) == 1


def test_a_shooter_without_a_shot_comes_closer(rs):
    short = {"attacks": [{"name": "Dart", "damage": "d4", "range": 16}]}
    state, notes, told = _foes(rs, _state(rs, "A1", "I1", foe=short))
    assert _where(state, "foe") == "E1" and len(told.details["attacks"]) == 1
    assert "Thug moves into range of Hero, 16 feet away." in notes


def test_one_who_holds_a_spot_waits_strikes_near_it_and_goes_back(rs):
    start = _state(rs, "A2", "H2", WIDE, foe={FOE_AIM: "hold"})
    state, notes, told = _foes(rs, start)
    assert _where(state, "foe") == "H2" and "Thug holds the spot." in notes
    assert "attacks" not in told.details or not told.details["attacks"]
    state["fight"]["board"]["at"]["pc"] = list(parse_square("E2"))
    state, _, told = _foes(rs, state)
    assert _where(state, "foe") == "F2" and len(told.details["attacks"]) == 1
    state["fight"]["board"]["at"]["pc"] = list(parse_square("A2"))
    state, _, _ = _foes(rs, state)
    assert _where(state, "foe") == "H2"


def test_one_who_holds_a_spot_comes_after_whoever_hurts_it_from_afar(rs):
    state = _state(rs, "A2", "H2", WIDE, foe={FOE_AIM: "hold"})
    state["fight"]["hurt"] = {"foe": "pc"}
    state, notes, _ = _foes(rs, state)
    assert _aim(state) == "close_in" and _where(state, "foe") != "H2"
    assert not any("holds" in n for n in notes)


def test_one_foe_stays_by_the_leader_until_the_leader_falls(rs):
    state = _state(rs, "A2", "K2", WIDE, foe={"leader": True, "name": "Boss", **GUN})
    state, notes, _ = _foes(rs, _more(state, guard=("N2", {}), other=("O3", {})))
    assert [_aim(state, e) for e in ("foe", "guard", "other")] == [
        "keep_distance",
        "protect",
        "close_in",
    ]
    assert "Guard stays by Boss." in notes and _where(state, "guard") == "I2"
    state["fight"]["board"]["at"]["pc"] = list(parse_square("H2"))
    near, _, _ = _foes(rs, copy.deepcopy(state))
    assert "guard" in {a["attacker"] for a in _foes(rs, state)[2].details["attacks"]}
    near["entities"]["foe"]["hp"] = 0
    assert _aim(_foes(rs, near)[0], "guard") == "close_in"


def _broken(rs, breaks="first_blood", hero="E2", first="pcs") -> dict:
    """Thug has reached its breaking point beside Hero; Other fights on."""
    foe = {FOE_BREAKS: breaks, "hp": 10}
    return _more(_state(rs, hero, "F2", WIDE, first, foe=foe), other=("D2", {}))


@pytest.mark.parametrize("breaks", ["first_blood", "half"])
def test_a_broken_foe_runs_and_is_gone_a_turn_later(rs, breaks):
    state, notes, told = _foes(rs, _broken(rs, breaks))
    assert "Thug loses heart and flees." in notes and _where(state, "foe") == "K2"
    assert {a["attacker"] for a in told.details["attacks"]} == {"other"}
    ill = copy.deepcopy(state)
    ill["entities"]["foe"]["conditions"] = {"poisoned": None}
    for shown in (state, ill):
        rows = {row.id: row.detail for row in rs.panel("pc", shown).rows}
        assert rows["foe"] == "fleeing, 24 feet away"
    assert not state["entities"]["foe"].get("fled")
    state, notes, _ = _foes(rs, state)
    assert state["entities"]["foe"]["fled"] is True and "Thug gets away." in notes
    assert state["fight"]["foes"] == ["foe", "other"]


def test_a_hero_who_goes_first_or_last_gets_one_turn_at_a_runner(rs):
    state = _broken(rs, first="foes")
    state, notes, _ = _foes(rs, state)  # it breaks as the round ends
    assert "Thug loses heart and flees." in notes and _where(state, "foe") == "F2"
    state, told = _press(rs, state, "end_turn")
    assert state["entities"]["foe"]["fled"] is True and "Thug gets away." in told.details["notes"]


def test_a_runner_with_a_hero_beside_it_stays_and_a_cornered_one_strikes(rs):
    state = _broken(rs, hero="N1")
    state["fight"]["board"]["rows"] = [FIELD]
    state["fight"]["board"]["at"] = {"pc": [13, 0], "foe": [14, 0], "other": [12, 0]}
    for _ in range(2):
        state, notes, told = _foes(rs, state)
        assert "Thug is cornered." in notes and not state["entities"]["foe"].get("fled")
        assert "foe" in {a["attacker"] for a in told.details["attacks"]}


def test_a_runner_does_not_stop_to_treat_its_wounds(rs):
    state = _broken(rs)
    state["entities"]["foe"] |= {"hp": 3, "items": {rs.pack.treatment.items[0]: 1}}
    state, notes, _ = _foes(rs, state)
    assert _where(state, "foe") == "K2" and state["entities"]["foe"]["hp"] == 3
    state["fight"]["aims"]["foe"] = {"aim": "close_in"}
    state["entities"]["foe"][FOE_BREAKS] = "never"
    told = rs.resolve_attacks(
        Action("freeform", "pc", foes=(Foe("foe"),)), Resolution(True, ""), state, Dice(5)
    )
    assert "instead of attacking" in " ".join(told.details["notes"])


def test_the_fight_ends_at_once_when_every_foe_left_runs(rs):
    state = _broken(rs)
    state["entities"]["other"]["hp"] = 0
    state, notes, told = _foes(rs, state)
    assert state["fight"] is None and state["entities"]["foe"]["fled"] is True
    assert not told.details.get("attacks") and "The fight is over." in notes


def test_breaking_points_work_without_a_board_and_replace_morale(rs):
    state = _broken(rs)
    del state["fight"]["board"]
    assert _foes(rs, copy.deepcopy(state))[0]["entities"]["foe"]["fled"] is True
    state["entities"]["foe"] |= {FOE_BREAKS: "never", "hp": 1, "morale": 2}
    state["entities"]["other"]["hp"] = 0
    state, _, _ = _foes(rs, state, Script(6, 6, 1))
    assert not state["entities"]["foe"].get("fled")
    state["entities"]["foe"][FOE_BREAKS] = "leader"
    state["entities"]["other"]["leader"] = True
    assert _foes(rs, state)[0]["entities"]["foe"]["fled"] is True


def test_the_books_morale_still_makes_foes_run_or_yield(rs):
    for way, flag in ((1, "aims"), (6, "surrendered")):
        state = _more(_state(rs, "E2", "F2", WIDE, foe={"morale": 2}), other=("D2", {"hp": 0}))
        _more(state, third=("D1", {}))
        _more(state, fourth=("D3", {"hp": 0}))
        state, notes, _ = _foes(rs, state, Script(6, 6, way))
        if flag == "aims":
            assert _aim(state) == "run"
        else:
            assert state["entities"]["foe"]["surrendered"] is True


def test_the_same_seed_gives_the_same_foe_turns(rs):
    def play() -> list:
        boss = {"leader": True, **GUN}
        state = _state(rs, "A2", "K2", WIDE, foe=boss)
        _more(state, guard=("N2", {}), post=("H1", {FOE_AIM: "hold"}), coward=("G3", {"hp": 5}))
        state["entities"]["coward"][FOE_BREAKS] = "half"
        dice, seen = Dice(7), []
        for _ in range(6):
            state, notes, _ = _foes(rs, state, dice)
            seen.append((copy.deepcopy(state), notes))
        return seen

    assert play() == play()


def test_an_old_fight_without_aims_gets_them(rs):
    state = _state(rs, "A1", "I1")
    assert "aims" not in state["fight"]
    assert _aim(_foes(rs, state)[0]) == "close_in"


def test_a_hero_behind_a_wall_does_not_keep_a_runner_there(rs):
    foe = {FOE_BREAKS: "first_blood", "hp": 10}
    state = _state(rs, "N1", "O1", foe=foe, edges={"wall": ["N1e"]})
    state, notes, _ = _foes(rs, _more(state, other=("L1", {})))
    assert _aim(state) == "run" and "Thug is cornered." not in notes
    assert _foes(rs, state)[0]["entities"]["foe"]["fled"] is True

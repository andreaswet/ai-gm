"""A hidden start foe who joins later, a battle shout, and foes who break with their leader
(D-208)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from test_foe_morale import _state, _turn
from test_start_foes import _pack

from aigm.core import FIGHT_TARGET
from aigm.dice import Dice
from aigm.ruleset import START_JOINS, Resolution
from aigm.rulesets.d20 import D20, _Changes, with_rules_pack
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import MonsterAttack
from aigm.session.settings import SettingPackError, foe_entities, load_setting_pack

RS = with_rules_pack(Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample")


def test_a_hidden_foe_joins_in_its_round_with_the_lowest_card() -> None:
    fight = fights.join(None, ["pc", "a", "boss"], ["pc"], Dice(3), late={"boss": 2})
    assert fight["joining"] == ["boss"] and "boss" not in fight["cards"]
    assert "boss" not in fight["fighters"]
    nxt = fights.next_round(fight, Dice(4))
    assert nxt["cards"]["boss"] == 1 and nxt["sprung"] == ["boss"]
    assert nxt["joining"] == [] and "late" not in nxt
    assert "sprung" not in fights.next_round(nxt, Dice(5))


def test_a_foe_hidden_until_round_three_waits_two_rounds() -> None:
    fight = fights.join(None, ["pc", "a", "boss"], ["pc"], Dice(3), late={"boss": 3})
    second = fights.next_round(fight, Dice(4))
    assert second["joining"] == ["boss"] and "boss" not in second["cards"]
    third = fights.next_round(second, Dice(4))
    assert third["cards"]["boss"] == 1 and "boss" in third["fighters"]


def test_a_start_foe_may_join_later(tmp_path: Path) -> None:
    foe = '\n[[starts.foes]]\nkind = "cutpurse"\njoins = 2\n'
    (start,) = [s for s in load_setting_pack(_pack(tmp_path, foe)).starts if s.foes]
    assert start.foes[0].joins == 2
    (boss,) = foe_entities("start", start.foes, 1)
    assert boss.attrs[START_JOINS] == 2
    assert START_JOINS not in foe_entities("start", (replace(start.foes[0], joins=1),), 1)[0].attrs


@pytest.mark.parametrize("joins", ["0", "6", '"later"'])
def test_a_bad_join_round_is_refused(tmp_path: Path, joins: str) -> None:
    pack = _pack(tmp_path, f'\n[[starts.foes]]\nkind = "cutpurse"\njoins = {joins}\n')
    with pytest.raises(SettingPackError, match="joins"):
        load_setting_pack(pack)


def _with_boss(boss_hp: int, **rook: object) -> dict:
    state = _state(hp=8, **rook)
    boss = {**state["entities"]["rook"], "name": "Boss", "leader": True, "hp": boss_hp}
    boss.pop("foe_breaks", None)
    state["entities"]["boss"] = boss
    state["scene"]["present"].append("boss")
    state["fight"]["fighters"].append("boss")
    state["fight"]["cards"]["boss"] = 3
    state["fight"]["distance"]["boss"] = 0
    return state


def test_a_foe_breaks_when_its_leader_is_down() -> None:
    out = _turn(_with_boss(0, foe_breaks="leader"), None, Dice(1))
    assert {"name": "Rook", "how": "flee", "reason": "its leader is down"} in out.details["gave_up"]
    from aigm.rulesets.d20 import monsters

    assert not monsters.cowardly({"foe_breaks": "leader", "cowardly": True, "hp": 1, "max_hp": 8})
    steady_state = _with_boss(8, foe_breaks="leader", cowardly=True)
    steady_state["entities"]["rook"]["hp"] = 3  # badly hurt, but its leader stands
    steady = _turn(steady_state, None, Dice(1))
    assert "Rook" not in [g["name"] for g in steady.details.get("gave_up", [])]
    # The setting's breaking point is applied by code, not put to the AI's morale pick.
    state = _with_boss(0, foe_breaks="leader")
    turn = RS.foe_target(RS.press("p", "hold", None, state), Resolution(True, ""), state, Dice(1))
    assert turn is None or turn.foe != "rook"


def test_a_battle_shout_gives_its_side_a_boon_until_its_next_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _with_boss(8)
    changes = _Changes(state)
    shout = MonsterAttack("Battle shout", effect="rally")
    fight, out = RS._monster_effect(
        shout, state, state["fight"], changes, "boss", "p", Dice(1), "p"
    )
    assert fight["rally"] == ["boss"] and out["log"] == ["Boss spurs its side on"]
    seen: dict[str, list[str]] = {}
    real = D20._foe_roll

    def spy(self, char, boons, *rest, **kw):  # type: ignore[no-untyped-def]
        seen[char["name"]] = list(boons)
        return real(self, char, boons, *rest, **kw)

    monkeypatch.setattr(D20, "_foe_roll", spy)
    state["fight"] = fight
    out = _turn(state, None, Dice(1))
    assert "Boss's battle shout" in seen["Rook"]  # Rook acts on card 2, before Boss
    assert "Boss's battle shout" not in seen.get("Boss", [])
    after = next(d.value for d in out.deltas if d.target == FIGHT_TARGET)
    assert not after.get("rally")  # it wore off at Boss's own turn


def test_a_start_foe_hidden_until_round_two_springs_from_hiding() -> None:
    from test_d20_fight import _attack, _fight_delta
    from test_d20_fight import _state as _fresh

    state = _fresh()
    state["entities"]["imp"][START_JOINS] = 2
    result = _attack(state, "orc", "imp")
    assert {a["attacker"] for a in result.details["attacks"]} <= {"Orc", "orc"}
    fight = _fight_delta(result).value
    assert fight["round"] == 2 and fight["cards"]["imp"] == 1 and "imp" in fight["fighters"]
    assert result.details["sprung"] == ["Imp"] and "sprung" not in fight  # said once
    assert "Imp bursts from hiding" in RS.narration_brief(result)
    assert any(
        d.target == "imp" and d.path == START_JOINS and d.value is None for d in result.deltas
    )


def test_a_hidden_start_foe_is_not_shown_in_the_scene(tmp_path: Path) -> None:
    from aigm.session import CampaignSession
    from aigm.session.providers import fake_providers

    foes = '\n[[starts.foes]]\nkind = "cutpurse"\nname = "Lurker"\njoins = 2\n'
    _pack(tmp_path, foes)
    game = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "simple_d6",
        "Ash",
        1,
        providers_factory=fake_providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
        start="ferry_brawl",
    )
    names = [v.name for v in game.scene_snapshot().present]
    assert "Lurker" not in names and "Lurker" not in str(game.scene_data())
    (lurker,) = [e for e, v in game._state.entities.items() if v.attrs.get("name") == "Lurker"]
    game._state.turn = 1  # a ruleset without late joining shows it once play is under way
    assert "Lurker" in [v.name for v in game.scene_snapshot().present]
    game._state.fight = {"fighters": [], "joining": [lurker], "late": {lurker: 2}}
    assert "Lurker" not in [v.name for v in game.scene_snapshot().present]


def test_a_slow_foe_springing_out_keeps_its_first_card(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_d20_fight import _attack, _fight_delta
    from test_d20_fight import _state as _fresh

    monkeypatch.setattr(D20, "_slow", lambda self, char: char.get("name") == "Imp")
    state = _fresh()
    state["entities"]["imp"][START_JOINS] = 2
    fight = _fight_delta(_attack(state, "orc", "imp")).value
    assert fight["cards"]["imp"] == 1


def test_a_foe_springing_out_acts_ahead_of_its_group() -> None:
    groups = {"a": "scout", "boss": "scout"}
    fight = fights.join(None, ["pc", "a", "boss"], ["pc"], Dice(3), groups, late={"boss": 2})
    nxt = fights.next_round(fight, Dice(4))
    assert nxt["cards"]["boss"] == 1 and nxt["cards"]["a"] != 1


def test_a_battle_shout_also_helps_a_free_attack(monkeypatch: pytest.MonkeyPatch) -> None:
    state = _with_boss(8)
    state["fight"]["rally"] = ["boss"]
    seen: list[list[str]] = []
    real = D20._foe_roll

    def spy(self, char, boons, *rest, **kw):  # type: ignore[no-untyped-def]
        seen.append(list(boons))
        return real(self, char, boons, *rest, **kw)

    monkeypatch.setattr(D20, "_foe_roll", spy)
    RS._free_blow(_Changes(state), state, state["fight"], "rook", "p", Dice(1), [], {})
    assert seen == [["Boss's battle shout"]]


def test_two_battle_shouts_last_until_each_shouter_s_next_turn() -> None:
    state = _with_boss(8)
    changes = _Changes(state)
    shout = MonsterAttack("Battle shout", effect="rally")
    fight, _ = RS._monster_effect(shout, state, state["fight"], changes, "boss", "p", Dice(1), "p")
    fight, _ = RS._monster_effect(shout, state, fight, changes, "rook", "p", Dice(1), "p")
    assert fight["rally"] == ["boss", "rook"]
    assert RS._rally(fight, changes, "rook") == ["Boss's battle shout"]
    assert RS._rally(fight, changes, "boss") == ["Rook's battle shout"]
    changes.set("boss", "hp", 0)  # a fallen shouter's shout ends with it
    assert RS._rally(fight, changes, "rook") == []


def test_a_foe_still_hiding_is_left_out_of_the_narration() -> None:
    from test_d20_fight import _attack
    from test_d20_fight import _state as _fresh

    state = _fresh()
    state["entities"]["imp"][START_JOINS] = 3
    result = _attack(state, "orc", "imp")
    brief = RS.narration_brief(result)
    assert "Imp" not in brief


def test_a_foe_still_hiding_holds_its_square_but_is_not_shown() -> None:
    from test_d20_board import RS as BOARD_RS
    from test_d20_board import _state as _board_state

    state = _board_state(pc=(1, 1), orc=(8, 3))
    state["fight"]["late"] = {"orc": 3}
    assert "orc" in fights.standing(state["fight"])  # nobody else stops on its square
    view = BOARD_RS.fight_board(state)
    assert view is not None and "orc" not in view[1]


def test_many_hidden_foes_leave_a_card_for_each_hero() -> None:
    foes = [f"g{i}" for i in range(12)]
    fight = fights.join(None, ["pc", *foes], ["pc"], Dice(3), late=dict.fromkeys(foes, 2))
    nxt = fights.next_round(fight, Dice(4))
    assert "pc" in nxt["cards"] and max(nxt["cards"].values()) <= fights.CARDS

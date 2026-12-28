"""Sea fights for the d20_dr ruleset (D-123, D-124, issue #484)."""

from __future__ import annotations

import copy
import shutil
from dataclasses import asdict, replace
from pathlib import Path

import pytest
from aigm_d20_dr import D20DR, hexes, seafight, with_rules_pack
from aigm_d20_dr.chart import SeaChart
from aigm_d20_dr.sheet import Changes

from aigm.core import GameState
from aigm.core.weather import Weather, made
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, IntentError, RulesPackError, StateDelta

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "d20_dr-sample"


class Script(Dice):
    """Dice that show the given numbers in order, then fall back to seeded rolls."""

    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if self.values:
            out = tuple(self.values.pop(0) for _ in range(count))
            assert all(1 <= v <= sides for v in out), (label, out, sides)
            self.log.append(Roll(label, sides, out))
            return out
        return super().roll(count, sides, label)


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, mine: dict | None = None, theirs: dict | None = None) -> dict:
    pcs = {
        pc: {"kind": "character", **rs.new_character({"name": pc.title()}), "own_ship": "gull"}
        for pc in ("ann", "bo")
    }
    return {
        "entities": {
            **pcs,
            "sea": {"kind": "place", "name": "The sea", "scale": "region"},
            "gull": {
                "kind": "place",
                "name": "The Gull",
                "scale": "area",
                "inside": "sea",
                "ship": {"type": "cog", **(mine or {})},
            },
            "raven": {
                "kind": "place",
                "name": "The Raven",
                "scale": "area",
                "inside": "sea",
                "ship": {"type": "cog", **(theirs or {})},
            },
        },
        "party": ["ann", "bo"],
        "scene": {"location": "gull", "present": ["ann", "bo"]},
        "clock": 0,
    }


def _turn(rs, state, dice, **params):
    return rs.resolve(Action("ship_turn", "ann", params), state, dice)


def _fight(result) -> dict | None:
    return next((d.value for d in result.deltas if d.target == "@fight"), None)


def _with_fight(state: dict, result) -> dict:
    out = copy.deepcopy(state)
    out["fight"] = _fight(result)
    for d in result.deltas:
        if d.target == "@clock":
            out["clock"] += d.value
        if d.target in out["entities"] and d.op == "set" and "." not in d.path:
            out["entities"][d.target][d.path] = d.value
    return out


def _sail(rs, state, fight_now, dice) -> seafight.Sail:
    return seafight.Sail(rs.pack, rs.pack.sea, Changes(state), copy.deepcopy(fight_now), dice)


def test_the_pack_reads_the_sea(rs):
    sea = rs.pack.sea
    assert (sea.width, sea.height, sea.range, sea.dr) == (14, 10, 12, 12)
    assert [r.effect for r in sea.sinking][-1] == "magazine"


def test_a_bad_sinking_effect_is_refused(tmp_path):
    folder = tmp_path / "pack"
    shutil.copytree(SAMPLE, folder)
    manifest = folder / "rules.toml"
    manifest.write_text(manifest.read_text().replace('effect = "magazine"', 'effect = "boom"'))
    with pytest.raises(RulesPackError, match="effect"):
        with_rules_pack(folder)


def test_boards_are_made_by_code_and_keep_the_lanes_clear(rs):
    sea = rs.pack.sea
    board = seafight.make_board(sea, "rocks", Dice(3))
    blocked = [
        (x, y) for y in range(board.height) for x in range(board.width) if not board.is_open((x, y))
    ]
    assert len(blocked) == 6
    assert all(abs(y - sea.height // 2) > 1 for _, y in blocked)
    assert seafight.make_board(sea, "rocks", Dice(3)) == board
    assert seafight.make_board(sea, None, Dice(3)).rows == ("." * 14,) * 10


def test_the_beam_arcs():
    at = (5, 5)
    for facing in range(6):
        ahead = hexes.neighbour(hexes.neighbour(at, facing), facing)
        assert not seafight.in_arc(at, facing, ahead)
        side = hexes.neighbour(hexes.neighbour(at, facing + 2), facing + 1)
        assert seafight.in_arc(at, facing, side)


def test_the_first_turn_starts_the_fight_and_the_enemy_answers(rs):
    state = _state(rs)
    result = _turn(rs, state, Dice(4), target="raven", moves=["ahead"])
    assert result.success
    fight_now = _fight(result)
    assert fight_now["sea"] and fight_now["party_ship"] == "gull" and fight_now["foes"] == ["raven"]
    assert set(fight_now["ships"]) == {"gull", "raven"}
    assert fight_now["round"] == 2
    assert "A sea fight with The Raven begins." in result.details["notes"]
    for delta in result.deltas:
        if delta.target != "@fight":
            assert rs.validate_delta(delta, state), delta


def test_a_fight_needs_the_party_aboard_its_own_ship(rs):
    state = _state(rs)
    state["entities"]["ann"]["own_ship"] = None
    assert not _turn(rs, state, Dice(1), target="raven", moves=["ahead"]).success
    with pytest.raises(IntentError):
        _turn(rs, _state(rs), Dice(1), target="gull", moves=["ahead"])


def test_moves_follow_the_book(rs):
    state = _state(rs)
    fight_now = seafight.start(rs.pack.sea, "gull", ["raven"], ["ann", "bo"], None, Dice(1))
    sail = _sail(rs, state, fight_now, Dice(1))
    with pytest.raises(IntentError, match="at least one"):
        sail.move("gull", [], 0, 0)
    with pytest.raises(IntentError, match="once in each hex"):
        sail.move("gull", ["port", "port", "ahead"], 0, 0)
    with pytest.raises(IntentError, match="no turns left"):
        sail.move("gull", ["port", "ahead", "port", "ahead", "port", "ahead"], 0, 0)
    start = seafight._hex(sail.spot("gull"))
    moved = sail.move("gull", ["ahead"] * 9, 0, 0)  # a cog's speed is 3: the rest is cut
    assert moved == 3 and hexes.distance(start, seafight._hex(sail.spot("gull"))) == 3
    sail.move("gull", ["starboard", "ahead", "starboard", "ahead"], 0, 1)
    assert sail.spot("gull")["facing"] == 4


def test_an_anchored_ship_stays_put(rs):
    state = _state(rs)
    fight_now = seafight.start(rs.pack.sea, "gull", ["raven"], ["ann"], None, Dice(1))
    fight_now["ships"]["gull"]["anchored"] = True
    sail = _sail(rs, state, fight_now, Dice(1))
    assert sail.move("gull", [], 0, 0) == 0
    with pytest.raises(IntentError, match="anchored"):
        sail.move("gull", ["ahead"], 0, 0)


def _alongside(rs, state):
    """A fight with the Raven two hexes off the Gull's starboard beam."""
    fight_now = seafight.start(rs.pack.sea, "gull", ["raven"], ["ann", "bo"], None, Dice(1))
    gull = (4, 5)
    fight_now["ships"]["gull"] = {"at": hexes.hex_name(gull), "facing": 0}
    side = hexes.neighbour(hexes.neighbour(gull, 2), 2)
    fight_now["ships"]["raven"] = {"at": hexes.hex_name(side), "facing": 0}
    return fight_now


def test_broadsides_hit_soak_and_crit(rs):
    state = _state(rs)
    sail = _sail(rs, state, _alongside(rs, state), Script(15, 5, 4, 1))
    sail.fire("gull", "broadsides", "raven", "ann")  # d20 15, 2d6 = 9, hull d2 = 1
    assert sail.block("raven")["hp"] == 32
    sail = _sail(rs, state, _alongside(rs, state), Script(20, 5, 4, 1))
    sail.fire("gull", "broadsides", "raven", None)  # crit: 18 less the hull's 1, then a tier down
    block = sail.block("raven")
    assert block["armor"] == 0 and block["hp"] == 23


def test_a_fumble_misfires_until_repaired(rs):
    state = _state(rs)
    sail = _sail(rs, state, _alongside(rs, state), Script(1))
    sail.fire("gull", "broadsides", "raven", None)
    assert sail.block("gull")["misfired"] == ["broadsides"]
    with pytest.raises(IntentError, match="misfired"):
        seafight._party_fire(sail, "gull", "broadsides", "raven", None)
    sail.dice = Script(18)
    seafight._repair(sail, "gull", "ann")
    assert sail.block("gull")["misfired"] == []


def test_repairs_stop_at_half_the_hull(rs):
    state = _state(rs, mine={"hp": 18})
    sail = _sail(rs, state, _alongside(rs, state), Script(18, 6))
    seafight._repair(sail, "gull", "ann")
    assert sail.block("gull")["hp"] == 20


def test_broadsides_need_the_target_off_a_side(rs):
    state = _state(rs)
    fight_now = _alongside(rs, state)
    fight_now["ships"]["raven"]["at"] = hexes.hex_name((4, 1))  # dead ahead
    sail = _sail(rs, state, fight_now, Dice(1))
    with pytest.raises(IntentError, match="side"):
        seafight._party_fire(sail, "gull", "broadsides", "raven", None)
    seafight._party_fire(sail, "gull", "small_arms", "raven", None)  # small arms fire anywhere


def test_a_derelict_sinks_or_blows_up(rs):
    state = _state(rs, theirs={"hp": 0})
    sail = _sail(rs, state, _alongside(rs, state), Script(5))
    sail.hurt("raven", 3, "shot")
    assert sail.spot("raven")["sunk"] and sail.block("raven")["sunk"]
    state = _state(rs, mine={"hp": 0})
    sail = _sail(rs, state, _alongside(rs, state), Script(8))
    sail.hurt("gull", 3, "shot")
    assert all(sail.changes[pc]["dead"] for pc in ("ann", "bo"))
    state = _state(rs, theirs={"hp": 0})
    sail = _sail(rs, state, _alongside(rs, state), Script(3, 2))
    sail.hurt("raven", 3, "shot")
    assert sail.spot("raven")["sinks_at"] == 3 and not sail.spot("raven").get("sunk")


def test_the_fight_ends_when_no_enemy_can_fight(rs):
    state = _state(rs, theirs={"hp": 1})
    fight_now = _alongside(rs, state)
    state["fight"] = fight_now
    # Party first (6 vs 1), broadsides 20 then 6+6 doubled, hull d2 1: the Raven is a derelict.
    orders = [{"order": "drop_anchor"}, {"order": "broadsides"}]
    result = _turn(rs, state, Script(6, 1, 20, 6, 6, 1), moves=[], orders=orders)
    assert result.success
    assert _fight(result) is None
    assert "The sea fight is over." in result.details["notes"]


def test_too_many_or_repeated_orders_are_refused(rs):
    state = _state(rs)
    state["fight"] = _alongside(rs, state)
    with pytest.raises(IntentError, match="once"):
        _turn(
            rs, state, Dice(1), moves=["ahead"], orders=[{"order": "repair"}, {"order": "repair"}]
        )
    with pytest.raises(IntentError, match="at most"):
        _turn(
            rs,
            state,
            Dice(1),
            moves=["ahead"],
            orders=[{"order": "repair"}, {"order": "full_sail"}, {"order": "come_about"}],
        )


def test_the_enemy_turns_to_bring_its_guns_to_bear(rs):
    state = _state(rs)
    fight_now = seafight.start(rs.pack.sea, "gull", ["raven"], ["ann"], None, Dice(1))
    sail = _sail(rs, state, fight_now, Dice(2))
    seafight.enemy_turn(sail, "raven", "gull")
    raven, gull = sail.spot("raven"), sail.spot("gull")
    at = seafight._hex(raven)
    assert seafight.in_arc(at, raven["facing"], seafight._hex(gull))
    assert any("broadsides" in n for n in sail.changes.notes)


def test_a_sea_fight_is_replayable(rs):
    state = _state(rs)
    one = _turn(rs, state, Dice(9), target="raven", moves=["ahead", "port", "ahead"])
    two = _turn(rs, state, Dice(9), target="raven", moves=["ahead", "port", "ahead"])
    assert one.deltas == two.deltas


def test_person_fight_hooks_leave_a_sea_fight_alone(rs):
    state = _state(rs)
    state["fight"] = _alongside(rs, state)
    action = Action("ship_turn", "ann", {})
    out = rs.resolve_attacks(action, None, state, Dice(1))
    assert out.deltas == []
    assert rs.defence_choices(action, out, state, Dice(1)) == []
    assert StateDelta("set", "@fight", "", None) not in out.deltas


def test_an_enemy_that_disables_the_party_ship_first_keeps_its_damage(rs):
    state = _state(rs, mine={"hp": 1})
    state["fight"] = _alongside(rs, state)
    state["fight"]["ships"]["raven"]["anchored"] = True  # it stays put and fires
    # Initiative 1 vs 6; broadsides 15 for 12, the hull's d2 takes 1; small arms miss.
    result = _turn(rs, state, Script(1, 6, 15, 6, 6, 1, 2), moves=["ahead"])
    assert result.success
    hits = [d.value for d in result.deltas if d.target == "gull" and d.path == "ship"]
    assert hits[-1]["hp"] == 0
    assert any("turn is lost" in n for n in result.details["notes"])


def test_a_ship_due_to_sink_sinks_when_the_fight_ends(rs):
    state = _state(rs, theirs={"hp": 0})
    fight_now = _alongside(rs, state)
    fight_now["ships"]["raven"]["sinks_at"] = 9
    sail = _sail(rs, state, fight_now, Dice(1))
    assert not seafight.end_round(sail)
    assert sail.spot("raven")["sunk"]


def test_a_pc_who_cannot_act_gives_no_order(rs):
    state = _state(rs)
    state["entities"]["bo"]["dead"] = True
    state["fight"] = _alongside(rs, state)
    orders = [{"order": "drop_anchor"}, {"order": "repair", "by": "bo"}]
    with pytest.raises(IntentError, match="bo"):
        _turn(rs, state, Script(6, 1), moves=[], orders=orders)


def test_an_enemy_stops_firing_once_the_party_ship_sinks(rs):
    state = _state(rs, mine={"hp": 0})
    fight_now = _alongside(rs, state)
    fight_now["ships"]["raven"]["anchored"] = True
    sail = _sail(rs, state, fight_now, Script(15, 3, 3, 1, 5))  # broadsides hit; sinks now
    seafight.enemy_turn(sail, "raven", "gull")
    assert sail.spot("gull")["sunk"]
    assert not any(sail.changes[pc].get("dead") for pc in ("ann", "bo"))
    assert not any("small arms" in n for n in sail.changes.notes)


def test_a_shot_at_a_ship_sunk_this_turn_holds_fire(rs):
    state = _state(rs, theirs={"hp": 0})
    state["fight"] = _alongside(rs, state)
    state["fight"]["ships"]["gull"]["anchored"] = True
    orders = [{"order": "broadsides"}, {"order": "small_arms"}]
    # Party first; broadsides 15 for 5, hull 1; the derelict rolls 5 on sinking: down now.
    result = _turn(rs, state, Script(6, 1, 15, 3, 3, 1, 5), moves=[], orders=orders)
    assert result.success
    assert any("hold fire" in n for n in result.details["notes"])
    assert _fight(result) is None


def test_a_sunk_ship_fights_no_more(rs):
    state = _state(rs, mine={"sunk": True, "hp": 0})
    assert not _turn(rs, state, Dice(1), target="raven", moves=["ahead"]).success
    state = _state(rs, theirs={"sunk": True, "hp": 0})
    with pytest.raises(IntentError, match="sunk"):
        _turn(rs, state, Dice(1), target="raven", moves=["ahead"])
    fight_now = _alongside(rs, state)
    assert not _sail(rs, state, fight_now, Dice(1)).afloat("raven")


def test_no_orders_after_sailing_off_the_board(rs):
    state = _state(rs)
    fight_now = _alongside(rs, state)
    fight_now["ships"]["gull"] = {"at": "A1", "facing": 0}
    fight_now["ships"]["raven"]["at"] = "A3"
    sail = _sail(rs, state, fight_now, Dice(1))
    seafight.party_turn(
        sail, "ann", {"moves": ["ahead"], "orders": [{"order": "small_arms"}]}, ["ann"]
    )
    assert sail.spot("gull")["gone"]
    assert sail.block("raven")["hp"] == 40


def test_initiative_with_clumsy_ships(rs):
    state = _state(rs, mine={"agility": -3}, theirs={"agility": -3})
    sail = _sail(rs, state, _alongside(rs, state), Script(2, 1))
    assert seafight.initiative(sail, "gull")


def test_other_actions_wait_until_the_sea_fight_ends(rs):
    state = _state(rs)
    state["fight"] = _alongside(rs, state)
    out = rs.resolve(Action("rest", "ann", {"length": "short"}), state, Dice(1))
    assert not out.success and out.deltas == []
    assert rs.panel("ann", state) is None


def test_each_turn_tells_where_the_ships_are(rs):
    state = _state(rs)
    state["fight"] = _alongside(rs, state)
    state["fight"]["ships"]["raven"]["anchored"] = True
    orders = [{"order": "drop_anchor"}]
    result = _turn(rs, state, Script(6, 1, 2, 2), moves=[], orders=orders)  # both miss
    last = result.details["notes"][-1]
    assert last.startswith("Ships: The Gull: E6 facing north, 40/40 HP (anchored)")
    assert "The Raven: G7" in last and "2 hexes to starboard (in the broadside arc)" in last


def test_the_round_goes_on_when_no_one_aboard_can_act(rs):
    state = _state(rs)
    for pc in ("ann", "bo"):
        state["entities"][pc]["dead"] = True
    state["fight"] = _alongside(rs, state)
    result = _turn(rs, state, Dice(1), moves=["forward"], orders=[{"order": "drop_anchor"}])
    assert "No one aboard can act: the ship drifts." in result.details["notes"]
    assert any(d.target == "@fight" for d in result.deltas)


def _touching(rs, state):
    """A fight with the Raven touching the Gull's starboard side."""
    fight_now = _alongside(rs, state)
    gull = hexes.parse_hex(fight_now["ships"]["gull"]["at"])
    fight_now["ships"]["raven"]["at"] = hexes.hex_name(hexes.neighbour(gull, 2))
    return fight_now


def test_big_ships_lose_attacks_as_the_hull_wears(rs):
    warship = rs.pack.ships["warship"]
    assert [warship.attacks_now("broadsides", hp, 60) for hp in (60, 41, 40, 21, 20, 0)] == [
        3,
        3,
        2,
        2,
        1,
        1,
    ]
    assert [warship.attacks_now("small_arms", hp, 60) for hp in (31, 30)] == [2, 1]
    assert rs.pack.ships["cog"].attacks_now("broadsides", 40, 40) == 1


def test_bad_attack_counts_are_refused(tmp_path):
    shutil.copytree(SAMPLE, tmp_path / "p")
    rules = tmp_path / "p" / "rules.toml"
    rules.write_text(
        rules.read_text().replace("broadsides_attacks = [3, 2, 1]", "broadsides_attacks = [0]")
    )
    with pytest.raises(RulesPackError, match="broadsides_attacks"):
        with_rules_pack(tmp_path / "p")


def test_each_pc_firing_adds_to_one_of_a_big_ships_attacks(rs):
    state = _state(rs, mine={"type": "warship"})
    state["fight"] = _alongside(rs, state)
    state["fight"]["ships"]["gull"]["anchored"] = True
    fire = [{"order": "broadsides", "by": "ann"}, {"order": "broadsides", "by": "bo"}]
    result = _turn(rs, state, Script(6, 1), moves=[], orders=fire)
    rolls = [n for n in result.details["notes"] if n.startswith("broadsides: d20")]
    assert len(rolls) >= 3  # three attacks at full HP (the Raven may answer after)
    with pytest.raises(IntentError, match="3 attack"):
        _turn(rs, state, Script(6, 1), moves=[], orders=fire + [{"order": "broadsides"}] * 2)


def test_ramming_hurts_both_ships(rs):
    state = _state(rs)
    sail = _sail(rs, state, _touching(rs, state), Script(5, 1, 3, 2))
    sail.spot("gull")["moved"] = 2
    sail.ram("gull", "raven")  # d8 5 + 2 hexes less hull 1; then d8 3 + 0 less hull 2
    assert sail.block("raven")["hp"] == 34 and sail.block("gull")["hp"] == 39


def test_a_ram_is_the_turns_only_order_and_needs_a_ship_alongside(rs):
    state = _state(rs)
    state["fight"] = _touching(rs, state)
    result = _turn(rs, state, Script(6, 1), moves=[], orders=[{"order": "ram"}])
    assert any("ram deal" in n for n in result.details["notes"])
    with pytest.raises(IntentError, match="no other crew action"):
        _turn(rs, state, Dice(1), moves=[], orders=[{"order": "ram"}, {"order": "repair"}])
    state["fight"] = _alongside(rs, state)
    with pytest.raises(IntentError, match="touching"):
        _turn(rs, state, Script(6, 1), moves=[], orders=[{"order": "ram"}])


def test_boarding_ends_the_sea_fight(rs):
    state = _state(rs)
    state["fight"] = _touching(rs, state)
    result = _turn(rs, state, Script(6, 1), moves=[], orders=[{"order": "board"}])
    assert _fight(result) is None
    notes = result.details["notes"]
    assert any("boards The Raven" in n for n in notes)
    assert "The sea fight is over." not in notes
    assert not any(n.startswith("broadsides") for n in notes)  # the Raven never fires
    after = _with_fight(state, result)
    assert after["entities"]["gull"]["ship"]["boarded"] == "raven"
    assert after["entities"]["raven"]["ship"]["boarded"] == "gull"
    for delta in result.deltas:
        if delta.target != "@fight":
            assert rs.validate_delta(delta, state), delta
    again = _turn(rs, after, Dice(1), target="raven", moves=["ahead"])
    assert not again.success and "lashed" in again.summary
    after["fight"] = {"foes": ["raven_crew"]}  # a fight on deck
    cast = [{"order": "cast_off"}]
    assert not _turn(rs, after, Dice(1), moves=[], orders=cast).success
    after["fight"] = None
    freed = _turn(rs, after, Dice(1), moves=[], orders=cast)
    assert freed.success and "casts off" in freed.summary
    free = _with_fight(after, freed) if any(d.target == "@fight" for d in freed.deltas) else after
    for d in freed.deltas:
        if d.path == "ship":
            free["entities"][d.target]["ship"] = d.value
    assert free["entities"]["gull"]["ship"]["boarded"] is None
    assert free["entities"]["raven"]["ship"]["boarded"] is None
    with pytest.raises(IntentError, match="not lashed"):
        _turn(rs, free, Dice(1), moves=[], orders=cast)


def test_something_else_is_left_to_the_gm(rs):
    state = _state(rs)
    state["fight"] = _alongside(rs, state)
    order = {"order": "something_else", "by": "bo", "what": "hide in the fog bank"}
    result = _turn(rs, state, Script(6, 1), moves=["ahead"], orders=[order])
    assert "Bo: hide in the fog bank (the GM decides how it goes)." in result.details["notes"]
    with pytest.raises(IntentError, match="what"):
        _turn(rs, state, Script(6, 1), moves=["ahead"], orders=[{"order": "something_else"}])


@pytest.fixture
def windy(tmp_path) -> D20DR:
    shutil.copytree(SAMPLE, tmp_path / "p")
    rules = tmp_path / "p" / "rules.toml"
    rules.write_text(rules.read_text().replace("wind = false", "wind = true"))
    return with_rules_pack(tmp_path / "p")


def _windy_sail(rs, state, wind: int, weather: str = "fair", **more) -> seafight.Sail:
    fight_now = _alongside(rs, state)
    fight_now["wind"], fight_now["weather"] = wind, {"effect": weather, **more}
    return _sail(rs, state, fight_now, Dice(1))


def test_the_wind_needs_its_table(tmp_path):
    shutil.copytree(SAMPLE, tmp_path / "p")
    rules = tmp_path / "p" / "rules.toml"
    text = rules.read_text().replace("wind = false", "wind = true")
    rules.write_text(text.replace("[[sea.winds]]", "[[sea.other]]"))
    with pytest.raises(RulesPackError, match="winds"):
        with_rules_pack(tmp_path / "p")


def test_point_of_sail_sets_the_speed(windy):
    state = _state(windy)  # both cogs, speed 3; the Gull faces north
    assert _windy_sail(windy, state, 3).speed_now("gull") == (3, 2)  # wind from astern
    assert _windy_sail(windy, state, 1).speed_now("gull") == (1, 2)  # close: half, at least 1
    assert _windy_sail(windy, state, 0).speed_now("gull") == (0, 1)  # in irons: one turn
    assert _windy_sail(windy, state, 3, "speed", speed=1).speed_now("gull") == (4, 2)
    assert _windy_sail(windy, state, 3, "becalmed").speed_now("gull") == (0, 1)
    assert _windy_sail(windy, state, 3, "fog", range=6).range() == 6


def test_some_ships_sail_close_to_the_wind_or_row(windy):
    state = _state(windy, mine={"type": "skiff"})  # speed 5, close at full speed, oars 2
    assert _windy_sail(windy, state, 1).speed_now("gull") == (5, 2)
    assert _windy_sail(windy, state, 0).speed_now("gull") == (2, 2)
    assert _windy_sail(windy, state, 3, "becalmed").speed_now("gull") == (2, 2)


def test_in_irons_a_ship_may_only_turn(windy):
    state = _state(windy)
    state["fight"] = _alongside(windy, state)
    state["fight"]["wind"], state["fight"]["weather"] = 0, {"effect": "fair"}
    result = _turn(windy, state, Script(6, 1, 2, 2), moves=["port"], orders=[])
    assert _fight(result)["ships"]["gull"]["at"] == state["fight"]["ships"]["gull"]["at"]
    held = _turn(windy, state, Script(6, 1, 2, 2), moves=["ahead"], orders=[])
    assert "The Gull makes only 0 hex(es)." in held.details["notes"]


def test_a_new_fight_rolls_the_wind_and_the_turn_says_so(windy):
    state = _state(windy)
    result = _turn(windy, state, Dice(4), target="raven", moves=["ahead"])
    fight_now = _fight(result)
    assert fight_now["wind"] in range(6) and fight_now["weather"] == {"effect": "fair"}
    assert result.details["notes"][-1].startswith("Wind from the ")


def test_changing_winds_and_storms(windy):
    state = _state(windy)
    sail = _windy_sail(windy, state, 3)
    sail.dice = Script(6, 6, 1)  # 12: storm, the wind now from the north
    seafight.change_winds(sail)
    assert sail.fight["weather"]["effect"] == "storm" and sail.fight["wind"] == 0
    sail.dice = Script(1, 5, 6)  # the same side again: d6 to every ship, no hull
    seafight.storm(sail)
    assert sail.block("gull")["hp"] == 35 and sail.block("raven")["hp"] == 34
    sail.dice = Script(5, 6, 2)  # 11: the wind swings round, the storm stays
    seafight.change_winds(sail)
    assert sail.fight["wind"] == 1 and sail.fight["weather"]["effect"] == "storm"


def test_a_shift_in_a_storm_can_batter_the_ships(windy):
    state = _state(windy)
    sail = _windy_sail(windy, state, 3, "storm", damage="d6")
    sail.dice = Script(5, 6, 4, 5, 6)  # 11: the wind swings round, to the same side
    seafight.change_winds(sail)
    assert sail.block("gull")["hp"] == 35 and sail.block("raven")["hp"] == 34


def test_a_storm_that_wrecks_the_party_ship_keeps_its_harm(windy):
    state = _state(windy, mine={"hp": 1})
    state["fight"] = _alongside(windy, state)
    state["fight"]["wind"], state["fight"]["weather"] = 3, {"effect": "storm", "damage": "d6"}
    result = _turn(windy, state, Script(4, 5, 1, 6, 1), moves=["ahead"], orders=[])
    notes = result.details["notes"]
    assert "The Gull is a derelict: the turn is lost." in notes
    assert _with_fight(state, result)["entities"]["gull"]["ship"]["hp"] == 0


def test_ship_traits_are_checked(tmp_path):
    shutil.copytree(SAMPLE, tmp_path / "p")
    rules = tmp_path / "p" / "rules.toml"
    rules.write_text(rules.read_text().replace('traits = ["monster"]', 'traits = ["dragon"]'))
    with pytest.raises(RulesPackError, match="traits"):
        with_rules_pack(tmp_path / "p")


def test_winds_of_hell_ignore_the_wind(windy):
    state = _state(windy, theirs={"type": "ghost_cog"})
    sail = _windy_sail(windy, state, 0, "becalmed")  # in irons and becalmed
    sail.spot("raven")["facing"] = 0
    assert sail.speed_now("raven") == (3, 2) and sail.point("raven") is None


def test_undead_fortitude_holds_at_one_hp(rs):
    state = _state(rs, theirs={"type": "ghost_cog", "hp": 3})
    # 16 + skill 1, less 5 for a hull at a quarter or less = DR 12
    sail = _sail(rs, state, _alongside(rs, state), Script(16))
    sail.hurt("raven", 5, "A shot")
    assert sail.block("raven")["hp"] == 1
    sail = _sail(rs, state, _alongside(rs, state), Script(15))
    sail.hurt("raven", 5, "A shot")
    assert sail.block("raven")["hp"] == 0


def test_a_terrifying_foe_freezes_the_crew_until_morale_holds(rs):
    state = _state(rs, theirs={"type": "ghost_cog"})
    orders = [{"order": "full_sail"}]
    frozen = _turn(rs, state, Script(6, 1, 1, 1), target="raven", moves=["ahead"], orders=orders)
    notes = frozen.details["notes"]
    assert "Morale 3: the crew is frozen with terror." in notes
    assert not any(n.startswith("full sail") for n in notes)
    assert _fight(frozen)["terrified"] is True
    state["fight"] = _fight(frozen)
    steady = _turn(rs, state, Script(6, 1, 2, 1, 15), moves=["ahead"], orders=orders)
    assert "Morale 4: the crew masters its fear." in steady.details["notes"]
    assert "terrified" not in _fight(steady)


def test_a_sea_beast_closes_in_rams_and_dies_at_zero(rs):
    state = _state(rs, theirs={"type": "sea_beast"})
    fight_now = _alongside(rs, state)
    sail = _sail(rs, state, fight_now, Script(4, 4, 1))  # beast 2d8 = 8 + moved, Gull's hull 1
    seafight.enemy_turn(sail, "raven", "gull")
    gull, raven = (
        hexes.parse_hex(sail.spot("gull")["at"]),
        hexes.parse_hex(sail.spot("raven")["at"]),
    )
    assert hexes.distance(gull, raven) == 1
    assert sail.block("gull")["hp"] < 40  # the beast rammed
    assert not any(n.startswith("broadsides") for n in sail.changes.notes)
    sail.hurt("raven", 99, "A broadside")
    assert not sail.afloat("raven")
    assert any("is slain" in n for n in sail.changes.notes)
    state["fight"] = _touching(rs, state)
    with pytest.raises(IntentError, match="beast"):
        _turn(rs, state, Script(6, 1), moves=[], orders=[{"order": "board"}])


def test_a_failed_morale_roll_stands_when_it_spoils_the_plan(rs):
    state = _state(rs, theirs={"type": "ghost_cog"})
    state["fight"] = {**_touching(rs, state), "terrified": True}
    result = _turn(rs, state, Script(6, 1, 1, 1), moves=[], orders=[{"order": "ram"}])
    notes = result.details["notes"]
    assert "Morale 3: the crew is frozen with terror." in notes
    assert any(n.startswith("The crew can't carry out the orders") for n in notes)
    assert _fight(result)["terrified"] is True


def test_the_hex_board_for_the_ai_and_the_play_page(windy):
    from aigm_d20_dr.chart import sea_of

    from aigm.core import GameState

    chart = windy.own_systems()
    state = _state(windy)
    calm = GameState.from_json(state)
    assert chart.board(calm) is None and chart.board_text(calm) is None
    state["fight"] = _alongside(windy, state)
    state["fight"]["wind"], state["fight"]["weather"] = 0, {"effect": "fair"}
    state["entities"]["raven"]["name"] = "The <Raven>"
    at_sea = GameState.from_json(state)
    gull, raven = sea_of(at_sea).markers
    assert (gull.id, gull.hex, gull.facing, gull.party) == ("gull", (4, 5), 0, True)
    assert raven.party is False
    text = chart.board_text(at_sea)
    assert "The Gull at E6 facing north" in text and text.endswith("Wind from the north (fair).")
    board = chart.board(at_sea)
    assert board.legend[-1] == ("", "Wind from the north (fair).")
    assert "The &lt;Raven&gt;" in board.svg and "<Raven>" not in board.svg
    state["fight"]["ships"]["raven"]["sunk"] = True
    assert len(sea_of(GameState.from_json(state)).markers) == 1


def test_a_broken_crew_takes_no_orders_in_a_fight(rs):
    state = _state(rs, mine={"broken": True})
    state["fight"] = _alongside(rs, state)
    result = _turn(rs, state, Script(6, 1, 2, 2), moves=["ahead"], orders=[{"order": "full_sail"}])
    notes = result.details["notes"]
    assert "The crew has broken: it takes no orders." in notes
    assert not any(n.startswith("full sail") for n in notes)


# --- specialist crew ---


def test_a_gun_captain_lowers_the_dr_of_the_ship_attacks(rs):
    state = _state(rs, mine={"specialists": ["gunner"]})
    sail = _sail(rs, state, _alongside(rs, state), Script(9, 5, 4, 1))
    sail.fire("gull", "broadsides", "raven", None)  # 9 + skill 1 = 10 vs DR 10
    assert sail.block("raven")["hp"] == 32
    state = _state(rs, mine={"specialists": ["sots"]})
    sail = _sail(rs, state, _alongside(rs, state), Script(12))
    sail.fire("gull", "broadsides", "raven", None)  # 12 + 1 = 13 vs DR 14: drunk
    assert sail.block("raven")["hp"] == 40 and "vs DR 14" in sail.changes.notes[0]


def test_a_hard_mate_rerolls_one_failed_test_a_fight(rs):
    state = _state(rs, mine={"specialists": ["mate"]})
    sail = _sail(rs, state, _alongside(rs, state), Script(2, 15, 5, 4, 1, 3))
    sail.fire("gull", "broadsides", "raven", None)
    assert sail.block("raven")["hp"] == 32 and sail.fight["rerolls"] == {"gull": 1}
    sail.fire("gull", "broadsides", "raven", None)  # 3 misses, and no reroll is left
    assert sail.block("raven")["hp"] == 32


def test_a_storied_captain_gives_an_extra_order_even_a_repeat(rs):
    state = _state(rs, mine={"specialists": ["old_captain"]})
    assert seafight.extra_orders(rs.pack.sea, state["entities"]["gull"]["ship"]) == 1
    two = [{"order": "repair"}, {"order": "repair"}]
    assert seafight.check_turn({"orders": two}, ["ann", "bo"], 1)[1] == two
    with pytest.raises(IntentError, match="once"):
        seafight.check_turn({"orders": two}, ["ann", "bo"], 0)
    three = [{"order": "repair"}, {"order": "full_sail"}, {"order": "come_about"}]
    assert len(seafight.check_turn({"orders": three}, ["ann", "bo"], 1)[1]) == 3


def test_a_weather_witch_turns_the_wind_once_a_fight(rs):
    state = _state(rs, mine={"specialists": ["weatherwitch"]})
    fight_now = _alongside(rs, state)
    fight_now["wind"], fight_now["weather"] = 0, {"effect": "fair"}
    sail = _sail(rs, state, fight_now, Dice(1))
    seafight._turn_wind(sail, "gull", {"order": "turn_wind", "side": "south", "speed": 1})
    assert sail.fight["wind"] == 3 and sail.fight["weather"]["speed"] == 1
    with pytest.raises(IntentError, match="no one aboard"):
        seafight._turn_wind(sail, "gull", {"order": "turn_wind", "side": "north"})


def test_an_extra_order_can_fire_the_guns_again(rs):
    state = _state(rs, mine={"specialists": ["old_captain"]})
    sail = _sail(rs, state, _alongside(rs, state), Script(15, 5, 4, 1, 15, 5, 4, 1))
    volley = [{"order": "broadsides"}, {"order": "broadsides"}]
    seafight._party_volley(sail, "gull", "broadsides", volley, [None, None], [1])
    assert sail.block("raven")["hp"] == 24
    with pytest.raises(IntentError, match="1 attack"):
        seafight._party_volley(sail, "gull", "broadsides", volley, [None, None], [0])


def test_a_repeat_volley_counts_against_the_turns_orders(rs):
    state = _state(rs, mine={"specialists": ["old_captain"]})
    state["fight"] = _alongside(rs, state)
    orders = [
        {"order": "drop_anchor"},
        {"order": "broadsides"},
        {"order": "broadsides"},
        {"order": "small_arms"},
    ]
    with pytest.raises(IntentError, match="1 attack"):
        _turn(rs, state, Script(6, 1), moves=[], orders=orders)
    three = orders[:3]  # anchor, and the broadsides twice: three actions
    assert _turn(rs, state, Script(6, 1, *[10] * 9), moves=[], orders=three).success


# --- sea shanties ---


def _sing(rs, state, dice, **params):
    return rs.resolve(Action("sing", "ann", params), state, dice)


def test_songs_are_sung_by_a_crew_test_a_few_times_a_day(rs):
    known = ["mend", "run", "lucky", "jeer", "wave"]
    state = _state(rs, mine={"hp": 20, "misfired": ["broadsides"], "shanties": known})
    with pytest.raises(IntentError, match="knows these"):
        _sing(rs, state, Dice(1), shanty="cheer")
    done = _sing(rs, state, Script(15, 5), shanty="Pull Together")
    after = _with_fight(state, done)
    ship = after["entities"]["gull"]["ship"]
    assert done.success and ship["hp"] == 25 and ship["misfired"] == []
    with pytest.raises(IntentError, match="all the songs"):  # 1 + Spirit 0 a day
        _sing(rs, after, Dice(1), shanty="run")
    after["clock"] = 14_400
    bad = _sing(rs, after, Script(2), shanty="run")
    hushed = _with_fight(after, bad)
    assert not bad.success
    with pytest.raises(IntentError, match="an hour"):
        _sing(rs, hushed, Dice(1), shanty="run")
    with pytest.raises(IntentError, match="sea fight"):
        _sing(rs, hushed, Dice(1), shanty="jeer")
    fast = _with_fight(hushed, _sing(rs, hushed, Script(15, 2), shanty="lucky"))
    assert fast["entities"]["gull"]["ship"]["luck"] == 2


def test_fight_songs_work_on_the_enemy(rs):
    state = _state(rs, mine={"shanties": ["jeer", "wave"]})
    state["entities"]["ann"]["captain"] = True
    state["entities"]["ann"]["spirit"] = 1
    state["fight"] = _alongside(rs, state)
    jeer = _sing(rs, state, Script(15, 4), shanty="jeer")
    after = _with_fight(state, jeer)
    boons = after["entities"]["raven"]["ship"]["boons"]
    assert boons == [{"kind": "skill", "amount": -4, "until": 4}]
    wave = _with_fight(after, _sing(rs, after, Script(15, 5, 1), shanty="wave", side="north"))
    assert wave["entities"]["raven"]["ship"]["hp"] == 35


def test_the_ships_luck_carries_a_near_miss(rs):
    state = _state(rs, mine={"luck": 1})
    sail = _sail(rs, state, _alongside(rs, state), Script(8, 5, 4, 1))
    sail.fire("gull", "broadsides", "raven", None)  # 8 + 1 = 9 vs 12: luck lowers it by 4
    assert sail.block("raven")["hp"] == 32 and sail.block("gull")["luck"] == 0


def test_a_wave_that_ends_the_fight_clears_it(rs):
    state = _state(rs, mine={"shanties": ["wave"]}, theirs={"hp": 1})
    state["fight"] = _alongside(rs, state)
    done = _sing(rs, state, Script(15, 5), shanty="wave", side="north")
    assert _fight(done) is None and "The sea fight is over." in done.details["notes"]


def test_a_loyal_song_turns_mutiny_into_surrender(rs):
    state = _state(rs, mine={"shanties": ["cheer"], "skill": -3})
    after = _with_fight(state, _sing(rs, state, Script(20), shanty="cheer"))
    test = rs.resolve(Action("crew_morale", "ann", {}), after, Script(1, 1))
    assert not test.success
    assert "they surrender (a song keeps them from mutiny today)" in test.details["notes"][-1]


def test_malformed_song_counts_are_refused(rs):
    state = _state(rs)
    good = {"day": 1, "sung": 0, "hushed": {"mend": 600}}
    assert rs.validate_delta(StateDelta("set", "gull", "ship.songs", good), state)
    for bad in ({"hushed": ["mend"]}, {"day": "x"}, {"sung": -1}, {"other": 1}):
        assert not rs.validate_delta(StateDelta("set", "gull", "ship.songs", bad), state)


def _under(rs, sky: Weather | None, clock: int = 0) -> dict:
    state = _state(rs)
    state["clock"] = clock
    return state | ({"weather": asdict(sky)} if sky else {})


@pytest.mark.parametrize(
    ("sky", "effect", "speed"),
    [
        (made("fair", 0.2, 80), "fair", 0),
        (made("rain", 0.3, 80), "speed", 1),
        (made("cloudy", 0.1, 80), "speed", -1),
        (made("fair", 0.05, 80), "becalmed", 0),
        (made("mist", 0.2, 80), "fog", 0),
        (made("storm", 0.2, 80), "storm", 0),
        (made("norther", 0.2, 10), "speed", 1),
    ],
)
def test_a_sea_fight_has_the_climates_weather(windy, sky, effect, speed):
    result = _turn(windy, _under(windy, sky), Dice(4), target="raven", moves=["ahead"])
    held = _fight(result)["weather"]
    assert (held["effect"], held.get("speed", 0)) == (effect, speed)
    assert (held.get("range"), held.get("damage")) == {
        "fog": (6, None),
        "storm": (0, "d6"),
    }.get(effect, (held.get("range"), None))
    if effect != "storm":  # there the wind turns every round
        assert _fight(result)["wind"] == round(sky.wind_from / 60)


def test_the_picture_and_the_rules_show_one_weather(windy):
    sky = made("rain", 0.3, 80)
    result = _turn(windy, _under(windy, sky), Dice(4), target="raven", moves=["ahead"])
    state = GameState.from_json({**_state(windy), "fight": _fight(result)})
    text = "strong wind from the north-east (light rain)"
    assert SeaChart().weather(state) == replace(sky, text=text)
    assert text[1:] in result.details["notes"][-1]
    assert text[1:] in SeaChart().board_text(state)


def test_the_climates_weather_goes_on_during_a_sea_fight(windy):
    state = _under(windy, made("fair", 0.2, 80))
    state["fight"] = _fight(_turn(windy, state, Dice(4), target="raven", moves=["ahead"]))
    # The story can't roll another weather, and a small shift keeps the hex side.
    state["weather"] = asdict(made("fair", 0.2, 95))
    same = _turn(windy, state, Dice(4), moves=[], winds=True)
    assert _fight(same)["wind"] == 1 and _fight(same)["weather"]["effect"] == "fair"
    assert not any("winds" in n or "weather changes" in n for n in same.details["notes"])
    state["weather"] = asdict(made("mist", 0.2, 170))
    turned = _turn(windy, state, Dice(4), moves=[])
    assert _fight(turned)["wind"] == 3 and _fight(turned)["weather"]["range"] == 6
    note = "The weather changes. Wind from the south (misty)."
    assert note in turned.details["notes"]


def test_a_song_that_holds_the_wind_and_one_that_changes_it_beat_the_climate(windy):
    state = _under(windy, made("fair", 0.2, 80))
    state["fight"] = _fight(_turn(windy, state, Dice(4), target="raven", moves=["ahead"]))
    sail = _sail(windy, state, state["fight"], Script(1, 1))
    sail.fight["wind"], sail.fight["wind_held_until"] = 4, 600
    seafight.follow(sail, state["weather"])
    assert sail.fight["wind"] == 4
    seafight.change_winds(sail)  # 2 on the table: becalmed
    seafight.follow(sail, state["weather"])
    assert sail.fight["weather"]["effect"] == "becalmed"


def test_a_song_that_turns_the_wind_keeps_it_turned(windy):
    state = _under(windy, made("rain", 0.2, 80))
    state["fight"] = _fight(_turn(windy, state, Dice(4), target="raven", moves=["ahead"]))
    sail = _sail(windy, state, state["fight"], Script(5, 6, 5))
    seafight.change_winds(sail)  # 11 on the table: the wind turns to the fifth side
    state["fight"] = sail.fight
    after = _fight(_turn(windy, state, Dice(4), moves=["ahead"], winds=True))
    assert after["wind"] == 4 and after["weather"]["effect"] == "fair"
    text = "wind from the south-west (light rain)"
    shown = SeaChart().weather(GameState.from_json({**_state(windy), "fight": after}))
    assert (shown.text, shown.wind_from, shown.rain) == (text, 240, state["weather"]["rain"])


def test_orders_meet_the_weather_the_player_saw(windy):
    state = _under(windy, made("fair", 0.05, 80))
    state["fight"] = _fight(_turn(windy, state, Dice(4), target="raven", moves=[]))
    state["weather"] = asdict(made("fair", 0.2, 80))  # the wind is back
    for seed in range(20):  # whoever acts first
        result = _turn(windy, state, Dice(seed), moves=[])  # fine for a becalmed ship
        assert not any("can't carry out" in n for n in result.details["notes"])
        assert _fight(result)["weather"]["effect"] == "fair"


@pytest.mark.parametrize("wind_from", range(0, 360, 20))
def test_no_ship_starts_a_fight_in_irons(windy, wind_from):
    sky = made("fair", 0.2, wind_from)
    state = _under(windy, sky)
    fight_now = seafight.start(windy.pack.sea, "gull", ["raven"], [], None, Dice(1), asdict(sky))
    sail = _sail(windy, state, fight_now, Dice(1))
    assert all(sail.point(sid) != "in irons" for sid in ("gull", "raven"))
    assert sail.spot("gull")["facing"] in (1, 2) and sail.spot("raven")["facing"] in (4, 5)


def test_a_rolled_wind_starts_no_ship_in_irons(windy):
    for side in range(1, 7):
        state = _state(windy)
        fight_now = seafight.start(windy.pack.sea, "gull", ["raven"], [], None, Script(side))
        sail = _sail(windy, state, fight_now, Dice(1))
        assert fight_now["wind"] == side - 1
        assert all(sail.point(sid) != "in irons" for sid in ("gull", "raven"))


def test_ships_start_as_before_without_the_wind_rules(rs):
    ships = seafight.start(rs.pack.sea, "gull", ["raven"], [], None, Dice(1))["ships"]
    assert (ships["gull"]["facing"], ships["raven"]["facing"]) == (2, 4)


def _commanding(rs, sky: Weather, until: int = 600) -> dict:
    state = _under(rs, sky)
    state["entities"]["bo"][seafight.COMMANDS_WEATHER] = until
    state["fight"] = _fight(_turn(rs, state, Dice(4), target="raven", moves=["ahead"]))
    return state


def test_a_ritual_gives_its_caster_command_of_the_weather_for_its_hours(windy):
    state = _state(windy)
    state["entities"]["ann"] |= {"rituals": ["Call the weather"], "spirit": 3}
    done = windy.resolve(
        Action("cast_ritual", "ann", {"ritual": "Call the weather"}), state, Script(4, 15, 2)
    )
    until = next(d.value for d in done.deltas if d.path == seafight.COMMANDS_WEATHER)
    assert done.success and until == 2 * 600


@pytest.mark.parametrize(
    ("order", "note", "kind", "effect"),
    [
        ({"side": "south", "speed": 1}, "Strong wind from the south (cloudy)", "cloudy", "speed"),
        ({"sky": "rain"}, "Wind from the north-east (light rain)", "rain", "fair"),
        ({"sky": "fog", "speed": -1}, "Light wind from the north-east (misty)", "mist", "fog"),
        ({"sky": "storm"}, "(a thunderstorm)", "storm", "storm"),
    ],
)
def test_a_caster_commands_the_weather_of_a_climates_fight(windy, order, note, kind, effect):
    state = _commanding(windy, made("cloudy", 0.2, 80))
    orders = [{"order": "turn_wind", **order}]
    done = _turn(windy, state, Dice(4), moves=["ahead"], orders=orders)
    said = next(n for n in done.details["notes"] if "commands the weather" in n)
    assert said.startswith("Bo commands the weather. ") and note in said
    held = _fight(done)["weather"]
    assert (held["effect"], held["speed"]) == (effect, order.get("speed", 0))
    drawn = SeaChart().weather(GameState.from_json({**_state(windy), "fight": _fight(done)}))
    assert (
        drawn.kind == kind and seafight.wind_note(_fight(done)) + "." in done.details["notes"][-1]
    )
    later = _turn(
        windy, _with_fight(state, done), Dice(4), moves=["ahead"]
    )  # the climate stays away
    assert _fight(later)["weather"] == held


def test_the_weather_is_commanded_only_while_the_ritual_lasts(windy):
    state = _commanding(windy, made("fair", 0.2, 80), until=1)
    state["clock"] = 1
    sail = _sail(windy, state, state["fight"], Dice(1))
    orders = {"moves": ["ahead"], "orders": [{"order": "turn_wind", "side": "south", "by": "bo"}]}
    with pytest.raises(IntentError, match="no one aboard"):
        seafight.party_turn(sail, "ann", orders, ["ann", "bo"])
    sail.changes.clock = 0
    for bad in ({"sky": "snow"}, {"side": "up"}, {"speed": 2}):
        with pytest.raises(IntentError):
            seafight._command_weather(sail, "bo", bad)
    seafight._command_weather(sail, "bo", {"sky": "storm"})
    seafight._command_weather(sail, "bo", {"sky": "fair"})
    assert sail.fight["weather"]["effect"] == "fair"


@pytest.mark.parametrize("other", ["full_sail", "come_about", "repair", "small_arms"])
@pytest.mark.parametrize("named", [True, False])
@pytest.mark.parametrize("first", [True, False])
def test_a_caster_alone_can_give_another_order_too(windy, other, named, first):
    state = _under(windy, made("fair", 0.2, 80))
    state["entities"]["ann"][seafight.COMMANDS_WEATHER] = 600
    state["party"] = state["scene"]["present"] = ["ann"]
    state["fight"] = _fight(_turn(windy, state, Dice(4), target="raven", moves=["ahead"]))
    turn = {"order": "turn_wind", "sky": "rain"} | ({"by": "ann"} if named else {})
    orders = [turn, {"order": other}] if first else [{"order": other}, turn]
    sail = _sail(windy, state, state["fight"], Dice(1))
    seafight.party_turn(sail, "ann", {"moves": ["ahead"], "orders": orders}, ["ann"])
    assert sail.fight["weather"]["kind"] == "rain"


def test_a_command_leaves_the_rest_of_the_weather_as_it_was(windy):
    state = _commanding(windy, made("fair", 0.4, 80))
    sail = _sail(windy, state, state["fight"], Dice(1))
    seafight._command_weather(sail, "bo", {"sky": "rain"})
    assert (sail.fight["weather"]["effect"], sail.fight["weather"]["speed"]) == ("speed", 1)
    sail.fight["weather"] = {"effect": "becalmed", "range": 0, "speed": 0, "damage": None}
    sail.fight["wind_held_until"] = 600
    seafight._command_weather(sail, "bo", {"sky": "rain"})
    assert seafight.wind_note(sail.fight) == "Hardly any wind (light rain)"
    assert "wind_held_until" not in sail.fight
    for sky in ("fog", None):  # a fog called in a dead calm leaves it calm
        seafight._command_weather(sail, "bo", {"sky": sky})
        assert sail.range() == 6 and sail.speed_now("gull")[0] == 0
        assert seafight.wind_note(sail.fight) == "Hardly any wind (misty)"
        drawn = SeaChart().weather(GameState.from_json({**_state(windy), "fight": sail.fight}))
        assert (drawn.kind, drawn.wind) == ("mist", 0)
    seafight._command_weather(sail, "bo", {"sky": "rain"})
    assert sail.fight["weather"]["effect"] == "becalmed" and sail.range() == 12
    calm = sail.fight["weather"]
    seafight._command_weather(sail, "bo", {"sky": "storm"})
    assert sail.fight["weather"]["effect"] == "storm" and sail.speed_now("gull")[0] > 0
    sail.fight["weather"] = calm
    seafight._command_weather(sail, "bo", {"speed": 0})
    assert sail.fight["weather"]["effect"] == "fair"


def test_casting_again_never_shortens_the_command(windy):
    state = _state(windy)
    ann = {"rituals": ["Call the weather"], "spirit": 3, seafight.COMMANDS_WEATHER: 2400}
    state["entities"]["ann"] |= ann
    action = Action("cast_ritual", "ann", {"ritual": "Call the weather"})
    done = windy.resolve(action, state, Script(4, 15, 1))
    assert done.success and all(
        d.value == 2400 for d in done.deltas if d.path == seafight.COMMANDS_WEATHER
    )


# --- torn sails, fire and flooding (D-425) ---


@pytest.mark.parametrize(
    ("rolled", "harm"),
    [(1, "sails"), (2, "sails"), (3, "sails"), (4, "leak"), (5, "leak"), (6, "fire")],
)
def test_a_critical_broadside_breaks_something(rs, rolled, harm):
    state = _state(rs)
    sail = _sail(rs, state, _alongside(rs, state), Script(20, 1, 1, 1, rolled, rolled))
    sail.fire("gull", "broadsides", "raven", "ann")
    assert sail.block("raven")["harm"] == [harm]
    if harm == "sails":
        return  # a second hit destroys them, see below
    sail.break_something("raven", None)  # the same again does nothing more
    assert sail.block("raven")["harm"] == [harm]
    assert "nothing more breaks" in sail.changes.notes[-1]


def test_who_throws_for_what_breaks_and_what_never_does(rs):
    thrown = []

    class Hands(Script):
        def roll(self, count, sides, label="", by=None):
            thrown.append((label, by))
            return super().roll(count, sides, label)

    state = _state(rs)
    crit = (20, 1, 1, 1, 6)
    sail = _sail(rs, state, _alongside(rs, state), Hands(*crit, *crit, 4, 2))
    sail.hands = {"gull": "ann"}
    sail.fire("gull", "broadsides", "raven", "bo")
    sail.fire("raven", "broadsides", "gull", None)
    seafight.end_round(sail)
    by = dict(thrown)
    assert by["The Raven critical damage"] == "bo" and by["The Gull critical damage"] is None
    assert by["The Gull fire"] is None and by["The Raven fire"] is None
    thrown.clear()
    sail.dice = Hands(20, 1, 1, 1)
    sail.fire("gull", "small_arms", "raven", "ann")  # only broadsides do this
    sail.set_block("raven", hp=1, harm=[])
    sail.dice = Hands(20, 6, 6)
    sail.fire("gull", "broadsides", "raven", "ann")  # the hit makes her a derelict
    state["entities"]["raven"]["ship"] = {"type": "sea_beast"}
    beast = _sail(rs, state, _alongside(rs, state), Hands(6))
    beast.break_something("raven", "ann")
    assert beast.block("raven")["harm"] == [] and not any("critical" in w for w, _ in thrown)


def test_only_what_has_sails_can_have_them_torn(rs):
    cog = rs.pack.ships["cog"]
    boat, fort = replace(cog, wind="none", oars=3), replace(cog, speed=0)
    assert [boat.can_have(h) for h in ("sails", "leak", "fire")] == [False, True, True]
    assert not any(fort.can_have(h) for h in ("sails", "leak", "fire"))


def test_torn_sails_slow_a_ship_but_never_stop_it(windy):
    torn = {"harm": ["sails"]}
    state = _state(windy, mine=torn)  # a cog, speed 3
    assert _windy_sail(windy, state, 3).speed_now("gull") == (2, 2)
    assert _windy_sail(windy, state, 1).speed_now("gull") == (1, 2)
    assert _windy_sail(windy, state, 3, "becalmed").speed_now("gull") == (0, 1)
    assert _windy_sail(windy, state, 0).speed_now("gull") == (0, 1)
    slow = _state(windy, mine={**torn, "speed": 1})
    assert _windy_sail(windy, slow, 3).speed_now("gull") == (1, 2)
    skiff = _state(windy, mine={**torn, "type": "skiff"})  # oars 2
    assert _windy_sail(windy, skiff, 0).speed_now("gull") == (2, 2)


def test_torn_sails_that_are_hit_again_are_destroyed(rs):
    for before in ("sails", "torn_until_port"):
        state = _state(rs, theirs={"harm": [before, "fire"]})
        sail = _sail(rs, state, _alongside(rs, state), Script(3, 1, 6))
        sail.break_something("raven", None)
        assert sail.block("raven")["harm"] == ["fire", "destroyed"]
        assert "destroyed sails, at most 1 speed" in sail.changes.notes[-1]
        for _ in range(2):  # a third hit, or another fire, does nothing more
            sail.break_something("raven", None)
            assert sail.block("raven")["harm"] == ["fire", "destroyed"]
            assert "nothing more breaks" in sail.changes.notes[-1]


def test_destroyed_sails_let_a_ship_crawl(windy):
    def speed(facing, fight=None, **mine):
        sail = _windy_sail(windy, _state(windy, mine=mine), facing)
        sail.fight |= fight or {}
        return sail.speed_now("gull")

    gone = {"harm": ["destroyed"]}
    with_wind, close, irons = (3, 1, 0)
    assert speed(with_wind)[0] > 2 and speed(with_wind, **gone) == (1, 2)
    assert speed(close, **gone) == (1, 2)
    assert speed(irons, **gone) == (0, 1)  # what stops a ship still stops it
    assert speed(with_wind, {"weather": {"effect": "becalmed"}}, **gone) == (0, 1)
    assert speed(irons, type="skiff", **gone) == (2, 2)  # her oars
    assert speed(with_wind, harm=["torn_until_port"]) == speed(with_wind, harm=["sails"])


def test_destroyed_sails_count_without_the_wind_rules_too(rs):
    state = _state(rs, mine={"harm": ["destroyed"]})
    assert _sail(rs, state, _alongside(rs, state), Dice(1)).speed_now("gull") == (1, 2)


def test_destroyed_sails_get_no_better_than_torn_at_sea(rs):
    state = _state(rs, mine={"harm": ["destroyed", "leak"]})
    sail = _sail(rs, state, _alongside(rs, state), Script(18))
    seafight._repair(sail, "gull", "ann", "sails")
    assert sail.block("gull")["harm"] == ["leak", "torn_until_port"]
    seafight._repair(sail, "gull", "ann", "sails")  # no die: nothing more to do at sea
    assert sail.block("gull")["harm"] == ["leak", "torn_until_port"]
    assert "new canvas in port" in sail.changes.notes[-1]
    held = _state(rs, mine={"harm": ["torn_until_port"]})
    held["fight"] = _alongside(rs, held)
    dice = Dice(1)
    with pytest.raises(IntentError, match="new canvas in port"):
        _turn(rs, held, dice, moves=[], orders=[{"order": "repair", "mend": "sails"}])
    assert not dice.log


def test_destroyed_sails_stay_torn_after_the_battle(rs):
    for before in ("destroyed", "torn_until_port"):
        state = _state(rs, mine={"harm": [before, "fire"]}, theirs={"harm": [before], "hp": 0})
        sail = _sail(rs, state, _alongside(rs, state), Script(1))
        assert not seafight.end_round(sail)
        assert sail.block("gull")["harm"] == sail.block("raven")["harm"] == ["torn_until_port"]
        said = sum("stay torn until the ship gets" in n for n in sail.changes.notes)
        assert said == (2 if before == "destroyed" else 0)  # once for each ship, never again


def test_fire_and_water_eat_at_the_hull_until_nothing_is_left(rs):
    state = _state(rs, mine={"harm": ["leak", "fire"], "hp": 30, "armor": 3})
    sail = _sail(rs, state, _alongside(rs, state), Script(4, 2))
    assert seafight.end_round(sail)
    assert sail.block("gull")["hp"] == 24  # the hull's protection doesn't help
    state = _state(rs, theirs={"harm": ["fire", "leak"], "hp": 2})
    sail = _sail(rs, state, _alongside(rs, state), Script(4))
    assert not seafight.end_round(sail)  # a derelict: the fire goes no further
    assert sail.block("raven")["hp"] == 0 and not sail.dice.values
    assert sail.afloat("raven") and "sinks_at" not in sail.spot("raven")
    assert sail.block("raven")["harm"] == []  # and the battle is over


def test_the_crew_mends_what_the_player_picks(rs):
    broken = {"hp": 30, "misfired": ["broadsides"], "harm": ["sails", "fire", "leak"]}
    for what, harm, guns in (
        ("sails", ["fire", "leak"], ["broadsides"]),
        ("leak", ["sails", "fire"], ["broadsides"]),
        ("guns", ["sails", "fire", "leak"], []),
        (None, ["sails", "leak"], ["broadsides"]),  # not said: the fire first
    ):
        state = _state(rs, mine=broken)
        sail = _sail(rs, state, _alongside(rs, state), Script(18))
        seafight._repair(sail, "gull", "ann", what)
        block = sail.block("gull")
        assert (block["harm"], block["misfired"], block["hp"]) == (harm, guns, 30)
    sail = _sail(rs, state, _alongside(rs, state), Script(2))
    seafight._repair(sail, "gull", "ann", "fire")
    assert len(sail.block("gull")["harm"]) == 3  # a failed test mends nothing
    with pytest.raises(IntentError, match="past half"):
        _turn(rs, state, Dice(1), moves=[], orders=[{"order": "repair", "mend": "hull"}])
    whole = _state(rs, mine={"hp": 10, "harm": ["fire"]})
    sail = _sail(rs, whole, _alongside(rs, whole), Script(18, 6))
    seafight._repair(sail, "gull", "ann", "hull")
    assert sail.block("gull")["hp"] == 16 and sail.block("gull")["harm"] == ["fire"]
    with pytest.raises(IntentError, match="isn't taking on water"):
        _turn(rs, whole, Dice(1), moves=[], orders=[{"order": "repair", "mend": "leak"}])
    with pytest.raises(IntentError, match="repair mends one of"):
        seafight.check_turn({"orders": [{"order": "repair", "mend": "mast"}]}, ["ann"])


@pytest.mark.parametrize(("d20", "left"), [(20, ["leak"]), (2, ["leak", "fire"])])
def test_an_enemy_on_fire_fights_it_with_half_its_crew(rs, d20, left):
    state = _state(rs, theirs={"harm": ["leak", "fire"]})
    fight_now = _alongside(rs, state)
    fight_now["ships"]["raven"]["anchored"] = True
    sail = _sail(rs, state, fight_now, Script(d20, 2))
    seafight.enemy_turn(sail, "raven", "gull")
    assert sail.block("raven")["harm"] == left
    assert not any("small arms" in n for n in sail.changes.notes)
    assert any(n.startswith("broadsides") for n in sail.changes.notes)


def test_after_the_battle_the_crews_deal_with_the_damage(rs):
    burning = {"harm": ["fire", "sails"]}
    state = _state(rs, mine=burning, theirs={**burning, "hp": 0})
    sail = _sail(rs, state, _alongside(rs, state), Script(1))
    assert not seafight.end_round(sail)
    assert sail.block("gull")["harm"] == sail.block("raven")["harm"] == []


def test_damage_shows_while_the_crews_fight_on_deck(rs):
    burning = {"harm": ["fire"], "hp": 30}
    state = _state(rs, mine=burning, theirs=burning)
    state["fight"] = _touching(rs, state)
    boarded = _turn(rs, state, Script(6, 1), moves=[], orders=[{"order": "board"}])
    after = _with_fight(state, boarded)
    for ship in ("gull", "raven"):
        held = after["entities"][ship]["ship"]
        assert held["harm"] == ["fire"] and held.get("hp") == 30  # no more is lost
    cast = _turn(rs, after, Dice(1), moves=[], orders=[{"order": "cast_off"}])
    free = _with_fight(after, cast)
    assert all(free["entities"][s]["ship"]["harm"] == [] for s in ("gull", "raven"))


def test_the_end_of_the_fight_on_deck_ends_the_fire_too(rs):
    state = _state(rs, mine={"harm": ["fire"], "boarded": "raven"})
    foe = {"kind": "character", "name": "Pirate", "hp": 0, "max_hp": 4, "dead": True}
    state["entities"]["pirate"] = foe
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["pirate"]}
    action = Action("test", "ann", {"ability": "agility"}, foes=(Foe("pirate"),))
    base = rs.resolve(action, state, Dice(1))
    changes, _, _ = rs._round(action, base, state, Dice(1), "after", ask=False)
    assert "The fight is over." in changes.notes
    assert changes["gull"]["ship"]["harm"] == []


def test_everyone_sees_what_is_the_matter_with_a_ship(rs):
    state = _state(rs, theirs={"harm": ["sails", "fire"]})
    state["fight"] = _alongside(rs, state)
    at_sea, chart = GameState.from_json(state), rs.own_systems()
    pieces = {p.id: p.states for p in chart.board(at_sea).data.pieces}
    assert pieces == {"gull": (), "raven": ("torn sails", "on fire")}
    assert "The Raven (torn sails, on fire) at" in chart.board_text(at_sea)
    told = seafight.snapshot(_sail(rs, state, state["fight"], Dice(1)))
    assert "HP (torn sails) (on fire)" in told
    for harm, words in (("destroyed", "destroyed sails"), ("torn_until_port", "torn sails")):
        state["entities"]["raven"]["ship"]["harm"] = [harm]
        at_sea = GameState.from_json(state)
        assert {p.id: p.states for p in chart.board(at_sea).data.pieces}["raven"] == (words,)
        assert f"The Raven ({words}) at" in chart.board_text(at_sea)


def test_the_harm_of_a_ship_is_checked(rs):
    state = _state(rs)
    for value, ok in (
        (["fire"], True),
        (["fire", "fire"], False),
        (["mast"], False),
        (["sails", "torn_until_port"], False),
        (["fire", "destroyed"], True),
    ):
        assert rs.validate_delta(StateDelta("set", "gull", "ship.harm", value), state) is ok


def test_a_needless_repair_never_costs_the_other_orders(rs):
    # Refused before a die is rolled, also when the enemy would act first.
    state = _state(rs, mine={"harm": ["fire"], "misfired": ["small_arms"]})
    state["fight"] = _alongside(rs, state)
    state["fight"]["ships"]["gull"]["anchored"] = True
    dice = Dice(3)
    for wrong, why in (("hull", "past half"), ("sails", "no torn sails")):
        orders = [{"order": "repair", "mend": wrong}, {"order": "broadsides"}]
        with pytest.raises(IntentError, match=why):
            _turn(rs, state, dice, moves=[], orders=orders)
    assert not dice.log
    # Two repairs of one fire: the second does nothing, and the guns still fire.
    sail = _sail(rs, state, state["fight"], Script(18, 2))
    twice = [{"order": "repair", "mend": "fire"}] * 2 + [{"order": "broadsides"}]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(seafight, "extra_orders", lambda *_: 2)
        seafight.party_turn(sail, "ann", {"moves": [], "orders": twice}, ["ann"])
    notes = " ".join(sail.changes.notes)
    assert "isn't on fire: nothing to mend there." in notes and not sail.dice.values
    assert any(n.startswith("broadsides") for n in sail.changes.notes)


def test_a_wreck_no_longer_burns_even_when_the_fight_goes_on(rs):
    state = _state(rs, mine={"harm": ["fire", "leak", "sails"], "hp": 2})
    sail = _sail(rs, state, _alongside(rs, state), Script(4))
    assert seafight.end_round(sail)  # the enemy is still there
    assert sail.block("gull")["hp"] == 0 and sail.block("gull")["harm"] == ["sails"]
    assert "The fire deals 4 to The Gull (0 HP left)." in sail.changes.notes


def test_a_turn_with_damage_is_replayable(rs):
    state = _state(rs, mine={"harm": ["destroyed", "leak"]}, theirs={"harm": ["sails"]})
    state["fight"] = _alongside(rs, state)
    state["fight"]["ships"]["gull"]["anchored"] = True
    orders = [{"order": "repair", "mend": "sails"}, {"order": "broadsides"}]
    broken = False
    for seed in range(60):
        runs = [_turn(rs, state, Dice(seed), moves=[], orders=orders) for _ in range(2)]
        assert runs[0] == runs[1]
        broken |= "destroyed sails" in str(runs[0])
    assert broken  # some of these turns destroyed torn sails

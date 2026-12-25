"""A ship that hunts the party isn't left behind for free (D-298, issue #1059)."""

from __future__ import annotations

import copy
import dataclasses
import json

import pytest
from test_d20_dr_captain import _buttons, _met, _panel, _press
from test_d20_dr_seafight import SAMPLE

from aigm.core import GameState
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.render import _render_scene
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20_dr import D20DR, pursuit, with_rules_pack
from aigm.rulesets.d20_dr.sheet import Changes
from aigm.rulesets.d20_dr.world.pursuers import hunting, let_go_deltas, pursuers_text


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _hunted(rs: D20DR, mine: dict | None = None, theirs: dict | None = None) -> dict:
    """At sea with the Raven alongside, which won't let the Gull go."""
    state = _met(rs, mine, theirs)
    state["entities"]["raven"]["hunting"] = True
    return state


def _seed(state: dict, rs: D20DR, clear: bool) -> int:
    for seed in range(200):
        _, result = _press(rs, state, "sea:away", Dice(seed))
        if (result.details["slip"][0] == ("Break away", "clear")) == clear:
            return seed
    raise AssertionError("no such seed")


def test_a_hunter_alongside_shows_the_chance_to_break_away(rs):
    panel = _panel(rs, _hunted(rs))
    assert list(_buttons(panel)) == ["Attack", "Break away"]
    assert panel.rows[1].state == "hunts you"
    assert panel.buttons[1].roll.endswith("% to escape")
    # Any other ship alongside holds no one.
    panel = _panel(rs, _met(rs))
    assert list(_buttons(panel)) == ["Attack"] and panel.rows[1].state == ""
    beaten = _hunted(rs, theirs={"broken": True})
    assert list(_buttons(_panel(rs, beaten))) == ["Board"]


def test_no_one_rests_while_a_ship_hunts_them(rs):
    state = _hunted(rs)
    state["entities"]["ann"] |= {"hp": 1, "items": {"bandages": 1}}
    labels = list(_buttons(_panel(rs, state)))
    assert labels == ["Attack", "Break away", "Treat wounds"]
    rest = Action("rest", "ann", {"length": "short"})
    assert "won't let you go" in rs.resolve(rest, state, Dice(1)).summary
    # Nor when the ship is in no state to run (Codex on #1069).
    state["entities"]["gull"]["ship"]["broken"] = True
    assert list(_buttons(_panel(rs, state))) == ["Attack", "Treat wounds"]
    state["entities"]["raven"].pop("hunting")
    assert "Wounds" in _buttons(_panel(rs, state))
    assert rs.resolve(rest, state, Dice(1)).success


def test_a_faster_ship_gets_away_more_often(rs):
    changes = Changes(_hunted(rs))
    odds = []
    for speed in range(1, 8):
        kinds = {
            k: dataclasses.replace(t, speed=speed if k == changes["gull"]["ship"]["type"] else 4)
            for k, t in rs.pack.ships.items()
        }
        changes["raven"]["ship"]["type"] = next(
            k for k in kinds if k != changes["gull"]["ship"]["type"] and kinds[k].hp
        )
        odds.append(pursuit.chance(dataclasses.replace(rs.pack, ships=kinds), changes, "gull"))
    assert odds == sorted(odds) and odds[0] < odds[-1] and 5 <= odds[0] and odds[-1] <= 95


def test_breaking_away_leaves_every_hunter_behind(rs):
    state = _hunted(rs)
    state["entities"]["other"] = copy.deepcopy(state["entities"]["raven"])
    seed = _seed(state, rs, clear=True)
    after, result = _press(rs, state, "sea:away", Dice(seed))
    assert not after.get("fight") and rs.panel("ann", after) is None
    assert not {"in_sight_of", "hunting"} & after["entities"]["raven"].keys()
    assert not {"in_sight_of", "hunting"} & after["entities"]["other"].keys()
    assert result.details["slip"] == [("Break away", "clear")]


def test_caught_running_the_party_faces_her_guns_first(rs):
    state = _hunted(rs)
    after, result = _press(rs, state, "sea:away", Dice(_seed(state, rs, clear=False)))
    assert after["fight"]["foes"] == ["raven"] and after["fight"]["round"] == 2
    rows = result.details["slip"]
    assert rows[0] == ("Break away", "caught")
    assert not any(label in ("Broadside", "Small arms") for label, _ in rows)  # ours stay silent
    assert "The enemy acts first." in result.details["notes"]


def test_running_from_no_one_is_no_turn(rs):
    with pytest.raises(IntentError, match="no ship hunts the party"):
        rs.resolve(Action("ship_turn", "ann", {"way": "away"}), _met(rs), Dice(1))


def test_the_models_hear_that_she_hunts_only_while_she_does(rs):
    def told(state: dict) -> str:
        now = GameState.from_json(state)
        return _render_scene(now, hunting=hunting(now, rs))

    assert "won't let the party's ship sail on" in told(_hunted(rs))
    for theirs in ({"broken": True}, {"hp": 0}):
        assert "won't let" not in told(_hunted(rs, theirs=theirs))


def test_a_talk_that_ends_well_frees_the_ship(rs):
    state = GameState.from_json(_hunted(rs))
    assert "- raven: The Raven" in pursuers_text(state, rs, "$ships")
    report = {"let_go": ["raven", "gull"]}
    deltas, refused = let_go_deltas(report, state, rs)
    assert [(d.op, d.target, d.path) for d in deltas] == [("remove", "raven", "hunting")]
    assert [row for row, _ in refused] == ["gull"]
    free = GameState.from_json(_met(rs))
    assert pursuers_text(free, rs, "$ships") == "" and rs.pursuers(free.to_json()) == ()


def test_the_story_is_asked_while_she_hunts_and_can_free_the_ship(rs):
    usage = Usage(0, 0, 0.0)
    reports = [{"deltas": [], "scene": {}, "happened": "", "let_go": r} for r in ([], ["raven"])]
    story = FakeProvider([Completion("The captains talk across the water.", usage)] * 3)
    notes = FakeProvider([Completion(json.dumps(r), usage) for r in (*reports, reports[0])])
    intent = FakeProvider([Completion('{"kind": "freeform"}', usage)] * 3)
    state, held = GameState.from_json(_hunted(rs)), []
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            rs, Providers(intent, story, notes), memory, TurnPrompts.load(), "ann"
        )
        for turn in range(1, 4):
            state = pipeline.run("I offer them a toll.", state, turn).state
            held.append(rs.pursuers(state.to_json()))
    assert held == [("raven",), (), ()]
    asked = ["Ships that hunt the party" in c.messages[-1]["content"] for c in notes.calls]
    assert asked == [True, True, False]
    assert "ship sail on" in str(story.calls[0].messages)
    assert "ship sail on" not in str(story.calls[2].messages)

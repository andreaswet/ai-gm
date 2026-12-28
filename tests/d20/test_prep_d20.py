"""The parts of ``tests/test_prep.py`` that play with the d20 rules."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from test_prep import KIND, PROPOSAL, _apply, _move, _prep, _state, _threat

from aigm import registry
from aigm.core import Entity, GameState
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.plan import (
    ADVENTURE,
    BEATEN,
    CAMPAIGN,
    PLAN,
    ended,
    live_plans,
    plan_upkeep,
    plans_of,
    written_plans,
)
from aigm.pipeline.prep import (
    FAILED,
    SECRETS,
    needs_moves,
    prep_deltas,
    prep_due,
)

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
UNITS = RS.clock_units()
DAY = UNITS[-1].size
USAGE = Usage(0, 0, 0.0)


def _pipeline(memory: MemoryStore, prep: list[dict | str]) -> tuple[TurnPipeline, FakeProvider]:
    texts = [p if isinstance(p, str) else json.dumps(p) for p in prep]
    writer = FakeProvider([Completion(t, USAGE) for t in texts])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
        FakeProvider([Completion("The mill creaks.", USAGE)]),
        FakeProvider([Completion('{"deltas":[]}', USAGE)]),
        prep=writer,
    )
    return TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc"), writer


def test_a_new_campaign_without_a_pack_plan_gets_a_live_adventure_threat() -> None:
    with MemoryStore(":memory:") as memory:
        pipeline, writer = _pipeline(memory, [PROPOSAL])
        result = pipeline.run("I look around.", _state(), 1)
    after = result.state
    live = live_plans(after, None)
    assert [p.layer for p in live] == [ADVENTURE, CAMPAIGN, CAMPAIGN]
    adventure = live[0]
    assert adventure.foe == "orla_venn" and after.entities["orla_venn"].attrs["name"] == "Orla Venn"
    assert [m.day for m in adventure.moves] == [1, 3, 5]  # the opening today, then the moves
    assert after.campaign[PLAN]["live"] == ["p1-open"]  # the opening happens here, now
    assert len(after.campaign[SECRETS]) == 3
    assert "Places:\n- mill: Mill" in writer.calls[0].messages[-1]["content"]
    assert "Happening now (p1-open)" in pipeline.providers.narrator.calls[0].messages[-1]["content"]
    assert [c.role for c in result.event.llm_calls].count("prep") == 1


def test_a_beaten_threat_ends_and_the_next_one_cites_it() -> None:
    state, _ = _prep(_state(), PROPOSAL)
    state.entities["orla_venn"].attrs["dead"] = True
    state = _apply(state, plan_upkeep(state, plans_of(state, None), UNITS))
    assert ended(state) == {"p1": BEATEN}
    assert prep_due(state, None, 2)
    with MemoryStore(":memory:") as memory:
        other = _threat(kind={**KIND, "threat": "cult", "role": "fanatic"})
        pipeline, writer = _pipeline(memory, [{**PROPOSAL, "adventure": other, "campaign": []}])
        state.turn = 1
        after = pipeline.run("I rest.", state, 2).state
    new = [p for p in live_plans(after, None) if p.layer == ADVENTURE]
    assert [p.id for p in new] == ["p4"] and new[0].grew_from == ("p1",)
    assert "- p1 (adventure, ended: beaten)" in writer.calls[0].messages[-1]["content"]


def test_an_unfinished_adventure_moves_up_and_can_get_new_moves() -> None:
    state, _ = _prep(_state("inn"), {**PROPOSAL, "campaign": []})
    state.clock = 6 * DAY  # day 7: the head on day 5 passed without the party
    for _ in range(2):
        state = _apply(state, plan_upkeep(state, plans_of(state, None), UNITS))
    plan = written_plans(state)[0]
    assert plan.layer == CAMPAIGN and not any(m.final for m in plan.moves)
    assert ended(state) == {} and needs_moves(state, None) == [plan]
    more = {"threat": "p1", "moves": [_move(3)], "head": _move(40, "mill")}
    proposal = {"campaign": [], "more_moves": [more]}
    state, bad = prep_deltas_at(state, proposal, 7)
    plan = next(p for p in written_plans(state) if p.id == "p1")
    assert (
        bad == [(None, "a threat needs who")] and plan.moves[-1].final and plan.moves[-1].day == 47
    )
    assert needs_moves(state, None) == []


def prep_deltas_at(state: GameState, data: dict, today: int) -> tuple[GameState, list]:
    deltas, bad = prep_deltas(data, state, None, ["pc"], today, 9)
    return _apply(state, deltas), bad


def test_two_plans_run_side_by_side_on_the_calendar() -> None:
    state, _ = _prep(_state("ford"), PROPOSAL)
    state.clock = 2 * DAY  # day 3: the adventure's move and each campaign threat's first move
    state = _apply(state, plan_upkeep(state, plans_of(state, None), UNITS))
    done = state.campaign[PLAN]["done"]
    assert {"p1-1", "p2-1", "p3-1"} <= set(done)
    assert set(state.campaign[PLAN]["live"]) == {"p1-open", "p1-1", "p2-1", "p3-1"}


def test_replay_gives_the_same_adventure() -> None:
    with MemoryStore(":memory:") as memory:
        pipeline, _ = _pipeline(memory, [PROPOSAL])
        result = pipeline.run("I look around.", _state(), 1)
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event,
            _state(),
            ruleset=RS,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id="pc",
        )
    assert again.state.campaign == result.state.campaign


def test_a_failed_call_is_logged_and_replays_the_same() -> None:
    with MemoryStore(":memory:") as memory:
        pipeline, _ = _pipeline(memory, ["not json"])
        result = pipeline.run("I look around.", _state(), 1)
    assert result.state.campaign[FAILED] == 1
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event,
            _state(),
            ruleset=RS,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id="pc",
        )
    assert again.state.campaign == result.state.campaign


def test_a_beaten_plan_moves_no_further_and_offers_nothing_live() -> None:
    state, _ = _prep(_state(), {**PROPOSAL, "campaign": []})
    state = _apply(state, plan_upkeep(state, plans_of(state, None), UNITS))
    assert state.campaign[PLAN]["live"] == ["p1-open"]
    state.entities["orla_venn"].attrs["dead"] = True
    state.clock = 6 * DAY  # every later move's day has come
    state = _apply(state, plan_upkeep(state, plans_of(state, None), UNITS))
    assert ended(state) == {"p1": BEATEN}
    assert state.campaign[PLAN]["done"] == ["p1-open"] and state.campaign[PLAN]["live"] == []


def test_the_prep_step_reads_the_saved_story() -> None:
    from aigm.core import Event, LLMCall

    with MemoryStore(":memory:") as memory:
        for turn in range(1, 9):
            calls = [LLMCall("summary", "You came to the mill.", 0, 0, 0.0)] if turn == 5 else []
            memory.save_turn(
                Event(
                    turn=turn,
                    seed=turn,
                    player_input="",
                    action=None,
                    resolution=None,
                    narration="",
                    llm_calls=calls,
                ),
                [],
            )
        pipeline, writer = _pipeline(memory, [PROPOSAL])
        state = _state()
        state.turn = 8
        pipeline.run("I look around.", state, 1)
    assert "You came to the mill." in writer.calls[0].messages[-1]["content"]


def test_an_adventure_too_close_to_a_recent_kind_is_refused() -> None:
    state, _ = _prep(_state(), {**PROPOSAL, "campaign": []})
    assert written_plans(state)[0].kind == ("rival", "livelihood", "settlement", "schemer")
    state.entities["orla_venn"].attrs["dead"] = True
    state = _apply(state, plan_upkeep(state, plans_of(state, None), UNITS))
    again, bad = _prep(state, {**PROPOSAL, "campaign": []}, turn=2)
    assert any("differs from each recent" in r for _, r in bad)
    assert not any(p.layer == ADVENTURE for p in live_plans(again, None))
    one_off = {**PROPOSAL, "campaign": [], "adventure": _threat(kind={**KIND, "threat": "cult"})}
    _, bad = _prep(state, one_off, turn=2)
    assert any("differs from each recent" in r for _, r in bad)
    other = {**KIND, "threat": "cult", "role": "fanatic"}
    proposal = {**PROPOSAL, "campaign": [], "adventure": _threat(kind=other)}
    state, bad = _prep(state, proposal, turn=2)
    assert bad == [] and written_plans(state)[-1].kind[0] == "cult"
    _, bad = _prep(_state(), {**PROPOSAL, "adventure": _threat(kind={**KIND, "site": "moon"})})
    assert any("listed word" in r for _, r in bad)


def test_an_ended_adventure_is_told_and_the_next_prep_comes_a_turn_later() -> None:
    from aigm.pipeline.changes import change_deltas, ending_brief
    from aigm.pipeline.plan import finished

    state, _ = _prep(_state(), {**PROPOSAL, "campaign": []})
    state.turn = 4
    before = copy.deepcopy(state)
    state.entities["orla_venn"].attrs["dead"] = True
    state = _apply(state, plan_upkeep(state, plans_of(state, None), UNITS))
    state = _apply(state, change_deltas(before, state, plans_of(state, None), 1))
    assert finished(state) == {"p1": 4}
    text = ending_brief(state, plans_of(state, None), "GUIDE")
    assert text.startswith("\nGUIDE\n- The adventure ended (beaten): A rival wants the mill.")
    assert not prep_due(state, None, 4)  # the end is told first
    assert prep_due(state, None, 5)
    state.turn = 5
    assert ending_brief(state, plans_of(state, None), "GUIDE") == ""


def test_a_finished_adventure_offers_end_session_in_d20() -> None:
    from aigm.rulesets.d20.experience import goals_since

    data = {"campaign": {"plan": {"finished": {"p1": 7}}}, "entities": {}}
    assert goals_since(data, 6) == (True, False)
    assert goals_since(data, 7) == (False, False)


def test_the_closing_brief_holds_this_turn_s_changes() -> None:
    state, _ = _prep(_state(), {**PROPOSAL, "campaign": []})
    state.turn = 4
    state.entities["orla_venn"].attrs["dead"] = True
    with MemoryStore(":memory:") as memory:
        pipeline, _ = _pipeline(memory, [])
        pipeline.run("I look around.", state, 1)
    told = pipeline.providers.narrator.calls[0].messages[-1]["content"]
    ending = told.split("An adventure ended.", 1)[1]
    assert "- The adventure ended (beaten): A rival wants the mill." in ending
    assert "ended" in ending.split("A rival wants the mill.", 1)[1]  # this turn's record line


def test_a_group_the_prep_step_adds_is_kept_by_a_turn() -> None:
    group = {"name": "Red Hand", "goal": "Burn the mill.", "in_days": 9, "members": ["miller"]}
    with MemoryStore(":memory:") as memory:
        twice = {**group, "name": "red hand"}  # the same group twice is kept once
        pipeline, _ = _pipeline(memory, [{**PROPOSAL, "groups": [group, twice]}])
        after = pipeline.run("I look around.", _state(), 1).state
    assert after.entities["red_hand"].attrs["goal_day"] == 10
    assert "red_hand_2" not in after.entities


def test_a_goal_reached_today_can_get_its_next_goal_from_the_same_prep() -> None:
    state = _state()
    guild = {"name": "Guild", "goal": "Own the mill.", "goal_day": 1, "standing": {"score": 0}}
    state.add(Entity("guild", "faction", guild))
    nxt = {"group": "guild", "goal": "Own the ford.", "in_days": 5}
    with MemoryStore(":memory:") as memory:
        pipeline, _ = _pipeline(memory, [{**PROPOSAL, "group_goals": [nxt]}])
        after = pipeline.run("I look around.", state, 1).state
    attrs = after.entities["guild"].attrs
    assert (attrs["goal"], attrs["goal_day"]) == ("Own the ford.", 6)
    assert attrs["past_goals"][-1]["goal"] == "Own the mill."


def test_a_failed_roll_brings_the_adventure_s_moves_closer() -> None:
    from aigm.pipeline.plan import hasten_deltas

    state, _ = _prep(_state(), PROPOSAL)
    state = _apply(state, plan_upkeep(state, plans_of(state, None), UNITS))
    assert hasten_deltas(state, None, UNITS) == []
    state = _apply(state, hasten_deltas(state, 2, UNITS))
    adventure, *campaign = written_plans(state)
    assert [m.day for m in adventure.moves] == [1, 1, 3]  # the opening is done; never before today
    assert [m.day for m in campaign[0].moves] == [3, 91]  # a campaign threat keeps its dates


def test_the_prep_step_may_add_a_site_that_fits_its_land_and_use_it() -> None:
    from aigm.pipeline.tables import Row, Table

    state = _state()
    state.entities["vale"].attrs["description"] = "A misty river valley ringed by pines."
    hollow = {"name": "Hollow Oak", "inside": "vale", "description": "A burnt-out oak shrine."}
    move = _move(2, "hollow_oak", "Hirelings camp in the oak.")
    sites = [
        hollow,
        {**hollow, "name": "hollow oak"},  # the same name again is one site
    ]
    proposal = {**PROPOSAL, "new_sites": sites, "adventure": _threat(moves=[move], kind=KIND)}
    table = Table((Row("Natural cave"),))
    with MemoryStore(":memory:") as memory:
        pipeline, writer = _pipeline(memory, [proposal])
        pipeline.new_places, pipeline.tables = {"vale": table}, {}
        result = pipeline.run("I look around.", state, 1)
    after = result.state
    site = after.entities["hollow_oak"]
    assert (site.kind, site.attrs["inside"], site.attrs["scale"]) == ("place", "vale", "location")
    made = next(d for d in result.event.extracted if d.target == "hollow_oak" and d.op == "create")
    assert made.value["scale"] == "location"  # kept in the record, for a reopened campaign
    assert "hollow_oak" in [m.place for m in live_plans(after, None)[0].moves]
    assert "hollow_oak_2" not in after.entities
    for row, why in [
        ({**hollow, "name": "Mill"}, "already kept"),
        ({**hollow, "inside": "nowhere"}, "listed region or location"),
        ({**hollow, "description": ""}, "name and a description"),
        ({**hollow, "name": "Miller"}, "an ID the game doesn't hold"),  # a person's ID
    ]:
        _, bad = _prep(_state(), {**PROPOSAL, "new_sites": [row]})
        assert any(why in r for _, r in bad)
    asked = writer.calls[0].messages[-1]["content"]
    assert "- vale: Vale (region: A misty river valley ringed by pines.)" in asked
    assert "Site roll for a new place in this region:\nNatural cave" in asked

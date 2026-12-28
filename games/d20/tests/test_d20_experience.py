"""Marks, sessions and advancement (issue #366, D-099)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from aigm_d20 import D20, SHIFT, _Changes, experience
from aigm_d20.pack import load_rules_pack

from aigm.core import GameState
from aigm.core.delta import apply_delta
from aigm.dice import Dice, Roll
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, TurnResult
from aigm.ruleset import JSON, Action, IntentError, Pick, Resolution

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RULES = D20(load_rules_pack(SAMPLE))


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


def _state(turn: int = 7, **pc: object) -> JSON:
    """Wren (Climbing 16, Swimming 8, Tracking 12) alone, and Ash a companion."""
    wren = {"kind": "character", **RULES.new_character({"name": "Wren"}), **pc}
    ash = {"kind": "character", **RULES.new_character({"name": "Ash"}), "companion": True}
    places = {p: {"kind": "place", "name": p.title()} for p in ("inn", "mill")}
    return GameState.from_json(
        {
            "turn": turn,
            "scene": {"present": ["pc", "ash"], "location": "inn"},
            "entities": {"pc": wren, "ash": ash, **places},
        }
    ).to_json()


def _apply(state: JSON, result: Resolution) -> JSON:
    game = GameState.from_json(state)
    for delta in result.deltas:
        game = apply_delta(game, delta)
    return game.to_json()


def _test(state: JSON, skill: str, *dice: int) -> JSON:
    return _apply(
        state, RULES.resolve(Action("test", "pc", {"skill": skill}), state, Scripted(*dice))
    )


def test_a_dragon_or_demon_marks_the_skill_once_but_not_an_attribute() -> None:
    state = _test(_state(), "Climbing", 1)
    assert state["entities"]["pc"]["marks"] == ["Climbing"]
    state = _test(state, "Climbing", 20)
    assert state["entities"]["pc"]["marks"] == ["Climbing"]
    state = _test(state, "GRT", 1)
    assert state["entities"]["pc"]["marks"] == ["Climbing"]


def test_a_place_never_seen_before_counts_as_new_but_the_first_one_does_not() -> None:
    state = _test(_state(), "Climbing", 5)
    assert state["entities"]["pc"]["visited"] == ["inn"]
    assert not state["entities"]["pc"].get("session", {}).get("new_place")
    state["scene"]["location"] = "mill"
    state = _test(state, "Climbing", 5)
    assert state["entities"]["pc"]["session"]["new_place"] is True


def test_a_won_fight_counts_as_a_dangerous_foe() -> None:
    state = _state()
    changes = _Changes(state)
    experience.won(RULES, changes, {"fighters": ["pc", "ash"], "pcs": ["pc"]})
    assert changes["pc"]["session"]["foe"] and changes["ash"]["session"]["foe"]


def _end_button(state: JSON) -> object:
    return [b for b in RULES.panel("pc", state).buttons if b.id == "end_session"][0]


def _with_job(state: JSON, done_turn: int) -> JSON:
    job = {"kind": "job", "giver": "ash", "status": "done", "done_turn": done_turn}
    return {**state, "entities": {**state["entities"], "j1": job}}


def _with_mission(state: JSON, finished: int) -> JSON:
    rumors = {
        "order": ["m1"],
        "open": 1,
        "heard": ["m1"],
        "reached": [],
        "finished": {"m1": finished},
    }
    return {**state, "campaign": {"rumors": rumors}}


def test_end_session_waits_for_a_finished_goal_and_marks_a_good_place_to_stop() -> None:
    """A mission ends a session at once, a job after the least turns, and with no goal the
    button comes after twice those turns (D-159)."""
    early = _end_button(_state(turn=5))
    assert not early.enabled and early.reason == "A session ends when the party finishes a job."
    soon = _end_button(_state(turn=2))
    assert soon.reason == "A session ends when the party finishes a job, after 3 turns (2 so far)."
    with pytest.raises(IntentError, match="finishes a job"):
        RULES.press("pc", "end_session", None, _state(turn=5))
    assert not _end_button(_with_job(_state(turn=2), 1)).enabled  # a job, but too soon
    job = _end_button(_with_job(_state(turn=3), 2))
    assert job.enabled and job.label == "Job done: End session"
    mission = _end_button(_with_mission(_state(turn=1), 1))
    assert mission.enabled and mission.label == "Mission done: End session"
    late = _end_button(_state())
    assert late.enabled and late.intent and late.label == "End session"
    rested = _state(rested={"shift": 0}, clock=0)
    assert _end_button(rested).label.startswith("Good place to stop")


def test_a_lone_hero_gets_the_packs_marks_for_a_finished_mission() -> None:
    """Solo advancement (#687): with ``mission_marks``, a session ended by a mission gives a
    lone hero that many marks to place instead of the questions."""
    from dataclasses import replace

    pack = RULES.pack
    solo = D20(replace(pack, experience=replace(pack.experience, mission_marks=5)))
    state = _with_mission(_state(turn=4), 3)
    action = Action(
        "end_session", "pc", {"obstacle": [], "gave_in": [], "overcame": [], "reason": "x"}
    )
    result = solo.resolve(action, state, Dice(1))
    assert result.details["session_end"]["picks"] == [["pc", 5]]
    brave = _with_mission(_state(turn=4, weakness="Fear of heights"), 3)
    overcame = Action("end_session", "pc", {**action.params, "overcame": ["pc"]})
    kept = solo.resolve(overcame, brave, Dice(1))  # the weakness bonus still counts (D-099)
    assert kept.details["session_end"]["picks"] == [["pc", 7]]
    many = D20(replace(pack, experience=replace(pack.experience, mission_marks=99)))
    capped = many.resolve(action, state, Dice(1)).details["session_end"]["picks"]
    assert capped == [["pc", len(pack.skills)]]  # never more marks than skills to place
    group = {**state, "party": ["pc", "ash"]}  # two heroes: the questions as before
    assert RULES.resolve(action, state, Dice(1)).details["session_end"]["picks"][0][1] < 5
    assert solo.resolve(action, group, Dice(1)).details["session_end"]["picks"][0][1] < 5


def _end(state: JSON, dice: Dice, **params: object) -> Resolution:
    params = {"obstacle": [], "gave_in": [], "overcame": [], "reason": "a quiet road", **params}
    return RULES.resolve(Action("end_session", "pc", params), state, dice)


def _marks_placed(
    state: JSON, result: Resolution, dice: Dice, skill: str = "Stories"
) -> Resolution:
    """Place every mark the player must pick on ``skill`` (or the first unmarked)."""
    action = Action("end_session", "pc")
    while (offered := RULES.choices(action, result, state)) and offered[0].id == "mark":
        options = dict(offered[0].options)
        pick = skill if skill in options else next(iter(options))
        result = RULES.choose(action, result, Pick("mark", pick), state, dice)
    return result


def test_session_end_marks_picked_skills_then_rolls_each_and_starts_a_new_session() -> None:
    state = _state(marks=["Climbing"], session={"n": 1, "since": 0, "new_place": True})
    dice = Scripted(17, 5, 20, 1)
    params = {"companion_skills": [{"id": "ash", "skills": ["Stories"]}]}
    result = _end(state, dice, **params)
    assert result.details["session_end"]["rows"][0]["yes"] == [
        "took part in the session",
        "explored a new place",
    ]
    (choice,) = RULES.choices(Action("end_session", "pc"), result, state)
    assert choice.id == "mark" and "Climbing" not in dict(choice.options)
    action = Action("end_session", "pc")
    result = RULES.choose(action, result, Pick("mark", "Swimming"), state, dice)
    with pytest.raises(IntentError):
        RULES.choose(action, result, Pick("mark", "Swimming"), state, dice)
    result = RULES.choose(action, result, Pick("mark", "Tracking"), state, dice)
    assert RULES.choices(action, result, state) == []
    after = _apply(state, result)
    wren, ash = after["entities"]["pc"], after["entities"]["ash"]
    assert (wren["skills"]["Climbing"], wren["skills"]["Swimming"]) == (17, 8)
    assert wren["skills"]["Tracking"] == 13
    assert wren["marks"] == [] and wren["session"] == {"n": 2, "since": 7}
    assert ash["skills"]["Stories"] == 6 and ash["marks"] == []  # rolled a 1: no change
    assert "The session is over" in RULES.narration_brief(result)


def test_overcoming_the_weakness_gives_two_marks_and_a_new_one_after_a_full_session() -> None:
    state = _state(weakness="Afraid of deep water")
    result = _end(state, Dice(3), overcame=["pc"], gave_in=["pc"])
    assert result.details["session_end"]["picks"] == [["pc", 3]]
    after = _apply(state, result)
    assert after["entities"]["pc"].get("weakness") is None
    assert after["entities"]["pc"]["weakness_gone"] == 1
    after["entities"]["pc"]["session"] = {"n": 2, "since": 0}
    action = Action("end_session", "pc")
    result = _end(after, Dice(4))
    while (offered := RULES.choices(action, result, after)) and offered[0].id == "mark":
        result = RULES.choose(
            action, result, Pick("mark", offered[0].options[0][0]), after, Dice(4)
        )
    assert offered[0].id == "weakness"
    result = RULES.choose(action, result, Pick("weakness", text="Talks too much"), after, Dice(4))
    assert _apply(after, result)["entities"]["pc"]["weakness"] == "Talks too much"


def test_skipping_a_pick_at_the_sessions_end_leaves_the_others_theirs() -> None:
    """One hero's player goes on without choosing; nobody else loses a mark, a new weakness
    or an ability, and the session still ends (D-410)."""
    state = _state()
    chars = state["entities"]
    chars["bo"] = {"kind": "character", **RULES.new_character({"name": "Bo"})}
    state["party"] = ["pc", "bo"]
    state["scene"]["present"].append("bo")
    for hero in ("pc", "bo"):
        chars[hero].update(weakness_gone=1, session={"n": 3, "since": 0})
        chars[hero]["skills"] = dict.fromkeys(chars[hero]["skills"], 14)
    action, dice = Action("end_session", "pc"), Dice(1)
    result = _end(state, dice, grand_deed=["pc", "bo"])
    asked = []
    while offered := RULES.choices(action, result, state):
        asked.append((offered[0].id, offered[0].heroes))
        if offered[0].id == "mark" and offered[0].heroes == ("bo",):
            result = RULES.choose(action, result, Pick("mark", "Swimming"), state, dice)
        else:
            settled = RULES.decline_choice(action, result, state, dice)
            assert settled is not None
            result = settled
    order = list(dict.fromkeys(asked))
    assert order == [(c, (h,)) for c in ("mark", "weakness", "ability") for h in ("pc", "bo")]
    assert {r["name"] for r in result.details["session_end"]["rolls"]} >= {"Bo"}
    after = _apply(state, result)["entities"]
    assert [after[hero]["session"]["n"] for hero in ("pc", "bo")] == [4, 4]


@pytest.mark.parametrize(
    ("kind", "params"),
    [
        ("train", {"teacher": "pc", "skill": "Swimming", "free": True}),
        ("end_session", {"obstacle": [], "gave_in": [], "overcame": [], "reason": "x"}),
    ],
)
def test_a_companions_turn_ends_and_costs_the_heroes_no_picks(kind: str, params: JSON) -> None:
    """Nobody is asked to choose on a companion's action, so it must not wait or loop, and it
    can't close the session over the heroes' marks (D-410)."""
    state = GameState.from_json({**_state(), "party": ["pc"]})
    state.entities["pc"].attrs["skills"]["Swimming"] = 16
    before = state.entities["pc"].attrs["session"] = {"n": 3, "since": 0}
    usage = Usage(0, 0, 0.0)
    intent = json.dumps({"kind": kind, "actor": "ash", "params": params})
    providers = Providers(*(FakeProvider([Completion(t, usage)]) for t in (intent, "Story.", "{}")))
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RULES, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.start("Ash does it.", state, 3)
    assert isinstance(result, TurnResult)
    assert (result.event.action is None) == (kind == "end_session")
    assert result.state.entities["pc"].attrs["session"]["n"] == before["n"]


def test_a_memento_heals_one_more_condition_once_a_session() -> None:
    rest = {"unit": "stretch", "interrupted": False, "reason": "quiet", "memento": True}
    state = _state(memento="A letter", conditions=["worn", "glum"])
    after = _apply(state, RULES.resolve(Action("rest", "pc", rest), state, Dice(2)))
    assert after["entities"]["pc"]["conditions"] == []
    after["entities"]["pc"]["conditions"] = ["worn", "glum"]
    after["clock"] = SHIFT * 2  # a later shift, same session
    again = _apply(after, RULES.resolve(Action("rest", "pc", rest), after, Dice(2)))
    assert again["entities"]["pc"]["conditions"] == ["glum"]


def test_each_turn_notes_new_places_even_without_a_roll() -> None:
    state = _state(visited=["inn"])
    state["scene"]["location"] = "mill"
    after = _apply(state, RULES.upkeep(state, Dice(1)))
    assert after["entities"]["pc"]["visited"] == ["inn", "mill"]
    assert after["entities"]["pc"]["session"]["new_place"] is True
    assert after["entities"]["ash"]["visited"] == ["mill"]  # a companion's first place


def _train(state: JSON, *dice: int, **params: object) -> Resolution:
    params = {"teacher": "sage", "skill": "Swimming", **params}
    return RULES.resolve(Action("train", "pc", params), state, Scripted(*dice))


def _with_sage(level: int, **pc: object) -> JSON:
    state = _state(**pc)
    state["entities"]["sage"] = {"kind": "character", "name": "Sage", "skills": {"Swimming": level}}
    state["scene"]["present"].append("sage")
    return state


def test_a_teacher_gives_a_paid_extra_roll_once_until_the_skill_improves_by_use() -> None:
    state = _with_sage(15, coins={"crown": 1})
    result = _train(state, 12)
    after = _apply(state, result)
    wren = after["entities"]["pc"]
    assert wren["skills"]["Swimming"] == 9 and wren["taught"] == {"Swimming": ["sage"]}
    assert wren["coins"] == {"mark": 5} and after["clock"] == SHIFT
    again = _train(after, 12)
    assert not again.success and "all Sage can teach" in again.summary
    poor = _train(_with_sage(15), 12)
    assert not poor.success and "can't pay" in poor.summary
    assert _train(_with_sage(15), 12, free=True).success
    weak = _train(_with_sage(12, coins={"crown": 1}), 12)
    assert not weak.success and "well enough" in weak.summary
    # improving by use frees the teacher again
    after["entities"]["pc"]["marks"] = ["Swimming"]
    dice = Scripted(15)
    ended = _marks_placed(after, _end(after, dice), dice)
    assert _apply(after, ended)["entities"]["pc"]["taught"] == {}


def test_reaching_the_cap_offers_a_heroic_ability_whose_needs_are_met() -> None:
    cap = RULES.pack.max_attribute
    skills = {**RULES.new_character({"name": "Wren"})["skills"], "Climbing": cap - 1}
    state = _state(skills=skills, marks=["Climbing"])
    action = Action("end_session", "pc")
    dice = Scripted(20, 1)
    result = _marks_placed(state, _end(state, dice), dice)
    (offer,) = RULES.choices(action, result, state)
    assert offer.id == "ability" and "Stout" in dict(offer.options)
    assert "Reed swimmer" not in dict(offer.options)  # a kin's ability
    result = RULES.choose(action, result, Pick("ability", "Stout"), state, Dice(1))
    wren = _apply(state, result)["entities"]["pc"]
    assert "Stout" in wren["abilities"] and wren["max_hp"] == state["entities"]["pc"]["max_hp"] + 2
    assert RULES.choices(action, result, state) == []


def test_a_grand_deed_earns_an_ability_at_most_once_every_three_sessions() -> None:
    action = Action("end_session", "pc")
    result = _end(_state(), Dice(1), grand_deed=["pc"])
    assert result.details["abilities_due"] == ["pc"]
    result = _marks_placed(_state(), result, Dice(1))
    assert RULES.choices(action, result, _state())[0].id == "ability"
    soon = _state(session={"n": 3, "since": 0}, deed=1)
    assert _end(soon, Dice(1), grand_deed=["pc"]).details["abilities_due"] == []
    later = _state(session={"n": 4, "since": 0}, deed=1)
    assert _end(later, Dice(1), grand_deed=["pc"]).details["abilities_due"] == ["pc"]

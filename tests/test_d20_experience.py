"""Marks, sessions and advancement (issue #366, D-099)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm.core import GameState
from aigm.core.delta import apply_delta
from aigm.dice import Dice, Roll
from aigm.ruleset import JSON, Action, IntentError, Pick, Resolution
from aigm.rulesets.d20 import D20, SHIFT, _Changes, experience
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RULES = D20(load_rules_pack(SAMPLE))


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _state(turn: int = 5, **pc: object) -> JSON:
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


def test_end_session_waits_for_the_least_turns_and_marks_a_good_place_to_stop() -> None:
    early = RULES.panel("pc", _state(turn=2))
    (button,) = [b for b in early.buttons if b.id == "end_session"]
    assert not button.enabled and "at least 3 turns (2 so far)" in button.reason
    with pytest.raises(IntentError, match="at least 3 turns"):
        RULES.press("pc", "end_session", None, _state(turn=2))
    late = [b for b in RULES.panel("pc", _state()).buttons if b.id == "end_session"][0]
    assert late.enabled and late.intent and late.label == "End session"
    rested = _state(rested={"shift": 0}, clock=0)
    good = [b for b in RULES.panel("pc", rested).buttons if b.id == "end_session"][0]
    assert good.label.startswith("Good place to stop")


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
    assert wren["marks"] == [] and wren["session"] == {"n": 2, "since": 5}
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

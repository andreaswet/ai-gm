"""Groups with a goal clock and a standing code moves (D-195, issue #766)."""

from __future__ import annotations

import copy

from aigm.core import Entity, GameState, Scene
from aigm.pipeline.changes import change_deltas, changes
from aigm.pipeline.groups import (
    GOAL_DAY,
    deed_deltas,
    goal_upkeep,
    groups_text,
    level,
    stale_days,
)
from aigm.pipeline.prep import prep_deltas, prep_slots

GUILD = {
    "name": "The Mill Guild",
    "goal": "Own every mill in the vale.",
    "members": ["hob", "ada"],
    "standing": {"score": 0},
}


def _state() -> GameState:
    state = GameState(scene=Scene("mill", ["pc", "hob"]))
    state.add(Entity("mill", "place", {"name": "Mill", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("hob", "character", {"name": "Hob"}))
    state.add(Entity("ada", "character", {"name": "Ada"}))
    state.add(Entity("guild", "faction", copy.deepcopy(GUILD)))
    state.party = ["pc"]
    state.turn = 3
    return state


def _apply(state: GameState, deltas: list) -> GameState:
    for d in deltas:
        if d.op == "create":
            attrs = dict(d.value)
            state.add(Entity(d.target, attrs.pop("kind"), attrs))
        elif d.target == "__campaign__" or d.path == "":
            state.campaign = d.value
        elif d.op == "remove":
            state.entities[d.target].attrs.pop(d.path)
        else:
            state.entities[d.target].attrs[d.path] = d.value
    return state


def test_killing_a_member_in_a_fight_lowers_standing() -> None:
    before = _state()
    before.fight = {"round": 1}
    after = copy.deepcopy(before)
    after.entities["hob"].attrs["dead"] = True
    after = _apply(after, deed_deltas(before, after))
    assert after.entities["guild"].attrs["standing"]["score"] < 0


def test_a_death_away_from_a_fight_or_a_changed_standing_moves_nothing() -> None:
    before = _state()
    after = copy.deepcopy(before)
    after.entities["hob"].attrs["dead"] = True
    assert deed_deltas(before, after) == []  # no fight: code doesn't know who did it
    assert deed_deltas(before, after, attacked=True)  # a fight begun and ended this turn
    before.fight = {"round": 1}
    after.entities["guild"].attrs["standing"] = {"score": -6}  # the extractor's acts did
    assert deed_deltas(before, after) == []


def test_finishing_a_job_for_a_member_raises_standing() -> None:
    before = _state()
    before.add(Entity("job_1", "job", {"giver": "ada", "status": "accepted"}))
    after = copy.deepcopy(before)
    after.entities["job_1"].attrs["status"] = "done"
    after = _apply(after, deed_deltas(before, after))
    assert after.entities["guild"].attrs["standing"]["score"] > 0


def test_standing_reads_from_war_to_allies() -> None:
    assert level({"standing": {"score": -100}}) == -3
    assert level({"standing": {"score": 0}}) == 0
    assert level({"standing": {"score": 100}}) == 3
    state = _state()
    state.entities["guild"].attrs["standing"] = {"score": -50}
    assert groups_text(state).startswith("- guild: The Mill Guild, standing -2 (Unfriendly)")


def test_a_goal_day_that_comes_counts_the_goal_reached_and_is_recorded() -> None:
    state = _state()
    state.entities["guild"].attrs[GOAL_DAY] = 5
    assert goal_upkeep(state, 4) == []
    before = copy.deepcopy(state)
    state = _apply(state, goal_upkeep(state, 5))
    guild = state.entities["guild"].attrs
    assert guild["goal"] == "" and GOAL_DAY not in guild
    assert guild["past_goals"][-1]["reached"] is True
    later = copy.deepcopy(state)  # the story archives another goal the same turn
    later.entities["guild"].attrs["past_goals"].append({"goal": "", "turn": 3})
    state = _apply(later, change_deltas(before, later, (), 5))
    assert changes(state)["guild"] == ["Day 5: reached its goal: Own every mill in the vale."]
    assert "needs a new goal" in groups_text(state)


def test_the_prep_step_sees_groups_and_may_add_one_or_give_a_goal() -> None:
    state = _state()
    state.entities["guild"].attrs["standing"] = {"score": -80}
    assert "standing -3 (Hostile)" in prep_slots(state, None, ["pc"], 1, "")["groups"]
    proposal = {
        "groups": [
            {"name": "Red Hand", "goal": "Burn the guild.", "in_days": 20, "members": ["ada", "x"]},
            {"name": "The Mill Guild", "goal": "Again.", "in_days": 3},
        ],
        "group_goals": [{"group": "guild", "goal": "Take the ford.", "in_days": 10}],
        "grows_from": ["guild"],
    }
    deltas, bad = prep_deltas(proposal, state, None, ["pc"], 1, 3)
    state = _apply(state, deltas)
    red = state.entities["red_hand"]
    assert red.kind == "faction" and red.attrs["members"] == ["ada"] and red.attrs[GOAL_DAY] == 21
    guild = state.entities["guild"].attrs
    assert guild["goal"] == "Take the ford." and guild[GOAL_DAY] == 11
    assert guild["past_goals"] == [{"goal": "Own every mill in the vale.", "turn": 3}]
    assert any("already kept" in r for _, r in bad)
    _, bad = prep_deltas(proposal, state, None, ["pc"], 1, 3)
    assert any("without a goal day" in r for _, r in bad)


def test_a_group_moves_once_a_turn_however_many_members_die() -> None:
    before = _state()
    before.fight = {"round": 1}
    before.scene.present.append("ada")
    one = copy.deepcopy(before)
    one.entities["hob"].attrs["dead"] = True
    both = copy.deepcopy(one)
    both.entities["ada"].attrs["dead"] = True
    moved = [_apply(s, deed_deltas(before, s)) for s in (one, both)]
    assert (
        moved[0].entities["guild"].attrs["standing"] == moved[1].entities["guild"].attrs["standing"]
    )


def test_a_goal_the_story_changed_drops_the_old_day() -> None:
    before = _state()
    before.entities["guild"].attrs[GOAL_DAY] = 9
    after = copy.deepcopy(before)
    after.entities["guild"].attrs["goal"] = "Avenge the miller."
    after = _apply(after, stale_days(before, after))
    assert GOAL_DAY not in after.entities["guild"].attrs
    assert goal_upkeep(after, 9) == []  # the new goal is not counted reached on the old day
    kept = copy.deepcopy(before)
    kept.entities["guild"].attrs.update(goal="Buy the ferry.", **{GOAL_DAY: 12})
    assert stale_days(before, kept) == []  # a new goal with its own day keeps it

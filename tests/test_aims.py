"""The narrator is told what the party is after, from state only (issue #756)."""

from __future__ import annotations

from aigm.core import Entity, GameState
from aigm.pipeline.aims import HEAD, aim_brief


def _state() -> GameState:
    state = GameState()
    state.add(Entity("pc", "character", {"name": "Richard"}))
    state.add(Entity("mill", "place", {"name": "Mill", "scale": "area"}))
    state.scene.present = ["pc"]
    state.scene.location = "mill"
    return state


def _job(state: GameState, done: bool = False) -> None:
    steps = [
        {"text": "find the ledger", "done": done, "done_when": "the ledger is in hand"},
        {"text": "bring it to Odo", "done": False, "done_when": "Odo has it"},
    ]
    attrs = {"status": "accepted", "goal": "prove the miller cheats", "steps": steps}
    state.add(Entity("job_1", "job", {**attrs, "giver": "odo", "reward": "ten silver"}))


def test_no_aim_no_line() -> None:
    assert aim_brief(_state()) == ""


def test_an_accepted_job_gives_its_goal_and_next_open_step() -> None:
    state = _state()
    _job(state, done=True)
    line = aim_brief(state)
    assert f"{HEAD}: prove the miller cheats (next: bring it to Odo)" in line


def test_an_offered_job_is_not_the_party_s_aim() -> None:
    state = _state()
    _job(state)
    state.entities["job_1"].attrs["status"] = "offered"
    assert aim_brief(state) == ""


def test_an_open_task_here_comes_first() -> None:
    state = _state()
    _job(state)
    task = {"id": "dig", "name": "dig out the cellar", "roll": "might", "successes": 3}
    state.entities["mill"].attrs["tasks"] = [task]
    assert f"{HEAD}: dig out the cellar; prove the miller cheats" in aim_brief(state)


def test_the_mission_path_is_the_aim_when_nothing_else_is() -> None:
    line = aim_brief(_state(), "\nMission path: the next waypoint is Town.")
    assert f"{HEAD}: Mission path: the next waypoint is Town." in line


def test_no_aim_line_in_a_fight() -> None:
    state = _state()
    _job(state)
    state.fight = {"round": 1}
    assert aim_brief(state) == ""

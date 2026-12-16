"""Hard tasks with steps at a place (D-145, issue #640)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.tasks import TASKS, Try, open_tasks, task_deltas, task_try
from aigm.ruleset import Tasks
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
UNITS = RS.clock_units()
STRETCH = next(u.size for u in UNITS if u.name == "stretch")
WHEEL = {
    "id": "wheel",
    "name": "Free the cursed wheel",
    "roll": "Mending",
    "successes": 2,
    "failures": 2,
    "time": {"amount": 1, "unit": "stretch"},
    "points": {"wp": 1},
    "item": "rope",
    "done": "The wheel turns and the curse lifts.",
    "failed": "The wheel cracks for good.",
}


def _state(**task: object) -> GameState:
    state = GameState(scene=Scene("mill", ["pc"]))
    state.add(Entity("mill", "place", {"name": "Mill", "scale": "location"}))
    state.entities["mill"].attrs[TASKS] = [{**WHEEL, **task}]
    pc = RS.new_character({"name": "Wren"})
    pc["items"] = {"rope": 3}
    state.add(Entity("pc", "character", pc))
    state.party = ["pc"]
    return state


def _apply(state: GameState, deltas: list) -> GameState:
    for d in deltas:
        if d.target == "@clock":
            state.clock += d.value
        else:
            state.entities[d.target].attrs[d.path] = d.value
    return state


def test_the_d20_rulesets_map_a_task_roll() -> None:
    dr = registry.load("d20_dr", SAMPLE.parent / "d20_dr-sample")
    assert isinstance(RS, Tasks) and isinstance(dr, Tasks)
    assert RS.task_action("pc", "Mending").params == {"skill": "Mending"}
    assert RS.task_action("pc", "Juggling") is None
    assert dr.task_action("pc", "agility").params == {"ability": "agility"}
    assert not isinstance(registry.load("simple_d6"), Tasks)


def test_a_try_counts_charges_and_closes_once() -> None:
    state = _state()
    tried = task_try({"task": "wheel"}, state, "pc", RS, UNITS)
    assert isinstance(tried, tuple)
    deltas, line = task_deltas(tried[0], True, state, RS, UNITS, Dice(seed=1))
    state = _apply(state, deltas)
    (task,) = state.entities["mill"].attrs[TASKS]
    assert task["progress"] == 1 and task.get("status", "open") == "open"
    assert state.clock == STRETCH and state.entities["pc"].attrs["items"] == {"rope": 2}
    assert state.entities["pc"].attrs["wp"] == RS.new_character({"name": "x"})["wp"] - 1
    assert "1 of 2 successes" in line and "1 stretch, 1 wp, one rope" in line
    deltas, line = task_deltas(Try("mill", task, "pc"), True, state, RS, UNITS, Dice(seed=1))
    state = _apply(state, deltas)
    assert state.entities["mill"].attrs[TASKS][0]["status"] == "done"
    assert "The task is done: The wheel turns" in line
    assert open_tasks(state) == []
    assert task_try({"task": "wheel"}, state, "pc", RS, UNITS) == (
        "there is no open task 'wheel' here"
    )


def test_too_many_failures_fail_the_task() -> None:
    state = _state(fails=1)
    tried = task_try({"task": "wheel"}, state, "pc", RS, UNITS)
    assert isinstance(tried, tuple)
    deltas, line = task_deltas(tried[0], False, state, RS, UNITS, Dice(seed=1))
    state = _apply(state, deltas)
    assert state.entities["mill"].attrs[TASKS][0]["status"] == "failed"
    assert "The wheel cracks for good" in line


@pytest.mark.parametrize(
    ("task", "why"),
    [
        ({"roll": "Juggling"}, "no roll"),
        ({"item": "silver key"}, "has no silver key"),
        ({"time": {"amount": 1, "unit": "week"}}, "no 'week'"),
        ({"points": {"hp": 99}}, "can't pay"),
    ],
)
def test_a_try_that_cant_be_made_is_refused(task: dict, why: str) -> None:
    refused = task_try({"task": "wheel"}, _state(**task), "pc", RS, UNITS)
    assert isinstance(refused, str) and why in refused


def _turn(state: GameState, seed: int) -> tuple[GameState, FakeProvider, FakeProvider]:
    usage = Usage(0, 0, 0.0)
    intent = FakeProvider(
        [Completion('{"kind":"freeform","task":"wheel","foes":[],"surprise":[]}', usage)]
    )
    narrator = FakeProvider([Completion("You work at the wheel.", usage)])
    extractor = FakeProvider([Completion(json.dumps({"deltas": []}), usage)])
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            RS, Providers(intent, narrator, extractor), memory, TurnPrompts.load(), "pc"
        )
        return pipeline.run("I work at the wheel.", state, seed).state, intent, narrator


def test_a_turn_rolls_the_tasks_roll_and_replays() -> None:
    after, intent, narrator = _turn(_state(), 7)
    assert "## Tasks here" in intent.calls[0].messages[-1]["content"]
    (task,) = after.entities["mill"].attrs[TASKS]
    assert task.get("progress", 0) + task.get("fails", 0) == 1
    assert after.clock >= STRETCH and after.entities["pc"].attrs["items"] == {"rope": 2}
    sent = narrator.calls[0].messages[-1]["content"]
    assert "A try at a task (code counted it" in sent and "Free the cursed wheel" in sent
    again, _, _ = _turn(_state(), 7)
    assert again.entities["mill"].attrs[TASKS] == after.entities["mill"].attrs[TASKS]


def test_a_pack_place_may_list_tasks(tmp_path: Path) -> None:
    folder = tmp_path / "vale"
    folder.mkdir()
    head = 'name = "Vale"\n[[places]]\nid = "mill"\nname = "Mill"\nscale = "location"\n'
    head += 'description = "A mill."\n'
    task = (
        '[[places.tasks]]\nid = "wheel"\nname = "Free the wheel"\nroll = "Mending"\n'
        'successes = 2\ntime = { amount = 1, unit = "stretch" }\ndone = "It turns."\n'
    )
    (folder / "setting.toml").write_text(head + task)
    (place,) = load_setting_pack(folder).places
    assert place.attrs[TASKS][0]["successes"] == 2
    (folder / "setting.toml").write_text(head + task.replace("successes = 2", "successes = 0"))
    with pytest.raises(SettingPackError):
        load_setting_pack(folder)


def test_a_try_is_still_paid_when_the_roll_spent_the_points() -> None:
    state = _state()
    tried = task_try({"task": "wheel"}, state, "pc", RS, UNITS)
    assert isinstance(tried, tuple)
    state.entities["pc"].attrs["wp"] = 0  # a push spent the last WP after the try began
    state.entities["pc"].attrs["items"] = {}
    deltas, line = task_deltas(tried[0], False, state, RS, UNITS, Dice(seed=1))
    assert [d for d in deltas if d.target == "@clock"] == [
        type(deltas[0])("add", "@clock", "", STRETCH)
    ]
    assert not any(d.path in ("wp", "items") for d in deltas)
    assert "a failure" in line


def test_task_time_runs_the_rulesets_clock() -> None:
    state = _state()
    state.entities["pc"].attrs["injuries"] = [{"text": "a cut", "until": 1}]
    deltas, lines = RS.task_time("pc", STRETCH, state.to_json(), Dice(seed=1))
    assert deltas[0].target == "@clock" and deltas[0].value == STRETCH
    assert any(d.target == "pc" and d.path == "injuries" and not d.value for d in deltas)
    assert any("a cut" in line for line in lines)


def test_a_try_whose_roll_never_happened_is_not_counted() -> None:
    # The orc goes first and the task's roll never happens (seed 4): nothing is counted.
    state = _state()
    state.scene.present.append("orc")
    state.add(Entity("orc", "character", {"name": "Orc"}))
    state.entities["pc"].attrs["hp"] = 1
    usage = Usage(0, 0, 0.0)
    first = {"kind": "freeform", "task": "wheel", "foes": [{"id": "orc", "danger": "dire"}]}
    intent = FakeProvider([Completion(json.dumps({**first, "surprise": ["orc"]}), usage)])
    narrator = FakeProvider([Completion("The orc strikes first.", usage)])
    extractor = FakeProvider([Completion(json.dumps({"deltas": []}), usage)])
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            RS, Providers(intent, narrator, extractor), memory, TurnPrompts.load(), "pc"
        )
        after = pipeline.run("I work at the wheel.", state, 4).state
    (task,) = after.entities["mill"].attrs[TASKS]
    assert task.get("progress", 0) + task.get("fails", 0) == 0


def test_task_time_runs_on_the_paid_state(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []

    def time(actor: str, amount: int, state: dict, dice: Dice) -> list:
        seen.append(state["entities"][actor]["wp"])
        return [], []

    monkeypatch.setattr(RS, "task_time", time)
    state = _state()
    tried = task_try({"task": "wheel"}, state, "pc", RS, UNITS)
    assert isinstance(tried, tuple)
    task_deltas(tried[0], True, state, RS, UNITS, Dice(seed=1))
    assert seen == [state.entities["pc"].attrs["wp"] - 1]


def test_a_task_item_matches_without_case() -> None:
    state = _state(item="Rope")
    tried = task_try({"task": "wheel"}, state, "pc", RS, UNITS)
    assert isinstance(tried, tuple)
    deltas, _ = task_deltas(tried[0], True, state, RS, UNITS, Dice(seed=1))
    assert {"rope": 2} in [d.value for d in deltas if d.path == "items"]

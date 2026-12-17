"""Hard tasks with steps at a place (D-145, issue #640)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import SCENE_TARGET, Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.tasks import (
    TASK_ROLLED,
    TASK_TRIED,
    TASKS,
    Try,
    open_tasks,
    task_deltas,
    task_trap,
    task_try,
    way_refusal,
)
from aigm.ruleset import Action, Resolution, StateDelta, Tasks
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


DOOR = {
    "id": "door",
    "name": "Find the hidden door",
    "roll": "Awareness",
    "successes": 1,
    "time": {"amount": 1, "unit": "stretch"},
    "done": "A sarcophagus lid hides a stair down.",
    "blocks": True,
}


def _waypoints(**task: object) -> GameState:
    """A hub, a mission path inside it, and two waypoints on the path; the party at the
    tomb, whose task blocks the way on."""
    state = GameState(scene=Scene("tomb", ["pc"]))
    state.add(Entity("depths", "place", {"name": "Depths", "scale": "region"}))
    for pid, name, inside, scale in (
        ("vault", "Vault", "depths", "location"),
        ("path", "Path", "depths", "location"),
        ("tomb", "Tomb", "path", "area"),
        ("altar", "Altar", "path", "area"),
        ("coffin", "Coffin", "tomb", "area"),
    ):
        state.add(Entity(pid, "place", {"name": name, "scale": scale, "inside": inside}))
    state.entities["tomb"].attrs[TASKS] = [{**DOOR, **task}]
    state.add(Entity("pc", "character", RS.new_character({"name": "Wren"})))
    state.party = ["pc"]
    return state


def test_an_open_blocking_task_shuts_the_way_on_only() -> None:
    state = _waypoints()
    assert "Find the hidden door" in (way_refusal(state, state, "altar") or "")
    for back in ("path", "vault", "coffin", "tomb"):
        assert way_refusal(state, state, back) is None
    made = state.copy()
    made.add(Entity("ledge", "place", {"name": "Ledge", "scale": "area", "inside": "depths"}))
    assert way_refusal(state, made, "ledge") is not None  # a place made this turn is onward
    done = _waypoints(status="done")
    assert way_refusal(state, done, "altar") is None  # done this turn: open at once
    assert way_refusal(_waypoints(blocks=False), _waypoints(blocks=False), "altar") is None
    at_path = _waypoints()
    at_path.scene = Scene("path", ["pc"])
    assert way_refusal(at_path, at_path, "altar") is None  # only from the tomb itself


def test_a_turn_refuses_a_move_past_a_blocking_task() -> None:
    usage = Usage(0, 0, 0.0)
    extracted = {"deltas": [], "scene": {"location": "altar", "came_along": []}}
    narrator = FakeProvider([Completion("You walk on.", usage)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform","foes":[],"surprise":[]}', usage)]),
        narrator,
        FakeProvider([Completion(json.dumps(extracted), usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("I walk on to the altar.", _waypoints(), 3)
    assert result.state.scene.location == "tomb"
    sent = narrator.calls[0].messages[-1]["content"]
    assert "blocks the way on" in sent and "code keeps that way shut" in sent


def test_a_pack_task_may_block_the_way(tmp_path: Path) -> None:
    folder = tmp_path / "vale"
    folder.mkdir()
    head = 'name = "Vale"\n[[places]]\nid = "tomb"\nname = "Tomb"\nscale = "location"\n'
    head += 'description = "A tomb."\n'
    task = (
        '[[places.tasks]]\nid = "door"\nname = "Find the door"\nroll = "Awareness"\n'
        'successes = 1\ndone = "Found."\nblocks = true\n'
    )
    (folder / "setting.toml").write_text(head + task)
    (place,) = load_setting_pack(folder).places
    assert place.attrs[TASKS][0]["blocks"] is True
    (folder / "setting.toml").write_text(head + task.replace("true", '"yes"'))
    with pytest.raises(SettingPackError):
        load_setting_pack(folder)


def _also_moves(
    monkeypatch: pytest.MonkeyPatch, state: GameState, lead: Resolution, to: str
) -> list[StateDelta]:
    """Another character's journey to ``to`` after the lead's result, as code keeps it."""
    move = Resolution(True, "", [StateDelta("set", SCENE_TARGET, "location", to)])
    monkeypatch.setattr(RS, "resolve_followup", lambda *_: move)
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            RS, Providers(*[FakeProvider([])] * 3), memory, TurnPrompts.load(), "pc"
        )
        ((_, kept),) = pipeline._resolve_also(
            [Action("journey", "pc", {})], state, [lead], Dice(1), 1
        )
    return kept.deltas


def test_a_follow_up_journey_sees_the_leads_task_done(monkeypatch: pytest.MonkeyPatch) -> None:
    rolled = {TASK_ROLLED: True, TASK_TRIED: "door"}
    done = _also_moves(monkeypatch, _waypoints(), Resolution(True, "", [], rolled), "altar")
    assert done  # the lead found the door this turn: the way on is open
    failed = _also_moves(monkeypatch, _waypoints(), Resolution(False, "", [], rolled), "altar")
    assert not failed


def test_a_retreat_first_does_not_open_the_way(monkeypatch: pytest.MonkeyPatch) -> None:
    back = Resolution(True, "", [StateDelta("set", SCENE_TARGET, "location", "path")])
    assert not _also_moves(monkeypatch, _waypoints(), back, "altar")


def test_the_leads_task_stays_done_after_another_moved_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = _waypoints()
    state.add(Entity("crypt", "place", {"name": "Crypt", "scale": "area", "inside": "path"}))
    lead = Resolution(True, "", [], {TASK_ROLLED: True, TASK_TRIED: "door"})
    second = Resolution(True, "", [StateDelta("set", SCENE_TARGET, "location", "altar")])
    move = Resolution(True, "", [StateDelta("set", SCENE_TARGET, "location", "crypt")])
    monkeypatch.setattr(RS, "resolve_followup", lambda *_: move)
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            RS, Providers(*[FakeProvider([])] * 3), memory, TurnPrompts.load(), "pc"
        )
        ((_, kept),) = pipeline._resolve_also(
            [Action("journey", "pc", {})], state, [lead, second], Dice(1), 1
        )
    assert kept.deltas == move.deltas


def test_a_failed_try_springs_the_tasks_trap() -> None:
    trap = {"skill": "Evading", "damage": [2, 6]}
    for seed in range(40):
        after, _, narrator = _turn(_state(trap=trap), seed)
        (task,) = after.entities["mill"].attrs[TASKS]
        if task.get("fails"):
            break
    else:
        pytest.fail("no seed failed the try")
    sent = narrator.calls[0].messages[-1]["content"]
    assert "A failed try at a task here set off its trap" in sent
    again, _, _ = _turn(_state(trap=trap), seed)
    assert again.entities["pc"].attrs["hp"] == after.entities["pc"].attrs["hp"]  # replays


def test_a_success_springs_no_trap() -> None:
    trap = {"skill": "Evading", "damage": [2, 6]}
    for seed in range(40):
        after, _, narrator = _turn(_state(trap=trap), seed)
        if after.entities["mill"].attrs[TASKS][0].get("progress"):
            break
    assert "set off its trap" not in narrator.calls[0].messages[-1]["content"]


@pytest.mark.parametrize(
    "trap", ['{ skill = "Evade" }', '{ skill = "Evade", damage = "lots" }', '"spikes"']
)
def test_a_pack_task_trap_needs_a_skill_and_dice(tmp_path: Path, trap: str) -> None:
    folder = tmp_path / "vale"
    folder.mkdir()
    head = 'name = "Vale"\n[[places]]\nid = "tomb"\nname = "Tomb"\nscale = "location"\n'
    head += 'description = "A tomb."\n[[places.tasks]]\nid = "door"\nname = "Find the door"\n'
    head += 'roll = "Awareness"\nsuccesses = 1\ndone = "Found."\n'
    (folder / "setting.toml").write_text(head + 'trap = { skill = "Evade", damage = "2d6" }\n')
    (place,) = load_setting_pack(folder).places
    assert place.attrs[TASKS][0]["trap"] == {"skill": "Evade", "damage": [2, 6]}
    (folder / "setting.toml").write_text(head + f"trap = {trap}\n")
    with pytest.raises(SettingPackError):
        load_setting_pack(folder)


def test_the_rules_brief_is_redone_after_a_task_trap(monkeypatch: pytest.MonkeyPatch) -> None:
    # The rules' own lines (such as a fight's "Now:" status) must see the trap's result.
    told = RS.narration_brief
    monkeypatch.setattr(
        RS, "narration_brief", lambda r: told(r) + f" [traps {len(r.details.get('traps', []))}]"
    )
    trap = {"skill": "Evading", "damage": [2, 6]}
    for seed in range(40):
        after, _, narrator = _turn(_state(trap=trap), seed)
        if after.entities["mill"].attrs[TASKS][0].get("fails"):
            break
    sent = narrator.calls[0].messages[-1]["content"]
    assert "[traps 1]" in sent and "[traps 0]" not in sent


SEVERITY = [[2, "Slight", [1, 6]], [5, "Moderate", [2, 6]], [6, "Severe", [2, 10]]]


def test_a_trap_rolls_its_severity_first() -> None:
    trap = {"skill": "Evading", "severity": SEVERITY}
    tried = Try("mill", {**WHEEL, "trap": trap}, "pc")
    seen = set()
    for seed in range(60):
        dice = Dice(seed)
        _, line, row = task_trap(tried, _state(), RS, dice, "$what")
        assert dice.log[0].label == "trap severity" and dice.log[0].sides == 6
        tier = next(t for t in SEVERITY if dice.log[0].results[0] <= t[0])
        if row is not None and row.get("id") is not None:  # hit
            assert f"({tier[1]} harm)" in line
            hurt = [r for r in dice.log if r.label == "trap damage"][0]
            assert (len(hurt.results), hurt.sides) == tuple(tier[2])
            seen.add(tier[1])
    assert seen == {"Slight", "Moderate", "Severe"}


def test_a_pack_trap_may_have_a_severity_table(tmp_path: Path) -> None:
    folder = tmp_path / "vale"
    folder.mkdir()
    head = 'name = "Vale"\n[[places]]\nid = "tomb"\nname = "Tomb"\nscale = "location"\n'
    head += 'description = "A tomb."\n[[places.tasks]]\nid = "door"\nname = "Find the door"\n'
    head += 'roll = "Awareness"\nsuccesses = 1\ndone = "Found."\n'
    table = (
        'trap = { skill = "Evade", damage = [{ up_to = 2, name = "Slight", dice = "1d6" }, '
        '{ up_to = 5, name = "Moderate", dice = "2d6" }, '
        '{ up_to = 6, name = "Severe", dice = "2d10" }] }\n'
    )
    (folder / "setting.toml").write_text(head + table)
    (place,) = load_setting_pack(folder).places
    assert place.attrs[TASKS][0]["trap"] == {"skill": "Evade", "severity": SEVERITY}
    (folder / "setting.toml").write_text(head + table.replace("up_to = 5", "up_to = 1"))
    with pytest.raises(SettingPackError):
        load_setting_pack(folder)

"""Groups the story names, kept with their standing toward the player (D-080, #303)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.extraction import (
    STANDING,
    check_extracted,
    faction_upkeep,
    founded,
    goal_history,
)
from aigm.pipeline.relations import group_deltas, groups_brief, relation_deltas, step
from aigm.ruleset import StateDelta

GUILD = {
    "kind": "faction",
    "name": "Ferrymen's Guild",
    "goal": "Keep the crossing toll for guild boats only",
    "members": ["osk"],
}
NARRATION = "Osk taps the badge of the Ferrymen's Guild on his oilskin."


def _state() -> GameState:
    state = GameState(scene=Scene("dock", ["pc", "osk"]))
    state.add(Entity("dock", "place", {"name": "The Dock", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Mira"}))
    state.add(Entity("osk", "character", {"name": "Osk"}))
    state.add(Entity("bram", "character", {"name": "Bram"}))
    return state


def _guild(state: GameState, score: int = 0) -> GameState:
    attrs = {**GUILD, "members": ["osk", "bram"], STANDING: {"score": score}}
    attrs.pop("kind")
    state.add(Entity("guild", "faction", attrs))
    return state


def test_the_narration_names_a_group_with_a_saved_member() -> None:
    state = _state()
    delta = StateDelta("create", "guild", "", GUILD)
    assert check_extracted(delta, state, ["pc"], "I wave.", narration=NARRATION) is None
    kept = founded(delta, "pc")
    assert kept.value[STANDING] == {"score": 0} and "founder" not in kept.value
    # Naming a group in the player's words is not founding it.
    asked = "I ask Osk about the Ferrymen's Guild."
    assert check_extracted(delta, state, ["pc"], asked, narration=NARRATION) is None
    founding = StateDelta("create", "co", "", {**GUILD, "founded": True})
    assert "founder" in founded(founding, "pc").value
    assert "founded" not in founded(founding, "pc").value
    # Any saved character may belong, not only those present.
    away = StateDelta("create", "guild", "", {**GUILD, "members": ["bram"]})
    assert check_extracted(away, state, ["pc"], "", narration=NARRATION) is None
    aimless = {k: v for k, v in GUILD.items() if k != "goal"}
    no_goal = StateDelta("create", "guild", "", aimless)
    assert "needs a goal" in check_extracted(no_goal, state, ["pc"], "", narration=NARRATION)
    nobody = StateDelta("create", "guild", "", {**GUILD, "members": []})
    assert "saved member" in check_extracted(nobody, state, ["pc"], "", narration=NARRATION)
    unnamed = check_extracted(delta, state, ["pc"], "I wave.", narration="Osk nods.")
    assert "named in the narration" in (unnamed or "")
    twice = StateDelta("create", "guild_2", "", GUILD)
    assert "already exists" in check_extracted(
        twice, _guild(_state()), ["pc"], "", narration=NARRATION
    )


def test_an_act_on_a_member_moves_the_groups_standing_by_half() -> None:
    state = _guild(_state())
    harm = {"acts": [{"id": "osk", "kind": "real harm", "witness": "seen"}]}
    (moved,) = group_deltas(harm, state)
    assert moved == StateDelta("set", "guild", STANDING, {**moved.value, "score": -6})
    # An act on the whole group counts in full, and relation_deltas leaves it alone.
    robbed = {"acts": [{"id": "guild", "kind": "real harm", "witness": "seen"}]}
    assert group_deltas(robbed, state)[0].value["score"] == -12
    assert relation_deltas(robbed, state, ["pc"]) == ([], [])
    betrayal = {"acts": [{"id": "osk", "kind": "betrayal", "witness": "seen"}]}
    assert group_deltas(betrayal, state) == []


def test_killing_a_member_still_counts_toward_their_group() -> None:
    state = _guild(_state())
    state.entities["osk"].attrs["dead"] = True
    state.entities["guild"].attrs["members"] = ["bram"]  # upkeep already ran
    harm = {"acts": [{"id": "osk", "kind": "real harm", "witness": "seen"}]}
    assert group_deltas(harm, state) == []
    (moved,) = group_deltas(harm, state, {"guild": ["osk", "bram"]})
    assert moved.value["score"] == -6


def test_the_brief_shows_the_groups_step_when_a_member_is_here() -> None:
    state = _guild(_state(), score=-30)
    brief = groups_brief(state)
    assert f"Ferrymen's Guild, {step(-30)} toward the player (here: Osk)" in brief
    assert "wants: Keep the crossing toll" in brief
    state.scene.present.remove("osk")
    assert groups_brief(state) == ""


def test_a_new_goal_keeps_the_old_one_in_the_groups_history() -> None:
    state = _guild(_state())
    new = StateDelta("set", "guild", "goal", "Win back the river from the smugglers")
    assert check_extracted(new, state, ["pc"]) is None
    assert goal_history(new, state, 7) == StateDelta(
        "set", "guild", "past_goals", [{"goal": GUILD["goal"], "turn": 7}]
    )
    state.entities["guild"].attrs.update(goal=new.value, past_goals=[{"goal": "Old", "turn": 7}])
    assert "wanted before: Old" in groups_brief(state)
    long = StateDelta("set", "guild", "goal", "word " * 21)
    assert "at most" in (check_extracted(long, state, ["pc"]) or "")
    written = StateDelta("set", "guild", "past_goals", [])
    assert check_extracted(written, state, ["pc"])


def test_the_dead_leave_a_group_in_the_world() -> None:
    state = _guild(_state())
    state.entities["bram"].attrs["dead"] = True
    assert faction_upkeep(state) == [StateDelta("set", "guild", "members", ["osk"])]


def test_a_turn_saves_the_group_and_prices_a_harm(tmp_path: Path) -> None:
    extracted = {
        "deltas": [{"op": "create", "target": "guild", "path": "", "value": GUILD}],
        "scene": {"came_along": []},
    }
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion(json.dumps({"kind": "freeform", "foes": []}), usage)]),
        FakeProvider([Completion(NARRATION, usage)]),
        FakeProvider([Completion(json.dumps(extracted), usage)]),
    )
    with MemoryStore(tmp_path / "c.sqlite3") as store:
        result = TurnPipeline(
            registry.load("simple_d6"), providers, store, TurnPrompts.load(), "pc"
        ).run("I look at his badge.", _state(), 1)
    guild = result.state.entities["guild"].attrs
    assert guild[STANDING] == {"score": 0} and guild["members"] == ["osk"]

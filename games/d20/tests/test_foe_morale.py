"""Foes who give up (D-035, issue #317): when morale may break, the AI as GM picks fight on,
flee or surrender; code applies it."""

from __future__ import annotations

from pathlib import Path

from aigm_d20 import with_rules_pack

from aigm.core import FIGHT_TARGET, SCENE_TARGET, GameState
from aigm.dice import Dice, Roll
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult, replay
from aigm.ruleset import Resolution
from aigm.session.providers import fake_providers

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = with_rules_pack(SAMPLE)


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


def _state(hp: int = 3, meters: int = 0, **rook: object) -> dict:
    pc = {"kind": "character", **RS.new_character({"name": "Wren"})}
    foe = {
        "kind": "character",
        "name": "Rook",
        "foe_kind": "cutpurse",
        "creature": "humanoid",
        "weapon": "Club",
        "skills": {"Blades": 11, "Evading": 12},
        "hp": hp,
        "max_hp": 8,
        **rook,
    }
    return {
        "entities": {"p": pc, "rook": foe},
        "scene": {"location": None, "present": ["p", "rook"], "summary": ""},
        "fight": {
            "round": 1,
            "pcs": ["p"],
            "fighters": ["p", "rook"],
            "joining": [],
            "cards": {"p": 1, "rook": 2},
            "distance": {"rook": meters},
        },
        "party": ["p"],
    }


def _turn(state: dict, pick: str | None, dice: Dice):
    action = RS.press("p", "hold", None, state)
    targets = [{"foe": "rook", "target": pick, "phase": "after"}] if pick else []
    return RS.resolve_attacks(action, Resolution(True, "", [], {"targets": targets}), state, dice)


def test_a_badly_hurt_foe_is_asked_and_one_that_is_not_is_not() -> None:
    action = RS.press("p", "hold", None, _state())
    turn = RS.foe_target(action, Resolution(True, ""), _state(), Dice(1))
    assert turn is not None and "badly hurt" in turn.question
    assert [o for o, _ in turn.targets] == ["fight", "flee", "surrender"]
    assert RS.foe_target(action, Resolution(True, ""), _state(hp=8), Dice(1)) is None
    steady = _state(never_breaks=True)
    assert RS.foe_target(action, Resolution(True, ""), steady, Dice(1)) is None


def test_a_foe_whose_side_is_mostly_down_is_asked() -> None:
    state = _state(hp=8)
    pal = {**state["entities"]["rook"], "name": "Jay", "hp": 0}
    crow = {**pal, "name": "Crow"}
    state["entities"].update(jay=pal, crow=crow)
    state["scene"]["present"] += ["jay", "crow"]
    state["fight"]["fighters"] += ["jay", "crow"]
    state["fight"]["cards"].update(jay=3, crow=4)
    state["fight"]["distance"].update(jay=0, crow=0)
    action = RS.press("p", "hold", None, state)
    turn = RS.foe_target(action, Resolution(True, ""), state, Dice(1))
    assert turn is not None and "most of its side is down" in turn.question


def test_a_surrender_takes_the_foe_out_and_wins_the_fight() -> None:
    result = _turn(_state(), "surrender", Dice(1))
    assert result.details["attacks"] == [] and result.details["outcome"] == "won"
    assert any(d.target == "rook" and d.path == "surrendered" and d.value for d in result.deltas)
    assert "Rook surrenders." in RS.narration_brief(result)


def test_fighting_on_is_asked_once_per_reason() -> None:
    result = _turn(_state(), "fight", Scripted(15))
    fight = [d.value for d in result.deltas if d.target == FIGHT_TARGET][-1]
    assert fight["morale"] == {"rook": ["it is badly hurt"]}
    assert len(result.details["attacks"]) == 1
    again = {**_state(), "fight": {**_state()["fight"], "morale": fight["morale"]}}
    action = RS.press("p", "hold", None, again)
    assert RS.foe_target(action, Resolution(True, ""), again, Dice(1)) is None


def test_a_flight_from_afar_leaves_the_scene() -> None:
    result = _turn(_state(meters=6), "flee", Dice(1))
    assert any(
        d.target == SCENE_TARGET and d.op == "remove" and d.value == "rook" for d in result.deltas
    )
    assert result.details["outcome"] == "won"
    assert "Rook flees." in RS.narration_brief(result)


def test_breaking_away_from_melee_risks_a_free_attack() -> None:
    # Rook fails its Evading roll (20), Wren's sword hits (5) for 8 + d4 3, less Leather 1.
    result = _turn(_state(), "flee", Scripted(20, 5, 8, 3))
    assert any(d.target == "rook" and d.path == "hp" and d.value == 0 for d in result.deltas)
    assert not any(d.target == SCENE_TARGET for d in result.deltas)  # cut down as it ran
    safe = _turn(_state(), "flee", Scripted(1))
    assert any(d.target == SCENE_TARGET for d in safe.deltas)


def test_the_gm_pick_runs_through_the_pipeline_and_replays(tmp_path: Path) -> None:
    game = GameState.from_json(_state())
    action = RS.press("p", "hold", None, game.to_json())
    providers = fake_providers("Wait")
    answer = '{"target":"surrender","reason":"Rook drops the club and begs."}'
    gm = FakeProvider([Completion(answer, Usage(1, 1, 0.0))] * 5)
    prompts = TurnPrompts.load()
    with MemoryStore(tmp_path / "c.sqlite") as store:
        pipeline = TurnPipeline(
            RS, Providers(gm, providers.narrator, providers.extractor), store, prompts, "p"
        )
        result = pipeline.start("Wait", game, 1, pressed=action)
        assert isinstance(result, TurnResult)
    assert result.state.to_json()["entities"]["rook"]["surrendered"] is True
    brief = RS.narration_brief(result.event.resolution)
    assert "Rook surrenders (Rook drops the club and begs)." in brief
    with MemoryStore(tmp_path / "r.sqlite") as store:
        again = replay(result.event, game, ruleset=RS, memory=store, prompts=prompts, player_id="p")
    assert again.state.to_json() == result.state.to_json()


def test_a_foe_breaks_where_the_setting_says() -> None:
    from aigm_d20 import monsters

    assert monsters.cowardly({"foe_breaks": "first_blood", "hp": 7, "max_hp": 8})
    assert not monsters.cowardly({"foe_breaks": "first_blood", "hp": 8, "max_hp": 8})
    assert monsters.cowardly({"foe_breaks": "half", "hp": 4, "max_hp": 8})
    assert not monsters.cowardly({"foe_breaks": "half", "hp": 5, "max_hp": 8})
    assert not monsters.cowardly({"foe_breaks": "never", "hp": 1, "max_hp": 8})
    assert not monsters.cowardly({"foe_breaks": "never", "cowardly": True, "hp": 1, "max_hp": 8})
    # It flees at its turn, by code, and is not put to the AI's morale pick.
    action = RS.press("p", "hold", None, _state())
    for point in ("never", "half", "first_blood"):
        state = _state(foe_breaks=point)
        assert RS.foe_target(action, Resolution(True, ""), state, Dice(1)) is None
    out = _turn(_state(foe_breaks="half"), None, Dice(1))
    assert out.details["gave_up"] == [
        {"name": "Rook", "how": "flee", "reason": "it has had enough"}
    ]

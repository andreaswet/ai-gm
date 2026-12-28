"""Foes topple, disarm and grapple, help each other, sensible mishaps, and friends too far
to rally or save (issue #409)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from aigm_d20 import _Changes, maneuvers, with_rules_pack
from aigm_d20 import fight as fights
from aigm_d20.pack import Mishap

from aigm.core import GameState
from aigm.dice import Dice, Roll
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.ruleset import Action, Resolution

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


def _rook(name: str, **more: object) -> dict:
    return {
        "kind": "character",
        "name": name,
        "foe_kind": "cutpurse",
        "creature": "humanoid",
        "skills": {"Blades": 11, "Brawling": 12, "Evading": 12},
        "hp": 8,
        "max_hp": 8,
        **more,
    }


def _state() -> dict:
    wren = {"kind": "character", **RS.new_character({"name": "Wren"})}
    ash = {"kind": "character", **RS.new_character({"name": "Ash"})}
    return {
        "entities": {"p": wren, "ash": ash, "rook": _rook("Rook"), "jay": _rook("Jay")},
        "scene": {"location": None, "present": ["p", "ash", "rook", "jay"], "summary": ""},
        "fight": {
            "round": 1,
            "pcs": ["p", "ash"],
            "fighters": ["p", "ash", "rook", "jay"],
            "joining": [],
            "cards": {"p": 1, "rook": 2, "jay": 3, "ash": 4},
            "distance": {"rook": 0, "jay": 0},
        },
        "party": ["p", "ash"],
    }


def _round(state: dict, picks: list[dict], dice: Dice) -> Resolution:
    action = RS.press("p", "hold", None, state)
    details = {"targets": [{**p, "phase": "after"} for p in picks]}
    return RS.resolve_attacks(action, Resolution(True, "", [], details), state, dice)


def _fight(result: Resolution) -> dict:
    return [d.value for d in result.deltas if d.target == "@fight"][-1]


def test_a_foe_with_two_targets_is_offered_special_moves() -> None:
    state = _state()
    action = RS.press("p", "hold", None, state)
    turn = RS.foe_target(action, Resolution(True, ""), state, Dice(1))
    assert turn is not None and turn.foe == "rook"
    offered = [o for o, _ in turn.targets]
    assert offered[:2] == ["p", "ash"]
    assert {"topple:p", "disarm:p", "grapple:p", "help:jay"} <= set(offered)
    assert "`disarm:ID` (take their weapon)" in turn.guide
    assert maneuvers.guide(turn.targets[:2]) == ""  # only plain attacks to choose from


def test_the_ai_reads_what_the_offered_moves_mean() -> None:
    state = _state()
    turn = RS.foe_target(RS.press("p", "hold", None, state), Resolution(True, ""), state, Dice(1))
    assert turn is not None and turn.guide
    plain = replace(turn, targets=turn.targets[:2], guide="")
    picks = [Completion('{"target": "p"}', Usage(0, 0, 0.0))] * 2
    gm = FakeProvider(picks)
    with MemoryStore(":memory:") as memory:
        providers = Providers(gm, FakeProvider(), FakeProvider())
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "p")
        for each in (turn, plain):
            pipeline._pick_target(each, GameState.from_json(state), [])  # noqa: SLF001
    with_moves, without = (call.messages[-1]["content"] for call in gm.calls)
    last = turn.targets[-1]
    assert f"{last[0]}: {last[1]}\n\n{turn.guide}" in with_moves
    assert "topple" not in without


def test_a_foe_topples_a_player_character_with_an_opposed_roll() -> None:
    state = _state()
    for seed in range(100):
        result = _round(state, [{"foe": "rook", "target": "topple:p"}], Dice(seed))
        fight = _fight(result)
        if fights.is_prone(fight, "p"):
            break
    else:
        raise AssertionError("Rook never toppled Wren")
    assert any("Rook topples Wren" in line for line in fight.get("log", []) + [str(result)])


def test_a_foe_disarms_a_player_character() -> None:
    state = _state()
    for seed in range(100):
        result = _round(state, [{"foe": "rook", "target": "disarm:p"}], Dice(seed))
        if ("p", "weapon", None) in [(d.target, d.path, d.value) for d in result.deltas]:
            break
    else:
        raise AssertionError("Rook never disarmed Wren")


def test_help_gives_the_next_foe_a_boon_and_spends_the_helpers_turn() -> None:
    state = _state()
    picks = [{"foe": "rook", "target": "help:jay"}, {"foe": "jay", "target": "p"}]
    result = _round(state, picks, Dice(4))
    (jay,) = result.details["attacks"]  # Rook strikes nobody: its turn went to helping
    assert jay["name"] == "Jay" and len(jay["dice"]) == 2  # the help is a boon
    fight = _fight(result)
    assert "Rook helps Jay" in fight["log"] and fight["helped"] == []


def test_a_stray_shot_row_is_set_aside_with_no_friend_to_hit() -> None:
    state = _state()
    state["fight"]["fighters"] = ["p", "rook"]
    state["fight"]["pcs"] = ["p"]
    del state["entities"]["ash"]
    rows = (Mishap("strays into a friend", "friend"), Mishap("slips", "none"))
    details: dict = {}
    mishap, _ = RS._mishap(_Changes(state), state, "p", "rook", rows, Scripted(1), details)  # noqa: SLF001
    assert mishap.effect == "none"


def test_a_friend_too_far_away_cannot_rally_or_save() -> None:
    state = _state()
    state["entities"]["ash"].update(hp=0, death={"ok": 0, "fail": 0, "fresh": False})
    for kind in ("rally", "save_life"):
        params = {"target": "ash", "too_far": True, "too_far_reason": "across the ravine"}
        result = RS.resolve(Action(kind, "p", params), state, Dice(1))
        assert not result.success and "too far away" in result.summary
        assert "across the ravine" in result.summary

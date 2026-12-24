"""Companions share the talking (D-274, #992)."""

from __future__ import annotations

from pathlib import Path

from aigm import registry
from aigm.core import CAMPAIGN_TARGET, Entity, GameState, Scene
from aigm.core.delta import apply_deltas
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.focus import FOCUS
from aigm.pipeline.voices import MOMENT_REST, VOICES, companions, voices_brief, voices_deltas
from aigm.ruleset import StateDelta

RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
TEXT = TurnPrompts.load().voices


class Script(Dice):
    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        return (self.values.pop(0),)


def _state(*names: str) -> GameState:
    bond = {"agreed_by": "pc", "approves": "a", "disapproves": "b", "goal": "c", "step": 0}
    people = {
        n.lower().split()[0]: Entity(
            n.lower().split()[0],
            "character",
            {"name": n, "companion": True, "companionship": bond},
        )
        for n in names
    }
    pc = {"pc": Entity("pc", "character", {"name": "Ash"})}
    return GameState(entities={**pc, **people}, scene=Scene(present=["pc", *people]))


def _brief(state, said="I walk on.", calm=False, turn=9, dice=None) -> tuple[str, bool]:
    return voices_brief(state, said, calm, turn, dice or Script(), TEXT)


def test_three_companions_each_get_a_turn_before_anyone_gets_a_second() -> None:
    state, order = _state("Mara Vell", "Osk", "Tova"), []
    for _ in range(6):
        first = companions(state)[0]
        name = state.entities[first].attrs["name"]
        assert f"it is {name}'s turn" in _brief(state)[0]
        order.append(first)
        told = f'Rain falls.\n\n{name.split()[0]} (low): "Aye."\n\nAsh: "Well."'
        state = apply_deltas(state, voices_deltas(state, told, None))
    assert order == ["mara", "osk", "tova"] * 2


def test_who_speaks_out_of_turn_has_had_theirs() -> None:
    state = _state("Mara", "Osk", "Tova")
    state = apply_deltas(state, voices_deltas(state, 'Osk: "Hm."', None))
    assert companions(state) == ["mara", "tova", "osk"]
    assert voices_deltas(state, "Nobody says a word.", None) == []


def test_the_one_the_player_names_answers() -> None:
    state = _state("Mara", "Osk")
    text, moment = _brief(state, "Osk, what do you see?", calm=True)
    assert "speaks to Osk, who answers" in text and not moment


def test_small_moments_come_only_when_calm_and_rested() -> None:
    state = _state("Mara", "Osk")
    text, moment = _brief(state, calm=True, dice=Script(1, 4))
    assert moment and "Mara and Osk squabble" in text
    assert _brief(state, calm=True, dice=Script(2))[1] is False
    assert _brief(state, calm=False)[1] is False  # a roll, or something else set up
    state = apply_deltas(state, voices_deltas(state, "", 9))
    assert state.campaign[VOICES]["moment"] == 9
    assert _brief(state, calm=True, turn=10)[1] is False  # no dice are rolled at all
    assert _brief(state, calm=True, turn=9 + MOMENT_REST, dice=Script(1, 1))[1] is True
    state.fight = {"round": 1}
    assert _brief(state, calm=True) == ("", False)


def test_one_companion_alone_has_moments_but_no_turns() -> None:
    state = _state("Mara")
    assert _brief(state) == ("", False)
    assert "Give Mara" in _brief(state, calm=True, dice=Script(1, 3))[0]
    assert _brief(_state()) == ("", False)


def test_someone_sidelined_for_cutting_in_gets_no_turn_until_named() -> None:
    state = _state("Mara", "Osk", "Tova")
    out = {"at": state.scene.location, "out": ["mara"]}
    state = apply_deltas(state, [StateDelta("set", CAMPAIGN_TARGET, "", {FOCUS: out})])
    assert "it is Osk's turn" in _brief(state)[0]
    assert "Osk" in _brief(state, calm=True, dice=Script(1, 1))[0]
    assert "speaks to Mara, who answers" in _brief(state, "Mara, come here.")[0]


def test_someone_who_cannot_speak_gets_no_turn_and_is_no_partner() -> None:
    state = _state("Mara", "Osk")
    text, moment = voices_brief(state, "I wait.", True, 9, Script(1, 1), TEXT, ["mara"])
    assert moment and "Osk" in text and "Mara" not in text
    assert voices_brief(state, "Mara!", True, 9, Script(2), TEXT, ["mara"]) == ("", False)


def test_a_sleeping_companion_is_silent_in_play() -> None:
    state = _state("Mara", "Osk")
    state.party = ["pc"]
    state.entities["mara"].attrs["asleep"] = {"until": 99999}
    done = Completion('{"kind":"freeform","deltas":[]}', Usage(0, 0, 0.0))
    providers = Providers(*(FakeProvider([done]) for _ in range(3)))
    with MemoryStore(":memory:") as memory:
        ruleset = registry.load("d20", RULES / "sample")
        pipeline = TurnPipeline(ruleset, providers, memory, TurnPrompts.load(), "pc")
        pipeline.run("Mara, look at this.", state, 2)
    assert "speaks to Mara" not in providers.narrator.calls[0].messages[-1]["content"]

"""The weather on land, kept by code (D-285, #1012)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState
from aigm.core.delta import apply_deltas
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.skies import SEASON_DAYS, SKIES, SKY, sky_deltas, sky_words

RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
RS = registry.load("d20", RULES / "sample")
UNITS = RS.clock_units()
DAY = UNITS[-1].size


def _days(seed: int, hours: int = 400) -> list[int]:
    """The step of the sky at each quarter of a day."""
    state, steps, dice = GameState(), [], Dice(seed)
    for n in range(hours):
        state.clock = n * DAY // 4
        state = apply_deltas(state, sky_deltas(state, UNITS, dice))
        steps.append(state.campaign[SKY]["step"])
    return steps


def test_the_weather_is_seeded_holds_and_changes_one_step_at_a_time() -> None:
    steps = _days(3)
    assert steps == _days(3) and steps != _days(4)
    assert all(abs(a - b) <= 1 for a, b in zip(steps, steps[1:], strict=False))
    assert set(steps) == set(range(len(SKIES)))
    assert steps.count(4) < steps.count(0)  # storms are rarer than clear skies
    state = GameState()
    state = apply_deltas(state, sky_deltas(state, UNITS, Dice(1)))
    assert sky_deltas(state, UNITS, Dice(2)) == []  # the same hour, the same weather


def test_after_a_long_journey_the_weather_is_still_ahead_of_the_clock() -> None:
    state = GameState(campaign={SKY: {"step": 2, "until": 5, "season": 0}}, clock=400 * DAY)
    state = apply_deltas(state, sky_deltas(state, UNITS, Dice(1)))
    assert state.campaign[SKY]["until"] >= state.clock + DAY // 4  # it holds, as any does


def test_the_season_follows_the_calendar_and_only_where_the_pack_has_a_climate() -> None:
    state = GameState(campaign={SKY: {"step": 3, "until": 9**9, "season": 2}})
    assert sky_words(state, UNITS, None) == "light rain"
    assert sky_words(state, UNITS, "temperate") == "light rain, cool, autumn"
    assert sky_words(state, UNITS, "warm") == "light rain, hot"
    state.clock = SEASON_DAYS * DAY
    assert sky_words(state, UNITS, "temperate") == "light snow, freezing, winter"
    assert sky_words(state, UNITS, "warm") == "light rain, hot"
    state.clock *= 3
    assert sky_words(state, UNITS, "temperate") == "light rain, warm, summer"


@pytest.mark.parametrize("climate", [None, "cold"])
def test_the_narrator_is_told(climate: str | None) -> None:
    done = Completion('{"kind":"freeform","deltas":[]}', Usage(0, 0, 0.0))
    providers = Providers(*(FakeProvider([done]) for _ in range(3)))
    state = GameState(entities={"pc": Entity("pc", "character", {"name": "Ash"})})
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.climate = climate
        result = pipeline.run("I look up.", state, 1)
    with MemoryStore(":memory:") as memory:
        again = replay(
            result.event,
            state,
            ruleset=RS,
            memory=memory,
            prompts=TurnPrompts.load(),
            player_id="pc",
            prepare=lambda p: setattr(p, "climate", climate),
        )
    assert again.state == result.state
    told = providers.narrator.calls[0].messages[-1]["content"]
    words = sky_words(result.state, UNITS, climate)
    assert f"The weather outdoors now, kept by code: {words}." in told

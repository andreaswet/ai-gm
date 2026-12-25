"""The weather on land, kept by code (D-285, #1012).

It holds for some hours, then moves at most one step along :data:`SKIES`. A setting pack may
name its ``climate``; then the season follows the calendar and says how warm it is and
whether snow falls. Without one there is only the sky. A ship's own weather comes first."""

from __future__ import annotations

from collections.abc import Sequence

from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.dice import BACKGROUND, Dice
from aigm.ruleset import JSON, ClockUnit, StateDelta

SKY = "sky"
"""The campaign key: the ``step`` along :data:`SKIES`, the clock ``until`` which it holds
and the ``season`` the campaign began in."""
SKIES = ("clear", "some clouds", "overcast", "light rain", "heavy rain and hard wind")
SNOW = {"light rain": "light snow", "heavy rain and hard wind": "heavy snow and hard wind"}
SEASONS = ("spring", "summer", "autumn", "winter")
SEASON_DAYS = 90
CLIMATES: dict[str, tuple[str, ...]] = {
    "warm": ("hot",) * 4,
    "temperate": ("mild", "warm", "cool", "freezing"),
    "cold": ("cold", "cool", "freezing", "bitterly cold and freezing"),
}
"""How each season feels, in the order of :data:`SEASONS`."""
CATCH_UP = 6
"""The most changes worked out at once, after a long journey."""


def _record(state: GameState) -> JSON | None:
    record = (state.campaign or {}).get(SKY)
    return record if isinstance(record, dict) else None


def sky_deltas(state: GameState, units: Sequence[ClockUnit], dice: Dice) -> list[StateDelta]:
    """The weather for the time it is now, when the last has run its hours."""
    if not units:
        return []
    record, day = _record(state), units[-1].size
    if record is None:
        (step,) = dice.roll(1, 3, f"{BACKGROUND}the weather")
        (season,) = dice.roll(1, len(SEASONS), f"{BACKGROUND}the season")
        record = {"step": step - 1, "until": state.clock, "season": season - 1}
    elif state.clock < record["until"]:
        return []
    step, until = record["step"], record["until"]
    for _ in range(CATCH_UP):
        (roll,) = dice.roll(1, 6, f"{BACKGROUND}the weather changes")
        better = 4 if step > 2 else 2  # rain passes sooner than it comes
        step += -1 if roll <= better else 1 if roll > 4 else 0
        step = max(0, min(len(SKIES) - 1, step))
        (quarters,) = dice.roll(1, 4, f"{BACKGROUND}how long the weather holds")
        holds = max(1, quarters * day // 4)
        until += holds
        if until > state.clock:
            break
    else:  # further behind than that: the last change came just now
        until = state.clock + holds
    new = {**record, "step": step, "until": until}
    return [StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), SKY: new})]


def sky_now(
    state: GameState, units: Sequence[ClockUnit], climate: str | None
) -> tuple[str, str, str]:
    """The sky, one of :data:`SKIES` or :data:`SNOW`, with how warm it is and the season
    where the climate tells. All empty before the first roll."""
    if not units or (record := _record(state)) is None:
        return "", "", ""
    sky = SKIES[record["step"]]
    if climate is None:
        return sky, "", ""
    season = (record["season"] + state.clock // units[-1].size // SEASON_DAYS) % len(SEASONS)
    feels = CLIMATES[climate][season]
    if "freezing" in feels:
        sky = SNOW.get(sky, sky)
    return sky, feels, "" if climate == "warm" else SEASONS[season]


def sky_words(state: GameState, units: Sequence[ClockUnit], climate: str | None) -> str:
    """The weather now in a few words, or nothing before the first roll."""
    return ", ".join(filter(None, sky_now(state, units, climate)))


def sky_brief(words: str) -> str:
    return f"\nThe weather outdoors now, kept by code: {words}." if words else ""

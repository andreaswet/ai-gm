"""Which weather is where in a campaign (D-413)."""

from __future__ import annotations

from aigm.core import GameState
from aigm.core.clock import clock_days
from aigm.core.weather import Squall, Weather, sky_at, weather_at
from aigm.pipeline.own import own_systems
from aigm.ruleset import Ruleset
from aigm.session.settings import SettingPack


def weather_in(
    setting: SettingPack | None, ruleset: Ruleset, seed: int, state: GameState
) -> dict[str, tuple[Weather, tuple[Squall, ...]]]:
    """The weather now of every place with a climate of its own, and its squalls, by place ID."""
    day = clock_days(state.clock, ruleset.clock_units())
    if setting is None or day is None:
        return {}
    return {
        place: sky_at(setting.climates[climate], place, seed, day, setting.first_day)
        for place, climate in setting.place_climates.items()
    }


def weather_here(
    setting: SettingPack | None, ruleset: Ruleset, seed: int, state: GameState
) -> Weather | None:
    """The weather where the party is: what the game's rules have set, else the climate's."""
    ruled = own_systems(ruleset).weather(state)
    return ruled if ruled is not None else climate_here(setting, ruleset, seed, state)


def climate_here(
    setting: SettingPack | None, ruleset: Ruleset, seed: int, state: GameState
) -> Weather | None:
    """The weather of the nearest place around the party with a climate; ``None`` without."""
    day = clock_days(state.clock, ruleset.clock_units())
    if setting is None or day is None:
        return None
    around = (place.id for place in state.place_chain(state.scene.location))
    place = next((pid for pid in around if pid in setting.place_climates), None)
    if place is None:
        return None
    climate = setting.climates[setting.place_climates[place]]
    return weather_at(climate, place, seed, day, setting.first_day)

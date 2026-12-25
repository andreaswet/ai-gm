"""Where the party is as plain data, for a view that draws it (D-347).

It holds names, never looks: the setting's own files say how a place, a person or a sky with
that name is drawn. Nothing is here that the Play page doesn't show or the character couldn't
see by looking up.
"""

from __future__ import annotations

from aigm.core import GameState
from aigm.core.clock import daylight
from aigm.core.names import entity_title
from aigm.core.worldmap import Atlas
from aigm.pipeline.skies import sky_now
from aigm.pipeline.world import world_of
from aigm.ruleset import JSON, Ruleset


def surroundings(
    ruleset: Ruleset, state: GameState, atlas: Atlas | None, climate: str | None, seed: int
) -> JSON:
    """The places the party is in, the smallest first, with the light and the weather
    outdoors. ``weather`` is empty until the campaign has any."""
    units = ruleset.clock_units()
    weather = world_of(ruleset).sky(state, ruleset, atlas, seed).lower()
    return {
        "places": [
            {"id": place.id, "name": entity_title(place.attrs) or place.id, "scale": place.scale}
            for place in state.place_chain(state.scene.location)
        ],
        "light": daylight(state.clock, units),
        "weather": weather or sky_now(state, units, climate)[0],
    }

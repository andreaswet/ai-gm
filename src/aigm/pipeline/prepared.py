"""A prepared campaign from a setting pack (D-127): hidden GM notes and background.

Notes live in the pack, never in game state, so neither the player's views nor memory
search can show them. The narrator gets only the notes of the place the party is at and the
places it is inside, so it cannot spoil a site the party hasn't reached.
"""

from __future__ import annotations

from collections.abc import Mapping

from aigm.core import GameState, display_name, entity_title


def notes_brief(state: GameState, notes: Mapping[str, str], background: str | None) -> str:
    """Brief text: the campaign background and the notes of the current place chain."""
    lines = [f"- Campaign background: {background}"] if background else []
    for place in reversed(state.place_chain(state.scene.location)):
        if text := notes.get(place.id):
            lines.append(f"- {display_name(place.id, entity_title(place.attrs))}: {text}")
    if not lines:
        return ""
    return (
        "\nHidden GM notes, for you alone. Never read them out: the party learns these "
        "things only by finding them in play.\n" + "\n".join(lines)
    )

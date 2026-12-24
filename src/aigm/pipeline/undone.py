"""A failed roll the story told as a success, put right on the next turn (D-272, #990).

The extractor quotes the words that show it, asked only on a turn where the player's own roll
failed. Code checks the quote, and the next brief sets it right with what else code refused
(#867)."""

from __future__ import annotations

from string import Template

from aigm.pipeline.appointments import QUOTE_LIMIT, _quoted
from aigm.ruleset import JSON, Resolution

UNDONE = "failed_shown_done"
OWN_DICE = "own_dice"
"""Marks a resolution whose own dice fell, unlike a refusal that rolled nothing. Success is
read when the turn is told, since a push or a reroll can change it either way."""
UNDONE_SCHEMA: JSON = {
    "type": "string",
    "description": f"The narration's own words, at most {QUOTE_LIMIT}, that show the failed "
    "action achieved.",
}


def roll_failed(resolution: Resolution | None) -> bool:
    """Whether the player's own roll failed, after any push or reroll."""
    if resolution is None or resolution.success:
        return False
    return resolution.details.get(OWN_DICE) is True


def undone_line(output: object, narration: str, template: str) -> list[str]:
    quote = output.get(UNDONE) if isinstance(output, dict) else None
    if not _quoted(quote, narration):
        return []
    return [Template(template).safe_substitute(quote=" ".join(str(quote).split()).strip('"“”'))]

"""What an errand that didn't go well turned into (D-275), shared by the d20 rulesets."""

from __future__ import annotations

from aigm.dice import BACKGROUND, Dice
from aigm.ruleset import JSON, StateDelta, Tasks

MISHAPS = {"part": ("false", "", ""), "failed": ("hurt", "followed", "")}
"""What an outcome may turn into, each as likely, with ``""`` for no more than it was."""
NEWS = ("ask", "scout")
"""The kinds of errand that bring news, which can be wrong."""
HURT_DIE = 6
"""HP somebody hurt on an errand loses, never the last one."""


def errand_mishap(
    rules: Tasks, person: str, kind: str, outcome: str, state: JSON, dice: Dice
) -> tuple[str, list[StateDelta]]:
    """The mishap and what it costs them. Hidden dice, so they give no wrong news away."""
    mishaps = MISHAPS.get(outcome)
    if mishaps is None or (outcome == "part" and kind not in NEWS):
        return "", []
    (roll,) = dice.roll(1, len(mishaps), f"{BACKGROUND}how the errand turned out")
    if (mishap := mishaps[roll - 1]) != "hurt":
        return mishap, []
    (lost,) = dice.roll(1, HURT_DIE, f"{BACKGROUND}hurt on the errand")
    wound = rules.task_points(person, {"hp": lost}, state, most=True)
    return (mishap, wound) if wound else ("", [])

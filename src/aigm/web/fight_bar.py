"""The action bar of a fight on the pirate game's play screens (D-354): a picture for each
thing to do, with the numbers the ruleset gives."""

from __future__ import annotations

from dataclasses import dataclass

from aigm.session import Button, CampaignSession, Panel

JSON = dict[str, object]


@dataclass(frozen=True)
class Plate:
    """One picture in the action bar of the pirate game's play screens (D-354): a button, or
    all the ways to move. With no ``buttons`` it can't be pressed now, and ``why`` says why."""

    icon: str
    title: str
    buttons: tuple[Button, ...]
    walk: bool = False
    why: str = ""


def plates(buttons: tuple[Button, ...], walk: bool = False) -> list[Plate]:
    """The bar's pictures: the attack and moving first, so that they keep their keys, and the
    rest in the ruleset's order. What can't be pressed keeps its place."""
    out = []
    main = next((b for b in buttons if b.icon in ("strike", "shoot")), None)
    moves = [b for b in buttons if b.group == "move"]
    for button in sorted(buttons, key=lambda b: b is not main and b.group != "move"):
        if button.group == "end" or button in moves[1:]:
            continue
        same = moves if button.group == "move" else [button]
        live = tuple(b for b in same if b.enabled)
        moving = button.group == "move"
        title = "Move" if moving else button.label
        icon = "move" if moving else button.icon or button.group
        out.append(Plate(icon, title, live, moving and walk, "" if live else button.reason))
    return out


def _chances(data: JSON) -> dict[tuple[str, str], int]:
    return {
        (row["button"], row["option"]): row["chance"]
        for rows in data["targets"].values()
        for row in rows
    }


def on_stage(session: CampaignSession, panel: Panel | None, actor: str | None) -> dict[str, object]:
    """What a fight adds to the pirate game's play screens (D-354). The first hero may
    be down: the buttons are then for the hero the fight itself names."""
    data = session.fight_data(session.summary().turn, actor)
    if data["actor"] and data["actor"] != actor:
        actor = data["actor"]
        panel = session.panel(actor)
    return {
        "data": data,
        "actor": actor,
        "panel": panel,
        "plates": plates(panel.buttons, bool(data["reach"])) if panel else [],
        "ending": next((b for b in panel.buttons if b.group == "end"), None) if panel else None,
        "chances": _chances(data),
    }

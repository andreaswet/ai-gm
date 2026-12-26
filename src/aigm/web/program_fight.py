"""A land fight and a waiting roll as the desktop program is told them (D-394): the fight data its
3D view draws, and in words what stands on the play screen around it (``_stage_fight.html``,
``_stage.html`` and ``_waiting.html``). What can be pressed comes as an *act*, as in
:mod:`aigm.web.program`."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from fastapi import Request

from aigm.session import Button, Panel

from .fight3d import Plate

JSON = dict[str, Any]
Shown = Mapping[str, Any]
Act = Callable[..., JSON]

PAINTED = ("broadside", "move", "shoot", "strike")
"""The plates with a painted picture (``static/icons``); the others have a line icon."""
ROOM = 6
"""Plates in the bar, the one for what has no room and the one for abilities among them."""


def here(shown: Shown) -> dict[str, str]:
    """What every form sends in a fight, as ``post`` in ``fight3d.js`` has it: the turn that is on
    the screen, so that the answer tells what happened since (D-259), and who acts."""
    if "data" not in shown:
        return {}
    return {"shown": str(shown["data"]["turn"]), "actor": shown["actor"] or ""}


def _post(request: Request, route: str, shown: Shown, words: str, **fields: str) -> JSON:
    path = request.url_for(route, name=shown["name"]).path
    return {"words": words, "path": path, "fields": {**here(shown), **fields}}


def _presses(button: Button, shown: Shown, act: Act, named: bool = False) -> list[JSON]:
    """One act for each option of a button, or one for a button without any. ``named`` says what
    the button is called as well, where that stands nowhere else."""
    out = []
    for at, (value, label) in enumerate(button.options or ((None, ""),)):
        chance = shown["chances"].get((button.id, value))
        own = button.option_rolls[at] if button.option_rolls else ""
        roll = f"{chance}% to hit" if chance is not None else own or button.roll
        why = " ".join(filter(None, (button.why, *button.option_whys[at : at + 1])))
        words = " · ".join(filter(None, (button.label if named or not label else "", label)))
        fields = {"button": button.id} | ({"option": value} if value is not None else {})
        out.append({**act(words, **fields), "roll": roll, "why": why, "to": value or ""})
    return out


def _moves_left(panel: Panel) -> str:
    left = panel.moves
    return f"{left.current} of {left.maximum} {left.label} left" if left else ""


def _plate(plate: Plate, request: Request, shown: Shown, act: Act) -> JSON:
    """One picture in the bar. It is pressed itself when it has one act and nothing to say first;
    else it opens its acts above the bar."""
    painted = ""
    if plate.icon in PAINTED:
        painted = request.url_for("static", path=f"/icons/{plate.icon}.webp").path
    moving = plate.icon == "move"
    acts = [
        press
        for button in plate.buttons
        for press in _presses(button, shown, act, named=moving or len(plate.buttons) > 1)
    ]
    first = plate.buttons[0] if plate.buttons else None
    asks = first.confirm if first and not moving else ""
    opens = bool(acts) and (plate.walk or len(acts) > 1 or bool(asks))
    line = _moves_left(shown["panel"]) if moving and acts else first.roll if first else ""
    if acts and not opens:
        target = acts[0]["words"] if acts[0]["to"] else ""
        line = " · ".join(filter(None, (target, acts[0]["roll"])))
    return {
        "icon": plate.icon,
        "picture": painted,
        "title": plate.title,
        "line": line,
        "why": plate.why or (acts[0]["why"] if acts and not opens else ""),
        "asks": asks,
        "opens": opens,
        "walk": plate.walk,
        "acts": acts,
    }


def _bar(shown: Shown, request: Request, act: Act) -> list[JSON]:
    """The bar's plates, with one for all that has no room of its own."""
    powers = bool(shown["summary"].abilities)
    room = ROOM - powers
    every = [_plate(plate, request, shown, act) for plate in shown["plates"]]
    out = every if len(every) <= room else every[: room - 1]
    if rest := every[len(out) :]:
        named = [plate for plate in shown["plates"][len(out) :] if plate.buttons]
        out = [
            *out,
            {
                **dict.fromkeys(("line", "why", "asks", "picture"), ""),
                "icon": "more",
                "title": f"More actions ({len(rest)})",
                "opens": True,
                "walk": False,
                "acts": [
                    press
                    for plate in named
                    for button in plate.buttons
                    for press in _presses(button, shown, act, named=True)
                ],
                "shut": [[plate["title"], plate["why"]] for plate in rest if not plate["acts"]],
            },
        ]
    if powers:
        out = [*out, _abilities(request, shown)]
    return out


def _abilities(request: Request, shown: Shown) -> JSON:
    """They have no screen in the program yet, so their plate opens today's page."""
    page = request.url_for("play", name=shown["name"]).path
    texts = dict.fromkeys(("why", "asks", "picture"), "")
    return {
        **texts,
        "icon": "abilities",
        "title": "Abilities",
        "line": "in the browser",
        "opens": False,
        "walk": False,
        "acts": [],
        "page": page,
    }


def _thrown(shown: Shown) -> list[int]:
    """The first die of the newest turn's first roll, for the close shot of its blow: how many
    sides it has and the one that came up."""
    roll = shown["waiting"]
    turn = roll.turn if roll else shown["latest"]
    dice = [die for card in (turn.cards if turn else ()) for die in card.dice]
    return [dice[0].sides, dice[0].face] if dice else []


def _order(shown: Shown, foes: Iterable[str]) -> list[JSON]:
    """Who acts in which order, as ``turn_order`` in ``_stage.html`` has it."""
    health = {figure["id"]: figure["hp"] for figure in shown["data"]["figures"]}
    board = shown["board"]
    marks = {marker.id: marker.mark for marker in board.markers} if board else {}
    now = shown["turn_of"] or shown["actor"]
    foes, out = set(foes), []
    for row in shown["panel"].rows:
        hp = health.get(row.id) or row.hp
        stands = f"{hp[0]} / {hp[1]} HP" if hp and row.detail != "dead" else ""
        face = shown["portraits"].get(row.id)
        out.append(
            {
                "id": row.id,
                "name": row.name,
                "role": ", ".join(filter(None, (stands, row.detail))),
                "face": face.url if face else "",
                "mark": marks.get(row.id, ""),
                "foe": row.id in foes,
                "acted": row.acted,
                "down": bool(hp and hp[0] == 0),
                "hp": hp,
                "now": row.id == now,
            }
        )
    return out


def fight(request: Request, shown: Shown, foes: Iterable[str]) -> JSON | None:
    """A land fight, or the end of one that the program still shows. ``None`` without either."""
    if "data" not in shown:
        return None
    data, panel = shown["data"], shown["panel"]
    if not data["map"] or not panel:
        return {"data": data, "thrown": _thrown(shown)}

    def act(words: str, **fields: str) -> JSON:
        return _post(request, "press", shown, words, after=str(shown["summary"].turn), **fields)

    free = not (shown["waiting"] or shown["ended"] or shown["telling_due"])
    ending, moves = shown["ending"], panel.moves
    return {
        "data": data,
        "thrown": _thrown(shown),
        "order": _order(shown, foes),
        "turns": bool(shown["turn_of"]),
        "bar": _bar(shown, request, act) if free else [],
        "end": {**_presses(ending, shown, act)[0], "line": _moves_left(panel)}
        if free and ending
        else None,
        "moves": moves and {"now": moves.current, "most": moves.maximum},
        "walk": act("Walk there", button="walk_to"),
    }


def waiting(request: Request, shown: Shown) -> JSON | None:
    """A roll that waits for the player (D-038). The choice that does what going on does takes its
    place, last."""
    roll = shown["waiting"]
    if not roll:
        return None
    live = [choice for choice in roll.choices if choice.enabled]
    plain = (c for c in live if c.default and not c.options and not c.ask)
    go_on = next(plain, None)
    if roll.defence and any(choice.options for choice in roll.choices):
        asks = "Make your pick before the fight goes on."
    elif roll.defence:
        asks = "A blow lands. How do you meet it?"
    else:
        asks = "Your roll is waiting. What do you do?"
    choices = [
        {
            **_post(request, "choose", shown, choice.label, choice=choice.id),
            "hint": choice.hint,
            "ask": choice.ask,
            "options": [list(option) for option in choice.options],
        }
        for choice in live
        if choice is not go_on
    ]
    last = _post(
        request,
        "choose",
        shown,
        go_on.label if go_on else "Continue",
        **({"choice": go_on.id} if go_on else {}),
    )
    hint = go_on.hint if go_on and go_on.hint else "Go on without any of these."
    return {
        "asks": asks,
        "choices": [*choices, {**last, "hint": hint, "ask": "", "options": []}],
        "shut": [[choice.label, choice.reason] for choice in roll.choices if not choice.enabled],
    }


def tell(request: Request, shown: Shown) -> JSON | None:
    """The GM's telling of the presses before it, when one is due (D-253). The program sends it
    by itself, once, unless ``error`` says that it failed."""
    if not shown["telling_due"]:
        return None
    after = str(shown["summary"].turn)
    return {
        **_post(request, "tell", shown, "Let the GM tell it", after=after),
        "error": shown["tell_error"],
    }

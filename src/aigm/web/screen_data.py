"""What a screen needs to draw a campaign, as plain JSON data (D-408).

Every name here is part of version 1 of the interface: apps already out read it. Adding a
name is fine; renaming or removing one, or changing what it means, needs a new version.
Hidden notes never go in, and no value is HTML. ``TurnView.outcome`` stays out: it is what
the narrator is told, with its instructions, not a line for the player.
"""

from collections.abc import Callable, Collection, Iterable
from dataclasses import asdict

from aigm.session import (
    BOND_LEVELS,
    INTENT_ERROR_MESSAGE,
    RULES_ERROR_MESSAGE,
    AbilityRow,
    Bar,
    BoardData,
    Button,
    CampaignSession,
    Choice,
    EntityView,
    GearView,
    ItemCard,
    Panel,
    PersonView,
    RollCard,
    RollView,
    SessionSummary,
    SheetView,
    TurnView,
    WaitingView,
)

from .markup import narration_data

JSON = dict[str, object]
RECENT_TURNS = 3
"""Turns in a campaign's state; the rest come page by page."""
Address = Callable[[str], str | None]
"""The address of a picture by its owner's ID, or ``None`` when it has none."""


def campaign_state(
    session: CampaignSession,
    actor: str,
    face: Address,
    board_art: Address,
    controls: Collection[str] | None = None,
) -> JSON:
    """What the play screen shows. ``actor`` is whose buttons to give when the game doesn't
    say whose turn it is. ``controls`` are the heroes the reader plays; ``None`` for all."""
    if (pc := session.creating()) is not None:
        return {"making": pc}  # the heroes come first (#223)
    summary, scene = session.summary(), session.scene_snapshot()
    history = session.history(limit=RECENT_TURNS)
    waiting, turn_of = session.waiting(), session.turn_of()
    lost = session.dropped()
    heroes = [card.id for card in summary.sheets]
    yours = [pc for pc in heroes if controls is None or pc in controls]
    living = [card.id for card in summary.sheets if card.id in yours and not card.dead]
    acting = turn_of or (actor if actor in living else (living or yours or heroes)[0])
    # Nothing to rest from before turn 1; a start in a fight keeps its buttons (#452).
    paused = waiting is not None or session.ended
    panel = (
        session.panel(acting) if (history or turn_of) and acting in yours and not paused else None
    )
    met = {person.id: person for person in session.people()}
    board = session.board_data()
    return {
        "making": None,
        "game": {"id": summary.ruleset_id, "name": summary.ruleset_name},
        "turn": summary.turn,
        "opening": summary.scene,
        "ended": session.ended,
        "successors": [_named(*row) for row in session.successors()],
        "in_fight": session.in_fight(),
        "turn_of": turn_of,
        "acting": acting,
        "yours": yours,
        "time": {
            "text": scene.clock,
            "part": scene.clock_part and {"now": scene.clock_part[0], "of": scene.clock_part[1]},
            "hour": scene.hour,
        },
        "weather": _weather(session),
        "place": scene.location and {**_place(scene.location), "danger": scene.threat},
        "inside": [_place(place) for place in scene.place_chain[1:]],
        "present": [_being(e, met.get(e.id), face) for e in scene.present if e.id not in heroes],
        "heroes": _heroes(summary, face),
        "turns": [turn_data(turn) for turn in history],
        "waiting": waiting and _waiting(waiting),
        "dropped": lost and vars(lost),
        "panel": panel and _panel(panel),
        "board": board and _board(board, face, board_art),
        "loot": _loot(summary) if not (paused or turn_of) else None,
        "jobs": [
            {
                "id": job.id,
                "giver": job.giver,
                "goal": job.goal,
                "asked": job.asked,
                "reward": job.reward,
                "status": job.status,
                "reason": job.reason,
                "place": job.place,
                "pinned": job.pinned,
                "next_step": job.next_step,
                "steps": [{"text": s, "done_when": w, "done": d} for s, w, d in job.steps],
            }
            for job in summary.jobs
        ],
        "rumors": [{"text": text, "place": place} for text, place in summary.rumors],
        "bonds": [
            {"hero": pc, "other": other, "other_name": name, "level": level, "line": line}
            for pc, other, name, level, line in summary.bonds
        ],
        "bond_levels": list(BOND_LEVELS),
        "details": [
            {"id": eid, "name": name, "facts": list(facts)} for eid, name, facts in summary.details
        ],
        "asks_for_detail": summary.open_question,
        "has_map": session.map_view() is not None,
    }


def _weather(session: CampaignSession) -> JSON:
    """The weather where the party is, and in every region that has its own and a place on
    the setting's map, in percent of the map from its top left corner (D-413). Its squalls
    are placed in kilometres from there (D-416)."""
    here, everywhere = session.weather()
    places = session.setting.places if session.setting else ()
    return {
        "here": here and asdict(here),
        "regions": [
            {
                "id": place.id,
                "at": [at["x"], at["y"]],
                **asdict(everywhere[place.id][0]),
                "squalls": [asdict(squall) for squall in everywhere[place.id][1]],
            }
            for place in places
            if place.id in everywhere and (at := place.attrs.get("position"))
        ],
    }


def turn_notice(session: CampaignSession, result: object) -> str | None:
    """Why a turn just played went without the rules, as a line for the player."""
    if not isinstance(result, TurnView) or not result.intent_error:
        return None
    if result.intent_error == RULES_ERROR_MESSAGE:
        return RULES_ERROR_MESSAGE
    return session.refusal(result.turn) or INTENT_ERROR_MESSAGE


def turn_data(turn: TurnView) -> JSON:
    return {
        "turn": turn.turn,
        "actor": turn.actor_name,
        "words": turn.player_input,
        "pressed": turn.pressed,
        "narration": narration_data(turn.narration),
        "test": turn.combat_test
        and {
            "text": turn.combat_test,
            "odds": turn.roll_odds,
            "success": turn.roll_success,
            "notes": _pairs(turn.slip),
        },
        "attacks": [
            {"attacker": a.attacker, "target": a.target, "hit": a.hit, "damage": a.damage}
            for a in turn.attacks
        ],
        "rolls": [roll_data(roll) for roll in turn.rolls],
        "cards": [_card(card) for card in turn.cards],
        "items": [{"who": c.who, "item": c.item, "count": c.count} for c in turn.item_changes],
        "entered": turn.entered and _place(turn.entered),
    }


def roll_data(roll: RollView) -> JSON:
    return {"label": roll.label, "sides": roll.sides, "results": list(roll.results)}


def _named(eid: str, name: str) -> JSON:
    return {"id": eid, "name": name}


def _pairs(rows: Iterable[tuple[str, str]]) -> list[JSON]:
    return [{"label": label, "value": value} for label, value in rows]


def _options(rows: Iterable[tuple[str, str]]) -> list[JSON]:
    return [{"value": value, "label": label} for value, label in rows]


def _pool(pool: tuple[int, int] | None) -> JSON | None:
    return pool and {"now": pool[0], "most": pool[1]}


def _bar(bar: Bar) -> JSON:
    return {"label": bar.label, "now": bar.current, "most": bar.maximum}


def _place(place: EntityView) -> JSON:
    return {"id": place.id, "name": place.title, "description": place.description}


def _being(being: EntityView, known: PersonView | None, face: Address) -> JSON:
    return {
        "id": being.id,
        "name": being.title,
        "role": being.role,
        "description": known.description if known else "",
        "standing": known.step if known else None,
        "health": _pool(being.health),
        "foe": being.foe,
        "companion": being.companion,
        "dead": being.dead,
        "portrait": face(being.id),
    }


def _button(button: Button) -> JSON:
    rolls = button.option_rolls or ("",) * len(button.options)
    whys = button.option_whys or ("",) * len(button.options)
    return {
        "id": button.id,
        "label": button.label,
        "enabled": button.enabled,
        "reason": button.reason,
        "group": button.group,
        "roll": button.roll,
        "why": button.why,
        "options": [
            {**option, "roll": roll, "why": why}
            for option, roll, why in zip(_options(button.options), rolls, whys, strict=True)
        ],
    }


def _panel(panel: Panel) -> JSON:
    return {
        "heading": panel.heading,
        "order": [
            {
                "id": row.id,
                "name": row.name,
                "detail": row.detail,
                "health": _pool(row.hp),
                "acted": row.acted,
            }
            for row in panel.rows
        ],
        "buttons": [_button(button) for button in panel.buttons],
        "log": list(panel.log),
    }


def _waiting(waiting: WaitingView) -> JSON:
    def choice(row: Choice) -> JSON:
        return {
            "id": row.id,
            "heroes": list(row.heroes),
            "label": row.label,
            "hint": row.hint,
            "options": _options(row.options),
            "ask": row.ask,
            "enabled": row.enabled,
            "reason": row.reason,
            "same_as_going_on": row.default,
        }

    return {
        "turn": turn_data(waiting.turn),
        "defence": waiting.defence,
        "choices": [choice(row) for row in waiting.choices],
        "throw": waiting.throw and vars(waiting.throw),
    }


def _card(card: RollCard) -> JSON:
    return {
        "title": card.title,
        "outcome": card.outcome,
        "good": card.good,
        "subtitle": card.subtitle,
        "tags": list(card.tags),
        "parts": [
            {"label": p.label, "total": p.total, "lines": _pairs(p.lines)} for p in card.parts
        ],
        "versus": card.versus and asdict(card.versus),
        "health": [asdict(health) for health in card.health],
        "notes": list(card.notes),
        "dice": [asdict(die) for die in card.dice],
    }


def _heroes(summary: SessionSummary, face: Address) -> list[JSON]:
    raw = {pc: sheet for pc, _, sheet in summary.party} or {summary.player_id: summary.sheet}
    abilities = {owner.id: owner for owner in summary.abilities}
    heroes = []
    for card in summary.sheets:
        sheet, owner = raw.get(card.id, {}), abilities.get(card.id)
        groups = [*owner.groups, ("", owner.shut), ("", owner.notes)] if owner else []
        heroes.append(
            {
                "id": card.id,
                "name": card.name,
                "health": _pool(card.health),
                "bars": [_bar(bar) for bar in card.bars],
                "dead": card.dead,
                "portrait": face(card.id),
                "sheet": _sheet(card.view),
                "items": _items(sheet, summary),
                "coins": [{"name": k, "count": n} for k, n in _counts(sheet.get("coins"))],
                "gear": _gear(summary.gear.get(card.id)),
                "abilities": [_ability(row) for _, rows in groups for row in rows],
            }
        )
    return heroes


def _counts(held: object) -> list[tuple[str, int]]:
    items = held.items() if isinstance(held, dict) else ()
    return [(str(k), n) for k, n in items if type(n) is int and n > 0]


def _items(sheet: JSON, summary: SessionSummary) -> list[JSON]:
    finds = summary.special_items
    return [
        {
            "name": name,
            "count": count,
            "hint": summary.item_hints.get(name),
            "special": _find(finds[name]) if name in finds else None,
        }
        for name, count in _counts(sheet.get("items"))
    ]


def _find(card: ItemCard) -> JSON:
    return {
        "title": card.title,
        "kind": card.kind,
        "history": card.history,
        "effect": card.effect,
        "compare": card.compare and {"this": card.compare[0], "yours": card.compare[1]},
        "take": card.take or None,
    }


def _sheet(view: SheetView) -> JSON:
    return {
        "line": view.line,
        "conditions": list(view.conditions),
        "boxes": [asdict(box) for box in view.boxes],
        "sections": [
            {
                "title": section.title,
                "legend": section.legend,
                "groups": [
                    {"title": title, "rows": [asdict(row) for row in rows]}
                    for title, rows in section.groups
                ],
            }
            for section in view.sections
        ],
    }


def _gear(gear: GearView | None) -> JSON | None:
    return gear and {
        "load": gear.load and _bar(gear.load),
        "slots": [
            {
                "title": title,
                "rows": [
                    {
                        "name": row.name,
                        "count": row.count,
                        "state": row.state,
                        "move": row.move and _button(row.move),
                    }
                    for row in rows
                ],
            }
            for title, rows in gear.slots
        ],
    }


def _ability(row: AbilityRow) -> JSON:
    return {
        "name": row.name,
        "text": row.text,
        "cost": row.cost,
        "note": row.note,
        "group": row.group,
        "use": row.use and _button(row.use),
    }


def _loot(summary: SessionSummary) -> JSON | None:
    loot = summary.loot
    return loot and {
        "lines": [{"where": where, "things": list(things)} for where, things in loot.lines],
        "things": [{"name": name, "take": words} for name, words in loot.picks],
        "take_all": loot.take_all or None,
        "specials": [_find(card) for card in loot.specials],
    }


def _board(board: BoardData, face: Address, art: Address) -> JSON:
    return {
        "title": board.title,
        "grid": board.grid,
        "width": board.width,
        "height": board.height,
        "cell_meters": board.cell_meters,
        "cells": [{"at": list(c.at), "kind": c.kind, "name": c.name} for c in board.cells],
        "pieces": [
            {
                "id": p.id,
                "name": p.name,
                "mark": p.mark,
                "party": p.party,
                "helper": p.helper,
                "at": list(p.at),
                "facing": p.facing,
                "current": p.current,
                "states": list(p.states),
                "portrait": face(p.id),
            }
            for p in board.pieces
        ],
        "reach": [list(cell) for cell in board.reach],
        "note": board.note,
        "picture": board.picture and art(board.picture),
        "areas": [
            {"name": a.name, "kind": a.kind, "shape": [list(p) for p in a.shape]}
            for a in board.areas
        ],
        "labels": [{"name": name, "at": list(at)} for name, at in board.labels],
        "view": board.view and list(board.view),
        "scale": board.scale and list(board.scale),
        "legend": [list(row) for row in board.legend],
    }

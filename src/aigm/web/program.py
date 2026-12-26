"""What the desktop program is told in place of a page (D-394).

The program asks for the same addresses as a browser and posts the same forms, but accepts only
JSON. It is then told what the page would have shown, and it decides nothing itself. A page
without an entry in :data:`PAGES` has no screen in the program yet; it comes as HTML, and the
program offers to open it in the browser. What can be pressed comes as an *act*: its words, the
address and the fields to post there."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import astuple
from typing import Any
from urllib.parse import quote

from fastapi import Request

from aigm.ruleset import AttackRecord, RollCard
from aigm.session.campaign import EntityView, SessionSummary, TurnView

from . import program_fight
from .markup import narration_runs

JSON = dict[str, Any]
Shown = Mapping[str, Any]
ACCEPTS = "application/json"
PLAIN, STRONG, MUTED, HARM = "", "strong", "muted", "harm"
"""How a piece of a line is written. A line is a list of ``(words, how)``."""
FIRST_FINDS = 5
"""Things to take that have a button each, when they all lie in one place (D-190, D-291)."""


def _login(request: Request, shown: Shown) -> JSON:
    return {}


def _campaigns(request: Request, shown: Shown) -> JSON:
    return {
        "campaigns": [
            {"name": name, "title": name.replace("-", " "), "note": note}
            for name, note in shown["campaigns"]
        ]
    }


# -- the play page -------------------------------------------------------------------------------


def _sentence(words: str) -> str:
    end = "" if words[-1:] in (".", "!", "?") else "."
    return words[:1].upper() + words[1:] + end


def _attack(turn: TurnView) -> Iterable[list[tuple[str, str]]]:
    for blow in turn.attacks:
        yield [
            (f"{blow.attacker} → {blow.target}  ", STRONG),
            ("Hit" if blow.hit else "Miss", STRONG if blow.hit else MUTED),
            (" · ", PLAIN),
            (f"{blow.damage} damage", HARM if blow.damage else MUTED),
        ]


def _blows(blows: Iterable[AttackRecord]) -> list[str]:
    """What these blows did, in few lines: one for each who was hit and one for all that missed,
    so that a round of many foes stays short."""
    hits: dict[str, list[AttackRecord]] = {}
    missed = []
    for blow in blows:
        if blow.hit:
            hits.setdefault(blow.target, []).append(blow)
        else:
            missed.append(blow)
    out = []
    for target, on in hits.items():
        who = f"{on[0].attacker} → {target}" if len(on) == 1 else target
        many = f" from {len(on)} attacks" if len(on) > 1 else ""
        out.append(f"{who}: {sum(blow.damage for blow in on)} damage{many}")
    if len(missed) == 1:
        out.append(f"{missed[0].attacker} → {missed[0].target}: miss")
    elif missed:
        out.append(f"{len(missed)} attacks miss")
    return out


def _loss(card: RollCard) -> list[tuple[str, str]]:
    return [(f"{card.title}  ", STRONG), (card.outcome, MUTED if card.good is False else STRONG)]


def _result(turn: TurnView, hero: str) -> JSON:
    """How the turn went: a sentence, then the lines beside the first roll's total. The rules for
    what is left out are those of ``story_turn`` on the pirate game's play screens (D-354)."""
    found = turn.combat_test == "" and bool(turn.slip)
    told = bool(turn.result) and not found
    losses = [card for card in turn.cards if card.slip]
    # Those rolled before the turn's own roll stand first, such as skills that start a fight.
    own_roll = next((n for n, card in enumerate(turn.cards) if not card.slip), 0)
    early = [card for card in turn.cards[:own_roll] if card.slip]
    attacks = list(_attack(turn))
    by_hero = bool(attacks) and turn.attacks[0].attacker == (turn.actor_name or hero)
    lines = [_loss(card) for card in early]
    sentence = _sentence(turn.result) if told else ""
    brief = [sentence] if sentence else []
    if sentence and turn.pressed and by_hero and not turn.combat_test and not losses:
        attacks[0] = [(sentence, PLAIN)]  # it names that attack, and stands by its die
        sentence = ""
    if found:
        lines += [[(f"{label}  ", STRONG), (text, PLAIN)] for label, text in turn.slip]
    elif turn.combat_test:
        said = [_sentence(turn.combat_test).rstrip(".")]
        said += [turn.roll_odds.capitalize()] if turn.roll_odds else []
        said += [text for _, text in turn.slip]
        how = ("Success", STRONG) if turn.roll_success else ("Failure", MUTED)
        # A line may break after a dot, but not inside what stands between two.
        said = [words.replace(" ", "\N{NO-BREAK SPACE}") for words in said]
        lines.append([how, *((f"\N{NO-BREAK SPACE}· {words}", MUTED) for words in said)])
    lines += attacks + [_loss(card) for card in losses[len(early) :]]
    if not brief and lines and not attacks:
        brief = ["".join(words for words, _ in lines[0])]
    # The first blow is the one that the sentence tells.
    brief += _blows(turn.attacks[1:] if told and turn.pressed and by_hero else turn.attacks)
    die = next((card.versus.roll for card in turn.cards if card.versus), "") if turn.rolls else ""
    return {"sentence": sentence, "brief": brief, "die": die, "lines": lines}


def _turn(turn: TurnView, hero: str) -> JSON:
    """One turn of the story, as ``story_turn`` shows it on the pirate game's play screens."""
    result = _result(turn, hero)
    acted = turn.actor_name or hero
    heading = f"{acted} · Turn {turn.turn}" if turn.player_input else f"Turn {turn.turn}"
    if turn.pressed and turn.player_input:
        heading += f" · {turn.player_input}"
    told = bool(turn.result) and not (turn.combat_test == "" and turn.slip)
    # Typed words need no label but another hero's name, and a press none that says who did what.
    plain = turn.steps or (turn.player_input and (told if turn.pressed else acted == hero))
    entered = turn.entered if turn.entered and turn.entered.description else None
    return {
        "turn": turn.turn,
        "heading": "" if plain else heading,
        "steps": [_turn(step, hero) for step in turn.steps],
        "said": [] if turn.pressed else list(turn.said),
        **result,
        "items": [
            f"{'+' if one.count > 0 else '−'} {abs(one.count)} {one.item} · {one.who}"
            for one in turn.item_changes
        ],
        "arrival": entered
        and {
            "title": " · ".join(filter(None, (entered.title, turn.walk))),
            "look": entered.description,
        },
        "told": narration_runs(turn.narration),
        "sailed": list(turn.sailed),
    }


def _person(entity: EntityView, shown: Shown) -> JSON:
    face = shown["portraits"].get(entity.id)
    return {
        "id": entity.id,
        "name": entity.title,
        "face": face.url if face else "",
        "foe": entity.foe,
        "role": "Foe" if entity.foe else entity.role or "",
    }


def _hero(entity: EntityView, shown: Shown) -> JSON:
    summary: SessionSummary = shown["summary"]
    ails = [
        line for card in summary.sheets if card.id == entity.id for line in card.view.conditions
    ]
    pools = [astuple(bar) for bar in entity.bars]
    if entity.health:
        now, most = entity.health
        words = "Dead" if entity.dead else "Down" if now == 0 else f"{now}/{most} HP"
        pools.insert(0, ("HP", now, most))
    return {
        **_person(entity, shown),
        "acts": any(entity.id == pc for pc, _, _ in summary.party),
        "down": entity.dead or bool(entity.health and entity.health[0] == 0),
        # Only what each condition is called; what it does is on the sheet.
        "ails": [line.split(": ")[0] for line in ails],
        "pools": [
            {
                "label": label,
                "now": now,
                "most": most,
                "words": words if label == "HP" else f"{now}/{most} {label}",
            }
            for label, now, most in pools
        ],
    }


def _finds(shown: Shown, act: Callable[[str, str], JSON]) -> JSON | None:
    """What lies here to take, with a button for each thing or for them all."""
    loot = shown["summary"].loot
    if not loot or shown["waiting"] or shown["ended"] or shown["turn_of"]:
        return None
    one_place = len(loot.lines) == 1
    singly = loot.picks[:FIRST_FINDS] if one_place and len(loot.picks) > 1 else ()
    return {
        "lines": [f"{where}: {', '.join(things)}" for where, things in loot.lines],
        "acts": [act("Take all", loot.take_all)] * bool(loot.lines)
        + [act(f"Take {thing}", words) for thing, words in singly],
        "specials": [
            {
                "title": find.title,
                "lines": [line for line in (find.kind, find.history, find.effect) if line],
                "act": act("Take", find.take),
            }
            for find in loot.specials
        ],
    }


def _undo(shown: Shown, address: str) -> JSON | None:
    """Taking back the last turn, or the last stretch sailed, with what that means."""
    summary, latest = shown["summary"], shown["latest"]
    sailed = latest.sailed if latest else summary.sailed
    if not (latest or sailed) or shown["waiting"] or shown["ended"]:
        return None
    turn = latest.turn if latest else 0
    if sailed:
        title, yes = "Undo the last stretch sailed", "Yes, take back the last stretch"
        means = "The ship goes back to where it was before the last stretch sailed."
        means += f" Turn {turn} stays." if latest else ""
    elif latest.telling:
        title, yes = "Undo last turn", f"Yes, undo turns {turn - 1} and {turn}"
        means = (
            f"This takes back turn {turn}, the GM's telling, and turn {turn - 1} before it, with "
            "everything they changed. Played again, they roll the same dice."
        )
    else:
        title, yes = "Undo last turn", f"Yes, undo turn {turn}"
        means = (
            f"This takes back turn {turn} and everything it changed. Played again, it rolls the "
            "same dice."
        )
    fields = {"turn": str(turn), "legs": str(len(sailed))}
    return {
        "title": title,
        "means": means,
        "act": {"words": yes, "path": address, "fields": fields},
    }


def _world(request: Request, shown: Shown) -> JSON | None:
    """The map behind it all, until finished places stand there (#1097), and the party's spot on
    it in percent."""
    world, ship = shown["world"], shown["ship"]
    if world is None or world.plan or world.found:
        return None
    aboard = ship and not ship.remedy and not world.place
    mark = world.marker
    path = request.url_for("map_picture", name=shown["name"]).path
    return {
        "picture": path + (f"?place={quote(world.place)}" if world.place else ""),
        "spot": list(ship.at) if aboard else [mark.x, mark.y] if mark else None,
    }


def _tools(request: Request, shown: Shown) -> list[JSON]:
    """The bar at the foot of the world. Each still opens a page in the browser."""
    summary, name, panel = shown["summary"], shown["name"], shown["panel"]
    play = request.url_for("play", name=name).path
    tools = [("sheet", "Sheet", f"{play}#sheet")]
    if shown["has_inventory"]:
        tools.append(("inventory", "Inventory", request.url_for("inventory", name=name).path))
    if shown["has_map"]:
        tools.append(("map", "Map", request.url_for("campaign_map", name=name).path))
    if summary.abilities:
        tools.append(("abilities", "Abilities", play))
    if summary.jobs or summary.rumors:
        tools.append(("jobs", "Jobs", f"{play}#jobs"))
    if panel and not shown["turn_of"]:
        tools.append(("rest", panel.heading, play))
    return [{"icon": icon, "words": words, "path": path} for icon, words, path in tools]


def _menu(request: Request, name: str) -> list[JSON]:
    """What the menu still opens in the browser."""
    pages = (("People", "campaign_people"), ("Story", "story"), ("Dice, plot and help", "play"))
    return [
        {"words": words, "path": request.url_for(page, name=name).path} for words, page in pages
    ]


def _play(request: Request, shown: Shown) -> JSON:
    """The play page. A sea fight, a decision and the end of the campaign have no screen in the
    program yet, so ``elsewhere`` is where to go on."""
    name, summary, scene = shown["name"], shown["summary"], shown["scene"]
    history: tuple[TurnView, ...] = tuple(shown["history"])
    waiting, panel = shown["waiting"], shown["panel"]
    party = {pc for pc, _, _ in summary.party}
    heroes = [scene.player] if scene.player and scene.player.health is not None else []
    others = []
    for entity in scene.present:
        if not heroes or entity.id != heroes[0].id:
            mine = entity.id in party or entity.companion
            (heroes if mine else others).append(entity)
    chain, place = scene.place_chain, scene.location
    after = str(summary.turn)
    turn_path = request.url_for("turn", name=name).path

    def act(words: str, action: str, **fields: str) -> JSON:
        fields = {**program_fight.here(shown), "after": after, "action": action, **fields}
        return {"words": words, "path": turn_path, "fields": fields}

    fight = program_fight.fight(request, shown, (one.id for one in others if one.foe))
    at_sea = shown["in_fight"] and not (fight and fight["data"]["map"])
    if waiting:
        history += (waiting.turn,)
    overfull, asked, course = shown["overfull"], shown["asked"], shown["course"]
    begins = not history or history[0].turn == 1
    notes = []
    if course and not waiting:
        bound = f" for {course.bound}" if course.bound else ""
        notes.append(f"A course is set{bound}. Sail it on the map.")
    if summary.open_question:
        notes.append("Yours to add, or play on.")
    return {
        "name": name,
        "path": request.url_for("play", name=name).path,
        "elsewhere": bool(at_sea or shown["ended"] or (panel and panel.docked)),
        "error": shown["error"] or shown["intent_error"] or "",
        "title": chain[0].title if chain else name,
        "where": " · ".join(filter(None, (chain[1].title if chain[1:] else "", scene.clock))),
        "threat": scene.threat or "",
        "look": (place.description or "") if place and not shown["arrived_here"] else "",
        "opening": summary.scene if begins and not summary.sailed else "",
        "sailed": list(summary.sailed) if begins else [],
        "turns": [_turn(turn, summary.player_name) for turn in history],
        "notes": notes,
        "asked": list(asked) if asked else None,
        "finds": _finds(shown, act),
        "fight": fight,
        "waiting": program_fight.waiting(request, shown),
        "tell": program_fight.tell(request, shown),
        "party": [_hero(entity, shown) for entity in heroes],
        "here": [_person(entity, shown) for entity in others],
        "world": _world(request, shown),
        "tools": _tools(request, shown),
        "menu": _menu(request, name),
        "say": {**act("Send turn", ""), "typed": shown["action"], "actor": shown["speaker"]},
        "overfull": overfull
        and {
            "plays": overfull.plays,
            "later": list(overfull.later),
            "act": act(
                "Play this turn", overfull.player_input, anyway="1", actor=overfull.actor or ""
            ),
        },
        "undo": _undo(shown, request.url_for("undo", name=name).path),
    }


PAGES: dict[str, Callable[[Request, Shown], JSON]] = {
    "login.html": _login,
    "campaigns.html": _campaigns,
    "play.html": _play,
}


def told(request: Request, template: str, shown: Shown) -> JSON | None:
    """The page as the program needs it, or ``None`` when a browser asks or it has no screen."""
    if request.headers.get("accept") != ACCEPTS or template not in PAGES:
        return None
    return {
        "page": template.removesuffix(".html"),
        "csrf": request.session.get("csrf", ""),
        "error": shown.get("error") or "",
        **PAGES[template](request, shown),
    }

"""Finding turns of the story by the words a player could read in them (#1403)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Iterator
from functools import cache
from typing import Any

JSON = dict[str, Any]
BEFORE, LONGEST = 30, 80
# Signs that a keyboard writes in another way, and that don't come apart into letter and accent.
ALIKE = {"’": "'", "‘": "'", "“": '"', "”": '"', "ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae"}


def find_turns(turns: Iterable[JSON], find: str) -> list[JSON]:
    """The turns that hold every word of ``find``, each with the first place it was found.
    Capitals and accents don't count. ``turns`` are as ``turn_data`` gives them."""
    words = _plain(find).split()
    found = []
    for turn in turns:
        texts = [(text, _plain(text)) for text in _texts(turn)]
        if words and all(any(word in plain for _, plain in texts) for word in words):
            text = next(text for text, plain in texts if any(word in plain for word in words))
            found.append(turn | {"excerpt": _excerpt(text, words)})
    return found


def _texts(turn: JSON) -> Iterator[str]:
    """What the play screen shows of a turn, the most telling first."""
    cards = turn["cards"]
    yield turn["words"]
    for card in cards:
        yield f"{card['title']}: {card['outcome']}"
    if not cards and (test := turn["test"]) and test["success"] is not None:
        yield f"{test['text']}: {'Success' if test['success'] else 'Failure'}"
    costs = [card["title"] for card in cards if card["health"]]  # shown in place of the damage
    for blow in turn["attacks"]:
        if any(title.startswith(f"{blow['attacker']} → {blow['target']}") for title in costs):
            continue
        end = f"Hit, {blow['damage'] or 'no'} damage" if blow["hit"] else "" if cards else "Miss"
        yield f"{blow['attacker']} → {blow['target']}: {end}"
    for item in turn["items"]:
        sign = "+" if item["count"] > 0 else "−"
        yield f"{item['who']}: {sign}{abs(item['count'])} {item['item']}"
    if (place := turn["entered"]) and place["description"]:
        yield place["name"]
        yield place["description"]
    for part in turn["narration"]:
        speaker = " – ".join(filter(None, (part["speaker"], part["manner"])))
        said = "".join(run["text"] for run in part["runs"])
        yield f"{speaker}: {said}" if speaker else said
    for card in cards:
        yield card["subtitle"]
        for part in card["parts"]:
            lines = ", ".join(f"{row['label']} {row['value']}" for row in part["lines"])
            yield f"{part['label']} {part['total']}" + (f" ({lines})" if lines else "")
        if versus := card["versus"]:
            yield f"{versus['roll']} against {versus['target']}, {versus['margin']}"
        for health in card["health"]:
            yield f"{health['name']}: {health['before']} → {health['after']}"
        yield from card["notes"]
    for roll in turn["rolls"]:
        yield f"{roll['label']}: {', '.join(map(str, roll['results']))}"
    yield turn["actor"] or ""


def _plain(text: str) -> str:
    return "".join(_letter(letter) for letter in text)


@cache
def _letter(letter: str) -> str:
    parts = unicodedata.normalize("NFD", ALIKE.get(letter, letter))
    return "".join(part for part in parts if not unicodedata.combining(part)).casefold()


def _excerpt(text: str, words: list[str]) -> JSON:
    """A short piece of ``text`` round its first match, cut between words."""
    text = " ".join(text.split())
    plain, places = "", []  # places: where in the text each plain letter comes from
    for at, letter in enumerate(text):
        folded = _letter(letter)
        plain += folded
        places += [at] * len(folded)
    first, length = min((plain.find(word), -len(word)) for word in words if word in plain)
    start, end = places[first], places[first - length - 1] + 1
    before, after = text[:start], text[end:]
    if len(before) > BEFORE:
        before = "…" + re.sub(r"^\S*\s+", "", before[-BEFORE:])
    room = max(LONGEST - len(before) - (end - start), 0)
    if len(after) > room:
        after = re.sub(r"\s+\S*$", "", after[:room]) + "…"
    return {"before": before, "match": text[start:end], "after": after}

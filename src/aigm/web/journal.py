"""Finding turns of the story by the words a player could read in them (#1403)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Iterator
from typing import Any

JSON = dict[str, Any]
BEFORE, LONGEST = 30, 80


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
    """What the player could read of a turn, the most telling first."""
    yield turn["words"]
    for card in turn["cards"]:
        yield f"{card['title']}: {card['outcome']}"
    if test := turn["test"]:
        told = {True: ": Success", False: ": Failure"}.get(test["success"], "")
        yield test["text"] + told
    for blow in turn["attacks"]:
        yield f"{blow['attacker']} → {blow['target']}: {'Hit' if blow['hit'] else 'Miss'}"
    for item in turn["items"]:
        yield f"{item['who']}: {item['item']}"
    if place := turn["entered"]:
        yield place["name"]
        yield place["description"] or ""
    for part in turn["narration"]:
        said = "".join(run["text"] for run in part["runs"])
        yield f"{part['speaker']}: {said}" if part["speaker"] else said
    for roll in turn["rolls"]:
        yield roll["label"]
    for card in turn["cards"]:
        yield from (card["subtitle"], *card["notes"], *(part["label"] for part in card["parts"]))
    yield turn["actor"] or ""


def _plain(text: str) -> str:
    return "".join(_letter(letter) for letter in text)


def _letter(letter: str) -> str:
    parts = unicodedata.normalize("NFD", letter)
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

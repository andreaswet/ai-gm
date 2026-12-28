"""Plays the same campaign twice: with every roll made at once, and with the players throwing
for their heroes while the server restarts before each throw (D-412)."""

from __future__ import annotations

import json
import random
import shutil
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from aigm.memory import MemoryStore
from aigm.session import CampaignSession, IntentError, WaitingView, fake_providers
from aigm.session import campaign as campaign_module

RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
FOES = ("orc", "wolf")
START = json.dumps(
    {"kind": "freeform", "foes": [{"id": foe, "danger": "dangerous"} for foe in FOES]}
)


def new_campaign(
    folder: Path, ruleset: str, pack: str, seed: int, setting: str | None = None
) -> CampaignSession:
    shutil.copytree(RULES / pack, folder / "rules" / pack)
    if setting is not None:
        shutil.copytree(RULES.parent / "settings" / setting, folder / "settings" / setting)
    path = folder / "c.sqlite3"
    CampaignSession.create(
        path,
        ruleset,
        "Wren",
        seed,
        providers_factory=fake_providers,
        rules_pack=pack,
        setting_id=setting,
        data_dir=folder,
        more_names=("Bram",),
    )
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        for foe in FOES:
            state["entities"][foe] = {"kind": "character", "name": foe.title()}
            state["scene"]["present"].append(foe)
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=folder)


def _pick(session: CampaignSession, rng: random.Random, lines: list[str]) -> tuple[str, ...]:
    if (waiting := session.waiting()) is not None:
        choices = [c for c in waiting.choices if c.enabled]
        found = rng.choice([None, *choices])
        if found is None:
            return ("choose", "", "")
        return ("choose", found.id, rng.choice(found.options)[0] if found.options else "")
    panel = session.panel() if session.in_fight() else None
    buttons = [b for b in panel.buttons if b.enabled] if panel else []
    if not buttons:
        return ("say", rng.choice(lines))
    button = rng.choice(buttons)
    return ("press", button.id, rng.choice(button.options)[0] if button.options else "")


def _do(session: CampaignSession, step: tuple[str, ...], throwing: bool) -> object:
    try:
        if step[0] == "say":
            return session.start_turn(step[1], throwing=throwing)
        if step[0] == "press":
            return session.press_turn(step[1], step[2] or None, throwing=throwing)
        return session.choose(step[1] or None, step[2] or None, "Because I must.")
    except IntentError as exc:
        return str(exc)


def play_both(
    make: Callable[[Path, int], CampaignSession],
    folder: Path,
    seed: int,
    lines: list[str],
    steps: int = 25,
) -> list[str]:
    """Play until the campaign ends or ``steps`` are made, and check that both tell the same
    story from the same rolls. Gives the labels of the throws."""
    at_once, thrown = make(folder / "a", seed), make(folder / "b", seed)
    rng, labels = random.Random(seed), []
    for _ in range(steps):
        if at_once.ended:
            break
        step = _pick(at_once, rng, lines)
        first, second = _do(at_once, step, False), _do(thrown, step, True)
        while isinstance(second, WaitingView) and second.throw is not None:
            campaign_module._waiting.clear()
            thrown = CampaignSession.open(
                thrown.path, providers_factory=fake_providers, data_dir=folder / "b"
            )
            assert thrown.waiting() == second
            labels.append(second.throw.label)
            second, roll = thrown.throw(second.throw.id)
            assert roll.label == labels[-1]
        assert first == second, step
    with MemoryStore(at_once.path) as a, MemoryStore(thrown.path) as b:
        assert list(a.iter_events()) == list(b.iter_events())
    return labels

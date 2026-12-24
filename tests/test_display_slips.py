"""Small display slips from the QA run of 15 December 2026 (issue #565)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

from aigm.core import Event
from aigm.dice import Dice, Roll
from aigm.pipeline.turn import Waiting
from aigm.ruleset import START_FOE, Action, Choice, Resolution
from aigm.session import CampaignSession, fake_providers

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"


def _session(
    tmp_path: Path, seed: int = 3, more: tuple[str, ...] = ("Brine",), **wren: object
) -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = tmp_path / "c.sqlite3"
    CampaignSession.create(
        path,
        "d20",
        "Wren",
        seed,
        providers_factory=fake_providers,
        rules_pack="sample",
        data_dir=data,
        more_names=list(more),
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(wren)
        cutpurse = {"kind": "character", "name": "Cutpurse", START_FOE: "cutpurse"}
        state["entities"]["start_foe_1"] = cutpurse
        state["scene"]["present"].append("start_foe_1")
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def _settle(session: CampaignSession, view: object) -> object:
    while not hasattr(view, "narration"):  # a waiting roll: take it
        view = session.choose(None, None, "")
    return view


def test_a_turn_is_headed_by_the_hero_who_acted(tmp_path: Path) -> None:
    session = _session(tmp_path)
    _settle(session, session.play_turn("I look around"))  # the fight starts
    due = session.turn_of()
    assert due == "pc2"
    view = _settle(session, session.press_turn("hold", None, None))
    assert view.actor_name == "Brine"
    assert session.history()[-1].actor_name == "Brine"


def test_the_foes_rolls_before_the_action_are_not_its_test(tmp_path: Path) -> None:
    session = _session(tmp_path)
    attack = {"name": "Cutpurse", "hit": False, "damage": 0}
    details = {"attacks": [attack], "defender": "player", "slip": [["Roll", "9"]]}
    rolls = [Roll("initiative card", 10, [3]), Roll("Sneaking", 20, [9])]
    event = Event(
        1, 1, "sneak", Action("test", "player"), Resolution(True, "", [], {}), rolls=rolls
    )
    first = Resolution(True, "", [], {**details, "pre_rolls": 1})
    assert session._view(_with(event, first)).combat_test == "Sneaking"
    refused = Resolution(False, "", [], {**details, "pre_rolls": 1, "refused": True})
    view = session._view(_with(event, refused))
    assert view.combat_test is None and view.roll_success is None


def test_what_was_taken_without_a_die_is_shown_too(tmp_path: Path) -> None:
    session = _session(tmp_path)
    details = {"test_label": "", "slip": [["Taken", "2 slots"]]}
    event = Event(1, 1, "Take cargo", Action("prize", "player"), Resolution(True, "", [], {}))
    view = session._view(_with(event, Resolution(True, "", [], details)))
    assert (view.combat_test, view.slip, view.roll_success) == ("", (("Taken", "2 slots"),), None)
    view = session._view(_with(event, Resolution(False, "", [], {**details, "refused": True})))
    assert view.combat_test is None and not view.slip


def _with(event: Event, resolution: Resolution) -> Event:
    return Event(
        event.turn, event.seed, event.player_input, event.action, resolution, rolls=event.rolls
    )


def test_the_sheet_shows_damage_bonuses_and_a_start_foe_its_hp(tmp_path: Path) -> None:
    session = _session(tmp_path, MIG=18, FIN=18)
    boxes = {b.short: b.note for b in session.summary().sheets[0].view.boxes}
    assert boxes["MIG"] == boxes["FIN"] == "+D6"  # under the attribute that gives it (D-157)
    foe = next(e for e in session.scene_snapshot().present if e.id == "start_foe_1")
    assert foe.health == (session.ruleset.pack.foes["cutpurse"].hp,) * 2


def test_a_defence_before_the_action_shows_no_test_card(tmp_path: Path) -> None:
    """The foe who goes first hits; the hero's own test hasn't been rolled yet."""
    session = _session(tmp_path)
    dice = Dice(1)
    dice.roll(1, 10, label="initiative card")
    waiting = Waiting(
        "sneak",
        session._state,
        1,
        Action("test", "player", {"skill": "Sneaking"}),
        Resolution(True, ""),
        (Choice("take", "Take it", ""),),
        dice,
        [],
        [],
        defence=True,
        phase="before",
    )
    view = session._waiting_view(waiting)
    assert view.turn.rolls and view.turn.combat_test is None

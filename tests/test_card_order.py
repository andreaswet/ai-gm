"""The round runs in card order around the player's action (D-041): foes with a lower card
attack first, a parry or dodge then spends the action, the rest attack after."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.memory import MemoryStore
from aigm.pipeline import TurnPrompts, replay
from aigm.ruleset import Action
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20 import with_rules_pack
from aigm.session import CampaignSession, TurnView, WaitingView, fake_providers

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
ORC = {"kind": "character", "name": "Orc", "hp": 30, "max_hp": 30, "attack": 19, "damage": 4}


def _session(
    tmp_path: Path,
    orc_first: bool,
    seed: int = 5,
    hp: int | None = None,
    early_foe: bool = False,
    late_foe: bool = False,
) -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "fight.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", seed, providers_factory=fake_providers, rules_pack="sample",
        data_dir=data,
    )  # fmt: skip
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["orc"] = ORC
        if hp is not None:
            state["entities"]["player"]["hp"] = hp
        state["scene"]["present"].append("orc")
        fight = fights.join(None, ["player", "orc"], ["player"], Dice(1))
        cards = {"player": 2, "orc": 1} if orc_first else {"player": 1, "orc": 2}
        if early_foe:  # a second orc with the lowest card, before the player and the first orc
            state["entities"]["orc2"] = {**ORC, "name": "Early"}
            state["scene"]["present"].append("orc2")
            fight["fighters"].append("orc2")
            cards = {"player": 2, "orc": 3, "orc2": 1}
        if late_foe:  # a second orc with the highest card, after the player and the first orc
            state["entities"]["orc3"] = {**ORC, "name": "Late"}
            state["scene"]["present"].append("orc3")
            fight["fighters"].append("orc3")
            cards = {"player": 1, "orc": 2, "orc3": 3}
        state["fight"] = {**fight, "cards": cards}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def _labels(view: TurnView) -> list[str]:
    return [roll.label for roll in view.rolls]


def _play(session: CampaignSession, button: str, option: str | None = None) -> TurnView:
    view = session.press_turn(button, option)
    while isinstance(view, WaitingView):
        view = session.choose(None)
    return view


def test_a_foe_with_a_higher_card_attacks_after_the_players_action(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=False)
    view = session.press_turn("attack", "orc")
    if isinstance(view, WaitingView):  # the defence is asked after the player's own attack
        assert [r.label for r in view.turn.rolls][0] == "Blades attack"
    while isinstance(view, WaitingView):
        view = session.choose(None)
    assert "Orc attack" not in _labels(view)  # the player still has movement: the turn goes on
    labels = [*_labels(view), *_labels(_play(session, "hold"))]  # End my turn
    assert labels.count("Orc attack") == 1
    assert labels.index("Blades attack") < labels.index("Orc attack")


def test_a_foe_with_a_lower_card_attacks_first_and_only_once(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=True)
    view = session.press_turn("attack", "orc")
    while isinstance(view, WaitingView):
        view = session.choose(None)
    labels = _labels(view)
    assert labels.count("Orc attack") == 1
    assert labels.index("Orc attack") < labels.index("Blades attack")
    # The order strip marks who has acted this round (#451).
    assert {r.id: r.acted for r in session.panel("player").rows} == {"orc": True, "player": False}


def test_a_parry_before_the_action_spends_it(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=True)
    waiting = session.press_turn("attack", "orc")
    assert isinstance(waiting, WaitingView) and waiting.defence
    view = session.choose("parry")
    while isinstance(view, WaitingView):
        view = session.choose(None)
    labels = _labels(view)
    assert "Wren parry" in labels and "Blades attack" not in labels
    assert "used their action" in (view.outcome or "") or "parry" in (view.outcome or "")
    with MemoryStore(session.path) as store:
        (event,) = store.iter_events()
        _, _, player, before = store.load_campaign()
    assert event.action is not None and event.action.kind == "attack"
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        again = replay(
            event, before, ruleset=session.ruleset, memory=scratch,
            prompts=TurnPrompts.load(), player_id=player,
        )  # fmt: skip
    assert again.event.rolls == event.rolls and again.event.resolution == event.resolution
    assert session._state.fight["reacted"] == []  # noqa: SLF001  (a new round starts clean)


def test_a_parry_also_spends_rally_and_save_life() -> None:
    ruleset = with_rules_pack(SAMPLE)
    state = {
        "entities": {"p": {"kind": "character", "name": "Wren", "hp": 5, "max_hp": 10}},
        "fight": {"reacted": ["p"]},
    }
    for kind in ("rally", "save_life", "attack"):
        assert "used their action" in (ruleset.cannot_act(Action(kind, "p"), state) or "")
    for kind in ("freeform", "hold"):  # doing nothing is still allowed (D-044)
        assert ruleset.cannot_act(Action(kind, "p"), state) is None


def test_a_fall_before_the_action_starts_death_rolls_next_turn(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=True, hp=1)
    view = session.press_turn("hold")
    while isinstance(view, WaitingView):
        view = session.choose(None)
    labels = _labels(view)
    assert "Orc damage" in labels and "Wren death roll" not in labels
    assert session._state.entities["player"].attrs["hp"] == 0  # noqa: SLF001


def test_the_foes_rolls_before_the_action_are_not_the_players(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=True)
    view = session.press_turn("hold")
    while isinstance(view, WaitingView):
        view = session.choose(None)
    assert "Orc attack" in _labels(view)
    assert view.player_rolled is False


def test_a_hit_before_the_action_is_saved_with_the_character(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=True)
    view = session.press_turn("hold")
    while isinstance(view, WaitingView):
        view = session.choose(None)
    hurt = session.summary().sheet["hp"]
    assert hurt < 13
    reopened = CampaignSession.open(
        session.path, providers_factory=fake_providers, data_dir=tmp_path / "data"
    )
    assert reopened.summary().sheet["hp"] == hurt
    with MemoryStore(session.path) as store:  # the entity table, which the models read
        found = store.retrieve(session._state.scene, "Wren", 4)  # noqa: SLF001
    (record,) = [r for r in found.scene_entities if r.entity.id == "player"]
    assert record.entity.attrs["hp"] == hurt


# --- Wait (D-041) ---


def _cards(session: CampaignSession) -> dict[str, int]:
    return session._state.fight["cards"]  # noqa: SLF001


def test_wait_swaps_cards_so_the_foe_acts_now_and_the_player_later(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=False)  # the player has card 1, the orc card 2
    panel = session.panel("player")
    wait = next(b for b in panel.buttons if b.id == "wait")
    assert wait.enabled and [o[0] for o in wait.options] == ["orc"]
    view = session.press_turn("wait", "orc")
    while isinstance(view, WaitingView):
        view = session.choose(None)
    assert _cards(session) == {"player": 2, "orc": 1}
    assert _labels(view).count("Orc attack") == 1  # the orc went now
    fight = session._state.fight  # noqa: SLF001
    assert fight["round"] == 1 and fight["waited"] == ["player"]  # the round goes on
    # The player's own action now comes later in the same round, and the orc doesn't act twice.
    view = _play(session, "attack", "orc")
    view = _play(session, "hold")  # End my turn
    assert _labels(view).count("Orc attack") == 0
    assert session._state.fight["round"] == 2  # noqa: SLF001
    assert session._state.fight["waited"] == []  # noqa: SLF001


def test_wait_is_greyed_when_nobody_acts_later(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=True)  # the orc already has the lower card
    wait = next(b for b in session.panel("player").buttons if b.id == "wait")
    assert not wait.enabled and "Nobody acts later" in wait.reason
    again = _session(tmp_path / "again", orc_first=False)
    again.press_turn("wait", "orc")
    while again.waiting() is not None:
        again.choose(None)
    wait = next(b for b in again.panel("player").buttons if b.id == "wait")
    assert not wait.enabled and "Nobody acts later" in wait.reason


def test_a_character_may_wait_twice_in_a_round(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=False, late_foe=True)
    session.press_turn("wait", "orc")
    while session.waiting() is not None:
        session.choose(None)
    wait = next(b for b in session.panel("player").buttons if b.id == "wait")
    assert wait.enabled and [eid for eid, _ in wait.options] == ["orc3"]
    view = session.press_turn("wait", "orc3")
    while isinstance(view, WaitingView):
        view = session.choose(None)
    fight = session._state.fight  # noqa: SLF001
    assert fight["round"] == 1 and fight["waited"] == ["player"]
    assert fight["cards"] == {"player": 3, "orc": 1, "orc3": 2}
    _play(session, "attack", "orc")
    view = _play(session, "hold")  # End my turn
    assert _labels(view).count("Orc attack") == 0  # both orcs already acted this round
    assert session._state.fight["round"] == 2  # noqa: SLF001


def test_a_wait_cancelled_by_a_parry_does_not_open_the_round(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=False, early_foe=True)
    waiting = session.press_turn("wait", "orc")
    assert isinstance(waiting, WaitingView) and waiting.defence  # the early foe hits first
    view = session.choose("parry")
    while isinstance(view, WaitingView):
        view = session.choose(None)
    fight = session._state.fight  # noqa: SLF001
    assert fight["waited"] == [] and fight["round"] == 2  # the round ended, as for any turn


def test_a_round_split_by_a_wait_runs_death_rolls_once() -> None:
    ruleset = with_rules_pack(SAMPLE)
    down = {
        **ruleset.new_character({"name": "Ash"}),
        "hp": 0,
        "death": {"ok": 0, "fail": 0, "fresh": False},
    }
    fight = {"round": 1, "cards": {}, "fighters": [], "joining": [], "pcs": ["ash"]}
    state = {"entities": {"ash": down}, "fight": fight, "party": ["ash"]}
    first = ruleset.upkeep(state, Dice(3))
    assert first is not None and first.details["deaths"]
    marked = [d.value for d in first.deltas if d.target == "@fight"]
    assert marked and marked[-1]["upkept"] == 1
    assert ruleset.upkeep({**state, "fight": marked[-1]}, Dice(3)) is None
    assert ruleset.upkeep({**state, "fight": {**marked[-1], "round": 2}}, Dice(3)) is not None


def test_a_defence_pause_shows_one_line_per_choice_and_take_it_in_place_of_continue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import re

    from fastapi.testclient import TestClient

    from aigm.web import create_app

    _session(tmp_path, orc_first=True)
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "aigm.toml"))
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as client:
        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text)[1]
        client.post("/login", data={"password": "pw", "csrf": token})
        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/").text)[1]
        page = client.post(
            "/campaigns/fight/press", data={"button": "attack", "option": "orc", "csrf": token}
        ).text
    waiting = page.split('id="waiting"')[1].split("</section>")[0]
    assert "A blow lands. How do you meet it?" in waiting
    # Parry and Dodge are one tap each, with their line in view (#451).
    for label in ("Parry", "Dodge"):
        button = f'<button class="button secondary" type="submit">{label}</button>'
        assert re.search(re.escape(button) + r'\s*<p class="choice-line">Roll ', waiting)
    # Take it does what Continue does, so it is the one default button: no Continue (QA 15 Dec).
    assert "Continue" not in waiting
    assert '<input type="hidden" name="choice" value="take">' in waiting
    assert '<button class="button" type="submit" data-go-on>Take it</button>' in waiting
    assert re.search(
        r'<p class="choice-line">Let [^<]+\x27s blow land.</p>', waiting.replace("&#39;", "\x27")
    )

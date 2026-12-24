"""The fight panel: what a ruleset shows, and a button press that skips the intent step (D-035)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aigm import registry
from aigm.core import Event
from aigm.dice import Dice
from aigm.memory import MemoryStore
from aigm.pipeline import TurnPrompts, replay
from aigm.ruleset import Action, Foe, IntentError
from aigm.rulesets.d20 import fight as fights
from aigm.session import CampaignSession, fake_providers
from aigm.web import create_app

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
ORC = {"kind": "character", "name": "Orc", "hp": 6, "max_hp": 6, "attack": 1, "damage": 2}


def _fight_state() -> dict:
    fight = fights.join(None, ["player", "orc"], ["player"], Dice(1))
    return {
        "scene": {"location": None, "present": ["player", "orc"], "summary": ""},
        "fight": fight,
        "entities": {
            "player": {"kind": "character", **RS.new_character({"name": "Wren"})},
            "orc": dict(ORC),
        },
    }


def test_the_panel_lists_the_order_the_hp_and_the_buttons() -> None:
    panel = RS.panel("player", _fight_state())
    assert panel is not None and panel.heading == "Round 1"
    assert {row.id for row in panel.rows} == {"player", "orc"}
    assert all(row.hp and "card" in row.detail for row in panel.rows)
    buttons = {b.id: b for b in panel.buttons}
    attack, hold = buttons["attack"], buttons["hold"]
    assert attack.enabled and attack.options == (("orc", "Orc"),)
    assert hold.enabled and buttons["move_in"].options == ()  # the orc is already close
    assert not buttons["move_in"].enabled and "already close" in buttons["move_in"].reason


def test_d20_offers_rests_outside_a_fight_and_simple_d6_has_no_panel() -> None:
    state = _fight_state()
    del state["fight"]
    panel = RS.panel("player", state)
    assert [b.id for b in panel.buttons] == ["rest_stretch", "rest_shift", "end_session"]
    assert registry.load("simple_d6").panel("player", state) is None


def test_a_character_who_cannot_act_has_a_greyed_hold_with_a_reason() -> None:
    state = _fight_state()
    state["entities"]["player"]["hp"] = 0
    hold = RS.panel("player", state).buttons[-1]
    assert not hold.enabled and "can't act" in hold.reason


def test_pressing_a_button_makes_the_action_and_refuses_what_is_not_offered() -> None:
    state = _fight_state()
    assert RS.press("player", "hold", None, state) == Action(
        "hold", "player", foes=(Foe("orc", None),)
    )
    for button, option in (("attack", "ghost"), ("dance", None)):
        with pytest.raises(IntentError):
            RS.press("player", button, option, state)
    with pytest.raises(IntentError, match="no button"):
        registry.load("simple_d6").press("player", "hold", None, state)


def _campaign(tmp_path: Path) -> tuple[Path, Path]:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "fight.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 5, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["orc"] = dict(ORC)
        state["scene"]["present"].append("orc")
        state["fight"] = fights.join(None, ["player", "orc"], ["player"], Dice(1))
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return path, data


def test_a_press_plays_a_turn_with_no_intent_call_and_replays(tmp_path: Path) -> None:
    path, data = _campaign(tmp_path)
    session = CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)
    assert session.panel() is not None
    before = session._state.copy()
    view = session.press_turn("hold")
    assert view.player_input == "End turn"
    with MemoryStore(path) as store:
        (event,) = store.recent_events(1)
    assert event.llm_calls == [] and event.narration == ""  # told with its round (D-253)
    assert event.action is not None and event.action.kind == "hold"
    scratch = MemoryStore(tmp_path / "scratch.sqlite3")
    replayed = replay(
        event,
        before,
        ruleset=session.ruleset,
        memory=scratch,
        prompts=TurnPrompts.load(),
        player_id="player",
    )
    assert replayed.event.resolution == event.resolution
    assert replayed.state.to_json() == session._state.to_json()
    again = CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)
    assert again.history() == session.history()
    with pytest.raises(IntentError):
        session.press_turn("dance")


def test_the_play_page_shows_the_panel_and_a_press_plays_a_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, data = _campaign(tmp_path)
    web = tmp_path / "web"
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(data))
    monkeypatch.setenv("AIGM_CONFIG", str(web / "aigm.toml"))
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as client:
        import re

        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text)[1]
        client.post("/login", data={"password": "pw", "csrf": token})
        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/").text)[1]
        page = client.get("/campaigns/fight")
        assert "Fight · Round 1" in page.text and "End turn" in page.text
        assert '<details class="fight-panel" open>' in page.text
        # Folded on a phone, the panel is one line; the order is a strip above the actions,
        # and HP shows there, not again in the order fold (#451).
        assert '<summary>Fight · Round 1 · your move<span class="fight-summary-hp">' in page.text
        strip = page.text.split('<ol class="fight-strip" aria-label="Order this round">')[1]
        strip = strip.split("</ol>")[0]
        assert strip.count("<li ") == 2 and 'class="strip-hp"' in strip
        assert '<span class="strip-initial" aria-hidden="true">Orc</span>' in strip  # 3 letters
        assert page.text.index("fight-strip") < page.text.index('class="fight-actions"')
        # The turn order carries HP too: on a wide screen it is the one order shown (D-200).
        assert 'class="fight-hp' in page.text.split('class="fight-order"')[1].split("</ol>")[0]
        # One target: no dropdown, the button carries it. Every attack aims at the orc, so the
        # heading names it once instead of each button (D-200).
        assert "<select" not in page.text.split('class="fight-actions"')[1].split("</div>")[0]
        assert '<input type="hidden" name="option" value="orc">' in page.text
        assert (
            ">Attacks on Orc</h3>" in page.text
            or '<span class="fight-target">Orc</span>' in page.text
        )
        assert (
            "Attack" in page.text and "Requires an armed foe" in page.text
        )  # no dropped weapon, not prone, and the orc is already close
        done = client.post(
            "/campaigns/fight/press", data={"button": "hold", "csrf": token}, follow_redirects=False
        )
        assert done.status_code == 303
        after = client.get("/campaigns/fight").text
        # Undo is under the text box and, for a phone, in the settings menu (#451).
        assert after.count("<summary>Undo last turn</summary>") == 2
        assert after.index('<li class="settings-undo">') < after.index('class="play-scroll"')
        bad = client.post("/campaigns/fight/press", data={"button": "dance", "csrf": token})
        assert bad.status_code == 400 and "no button" in bad.text


def test_a_foe_who_is_no_longer_in_the_scene_is_not_in_a_buttons_action() -> None:
    state = _fight_state()
    state["scene"]["present"] = ["player"]  # the orc was left behind
    state["entities"]["imp"] = dict(ORC)
    state["scene"]["present"].append("imp")
    state["fight"]["fighters"].append("imp")
    action = RS.press("player", "hold", None, state)
    assert [foe.id for foe in action.foes] == ["imp"]
    assert RS.panel("player", state).buttons[0].options == (("imp", "Orc"),)


def test_in_a_fight_the_panel_is_for_the_character_whose_turn_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import re

    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "trio.sqlite3"
    CampaignSession.create(
        path,
        "d20",
        "Wren",
        5,
        providers_factory=fake_providers,
        rules_pack="sample",
        data_dir=data,
        more_names=("Bram",),
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["orc"] = dict(ORC)
        state["scene"]["present"].append("orc")
        state["entities"]["player"]["hp"] = 0  # the first character is down
        state["fight"] = fights.join(None, ["player", "orc", "pc2"], ["player", "pc2"], Dice(1))
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(data))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "aigm.toml"))
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as client:
        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text)[1]
        client.post("/login", data={"password": "pw", "csrf": token})
        first = client.get("/campaigns/trio").text
        assert 'name="actor" value="pc2"' in first
        # In a fight the buttons are for the character whose card is next (D-044).
        # Wren is down with no death rolls to make, so Bram's card is the next turn.
        other = client.get("/campaigns/trio?actor=player").text
        assert 'name="actor" value="pc2"' in other and "Your turn: <strong>Bram" in other


def test_status_rows_show_outside_a_fight(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A panel outside a fight (rests, someone down) still lists each character's state."""
    import re

    path, data = _campaign(tmp_path)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        del state["fight"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    with MemoryStore(path) as store:  # a played turn: no rest panel before turn 1 (#452)
        store.save_event(Event(turn=1, seed=1))
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(data))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "aigm.toml"))
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as client:
        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text)[1]
        client.post("/login", data={"password": "pw", "csrf": token})
        page = client.get("/campaigns/fight").text
    assert "Stretch rest" in page and "Who is here" in page
    assert 'class="fight-name">Wren<' in page
    assert 'id="open-rest"' in page and 'id="rest"' in page  # a button outside a fight (D-175)


def test_a_button_with_several_targets_opens_one_button_per_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, data = _campaign(tmp_path)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["imp"] = dict(ORC, name="Imp")
        state["scene"]["present"].append("imp")
        state["fight"] = fights.join(None, ["player", "orc", "imp"], ["player"], Dice(1))
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(data))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "web" / "aigm.toml"))
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as client:
        import re

        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text)[1]
        client.post("/login", data={"password": "pw", "csrf": token})
        page = client.get("/campaigns/fight").text
    attack = page.split('<details class="fight-pick" name="fight-pick">')[1].split("</details>")[0]
    assert '<summary class="button secondary"><span>Attack<span class="fight-roll">' in attack
    assert attack.count('<input type="hidden" name="button" value="attack">') == 2
    assert '<input type="hidden" name="option" value="orc">' in attack
    assert '<input type="hidden" name="option" value="imp">' in attack

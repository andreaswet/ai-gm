"""The new screens play a fight of this game to its end and travel on, with two players (#1336)."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from front_fight import _state, _step, play_a_fight  # noqa: E402
from play_both import START, new_campaign  # noqa: E402
from test_front_browser import Server, chromium, data, shown, sign_in  # noqa: E402, F401

from aigm.web.players import Players  # noqa: E402

TRIP = {
    "kind": "travel",
    "params": {"to": "beech_hollow", "km": 5, "reason": "near", "terrain": "road"},
}


def test_two_players_play_a_fight_and_a_journey(chromium: object, data: Path) -> None:  # noqa: F811
    pressed = play_a_fight(chromium, data, "d20", "sample", (TRIP, "Beech Hollow"))
    assert any(label.endswith("Throw the dice") for label in pressed)
    assert {label.split(":")[0] for label in pressed} == {"desktop", "phone"}


@pytest.mark.parametrize("invited", [False, True])
def test_the_living_hero_acts_when_the_first_is_dead(
    chromium: object,  # noqa: F811
    data: Path,  # noqa: F811
    invited: bool,
) -> None:
    session = new_campaign(data, "d20", "sample", 101)
    heroes = [card.id for card in session.summary().sheets]
    with closing(sqlite3.connect(session.path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        for one in (heroes[0], "orc", "wolf"):
            state["entities"][one]["dead"] = True
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    server = Server()
    try:
        page = chromium.new_context().new_page()
        if invited:
            player, key = Players(data).add("Mia")
            Players(data).seat(player.id, session.path.stem, heroes)
            page.goto(f"{server.url}/play#key={key}")
        else:
            sign_in(page, server)
            page.goto(f"{server.url}/play#/c/{session.path.stem}")
        page.get_by_label("What do you do?").fill("I look around")
        page.keyboard.press("Enter")
        shown(page.locator("#turn-1"))
        page.locator(".dock .buttons button").first.click()
        shown(page.locator("#turn-2"))
        page.context.close()
    finally:
        server.stop()


def test_a_hero_picked_before_a_fight_does_not_act_for_the_others(
    chromium: object,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    session = new_campaign(data, "d20", "sample", 101)
    server, sent = Server(), []
    try:
        page = chromium.new_context().new_page()
        page.set_default_timeout(3_000)
        sign_in(page, server)
        page.goto(f"{server.url}/play#/c/{session.path.stem}")
        page.get_by_label("Acts").select_option("Bram")
        page.get_by_label("What do you do?").fill(START)
        page.keyboard.press("Enter")
        shown(page.locator("#turn-1"))
        page.on("response", lambda answer: sent.append((answer.url, answer.status)))
        turns = set()
        for _ in range(60):
            turns.add(_state(page)["turn_of"])
            _step(page)
            page.wait_for_timeout(50)
            if len(turns - {None}) == 2 and _state(page)["turn"] > 4:
                break
        assert len(turns - {None}) == 2
        assert [url for url, status in sent if status >= 400] == []
        page.context.close()
    finally:
        server.stop()

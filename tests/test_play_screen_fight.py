"""A fight on the Play page (D-354): walking to a square, the action bar and what a press
answers with, in both rulesets."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from html import unescape
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fights import duel
from test_fight_data import BORG, DRAGONS, Faces, _data, _press, _state

from aigm.ruleset import WALK_TO, Button, IntentError
from aigm.session import CampaignSession, fake_providers
from aigm.web import create_app, fight_bar

GRID = "P....\n.#...\n....F"
BOTH = pytest.mark.parametrize("rs", [DRAGONS, BORG], ids=["d20", "d20_dr"])
RULESETS = pytest.mark.parametrize("ruleset", ["d20", "d20_dr"])


# --- walking to a square -------------------------------------------------------------------


@BOTH
def test_a_press_walks_to_the_square_and_the_rules_keep_count(rs) -> None:
    state = _state(rs, GRID, "A1", "E3")
    ways = {row["at"]: row for row in _data(rs, state)["reach"]}
    end, acts = _press(rs, state, WALK_TO, "C1", Faces(10))
    assert acts[0] == {"do": "move", "who": "pc", "path": ways["C1"]["path"]}
    now = _data(rs, end)
    assert next(f["at"] for f in now["figures"] if f["id"] == "pc") == "C1"
    assert {row["cost"] + row["left"] for row in now["reach"]} == {ways["C1"]["left"]}


@BOTH
@pytest.mark.parametrize("square", ["B2", "E3", "Z9", "no square", None])
def test_a_square_the_rules_refuse_changes_nothing(rs, square) -> None:
    state = _state(rs, GRID, "A1", "E3")
    with pytest.raises(IntentError):  # a wall, the orc's square, off the board, no square
        _press(rs, state, WALK_TO, square, Faces(10))


@BOTH
def test_who_has_no_way_left_is_told_why(rs) -> None:
    state = _state(rs, "P.....\n......\n.....F", "A1", "F3")
    while (ways := _data(rs, state)["reach"]) and state["fight"]:
        far = max(ways, key=lambda row: row["cost"])
        state = _press(rs, state, WALK_TO, far["at"], Faces(10))[0]
        if far["left"] <= 0:
            break
    with pytest.raises(IntentError, match="mov"):
        _press(rs, state, WALK_TO, "A1", Faces(10))


# --- the action bar ------------------------------------------------------------------------


def test_the_play_screens_bar_keeps_the_rulesets_order_and_every_place() -> None:
    """What can't be pressed now stays where it was and says why; the moves share one picture."""
    away = Button("move_away", "Move away", group="move")
    shut = Button("move_in", "Move closer", False, "Every foe is already close.", group="move")
    empty = Button("load", "Reload the pistol", False, "No shot left", icon="reload")
    cut = Button("attack", "Attack", group="attack", icon="strike")
    end = Button("end_turn", "End turn", group="end")
    plates = fight_bar.plates((empty, cut, shut, away, end), walk=True)
    assert [(p.icon, p.title, p.buttons, p.walk, p.why) for p in plates] == [
        ("strike", "Attack", (cut,), False, ""),
        ("move", "Move", (away,), True, ""),
        ("reload", "Reload the pistol", (), False, "No shot left"),
    ]
    (still,) = fight_bar.plates((shut,))
    assert not still.buttons and still.why == "Every foe is already close."


class Site:
    """The web app, logged in, with fights in the middle."""

    def __init__(self, client: TestClient, data: Path) -> None:
        self.client = client
        self.data = data

    def page(self, path: str, **params: object) -> str:
        answer = self.client.get(path, params=params)
        assert answer.status_code == 200
        return answer.text

    def send(self, name: str, what: str, page: str, **fields: object):
        """A form of the Play page as the browser sends it, answered with the next page."""
        csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        turn = self.fight(name)["turn"]
        body = {"csrf": csrf, "after": turn, "actor": "player", **fields}
        return self.client.post(f"/campaigns/{name}/{what}", data=body)

    def fight(self, name: str) -> dict:
        """The fight as it is saved now, with what the last turn did."""
        path = self.data / f"{name}.sqlite3"
        game = CampaignSession.open(path, providers_factory=fake_providers, data_dir=self.data)
        return game.fight_data(actor="player")


def _words(page: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", page)))


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    data = tmp_path / "data"
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(data))
    app = create_app(providers_factory=fake_providers)
    with TestClient(app, base_url="https://testserver") as client:
        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text).group(1)
        client.post("/login", data={"password": "pw", "csrf": token})
        yield Site(client, data)


# --- the page and what a press answers -----------------------------------------------------


def test_the_play_page_is_the_fight_in_the_pirate_game(site: Site) -> None:
    """One page: the story beside the board, with the bar, the turn order and what is left of
    the turn (D-354). Its number is the rules' own, and so is why something can't be done."""
    duel(site.data, "duel", "d20_dr")
    page = site.page("/campaigns/duel")
    assert 'data-look="binnacle"' in page and 'class="world-board"' in page
    assert 'id="action"' in page and 'class="pane-fold"' in page
    order = re.search(r'<ol class="turn-order".*?</ol>', page, re.S).group(0)
    assert re.findall(r'data-who="(\w+)"', order) == ["player", "orc"]
    assert 'data-who="player" aria-current="true"' in order
    left = site.fight("duel")["reach"][0]
    most = left["cost"] + left["left"]
    dial = re.search(r'data-button="end_turn">.*?</form>', page, re.S).group(0)
    assert f"{most} of {most} feet left" in _words(dial) and f'"{most} {most}"' in dial
    walked = site.send("duel", "press", page, button=WALK_TO, option=left["at"]).text
    assert f"{left['left']} of {most} feet left" in _words(walked)


def test_many_targets_are_one_picker_and_the_turn_order_names_all(site: Site) -> None:
    gun = {"weapon": "Hand cannon", "loaded": ["Hand cannon"], "items": {"shot": 3}}
    duel(site.data, "duel", "d20_dr", foes=13, **gun)
    page = site.page("/campaigns/duel")
    pick = re.search(r'<details class="f3-pick" data-button="attack">.*?</details>', page, re.S)
    assert pick.group(0).count("<option") > 6 and pick.group(0).count("<form") == 1
    assert pick.group(0).count("% to hit") == pick.group(0).count("<option")
    order = re.search(r'<ol class="turn-order".*?</ol>', page, re.S).group(0)
    assert order.count("data-who=") == 14


def test_the_buttons_are_for_a_hero_who_can_act(site: Site) -> None:
    duel(site.data, "duel", "d20_dr", mate=True, dead=True)
    page = site.page("/campaigns/duel")
    bar = page.split('class="f3-foot action-bar"')[1]
    assert set(re.findall(r'name="actor" value="([^"]*)"', bar)) == {"tam"}


def test_the_story_tells_the_foes_blows_and_not_the_heros_as_theirs(site: Site) -> None:
    duel(site.data, "duel", "d20_dr", foes=3, hp=40)
    page = site.page("/campaigns/duel")
    for _ in range(3):
        page = site.send("duel", "press", page, button="end_turn").text
    blows = re.findall(r"<dt>Orc \d → Wren</dt>\s*<dd><strong", page)
    ends = re.findall(r'<div class="slip-box">\s*<p class="press-result">Wren ends', page)
    assert blows and not ends


def test_a_foes_answer_stands_beside_the_own_blow(site: Site) -> None:
    duel(site.data, "duel", "d20_dr", hp=40, near=True)
    page = site.send("duel", "press", site.page("/campaigns/duel"), button="attack", option="orc")
    told = page.text.split('id="latest-turn"')[1]
    assert "Wren attacks Orc" in told and "<dt>Wren → Orc</dt>" not in told
    assert told.count("<dt>Orc → Wren</dt>") == 1


@pytest.mark.parametrize("dead", [False, True])
def test_every_foe_has_a_mark_of_its_own_and_keeps_it(site: Site, dead: bool) -> None:
    names = ["Drowned man", "Drowned dog", "Skeleton", "Whaler", "Mutineer", "Drowned man 1"]
    path = duel(site.data, "duel", "d20_dr", foes=6, mate=True, dead=dead)
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        for foe, name in zip(state["fight"]["foes"], names, strict=True):
            state["entities"][foe]["name"] = name
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    order = re.search(r'<ol class="turn-order".*?</ol>', site.page("/campaigns/duel"), re.S)
    marks = re.findall(r'<span class="face" aria-hidden="true">(\w+)', order.group(0))
    assert marks == ["W", "T", "2", "3", "S", "4", "M", "1"]


def test_the_chance_to_hit_stands_on_each_target_only(site: Site) -> None:
    duel(site.data, "duel", "d20_dr", foes=2)  # both the same, so they share one chance
    page = site.page("/campaigns/duel")
    (pick,) = re.findall(r'<details class="f3-pick" data-button="attack">.*?</details>', page, re.S)
    opener, targets = pick.split("</summary>")
    assert "to hit" not in opener and targets.count("% to hit") == 2


@RULESETS
def test_a_press_goes_back_to_the_play_page(site: Site, ruleset: str) -> None:
    duel(site.data, "duel", ruleset, hp=40)
    walked = site.send("duel", "press", site.page("/campaigns/duel"), button=WALK_TO, option="C1")
    assert walked.history and str(walked.url).split("#")[0].endswith("/campaigns/duel")
    assert "Walk to C1" in _words(walked.text)
    assert [act["do"] for act in site.fight("duel")["events"]] == ["move"]


@RULESETS
def test_a_refused_press_says_why_and_changes_nothing(site: Site, ruleset: str) -> None:
    duel(site.data, "duel", ruleset)
    page, before = site.page("/campaigns/duel"), site.fight("duel")
    answer = site.send("duel", "press", page, button=WALK_TO, option="G3")
    # Only the count of turns has gone on: nobody has moved, and nothing was told.
    assert {**site.fight("duel"), "turn": before["turn"]} == before
    notice = r'<p class="notice[^"]*" role="alert">[^<]*'
    assert re.search(f"{notice}G3", answer.text)
    unknown = site.send("duel", "press", answer.text, button="no_such_button")
    assert re.search(f"{notice}[a-zA-Z]", unknown.text)


def test_a_press_sent_twice_plays_once(site: Site) -> None:
    duel(site.data, "duel", "d20")
    page = site.page("/campaigns/duel")
    for _ in range(2):
        site.send("duel", "press", page, button=WALK_TO, option="B1", after="0")
    assert site.fight("duel")["turn"] == 1


@RULESETS
def test_a_fight_goes_on_to_its_end_on_the_page(site: Site, ruleset: str) -> None:
    duel(site.data, "duel", ruleset, hp=1)
    page, told = site.page("/campaigns/duel"), 0
    for _ in range(80):
        fight = site.fight("duel")
        if 'id="tell"' in page:
            page = site.send("duel", "tell", page).text
            assert 'id="tell"' not in page
            told += 1
        elif 'id="waiting"' in page:
            page = site.send("duel", "choose", page).text
        elif fight["map"] is None:
            break
        elif fight["targets"].get("orc"):
            page = site.send("duel", "press", page, button="attack", option="orc").text
        else:
            ends = {"d20": "hold", "d20_dr": "end_turn"}
            page = site.send("duel", "press", page, button=ends[ruleset]).text
    assert fight["map"] is None and told
    assert "action-bar" not in page and 'class="fight-board"' not in page

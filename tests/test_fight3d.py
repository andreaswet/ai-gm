"""The 3D fight page (D-259, issue #918): a click on a square, the action bar, the page a press
answers with, the built view's files and the scene that measures it. In the pirate game the Play
page is that page (D-354). Both are played in a browser in ``test_fight3d_browser.py``."""

from __future__ import annotations

import gzip
import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from html import unescape
from itertools import product
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fights3d import duel, finished_place, stand_in
from test_fight_data import BORG, DRAGONS, Faces, _data, _press, _state

from aigm.core.board import parse_board, parse_square
from aigm.ruleset import WALK_TO, Button, IntentError
from aigm.session import fake_providers
from aigm.web import create_app, fight3d

PROJECT = Path(__file__).resolve().parents[1] / "fight3d"
GRID = "P....\n.#...\n....F"
BOTH = pytest.mark.parametrize("rs", [DRAGONS, BORG], ids=["d20", "d20_dr"])
RULESETS = pytest.mark.parametrize("ruleset", ["d20", "d20_dr"])


# --- a click on a square -------------------------------------------------------------------


@BOTH
def test_a_click_walks_to_the_square_and_the_rules_keep_count(rs) -> None:
    state = _state(rs, GRID, "A1", "E3")
    ways = {row["at"]: row for row in _data(rs, state)["reach"]}
    end, acts = _press(rs, state, WALK_TO, "C1", Faces(10))
    assert acts[0] == {"do": "move", "who": "pc", "path": ways["C1"]["path"]}
    now = _data(rs, end)
    assert next(f["at"] for f in now["figures"] if f["id"] == "pc") == "C1"
    assert {row["cost"] + row["left"] for row in now["reach"]} == {ways["C1"]["left"]}


@BOTH
@pytest.mark.parametrize("square", ["B2", "E3", "Z9", "no square", None])
def test_a_click_the_rules_refuse_changes_nothing(rs, square) -> None:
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


def _buttons(attacks: int, defences: int, others: int) -> tuple[Button, ...]:
    kinds = [("attack", attacks), ("defend", defences), ("", others), ("end", 1)]
    return tuple(
        Button(f"{kind or 'other'}{n}", f"{kind} {n}", group=kind)
        for kind, count in kinds
        for n in range(count)
    )


def test_few_buttons_all_show_and_what_ends_the_turn_comes_last() -> None:
    groups = fight3d.bar(tuple(reversed(_buttons(2, 1, 1))), walk=True)
    assert [(g.title, len(g.buttons), g.walk) for g in groups] == [("", 4, True), ("", 1, False)]
    assert groups[0].buttons[0].group == "attack" and groups[1].buttons[0].group == "end"


def test_many_buttons_leave_the_attacks_in_front_and_fold_the_rest() -> None:
    off = Button("no", "No", enabled=False, reason="not now", group="attack")
    groups = fight3d.bar((off, *_buttons(6, 2, 3)), walk=True)
    assert [(g.title, g.size) for g in groups] == [
        ("", 2),
        ("More attacks", 4),
        ("Defence", 2),
        ("Other moves", 4),
        ("", 1),
    ]
    assert off not in [b for g in groups for b in g.buttons]


def test_attacks_with_no_room_beside_the_rest_are_one_fold() -> None:
    hold = Button("hold", "Hold", group="end")
    groups = fight3d.bar((hold, *_buttons(3, 2, 3)), walk=True, beside=1)
    assert [g.title for g in groups] == ["Attacks", "Defence", "Other moves", ""]
    assert fight3d.AT_ONCE - 1 == 3 + groups[-1].size


@pytest.mark.parametrize("walk", [True, False])
@pytest.mark.parametrize("beside", [0, 1])
def test_the_bar_never_shows_more_than_six_buttons(walk: bool, beside: int) -> None:
    """Folds and the page's own buttons count too (UI guide, section 4)."""
    for attacks, defences, others in product(range(9), range(4), range(9)):
        buttons = _buttons(attacks, defences, others)
        groups = fight3d.bar(buttons, walk, beside)
        assert sum(1 if g.title else g.size for g in groups) + beside <= fight3d.AT_ONCE
        assert sorted(b.id for g in groups for b in g.buttons) == sorted(b.id for b in buttons)
        assert sum(g.walk for g in groups) == walk
        assert all(g.size > 1 for g in groups if g.title)


def test_the_play_screens_bar_keeps_the_rulesets_order_and_every_place() -> None:
    """What can't be pressed now stays where it was and says why; the moves share one picture."""
    away = Button("move_away", "Move away", group="move")
    shut = Button("move_in", "Move closer", False, "Every foe is already close.", group="move")
    empty = Button("load", "Reload the pistol", False, "No shot left", icon="reload")
    cut = Button("attack", "Attack", group="attack", icon="strike")
    end = Button("end_turn", "End turn", group="end")
    plates = fight3d.plates((empty, cut, shut, away, end), walk=True)
    assert [(p.icon, p.title, p.buttons, p.walk, p.why) for p in plates] == [
        ("strike", "Attack", (cut,), False, ""),
        ("move", "Move", (away,), True, ""),
        ("reload", "Reload the pistol", (), False, "No shot left"),
    ]
    (still,) = fight3d.plates((shut,))
    assert not still.buttons and still.why == "Every foe is already close."


DOWN = {"hp": 0, "death": {"saves": 0, "fails": 0}}


@pytest.mark.parametrize(
    ("hero", "fight", "bar"),
    [
        ({}, {}, "strike move blades inventory wait rest"),
        ({}, {"grapples": {"orc": "pc"}}, "strike move away blades inventory wait rest"),
        (DOWN, {}, "strike move rally treat blades inventory wait rest"),
        # With a sling in hand the shot is the attack, and a blow is one of the rest.
        ({"weapon": "Sling"}, {}, "bow move blades inventory wait rest"),
    ],
    ids=["free", "held", "down", "ranged"],
)
def test_the_bar_gathers_many_buttons_under_a_few_pictures(
    hero: dict, fight: dict, bar: str
) -> None:
    """d20 has some 25 buttons: each kind is one picture, in the same order all fight."""
    state = _state(DRAGONS, GRID, "A1", "B1")
    state["entities"]["pc"] |= hero
    state["fight"] |= fight
    buttons = [b for b in DRAGONS.panel("pc", state).buttons if b.group != "end"]
    plates = fight3d.plates(tuple(buttons), walk=True)
    assert " ".join(p.icon for p in plates) == bar
    # Each button that can be pressed is behind one picture. One that can't is named there with
    # its reason, or the whole picture says why.
    assert sorted(b.id for p in plates for b in p.buttons) == sorted(
        b.id for b in buttons if b.enabled
    )
    locked = [b for p in plates for b in p.locked]
    assert all(b.reason for b in locked) and all(p.why for p in plates if not p.buttons)


# --- the built view's files ----------------------------------------------------------------


def test_a_build_with_a_file_missing_is_no_build(tmp_path: Path) -> None:
    assert fight3d.built(tmp_path / "none") is None
    folder = stand_in(tmp_path / "view")
    build = fight3d.built(folder)
    assert build is not None and "index.wasm" in build.files
    (folder / "index.pck.gz").write_bytes(gzip.compress(b"another"))
    assert fight3d.built(folder).version != build.version  # so no browser keeps the old one
    (folder / "index.wasm.gz").unlink()
    assert fight3d.built(folder) is None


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
        """A form of the fight page as fight3d.js sends it, answered with the next page."""
        csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        turn = fight_of(page)["turn"]
        body = {"csrf": csrf, "after": turn, "shown": turn, "actor": "player", **fields}
        return self.client.post(f"/campaigns/{name}/{what}", data=body)


def fight_of(page: str) -> dict:
    """The fight data that stands in the page."""
    return json.loads(re.search(r'id="fight-data">(.*?)</script>', page, re.S).group(1))


def _words(page: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", page)))


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    build = fight3d.built(stand_in(tmp_path / "view"))
    monkeypatch.setattr(fight3d, "built", lambda: build)
    yield from _site(tmp_path, monkeypatch)


@pytest.fixture
def flat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    """The same app where no 3D view was built."""
    monkeypatch.setattr(fight3d, "built", lambda: None)
    yield from _site(tmp_path, monkeypatch)


def _site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    data = tmp_path / "data"
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(data))
    app = create_app(providers_factory=fake_providers)
    with TestClient(app, base_url="https://testserver") as client:
        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text).group(1)
        client.post("/login", data={"password": "pw", "csrf": token})
        yield Site(client, data)


def test_the_built_files_go_out_packed_and_only_to_who_is_logged_in(site: Site) -> None:
    page = site.page("/fight3d/test")
    base = re.search(r'data-build="([^"]+)"', page).group(1)
    engine = site.client.get(f"{base}.wasm")
    assert engine.content == b"wasm" and engine.headers["content-encoding"] == "gzip"
    assert engine.headers["content-type"] == "application/wasm"
    assert "max-age" in engine.headers["cache-control"]
    assert site.client.get(f"{base}.exe").status_code == 404
    old = re.sub(r"/fight3d/\w+/", "/fight3d/0000/", base)
    assert site.client.get(f"{old}.wasm").status_code == 404
    site.client.cookies.clear()
    assert site.client.get(f"{base}.wasm", follow_redirects=False).status_code != 200


def test_the_owners_page_leads_to_the_speed_test(site: Site) -> None:
    assert 'href="/fight3d/test"' in site.client.get("/admin").text


# --- the page and what a press answers -----------------------------------------------------


@RULESETS
def test_the_page_offers_what_the_rules_offer(site: Site, ruleset: str) -> None:
    duel(site.data, "duel", ruleset)
    page = site.page("/campaigns/duel")
    fight = fight_of(page)
    assert fight["events"] == [] and fight["actor"] == "player"
    # The chance on the button is the one beside the figure.
    chance = next(r["chance"] for r in fight["targets"]["orc"] if r["button"] == "attack")
    form = re.search(r'<form[^>]+data-button="attack" data-option="orc">.*?</form>', page, re.S)
    assert f"{chance}% to hit" in form.group(0)
    for row in fight["reach"]:  # every square a click may take is there for the keyboard
        assert f'<option value="{row["at"]}">' in page


@RULESETS
def test_the_play_page_is_the_fight(site: Site, ruleset: str) -> None:
    """One page: the story beside the board, with the bar, the turn order and what is left of
    the turn (D-354). Its number is the rules' own, and so is why something can't be done."""
    duel(site.data, "duel", ruleset)
    page = site.page("/campaigns/duel")
    assert 'data-look="binnacle"' in page
    assert 'id="action"' in page and 'class="pane-fold"' in page
    order = re.search(r'<ol class="turn-order".*?</ol>', page, re.S).group(0)
    assert re.findall(r'data-who="(\w+)"', order) == ["player", "orc"]
    assert 'data-who="player" aria-current="true"' in order
    left = fight_of(page)["reach"][0]
    most = left["cost"] + left["left"]
    end, unit = {"d20": ("hold", "m"), "d20_dr": ("end_turn", "feet")}[ruleset]
    dial = re.search(rf'data-button="{end}">.*?</form>', page, re.S).group(0)
    assert f"{most} of {most} {unit} left" in _words(dial) and f'"{most} {most}"' in dial
    walked = site.send("duel", "press", page, button=WALK_TO, option=left["at"]).text
    assert f"{left['left']} of {most} {unit} left" in _words(walked)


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


@RULESETS
def test_the_play_page_still_plays_a_fight_without_a_build(flat: Site, ruleset: str) -> None:
    duel(flat.data, "duel", ruleset)
    page = flat.page("/campaigns/duel")
    assert 'data-look="binnacle"' in page and 'id="fight3d"' not in page
    assert 'class="world-board"' in page and "action-bar" in page
    csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    body = {"csrf": csrf, "after": 0, "actor": "player", "button": WALK_TO, "option": "B1"}
    after = flat.client.post("/campaigns/duel/press", data=body)
    assert str(after.url).split("#")[0].endswith("/campaigns/duel")
    assert "Walk to B1" in _words(after.text)


def test_the_chance_to_hit_stands_on_each_target_only(site: Site) -> None:
    duel(site.data, "duel", "d20_dr", foes=2)  # both the same, so they share one chance
    page = site.page("/campaigns/duel")
    (pick,) = re.findall(r'<details class="f3-pick" data-button="attack">.*?</details>', page, re.S)
    opener, targets = pick.split("</summary>")
    assert "to hit" not in opener and targets.count("% to hit") == 2


@RULESETS
def test_a_press_answers_with_what_happened_since(site: Site, ruleset: str) -> None:
    duel(site.data, "duel", ruleset, hp=40)
    page = site.page("/campaigns/duel")
    walked = site.send("duel", "press", page, button=WALK_TO, option="C1")
    assert walked.history and "/campaigns/duel?since=0" in str(walked.url)
    fight = fight_of(walked.text)
    assert [act["do"] for act in fight["events"]] == ["move"] and fight["turn"] == 1
    assert "Walk to C1" in _words(walked.text)
    struck = site.send("duel", "press", walked.text, button="attack", option="orc")
    fight = fight_of(struck.text)
    assert {act["turn"] for act in fight["events"]} == {2}  # the walk isn't acted out again
    assert "attack" in [act["do"] for act in fight["events"]]


@RULESETS
def test_a_refused_press_says_why_and_changes_nothing(site: Site, ruleset: str) -> None:
    duel(site.data, "duel", ruleset)
    page = site.page("/campaigns/duel")
    answer = site.send("duel", "press", page, button=WALK_TO, option="G3")
    fight = fight_of(answer.text)
    assert fight["events"] == [] and fight["figures"] == fight_of(page)["figures"]
    notice = r'<p class="notice[^"]*" role="alert">[^<]*'
    assert re.search(f"{notice}G3", answer.text)
    unknown = site.send("duel", "press", answer.text, button="no_such_button")
    assert 'id="fight3d"' in unknown.text and re.search(f"{notice}[a-zA-Z]", unknown.text)


def test_a_press_sent_twice_plays_once(site: Site) -> None:
    duel(site.data, "duel", "d20")
    page = site.page("/campaigns/duel")
    site.send("duel", "press", page, button=WALK_TO, option="B1")
    again = site.send("duel", "press", page, button=WALK_TO, option="B1")
    fight = fight_of(again.text)
    assert fight["turn"] == 1 and [act["do"] for act in fight["events"]] == ["move"]


@RULESETS
def test_a_fight_goes_on_to_its_end_on_the_page(site: Site, ruleset: str) -> None:
    duel(site.data, "duel", ruleset, hp=1)
    page = site.page("/campaigns/duel")
    told = waited = 0
    for _ in range(80):
        fight = fight_of(page)
        if 'id="tell"' in page:
            page = site.send("duel", "tell", page).text
            assert 'id="tell"' not in page  # told
            told += 1
        elif 'id="waiting"' in page:
            assert "action-bar" not in page  # the roll first
            page = site.send("duel", "choose", page).text
            waited += 1
        elif fight["map"] is None:
            break
        elif fight["targets"].get("orc"):
            page = site.send("duel", "press", page, button="attack", option="orc").text
        else:
            ends = {"d20": "hold", "d20_dr": "end_turn"}
            page = site.send("duel", "press", page, button=ends[ruleset]).text
        assert 'id="fight3d"' in page
    assert fight["map"] is None and told
    assert 'id="fight3d"' not in site.page("/campaigns/duel")


def test_a_blow_shows_while_the_foes_answer_waits(site: Site) -> None:
    """Nothing is saved yet, but the player sees their own blow before picking a defence."""
    duel(site.data, "duel", "d20", foes=3, hp=40)
    page = site.page("/campaigns/duel")
    foe = next(iter(fight_of(page)["targets"]))
    page = site.send("duel", "press", page, button="attack", option=foe).text
    fight = fight_of(page)
    assert 'id="waiting"' in page and fight["turn"] == 0
    assert [act["do"] for act in fight["events"]] == ["move", "attack"]
    left = next(f["hp"][0] for f in fight["figures"] if f["id"] == foe)
    assert left == 40 - fight["events"][1]["damage"] and f"{left} / 40 HP" in _words(page)
    assert fight["reach"] == [] and fight["targets"] == {}  # the waiting blow comes first
    after = fight_of(site.send("duel", "choose", page).text)
    assert after["turn"] == 1 and after["events"][:2] == fight["events"]
    assert len(after["events"]) > 2


def test_no_fight_no_board(site: Site) -> None:
    duel(site.data, "duel", "d20", hp=1)
    # A press from the Play page goes back to the Play page.
    page = site.page("/campaigns/duel")
    answer = site.send("duel", "press", page, button=WALK_TO, option="B1", shown="")
    assert str(answer.url).split("#")[0].endswith("/campaigns/duel")
    assert site.client.get("/campaigns/none/fight/3d").status_code == 404


# --- a finished place ----------------------------------------------------------------------


def test_a_fight_is_offered_the_smallest_place_that_has_a_model(site: Site) -> None:
    duel(site.data, "duel", "d20", setting="forest-road")
    assert "model" not in fight_of(site.page("/campaigns/duel"))
    finished_place(site.data, "forest-road", "beech_hollow")  # the party isn't there
    assert "model" not in fight_of(site.page("/campaigns/duel"))
    wood = finished_place(site.data, "forest-road", "greenwood")
    model = fight_of(site.page("/campaigns/duel"))["model"]
    assert "/greenwood/" in model
    road = finished_place(site.data, "forest-road", "forest_road")
    model = fight_of(site.page("/campaigns/duel"))["model"]
    assert "/forest_road/" in model
    answer = site.client.get(model)
    assert answer.content == road.read_bytes() and "max-age" in answer.headers["cache-control"]
    # Another version is never answered with this one.
    wood.write_bytes(road.read_bytes())
    road.write_bytes(b"newer")
    assert site.client.get(model).status_code == 404
    assert fight_of(site.page("/campaigns/duel"))["model"] != model
    assert site.client.get("/fight3d/places/../forest_road/1.zip").status_code == 404


# --- the scene that measures the view ------------------------------------------------------


def test_the_speed_test_has_twenty_figures_that_walk_on_open_ground(site: Site) -> None:
    fight = fight_of(site.page("/fight3d/test"))
    assert len(fight["figures"]) == 20 and len({f["at"] for f in fight["figures"]}) == 20
    ground = {k: v for k, v in fight["map"].items() if k not in ("size", "unit")}
    board = parse_board(
        ground.pop("id"), ground.pop("name"), ground.pop("rows"), **ground, part=True
    )
    objects = {thing["at"] for thing in fight["map"]["objects"]}
    for act in fight["events"]:
        for square in act.get("path", ()):
            assert board.inside(parse_square(square)) and square not in objects
    assert {"move", "attack", "fall"} == {act["do"] for act in fight["events"]}
    assert len(fight_of(site.page("/fight3d/test", figures=6))["figures"]) == 6
    assert len(fight_of(site.page("/fight3d/test", figures=900))["figures"]) == 20


def test_the_speed_test_shows_every_light_the_view_has(site: Site) -> None:
    for light in fight3d.LIGHTS:
        assert fight_of(site.page("/fight3d/test", light=light))["scene"]["light"] == light
        if light != "before":
            assert (PROJECT / "light" / f"{light}.tres").is_file()
    assert fight_of(site.page("/fight3d/test"))["scene"]["light"] == "day"
    assert fight_of(site.page("/fight3d/test", light="green"))["scene"]["light"] == "day"

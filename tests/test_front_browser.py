"""The new front end in a real browser (D-419): signing in, the campaigns and the connection.

Skipped unless the front end is built (``npm run build`` in ``front/``) and Playwright has a
Chromium, as in ``games/d20/tests/test_browser.py``. ``AIGM_SCREENSHOTS`` names a folder for
the pictures.
"""

from __future__ import annotations

import os
import re
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
uvicorn = pytest.importorskip("uvicorn")

from aigm.session import CampaignSession, fake_providers  # noqa: E402
from aigm.web import create_app, front  # noqa: E402
from aigm.web.players import Players  # noqa: E402

if not (front.BUILT / "index.html").is_file():
    pytest.skip("the front end isn't built", allow_module_level=True)

PASSWORD = "front-check-password"
# What the stand-in model reads as a test of the hero's body.
CLIMB = '{"kind":"test","params":{"attribute":"body"}}'
SIZES = {"desktop": (1440, 900), "phone": (390, 844)}


class Server:
    """A server that can go away and come back at the same address."""

    def __init__(self) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.start()

    def start(self) -> None:
        app = create_app(providers_factory=fake_providers)
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=self.port,
            log_level="error",
            timeout_graceful_shutdown=1,
        )
        self.running = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.running.run, daemon=True)
        self.thread.start()
        for _ in range(100):
            if self.running.started:
                return
            time.sleep(0.05)
        raise RuntimeError("the server did not start")

    def stop(self) -> None:
        self.running.should_exit = True
        self.thread.join(10)


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AIGM_PASSWORD", PASSWORD)
    monkeypatch.setenv("AIGM_SECRET_KEY", "front-check-key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "aigm.toml"))
    for name in ("red-reef", "salt-and-smoke"):
        CampaignSession.create(
            tmp_path / f"{name}.sqlite3", "simple_d6", "Wren", 3, providers_factory=fake_providers
        ).play_turn("I look around")
    return tmp_path


@pytest.fixture
def server(data: Path) -> Iterator[Server]:
    server = Server()
    yield server
    server.stop()


@pytest.fixture(scope="module")
def chromium() -> Iterator[sync_api.Browser]:
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(executable_path=os.environ.get("AIGM_CHROMIUM"))
        except sync_api.Error as exc:
            pytest.skip(f"no Chromium: {exc}")
        yield browser
        browser.close()


@pytest.fixture(params=sorted(SIZES))
def page(request: pytest.FixtureRequest, chromium: sync_api.Browser) -> Iterator[sync_api.Page]:
    width, height = SIZES[request.param]
    context = chromium.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    page.set_default_timeout(10_000)
    problems: list[str] = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on(
        "console",
        lambda line: "Content Security" in line.text and problems.append(line.text),
    )
    yield page
    if folder := os.environ.get("AIGM_SCREENSHOTS"):
        Path(folder).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=Path(folder) / f"front-{request.node.name}.png")
    context.close()
    assert problems == []


def heading(page: sync_api.Page, name: str) -> sync_api.Locator:
    return page.get_by_role("heading", name=name, level=1)


def shown(where: sync_api.Locator) -> None:
    sync_api.expect(where).to_be_visible()


def sign_in(page: sync_api.Page, server: Server, password: str = PASSWORD) -> None:
    page.goto(f"{server.url}/play")
    page.get_by_text("I run this server").click()
    page.get_by_label("Password").fill(password)
    page.keyboard.press("Enter")


def test_the_owner_signs_in_opens_a_campaign_and_signs_out(
    page: sync_api.Page, server: Server
) -> None:
    sign_in(page, server, "wrong")
    shown(page.get_by_role("alert").filter(has_text="Incorrect password."))
    sync_api.expect(page.get_by_label("Password")).to_be_focused()
    page.get_by_label("Password").fill(PASSWORD)
    page.keyboard.press("Enter")
    sync_api.expect(heading(page, "Your campaigns")).to_be_focused()
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_role("region", name="The story"))
    shown(page.get_by_role("link", name="Open it in the current version"))
    page.reload()  # the address keeps the campaign, and the cookie the player
    shown(page.get_by_role("region", name="The story"))
    page.go_back()
    shown(heading(page, "Your campaigns"))
    page.get_by_role("button", name="Sign out").click()
    shown(heading(page, "Sign in"))
    page.goto(f"{server.url}/play#/c/red-reef")
    page.reload()
    shown(heading(page, "Sign in"))


def test_an_invitation_signs_in_by_itself_and_leaves_the_address(
    page: sync_api.Page, server: Server, data: Path
) -> None:
    players = Players(data)
    tamsin, key = players.add("Tamsin")
    page.goto(f"{server.url}/play#key={key}")
    shown(page.get_by_text("You have no seat in a campaign yet."))
    assert key not in page.url
    players.seat(tamsin.id, "red-reef", [])
    page.get_by_role("button", name="Sign out").click()
    # Pasting the whole link works too, and one campaign opens at once.
    page.get_by_label("Your invitation").fill(f" {server.url}/play#key={key} ")
    page.get_by_role("button", name="Sign in").click()
    shown(page.get_by_role("region", name="The story"))
    assert page.get_by_role("link", name="current version").count() == 0
    players.remove(tamsin.id)  # noticed by the open connection
    page.evaluate("dispatchEvent(new Event('online'))")
    shown(page.get_by_role("alert").filter(has_text="You were signed out."))
    page.goto(f"{server.url}/play#key={key}")
    shown(page.get_by_role("alert").filter(has_text="no longer works"))


def test_the_page_survives_a_restart_and_says_when_it_is_old(
    page: sync_api.Page, server: Server, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in(page, server)
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_role("region", name="The story"))
    server.stop()
    shown(page.get_by_text("Connection lost."))
    monkeypatch.setenv("FLY_IMAGE_REF", "a-newer-server")
    server.start()
    shown(page.get_by_text("The game was updated."))
    sync_api.expect(page.get_by_text("Connection lost.")).to_have_count(0)
    page.get_by_role("button", name="Reload").click()
    shown(page.get_by_role("region", name="The story"))
    assert page.get_by_text("The game was updated.").count() == 0


def test_an_old_page_says_so_without_having_seen_the_restart(
    page: sync_api.Page, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in(page, server)
    shown(heading(page, "Your campaigns"))
    server.stop()
    monkeypatch.setenv("FLY_IMAGE_REF", "a-newer-server")
    server.start()
    assert page.get_by_text("The game was updated.").count() == 0
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_text("The game was updated."))


def test_an_invitation_opened_during_a_restart_keeps_its_key(
    page: sync_api.Page, server: Server, data: Path
) -> None:
    _, key = Players(data).add("Tamsin")
    page.route("**/api/v1/login", lambda route: route.fulfill(status=502, body="restarting"))
    page.goto(f"{server.url}/play#key={key}")
    shown(page.get_by_role("alert").filter(has_text="The server didn't answer."))
    assert key in page.url
    page.unroute("**/api/v1/login")
    page.get_by_role("button", name="Try again").click()
    shown(heading(page, "Your campaigns"))
    assert key not in page.url


def test_a_mistyped_address_still_opens(page: sync_api.Page, server: Server) -> None:
    page.goto(f"{server.url}/play#key=%")
    shown(page.get_by_role("alert").filter(has_text="no longer works"))
    sign_in(page, server)
    shown(heading(page, "Your campaigns"))
    page.goto(f"{server.url}/play#/c/%")
    shown(page.get_by_text("That campaign is no longer open to you."))


def test_a_campaign_that_is_gone_leads_back_to_the_list(
    page: sync_api.Page, server: Server, data: Path
) -> None:
    sign_in(page, server)
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_role("region", name="The story"))
    (data / "red-reef.sqlite3").unlink()
    page.evaluate("dispatchEvent(new Event('online'))")
    shown(page.get_by_text("That campaign is no longer open to you."))
    shown(heading(page, "Your campaigns"))
    assert page.get_by_role("link", name="red reef").count() == 0


def test_a_turn_stops_for_a_throw_and_the_other_screen_follows(
    page: sync_api.Page, server: Server
) -> None:
    sign_in(page, server)
    page.get_by_role("link", name="red reef").click()
    other = page.context.new_page()
    other.goto(f"{server.url}/play#/c/red-reef")
    shown(other.get_by_role("article", name="Turn 1"))

    page.get_by_label("What do you do?").fill(CLIMB)
    page.keyboard.press("Enter")
    throw = page.get_by_role("button", name="Throw the dice")
    shown(throw)
    shown(other.get_by_role("button", name="Throw the dice"))
    assert page.get_by_label("What do you do?").input_value() == ""
    throw.click()
    for screen in (page, other):
        shown(screen.get_by_role("article", name="Turn 2"))
        sync_api.expect(screen.get_by_role("button", name="Throw the dice")).to_have_count(0)
    shown(page.get_by_role("article", name="Turn 2").get_by_text(CLIMB))

    page.get_by_role("button", name="Fold the story").click()
    sync_api.expect(page.get_by_role("region", name="The story")).to_have_count(0)
    page.reload()  # the device remembers it
    page.get_by_role("button", name="Show the story").click()
    shown(page.get_by_role("article", name="Turn 1"))
    wide = page.evaluate("document.documentElement.scrollWidth - innerWidth")
    assert wide <= 0


def test_the_result_is_read_before_the_next_step(page: sync_api.Page, server: Server) -> None:
    words = _in_the_campaign(page, server)
    waiting: list[dict[str, object]] = []

    def keep(route: sync_api.Route) -> None:
        answer = route.fetch()
        waiting.append(answer.json())
        route.fulfill(response=answer)

    page.route("**/turn", keep)
    page.route("**/throw", lambda route: route.fulfill(json=waiting[0]))  # one more to throw
    words.fill(CLIMB)
    page.keyboard.press("Enter")
    page.get_by_role("button", name="Throw the dice").click()
    sync_api.expect(page.locator("#turn-2")).to_be_focused()
    shown(page.get_by_role("button", name="Throw the dice"))


def _in_the_campaign(page: sync_api.Page, server: Server) -> sync_api.Locator:
    sign_in(page, server)
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_role("article", name="Turn 1"))
    return page.get_by_label("What do you do?")


def test_a_turn_whose_answer_was_lost_is_not_played_twice(
    page: sync_api.Page, server: Server
) -> None:
    words = _in_the_campaign(page, server)

    def lose(route: sync_api.Route) -> None:
        route.fetch()  # the server plays it
        route.fulfill(status=502, body="Bad gateway")

    page.route("**/turn", lose)
    words.fill("I look around.")
    page.keyboard.press("Enter")
    shown(page.get_by_role("article", name="Turn 2"))
    sync_api.expect(words).to_have_value("")
    sync_api.expect(page.get_by_role("button", name="Send again")).to_have_count(0)


@pytest.mark.parametrize("found", [True, False])
def test_a_lost_answer_is_looked_for_in_the_story(
    page: sync_api.Page, server: Server, found: bool
) -> None:
    """Others have played on, so the newest turns no longer hold this one."""
    words = _in_the_campaign(page, server)

    def lose(route: sync_api.Route) -> None:
        route.fetch()
        route.fulfill(status=502, body="Bad gateway")

    def later(route: sync_api.Route) -> None:
        answer = route.fetch()
        state = answer.json()
        last = state["turns"][-1]
        state["turns"] = [last | {"turn": n, "words": "I wait."} for n in (3, 4, 5)]
        state["turn"] = 5
        route.fulfill(response=answer, json=state)

    page.route("**/turn", lose)
    page.route(re.compile(r"/campaigns/red-reef(\?.*)?$"), later)
    if not found:
        page.route("**/story?*", lambda route: route.abort())
    words.fill("I look around.")
    page.keyboard.press("Enter")
    if found:
        sync_api.expect(words).to_have_value("")
    else:
        shown(page.get_by_text("Look in the story to see if your turn got through."))
    sync_api.expect(page.get_by_role("button", name="Send again")).to_have_count(0)
    page.unroute_all(behavior="wait")  # a state on its way must not outlive the server


@pytest.mark.parametrize(("actor", "owner"), [("Bo", False), (None, False), ("Bo", True)])
def test_another_heros_same_words_are_not_this_turn(
    page: sync_api.Page, server: Server, actor: str | None, owner: bool
) -> None:
    words = _in_the_campaign(page, server)

    def theirs(route: sync_api.Route) -> None:
        answer = route.fetch()
        state = answer.json()
        state["heroes"].append(state["heroes"][0] | {"id": "friend", "name": "Bo"})
        state["yours"] = [hero["id"] for hero in state["heroes"]][: 2 if owner else 1]
        state["turns"].append(state["turns"][-1] | {"turn": 2, "actor": actor, "words": "I look."})
        state["turn"] = 2
        route.fulfill(response=answer, json=state)

    page.route("**/turn", lambda route: route.abort())
    page.route(re.compile(r"/campaigns/red-reef(\?.*)?$"), theirs)
    words.fill("I look.")
    page.keyboard.press("Enter")
    if actor and not owner:
        shown(page.get_by_role("button", name="Send again"))
    else:  # it can't tell whose turn it was
        shown(page.get_by_text("Look in the story to see if your turn got through."))
    sync_api.expect(words).to_have_value("I look.")
    page.unroute_all(behavior="wait")


@pytest.mark.parametrize("read", [0, 150])
def test_another_players_turn_does_not_move_a_long_text(
    page: sync_api.Page, server: Server, read: int
) -> None:
    long = {"runs": [{"text": "The sea is wide. " * 40, "bold": False, "italic": False}]}
    more = False

    def tell(route: sync_api.Route) -> None:
        answer = route.fetch()
        state = answer.json()
        last = state["turns"][-1]
        last["narration"] = [{"speaker": None, "manner": None} | long] * 6
        if more:
            state["turns"].append(last | {"turn": 2, "actor": "Bo"})
            state["turn"] = 2
        route.fulfill(response=answer, json=state)

    page.route(re.compile(r"/campaigns/red-reef(\?.*)?$"), tell)
    _in_the_campaign(page, server)
    log = page.get_by_role("region", name="The story")
    page.wait_for_timeout(100)
    log.evaluate("(e, by) => { e.scrollTop += by }", read)
    page.wait_for_timeout(100)
    at = log.evaluate("(e) => e.scrollTop")
    more = True
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    shown(page.get_by_role("button", name="New turn below"))
    page.wait_for_timeout(100)
    assert abs(log.evaluate("(e) => e.scrollTop") - at) < 3
    shown(page.get_by_role("button", name="New turn below"))
    page.unroute_all(behavior="wait")


def test_what_is_written_during_a_turn_stays(page: sync_api.Page, server: Server) -> None:
    words = _in_the_campaign(page, server)
    held: list[sync_api.Route] = []
    page.route("**/turn", held.append)
    words.fill("I look around.")
    page.keyboard.press("Enter")
    shown(page.get_by_text("The game master is writing…"))
    words.fill("Then I go north.")
    held[0].continue_()
    shown(page.get_by_role("article", name="Turn 2"))
    sync_api.expect(words).to_have_value("Then I go north.")


def test_a_connection_lost_during_a_turn_is_tried_again_calmly(
    page: sync_api.Page, server: Server
) -> None:
    sign_in(page, server)
    tries: list[sync_api.Route] = []

    def refuse(route: sync_api.Route) -> None:
        tries.append(route)
        route.abort()

    told = {"content_type": "text/event-stream", "body": "event: telling\ndata: 1\n\n"}
    page.route("**/live", lambda route: route.fulfill(**told))
    page.route("**/api/v1/campaigns/red-reef", refuse)
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_text("Connection lost"))
    page.wait_for_timeout(2_000)
    assert len(tries) < 6


def test_a_free_attack_tells_its_damage(page: sync_api.Page, server: Server) -> None:
    """A second blow is only in the cards, and its card has no health."""
    words = _in_the_campaign(page, server)
    rest = {"good": True, "subtitle": "", "versus": None, "notes": [], "dice": []}
    second = rest | {
        "title": "Wren → Imp",
        "outcome": "Hit",
        "parts": [{"label": "Damage", "total": "7", "lines": []}],
        "health": [],
    }

    def strike(route: sync_api.Route) -> None:
        answer = route.fetch()
        state = answer.json()
        state["turns"][-1]["cards"] = [second]
        route.fulfill(response=answer, json=state)

    page.route("**/turn", strike)
    words.fill("I strike.")
    page.keyboard.press("Enter")
    shown(page.locator("#turn-2 .result").get_by_text("Wren → Imp: Hit, 7 damage"))


def test_a_choice_can_point_at_another_players_hero(page: sync_api.Page, server: Server) -> None:
    """A blow passed on goes to a friend: only the heroes who choose are their players' own."""
    sent: list[dict] = []

    def ask(route: sync_api.Route) -> None:
        answer = route.fetch()
        state = answer.json()
        mine = state["heroes"][0]
        friend = mine | {"id": "friend", "name": "Bo"}
        choice = {"id": "pass", "label": "Pass it on", "hint": "", "ask": "", "enabled": True}
        choice |= {"options": [{"value": "friend", "label": "Bo"}], "heroes": [mine["id"]]}
        choice |= {"reason": "", "same_as_going_on": False}
        state |= {"heroes": [mine, friend], "yours": [mine["id"]], "panel": None}
        state["waiting"] = {"throw": None, "choices": [choice], "turn": state["turns"][-1]}
        route.fulfill(response=answer, json=state)

    def settle(route: sync_api.Route) -> None:
        sent.append(route.request.post_data_json)
        route.abort()

    _in_the_campaign(page, server)
    page.route(re.compile(r"/campaigns/red-reef(\?.*)?$"), ask)
    page.route("**/choose", settle)
    page.reload()
    page.get_by_role("button", name="Pass it on").click()
    page.wait_for_timeout(300)
    assert sent[0]["option"] == "friend"
    page.unroute_all(behavior="wait")


@pytest.mark.parametrize("page", ["phone"], indirect=True)
@pytest.mark.parametrize("folded", ["no", "yes"])
def test_a_phone_lying_down_shows_whole_buttons(
    page: sync_api.Page, server: Server, folded: str
) -> None:
    """A fight's buttons fit beside a long result, also under the line about a lost connection."""
    button = {"id": "", "label": "", "group": "attack", "enabled": True, "reason": ""}
    button |= {"options": [], "roll": "Strength against 12"}
    names = ["Attack with the cutlass", "Fire the pistol", "Throw a grenade", "Run", "Hide"]
    buttons = [button | {"id": name, "label": name} for name in names]

    def fight(route: sync_api.Route) -> None:
        answer = route.fetch()
        state = answer.json()
        state["panel"] = {"heading": "Round 2 · Wren's turn", "buttons": buttons}
        blow = {"attacker": "Imp", "target": "Wren", "hit": True, "damage": 1}
        state["turns"][-1]["attacks"] = [blow] * 9
        state["heroes"] = [
            state["heroes"][0] | {"id": hero} for hero in state["yours"] + [*"abcde"]
        ]
        route.fulfill(response=answer, json=state)

    _in_the_campaign(page, server)
    page.evaluate("folded => localStorage.setItem('aigm-story-folded', folded)", folded)
    page.route(re.compile(r"/campaigns/red-reef(\?.*)?$"), fight)
    page.set_viewport_size({"width": 844, "height": 390})
    page.reload()
    shown(page.get_by_role("button", name="More actions (2)"))

    def whole() -> None:
        dock = page.locator(".dock")
        assert dock.evaluate("box => box.scrollHeight <= box.clientHeight")
        for box in (dock, page.locator(".say")):
            sync_api.expect(box).to_be_in_viewport(ratio=1)

    whole()
    page.set_viewport_size({"width": 390, "height": 480})  # upright, with the keyboard up
    words = page.get_by_label("What do you do?")
    assert words.evaluate("box => box.clientWidth") > 250
    for width, height in ((390, 480), (390, 400), (412, 540), (360, 300), (559, 320)):
        page.set_viewport_size({"width": width, "height": height})
        assert page.locator(".dock").evaluate("box => box.clientHeight") >= 44
        sync_api.expect(page.locator(".say")).to_be_in_viewport(ratio=1)
    page.set_viewport_size({"width": 844, "height": 390})
    server.stop()
    page.evaluate("dispatchEvent(new Event('online'))")
    shown(page.locator(".strip:not(.strip-party)").first)
    whole()


def test_the_journal_finds_an_earlier_turn(page: sync_api.Page, server: Server, data: Path) -> None:
    played = CampaignSession.open(data / "red-reef.sqlite3", providers_factory=fake_providers)
    played.play_turn("I ask Señora Ruiz for rum")
    for _ in range(51):
        played.play_turn("I wait for a ship")
    sign_in(page, server)
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_role("article", name="Turn 53"))
    page.keyboard.press("j")
    journal = page.get_by_role("dialog", name="Journal")
    field = journal.get_by_role("searchbox", name="Find in the story")
    sync_api.expect(field).to_be_focused()
    assert field.input_value() == ""
    field.fill("senora RUM")
    page.keyboard.press("Enter")
    sync_api.expect(journal.get_by_role("heading", name="1 turn with")).to_be_focused()
    journal.locator("summary", has_text="Turn 2").click()
    shown(
        journal.get_by_role("article", name="Turn 2").get_by_text("I ask Señora Ruiz for rum").first
    )
    there = journal.get_by_role("button", name="Show it in the story")
    page.route("**/story?since=*", lambda route: route.fulfill(status=500, json={}))
    there.click()
    sync_api.expect(journal.locator("details").get_by_role("alert")).to_be_in_viewport()
    page.unroute("**/story?since=*")
    there.click()
    sync_api.expect(journal).to_have_count(0)
    there = page.locator("#turn-2")
    sync_api.expect(there).to_be_focused()
    sync_api.expect(there).to_be_in_viewport()
    shown(page.locator("#turn-1"))
    page.get_by_label("What do you do?").fill("I look")  # and from a folded story, after a turn
    page.keyboard.press("Enter")
    shown(page.locator("#turn-54"))
    page.get_by_role("button", name="Fold the story").click()
    page.keyboard.press("j")
    field.fill("rum")
    page.keyboard.press("Enter")
    journal.locator("summary", has_text="Turn 2").click()
    journal.get_by_role("button", name="Show it in the story").click()
    sync_api.expect(there).to_be_focused()
    page.wait_for_timeout(200)
    sync_api.expect(there).to_be_in_viewport()
    page.keyboard.press("j")
    field.fill("ship")
    page.keyboard.press("Enter")
    shown(journal.get_by_role("heading", name="51 turns with “ship”, newest first."))
    more = journal.get_by_role("button", name="Show more results")
    page.route("**/story?find=*page=2", lambda route: route.fulfill(status=500, json={}))
    more.click()
    sync_api.expect(journal.get_by_role("alert")).to_be_in_viewport(ratio=0.95)
    page.unroute("**/story?find=*page=2")
    more.click()
    sync_api.expect(journal.locator("summary", has_text="Turn 3").last).to_be_focused()
    for _ in range(12):  # no result hides under the heading on the way up
        page.keyboard.press("Shift+Tab")
        top = "(e) => e.getBoundingClientRect().top"
        foot = "(e) => e.getBoundingClientRect().bottom"
        heading = journal.locator("header").evaluate(foot)
        assert page.locator(":focus").evaluate(top) >= heading - 1
    field.fill("zeppelin")
    page.keyboard.press("Enter")
    shown(journal.get_by_role("heading", name="Nothing found for “zeppelin”"))
    page.keyboard.press("Escape")
    sync_api.expect(journal).to_have_count(0)
    page.get_by_role("button", name="Journal").click()
    shown(journal.get_by_text("Type a name or a word."))


def test_a_rolled_number_stands_on_a_seal(page: sync_api.Page, server: Server) -> None:
    """One deciding die shows its number. Two equal dice show none, since either may count."""
    empty = {"good": None, "subtitle": "", "parts": [], "versus": None, "health": [], "notes": []}
    d20, d6 = {"sides": 20, "face": 15}, {"sides": 6, "face": 4}
    cards = [
        {"title": "A shot", "outcome": "Hit", "dice": [d20, d6], **empty},
        {"title": "A leap", "outcome": "Success", "dice": [d20, d20 | {"face": 3}], **empty},
        {"title": "Morale", "outcome": "They hold", "dice": [], **empty},
    ]

    def dealt(route: sync_api.Route) -> None:
        answer = route.fetch()
        state = answer.json()
        state["turns"][-1]["cards"] = cards
        state["turns"][-1]["entered"] = {"name": "The pier", "description": "Gulls quarrel."}
        route.fulfill(response=answer, json=state)

    page.route(re.compile(r"/campaigns/red-reef(\?.*)?$"), dealt)
    _in_the_campaign(page, server)
    rows = page.locator("#turn-1 .result li")
    sync_api.expect(rows).to_have_text(
        ["Rolled 15A shot: Hit", "A leap: Success", "Morale: They hold"]
    )
    sync_api.expect(page.locator("#turn-1 .cap")).to_have_text("Gulls quarrel.")


def test_the_text_size_and_the_storys_width_are_remembered(
    page: sync_api.Page, server: Server
) -> None:
    _in_the_campaign(page, server)
    wide = page.viewport_size["width"] > 960
    telling = page.locator(".telling")

    def letters() -> float:
        return page.locator(".say textarea").evaluate(
            "e => parseFloat(getComputedStyle(e).fontSize)"
        )

    before = letters()
    if not wide:
        page.get_by_role("button", name="The party and the place").click()
    page.get_by_text("Text size").click()
    page.get_by_text("Largest" if wide else "Larger", exact=True).click()
    assert letters() == pytest.approx(before * (1.3 if wide else 1.15), rel=0.01)
    if wide:
        page.get_by_text("Normal", exact=True).click()
        grip = page.get_by_role("separator", name="Width of the story")
        usual = telling.bounding_box()["width"]
        grip.press("ArrowLeft")
        assert telling.bounding_box()["width"] == pytest.approx(usual - 16, abs=1)
        box = grip.bounding_box()
        page.mouse.move(box["x"] + 6, box["y"] + 60)
        page.mouse.down()
        page.mouse.move(box["x"] - 44, box["y"] + 60)
        page.mouse.up()
        width = telling.bounding_box()["width"]
        assert width == pytest.approx(usual - 16 - 100, abs=14)
    page.reload()
    shown(page.get_by_role("article", name="Turn 1"))
    if wide:
        assert telling.bounding_box()["width"] == width
        page.get_by_role("separator", name="Width of the story").dblclick()
        assert telling.bounding_box()["width"] == usual
    else:
        assert letters() == pytest.approx(before * 1.15, rel=0.01)


def test_the_newest_turn_stays_in_place_when_the_look_comes_late(
    page: sync_api.Page, server: Server
) -> None:
    """A game's look and lettering change the text's size after the story was placed."""

    def longer(route: sync_api.Route) -> None:
        answer = route.fetch()
        state = answer.json()
        state["opening"] = "The long pier reaches out over the water. " * 60
        route.fulfill(response=answer, json=state)

    page.route(re.compile(r"/campaigns/red-reef(\?.*)?$"), longer)
    _in_the_campaign(page, server)
    log = page.locator(".log")
    left = "e => e.scrollHeight - e.scrollTop - e.clientHeight"
    for size in ("0.5rem", "2rem", "1rem"):  # shorter first, which moves the text by itself
        page.evaluate("size => document.body.style.setProperty('font-size', size)", size)
        page.wait_for_timeout(200)
        assert log.evaluate(left) <= 1  # turn 1 is short, so all of it shows
    log.evaluate("e => e.scrollTo(0, 0)")  # someone who reads further up is left alone
    page.wait_for_timeout(100)
    log.dispatch_event("click")
    page.evaluate("document.body.style.setProperty('font-size', '1.5rem')")
    page.wait_for_timeout(200)
    assert log.evaluate("e => e.scrollTop") == 0

"""The main play path in a real browser, with the fake models (issue #567).

Skipped unless Playwright and a Chromium are installed (``pip install -e ".[dev,browser]"``
then ``playwright install chromium``), so a plain ``pytest`` stays fast. CI runs it on every
pull request at a desktop and a phone size. ``AIGM_CHROMIUM`` may name a Chromium binary.
``AIGM_SCREENSHOTS`` names a folder for the screenshots (CI uploads them).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
uvicorn = pytest.importorskip("uvicorn")

from charted import sail_in_sight, sailing_saltreach  # noqa: E402
from fights3d import sea_fight  # noqa: E402

from aigm.session import CampaignSession, campaign, fake_providers  # noqa: E402
from aigm.web import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "browser-check-password"
SIZES = {"desktop": (1440, 900), "phone": (390, 844)}
# The repo's own made-up setting, with a start that places one foe and the sample map.
AMBUSH = """
[[starts]]
id = "cutpurse_ambush"
title = "A cutpurse on the road"
situation = "A cutpurse steps out from behind an oak, knife drawn, and demands your purse."
place = "forest_road"
pace = "action"
foes = [{ kind = "footpad", count = 1, name = "Cutpurse" }]
"""
# A weak foe of the test's own, so the seeded fight always ends with Wren standing.
FOOTPAD = """
[foes.footpad]
creature = "humanoid"
hp = 3
skills = { Blades = 4, Evading = 4, Sneaking = 4 }
weapon = "Club"
armor = "Leather"
aim = "rob"
"""
FOE = "cutpurse_ambush_foe_1"
SEED = int(os.environ.get("AIGM_BROWSER_SEED", "7"))


def _data(folder: Path) -> Path:
    rules = folder / "rules" / "sample"
    shutil.copytree(ROOT / "playtests" / "rules" / "sample", rules)
    (rules / "rules.toml").write_text((rules / "rules.toml").read_text() + FOOTPAD)
    setting = folder / "settings" / "forest-road"
    shutil.copytree(ROOT / "playtests" / "settings" / "forest-road", setting)
    shutil.copy(ROOT / "playtests" / "settings" / "brackenreach" / "map.png", setting)
    text = (setting / "setting.toml").read_text()
    text = text.replace('start = "forest_road"', 'start = "forest_road"\npicture = "map.png"')
    (setting / "setting.toml").write_text(text + AMBUSH)
    sailing_saltreach(folder / "settings" / "saltreach")
    manifest = folder / "settings" / "saltreach" / "setting.toml"
    port = 'id = "gullhaven"\n'  # it has barley cheap (D-352)
    manifest.write_text(
        manifest.read_text().replace(port, port + "market = { prices = { Barley = 75 } }\n", 1)
    )
    shutil.copytree(ROOT / "playtests" / "rules" / "d20_dr-sample", folder / "rules" / "sea")
    for size in SIZES:
        sea_fight(folder, f"broadsides-{size}", foes=2)
        sea_fight(folder, f"prize-{size}", peace=True, boarded="gull", broken=True, crew=4)
    return folder


@contextmanager
def serving(folder: Path) -> Iterator[str]:
    """The web app on ``folder`` as its data directory, and its address."""
    # A fixed campaign seed, so every run plays the same fight (golden rule 3).
    patch = pytest.MonkeyPatch()
    patch.setattr(campaign.secrets, "randbits", lambda _bits: SEED)
    saved = dict(os.environ)
    os.environ.update(
        AIGM_PASSWORD=PASSWORD,
        AIGM_SECRET_KEY="browser-check-key",
        AIGM_DATA_DIR=str(folder),
        AIGM_CONFIG=str(folder / "aigm.toml"),
    )
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = uvicorn.Config(
        create_app(providers_factory=fake_providers),
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )
    running = uvicorn.Server(config)
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    for _ in range(100):
        if running.started:
            break
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        running.should_exit = True
        thread.join(5)
        os.environ.clear()
        os.environ.update(saved)
        patch.undo()


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    with serving(_data(tmp_path_factory.mktemp("browser"))) as address:
        yield address


@pytest.fixture(scope="module")
def browser() -> Iterator[object]:
    with sync_api.sync_playwright() as play:
        exe = os.environ.get("AIGM_CHROMIUM") or None
        try:
            chromium = play.chromium.launch(executable_path=exe)
        except Exception as exc:  # no browser installed: a plain local run
            pytest.skip(f"no Chromium for the browser check: {exc}".splitlines()[0])
        yield chromium
        chromium.close()


class Watch:
    """Fails the run on a server error, a missing file, a console error or a script error.

    The browser's own guess at ``/favicon.ico`` is left out: the app has no icon yet.
    """

    def __init__(self, page: object) -> None:
        self.problems: list[str] = []
        page.on("console", self._console)
        page.on("pageerror", lambda e: self.problems.append(f"page error: {e}"))
        page.on(
            "response",
            lambda r: (
                r.status in (404, *range(500, 600)) and self.problems.append(f"{r.status} {r.url}")
            ),
        )

    def _console(self, message: object) -> None:
        where = message.location.get("url", "")
        if message.type == "error" and not where.endswith("/favicon.ico"):
            self.problems.append(f"{message.text} ({where})")


def _shot(page: object, size: str, name: str) -> None:
    folder = os.environ.get("AIGM_SCREENSHOTS")
    if folder:
        Path(folder).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(folder) / f"{size}-{name}.png"), full_page=True)


def _foe_hp(page: object) -> str:
    plate = page.locator(".name-plate.foe").first
    return plate.locator(".cast-health span").first.text_content()


def _read_on(page: object) -> None:
    """Close the roll card (D-155) when a sent turn opened it, and wait while the GM tells
    a fight's round by itself (D-253)."""
    if page.locator("#roll-show[open]").count():
        page.keyboard.press("Escape")
    page.wait_for_function("!document.querySelector('#tell')")
    page.wait_for_load_state()


def _settle(page: object) -> None:
    """Go on from a waiting roll (Continue, or the choice in its place) until none waits."""
    _read_on(page)
    for _ in range(10):
        if not page.locator("#waiting").count():
            return
        page.locator("#waiting [data-go-on]").click()
        page.wait_for_load_state()
        _read_on(page)
    raise AssertionError("a roll kept waiting")


def _attack(page: object) -> bool:
    """Attack the foe, or end Wren's turn when the action is spent; False outside a fight."""
    folded = page.locator("details.fight-panel:not([open]) > summary")
    if folded.count():  # a phone folds the panel after each result (#451)
        folded.click()
    pick = page.locator(".fight-actions details.fight-pick:has(summary:text-is('Attack'))")
    attack = page.locator(".fight-actions form:has(input[name=button][value=attack]) button")
    done = page.locator(".fight-actions button", has_text=re.compile("^End my turn$"))
    if pick.count():
        pick.locator("summary").click()
        pick.locator("button").first.click()
    elif attack.count():
        attack.click()
    elif done.count():
        done.click()
    else:
        return False
    page.wait_for_load_state()
    _read_on(page)
    return True


def _beat_the_foe(page: object) -> None:
    """Type an attack to start the fight, then use the fight buttons until the foe is down."""
    for _ in range(30):
        standing = page.locator(".name-plate.foe .cast-health:not(.down)")
        if not standing.count():
            return
        if not _attack(page):
            page.fill("#action", f'{{"kind":"attack","params":{{"target":"{FOE}"}}}}')
            page.locator("#action").press("Enter")
            page.wait_for_load_state()
            _read_on(page)
        _settle(page)
    raise AssertionError("the foe never went down")


@pytest.mark.parametrize("size", list(SIZES))
def test_the_main_play_path(server: str, browser: object, size: str) -> None:
    width, height = SIZES[size]
    page = browser.new_page(viewport={"width": width, "height": height})
    watch = Watch(page)
    expect = sync_api.expect

    # Log in and make a campaign with the setting's ambush start.
    page.goto(f"{server}/login")
    page.fill("input[name=password]", PASSWORD)
    page.locator("form button[type=submit]").click()
    page.fill("#name", f"check-{size}")
    page.select_option("#ruleset", "d20:sample")  # one Rules list: ruleset and pack (D-166)
    page.select_option("#setting", "forest-road")
    page.select_option("#start", "cutpurse_ambush")
    # The step-by-step tick sits right by its words, not stretched across the form (#449).
    tick = page.locator(".check-label input").bounding_box()
    words = page.locator(".check-label").bounding_box()
    assert tick["width"] < 40 and tick["x"] - words["x"] < 8
    page.locator("form:has(#name) button[type=submit]").click()

    # 1. The creator: one pick by hand, Roll the rest, then the name is typed here (D-174).
    page.locator("button.option").first.click()
    page.wait_for_load_state()
    page.locator("button[name=action][value=roll_rest]").first.click()
    page.wait_for_load_state()
    page.goto(page.url.split("?")[0].split("#")[0] + "?step=name")
    page.fill("#own-name", "Wren")
    page.locator("form.free-text:has(#own-name) button").click()
    page.wait_for_load_state()
    expect(page).to_have_title(re.compile("^Make Wren"))
    page.locator("button[name=action][value=finish]").first.click()
    page.wait_for_load_state()

    # 2. The play page: the party, the foe and the story.
    expect(page.locator(".name-plate.in-party")).to_have_count(1)
    expect(page.locator(".name-plate.foe")).to_have_count(1)
    if size == "desktop":
        expect(page.locator(".name-plate.foe .cast-health")).to_be_visible()
    else:  # A phone's rail shows only the party; foes are in the fight panel and People.
        expect(page.locator(".name-plate.foe")).to_be_hidden()
        expect(page.locator(".name-plate.in-party strong")).to_be_visible()
        expect(page.locator(".place-line")).to_be_visible()
        # The time and place open the story, under the party cards and above the place's
        # description; each card shows HP, then WP.
        rail, line, about = (
            page.locator(css).bounding_box()
            for css in (".scene-rail", ".place-line", ".place-description")
        )
        assert rail["y"] + rail["height"] <= line["y"] < about["y"]
        bars = page.locator(".name-plate.in-party .cast-health meter:visible")
        expect(bars).to_have_count(2)  # Load and any later bar stay on the sheet.
        assert bars.nth(1).bounding_box()["y"] > bars.nth(0).bounding_box()["y"]
        assert page.locator(".masthead-inner").bounding_box()["height"] <= 60
        page.locator(".settings summary").click()
        expect(page.get_by_role("link", name="All campaigns")).to_be_visible()
        page.locator(".settings summary").click()
    # One hero, so nobody to pick between: the portrait is not a button.
    expect(page.locator("[data-acts]")).to_have_count(0)
    expect(page.locator(".play-scroll")).to_contain_text("cutpurse")
    _shot(page, size, "1-start")

    # 3. The roll card (D-155): a sent attack opens it, a click on the dice lands them at
    # once, Read on closes it, and a plain reload does not open it again.
    page.fill("#action", f'{{"kind":"attack","params":{{"target":"{FOE}"}}}}')
    page.locator("#action").press("Enter")
    page.wait_for_load_state()
    card = page.locator("#roll-show")
    expect(card).to_be_visible()
    expect(card.locator(".roll-badge")).to_be_hidden()
    if size == "desktop":  # the dice hold the focus, so Enter stops them too
        expect(card.locator(".roll-stage")).to_be_focused()
        page.keyboard.press("Enter")
    else:
        card.locator(".roll-stage").click()
    expect(card.locator(".roll-badge")).to_have_text(re.compile("Hit|Miss|Stopped", re.I))
    expect(card.locator(".roll-stage")).to_be_disabled()
    _shot(page, size, "2-roll-card")
    card.locator("button", has_text="Read on").click()
    expect(card).to_be_hidden()
    expect(page.locator("#latest-turn")).to_be_focused()
    page.reload()
    expect(card).to_be_hidden()
    _settle(page)

    # A fight: attack until the foe is down, answering any waiting roll.
    _beat_the_foe(page)
    # The fight's last presses were told in one passage, with no button pressed (D-253).
    fold = page.locator("#latest-turn details.told-steps")
    expect(fold.locator("summary")).to_have_text(re.compile(r"Step by step \(\d+\)"))
    expect(page).to_have_url(re.compile(r"\?told=\d+#latest-turn$"))
    _shot(page, size, "2-fight")
    hp_after = _foe_hp(page) if page.locator(".name-plate.foe").count() else None

    # 4. Undo the last turn: the foe's HP comes back. A phone has it in the settings menu.
    if size == "phone":
        expect(page.locator(".single-play > details.undo-turn")).to_be_hidden()
        page.locator(".settings > summary").click()
    undo = page.locator("details.undo-turn:visible")
    undo.locator("summary").click()
    undo.locator("button[type=submit]").click()
    page.wait_for_load_state()
    _settle(page)
    expect(page.locator(".name-plate.foe")).to_have_count(1)
    assert _foe_hp(page) != hp_after
    _shot(page, size, "3-undone")

    # 5. The drawers and tabs.
    # Dice sits in the tool row by the text box on every screen (D-190).
    page.locator("#composer button.dice-open").click()
    expect(page.locator("#dice-panel")).to_be_visible()
    page.keyboard.press("Escape")
    page.locator(".campaign-tabs a[data-open-sheet]").click()  # Sheet is a tab (D-175)
    expect(page.locator("#character-sheet")).to_be_visible()
    expect(page.locator("#character-sheet")).to_contain_text("Wren")
    page.keyboard.press("Escape")
    for tab in ("Map",):  # People and Story are in the settings menu (D-175)
        page.locator(".campaign-tabs a", has_text=tab).click()
        page.wait_for_load_state()
        expect(page.locator(".campaign-tabs a[aria-current=page]")).to_have_text(tab)
        _shot(page, size, f"4-{tab.lower()}")
    page.locator(".campaign-tabs a", has_text="Play").click()

    # 6. A journey once the fight is over.
    _beat_the_foe(page)
    trip = (
        '{"kind":"travel","params":{"to":"beech_hollow","km":5,"reason":"near","terrain":"road"}}'
    )
    page.fill("#action", trip)
    page.locator("#action").press("Enter")
    page.wait_for_load_state()
    _settle(page)
    expect(page.locator(".scene-overview h1")).to_contain_text("Beech Hollow")
    _shot(page, size, "5-journey")

    assert watch.problems == []
    page.close()


def _add_job(path: Path) -> None:
    """Give the campaign's starting state an offered job, as a turn would."""
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["osk"] = {"kind": "character", "name": "Osk"}
        state["entities"]["job_1"] = {
            "kind": "job",
            "giver": "osk",
            "asked": "Find my goat.",
            "goal": "Bring the goat home",
            "steps": [{"text": "Find the goat", "done_when": "it is found", "done": False}],
            "reward": "cheese",
            "status": "offered",
        }
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))


@pytest.mark.parametrize("size", list(SIZES))
def test_a_new_job_shows_on_the_jobs_button(server: str, browser: object, size: str) -> None:
    """Issue #658: the first job of a campaign shows a count until Jobs is opened."""
    width, height = SIZES[size]
    page = browser.new_page(viewport={"width": width, "height": height})
    watch = Watch(page)
    expect = sync_api.expect
    page.goto(f"{server}/login")
    page.fill("input[name=password]", PASSWORD)
    page.locator("form button[type=submit]").click()
    page.fill("#name", f"news-{size}")
    page.select_option("#ruleset", "simple_d6")
    page.locator("form:has(#name) button[type=submit]").click()
    page.wait_for_load_state()
    expect(page.locator("#open-jobs")).to_have_count(0)

    _add_job(Path(os.environ["AIGM_DATA_DIR"]) / f"news-{size}.sqlite3")
    page.reload()
    expect(page.locator("#jobs-news")).to_have_text("1")
    expect(page.locator("#open-jobs")).to_have_attribute("aria-label", "Jobs, 1 new")
    _shot(page, size, "6-new-job")
    page.locator("#open-jobs").click()
    expect(page.locator("#jobs [data-news-tag]")).to_be_visible()
    expect(page.locator("#jobs-news")).to_be_hidden()
    page.keyboard.press("Escape")

    page.reload()
    expect(page.locator("#open-jobs")).to_be_visible()
    expect(page.locator("#jobs-news")).to_be_hidden()
    assert watch.problems == []
    page.close()


@pytest.mark.parametrize("size", list(SIZES))
def test_buying_cargo_slot_by_slot(server: str, browser: object, size: str) -> None:
    """The list a slot was bought from is open again when the drawer comes back (D-355)."""
    path = Path(os.environ["AIGM_DATA_DIR"]) / f"trade-{size}.sqlite3"
    CampaignSession.create(
        path,
        "d20_dr",
        "Ann",
        providers_factory=fake_providers,
        setting_id="saltreach",
        rules_pack="sea",
        data_dir=path.parent,
        start="own_ship",
    )
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        for entity in state["entities"].values():
            if entity.get("own_ship"):
                entity["coins"] = {"silver": 500}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    game = CampaignSession.open(path, providers_factory=fake_providers, data_dir=path.parent)
    game.play_turn("I look around.")
    width, height = SIZES[size]
    page = browser.new_page(viewport={"width": width, "height": height})
    watch = Watch(page)
    expect = sync_api.expect
    page.goto(f"{server}/login")
    page.fill("input[name=password]", PASSWORD)
    page.locator("form button[type=submit]").click()
    page.goto(f"{server}/campaigns/trade-{size}")
    page.locator("#open-rest").click()
    page.locator("#rest summary", has_text="Buy").click()
    goods = page.locator("#rest .fight-targets button", has_text="Barley")
    expect(goods).to_contain_text("30 silver · cheap")
    goods.click()
    expect(page.locator("#done")).to_contain_text("Barley, 1 slot")
    expect(page.locator("#done")).to_be_focused()
    expect(goods).to_be_visible()  # with no second press on "Buy"
    expect(goods).to_contain_text("40 silver")
    _shot(page, size, "9-buy")
    goods.click()
    expect(page.locator("#done")).to_contain_text("Paid 40 silver")
    page.evaluate("sessionStorage.setItem(`pick ${location.pathname}`, 'port:buy')")
    page.reload()  # a press that the GM told, so the drawer never came back
    assert page.evaluate("sessionStorage.getItem(`pick ${location.pathname}`)") is None
    page.locator("#open-rest").click()
    expect(goods).to_be_hidden()
    page.close()
    assert not watch.problems


@pytest.mark.parametrize("size", list(SIZES))
def test_closing_in_on_a_ship_in_sight(server: str, browser: object, size: str) -> None:
    """Pick a ship in the list or on the map, close in on it, and the GM tells it (D-248)."""
    sail_in_sight(Path(os.environ["AIGM_DATA_DIR"]), f"chase-{size}")
    width, height = SIZES[size]
    page = browser.new_page(viewport={"width": width, "height": height})
    watch = Watch(page)
    expect = sync_api.expect
    page.goto(f"{server}/login")
    page.fill("input[name=password]", PASSWORD)
    page.locator("form button[type=submit]").click()
    page.goto(f"{server}/campaigns/chase-{size}/map")
    main, plan, chip = (page.locator(css) for css in (".sea-main", ".sea-plan", ".sea-other"))
    expect(page.locator(".sea-sighted legend")).to_have_text("In sight (1)")
    expect(chip).to_have_text("1")
    expect(chip).to_be_in_viewport()
    pick = page.locator(".sea-sighted input")
    pick.focus()
    pick.press("Space")
    expect(plan).to_contain_text("Closing in on Cog: ")
    pick.press("Enter")  # a pick is no order to sail
    expect(main).to_have_text("Set sail")
    page.locator("[data-sea-clear]").click()
    expect(pick).not_to_be_checked()
    chip.click()
    expect(pick).to_be_checked()
    expect(plan).to_contain_text(" · alongside Day ")
    _shot(page, size, "8-chase")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator(".sea-main").click()
    expect(page.locator(".sea-news")).to_have_text("Closing in on Cog")
    page.wait_for_timeout(300)
    main.click()
    expect(main).to_have_text("Sail on")
    expect(pick).to_be_checked()
    main.click()
    page.locator(".sea-speed label", has_text="Fast").click()
    page.wait_for_url("**#latest-turn", timeout=20_000)
    page.close()
    assert not watch.problems


@pytest.mark.parametrize("size", list(SIZES))
def test_sailing_on_the_map(server: str, browser: object, size: str) -> None:
    """Plot, set sail, pause, sail on, leave mid-voyage and arrive (D-238)."""
    data = Path(os.environ["AIGM_DATA_DIR"])
    CampaignSession.create(
        data / f"plot-{size}.sqlite3",
        "d20_dr",
        "Ann",
        SEED,
        providers_factory=fake_providers,
        setting_id="saltreach",
        rules_pack="sea",
        data_dir=data,
        start="own_ship",
    )
    width, height = SIZES[size]
    phone = {"has_touch": True, "is_mobile": True} if size == "phone" else {}
    page = browser.new_page(viewport={"width": width, "height": height}, **phone)
    if size == "desktop":  # sailing works in a browser that blocks storage
        page.add_init_script(
            "Object.defineProperty(window, 'localStorage',"
            " { get() { throw new DOMException('blocked', 'SecurityError'); } });"
        )
    watch = Watch(page)
    expect = sync_api.expect
    page.goto(f"{server}/login")
    page.fill("input[name=password]", PASSWORD)
    page.locator("form button[type=submit]").click()
    page.goto(f"{server}/campaigns/plot-{size}/map")
    main, plan, news = (page.locator(css) for css in (".sea-main", ".sea-plan", ".sea-news"))
    expect(page.locator(".sea-where")).to_have_text("In port at Gullhaven · Day 1, morning")
    expect(main).to_be_hidden()

    if size == "phone":  # zoomed in on the ship; fingers drag and zoom, and plot nothing
        layer, box = page.locator(".sea-layer"), page.locator(".map-picture").bounding_box()
        look = "e => [new DOMMatrix(getComputedStyle(e).transform)].map(m => [m.a, m.e, m.f])[0]"
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        zoom, left, top = layer.evaluate(look)
        assert zoom == 3 and left < 0
        fingers = page.context.new_cdp_session(page)

        def touch(kind: str, *points: tuple[float, float]) -> None:
            places = [{"x": a, "y": b, "id": i} for i, (a, b) in enumerate(points)]
            fingers.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": places})

        touch("touchStart", (x, y))
        for step in range(1, 5):
            touch("touchMove", (x - 10 * step, y + 5 * step))
        touch("touchEnd")
        assert layer.evaluate(look) == pytest.approx([3, left - 40, top + 20], abs=1)
        touch("touchStart", (x - 20, y))
        touch("touchStart", (x - 20, y), (x + 20, y))
        touch("touchMove", (x - 30, y), (x + 30, y))
        touch("touchEnd")
        assert layer.evaluate(look)[0] == pytest.approx(4.5)
        assert page.evaluate("scrollY") == 0
        page.locator("[data-zoom=whole]").tap()
        expect(plan).to_be_empty()
        page.touchscreen.tap(x, box["y"] + box["height"] * 0.85)
        expect(plan).to_contain_text("Course to open water: ")
        page.locator("[data-sea-clear]").tap()

    # A dot drawn later that covers this one doesn't take its click (#865).
    page.evaluate(
        "() => { const dot = document.querySelector('.map-dot[href$=thorn_landing]');"
        " const over = dot.cloneNode(); over.hash = '#map-place-thornkey';"
        " over.style.marginLeft = '12px'; over.id = 'over'; dot.parentElement.append(over); }"
    )
    middle = page.locator('.map-dot[href="#map-place-thorn_landing"]').bounding_box()
    page.mouse.click(middle["x"] + middle["width"] / 2, middle["y"] + middle["height"] / 2)
    page.evaluate("document.getElementById('over').remove()")
    expect(plan).to_contain_text("Course for Thorn Landing: ")
    expect(plan).to_contain_text("miles, 26 hours · arrives")
    expect(main).to_be_in_viewport()
    straight = plan.text_content()
    if size == "desktop":  # by way of a point on the water; a drag moves the map instead
        box = page.locator(".map-picture").bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] * 0.85
        page.mouse.click(x, y)
        expect(plan).not_to_have_text(straight)
        expect(page.locator(".sea-point")).to_have_count(1)
        page.mouse.move(x, y)
        page.mouse.wheel(0, -300)
        page.mouse.down()
        page.mouse.move(x - 90, y - 90, steps=4)
        page.mouse.up()
        expect(page.locator(".sea-point")).to_have_count(1)
        page.locator("[data-zoom=whole]").click()
        page.locator("[data-sea-undo]").click()
        expect(plan).to_have_text(straight)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    _shot(page, size, "7-course")

    # Someone is in the scene who doesn't travel with the party: the player says who comes.
    expect(main).to_have_text("Leave them and set sail")
    page.locator(".sea-others label", has_text="Marra Quill").click()
    expect(main).to_have_text("Set sail")

    # Set sail and Clear course in one breath: the voyage keeps the course it was sent with.
    page.evaluate(
        "() => { document.querySelector('.sea-main').click();"
        " document.querySelector('[data-sea-clear]').click(); }"
    )
    main.focus()  # the same button pauses and sails on, so focus stays on it
    expect(main).to_have_text("Pause")
    page.wait_for_timeout(500)
    main.press("Enter")
    expect(main).to_have_text("Sail on")
    expect(main).to_be_focused()
    expect(news).to_contain_text("The Gull sails ")
    expect(news).to_contain_text("Marra Quill sailed along.")
    expect(page.locator(".sea-others")).to_be_hidden()
    paused = page.locator(".sea-where").text_content()
    page.reload()
    expect(page.locator(".sea-where")).to_have_text(paused)
    main.click()
    page.wait_for_timeout(300)
    page.locator(".campaign-tabs a", has_text="Play").click()  # leaving saves the ship's place
    page.wait_for_url(f"**/campaigns/plot-{size}")
    expect(page.locator(".sailed summary")).to_have_text("Earlier at sea (1)")
    expect(page.locator(".drop-cap")).to_have_count(0)  # its words are out of date (D-295)
    page.locator(".course-note a").click()

    for _ in range(5):  # a meeting on the way leads through the story, then on
        page.wait_for_load_state()
        main.click()
        page.locator(".sea-speed label", has_text="Fast").click()
        page.wait_for_url("**#latest-turn", timeout=20_000)  # the GM tells it with no button
        told = page.locator("#latest-turn")
        expect(told).to_contain_text("(At sea) ")  # the fake GM repeats what it was sent
        expect(told.locator("blockquote")).to_have_count(0)  # the player said nothing
        if "The ship has reached Thorn Landing." in told.text_content():
            break
        page.goto(f"{server}/campaigns/plot-{size}/map")
    else:
        raise AssertionError("the ship never arrived")
    _shot(page, size, "8-arrived")
    assert watch.problems == []
    page.close()


@pytest.mark.parametrize("size", list(SIZES))
def test_the_inventory_page(server: str, browser: object, size: str) -> None:
    """Choose, wear, undo, drag and drop some of a stack without leaving the page (D-250)."""
    data = Path(os.environ["AIGM_DATA_DIR"])
    session = CampaignSession.create(
        data / f"gear-{size}.sqlite3",
        "d20_dr",
        "Ann",
        SEED,
        providers_factory=fake_providers,
        setting_id="saltreach",
        rules_pack="sea",
        data_dir=data,
        start="own_ship",
        more_names=["Bo"],
    )
    with session._open() as store:
        session._state.entities["pc2"].attrs["items"] = {"lantern": 1}
        hero = session._state.entities["player"].attrs
        hero.update(weapon="Club", armor_item=None, armor=0, hat=None)
        hero["items"] = {"Spear": 1, "Ring vest": 1, "Iron cap": 1, "ration": 3}
        store.replace_initial_state(session._state)
    width, height = SIZES[size]
    page = browser.new_page(viewport={"width": width, "height": height})
    watch = Watch(page)
    expect = sync_api.expect
    page.goto(f"{server}/login")
    page.fill("input[name=password]", PASSWORD)
    page.locator("form button[type=submit]").click()
    page.goto(f"{server}/campaigns/gear-{size}/inventory")
    chosen, said = page.locator(".regard:not([hidden]) h2"), page.locator(".said p")
    main = page.locator(".regard:not([hidden]) [data-main]")
    expect(chosen).to_have_text("Club")
    page.locator('a.thing[data-key="Spear"]').click()
    expect(chosen).to_have_text("Spear")
    main.click()
    expect(said).to_have_text("Spear in hand. Club put away.")
    expect(page.locator('a.thing[data-key="hand"]')).to_have_attribute("aria-current", "true")
    assert page.locator('.figure img[src*="held-pike"]').count() == 1
    _shot(page, size, "inventory")
    page.locator(".said button").click()
    expect(said).to_have_text("Undone.")
    expect(page.locator('a.thing[data-key="Spear"]')).to_be_visible()
    if size == "desktop":
        page.locator('a.thing[data-key="Ring vest"]').drag_to(page.locator(".figure"))
        expect(said).to_have_text("Ring vest on.")
        page.locator('a.thing[data-key="Iron cap"]').click()
        page.keyboard.press("Enter")  # the chosen thing's main move
        expect(said).to_have_text("Iron cap on.")
    page.locator('a.thing[data-key="ration"]').click()
    page.locator(".regard:not([hidden]) input[type=number]").fill("2")
    page.locator('.regard:not([hidden]) button:has-text("Drop")').click()
    expect(said).to_have_text("Dropped: 2 ration.")
    expect(chosen).to_have_text("Ration")
    assert page.evaluate(
        "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
    )
    main.click()  # a thing the rules have no button for is used in the story
    expect(page.locator("textarea[name=action]")).to_have_value("I use the ration ")
    page.goto(f"{server}/campaigns/gear-{size}/inventory?hero=pc2&item=lantern")
    main.click()  # and by the hero who carries it
    expect(page.locator("textarea[name=action]")).to_have_value("I use the lantern ")
    expect(page.locator("#actor")).to_have_value("pc2")
    expect(page.locator("#acts-note")).to_have_text("Bo acts")
    assert watch.problems == []
    page.close()


@pytest.mark.parametrize("size", SIZES)
def test_the_binnacle_while_exploring(server: str, browser: object, size: str) -> None:
    """Play a turn, fold the story and open a drawer (D-354)."""
    data = Path(os.environ["AIGM_DATA_DIR"])
    CampaignSession.create(
        data / f"binnacle-{size}.sqlite3",
        "d20_dr",
        "Ann",
        SEED,
        providers_factory=fake_providers,
        setting_id="saltreach",
        rules_pack="sea",
        data_dir=data,
        start="own_ship",
        more_names=["Bo"],
    )
    width, height = SIZES[size]
    page = browser.new_page(viewport={"width": width, "height": height})
    watch = Watch(page)
    expect = sync_api.expect
    page.goto(f"{server}/login")
    page.fill("input[name=password]", PASSWORD)
    page.locator("form button[type=submit]").click()
    page.goto(f"{server}/campaigns/binnacle-{size}")
    expect(page.locator("html")).to_have_attribute("data-look", "binnacle")
    expect(page.locator(".party-hero")).to_have_count(2)
    page.fill("textarea[name=action]", "I look for a boat.")
    page.keyboard.press("Enter")
    newest = page.locator("#latest-turn")
    expect(newest).to_contain_text("I look for a boat.", timeout=20_000)
    _read_on(page)
    expect(newest).to_be_in_viewport()
    # A hero's portrait picks who acts, and the note names them.
    page.locator(".party-hero button").last.click()
    expect(page.locator("#acts-note")).to_have_text("Bo acts")
    _shot(page, size, "binnacle")
    if size == "desktop":
        page.locator("#pane-fold").click()
        expect(newest).not_to_be_visible()
        expect(page.locator("#pane-last")).to_be_visible()
        expect(page.locator("textarea[name=action]")).to_be_visible()
        path = data / f"binnacle-{size}.sqlite3"
        session = CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)
        session.press_turn("port:crew", "land", None)
        page.reload()  # it stays folded in this browser, and a result without a test shows too
        expect(page.locator("#pane-last")).to_contain_text("Ashore ")
        page.locator("#pane-fold").click()
        expect(newest).to_be_in_viewport()
    page.locator(".tool-plate[data-open-sheet]").first.click()
    expect(page.locator("#character-sheet")).to_be_visible()
    page.keyboard.press("Escape")
    page.locator(".settings > summary").click()
    page.locator(".settings #open-help").click()  # a drawer from the menu shuts the menu
    expect(page.locator("#help")).to_be_visible()
    expect(page.locator(".settings")).not_to_have_attribute("open", "")
    page.keyboard.press("Escape")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not watch.problems
    page.close()


@pytest.mark.parametrize("size", list(SIZES))
def test_a_sea_fight_on_the_binnacle(server: str, browser: object, size: str) -> None:
    """The picture frames the ships clear of what lies over it, a line shows what a press aims
    at, and the ships sail to where a round took them (D-295, D-354)."""
    from playwright.sync_api import expect

    width, height = SIZES[size]
    page = browser.new_page(viewport={"width": width, "height": height})
    watch = Watch(page)
    page.goto(f"{server}/login")
    page.fill("input[name=password]", PASSWORD)
    page.locator("button[type=submit]").first.click()
    page.goto(f"{server}/campaigns/broadsides-{size}")
    world = page.locator(".world-sea").bounding_box()
    for ship in page.locator(".ship .s-ring").all():
        box = ship.bounding_box()
        assert world["x"] < box["x"] and box["x"] + box["width"] < world["x"] + world["width"]
        assert (
            world["y"] + 60 < box["y"] and box["y"] + box["height"] < world["y"] + world["height"]
        )
    note, foot = page.locator(".sea-note"), page.locator(".world-foot").bounding_box()
    expect(note).to_be_visible()  # the wind decides how far a ship can sail
    assert note.bounding_box()["y"] + note.bounding_box()["height"] < foot["y"]
    aim = page.locator(".s-aim")
    assert not aim.is_visible()
    page.locator(".act-plate", has_text="Broadside").click()
    page.locator(".f3-pick[open] button", has_text="The Heron").focus()
    assert aim.is_visible() and page.locator(".aimed").get_attribute("data-ship") == "heron"
    _shot(page, size, "sea-fight")

    page.locator(".turn-order li", has_text="The Raven").hover()  # a finger's tap does the same
    label = ".edge-told" if size == "phone" else ".turn-order li:hover .edge-name"
    expect(page.locator(label)).to_contain_text("hull, ")
    expect(page.locator(label)).to_be_visible()

    lies = page.locator(".ours").get_attribute("data-at")
    page.locator(".f3-pick[open] button", has_text="The Heron").click()
    page.wait_for_url("**#latest-turn")
    _settle(page)
    went = page.locator(".ours").get_attribute("data-at")
    assert went != lies
    x, y, _ = went.split()
    page.wait_for_function(
        "(there) => document.querySelector('.ours').getAttribute('transform') === there",
        arg=f"translate({float(x):g} {float(y):g})",
    )
    _shot(page, size, "sea-fight-after")
    assert not watch.problems
    page.close()


@pytest.mark.parametrize("size", list(SIZES))
def test_a_prize_waits_on_a_card(server: str, browser: object, size: str) -> None:
    """A choice opens in the place of the others, Escape takes it back, and what can't be done
    says why (D-255, D-354)."""
    from playwright.sync_api import expect

    width, height = SIZES[size]
    page = browser.new_page(viewport={"width": width, "height": height})
    watch = Watch(page)
    page.goto(f"{server}/login")
    page.fill("input[name=password]", PASSWORD)
    page.locator("button[type=submit]").first.click()
    page.goto(f"{server}/campaigns/prize-{size}")
    page.fill("#action", "I look her over.")
    page.keyboard.press("Enter")
    card = page.locator(".dock")
    expect(card).to_contain_text("Prize")
    _settle(page)
    capture = card.get_by_role("button", name="Capture crew")
    scuttle = card.locator("summary", has_text="Scuttle")
    scuttle.click()
    expect(card.get_by_role("button", name="Yes, sink The Raven")).to_be_visible()
    expect(capture).to_be_hidden()
    _shot(page, size, "prize-asks")
    page.keyboard.press("Escape")
    expect(capture).to_be_visible()
    expect(scuttle).to_be_focused()
    why = card.get_by_text("Nobody has seen her hold yet")
    expect(why).to_be_hidden()
    card.get_by_role("button", name="Take cargo").hover()
    expect(why).to_be_visible()
    _shot(page, size, "prize")
    capture.click()
    expect(capture).to_have_count(0)
    expect(page.locator("#latest-turn")).to_contain_text("Capture")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not watch.problems
    page.close()

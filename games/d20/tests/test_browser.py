"""The main play path in a real browser, with the fake models (issue #567).

Skipped unless Playwright and a Chromium are installed (``pip install -e ".[dev,browser]"
-e games/d20`` then ``playwright install chromium``), so a plain ``pytest`` stays fast.
CI runs it on every pull request at a desktop and a phone size. ``AIGM_CHROMIUM`` may name a
Chromium binary.
``AIGM_SCREENSHOTS`` names a folder for the screenshots (CI uploads them).

Whatever sends a form or opens a page is wrapped in ``page.expect_navigation()``. A plain
``wait_for_load_state()`` after the click can return while the old page is still there.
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
from contextlib import closing
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
uvicorn = pytest.importorskip("uvicorn")

from aigm.session import campaign, fake_providers  # noqa: E402
from aigm.web import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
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
    return folder


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    folder = _data(tmp_path_factory.mktemp("browser"))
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
    """Close the roll card (D-155) when a sent turn opened it."""
    # The page opens the card in a timer it sets on load; one set now runs after that one.
    page.evaluate("() => new Promise((done) => setTimeout(done))")
    if page.locator("#roll-show[open]").count():
        page.keyboard.press("Escape")


def _settle(page: object) -> None:
    """Go on from a waiting roll (Continue, or the choice in its place) until none waits."""
    _read_on(page)
    for _ in range(10):
        if not page.locator("#waiting").count():
            return
        with page.expect_navigation():
            page.locator("#waiting [data-go-on]").click()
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
        button = pick.locator("button").first
    elif attack.count():
        button = attack
    elif done.count():
        button = done
    else:
        return False
    with page.expect_navigation():
        button.click()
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
            with page.expect_navigation():
                page.locator("#action").press("Enter")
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
    with page.expect_navigation():
        page.locator("button.option").first.click()
    with page.expect_navigation():
        page.locator("button[name=action][value=roll_rest]").first.click()
    page.goto(page.url.split("?")[0].split("#")[0] + "?step=name")
    page.fill("#own-name", "Wren")
    with page.expect_navigation():
        page.locator("form.free-text:has(#own-name) button").click()
    expect(page).to_have_title(re.compile("^Make Wren"))
    with page.expect_navigation():
        page.locator("button[name=action][value=finish]").first.click()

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
    with page.expect_navigation():
        page.locator("#action").press("Enter")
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
    _shot(page, size, "2-fight")
    hp_after = _foe_hp(page) if page.locator(".name-plate.foe").count() else None

    # 4. Undo the last turn: the foe's HP comes back. A phone has it in the settings menu.
    if size == "phone":
        expect(page.locator(".single-play > details.undo-turn")).to_be_hidden()
        page.locator(".settings > summary").click()
    undo = page.locator("details.undo-turn:visible")
    undo.locator("summary").click()
    with page.expect_navigation():
        undo.locator("button[type=submit]").click()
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
        with page.expect_navigation():
            page.locator(".campaign-tabs a", has_text=tab).click()
        expect(page.locator(".campaign-tabs a[aria-current=page]")).to_have_text(tab)
        _shot(page, size, f"4-{tab.lower()}")
    with page.expect_navigation():
        page.locator(".campaign-tabs a", has_text="Play").click()

    # 6. A journey once the fight is over.
    _beat_the_foe(page)
    trip = (
        '{"kind":"travel","params":{"to":"beech_hollow","km":5,"reason":"near","terrain":"road"}}'
    )
    page.fill("#action", trip)
    with page.expect_navigation():
        page.locator("#action").press("Enter")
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
    with page.expect_navigation():
        page.locator("form:has(#name) button[type=submit]").click()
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

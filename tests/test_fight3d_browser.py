"""The 3D fight page in a real browser (D-259, issue #918): a whole fight by clicks and by the
keyboard, with a stand-in that answers for the Godot view, and the built view itself where one
was made (``python fight3d/build.py``). The ``d20_dr`` fights are played on The Binnacle, where
the Play page is the fight (D-354). Skipped as :mod:`test_browser` is."""

from __future__ import annotations

import json
import re
from base64 import b64encode
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fights3d import SHORE, duel, finished_place, stand_in
from serving import PASSWORD, serving
from test_browser import Watch, _shot, browser  # noqa: F401

from aigm.core.board import parse_square
from aigm.session import CampaignSession
from aigm.web import fight3d

BUILT = fight3d.built()
real = pytest.mark.skipif(BUILT is None, reason="the 3D view isn't built: python fight3d/build.py")
READY = "document.querySelector('#fight3d').dataset.state === 'ready'"
IDLE = "!document.querySelector('#fight3d')?.matches('.busy, .acting')"
END = re.compile("^End")

FRAMES = """async () => {
  for (let n = 0; n < 3; n += 1) await new Promise((next) => requestAnimationFrame(next));
}"""


@contextmanager
def _server(folder: Path, build: fight3d.Build | None) -> Iterator[str]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(fight3d, "built", lambda: build)
        with serving(folder) as address:
            yield address


@pytest.fixture(scope="module")
def fights(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    folder = tmp_path_factory.mktemp("fights")
    for ruleset in ("d20", "d20_dr"):
        duel(folder, f"{ruleset}-short", ruleset, hp=1)
        duel(folder, f"{ruleset}-long", ruleset, foes=3, hp=40)
        duel(folder, f"{ruleset}-phone", ruleset, foes=3, hp=40)
    duel(folder, "d20-tap", "d20", foes=3, hp=40)
    duel(folder, "d20-foes-first", "d20", foes=3, hp=40)
    duel(folder, "d20_dr-tell", "d20_dr", hp=40)
    duel(folder, "d20_dr-words", "d20_dr", foes=3, hp=40)
    duel(folder, "d20_dr-luck", "d20_dr", foes=3, hp=40, luck=2)
    duel(folder, "d20_dr-crowd", "d20_dr", foes=11, hp=40)
    duel(folder, "d20_dr-pair", "d20_dr", hp=40, mate=True)
    duel(folder, "d20_dr-near", "d20_dr", hp=40, near=True)
    duel(folder, "d20_dr-prize", "d20_dr", hp=1, near=True, aboard=True)
    gun = {"weapon": "Hand cannon", "loaded": ["Hand cannon"], "items": {"shot": 3}}
    duel(folder, "d20_dr-range", "d20_dr", foes=13, hp=40, **gun)
    with _server(folder, fight3d.built(stand_in(folder / "view"))) as address:
        yield address


@pytest.fixture(scope="module")
def real_fights(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """The same with the view as Godot built it."""
    folder = tmp_path_factory.mktemp("real")
    for ruleset in ("d20", "d20_dr"):
        duel(folder, ruleset, ruleset, hp=1)
    duel(folder, "d20-still", "d20", hp=1)
    for ruleset in ("d20", "d20_dr"):
        duel(folder, f"{ruleset}-touch", ruleset, hp=40)
    duel(folder, "d20-place", "d20", hp=40, setting="forest-road")
    finished_place(folder, "forest-road", "forest_road")
    duel(folder, "d20-shore", "d20", hp=40, grid=SHORE)
    with _server(folder, BUILT) as address:
        yield address


@pytest.fixture
def real_page(real_fights: str, browser: object) -> Iterator[object]:  # noqa: F811
    # Few pixels: without a graphics card the frames would come too slowly.
    yield from _logged_in(real_fights, browser, device_scale_factor=0.4)


PHONE = {"viewport": {"width": 390, "height": 664}, "has_touch": True, "is_mobile": True}
SIDEWAYS = {"width": 750, "height": 342}


@pytest.fixture
def real_phone(real_fights: str, browser: object) -> Iterator[object]:  # noqa: F811
    yield from _logged_in(real_fights, browser, device_scale_factor=1, **PHONE)


@pytest.fixture
def phone(fights: str, browser: object) -> Iterator[object]:  # noqa: F811
    yield from _logged_in(fights, browser, **PHONE)


@pytest.fixture
def page(fights: str, browser: object) -> Iterator[object]:  # noqa: F811
    yield from _logged_in(fights, browser)


def _logged_in(address: str, chromium: object, **more: object) -> Iterator[object]:
    size = {"viewport": {"width": 1440, "height": 900}}
    context = chromium.new_context(base_url=address, **size | more)
    page = context.new_page()
    page.set_default_timeout(10_000)
    watch = Watch(page)
    page.problems = watch.problems  # for a test that means to cause one
    page.goto("/login")
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Open").click()
    yield page
    context.close()
    assert watch.problems == []


def _open(page: object, name: str) -> dict:
    page.goto(f"/campaigns/{name}/fight/3d")
    page.wait_for_function(READY)
    page.wait_for_function(IDLE)
    return _fight(page)


def _fight(page: object) -> dict:
    return json.loads(page.locator("#fight-data").text_content())


def _over(page: object) -> bool:
    """The fight has ended: The Binnacle then goes on to the page without one."""
    return not page.locator("#fight3d").count() or _fight(page)["map"] is None


def _click(page: object, **on: str) -> None:
    """What the view says when the player clicks a figure (``who``) or a square."""
    page.evaluate("(on) => window.fightHost.press(JSON.stringify(on))", on)
    page.wait_for_function(IDLE)


def _played(page: object) -> list[str]:
    """Everything the view was asked to act out."""
    return page.evaluate("viewLog.filter(([what]) => what === 'play').flatMap(([, acts]) => acts)")


@pytest.mark.parametrize("ruleset", ["d20", "d20_dr"])
def test_a_fight_is_played_from_start_to_end_by_clicks(page: object, ruleset: str) -> None:
    name = f"{ruleset}-short"
    page.goto(f"/campaigns/{name}")
    if ruleset == "d20":
        page.get_by_role("link", name="Fight in 3D").click()
    page.wait_for_function(READY)
    _click(page, square="B1")
    assert _played(page) == ["move"] and "stands on B1" in page.locator("#f3-said").text_content()
    for _ in range(60):
        if _over(page):
            break
        if page.locator("#waiting").count():
            page.locator("#waiting [data-go-on]").click()
            page.wait_for_function(IDLE)
        elif "orc" in _fight(page)["targets"]:
            _click(page, who="orc")
        else:
            page.get_by_role("button", name=END).click()
            page.wait_for_function(IDLE)
    if ruleset == "d20_dr":
        page.locator(".tool-bar").wait_for()  # exploring again, on the same page
        assert "The GM could not" not in page.locator("#latest-turn").text_content()
        assert page.locator("#latest-turn").is_visible() and not page.locator("#tell").count()
        return
    page.get_by_role("heading", name="The fight is over").wait_for()
    assert "fall" in _played(page)
    _shot(page, "desktop", f"fight3d-{ruleset}-over")
    page.locator(".f3-end").get_by_role("link", name="Back to the story").click()
    assert page.url.endswith(f"/campaigns/{name}")


def test_what_the_mouse_points_at_is_explained(page: object) -> None:
    fight = _open(page, "d20-long")
    page.mouse.move(700, 420)
    tip = page.locator("#f3-tip")
    foe, rows = next(iter(fight["targets"].items()))
    page.evaluate("(who) => fightHost.point(JSON.stringify({ who }))", foe)
    assert f"{rows[0]['chance']}% to hit" in tip.text_content()
    assert all(why in tip.text_content() for why in rows[0]["reasons"])
    way = fight["reach"][0]
    page.evaluate("(square) => fightHost.point(JSON.stringify({ square }))", way["at"])
    assert (
        tip.text_content() == f"{way['at']} · {way['cost']} m{way['left']} m left to move after it"
    )
    page.evaluate("fightHost.point(JSON.stringify({ square: 'B2' }))")
    assert "out of reach" in tip.text_content()
    page.evaluate("fightHost.point('')")
    assert not tip.is_visible()
    turn = fight["turn"]
    _click(page, square="B2")  # a wall: nothing is sent
    assert _fight(page)["turn"] == turn and not _played(page)


def test_the_keyboard_does_what_a_click_does(page: object) -> None:
    _open(page, "d20_dr-long")
    page.keyboard.press("1")  # the pictures of the bar carry their number
    assert page.locator(".f3-pick[open]").get_attribute("data-button") == "attack"
    marked = "viewLog.filter(([what]) => what === 'mark').at(-1)?.[1].targets"
    assert page.wait_for_function(f"{marked}?.length")  # the rings go with the pick
    page.keyboard.press("2")  # one at a time
    assert page.locator(".f3-pick[open]").get_attribute("id") == "f3-walk"
    page.keyboard.press("Escape")
    assert page.locator(".f3-pick[open]").count() == 0
    assert page.evaluate("document.activeElement.matches('#f3-walk > summary')")
    page.keyboard.press("Enter")
    page.locator("#walk-square").select_option("B1")
    # The ring round End turn shows what the way would use.
    way = next(one for one in _fight(page)["reach"] if one["at"] == "B1")
    assert page.locator(".dial-use").get_attribute("stroke-dasharray").split()[0] == str(
        way["cost"]
    )
    _shot(page, "desktop", "binnacle-walk")
    page.get_by_role("button", name="Walk there").press("Enter")
    page.wait_for_function(IDLE)
    assert _played(page) == ["move"]
    assert page.evaluate("document.activeElement.matches('#f3-walk > summary')")


def test_words_typed_in_a_fight_are_played_in_place(page: object) -> None:
    """The page is swapped, not loaded again, and a line half typed outlives a press (D-354)."""
    _open(page, "d20_dr-words")
    line = page.locator("#action")
    line.fill("I shout at them to stop.")
    _click(page, square="B1")
    assert line.input_value() == "I shout at them to stop."
    line.press("Enter")
    page.wait_for_function(IDLE)
    page.locator("#latest-turn", has_text="I shout at them to stop.").wait_for()
    assert line.input_value() == "" and _played(page)[0] == "move"  # the same page as before
    # What the menu takes back is the turn that stands there now.
    page.locator(".settings > summary").click()
    assert page.locator(".settings-undo").is_visible()
    page.get_by_role("button", name="Help").click()
    assert page.locator("#help").is_visible()
    page.keyboard.press("Escape")
    # With the story folded, the line that stays says what a press did.
    page.locator("#pane-fold").click()
    _click(page, square="A1")
    assert page.locator("#pane-last").is_visible()


def test_the_screen_is_quiet_while_the_figures_act(page: object) -> None:
    _open(page, "d20_dr-long")
    page.evaluate("window.slowView = 60000")
    page.get_by_role("button", name=END).click()
    page.get_by_role("button", name="Skip").wait_for()
    page.locator(".action-bar").wait_for(state="hidden")
    acting = page.locator(".turn-order [aria-current=true]")
    assert acting.get_attribute("data-who") != "player"  # whoever moves is lit
    page.keyboard.press("Escape")
    page.wait_for_function(IDLE)
    assert page.locator(".action-bar").is_visible()


def test_a_waiting_roll_comes_before_the_board(page: object) -> None:
    _open(page, "d20_dr-luck")
    for _ in range(20):
        if page.locator("#waiting").count():
            break
        page.locator("#action").fill("Then I run")
        page.get_by_role("button", name=END).click()
        page.wait_for_function(IDLE)
    assert not page.locator(".action-bar").count()
    turn = _fight(page)["turn"]
    _click(page, square="B1")
    page.get_by_text("Answer the waiting roll first.").wait_for()
    assert _fight(page)["turn"] == turn
    while page.locator("#waiting").count():
        page.get_by_role("button", name="Continue").click()
        page.wait_for_function(IDLE)
    assert page.locator("#action").input_value() == "Then I run"  # the roll hid the field


def test_a_folded_story_names_the_blows_that_landed(page: object) -> None:
    _open(page, "d20_dr-crowd")
    page.locator("#pane-fold").click()
    for _ in range(4):
        page.get_by_role("button", name=END).click()
        page.wait_for_function(IDLE)
        last = page.locator(".last-result").inner_text().split("\n")
        rows = page.locator("#latest-turn .attack-row")
        missed = rows.locator(".miss").count()
        landed = rows.count() - missed
        if landed > 1:
            assert re.fullmatch(rf"Wren: \d+ damage from {landed} attacks", last[0])
        if missed:
            assert last[-1].endswith(": miss" if missed == 1 else f"{missed} attacks miss")


def test_a_folded_story_names_the_own_blow_and_the_answer(page: object) -> None:
    _open(page, "d20_dr-near")
    page.locator("#pane-fold").click()
    _click(page, who="orc")
    _die, own, answer = filter(None, page.locator(".last-result").inner_text().split("\n"))
    assert own.startswith("Wren attacks Orc: ")
    assert answer.startswith("Orc → Wren: ")


def test_a_click_finds_its_foe_in_a_long_list(page: object) -> None:
    _open(page, "d20_dr-range")
    foe = list(_fight(page)["targets"])[-1]
    assert page.locator("form.pick-form option").count() > 6
    _click(page, who=foe)
    name = next(one["name"] for one in _fight(page)["figures"] if one["id"] == foe)
    assert f"Wren attacks {name}" in page.locator("#latest-turn").text_content()


def test_a_won_boarding_fight_goes_on_to_the_prize(page: object) -> None:
    page.goto("/campaigns/d20_dr-prize")
    page.wait_for_function(READY)
    for _ in range(60):
        if not page.locator("#fight3d").count():
            break
        if page.locator("#waiting").count():
            page.locator("#waiting [data-go-on]").click()
        else:
            page.evaluate("(on) => window.fightHost.press(JSON.stringify(on))", {"who": "orc"})
        page.wait_for_function(IDLE)
    page.get_by_role("heading", name="Prize").wait_for()
    assert page.locator("summary", has_text="Take command").is_visible()


def test_every_name_in_the_turn_order_is_whole_and_one_line_shows(page: object) -> None:
    _open(page, "d20_dr-crowd")
    edge = page.locator(".world").bounding_box()["width"]
    for at in (0, -1):
        row = page.locator(".turn-order li").nth(at)
        row.hover()
        name = row.locator(".edge-name").bounding_box()
        assert name["x"] >= 0 and name["x"] + name["width"] <= edge
    page.keyboard.press("1")
    page.keyboard.press("Escape")
    page.locator(".plates > :nth-child(2) .act-plate").hover()
    page.wait_for_timeout(300)  # the lines fade
    lines = page.locator(".plate-line").evaluate_all(
        "(all) => all.filter((one) => getComputedStyle(one).opacity > 0).length"
    )
    assert lines == 1


def test_a_walk_from_a_shut_fold_keeps_the_focus_in_the_bar(page: object) -> None:
    """With many moves the walk lies in "Other moves", which is shut again after it."""
    _open(page, "d20-long")
    moves = page.locator(".f3-pick > summary", has_text="Other moves")
    moves.focus()
    page.keyboard.press("Enter")
    walk = page.get_by_text("Walk to a square")
    walk.wait_for()  # the fold has been placed
    walk.press("Enter")
    page.get_by_label("Square").select_option("B1")
    _shot(page, "desktop", "fight3d-walk-in-moves")
    page.get_by_role("button", name="Walk there").press("Enter")
    page.wait_for_function(IDLE)
    assert "stands on B1" in page.locator("#f3-said").text_content()
    assert page.evaluate("document.activeElement.textContent").startswith("Other moves")


def test_a_click_on_another_hero_picks_who_acts(page: object) -> None:
    fight = _open(page, "d20_dr-pair")
    assert fight["actor"] == "player" and page.get_by_role("link", name="Tam acts").is_visible()
    _click(page, who="tam")
    page.wait_for_function("JSON.parse(document.querySelector('#fight-data').text).actor === 'tam'")
    page.wait_for_function(IDLE)
    assert page.get_by_role("link", name="Wren acts").is_visible()
    square = _fight(page)["reach"][0]["at"]
    _click(page, square=square)
    fight = _fight(page)
    at = {figure["name"]: figure["at"] for figure in fight["figures"]}
    assert at["Tam"] == square and at["Wren"] == "A1" and fight["actor"] == "tam"
    _shot(page, "desktop", "binnacle-pair")


def test_a_blow_is_acted_out_once_and_can_be_skipped(page: object) -> None:
    fight = _open(page, "d20-long")
    page.evaluate("window.slowView = 60000")
    page.evaluate("(who) => fightHost.press(JSON.stringify({ who }))", next(iter(fight["targets"])))
    page.get_by_role("button", name="Skip to the result").wait_for()
    assert not page.locator("#hud .f3-foot").is_visible()  # nothing to press meanwhile
    page.keyboard.press("Escape")
    page.wait_for_function(IDLE)
    assert page.locator("#waiting").is_visible() and _played(page) == ["move", "attack"]
    assert page.evaluate("document.activeElement.id") == "f3-result"
    page.evaluate("window.slowView = 0")
    page.locator("#waiting [data-go-on]").click()
    page.wait_for_function(IDLE)
    if not page.locator("#waiting").count():
        assert _played(page).count("move") == 1  # only what came after the choice
        assert page.locator("#f3-told").is_visible()
        assert page.evaluate("document.activeElement.id") == "f3-result"  # not on the telling


def test_the_die_goes_with_the_heros_own_blow(page: object) -> None:
    """A foe who acts first in the same round doesn't take it."""
    _open(page, "d20-foes-first")
    page.evaluate("""() => {
      window.blows = [];
      const { play } = fightView;
      fightView.play = (text) => {
        blows.push(JSON.parse(text).events.filter((one) => one.do === "attack"));
        play.call(fightView, text);
      };
    }""")
    for _ in range(12):
        if page.locator("#waiting").count():
            page.locator("#waiting [data-go-on]").click()
        elif targets := _fight(page)["targets"]:
            page.evaluate("(who) => fightHost.press(JSON.stringify({ who }))", next(iter(targets)))
        else:
            page.get_by_role("button", name=END).click()
        page.wait_for_function(IDLE)
        mixed = [
            b for b in page.evaluate("blows") if {o["who"] == "player" for o in b} == {True, False}
        ]
        if any(batch[0]["who"] != "player" for batch in mixed):
            break
    else:
        raise AssertionError("no foe struck before the hero")
    for batch in page.evaluate("blows"):
        assert all("die" not in blow for blow in batch if blow["who"] != "player")
    own = next(blow for blow in mixed[-1] if blow["who"] == "player")
    assert own["die"].startswith("d20: ")


def test_a_telling_that_fails_waits_for_its_button(
    page: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It isn't sent again by itself, not even after a reload (D-253)."""
    tries = []

    def fail(_session: CampaignSession) -> None:
        tries.append(1)
        raise RuntimeError("no answer")

    monkeypatch.setattr(CampaignSession, "tell", fail)
    _open(page, "d20_dr-tell")
    for _ in range(12):
        if page.locator("#waiting").count():
            page.locator("#waiting [data-go-on]").click()
        else:
            page.get_by_role("button", name=END).click()
        page.wait_for_function(IDLE)
        if tries:
            break
    again = page.get_by_role("button", name="Let the GM tell it")
    again.wait_for()
    assert "could not" in page.locator("#f3-said").text_content()
    _open(page, "d20_dr-tell")
    page.wait_for_timeout(300)
    assert len(tries) == 1
    assert all("503" in problem and "/tell" in problem for problem in page.problems)
    page.problems.clear()
    monkeypatch.undo()
    page.locator("#action").fill("I wonder")
    again.click()
    page.wait_for_function("!document.querySelector('#tell')")
    page.wait_for_function(IDLE)
    assert page.locator("#action").input_value() == "I wonder"  # typed while the GM wrote
    assert page.locator("#latest-turn .prose").count()


def test_a_browser_without_3d_is_sent_to_the_flat_board(page: object) -> None:
    page.add_init_script("HTMLCanvasElement.prototype.getContext = () => null")
    page.goto("/campaigns/d20-long")
    assert not page.get_by_role("link", name="Fight in 3D").is_visible()
    page.goto("/campaigns/d20-long/fight/3d")
    page.get_by_text("The fight goes on, on the flat board.").wait_for()
    page.locator("#f3-cannot").get_by_role("link", name="Back to the story").click()
    page.locator("#fight-board").wait_for()


_BOX = "(one) => { const b = one.getBoundingClientRect(); return [b.x, b.y, b.right, b.bottom]; }"


def _apart(page: object, *panels: str) -> None:
    """The panels are all inside the window and none lies over another."""
    size = page.viewport_size
    boxes = {css: page.locator(css).evaluate(_BOX) for css in panels}
    for css, (left, top, right, bottom) in boxes.items():
        assert left >= 0 and top >= 0, css
        assert right <= size["width"] and bottom <= size["height"], css
        for other, (x, y, x2, y2) in boxes.items():
            clear = right <= x or x2 <= left or bottom <= y or y2 <= top
            assert css == other or clear, (css, other)


def test_a_phone_keeps_the_board_free(phone: object) -> None:
    page = phone
    _open(page, "d20-phone")
    assert not page.locator("#f3-order[open]").count()  # shut, however few there are
    panels = [".f3-head", "#f3-order", "#hud .f3-foot"]
    _apart(page, *panels)
    _click(page, square="A2")
    for way, size in (("upright", PHONE["viewport"]), ("sideways", SIDEWAYS)):
        page.set_viewport_size(size)
        page.evaluate(FRAMES)
        _apart(page, *panels, "#f3-result")
        left, top, right, bottom = page.evaluate("viewLog.findLast(([what]) => what === 'fit')[1]")
        assert (right - left) * (bottom - top) > 0.33
        _shot(page, "phone", f"fight3d-d20-{way}")
        # What a fold of the bar opens is whole, also one inside another.
        for fold in page.locator("#hud .f3-bar > .f3-actions > .f3-pick > summary").all():
            fold.click()
            _apart(page, "#hud .f3-pick[open] > .f3-sheet")
        page.keyboard.press("Escape")
        walk = page.locator("#f3-walk")
        if walk.locator("xpath=ancestor::details").count():
            page.locator(".f3-pick:has(#f3-walk) > summary").click()
        walk.locator(":scope > summary").click()
        page.wait_for_function(
            """() => {
              const box = (css) => document.querySelector(css).getBoundingClientRect();
              const sheet = box(".f3-pick[open] > .f3-sheet:is(#walk, :has(#walk))");
              const button = box("#f3-walk > summary");
              return box("#walk button").bottom <= sheet.bottom && button.height < 90;
            }"""
        )
        for _ in range(2):
            page.keyboard.press("Escape")
        page.locator("#f3-order > summary").click()
        _apart(page, "#f3-order .fight-order")
        # A touch on the board shuts what lies over it.
        touched = {"pointerType": "touch", "bubbles": True}
        page.locator("#fight-canvas").dispatch_event("pointerdown", touched)
        page.wait_for_function("!document.querySelector('#f3-order').open")


def test_the_binnacle_on_a_phone(phone: object) -> None:
    """The board above, the story below, and a first tap on a picture only says what it does."""
    page = phone
    _open(page, "d20_dr-phone")
    for way, size in (("upright", PHONE["viewport"]), ("sideways", SIDEWAYS)):
        page.set_viewport_size(size)
        page.evaluate(FRAMES)
        _apart(page, ".turn-order", ".party-row", ".action-bar", ".pane")
        for fold in page.locator(".plates .f3-pick > summary").all():
            fold.tap()
            _apart(page, ".f3-pick[open] > .f3-sheet", ".action-bar", ".pane")
        page.keyboard.press("Escape")
        _shot(page, "phone", f"binnacle-fight-{way}")
    end = page.get_by_role("button", name=END)
    end.tap()
    page.wait_for_function(IDLE)
    assert _fight(page)["turn"] or page.locator("#waiting").count()


def test_a_tapped_things_words_stand_above_the_bar(phone: object) -> None:
    page = phone
    fight = _open(page, "d20-tap")
    page.locator(".f3-hint.touch").wait_for()
    page.touchscreen.tap(195, 300)
    tip = page.locator("#f3-tip")
    page.evaluate("(who) => fightHost.point(JSON.stringify({ who }))", next(iter(fight["targets"])))
    assert "% to hit" in tip.text_content() and "Tap again to do it" in tip.text_content()
    page.evaluate(
        "(at) => fightHost.point(JSON.stringify(at))", {"square": fight["reach"][0]["at"]}
    )
    assert tip.text_content().endswith("Tap again to walk there")
    page.evaluate("fightHost.point(JSON.stringify({ square: 'B2' }))")
    assert "Tap again" not in tip.text_content()  # a wall
    _apart(page, "#f3-tip", "#hud .f3-bar", ".f3-head", "#f3-order")
    page.mouse.move(195, 300)  # a mouse needs no second press
    page.evaluate(
        "(at) => fightHost.point(JSON.stringify(at))", {"square": fight["reach"][0]["at"]}
    )
    assert "Tap again" not in tip.text_content()


# --- the view itself -----------------------------------------------------------------------


def _look(page: object, x: float, y: float) -> dict[str, str]:
    """What the view says lies under the mouse there."""
    page.evaluate("""() => {
      if (window.pointedAt) return;
      const { point } = fightHost;
      fightHost.point = (text) => { window.pointedAt = JSON.parse(text || "{}"); point(text); };
    }""")
    page.mouse.move(x, y)
    page.evaluate(FRAMES)  # so the view has looked, however slowly it draws
    return page.evaluate("window.pointedAt") or {}


def _find(
    page: object,
    square: str,
    who: str = "",
    stands: dict[str, str] | None = None,
    start: tuple[float, float] = (550.0, 380.0),
    step: tuple[float, float] = (70, 45),
) -> tuple[float, float]:
    """Where in the window a square lies, or who stands on it. The mouse feels its way: the view
    says what it points at, and the next try is that many squares nearer."""
    column, row = parse_square(square)
    stands = stands or {figure["id"]: figure["at"] for figure in _fight(page)["figures"]}
    x, y = start
    for _ in range(25):
        at = _look(page, x, y)
        here = at.get("square") or stands.get(at.get("who"))
        if here == square:
            break
        if here is None:  # past the board's edge
            x, y = (x + start[0]) / 2, (y + start[1]) / 2
            continue
        x += (column - parse_square(here)[0]) * step[0]
        y += (row - parse_square(here)[1]) * step[1]
    # Whoever stands there stands up from the middle of the square.
    for up in range(0, 140, 20):
        for side in (0, 25, -25, 50, -50):
            if _look(page, x + side, y - up) == ({"who": who} if who else {"square": square}):
                return x + side, y - up
    raise AssertionError(f"the mouse found no {who or square}")


def _width(page: object, spot: tuple[float, float], who: str) -> int:
    """How far to both sides of there the mouse still finds the figure."""
    x, y = spot
    out = 0
    for way in (-10, 10):
        far = way
        while abs(far) < 200 and _look(page, x + far, y) == {"who": who}:
            far += way
        out += abs(far)
    return out


@real
@pytest.mark.parametrize("ruleset", ["d20", "d20_dr"])
def test_the_real_view_is_played_with_the_mouse(real_page: object, ruleset: str) -> None:
    page = real_page
    _open(page, ruleset)
    page.mouse.click(*_find(page, "C1"))
    page.wait_for_function("document.querySelector('#f3-said').textContent.includes('on C1')")
    page.wait_for_function(IDLE)
    for _ in range(40):
        if _over(page):
            break
        if page.locator("#waiting").count():
            page.locator("#waiting [data-go-on]").click()
        elif _fight(page)["targets"].get("orc"):
            (at,) = (f["at"] for f in _fight(page)["figures"] if f["id"] == "orc")
            page.mouse.click(*_find(page, at, "orc"))
            page.wait_for_function("document.querySelector('#fight3d')?.matches('.busy') ?? true")
        else:
            page.get_by_role("button", name=END).click()
        page.wait_for_function(IDLE)
    if ruleset == "d20":
        page.get_by_role("heading", name="The fight is over").wait_for()
    else:
        page.locator(".tool-bar").wait_for()
    _shot(page, "desktop", f"fight3d-real-{ruleset}")


def _colour(page: object, spot: tuple[float, float], side: int = 4) -> list[int]:
    """Red, green and blue in the window there, over a patch this wide."""
    clip = {"x": spot[0], "y": spot[1], "width": side, "height": side}
    picture = b64encode(page.screenshot(clip=clip)).decode()
    return page.evaluate(
        """async (picture) => {
          const image = new Image();
          image.src = `data:image/png;base64,${picture}`;
          await image.decode();
          const flat = new OffscreenCanvas(1, 1).getContext("2d");
          flat.imageSmoothingQuality = "high";
          flat.drawImage(image, 0, 0, 1, 1);
          return [...flat.getImageData(0, 0, 1, 1).data].slice(0, 3);
        }""",
        picture,
    )


@real
def test_a_fight_stands_in_its_finished_place(real_page: object) -> None:
    """The place's own ground is drawn, and the squares lie on it."""
    page = real_page
    _open(page, "d20-place")
    red, green, blue = _colour(page, (720, 640))  # below the board, where nothing is marked
    assert red > 1.2 * green and blue > 1.2 * green  # the slab is violet
    flame = _find(page, "C2", start=(410, 386))
    page.mouse.move(720, 640)  # the square pointed at is marked
    page.wait_for_timeout(500)
    red, green, blue = _colour(page, flame)
    assert red > green > 1.2 * blue  # a flame at dusk
    page.mouse.click(*_find(page, "C1"))
    page.wait_for_function("document.querySelector('#f3-said').textContent.includes('on C1')")
    _shot(page, "desktop", "fight3d-real-place")


@real
def test_water_lies_in_the_squares_that_have_some(real_page: object) -> None:
    page = real_page
    page.emulate_media(reduced_motion="reduce")
    _open(page, "d20-shore")
    sand, sea = _find(page, "C2"), _find(page, "F2")
    page.mouse.move(5, 5)  # the square pointed at is marked
    page.wait_for_timeout(500)
    # Over a patch, because sunlight gathers in thin lines on the bottom.
    (red, _, blue), (sea_red, _, sea_blue) = _colour(page, sand, 40), _colour(page, sea, 40)
    assert red / blue > 1.5 * sea_red / sea_blue
    waves = {"x": 640, "y": 20, "width": 200, "height": 120}
    still = page.screenshot(clip=waves)
    page.wait_for_timeout(1000)
    assert page.screenshot(clip=waves) == still  # for who asked for less motion
    page.mouse.click(*_find(page, "E1"))  # and one can wade there
    page.wait_for_function("document.querySelector('#f3-said').textContent.includes('on E1')")
    page.wait_for_function(IDLE)
    _find(page, "E1", "player", {"player": "E1"})  # where the mouse still finds her
    _shot(page, "desktop", "fight3d-real-shore")


def _fingers(page: object, *ways: tuple[tuple[float, float], tuple[float, float]]) -> None:
    """One or two fingers that go from one place to another, and are lifted."""
    cdp = page.context.new_cdp_session(page)
    for part in range(6):
        at = [
            {"id": n, "x": x + (x2 - x) * part / 5, "y": y + (y2 - y) * part / 5}
            for n, ((x, y), (x2, y2)) in enumerate(ways)
        ]
        if not part:
            for n in range(len(at)):
                cdp.send(
                    "Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": at[: n + 1]}
                )
        else:
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": at})
        page.evaluate(FRAMES)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    page.evaluate(FRAMES)


@real
@pytest.mark.parametrize("ruleset", ["d20", "d20_dr"])
def test_the_real_view_is_played_with_fingers(real_phone: object, ruleset: str) -> None:
    page = real_phone
    _open(page, f"{ruleset}-touch")
    # The Binnacle's board takes the upper half of a phone.
    small = {"start": (195.0, 300.0 if ruleset == "d20" else 180.0), "step": (45, 14)}
    way, tip = _find(page, "C3", **small), page.locator("#f3-tip")
    page.touchscreen.tap(*way)
    tip.get_by_text("Tap again to walk there").wait_for()
    assert _fight(page)["turn"] == 0  # the first tap only points
    page.touchscreen.tap(*way)
    page.wait_for_function("document.querySelector('#f3-said').textContent.includes('on C3')")
    page.wait_for_function(IDLE)
    assert not tip.is_visible()

    # Neither a drag nor two fingers count as a tap.
    x, y = _find(page, "D3", **small)
    pull = 60 if ruleset == "d20" else -40
    _fingers(page, ((x, y), (x, y + pull)))
    assert not tip.is_visible() and _look(page, x, y) != {"square": "D3"}
    assert ruleset == "d20_dr" or _look(page, x, y + pull) == {"square": "D3"}
    if ruleset == "d20_dr":
        return  # no room on its half of the screen to feel along the board
    near = {json.dumps(_look(page, at, y + 60)) for at in range(20, 380, 30)}
    page.touchscreen.tap(195, 180)  # past the board: what the mouse pointed at is forgotten
    _fingers(page, ((x - 20, y + 60), (x - 60, y + 60)), ((x + 20, y + 60), (x + 60, y + 60)))
    page.wait_for_timeout(500)
    assert not tip.is_visible() and _fight(page)["turn"] == 1
    assert len({json.dumps(_look(page, at, y + 60)) for at in range(20, 380, 30)}) < len(near)


@real
def test_the_speed_test_runs_on_a_phone(real_phone: object) -> None:
    page = real_phone
    page.goto("/admin")
    page.get_by_role("link", name="Run the speed test").click()
    page.wait_for_function(READY, timeout=60_000)
    page.locator("#f3-rate").get_by_text("slowest").wait_for()
    _apart(page, ".f3-head", "#f3-rate")
    _shot(page, "phone", "fight3d-real-speed")


@real
def test_a_last_blow_nobody_watched_still_leaves_its_mark(real_page: object) -> None:
    """The fight is over and its data is empty, but the foe lies on the ground."""
    page = real_page
    _open(page, "d20-still")
    page.emulate_media(reduced_motion="reduce")  # nothing is acted out
    stood = 0
    for _ in range(40):
        fight = _fight(page)
        if fight["map"] is None:
            break
        stands = {figure["id"]: figure["at"] for figure in fight["figures"]}
        if page.locator("#waiting").count():
            page.locator("#waiting [data-go-on]").click()
        elif fight["targets"].get("orc"):
            stood = stood or _width(page, _find(page, stands["orc"], "orc"), "orc")
            page.evaluate("fightHost.press(JSON.stringify({ who: 'orc' }))")
        else:
            page.get_by_role("button", name=END).click()
        page.wait_for_function(IDLE)
    lies = _width(page, _find(page, stands["orc"], "orc", stands), "orc")
    _shot(page, "desktop", "fight3d-real-still")
    assert lies > stood * 1.3  # wider than one who stands


@real
def test_twenty_figures_stay_within_the_limits(real_page: object) -> None:
    """D-236's starting limits. The frames a second need a real graphics card."""
    page = real_page
    page.goto("/fight3d/test")
    page.wait_for_function(READY, timeout=60_000)
    page.wait_for_function("+document.querySelector('#fight3d').dataset.draws > 0")
    most = {"draws": 0, "triangles": 0}
    for _ in range(4):
        page.wait_for_timeout(1000)
        seen = page.evaluate("({ ...document.querySelector('#fight3d').dataset })")
        most = {key: max(most[key], int(seen[key])) for key in most}
    _shot(page, "desktop", "fight3d-real-speed")
    assert most["draws"] <= 1000 and most["triangles"] <= 3_000_000
    assert sum(path.stat().st_size for path in BUILT.files.values()) < 100_000_000

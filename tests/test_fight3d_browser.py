"""The 3D fight page in a real browser (D-259, issue #918): a whole fight by clicks and by the
keyboard, with a stand-in that answers for the Godot view, and the built view itself where one
was made (``python fight3d/build.py``). Skipped as :mod:`test_browser` is."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fights3d import duel, stand_in
from test_browser import PASSWORD, Watch, _shot, browser, serving  # noqa: F401

from aigm.core.board import parse_square
from aigm.session import CampaignSession
from aigm.web import fight3d

BUILT = fight3d.built()
real = pytest.mark.skipif(BUILT is None, reason="the 3D view isn't built: python fight3d/build.py")
READY = "document.querySelector('#fight3d').dataset.state === 'ready'"
IDLE = "!document.querySelector('#fight3d').matches('.busy, .acting')"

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
    duel(folder, "d20-foes-first", "d20", foes=3, hp=40)
    duel(folder, "d20_dr-tell", "d20_dr", hp=40)
    duel(folder, "pair", "d20_dr", hp=40, mate=True)
    with _server(folder, fight3d.built(stand_in(folder / "view"))) as address:
        yield address


@pytest.fixture(scope="module")
def real_fights(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """The same with the view as Godot built it."""
    folder = tmp_path_factory.mktemp("real")
    for ruleset in ("d20", "d20_dr"):
        duel(folder, ruleset, ruleset, hp=1)
    duel(folder, "d20_dr-still", "d20_dr", hp=1)
    with _server(folder, BUILT) as address:
        yield address


@pytest.fixture
def real_page(real_fights: str, browser: object) -> Iterator[object]:  # noqa: F811
    # Few pixels: without a graphics card the frames would come too slowly.
    yield from _logged_in(real_fights, browser, device_scale_factor=0.4)


@pytest.fixture
def page(fights: str, browser: object) -> Iterator[object]:  # noqa: F811
    yield from _logged_in(fights, browser)


def _logged_in(address: str, chromium: object, **more: object) -> Iterator[object]:
    size = {"width": 1440, "height": 900}
    context = chromium.new_context(viewport=size, base_url=address, **more)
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
    page.get_by_role("link", name="Fight in 3D").click()
    page.wait_for_function(READY)
    _click(page, square="B1")
    assert _played(page) == ["move"] and "stands on B1" in page.locator("#f3-said").text_content()
    for _ in range(60):
        fight = _fight(page)
        if fight["map"] is None:
            break
        if page.locator("#waiting").count():
            page.locator("#waiting [data-go-on]").click()
            page.wait_for_function(IDLE)
        elif "orc" in fight["targets"]:
            _click(page, who="orc")
        else:
            page.get_by_role("button", name="End").click()
            page.wait_for_function(IDLE)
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
    page.get_by_text("Attack", exact=True).click()
    marked = "viewLog.filter(([what]) => what === 'mark').at(-1)?.[1].targets"
    assert page.wait_for_function(f"{marked}?.length")  # the rings go with the pick
    page.keyboard.press("Escape")
    assert page.locator(".f3-pick[open]").count() == 0
    walk = page.get_by_text("Walk to a square")
    walk.focus()
    page.keyboard.press("Enter")
    page.get_by_label("Square").select_option("B1")
    _shot(page, "desktop", "fight3d-walk")
    page.get_by_role("button", name="Walk there").press("Enter")
    page.wait_for_function(IDLE)
    assert _played(page) == ["move"]
    assert page.evaluate("document.activeElement.matches('#f3-walk > summary')")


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
    fight = _open(page, "pair")
    assert fight["actor"] == "player" and page.get_by_role("link", name="Tam").is_visible()
    _click(page, who="tam")
    page.wait_for_function("JSON.parse(document.querySelector('#fight-data').text).actor === 'tam'")
    page.wait_for_function(IDLE)
    assert page.locator("[data-hero=tam]").get_attribute("aria-current") == "true"
    square = _fight(page)["reach"][0]["at"]
    _click(page, square=square)
    fight = _fight(page)
    at = {figure["name"]: figure["at"] for figure in fight["figures"]}
    assert at["Tam"] == square and at["Wren"] == "A1" and fight["actor"] == "tam"
    _shot(page, "desktop", "fight3d-pair")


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
            page.get_by_role("button", name="End").click()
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
            page.get_by_role("button", name="End").click()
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
    again.click()
    page.locator("#f3-told").wait_for()
    assert not again.is_visible()


def test_a_browser_without_3d_is_sent_to_the_flat_board(page: object) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("/campaigns/d20-long")
    assert not page.get_by_role("link", name="Fight in 3D").is_visible()
    page.goto("/campaigns/d20-long/fight/3d")
    page.get_by_text("The fight goes on, on the flat board.").wait_for()
    page.locator("#f3-cannot").get_by_role("link", name="Back to the story").click()
    page.locator("#fight-board").wait_for()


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
    page: object, square: str, who: str = "", stands: dict[str, str] | None = None
) -> tuple[float, float]:
    """Where in the window a square lies, or who stands on it. The mouse feels its way: the view
    says what it points at, and the next try is that many squares nearer."""
    column, row = parse_square(square)
    stands = stands or {figure["id"]: figure["at"] for figure in _fight(page)["figures"]}
    x, y = 550.0, 380.0
    for _ in range(25):
        at = _look(page, x, y)
        here = at.get("square") or stands.get(at.get("who"))
        if here == square:
            break
        if here is None:  # past the board's edge
            x, y = (x + 550) / 2, (y + 380) / 2
            continue
        x += (column - parse_square(here)[0]) * 70
        y += (row - parse_square(here)[1]) * 45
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
        if _fight(page)["map"] is None:
            break
        if page.locator("#waiting").count():
            page.locator("#waiting [data-go-on]").click()
        elif _fight(page)["targets"].get("orc"):
            (at,) = (f["at"] for f in _fight(page)["figures"] if f["id"] == "orc")
            page.mouse.click(*_find(page, at, "orc"))
            page.wait_for_function("document.querySelector('#fight3d').matches('.busy')")
        else:
            page.get_by_role("button", name="End").click()
        page.wait_for_function(IDLE)
    page.get_by_role("heading", name="The fight is over").wait_for()
    _shot(page, "desktop", f"fight3d-real-{ruleset}")


@real
def test_a_last_blow_nobody_watched_still_leaves_its_mark(real_page: object) -> None:
    """The fight is over and its data is empty, but the foe lies on the ground."""
    page = real_page
    _open(page, "d20_dr-still")
    page.emulate_media(reduced_motion="reduce")  # nothing is acted out
    stood = 0
    for _ in range(40):
        fight = _fight(page)
        if fight["map"] is None:
            break
        stands = {figure["id"]: figure["at"] for figure in fight["figures"]}
        if fight["targets"].get("orc"):
            stood = stood or _width(page, _find(page, stands["orc"], "orc"), "orc")
            page.evaluate("fightHost.press(JSON.stringify({ who: 'orc' }))")
        else:
            page.get_by_role("button", name="End").click()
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

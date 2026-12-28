"""Two players play a fight on the new screens, each in a browser of their own (#1336)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from play_both import START, new_campaign
from test_front_browser import SIZES, Server, shown, sync_api

from aigm.web.players import Players


def _step(page: sync_api.Page) -> str:
    """Do the one thing this screen offers now, or nothing when it is the other player's.

    The other player's turn can close what is about to be pressed, as at a real table.
    """
    try:
        return _press(page)
    except sync_api.TimeoutError:
        return ""


def _press(page: sync_api.Page) -> str:
    if page.locator(".writing").count():
        return ""
    if (picks := page.locator("dialog[open] .buttons button")).count():
        picks.first.click()
        return "a pick"
    if page.locator("dialog[open] form").count():
        page.locator("dialog[open] input").fill("Because I must.")
        page.locator("dialog[open] button.main").click()
        return "an answer"
    for name in ("Throw the dice", "Go on"):
        button = page.get_by_role("button", name=name, exact=True)
        if button.count():
            button.click()
            return name
    usual = page.locator("#next")
    button = usual if usual.count() else page.locator(".dock .buttons button").first
    if not button.count():
        return ""
    label = button.inner_text()
    button.click()
    if "…" in label:
        page.get_by_role("dialog").wait_for()
    return label.replace("\n", " ")


def _state(page: sync_api.Page) -> dict:
    return page.evaluate("async () => (await fetch('/api/v1/campaigns/c?hero=')).json()")


def _fighting(page: sync_api.Page) -> bool:
    if page.get_by_text("This campaign has ended.").count():
        return False  # every hero died, which is one way a fight ends
    state = _state(page)
    return state["in_fight"] or state["waiting"] is not None


def play_a_fight(
    chromium: sync_api.Browser,
    folder: Path,
    ruleset: str,
    pack: str,
    trip: tuple[dict, str] | None = None,
) -> list[str]:
    """Wren's player has a computer and Bram's a phone. Gives what they pressed, in order.
    `trip` is a journey for Wren to make after the fight, and the place in Forest Road it leads to.
    """
    session = new_campaign(folder, ruleset, pack, 101, "forest-road" if trip else None)
    people, heroes = Players(folder), [card.id for card in session.summary().sheets]
    keys = []
    for name, hero in zip(("Mia", "Tom"), heroes, strict=True):
        player, key = people.add(name)
        people.seat(player.id, session.path.stem, [hero])
        keys.append(key)
    server, problems, pressed = Server(), [], []
    pages = []
    try:
        for (size, (width, height)), key in zip(sorted(SIZES.items()), keys, strict=True):
            page = chromium.new_context(viewport={"width": width, "height": height}).new_page()
            page.set_default_timeout(3_000)
            page.on("pageerror", lambda error: problems.append(str(error)))
            page.goto(f"{server.url}/play#key={key}")
            shown(page.get_by_role("region", name="The story"))
            pages.append((size, page))
        pages[0][1].get_by_label("What do you do?").fill(START)
        pages[0][1].keyboard.press("Enter")
        shown(pages[0][1].locator("#turn-1"))
        idle = 0
        while idle < 40 and len(pressed) < 200 and _fighting(pages[0][1]):
            did = [(size, _step(page)) for size, page in pages]
            pressed += [f"{size}: {what}" for size, what in did if what]
            idle = 0 if any(what for _, what in did) else idle + 1
            if idle:
                pages[0][1].wait_for_timeout(50)
            if len(pressed) in (12, 13) and (shots := os.environ.get("AIGM_SCREENSHOTS")):
                Path(shots).mkdir(parents=True, exist_ok=True)
                for size, page in pages:
                    page.screenshot(path=Path(shots) / f"front-fight-{ruleset}-{size}.png")
        assert not _fighting(pages[0][1]), pressed
        if trip is not None:
            action, place = trip
            for _ in range(4):  # something can stop them on the way
                told = _state(pages[0][1])["turn"]
                # The server can be done with the last turn a moment before the screen shows it.
                sync_api.expect(pages[0][1].locator(".writing")).to_have_count(0)
                pages[0][1].get_by_label("What do you do?").fill(json.dumps(action))
                pages[0][1].keyboard.press("Enter")
                for _ in range(200):
                    if (now := _state(pages[0][1]))["turn"] != told:
                        break
                    for _, page in pages:
                        if now["waiting"] is not None:
                            _step(page)
                    pages[0][1].wait_for_timeout(100)
                if now["place"] and now["place"]["name"] == place:
                    break
            for _, page in pages:
                shown(page.get_by_role("heading", name=place, level=1))
        told = _state(pages[0][1])["turn"]
        for _, page in pages:
            shown(page.locator(f"#turn-{told}"))
            for turn in _state(page)["turns"]:
                # A card with health tells that instead of the damage.
                healthy = {card["title"] for card in turn["cards"] if card["health"]}
                lines = page.locator(f"#turn-{turn['turn']} .result")
                for blow in turn["attacks"]:
                    if blow["hit"] and f"{blow['attacker']} → {blow['target']}" not in healthy:
                        done = f"{blow['target']}: Hit, {blow['damage'] or 'no'} damage"
                        sync_api.expect(lines).to_contain_text(done)
            assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
            page.context.close()
    finally:
        server.stop()
    assert problems == []
    return pressed

"""The parts of ``tests/test_web.py`` that play with the d20 rules."""

import json
import re
import shutil
import sqlite3
import zipfile
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from html import unescape
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from test_api import sign_in, state_of
from test_d20_answers import RS, _mage, _witch
from test_web import (
    PNG,
    RULES_SAMPLE,
    create_campaign,
    login,
    rules_offered,
    set_testing_mode,
    sheet_of,
)

from aigm.core import Event
from aigm.memory import MemoryStore
from aigm.pipeline import TurnPrompts, replay
from aigm.session import (
    INTENT_ERROR_MESSAGE,
    CampaignSession,
    campaign_rules_pack,
    fake_providers,
    load_setting_pack,
)


def _upload_rules(
    client: TestClient,
    token: str,
    *extra: tuple[str, bytes],
    manifest: str | None = None,
    name: str = "sample/rules.toml",
) -> Response:
    payload = BytesIO()
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, RULES_SAMPLE.read_text() if manifest is None else manifest)
        for path, content in extra:
            archive.writestr(path, content)
    return client.post(
        "/rules/upload",
        data={"csrf": token},
        files={"pack": ("pack.zip", payload.getvalue(), "application/zip")},
        follow_redirects=False,
    )


def test_upload_rules_pack_with_pictures(client: TestClient, tmp_path: Path) -> None:
    """Issue #477: a rules pack and its pictures (D-121) are installed from the app."""
    logged_out = _upload_rules(client, "")
    assert logged_out.status_code == 303 and logged_out.headers["location"] == "/login"
    token = login(client)
    assert _upload_rules(client, "incorrect").status_code == 403
    root = tmp_path / "campaigns" / "rules"
    assert not root.exists() and 'action="/rules/upload"' in client.get("/admin").text

    uploaded = _upload_rules(
        client,
        token,
        ("sample/pictures/marsh-folk.png", PNG),
        ("sample/pictures/sizes.toml", b"marsh-folk = 0.8\n"),
        ("sample/pictures/.DS_Store", b"Finder view settings"),
        ("__MACOSX/sample/pictures/._marsh-folk.png", b"macOS metadata"),
    )
    assert uploaded.status_code == 303 and uploaded.headers["location"] == "/admin#rules-heading"
    assert "<li>Sample rules</li>" in client.get("/admin").text
    assert '<option value="d20:sample">Sample rules</option>' in client.get("/").text
    assert {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == {
        "sample/rules.toml",
        "sample/pictures/marsh-folk.png",
        "sample/pictures/sizes.toml",
    }
    form = {"csrf": token, "name": "made", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data={**form, "build": "on"})
    picture = "/campaigns/made/rules/pictures/marsh-folk.png"
    assert picture in client.get("/campaigns/made/create/player?step=kin").text
    assert client.get(picture).status_code == 200

    # The same folder name replaces the whole pack, pictures included.
    assert _upload_rules(client, token).status_code == 303
    assert [p.name for p in (root / "sample").iterdir()] == ["rules.toml"]
    assert client.get(picture).status_code == 404


def test_a_refused_rules_upload_keeps_the_installed_pack(
    client: TestClient, tmp_path: Path
) -> None:
    token = login(client)
    assert _upload_rules(client, token, ("sample/pictures/marsh-folk.png", PNG)).status_code == 303
    pack = tmp_path / "campaigns" / "rules" / "sample"
    refused: tuple[tuple[dict, str], ...] = (
        ({"manifest": 'name = "Half a pack"\n'}, "d20: "),
        ({"manifest": "name = "}, "d20: "),
        ({"name": "sample/setting.toml"}, "Unsupported file type in ZIP"),
        ({"name": "sample/pictures/reed.png"}, "one pack folder with a rules.toml file"),
        ({"extra": ("sample/notes.txt", b"text")}, "Unsupported file type in ZIP"),
        ({"extra": ("sample/map.png", PNG)}, "Unsupported file type in ZIP"),
        ({"extra": ("sample/pictures/Marsh Folk.png", PNG)}, "lower-case letters"),
        ({"extra": ("sample/pictures/notes.txt", b"text")}, "lower-case letters"),
        ({"extra": ("sample/pictures/reed.png", b"text")}, "does not match its file type"),
        ({"extra": ("sample/pictures/more/reed.png", PNG)}, "pictures in its pictures folder"),
        ({"extra": ("sample/pictures/sizes.toml", b"reed = 9")}, "from 0.25 to 4"),
        ({"extra": ("sample/pictures/sizes.toml", b"Reed = 1")}, "not a picture name"),
        ({"extra": ("sample/pictures/sizes.toml", b"reed =")}, "not valid TOML"),
        ({"extra": ("other/pictures/reed.png", PNG)}, "one pack folder"),
    )
    for how, message in refused:
        extra = (how.pop("extra"),) if "extra" in how else ()
        response = _upload_rules(client, token, *extra, **how)
        assert response.status_code == 400, message
        assert "Rules pack could not be uploaded." in response.text
        assert "Setting pack could not be uploaded." not in response.text
        assert message in response.text
        assert (pack / "rules.toml").read_text() == RULES_SAMPLE.read_text()
        assert [p.name for p in (pack / "pictures").iterdir()] == ["marsh-folk.png"]


def test_a_pack_is_offered_only_with_the_ruleset_it_fits(
    client: TestClient, tmp_path: Path
) -> None:
    offered = rules_offered(client, tmp_path)
    assert [o for o in offered if o[0].startswith("d20:")] == [("d20:sample", "Sample rules")]
    token = login(client)
    form = {"csrf": token, "name": "picked", "ruleset": "d20:sample", "character": "Wren"}
    assert client.post("/campaigns", data=form, follow_redirects=False).status_code == 303
    assert campaign_rules_pack(tmp_path / "campaigns" / "picked.sqlite3") == "sample"


def test_a_new_campaign_has_no_rest_panel_before_turn_one(
    client: TestClient, tmp_path: Path
) -> None:
    """Issue #452: nothing to rest from before the first turn."""
    shutil.copytree(RULES_SAMPLE.parent, tmp_path / "campaigns" / "rules" / "sample")
    token = login(client)
    form = {"csrf": token, "name": "fresh", "ruleset": "d20:sample", "character": "Wren"}
    client.post("/campaigns", data=form)
    assert 'id="open-rest"' not in client.get("/campaigns/fresh").text
    client.post("/campaigns/fresh/turn", data={"action": "I wait.", "csrf": token})
    assert 'id="open-rest"' in client.get("/campaigns/fresh").text


def test_d20_campaign_uses_a_rules_pack_from_the_data_directory(
    client: TestClient, tmp_path: Path
) -> None:
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    assert '<option value="d20:sample">Sample rules</option>' in client.get("/").text
    form = {"csrf": token, "name": "d20", "ruleset": "d20", "character": "Wren"}
    missing = client.post("/campaigns", data=form, follow_redirects=False)
    assert missing.status_code == 400 and "needs a rules pack" in missing.text

    created = client.post("/campaigns", data={**form, "rules": "sample"}, follow_redirects=False)
    assert created.status_code == 303
    play_url = created.headers["location"]
    sheet = client.get(play_url).text
    climbing = '<span class="sheet-label">Climbing</span><span class="sheet-value">'
    assert climbing in sheet_of(sheet) and '<span class="sheet-value">16</span>' in sheet_of(sheet)
    assert "bane on" not in sheet_of(sheet)  # no conditions (D-157)
    tabs = re.findall(r'role="tab"[^>]*data-tab="([^"]+)"', sheet_of(sheet))
    assert tabs[0] == "Skills" and tabs[-1] == "Portrait"  # one part at a time (D-168)
    assert sheet_of(sheet).count('role="tabpanel"') == len(tabs)
    assert '<p class="kicker game-clock">Day 1, morning</p>' in sheet
    marks = '<span class="time-marks" aria-hidden="true"><i class="past"></i>' + "<i></i>" * 3
    assert marks + "</span>Day 1, morning</span>" in sheet  # one mark per part of the day (D-204)
    set_testing_mode(client, token, True, "d20")
    action = '{"kind":"test","params":{"skill":"Climbing","banes":["wet <rock>"]}}'
    played = client.post(f"{play_url}/turn", data={"action": action, "csrf": token})
    assert played.status_code == 200
    if "Your roll is waiting" in played.text:  # a failed roll waits for Push or Continue
        played = client.post(f"{play_url}/choose", data={"csrf": token})
    assert "Climbing roll · 2d20: " in played.text
    assert '<span class="roll-title">Climbing</span>' in played.text  # its dice card (D-065)
    assert "<dt>Bane</dt><dd>wet &lt;rock&gt;</dd>" in played.text
    assert "<dt>Bane</dt><dd>wet &lt;rock&gt;</dd>" in played.text
    assert re.search(r"<dt>Roll</dt><dd>\d+ against 16</dd>", played.text)
    assert "<dt>Odds</dt>" not in played.text


def test_waiting_roll_shows_push_and_continue(client: TestClient, tmp_path: Path) -> None:
    data = tmp_path / "campaigns"
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample", data / "rules" / "sample"
    )
    for name in ("push", "fall"):
        # Seed 10: the first Climbing roll fails with a 17 (D-038).
        CampaignSession.create(
            data / f"{name}.sqlite3",
            "d20",
            "Wren",
            10,
            providers_factory=fake_providers,
            rules_pack="sample",
            data_dir=data,
        )
    with closing(sqlite3.connect(data / "push.sqlite3")) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["abilities"] = ["Reed-sense"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    token = login(client)
    climb = '{"kind":"test","params":{"skill":"Climbing","banes":["wet rock"]}}'
    played = client.post("/campaigns/push/turn", data={"action": climb, "csrf": token})
    assert played.status_code == 200
    page = played.text
    assert "Your roll is waiting. What do you do?" in page
    # No Use button while the roll waits: the drawer says why instead (#584).
    assert 'value="ability:Reed-sense"' not in page
    assert "Not now: settle the waiting roll first." in page
    data = state_of(client, "push")
    assert data["loot"] is None and data["turns"] == []
    waits = data["waiting"]
    assert {"label": "Roll", "value": "17 against 16"} in waits["turn"]["test"]["notes"]
    assert waits["choices"][0]["id"] == "push" and len(waits["choices"][0]["options"]) == 6
    assert 'id="open-abilities"' in page  # the drawer still opens to read them (D-175)
    set_testing_mode(client, token, True, "push")  # Data still opens while a roll waits
    waiting_page = client.get("/campaigns/push").text
    assert 'id="open-data"' in waiting_page and 'id="diagnostics"' in waiting_page
    set_testing_mode(client, token, False, "push")
    assert "<dt>Roll</dt><dd>17 against 16</dd>" in page
    # Each choice says in one visible line what it does and costs; each condition what it
    # harms; Continue is the default button and says what it does too (#451).
    push = page.split('<summary><span class="button secondary">Push</span>', 1)[1]
    line = '<span class="choice-line">Roll again; the new roll stands. Costs a condition.</span>'
    assert push.startswith(line + "</summary>")
    assert page.count('type="radio" name="option"') == 6
    assert "Worn: MIG rolls" in page
    assert 'name="text"' not in page  # a button press is enough: no reason to write (D-170)
    assert '<button class="button" type="submit" data-go-on>Continue</button>' in page
    assert '<p class="choice-line">Go on without any of these.</p>' in page
    assert 'id="action"' not in page  # the text box waits too

    again = client.post("/campaigns/push/turn", data={"action": climb, "csrf": token})
    assert again.status_code == 409 and "Your last roll is waiting" in again.text
    no_option = client.post("/campaigns/push/choose", data={"choice": "push", "csrf": token})
    assert no_option.status_code == 400 and "Pick one of the options" in no_option.text
    assert "Your roll is waiting" in no_option.text

    pushed = client.post(
        "/campaigns/push/choose",
        data={"choice": "push", "option": "worn", "csrf": token},
    )
    assert pushed.status_code == 200
    assert "<dt>Pushed</dt><dd>Worn</dd>" in pushed.text
    assert "<dt>Re-roll</dt><dd>16 against 16</dd>" in pushed.text
    assert "worn: bane on MIG rolls" in sheet_of(pushed.text)
    assert 'id="action"' in pushed.text and "Your roll is waiting" not in pushed.text

    client.post("/campaigns/fall/turn", data={"action": climb, "csrf": token})
    fell = client.post("/campaigns/fall/choose", data={"csrf": token})
    assert fell.status_code == 200 and "Your roll is waiting" not in fell.text
    assert '<dt>Result</dt><dd><strong class="miss">Failure</strong></dd>' in fell.text
    assert "bane on" not in sheet_of(fell.text)


def test_an_ended_campaign_shows_the_story_and_refuses_turns(
    client: TestClient, tmp_path: Path
) -> None:
    data = tmp_path / "campaigns"
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample", data / "rules" / "sample"
    )
    path = data / "over.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 3, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(hp=0, dead=True)
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    token = login(client)
    page = client.get("/campaigns/over")
    assert page.status_code == 200 and "Your characters have fallen" in page.text
    assert 'id="action"' not in page.text
    state = state_of(client, "over")
    assert state["ended"] and state["heroes"][0]["dead"] and state["loot"] is None
    refused = client.post("/campaigns/over/turn", data={"action": "I wake", "csrf": token})
    assert refused.status_code == 409 and "The campaign has ended" in refused.text
    # Play on with a new character made on the creator page (D-055, issue #406).
    started = client.post(
        "/campaigns/over/play-on",
        data={"character": "Moss", "csrf": token},
        follow_redirects=False,
    )
    assert started.headers["location"] == "/campaigns/over/create/pc2"
    assert client.get("/campaigns/over", follow_redirects=False).status_code == 303
    making = client.get("/api/v1/campaigns/over").json()
    assert making == {"campaign": "over", "notice": None, "making": "pc2"}
    early = client.post("/api/v1/campaigns/over/turn", json={"text": "I wake"})
    assert early.status_code == 409 and "making the heroes" in early.json()["detail"]
    client.post("/campaigns/over/create/pc2", data={"action": "roll_rest", "csrf": token})
    done = client.post("/campaigns/over/create/pc2", data={"action": "finish", "csrf": token})
    assert done.status_code == 200 and 'id="action"' in done.text and "Moss" in done.text
    assert "Moss joins the story" in done.text


def test_a_d20_character_from_the_sample_pack(client: TestClient, tmp_path: Path) -> None:
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {"csrf": token, "name": "made", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data={**form, "build": "on"})
    url = "/campaigns/made/create/player"
    page = client.get(url).text
    # Steps left, not picks; the name typed on the form fills the Name step (#564).
    assert "marsh-folk" in page and "11 steps left" in page and "Your hero" not in page
    assert "<title>Make Wren ·" in page
    assert "Age and name" in page and "Derived ratings" not in page
    assert "Second heroic ability" in page  # a party of one (D-108)
    # Each step on a panel is its own block, so a search filters only its own cards.
    who = client.get(f"{url}?step=name").text
    assert 'data-step="age"' in who and 'data-step="name"' in who
    # Starting over keeps the typed name; Roll the rest keeps it too.
    client.post(url, data={"csrf": token, "action": "start_over"})
    assert "11 steps left" in client.get(url).text
    client.post(url, data={"csrf": token, "action": "roll_rest"})
    assert "Ready" in client.get(url).text
    client.post(url, data={"csrf": token, "action": "finish"})
    assert client.get("/campaigns/made").status_code == 200
    assert client.get(url).status_code == 404


def test_names_typed_on_the_form_are_the_heroes_names(client: TestClient, tmp_path: Path) -> None:
    """Issue #564: "Ilsa, Brom" and Roll the rest give heroes named Ilsa and Brom."""
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {"csrf": token, "name": "two", "ruleset": "d20", "rules": "sample", "build": "on"}
    client.post("/campaigns", data={**form, "character": "Ilsa, Brom"})
    for pc, name in (("player", "Ilsa"), ("pc2", "Brom")):
        url = f"/campaigns/two/create/{pc}"
        assert name in client.get(url).text
        client.post(url, data={"csrf": token, "action": "roll_rest"})
        client.post(url, data={"csrf": token, "action": "finish"})
    session = CampaignSession.open(
        tmp_path / "campaigns" / "two.sqlite3", providers_factory=fake_providers
    )
    assert [n for _, n, _ in session.summary().party] == ["Ilsa", "Brom"]


def test_the_form_asks_how_many_heroes_and_creation_names_them(
    client: TestClient, tmp_path: Path
) -> None:
    """Playtest (D-174): no names on the new campaign form; the Name step asks for each."""
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    page = client.get("/").text
    assert 'id="character"' not in page and '<option value="6">6</option>' in page
    form = {"csrf": token, "ruleset": "d20", "rules": "sample", "heroes": "2"}
    client.post("/campaigns", data={**form, "name": "two", "build": "on"})
    url = "/campaigns/two/create/player"
    assert "<title>Make Your hero ·" in client.get(url).text
    client.post(url, data={"csrf": token, "action": "finish"})
    assert client.get(url).status_code == 200  # refused: the name is still open
    pick = {"csrf": token, "action": "choose", "step": "profession", "choice": "ferryhand"}
    landed = client.post(url, data=pick, follow_redirects=False).headers["location"]
    assert landed.endswith("?step=profession&pick=ferryhand#picked")  # back at the picked card
    ability = client.get(f"{url}?step=ability").text
    client.post(url, data={"csrf": token, "action": "roll_rest"})
    assert '<summary class="group-head">other' in ability  # folded until asked (D-174)
    skills = client.get(f"{url}?step=skills").text
    assert re.search(r'<p class="lede">(\d)/\1</p>', skills)  # all of them, as "5/5"
    assert "Pick again" not in skills and "Choose one" not in skills  # tallies only
    assert re.search(r'group-head">profession <span>\d/\d</span>', skills)
    client.post(url, data={"csrf": token, "action": "finish"})
    session = CampaignSession.open(
        tmp_path / "campaigns" / "two.sqlite3", providers_factory=fake_providers
    )
    names = [n for _, n, _ in session.summary().party]
    assert len(names) == 2
    assert names[0] not in ("", "Hero", "player") and names[0][0].isupper()  # a rolled name
    plain_form = {"csrf": token, "name": "plain", "ruleset": "simple_d6", "heroes": "2"}
    client.post("/campaigns", data=plain_form)
    plain = CampaignSession.open(
        tmp_path / "campaigns" / "plain.sqlite3", providers_factory=fake_providers
    )
    assert [n for _, n, _ in plain.summary().party] == ["Hero", "Hero 2"]
    for count in ("0", "7", "1000000000", "9" * 30):  # bounded before any list is made
        none = client.post("/campaigns", data={**form, "name": "none", "heroes": count})
        assert none.status_code == 400


def test_the_creator_shows_pictures_from_the_rules_pack(client: TestClient, tmp_path: Path) -> None:
    """D-121: a rules pack's ``pictures`` folder, matched to options by name."""
    from aigm.session import picture_slug

    assert picture_slug("Hunting & Fishing") == "hunting-fishing"
    pack = tmp_path / "campaigns" / "rules" / "sample"
    shutil.copytree(Path(__file__).parents[3] / "playtests" / "rules" / "sample", pack)
    (pack / "pictures").mkdir()
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 16
    (pack / "pictures" / "marsh-folk.png").write_bytes(png)
    (pack / "pictures" / "Not Listed.png").write_bytes(png)  # not a pack picture name
    (pack / "pictures" / "broken.png").write_text("not a picture")
    token = login(client)
    form = {"csrf": token, "name": "made", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data={**form, "build": "on"})
    url = "/campaigns/made/create/player"
    picture = "/campaigns/made/rules/pictures/marsh-folk.png"
    page = client.get(f"{url}?step=kin&pick=marsh-folk").text
    # With no card picture, the card shows the large one, scaled down whole.
    assert f'<span class="card-picture"><img src="{picture}"' in page
    assert f'<img class="option-portrait" src="{picture}"' in page
    assert page.count("card-picture") == 1  # the other kin keep their initial
    shown = client.get(picture)
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/png"
    for missing in ("broken.png", "nope.png", "Not%20Listed.png", "rules.toml"):
        assert client.get(f"/campaigns/made/rules/pictures/{missing}").status_code == 404
    (pack / "pictures" / "marsh-folk-card.png").write_bytes(png)
    page = client.get(f"{url}?step=kin").text
    assert (
        '<span class="card-picture"><img src="/campaigns/made/rules/pictures/marsh-folk-card.png"'
        in page
    )
    client.post("/logout", data={"csrf": token})
    assert client.get(picture, follow_redirects=False).status_code != 200


def test_card_pictures_keep_their_pack_sizes(client: TestClient, tmp_path: Path) -> None:
    """D-131: ``pictures/sizes.toml`` sets each card picture's size; the largest fills its frame."""
    pack = tmp_path / "campaigns" / "rules" / "sample"
    shutil.copytree(Path(__file__).parents[3] / "playtests" / "rules" / "sample", pack)
    (pack / "pictures").mkdir()
    for kin in ("marsh-folk", "hill-folk"):
        (pack / "pictures" / f"{kin}.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 16)
    (pack / "pictures" / "sizes.toml").write_text("marsh-folk = 0.8\nhill-folk = 1.1\n")
    token = login(client)
    form = {"csrf": token, "name": "made", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data={**form, "build": "on"})
    page = client.get("/campaigns/made/create/player?step=kin&pick=marsh-folk").text
    pictures = "/campaigns/made/rules/pictures"
    assert (
        f'<span class="card-picture" style="--scale: 0.727"><img src="{pictures}/marsh-folk' in page
    )
    assert (
        '<span class="card-picture"><img src="/campaigns/made/rules/pictures/hill-folk.png"' in page
    )
    assert "--scale" not in page.split('class="portrait-frame"')[1].split("</span>")[0]
    (pack / "pictures" / "sizes.toml").write_text("marsh-folk = ")  # unreadable: ignored
    page = client.get("/campaigns/made/create/player?step=kin").text
    assert "--scale" not in page


def test_the_creator_shows_variants_as_one_card(client: TestClient, tmp_path: Path) -> None:
    """D-126: professions in one group share a card; the facing page lists the variants."""
    pack = tmp_path / "campaigns" / "rules" / "sample"
    shutil.copytree(Path(__file__).parents[3] / "playtests" / "rules" / "sample", pack)
    rules = pack / "rules.toml"
    text = rules.read_text()
    for job in ("ferryhand", "tide-witch"):
        head = f"[creation.professions.{job}]\n"
        text = text.replace(head, head + 'group = "Tide"\n')
    rules.write_text(text)
    (pack / "pictures").mkdir()
    (pack / "pictures" / "tide.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 16)
    token = login(client)
    form = {"csrf": token, "name": "made", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data={**form, "build": "on"})
    url = "/campaigns/made/create/player"
    page = client.get(f"{url}?step=profession").text
    assert '<span class="option-name">Tide</span>' in page
    assert '<span class="option-note">2 choices</span>' in page
    assert '<span class="option-name">Tide-witch</span>' not in page
    assert '<span class="option-name">drifter</span>' in page
    page = client.get(f"{url}?step=profession&pick=tide-witch").text
    assert "<h2>Tide</h2>" in page and "Tide: choose one" in page
    assert page.count('<li><a class="variant') == 2
    assert 'value="tide-witch">Choose witch</button>' in page
    assert 'value="ferryhand">' not in page  # only the variant shown has the button
    # The group's picture serves both variants.
    assert '<img class="option-portrait" src="/campaigns/made/rules/pictures/tide.png"' in page


class _LuckBar:
    """A made-up ruleset bar: the plate knows no d20 names (issue #282)."""

    def __init__(self, inner: object) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> object:
        return getattr(self._inner, name)

    def bars(self, character: dict) -> tuple:
        from aigm.ruleset import Bar

        return (Bar("Luck", 2, 5),)


def test_party_plates_show_the_rulesets_extra_bars(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from aigm.session import campaign as campaign_module

    token = login(client)
    create_campaign(client, token, "plain")
    assert "extra-bar" not in client.get("/campaigns/plain").text  # simple_d6 has none
    real = campaign_module.load_ruleset
    monkeypatch.setattr(campaign_module, "load_ruleset", lambda *a, **k: _LuckBar(real(*a, **k)))
    page = client.get("/campaigns/plain").text
    assert "<span>2/5 Luck</span>" in page and 'aria-label="Rowan Luck"' not in page
    assert 'Luck"></meter>' in page
    monkeypatch.setattr(campaign_module, "load_ruleset", real)
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    form = {"csrf": token, "name": "d20", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data=form)
    assert "<span>9/9 WP</span>" in client.get("/campaigns/d20").text


def test_the_character_sheet_lists_items_with_usage_examples(
    client: TestClient, tmp_path: Path
) -> None:
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {"csrf": token, "name": "bag", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data=form)
    path = tmp_path / "campaigns" / "bag.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["items"] = {"Flask of oil": 2, "Rope": 1}
        state["entities"]["player"]["coins"] = {"crown": 1, "penny": 4}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    page = client.get("/campaigns/bag").text
    assert "<summary>Flask of oil × 2</summary>" in page
    assert "I throw the flask of oil at the wolf" in page
    assert "<span>Rope</span>" in page and "<dt>Items</dt>" not in page
    assert '<p class="coins">1 crown, 4 penny</p>' in page and "<dt>Coins</dt>" not in page
    # Items are a tab of the sheet (D-175).
    sheet = page.split('id="character-sheet"', 1)[1].split("</dialog>", 1)[0]
    items = sheet.split('<h3 class="sheet-title">Items</h3>', 1)[1].split('class="sheet-panel"')[0]
    assert "<span>Rope</span>" in items


def test_the_items_drawer_shows_gear_by_slot_and_moves_a_weapon(
    client: TestClient, tmp_path: Path
) -> None:
    """Issue #582: the load first, then one line per item under its slot; Take in hand and
    Put away go to the ruleset, and the drawer shows the new state."""
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {
        "csrf": token,
        "name": "slots",
        "ruleset": "d20",
        "character": "Wren",
        "rules": "sample",
    }
    client.post("/campaigns", data=form)
    path = tmp_path / "campaigns" / "slots.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(at_hand=["Spear"], items={"Rope": 1, "Greataxe": 1})
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))

    def drawer() -> str:
        page = client.get("/campaigns/slots").text
        sheet = page.split('id="character-sheet"', 1)[1]
        return sheet.split('<h3 class="sheet-title">Items</h3>', 1)[1].split('class="sheet-panel"')[
            0
        ]

    items = drawer()
    order = [items.index(w) for w in (" Load</span>", ">Worn<", ">In hand<", ">At hand<", ">Pack<")]
    assert order == sorted(order)
    assert 'value="gear:stow:"' in items and 'value="gear:draw:Spear"' in items
    assert "at_hand" not in items and "gear:take" not in items  # the hand is full
    client.post(
        "/campaigns/slots/press",
        data={"csrf": token, "button": "gear:stow:", "actor": "player"},
    )
    items = drawer()
    pack = items.split(">Pack<", 1)[1]
    # A pack weapon row keeps its button behind a tap, inside the row's details.
    assert "<details><summary>Greataxe</summary><form" in pack
    assert 'value="gear:take:Greataxe"' in pack
    slots = {s["title"]: s["rows"] for s in state_of(client, "slots")["heroes"][0]["gear"]["slots"]}
    assert "gear:take:Greataxe" in [row["move"]["id"] for row in slots["Pack"] if row["move"]]
    page = client.get("/campaigns/slots").text
    assert "Put away: Sword" in page and "I put my weapon away" not in page
    client.post(
        "/campaigns/slots/press",
        data={"csrf": token, "button": "gear:draw:Spear", "actor": "player"},
    )
    items = drawer()
    hand = items.split(">In hand<", 1)[1].split(">At hand<", 1)[0]
    assert "Spear" in hand and "Sword" not in hand
    assert 'value="gear:draw:Sword"' in items


def test_item_changes_show_under_the_turn(client: TestClient, tmp_path: Path) -> None:
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {"csrf": token, "name": "sip", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data=form)
    with closing(sqlite3.connect(tmp_path / "campaigns" / "sip.sqlite3")) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["items"] = {"Healing draught": 2}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    set_testing_mode(client, token, True, "sip")
    action = '{"kind":"use_item","params":{"item":"Healing draught"}}'
    client.post("/campaigns/sip/turn", data={"action": action, "csrf": token})
    page = client.get("/campaigns/sip").text
    assert '<li class="loss">− 1 Healing draught <span class="muted">· Wren</span></li>' in page
    assert "item-notes" in client.get("/campaigns/sip/story").text
    (turn,) = state_of(client, "sip")["turns"]
    assert turn["items"] == [{"who": "Wren", "item": "Healing draught", "count": -1}]


def test_the_abilities_drawer_uses_an_ability(client: TestClient, tmp_path: Path) -> None:
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {"csrf": token, "name": "gift", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data=form)
    assert 'id="open-abilities"' not in client.get("/campaigns/gift").text
    with closing(sqlite3.connect(tmp_path / "campaigns" / "gift.sqlite3")) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["abilities"] = ["Stout", "Reed-sense", "Scent of prey"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    page = client.get("/campaigns/gift").text
    assert 'id="open-abilities"' in page and "Always on." in page
    use = page.index('name="button" value="ability:Reed-sense"')
    other = page.index("Used another way (1)")
    assert use < other < page.index("Always on.") < page.index("Not possible now (1)")  # #584
    assert '<details class="fight-locked">\n            <summary>Used another way' in page
    assert "<strong>Scent of prey</strong> · 1 WP: " in page and "Nobody here to mark." in page
    assert 'value="ability:Scent of prey"' not in page
    rows = {row["name"]: row for row in state_of(client, "gift")["heroes"][0]["abilities"]}
    assert rows["Reed-sense"]["use"]["enabled"] and rows["Stout"]["use"] is None
    assert rows["Scent of prey"]["use"]["reason"] == "Nobody here to mark."
    set_testing_mode(client, token, True, "gift")
    client.post(
        "/campaigns/gift/press",
        data={"csrf": token, "button": "ability:Reed-sense", "actor": "player"},
    )
    assert "I use Reed-sense" in client.get("/campaigns/gift/story").text


def _board_campaign(tmp_path: Path, picture: bool = False) -> Path:
    """A d20 campaign in the board-road setting, in a fight on the road's board (D-120)."""
    root = Path(__file__).parents[3] / "playtests"
    data = tmp_path / "campaigns"
    shutil.copytree(root / "rules" / "sample", data / "rules" / "sample")
    pack = shutil.copytree(root / "settings" / "board-road", data / "settings" / "board-road")
    if picture:
        (pack / "road.png").write_bytes(PNG)
        manifest = pack / "setting.toml"
        manifest.write_text(
            manifest.read_text().replace(
                'place = "forest_road"', 'place = "forest_road"\npicture = "road.png"'
            )
        )
    path = data / "road.sqlite3"
    CampaignSession.create(
        path,
        "d20",
        "Wren",
        3,
        providers_factory=fake_providers,
        rules_pack="sample",
        data_dir=data,
        setting_id="board-road",
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        orc = {"kind": "character", "name": "Orc", "hp": 6, "max_hp": 6}
        state["entities"]["orc"] = orc
        state["scene"]["present"] = [*state["scene"]["present"], "orc"]
        board = load_setting_pack(pack).boards[0].to_json()
        state["fight"] = {
            "round": 1,
            "pcs": ["player"],
            "fighters": ["player", "orc"],
            "cards": {"player": 1, "orc": 2},
            "joining": [],
            "board": {**board, "size": 2, "at": {"player": [2, 2], "orc": [12, 2]}},
        }
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return path


def test_the_play_page_shows_the_fight_board(client: TestClient, tmp_path: Path) -> None:
    _board_campaign(tmp_path)
    login(client)
    page = client.get("/campaigns/road")
    assert page.status_code == 200 and 'class="board-svg"' in page.text
    assert "Board · The rutted road" in page.text
    assert "Wren at C3 (acting now)" in page.text and "Orc at M3" in page.text
    assert 'class="b-reach"' in page.text  # Wren may still move this turn
    assert '<i class="key tag"></i>cramped' in page.text
    assert client.get("/campaigns/road/board/rutted_road/picture").status_code == 404
    plain = client.get("/settings/board-road/boards/beech_glade.svg")
    assert plain.status_code == 200 and plain.headers["content-type"].startswith("image/svg")
    assert "<text" not in plain.text and 'class="b-wall"' in plain.text
    assert client.get("/settings/board-road/boards/nowhere.svg").status_code == 404


def test_the_narrators_fight_rules_stay_out_of_the_screen_data(
    client: TestClient, tmp_path: Path
) -> None:
    path = _board_campaign(tmp_path)
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        db.execute("UPDATE campaign SET initial_state = ?", (raw.replace("[12, 2]", "[3, 2]"),))
    login(client)
    api = "/api/v1/campaigns/road"
    played = client.post(f"{api}/press", json={"button": "attack", "option": "orc"}).json()
    while played["waiting"]:
        played = client.post(f"{api}/choose", json={}).json()
    session = CampaignSession.open(
        path, providers_factory=fake_providers, data_dir=tmp_path / "campaigns"
    )
    assert "Narrate this fight" in session.history()[-1].outcome
    assert "Narrate this fight" not in json.dumps([state_of(client, "road"), played])


ROAD = "/api/v1/campaigns/road"


def _two_players(
    client: TestClient, tmp_path: Path, change: Callable[[dict], None] = lambda state: None
) -> dict[str, TestClient]:
    """Wren and Bo in the road fight, each with a player of their own, signed in (D-410)."""
    path = _board_campaign(tmp_path)
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["bo"] = {**state["entities"]["player"], "name": "Bo"}
        state["entities"]["orc"].update(attack=19, damage=2)
        state["party"] = ["player", "bo"]
        state["scene"]["present"].append("bo")
        fight = state["fight"]
        fight.update(pcs=["player", "bo"], fighters=["player", "orc", "bo"])
        fight["cards"] = {"player": 1, "orc": 2, "bo": 3}
        fight["board"]["at"] = {"player": [2, 2], "orc": [11, 2], "bo": [12, 2]}
        change(state)
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    sign_in(client)
    devices = {}
    for hero in ("player", "bo"):
        made = client.post("/api/v1/players", json={"name": f"Plays {hero}"}).json()
        seat = f"/api/v1/players/{made['player']['id']}/seat"
        client.post(seat, json={"campaign": "road", "heroes": [hero]})
        devices[hero] = TestClient(client.app, base_url="https://testserver")
        devices[hero].post("/api/v1/login", json={"key": made["key"]})
    return devices


def test_in_a_fight_only_the_hero_it_concerns_may_act(client: TestClient, tmp_path: Path) -> None:
    """On another hero's turn a player waits, and only the hero a blow lands on picks how to
    meet it."""
    devices = _two_players(client, tmp_path)
    assert state_of(devices["player"], "road")["panel"]["buttons"]
    assert state_of(devices["bo"], "road")["panel"] is None
    early = devices["bo"].post(f"{ROAD}/press", json={"button": "hold", "hero": "bo"})
    assert early.status_code == 403 and early.json()["detail"] == "It is Wren's turn."
    held = devices["player"].post(f"{ROAD}/press", json={"button": "hold"}).json()
    assert held["waiting"]["defence"]
    assert all(choice["heroes"] == ["bo"] for choice in held["waiting"]["choices"])
    for body in ({}, {"choice": "take"}):
        refused = devices["player"].post(f"{ROAD}/choose", json=body)
        assert refused.status_code == 403 and "another player" in refused.json()["detail"]
    settled = devices["bo"].post(f"{ROAD}/choose", json={"choice": "take"})
    assert settled.status_code == 200 and settled.json()["waiting"] is None
    assert settled.json()["turn_of"] == "bo"


def _near(state: dict) -> None:
    state["fight"]["board"]["at"]["orc"] = [3, 2]


@pytest.mark.parametrize(
    "press",
    [
        {"button": "attack", "option": '["orc", null, "bo"]'},  # Bo helps: his turn
        {"button": "wait", "option": "bo"},  # Bo's initiative card
    ],
)
def test_nobody_spends_another_players_turn(
    client: TestClient, tmp_path: Path, press: dict
) -> None:
    devices = _two_players(client, tmp_path, _near)
    refused = devices["player"].post(f"{ROAD}/press", json=press)
    line = "Bo would pay for that, and is someone else's hero."
    assert refused.status_code == 200 and refused.json()["notice"].endswith(line)
    rolls = [roll["label"] for turn in refused.json()["turns"] for roll in turn["rolls"]]
    assert not [label for label in rolls if label.startswith("Wren")]
    # The owner acts for the whole party.
    allowed = client.post(f"{ROAD}/press", json=press).json()
    assert "would pay" not in (allowed["notice"] or "")


@pytest.mark.parametrize("sender", ["player", "owner"])
def test_nobody_sends_in_another_players_animal_companion(
    client: TestClient, tmp_path: Path, sender: str
) -> None:
    """Its owner pays WP for its attack, so Wren's player can't order it; the server's owner,
    who acts for everyone, can."""
    name = next(n for n, a in RS.pack.abilities.items() if a.effect == "animal_companion")

    def tamed(state: dict) -> None:
        _near(state)
        chars = state["entities"]
        chars["bo"].update(abilities=[name], wp=9, max_wp=9)
        pet = {"name": "Fang", "creature": "animal", "companion": True}
        bond = {"agreed_by": "bo", "approves": "Meat.", "disapproves": "Fire.", "goal": "Eat."}
        pet["companionship"] = {**bond, "step": 0}
        chars["wolf"] = {**chars["player"], **pet, "pet_of": {"owner": "bo", "ability": name}}
        state["scene"]["present"].append("wolf")
        state["fight"]["board"]["at"]["wolf"] = [3, 3]

    devices = _two_players(client, tmp_path, tamed)
    order = {"actor": "wolf", "kind": "attack", "params": {"target": "orc"}}
    text = json.dumps({"kind": "crouch", "params": {}, "also": [order]})
    device = devices.get(sender, client)
    sent = device.post(f"{ROAD}/turn", json={"text": text})
    assert sent.status_code == 200
    while (waiting := sent.json()["waiting"]) is not None:
        assert waiting["choices"]
        sent = client.post(f"{ROAD}/choose", json={})
    with MemoryStore(tmp_path / "campaigns" / "road.sqlite3") as store:
        (event,) = store.iter_events()
    paid = [d.value for d in event.resolution.deltas if d.target == "bo" and d.path == "wp"]
    assert len(paid) == (1 if sender == "owner" else 0)


def test_a_players_turn_replays_with_the_heroes_they_had(
    client: TestClient, tmp_path: Path
) -> None:
    devices = _two_players(client, tmp_path, _near)
    order = {"kind": "attack", "actor": "player", "params": {"target": "orc", "helper": "bo"}}
    sent = devices["player"].post(f"{ROAD}/turn", json={"text": json.dumps(order)})
    assert "Bo would pay for that" in sent.json()["notice"]
    path = tmp_path / "campaigns" / "road.sqlite3"
    session = CampaignSession.open(
        path, providers_factory=fake_providers, data_dir=tmp_path / "campaigns"
    )
    with MemoryStore(path) as store:
        (event,) = store.iter_events()
        _, _, lead, start = store.load_campaign()

    def again(event: Event) -> Event:
        with MemoryStore(":memory:") as scratch:
            prompts = TurnPrompts.load()
            return replay(
                event,
                start,
                ruleset=session.ruleset,
                memory=scratch,
                prompts=prompts,
                player_id=lead,
            ).event

    assert event.heroes == ("player",)
    assert (same := again(event)).rolls == event.rolls and same.resolution == event.resolution
    assert again(replace(event, heroes=None)).rolls != event.rolls  # the seat is what differs


def test_a_guardian_answers_for_themselves(client: TestClient, tmp_path: Path) -> None:
    """Drawing the blow onto Bo is Bo's pick, and costs Bo's WP; meeting it is Wren's."""

    def guarded(state: dict) -> None:
        state["entities"]["bo"]["abilities"] = ["Bodyguard"]
        state["fight"]["cards"] = {"orc": 1, "player": 2, "bo": 3}
        state["fight"]["board"]["at"] = {"player": [2, 2], "orc": [3, 2], "bo": [2, 3]}

    devices = _two_players(client, tmp_path, guarded)
    held = devices["player"].post(f"{ROAD}/press", json={"button": "hold"}).json()
    whose = {choice["id"]: choice["heroes"] for choice in held["waiting"]["choices"]}
    assert whose["swap:Bodyguard"] == ["bo"] and whose["take"] == ["player"]
    guard = {"choice": "swap:Bodyguard", "option": "bo"}
    assert devices["player"].post(f"{ROAD}/choose", json=guard).status_code == 403
    for body in ({}, {"choice": "take"}):
        assert devices["bo"].post(f"{ROAD}/choose", json=body).status_code == 403
    assert devices["bo"].post(f"{ROAD}/choose", json=guard).status_code == 200


@pytest.mark.parametrize("pick", [{}, {"choice": "let"}])
@pytest.mark.parametrize("fighting", [True, False])
def test_only_those_who_could_counter_a_spell_let_it_come(
    client: TestClient, tmp_path: Path, fighting: bool, pick: dict
) -> None:
    """The witch's spell at Wren can only be countered by Bo, so that pick is Bo's. In a
    fight Wren's player is then still asked how Wren meets it."""

    def casters(state: dict) -> None:
        fight = state["fight"]
        fight["fighters"][1], fight["cards"]["witch"] = "witch", fight["cards"].pop("orc")
        fight["board"]["at"] = {"player": [2, 2], "witch": [3, 2], "bo": [2, 3]}
        state["fight"] = fight if fighting else None
        for hero, name in (("player", "Wren"), ("bo", "Bo")):
            state["entities"][hero].update(_mage(name=name))
        state["entities"]["player"].update(spells=[], prepared=[])
        state["entities"]["witch"] = {"kind": "character", "name": "Witch"}
        state["entities"]["witch"] = _witch(state)
        state["scene"]["present"] = ["player", "bo", "witch"]

    devices = _two_players(client, tmp_path, casters)
    params = {"caster": "witch", "reason": "hates", "spell": "Brine dart", "target": "player"}
    text = json.dumps({"kind": "npc_cast", "params": params})
    held = devices["player"].post(f"{ROAD}/turn", json={"text": text}).json()
    assert {hero for c in held["waiting"]["choices"] for hero in c["heroes"]} == {"bo"}
    for body in ({}, {"choice": "let"}):
        assert devices["player"].post(f"{ROAD}/choose", json=body).status_code == 403
    let = devices["bo"].post(f"{ROAD}/choose", json=pick)
    assert let.status_code == 200
    if not fighting:
        assert let.json()["waiting"] is None
        return
    offered = {c["id"]: c["heroes"] for c in let.json()["waiting"]["choices"]}
    assert offered == dict.fromkeys(("dodge", "parry", "take"), ["player"])
    assert devices["bo"].post(f"{ROAD}/choose", json={}).status_code == 403
    assert devices["player"].post(f"{ROAD}/choose", json={"choice": "take"}).status_code == 200


def test_a_board_with_artwork_draws_it_under_the_markers(
    client: TestClient, tmp_path: Path
) -> None:
    _board_campaign(tmp_path, picture=True)
    login(client)
    page = client.get("/campaigns/road")
    assert '<image href="/campaigns/road/board/rutted_road/picture"' in page.text
    # The picture alone shows the walls: no wall fill and no wall legend key.
    assert 'class="b-art-wall"' in page.text and 'class="b-wall"' not in page.text
    assert "key wall" not in page.text
    state = state_of(client, "road")
    board = state["board"]
    assert (board["grid"], board["width"], board["height"], board["cell_meters"]) == (
        "square",
        14,
        6,
        2,
    )
    wren, orc = board["pieces"]
    assert (wren["at"], wren["current"], wren["party"]) == ([2, 2], True, True)
    assert (orc["name"], orc["at"], orc["party"]) == ("Orc", [12, 2], False)
    assert board["reach"] and "cramped" in {cell["name"] for cell in board["cells"]}
    assert board["picture"] == "/campaigns/road/board/rutted_road/picture"
    assert state["in_fight"] and state["turn_of"] == "player" and state["panel"]["buttons"]
    art = client.get("/campaigns/road/board/rutted_road/picture")
    assert art.status_code == 200 and art.content == PNG


def test_the_people_tab_groups_foes_and_marks_the_dead(client: TestClient, tmp_path: Path) -> None:
    """Issue #453: each person's role shows, foes have their own group and the dead are
    marked; a badge for "the innkeeper" shows "I", not "T"."""
    path = _board_campaign(tmp_path)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        here = state["scene"]["location"]
        state["entities"]["orc"].update(last_place=here, dead=True)
        state["entities"]["keeper"] = {
            "kind": "character",
            "label": "the innkeeper",
            "role": "innkeeper",
            "last_place": here,
        }
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    login(client)
    people = client.get("/campaigns/road/people").text
    met, foes = people.split('<h2 class="people-group">Foes</h2>', 1)
    assert '<h2 class="people-group">People you met</h2>' in met
    assert 'id="person-keeper"' in met and 'id="person-orc"' not in met
    assert '<span class="face" aria-hidden="true">I</span>' in met
    assert '<p class="profile-meta"><span>innkeeper</span></p>' in met
    assert '<li class="person dead" id="person-orc">' in foes
    assert '<span class="down-word">Dead</span>' in foes


def test_a_foe_met_gets_a_portrait_from_the_people_tab_and_on_the_board(
    client: TestClient, tmp_path: Path
) -> None:
    """D-153: NPCs and foes the player has met can have an uploaded portrait."""
    path = _board_campaign(tmp_path)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["orc"]["last_place"] = state["scene"]["location"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    token = login(client)
    people = client.get("/campaigns/road/people").text
    assert "<summary>Portrait</summary>" in people and "Portrait of Orc" in people
    assert 'action="/campaigns/road/portrait?back=people&amp;person=orc#person-orc"' in people
    assert 'class="b-outline"' not in client.get("/campaigns/road").text

    uploaded = client.post(
        "/campaigns/road/portrait?back=people",
        data={"csrf": token, "character": "orc"},
        files={"picture": ("orc.png", PNG, "image/png")},
        follow_redirects=False,
    )
    assert uploaded.status_code == 303
    assert uploaded.headers["location"] == "/campaigns/road/people#person-orc"
    people = client.get("/campaigns/road/people").text
    assert '<img class="plate-portrait" src="/campaigns/road/portrait/orc"' in people
    assert "Replace portrait" in people and "Remove portrait" in people
    assert client.get("/campaigns/road/portrait/orc").content == PNG

    # The portrait opens the person's profile: the picture and what the People tab shows.
    assert 'data-opens="profile-orc" aria-haspopup="dialog">' in people
    profile = people.split('<dialog class="drawer profile" id="profile-orc"', 1)[1]
    profile = profile.split("</dialog>", 1)[0]
    assert (
        '<img class="profile-picture" loading="lazy" src="/campaigns/road/portrait/orc"' in profile
    )
    assert '<h2 id="profile-name-orc">Orc</h2>' in profile and 'aria-label="Orc HP"' in profile
    assert "Upload portrait" not in profile and "Replace portrait" not in profile

    play = client.get("/campaigns/road").text
    # On the play page the foe's plate portrait opens the same profile; a hero's does not.
    assert 'data-opens="profile-orc" aria-haspopup="dialog" aria-label="About Orc">' in play
    assert (
        play.count("data-opens=") == 1 and '<dialog class="drawer profile" id="profile-orc"' in play
    )
    assert '<img class="plate-portrait" src="/campaigns/road/portrait/orc"' in play
    # A companion's card is a party card, but they have no Sheet: the portrait opens the profile.
    with sqlite3.connect(path) as db:
        state["entities"]["orc"]["companion"] = True
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    before = client.get("/campaigns/road").text.split('data-opens="profile-orc"', 1)[0]
    assert 'class="name-plate in-party' in before.rsplit("<li", 1)[1]
    with sqlite3.connect(path) as db:
        del state["entities"]["orc"]["companion"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    # The board marker shows the picture, clipped to the foe's square, with its mark on a badge.
    assert '<image href="/campaigns/road/portrait/orc"' in play
    assert 'class="b-foe b-outline"' in play and 'class="b-mark b-badge"' in play
    assert "Orc at M3" in play

    refused = client.post(
        "/campaigns/road/portrait?back=people",
        data={"csrf": token, "character": "orc"},
        files={"picture": ("orc.png", b"<svg></svg>", "image/png")},
    )
    assert refused.status_code == 400 and "Choose a PNG, JPEG or WebP picture." in refused.text
    assert '<details class="person-portrait" open>' in refused.text
    # Too big to read: the card comes from the address, so the error shows on it.
    big = b"\x89PNG\r\n\x1a\n" + b"0" * 2_100_000
    huge = client.post(
        "/campaigns/road/portrait?back=people&person=orc",
        data={"csrf": token, "character": "orc"},
        files={"picture": ("orc.png", big, "image/png")},
    )
    assert huge.status_code == 413 and "2 MB or smaller" in huge.text
    assert '<details class="person-portrait" open>' in huge.text

    # Once the orc is no longer on the People tab, its picture can still be removed.
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        del state["entities"]["orc"]["last_place"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    assert "Portrait of Orc" not in client.get("/campaigns/road/people").text
    removed = client.post(
        "/campaigns/road/portrait?back=people",
        data={"csrf": token, "character": "orc", "remove": "on"},
        follow_redirects=False,
    )
    assert removed.headers["location"] == "/campaigns/road/people#person-orc"
    assert client.get("/campaigns/road/portrait/orc").status_code == 404


def test_someone_never_met_gets_no_portrait(client: TestClient, tmp_path: Path) -> None:
    _board_campaign(tmp_path)  # the orc is in the scene but has no last known place yet
    token = login(client)
    refused = client.post(
        "/campaigns/road/portrait?back=people",
        data={"csrf": token, "character": "orc"},
        files={"picture": ("orc.png", PNG, "image/png")},
    )
    assert refused.status_code == 400 and "Unknown character." in refused.text
    assert client.get("/campaigns/road/portrait/orc").status_code == 404


def test_no_board_no_board_section(client: TestClient, tmp_path: Path) -> None:
    path = _board_campaign(tmp_path)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        del state["fight"]["board"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    login(client)
    assert 'class="board-svg"' not in client.get("/campaigns/road").text


def test_a_refused_action_shows_the_rules_reason(client: TestClient, tmp_path: Path) -> None:
    """The rules' own reason, not "try rephrasing" (#559); a model slip stays generic."""
    data = tmp_path / "campaigns"
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample", data / "rules" / "sample"
    )
    path = data / "mage.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 3, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        wren = state["entities"]["player"]
        wren["skills"]["Tidecraft"] = 12
        wren.update(spells=["Read the tide"], prepared=["Read the tide"], at_hand=["Hookblade"])
        wren["items"] = {**wren.get("items", {}), "Hookblade": 1, "Spellbook": 1}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    token = login(client)
    cast = '{"kind":"cast","params":{"spell":"Read the tide"}}'
    page = client.post("/campaigns/mage/turn", data={"action": cast, "csrf": token})
    text = unescape(page.text)
    assert "Not possible now. Wren: no magic with the Hookblade at hand." in text
    assert INTENT_ERROR_MESSAGE not in text

    slip = '{"kind":"test","params":{"skill":"Sneaking","helper":"goblin_9"}}'
    page = client.post("/campaigns/mage/turn", data={"action": slip, "csrf": token})
    text = unescape(page.text)
    notice = text.split('class="notice" role="alert">')[1].split("<")[0]
    assert notice == INTENT_ERROR_MESSAGE


def test_things_to_take_show_under_the_story_and_in_the_inventory(
    client: TestClient, tmp_path: Path
) -> None:
    """Issue #569: plain finds with Take all and Take one, a special find's card, and a
    carried special item marked in the inventory."""
    data = tmp_path / "campaigns"
    shutil.copytree(
        Path(__file__).parents[3] / "playtests" / "rules" / "sample", data / "rules" / "sample"
    )
    path = data / "loot.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 3, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["camp"] = {
            "kind": "place",
            "name": "Camp",
            "scale": "location",
            "items": {"Rope": 2, "unusual sword": 1},
        }
        state["scene"]["location"] = "camp"
        state["entities"]["player"]["items"] = {"Varga's Thorn": 1}
        thug = {"kind": "character", "name": "Thug", "hp": 0, "weapon": "Club"}
        state["entities"]["thug"] = thug
        state["scene"]["present"].append("thug")
        blade = {"category": "weapon", "item": "Sword", "effect": "damage_bonus"}
        state["campaign"] = {
            "finds": {
                "unusual sword": {**blade, "card": "a", "name": None, "history": None},
                "Varga's Thorn": {
                    **blade,
                    "card": "b",
                    "effect": "spell",
                    "spell": "Still water",
                    "name": "Varga's Thorn",
                    "history": "It broke the siege of the mill.",
                },
            }
        }
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    login(client)
    page = client.get("/campaigns/loot").text
    assert 'aria-label="Things to take"' in page
    assert "Found: Rope × 2" in page and "Loot from Thug: Club" in page
    assert 'value="I take everything here: 2 Rope, the Club from Thug."' in page
    assert 'value="I pick up 2 Rope."' in page
    assert "<select" not in page.split('aria-label="Things to take"')[1].split("</section>")[0]
    assert ">Take 2 Rope<" in page or ">Take Rope" in page
    assert "<strong>Unusual sword</strong>" in page and "Weapon · Sword" in page
    assert "+1 damage" in page and "Sword · damage" in page and "Leave it" in page
    # The carried find: its name, the Special mark, its kind, and a spell not yet known.
    assert 'Varga&#39;s Thorn <span class="roll-badge">Special</span>' in page
    assert "Holds a spell, not yet known" in page and "Still water" not in page
    state = state_of(client, "loot")
    assert {"name": "Rope × 2", "take": "I pick up 2 Rope."} in state["loot"]["things"]
    assert state["loot"]["specials"][0]["title"] == "Unusual sword"
    (thorn,) = state["heroes"][0]["items"]
    assert thorn["special"]["history"] == "It broke the siege of the mill."
    assert "Still water" not in json.dumps(state)
    assert "It broke the siege of the mill." in page

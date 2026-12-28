"""The data interface that the browser and desktop screens use (D-408)."""

import json
import re
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_web import ACTION, PNG, csrf

from aigm import registry
from aigm.session import CampaignSession, fake_providers
from aigm.web.markup import narration_data
from conftest import PASSWORD

RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
CARD = "title outcome good subtitle tags parts versus health notes dice"
BUTTON = "id label enabled reason group roll why options"
FIND = "title kind history effect compare take"
TURN = {
    "": "turn actor words narration test attacks rolls cards items entered",
    "narration": "speaker manner runs",
    "narration.runs": "text bold italic",
    "test": "text odds success notes",
    "test.notes": "label value",
    "attacks": "attacker target hit damage",
    "rolls": "label sides results",
    "cards": CARD,
    "cards.parts": "label total lines",
    "cards.parts.lines": "label value",
    "cards.versus": "target roll margin good",
    "cards.health": "name before after most",
    "cards.dice": "sides face",
    "items": "who item count",
    "entered": "id name description",
}


def _under(path: str, rows: dict[str, str]) -> dict[str, str]:
    return {f"{path}.{key}".rstrip("."): names for key, names in rows.items()}


KEYS = {
    "": "campaign notice making game turn opening ended successors in_fight turn_of acting time "
    "place inside present heroes turns waiting panel board loot jobs rumors bonds bond_levels "
    "details asks_for_detail has_map",
    "game": "id name",
    "successors": "id name",
    "time": "text part",
    "time.part": "now of",
    "place": "id name description danger",
    "inside": "id name description",
    "present": "id name role description standing health foe companion dead portrait",
    "present.health": "now most",
    "heroes": "id name health bars dead portrait sheet items coins gear abilities",
    "heroes.health": "now most",
    "heroes.bars": "label now most",
    "heroes.sheet": "line conditions boxes sections",
    "heroes.sheet.boxes": "short name value note harmed",
    "heroes.sheet.sections": "title legend groups",
    "heroes.sheet.sections.groups": "title rows",
    "heroes.sheet.sections.groups.rows": "label value mark note",
    "heroes.items": "name count hint special",
    "heroes.items.special": FIND,
    "heroes.items.special.compare": "this yours",
    "heroes.coins": "name count",
    "heroes.gear": "load slots",
    "heroes.gear.load": "label now most",
    "heroes.gear.slots": "title rows",
    "heroes.gear.slots.rows": "name count state move",
    "heroes.gear.slots.rows.move": BUTTON,
    "heroes.gear.slots.rows.move.options": "value label roll why",
    "heroes.abilities": "name text cost note group use",
    "heroes.abilities.use": BUTTON,
    "heroes.abilities.use.options": "value label roll why",
    **_under("turns", TURN),
    "waiting": "turn defence choices",
    **_under("waiting.turn", TURN),
    "waiting.choices": "id label hint options ask enabled reason same_as_going_on",
    "waiting.choices.options": "value label",
    "panel": "heading order buttons log",
    "panel.order": "id name detail health acted",
    "panel.order.health": "now most",
    "panel.buttons": BUTTON,
    "panel.buttons.options": "value label roll why",
    "board": "title grid width height cell_meters cells pieces reach note picture",
    "board.cells": "at kind name",
    "board.pieces": "id name mark party at facing current portrait",
    "loot": "lines things take_all specials",
    "loot.lines": "where things",
    "loot.things": "name take",
    "loot.specials": FIND,
    "loot.specials.compare": "this yours",
    "jobs": "id giver goal asked reward status reason place pinned next_step steps",
    "jobs.steps": "text done_when done",
    "rumors": "text place",
    "bonds": "hero other other_name level line",
    "details": "id name facts",
}
"""The names in version 1 of a campaign's state. Apps already out read them: add names
here, but don't rename or remove one without a new version."""


def check_state(value: object, path: str = "") -> None:
    """The contract every ruleset's screen data keeps: exactly the names in ``KEYS``, and
    plain words without HTML."""
    if isinstance(value, dict):
        assert set(value) == set(KEYS[path].split()), path
        for key, inner in value.items():
            check_state(inner, f"{path}.{key}".lstrip("."))
    elif isinstance(value, list):
        for inner in value:
            check_state(inner, path)
    elif isinstance(value, str):
        assert not re.search(r"</?[a-z]+[ >/]|&(?:lt|gt|amp|#\d+);", value), (path, value)
    if path == "board" and isinstance(value, dict):
        spots = [row["at"] for row in (*value["cells"], *value["pieces"])] + value["reach"]
        assert value["grid"] in ("square", "hex")
        assert all(0 <= x < value["width"] and 0 <= y < value["height"] for x, y in spots)


def sign_in(client: TestClient) -> None:
    assert client.post("/api/v1/login", json={"password": PASSWORD}).json() == {"signed_in": True}


def state_of(client: TestClient, name: str) -> dict:
    response = client.get(f"/api/v1/campaigns/{name}")
    assert response.status_code == 200, response.text
    check_state(response.json())
    return response.json()


@pytest.fixture
def first(client: TestClient, tmp_path: Path) -> str:
    """A signed-in client with a new campaign; gives its address."""
    path = tmp_path / "campaigns" / "first.sqlite3"
    CampaignSession.create(path, "simple_d6", "Rowan", 3, providers_factory=fake_providers)
    sign_in(client)
    return "/api/v1/campaigns/first"


@pytest.mark.parametrize("ruleset", registry.available())
def test_every_ruleset_gives_its_screens_plain_data(
    client: TestClient, tmp_path: Path, ruleset: str
) -> None:
    data = tmp_path / "campaigns"
    pack = None
    if registry.uses_rules_pack(ruleset):
        pack = f"{ruleset}-sample" if (RULES / f"{ruleset}-sample").is_dir() else "sample"
        shutil.copytree(RULES / pack, data / "rules" / pack)
    CampaignSession.create(
        data / "first.sqlite3",
        ruleset,
        "Rowan",
        3,
        providers_factory=fake_providers,
        rules_pack=pack,
        data_dir=data,
    )
    sign_in(client)
    before = state_of(client, "first")
    assert before["game"]["id"] == ruleset and before["turn"] == 0 and before["opening"]
    assert [hero["name"] for hero in before["heroes"]] == ["Rowan"]
    played = client.post("/api/v1/campaigns/first/turn", json={"text": "I look around."})
    assert played.status_code == 200, played.text
    check_state(played.json())
    assert played.json()["turn"] == 1
    assert played.json()["turns"][0]["words"] == "I look around."
    assert played.json()["turns"][0]["narration"][0]["runs"]


def test_the_version_is_public_and_the_rest_needs_a_sign_in(client: TestClient) -> None:
    assert client.get("/api/version").json() == {"interface": 1, "server": None}
    refused = client.get("/api/v1/campaigns", follow_redirects=False)
    assert refused.status_code == 401 and refused.json() == {"detail": "Sign in first."}
    assert refused.headers["cache-control"] == "no-store"
    assert client.get("/api/v1/nothing").status_code == 401
    wrong = client.post("/api/v1/login", json={"password": "wrong"})
    assert wrong.status_code == 401 and wrong.json()["detail"] == "Incorrect password."
    sign_in(client)
    assert client.get("/api/v1/campaigns").json() == {"campaigns": []}
    assert client.post("/api/v1/logout", json={}).json() == {"signed_in": False}
    assert client.get("/api/v1/campaigns").status_code == 401


def test_guessing_the_password_is_slowed_down_across_pages_and_data(client: TestClient) -> None:
    token = csrf(client.get("/login").text)
    for _ in range(5):
        assert client.post("/api/v1/login", json={"password": "wrong"}).status_code == 401
    slowed = client.post("/api/v1/login", json={"password": PASSWORD})
    assert slowed.status_code == 429 and slowed.headers["retry-after"] == "60"
    page = client.post("/login", data={"password": PASSWORD, "csrf": token})
    assert page.status_code == 429


@pytest.mark.parametrize("kind", ["application/x-www-form-urlencoded", "text/plain", ""])
def test_another_website_cannot_play_a_turn(client: TestClient, first: str, kind: str) -> None:
    """A page elsewhere can only send these kinds without the server's leave."""
    sent = client.post(
        f"{first}/turn", content=json.dumps({"text": ACTION}), headers={"Content-Type": kind}
    )
    assert sent.status_code == 415
    asked = client.options(
        f"{first}/turn",
        headers={"Origin": "https://elsewhere.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in asked.headers
    assert state_of(client, "first")["turn"] == 0


def test_a_turn_its_roll_the_story_and_an_undo(
    client: TestClient, first: str, tmp_path: Path
) -> None:
    played = client.post(f"{first}/turn", json={"text": ACTION, "hero": "player"}).json()
    check_state(played)
    path = tmp_path / "campaigns" / "first.sqlite3"
    session = CampaignSession.open(path, providers_factory=fake_providers)
    told = session.history()[-1].outcome  # the narrator's instructions
    assert told and told not in json.dumps(played, ensure_ascii=False)
    (turn,) = played["turns"]
    assert turn["cards"][0]["dice"][0]["sides"] == 6 and turn["rolls"][0]["results"]
    assert played["opening"] and played["notice"] is None
    story = client.get(f"{first}/story", params={"page": 9}).json()
    assert (story["page"], story["pages"], story["total_turns"]) == (1, 1, 1)
    assert story["turns"] == played["turns"]
    back = client.post(f"{first}/undo", json={"turn": 1})
    assert back.status_code == 200 and back.json()["turns"] == []
    again = client.post(f"{first}/undo", json={"turn": 1})
    assert again.status_code == 409 and "undone" in again.json()["detail"]


@pytest.mark.parametrize(
    ("step", "body", "status"),
    [
        ("turn", {"text": "  "}, 400),
        ("turn", {"orders": [{"hero": "nobody", "text": "run"}]}, 400),
        ("turn", {"text": "Fail this turn"}, 503),
        ("turn", {"text": 5}, 422),
        ("press", {}, 422),
        ("press", {"button": "no-such-button"}, 400),
    ],
)
def test_a_refusal_says_why_and_changes_nothing(
    client: TestClient, first: str, step: str, body: dict, status: int
) -> None:
    refused = client.post(f"{first}/{step}", json=body)
    assert refused.status_code == status and isinstance(refused.json()["detail"], str)
    assert "private provider details" not in refused.text
    assert state_of(client, "first")["turn"] == 0


def test_a_person_met_comes_with_what_the_player_knows(
    client: TestClient, first: str, tmp_path: Path
) -> None:
    with closing(sqlite3.connect(tmp_path / "campaigns" / "first.sqlite3")) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["smith"] = {
            "kind": "character",
            "name": "Ada",
            "description": "A tall smith.",
            "secret": "She is the thief.",
            "last_place": state["scene"]["location"] or "forge",
        }
        state["scene"]["present"].append("smith")
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    data = state_of(client, "first")
    (smith,) = data["present"]
    assert (smith["name"], smith["description"]) == ("Ada", "A tall smith.")
    assert "thief" not in json.dumps(data)


def test_missing_and_badly_named_campaigns(client: TestClient, first: str) -> None:
    assert client.get("/api/v1/campaigns/second").status_code == 404
    assert client.get("/api/v1/campaigns/%2e%2e").status_code == 400


def test_a_portrait_comes_as_an_address(client: TestClient, first: str) -> None:
    assert state_of(client, "first")["heroes"][0]["portrait"] is None
    client.post(
        "/campaigns/first/portrait",
        data={"csrf": csrf(client.get("/").text), "character": "player"},
        files={"picture": ("face.png", PNG, "image/png")},
    )
    address = state_of(client, "first")["heroes"][0]["portrait"]
    assert client.get(address).content == PNG


def test_narration_as_data() -> None:
    text = "The *old* gate, 2*3 < **shut**.\n\nMara (quietly): “Go **now**.”"
    prose, speech = narration_data(text)
    assert prose["speaker"] is None
    assert prose["runs"] == [
        {"text": "The ", "bold": False, "italic": False},
        {"text": "old", "bold": False, "italic": True},
        {"text": " gate, 2*3 < ", "bold": False, "italic": False},
        {"text": "shut", "bold": True, "italic": False},
        {"text": ".", "bold": False, "italic": False},
    ]
    assert (speech["speaker"], speech["manner"]) == ("Mara", "quietly")
    assert {"text": "now", "bold": True, "italic": False} in speech["runs"]
    assert narration_data(" \n\n ") == []

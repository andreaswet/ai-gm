"""The data interface that the browser and desktop screens use (D-408)."""

import html
import json
import re
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_web import ACTION, PNG, csrf

from aigm import registry
from aigm.rulesets.simple_d6 import SimpleD6
from aigm.session import CampaignSession, campaign_access, fake_providers, save_portrait
from aigm.session import campaign as campaign_module
from aigm.web.markup import narration_data
from conftest import PASSWORD

RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
CARD = "title outcome good subtitle tags parts versus health notes dice"
BUTTON = "id label enabled reason group roll why options"
FIND = "title kind history effect compare take"
TURN = {
    "": "turn actor words pressed narration test attacks rolls cards items entered",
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


WEATHER = "kind text cover storm rain mist dust wind wind_from wet"

KEYS = {
    "": "campaign notice making game turn opening ended successors in_fight turn_of acting yours "
    "time weather place inside present heroes turns waiting dropped panel board loot jobs rumors "
    "bonds "
    "bond_levels details asks_for_detail has_map",
    "game": "id name",
    "successors": "id name",
    "time": "text part hour",
    "time.part": "now of",
    "weather": "here regions",
    "weather.here": WEATHER,
    "weather.regions": f"id at {WEATHER} squalls",
    "weather.regions.squalls": "id east north size heading speed strength storm",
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
    "waiting": "turn defence choices throw",
    "waiting.throw": "id hero label count sides",
    "dropped": "line words",
    **_under("waiting.turn", TURN),
    "waiting.choices": "id heroes label hint options ask enabled reason same_as_going_on",
    "waiting.choices.options": "value label",
    "panel": "heading order buttons log",
    "panel.order": "id name detail health acted",
    "panel.order.health": "now most",
    "panel.buttons": BUTTON,
    "panel.buttons.options": "value label roll why",
    "board": "title grid width height cell_meters cells pieces reach note picture "
    "areas labels view scale legend",
    "board.cells": "at kind name",
    "board.pieces": "id name mark party helper at facing current states portrait",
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
    found = client.get(f"{first}/story", params={"find": ACTION.upper()}).json()
    assert (found["page"], found["pages"], found["total_turns"]) == (1, 1, 1)
    assert found["turns"][0].pop("excerpt")["match"] and found["turns"] == played["turns"]
    assert client.get(f"{first}/story", params={"find": "zeppelin"}).json()["turns"] == []
    with ThreadPoolExecutor() as pool, campaign_access(path):  # as while a turn is being told
        for asked in ({}, {"find": "look"}, {"since": 1}):
            answer = pool.submit(client.get, f"{first}/story", params=asked).result(timeout=10)
            assert answer.status_code == 200 and answer.json()["total_turns"] in (0, 1)
    assert client.get(f"{first}/story", params={"since": 1}).json()["turns"] == played["turns"]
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


PARTY = "/api/v1/campaigns/party"


class Table:
    """A campaign with Ann, Bo and Cy, the signed-in owner, and other people's devices."""

    def __init__(self, app: FastAPI, owner: TestClient) -> None:
        self.app, self.owner = app, owner

    def device(self, key: str) -> TestClient:
        device = TestClient(self.app, base_url="https://testserver")
        assert device.post("/api/v1/login", json={"key": key}).status_code == 200
        return device

    def invite(self, name: str, heroes: list[str] | None = None) -> tuple[TestClient, str]:
        made = self.owner.post("/api/v1/players", json={"name": name}).json()
        pid = made["player"]["id"]
        if heroes is not None:
            seated = self.owner.post(
                f"/api/v1/players/{pid}/seat", json={"campaign": "party", "heroes": heroes}
            )
            assert seated.status_code == 200, seated.text
        return self.device(made["key"]), pid


@pytest.fixture
def table(client: TestClient, tmp_path: Path) -> Table:
    data = tmp_path / "campaigns"
    for name, (first, *more) in (("party", ("Ann", "Bo", "Cy")), ("secret", ("Di",))):
        CampaignSession.create(
            data / f"{name}.sqlite3",
            "simple_d6",
            first,
            3,
            providers_factory=fake_providers,
            more_names=more,
        )
    sign_in(client)
    return Table(client.app, client)


def test_a_player_sees_only_their_campaigns_and_acts_only_for_their_hero(table: Table) -> None:
    ids = [hero["id"] for hero in state_of(table.owner, "party")["heroes"]]
    ann, bo, cy = ids
    device, pid = table.invite("Mia", [bo])
    assert device.get("/api/v1/me").json() == {"owner": False, "id": pid, "name": "Mia"}
    assert table.owner.get("/api/v1/me").json()["owner"] is True
    rows = device.get("/api/v1/campaigns").json()["campaigns"]
    assert [row["id"] for row in rows] == ["party"]
    assert device.get("/api/v1/campaigns/secret").status_code == 404
    assert device.get("/api/v1/campaigns/secret/story").status_code == 404
    assert device.post("/api/v1/campaigns/secret/turn", json={"text": "Hi"}).status_code == 404

    state = state_of(device, "party")
    assert state["yours"] == [bo] and state["acting"] == bo
    assert state_of(table.owner, "party")["yours"] == ids
    for step, body in (
        ("turn", {"text": "I jump", "hero": ann}),
        ("turn", {"orders": [{"hero": bo, "text": "Wait"}, {"hero": cy, "text": "Jump"}]}),
        ("press", {"button": "anything", "hero": ann}),
    ):
        refused = device.post(f"{PARTY}/{step}", json=body)
        assert refused.status_code == 403 and "isn't yours" in refused.json()["detail"]
    assert state_of(device, "party")["turn"] == 0
    played = device.post(f"{PARTY}/turn", json={"text": ACTION})
    assert played.status_code == 200 and played.json()["turns"][0]["actor"] == "Bo"
    assert device.post(f"{PARTY}/undo", json={"turn": 1}).status_code == 403
    assert table.owner.post(f"{PARTY}/undo", json={"turn": 1}).status_code == 200


def test_words_about_another_players_hero_roll_nothing_for_them(table: Table) -> None:
    """One message may hold several heroes' actions (issue 164), but only the sender's."""
    ann, bo, _ = (hero["id"] for hero in state_of(table.owner, "party")["heroes"])
    device, _ = table.invite("Mia", [ann])
    also = [{"actor": bo, "kind": "test", "params": {"attribute": "body"}}]
    text = json.dumps({"kind": "test", "params": {"attribute": "body"}, "also": also})
    alone = device.post(f"{PARTY}/turn", json={"text": text}).json()
    assert len(alone["turns"][0]["rolls"]) == 1
    both = table.owner.post(f"{PARTY}/turn", json={"text": text, "hero": ann}).json()
    assert len(both["turns"][-1]["rolls"]) == 2


def test_a_hero_has_one_player_and_a_watcher_has_none(table: Table) -> None:
    ann, bo, _ = (hero["id"] for hero in state_of(table.owner, "party")["heroes"])
    mia, _ = table.invite("Mia", [ann, bo])
    tom, _ = table.invite("Tom", [bo])
    assert state_of(mia, "party")["yours"] == [ann]
    assert state_of(tom, "party")["yours"] == [bo]
    watcher, pid = table.invite("Kim", [])
    state = state_of(watcher, "party")
    assert state["yours"] == [] and state["panel"] is None
    assert watcher.post(f"{PARTY}/turn", json={"text": "Boo"}).status_code == 403
    table.owner.post(f"/api/v1/players/{pid}/seat", json={"campaign": "party", "heroes": None})
    assert watcher.get(PARTY).status_code == 404
    wrong = {"campaign": "party", "heroes": ["nobody"]}
    assert table.owner.post(f"/api/v1/players/{pid}/seat", json=wrong).status_code == 400


def test_a_new_key_or_removal_signs_out_every_device(table: Table) -> None:
    device, pid = table.invite("Mia", [])
    key = table.owner.post(f"/api/v1/players/{pid}/key", json={}).json()["key"]
    assert device.get("/api/v1/me").status_code == 401
    device = table.device(key)
    table.owner.post(f"/api/v1/players/{pid}/remove", json={})
    assert device.get("/api/v1/me").status_code == 401
    gone = device.post("/api/v1/login", json={"key": key})
    assert gone.status_code == 401 and "invitation" in gone.json()["detail"]


def test_players_reach_no_page_and_manage_nobody(table: Table, tmp_path: Path) -> None:
    ann = state_of(table.owner, "party")["heroes"][0]["id"]
    device, pid = table.invite("Mia", [ann])
    for page in ("/", "/admin", "/campaigns/party", "/campaigns/party/people"):
        assert device.get(page, follow_redirects=False).status_code == 303
    assert device.get("/api/v1/players").status_code == 403
    assert device.post("/api/v1/players", json={"name": "Eve"}).status_code == 403
    for step in ("key", "remove"):
        assert device.post(f"/api/v1/players/{pid}/{step}", json={}).status_code == 403
    seat = {"campaign": "secret", "heroes": []}
    assert device.post(f"/api/v1/players/{pid}/seat", json=seat).status_code == 403
    for name in ("party", "secret"):
        save_portrait(tmp_path / "campaigns", name, ann, PNG)
    assert device.get(state_of(device, "party")["heroes"][0]["portrait"]).content == PNG
    other = device.get(f"/campaigns/secret/portrait/{ann}", follow_redirects=False)
    assert other.status_code == 303
    rows = table.owner.get("/api/v1/players").json()["players"]
    assert rows == [{"id": pid, "name": "Mia", "seats": [{"campaign": "party", "heroes": [ann]}]}]
    assert "key" not in rows[0]


def test_a_players_key_does_not_help_guess_the_password(table: Table) -> None:
    device, _ = table.invite("Mia", [])
    key = table.owner.post("/api/v1/players", json={"name": "Tom"}).json()["key"]
    codes = []
    for _ in range(4):
        codes.append(device.post("/api/v1/login", json={"password": "guess"}).status_code)
        codes.append(device.post("/api/v1/login", json={"key": key}).status_code)
    device.post("/api/v1/login", json={"key": "guess"})
    assert codes == [401, 200] * 4
    assert device.post("/api/v1/login", json={"password": PASSWORD}).status_code == 429


def test_a_damaged_list_of_players_signs_them_out_and_is_never_overwritten(
    table: Table, tmp_path: Path
) -> None:
    device, _ = table.invite("Mia", [])
    path = tmp_path / "campaigns" / "players.json"
    path.write_text("{")
    assert device.get("/healthz").status_code == 200
    assert device.get("/api/v1/me").status_code == 401
    assert device.post("/api/v1/login", json={"key": "guess"}).status_code == 401
    assert state_of(table.owner, "party")["turn"] == 0
    for refused in (
        table.owner.get("/api/v1/players"),
        table.owner.post("/api/v1/players", json={"name": "Tom"}),
    ):
        assert refused.status_code == 500 and "players.json" in refused.json()["detail"]
    token = csrf(table.owner.get("/campaigns/party/delete").text)
    form = {"name": "party", "confirmation": "party", "csrf": token}
    assert table.owner.post("/campaigns/delete", data=form).status_code == 200
    assert path.read_text() == "{"


def test_a_deleted_campaigns_seats_are_not_inherited(table: Table, tmp_path: Path) -> None:
    device, _ = table.invite("Mia", [])
    token = csrf(table.owner.get("/campaigns/party/delete").text)
    form = {"name": "party", "confirmation": "party", "csrf": token}
    assert table.owner.post("/campaigns/delete", data=form).status_code == 200
    path = tmp_path / "campaigns" / "party.sqlite3"
    CampaignSession.create(path, "simple_d6", "Fay", 3, providers_factory=fake_providers)
    assert device.get(PARTY).status_code == 404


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


def test_anyone_at_the_table_may_make_a_waiting_throw(table: Table) -> None:
    """So the game goes on when a hero's player has left (D-412)."""
    ann, bo, _ = (hero["id"] for hero in state_of(table.owner, "party")["heroes"])
    mia, _ = table.invite("Mia", [ann])
    tom, _ = table.invite("Tom", [bo])
    text = json.dumps({"kind": "test", "params": {"attribute": "body"}})
    asked = mia.post(f"{PARTY}/turn", json={"text": text, "throws": True}).json()
    check_state({k: v for k, v in asked.items() if k != "notice"} | {"notice": None})
    throw = asked["waiting"]["throw"]
    assert (throw["hero"], throw["sides"]) == (ann, 6)
    assert asked["waiting"]["choices"] == [] and asked["turn"] == 0
    assert tom.post(f"{PARTY}/choose", json={}).status_code == 409
    done = tom.post(f"{PARTY}/throw", json={"id": throw["id"]}).json()
    assert done["turn"] == 1 and done["waiting"] is None
    assert done["thrown"] in done["turns"][0]["rolls"]
    assert len(done["thrown"]["results"]) == throw["count"]
    again = tom.post(f"{PARTY}/throw", json={"id": throw["id"]})
    assert again.status_code == 409 and "already thrown" in again.json()["detail"]


def test_the_pages_finish_drop_and_explain_a_waiting_turn(
    client: TestClient, first: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A turn begun on a screen that throws stays usable on the play page (D-412)."""
    text = json.dumps({"kind": "test", "params": {"attribute": "body"}})
    ask = {"text": text, "throws": True}
    assert client.post(f"{first}/turn", json=ask).json()["waiting"]["throw"]
    page = client.get("/campaigns/first")
    assert "Make the roll and go on." in page.text and "Drop the waiting turn" in page.text
    form = {"csrf": csrf(page.text), "turn": "1", "waiting": "1"}
    client.post("/campaigns/first/undo", data=form)
    assert state_of(client, "first")["waiting"] is None
    client.post(f"{first}/turn", json=ask)
    client.post("/campaigns/first/choose", data={"csrf": form["csrf"]})
    late = client.post("/campaigns/first/undo", data=form)  # it was finished meanwhile
    assert late.status_code == 409 and "no longer waiting" in late.text
    assert client.post(f"{first}/undo", json={"turn": 1, "waiting": True}).status_code == 409
    assert state_of(client, "first")["turn"] == 1

    waiting = client.post(f"{first}/turn", json=ask).json()["waiting"]
    monkeypatch.setattr(SimpleD6, "_test", lambda *args: (True, 1))  # an update
    campaign_module._waiting.clear()
    page = client.get("/campaigns/first")
    assert page.status_code == 200 and "that turn can&#39;t go on" in page.text
    assert html.escape(text) in page.text.replace("&#34;", "&quot;")  # back in the box
    lost = state_of(client, "first")["dropped"]
    assert lost["words"] == text
    late = client.post(f"{first}/throw", json={"id": waiting["throw"]["id"]})
    assert late.status_code == 409 and late.json()["detail"] == lost["line"]


def test_a_living_hero_acts_when_the_first_is_dead(table: Table, tmp_path: Path) -> None:
    ann, bo, cy = (hero["id"] for hero in state_of(table.owner, "party")["heroes"])
    path = tmp_path / "campaigns" / "party.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"][ann]["dead"] = True
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    assert state_of(table.owner, "party")["acting"] == bo
    device, _ = table.invite("Mia", [ann, cy])
    assert state_of(device, "party")["acting"] == cy

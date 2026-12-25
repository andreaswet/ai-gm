"""The Inventory page (D-250): what a hero wears and carries, and moving it."""

import json
import re
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from charted import sailing_saltreach
from fastapi.testclient import TestClient

from aigm.core import Entity, Event, GameState, Leg, apply_delta
from aigm.dice import Dice
from aigm.pipeline.items import item_deltas
from aigm.ruleset import ITEM_WEAR, GearItem, GearPage, IntentError, Resolution, StateDelta
from aigm.rulesets.d20_dr import D20DR, with_rules_pack
from aigm.rulesets.d20_dr.world.passages import passage_lines
from aigm.session import CampaignSession, TurnWaitingError, fake_providers
from aigm.session.inventory import HeroGear, sentence_with
from aigm.web import create_app
from aigm.web.item_art import CLOTHES, HATS, HELD, KINDS, WORDS, art_of, layers

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "playtests" / "rules" / "d20_dr-sample"
ITEMS = ROOT / "src" / "aigm" / "web" / "static" / "items"
PACK = {"Spear": 1, "Hand cannon": 1, "shot": 6, "Ring vest": 1, "Iron cap": 1, "ration": 3}


@pytest.fixture(scope="module")
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, **ann: object) -> dict:
    hero = {"kind": "character", "name": "Ann", "strength": 0, "hp": 5, "max_hp": 5}
    worn = {"weapon": "Club", "armor_item": None, "armor": 0, "hat": None}
    return {
        "entities": {
            "ann": {**hero, **worn, "items": dict(PACK), **ann},
            "bo": {**hero, **worn, "name": "Bo", "items": {}},
            "quay": {"kind": "place", "name": "The quay"},
        },
        "party": ["ann", "bo"],
        "scene": {"location": "quay", "present": ["ann", "bo"]},
        "clock": 0,
        "turn": 1,
    }


def _thing(page: GearPage, name: str) -> GearItem:
    worn = [place.item for place in page.body if place.item]
    return next(item for item in (*worn, *page.pack) if item.name == name)


def _press(rs: D20DR, state: dict, button: str, to: str | None = None, count: int = 1) -> str:
    """Press a button and change ``state`` as the engine would. Returns what was done."""
    action = rs.press("ann", button, to, state)
    action.params["count"] = count
    done = rs.resolve(action, state, Dice(1))
    assert done.success, done.summary
    after = GameState.from_json(state)
    for delta in done.deltas:
        after = apply_delta(after, delta)
    for eid, sheet in state["entities"].items():  # in place, for the test's own names
        sheet.clear()
        sheet.update(after.to_json()["entities"][eid])
    return done.details["done"]


def test_the_page_shows_the_body_and_the_sorted_pack(rs: D20DR) -> None:
    page = rs.gear_page("ann", _state(rs))
    assert [(p.id, p.item.name if p.item else p.empty) for p in page.body] == [
        ("head", "No hat"),
        ("chest", "No armor"),
        ("hand", "Club"),
    ]
    assert [(i.group, i.name) for i in page.pack] == [
        ("Weapons", "Hand cannon"),
        ("Weapons", "Spear"),
        ("Clothing", "Iron cap"),
        ("Clothing", "Ring vest"),
        ("Gear", "ration"),
        ("Gear", "shot"),
    ]


def test_a_thing_is_compared_with_what_is_worn(rs: D20DR) -> None:
    page = rs.gear_page("ann", _state(rs))
    club, spear = _thing(page, "Club"), _thing(page, "Spear")
    assert club.facts[0].better == 0 and not club.facts[0].than
    assert spear.facts[0].label == "Damage"
    assert spear.facts[0].better == 1 and spear.facts[0].than == club.stat
    vest = {fact.label: fact for fact in _thing(page, "Ring vest").facts}
    assert vest["Protection"].better == 1 and vest["Protection"].than == "none"


def test_wearing_puts_away_what_was_there(rs: D20DR) -> None:
    state = _state(rs)
    assert _press(rs, state, "gear:wear:Spear") == "Spear in hand. Club put away."
    ann = state["entities"]["ann"]
    assert ann["weapon"] == "Spear" and ann["items"]["Club"] == 1 and "Spear" not in ann["items"]
    assert _press(rs, state, "gear:stow:hand") == "Spear put away."
    assert not ann.get("weapon") and ann["items"]["Spear"] == 1
    assert rs.gear_page("ann", state).body[2].item is None


def test_damaged_armor_stays_damaged_off_the_body_and_as_a_gift(rs: D20DR) -> None:
    state = _state(rs)
    ann, bo = state["entities"]["ann"], state["entities"]["bo"]
    _press(rs, state, "gear:wear:Ring vest")
    whole = ann["armor"]
    assert whole == rs.pack.gear.armor["Ring vest"].tier > 1
    ann["armor"] = whole - 1
    _press(rs, state, "gear:stow:chest")
    assert ann["armor"] == 0
    assert _thing(rs.gear_page("ann", state), "Ring vest").state == "Damaged"
    _press(rs, state, "gear:wear:Ring vest")
    assert ann["armor"] == whole - 1
    _press(rs, state, "gear:stow:chest")
    _press(rs, state, "gear:give:Ring vest", "bo")
    assert _thing(rs.gear_page("bo", state), "Ring vest").state == "Damaged"
    assert bo["items"] == {"Ring vest": 1}


def test_dropping_and_picking_up_repairs_nothing(rs: D20DR) -> None:
    state = _state(rs, items={"Ring vest": 1})
    state["entities"]["ann"][ITEM_WEAR] = {"Ring vest": [1]}
    _press(rs, state, "gear:drop:Ring vest")
    assert state["entities"]["quay"][ITEM_WEAR] == {"Ring vest": [1]}
    assert not state["entities"]["ann"][ITEM_WEAR]
    report = {"items": [{"id": "bo", "item": "Ring vest", "change": "picked up"}]}
    after = GameState.from_json(state)
    deltas, bad = item_deltas(report, after, ["ann", "bo"])
    assert not bad
    for delta in deltas:
        after = apply_delta(after, delta)
    state = after.to_json()
    assert _thing(rs.gear_page("bo", state), "Ring vest").state == "Damaged"
    assert not state["entities"]["quay"]["items"] and not state["entities"]["quay"][ITEM_WEAR]


def test_a_gun_stays_as_ready_as_it_was_when_it_changes_hands(rs: D20DR) -> None:
    state = _state(rs, weapon="Hand cannon", loaded=["Hand cannon"], items={})
    ann, bo, quay = (state["entities"][eid] for eid in ("ann", "bo", "quay"))
    _press(rs, state, "gear:stow:hand")
    assert not ann["loaded"]
    _press(rs, state, "gear:give:Hand cannon", "bo")
    assert not ann[ITEM_WEAR]
    done = rs.resolve(rs.press("bo", "gear:wear:Hand cannon", None, state), state, Dice(1))
    assert StateDelta("set", "bo", "loaded", ["Hand cannon"]) in done.deltas
    bo.update(items={}, item_wear={})

    ann.update(weapon="Hand cannon", reloading={"Hand cannon": 1})  # half reloaded
    _press(rs, state, "gear:stow:hand")
    _press(rs, state, "gear:drop:Hand cannon")
    assert not ann["reloading"] and quay[ITEM_WEAR] == {"Hand cannon": [1]}


def test_one_loaded_gun_of_two_stays_one(rs: D20DR) -> None:
    two = {"weapon": "Hand cannon", "loaded": ["Hand cannon"], "items": {"Hand cannon": 1}}
    state = _state(rs, **two)
    ann, bo = (state["entities"][eid] for eid in ("ann", "bo"))
    _press(rs, state, "gear:wear:Hand cannon")
    assert not ann["loaded"]  # the empty one is in hand, the loaded one in the pack
    _press(rs, state, "gear:wear:Hand cannon")
    assert ann["loaded"] == ["Hand cannon"] and not ann[ITEM_WEAR]
    _press(rs, state, "gear:stow:hand")
    _press(rs, state, "gear:give:Hand cannon", "bo")
    assert bo[ITEM_WEAR] and not ann[ITEM_WEAR]


def _report(state: dict, **row: object) -> dict:
    """The entities after the story moved something, as the turn's items report would."""
    after = GameState.from_json(state)
    deltas, bad = item_deltas({"items": [row]}, after, ["ann"])
    assert not bad
    for delta in deltas:
        after = apply_delta(after, delta)
    return after.to_json()["entities"]


def test_the_story_moves_one_loaded_gun_once(rs: D20DR) -> None:
    state = _state(rs, items={"Hand cannon": 2}, item_wear={"Hand cannon": [99]})
    after = _report(state, id="ann", item="Hand cannon", change="given", to="bo")
    assert after["bo"][ITEM_WEAR] == {"Hand cannon": [99]} and not after["ann"][ITEM_WEAR]
    after = _report(state, id="ann", item="Hand cannon", change="dropped", count=2)
    assert after["quay"][ITEM_WEAR] == {"Hand cannon": [99]} and not after["ann"][ITEM_WEAR]


def test_armor_someone_hands_over_is_as_damaged_as_it_was(rs: D20DR) -> None:
    state = _state(rs, items={"Ring vest": 1})
    state["entities"]["bo"].update(items={"Ring vest": 2}, item_wear={"Ring vest": [1]})
    after = _report(state, id="ann", item="Ring vest", change="gained", **{"from": "bo"})
    assert after["ann"]["items"] == {"Ring vest": 2} and after["bo"]["items"] == {"Ring vest": 1}
    assert after["ann"][ITEM_WEAR] == {"Ring vest": [1]} and not after["bo"][ITEM_WEAR]
    state["entities"] = after
    assert _thing(rs.gear_page("ann", state), "Ring vest").state == "1 damaged"
    _press(rs, state, "gear:wear:Ring vest")  # the whole one first, then the damaged one
    assert after["ann"]["armor"] == 2 and after["ann"][ITEM_WEAR] == {"Ring vest": [1]}
    _press(rs, state, "gear:wear:Ring vest")
    assert after["ann"]["armor"] == 1 and not after["ann"][ITEM_WEAR]


def test_the_storys_name_goes_with_a_gift(rs: D20DR) -> None:
    state = _state(rs, items={"ration": 2}, item_names={"ration": "a small bag of hard apples"})
    ann, bo = (state["entities"][eid] for eid in ("ann", "bo"))
    _press(rs, state, "gear:give:ration", "bo")
    assert ann["item_names"] == bo["item_names"] == {"ration": "a small bag of hard apples"}
    _press(rs, state, "gear:drop:ration")
    assert not ann["item_names"]
    after = _report(state, id="bo", item="apples", change="used")
    assert not after["bo"]["items"] and not after["bo"]["item_names"]


def test_a_gun_put_away_before_the_page_existed_keeps_its_load(rs: D20DR) -> None:
    state = _state(rs, loaded=["Hand cannon"], items={"Hand cannon": 1})
    _press(rs, state, "gear:wear:Hand cannon")
    assert state["entities"]["ann"]["loaded"] == ["Hand cannon"]
    state = _state(rs, loaded=["Hand cannon"], items={"Hand cannon": 1})
    _press(rs, state, "gear:give:Hand cannon", "bo")
    assert not state["entities"]["ann"]["loaded"] and state["entities"]["bo"][ITEM_WEAR]


def test_a_second_weapon_is_not_the_one_that_broke(rs: D20DR) -> None:
    state = _state(rs, broken_weapons=["Spear"], items={"Spear": 1})
    assert _thing(rs.gear_page("ann", state), "Spear").state == ""


def test_a_name_with_a_point_in_it_moves_too(rs: D20DR) -> None:
    state = _state(rs, items={"St. Elmo's compass": 2})
    ann, bo = (state["entities"][eid] for eid in ("ann", "bo"))
    _press(rs, state, "gear:give:St. Elmo's compass", "bo")
    assert ann["items"] == bo["items"] == {"St. Elmo's compass": 1}
    _press(rs, state, "gear:drop:St. Elmo's compass")
    assert ann["items"] == {}


def test_a_whole_one_of_the_same_armor_replaces_the_damaged_one(rs: D20DR) -> None:
    state = _state(rs, items={"Ring vest": 1}, armor_item="Ring vest", armor=1)
    _press(rs, state, "gear:wear:Ring vest")
    ann = state["entities"]["ann"]
    assert ann["armor"] == 2 and ann[ITEM_WEAR] == {"Ring vest": [1]}


def test_a_broken_hat_is_thrown_away(rs: D20DR) -> None:
    state = _state(rs, hat="Iron cap", hat_broken=True, items={})
    assert _press(rs, state, "gear:toss:head") == "Iron cap thrown away."
    assert not state["entities"]["ann"].get("hat") and not state["entities"]["ann"]["items"]


def test_giving_and_dropping_some_of_a_stack(rs: D20DR) -> None:
    state = _state(rs)
    ann, bo, quay = (state["entities"][eid] for eid in ("ann", "bo", "quay"))
    assert _press(rs, state, "gear:give:ration", "bo", 2) == "Given to Bo: 2 ration."
    assert (ann["items"]["ration"], bo["items"]) == (1, {"ration": 2})
    assert _press(rs, state, "gear:drop:shot", count=6) == "Dropped: 6 shot."
    assert "shot" not in ann["items"] and quay["items"] == {"shot": 6}
    action = rs.press("ann", "gear:give:ration", "bo", state)
    action.params["count"] = 9
    assert not rs.resolve(action, state, Dice(1)).success


def test_nobody_is_given_more_than_they_can_carry(rs: D20DR) -> None:
    state = _state(rs)
    most = rs.pack.carry.base * rs.pack.carry.most_times
    state["entities"]["bo"]["items"] = {"ration": most}
    give = {m.label: m for m in _thing(rs.gear_page("ann", state), "Spear").moves}["Give"]
    assert not give.enabled and give.reason
    hats = {m.label: m for m in _thing(rs.gear_page("ann", state), "Iron cap").moves}
    assert hats["Give"].options == (("bo", "Bo"),)  # clothes weigh nothing
    state["entities"]["cat"] = {**state["entities"]["bo"], "name": "Cat", "items": {}}
    state["party"].append("cat")
    state["scene"]["present"].append("cat")
    give = {m.label: m for m in _thing(rs.gear_page("ann", state), "Spear").moves}["Give"]
    assert give.options == (("cat", "Cat"),) and give.reason == "Bo can carry no more"


def test_the_load_counts_what_the_rules_count(rs: D20DR) -> None:
    state = _state(rs, items={"Spear": 1, "Iron cap": 1, "Ring vest": 1, "shot": 20, "ration": 3})
    page = rs.gear_page("ann", state)
    assert page.load is not None and page.load.current == 4  # a spear and three rations
    assert page.ease == rs.pack.carry.base and not page.over
    state["entities"]["ann"]["items"]["ration"] = 30
    assert rs.gear_page("ann", state).over


def test_in_a_fight_only_a_weapon_or_a_hat_can_change(rs: D20DR) -> None:
    state = _state(rs)
    state["entities"]["foe"] = {"kind": "character", "name": "Brute", "hp": 9, "max_hp": 9}
    state["scene"]["present"].append("foe")
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["foe"]}
    page = rs.gear_page("ann", state)

    def can(name: str) -> dict[str, bool]:
        return {move.label: move.enabled for move in _thing(page, name).moves}

    assert can("Spear") == {"Take in hand": True, "Give": False, "Drop": False}
    assert can("Iron cap")["Put on"] and not can("Ring vest")["Put on"]
    with pytest.raises(IntentError, match="Not during a fight"):
        rs.press("ann", "gear:wear:Ring vest", None, state)


# --- pictures ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "kind", "art"),
    [
        ("Rusty cutlass", "Weapon", "cutlass"),
        ("broken bottle", "Weapon", "bottle_broken"),
        ("bottle of rum", "", "rum"),
        ("Odd implement", "Gun, two hands", "pistol"),
        ("something nobody named", "", "bundle"),
        ("Ring vest", "Armor", "chain_shirt"),
        ("Iron cap", "Hat", "morion"),
    ],
)
def test_a_name_finds_a_picture(name: str, kind: str, art: str) -> None:
    assert art_of(name, kind) == art


def test_every_picture_is_there(rs: D20DR) -> None:
    words = {art for table in (WORDS, CLOTHES, HATS) for art, _ in table}
    assert all((ITEMS / f"{art}.webp").is_file() for art in {*words, *KINDS.values(), "bundle"})
    figure = [f"body-{art}" for art, _ in CLOTHES] + [f"hat-{art}" for art, _ in HATS]
    held = [f"held-{art}" for art in HELD]
    assert all((ITEMS / f"{art}.webp").is_file() for art in ["body-bare", *held, *figure])
    page = rs.gear_page("ann", _state(rs, armor_item="Ring vest", armor=2, hat="Iron cap"))
    assert layers(HeroGear("ann", "Ann", page)) == ("body-chain_shirt", "held-club", "hat-morion")


# --- the session ------------------------------------------------------------------------


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("inventory")
    sailing_saltreach(folder / "settings" / "saltreach")
    shutil.copytree(SAMPLE, folder / "rules" / "sea")
    return folder


def _campaign(data: Path, path: Path) -> CampaignSession:
    session = CampaignSession.create(
        path,
        "d20_dr",
        "Ann",
        7,
        providers_factory=fake_providers,
        setting_id="saltreach",
        rules_pack="sea",
        data_dir=data,
        more_names=["Bo"],
        start="own_ship",
    )
    with session._open() as store:  # what they start with, before anything is played
        state = session._state
        for eid in state.party:
            state.entities[eid].attrs.update(weapon="Club", armor_item=None, armor=0, hat=None)
        state.entities[state.party[0]].attrs["items"] = dict(PACK)
        store.replace_initial_state(state)
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def _worn(session: CampaignSession, hero: int = 0) -> dict[str, str]:
    view = session.inventory()
    assert view is not None
    return {place.id: place.item.name for place in view.heroes[hero].page.body if place.item}


def test_moves_are_kept_and_undone(data: Path, tmp_path: Path) -> None:
    session = _campaign(data, tmp_path / "ann.sqlite3")
    ann, bo = session._state.party
    session.play_turn("I look out over the harbour.")
    assert session.move_gear(ann, "gear:wear:Spear") == "Spear in hand. Club put away."
    assert session.move_gear(ann, "gear:give:ration", bo, 2) == "Given to Bo: 2 ration."
    again = CampaignSession.open(session.path, providers_factory=fake_providers, data_dir=data)
    assert _worn(again)["hand"] == "Spear"
    assert again.summary().turn == 1 and again.latest().sailed == ()  # no turn, no voyage
    view = again.inventory()
    assert (view.undo, view.last) == (2, "Given to Bo: 2 ration.")
    with pytest.raises(LookupError):
        again.undo_gear(1)  # an old page
    again.undo_gear(2)
    assert again.inventory().heroes[1].page.pack == () and _worn(again)["hand"] == "Spear"
    again.undo_turn(1)  # takes the turn, and the spear moved after it
    assert _worn(again)["hand"] == "Club"
    with pytest.raises(LookupError):
        again.undo_gear(0)


def test_only_a_hero_and_only_the_pages_buttons_move_things(data: Path, tmp_path: Path) -> None:
    session = _campaign(data, tmp_path / "strict.sqlite3")
    ann = session._state.party[0]
    with session._open() as store:
        state = session._state
        state.entities[ann].attrs["hp"] = 1
        merchant = {"name": "Merchant", "hp": 4, "max_hp": 4, "items": {"Spear": 1}}
        state.add(Entity("merchant", "character", merchant))
        state.scene.present.append("merchant")
        store.replace_initial_state(state)
    session = CampaignSession.open(session.path, providers_factory=fake_providers, data_dir=data)
    for who, button, to in (("merchant", "gear:give:Spear", ann), (ann, "rest_short", None)):
        with pytest.raises(IntentError, match="no longer there"):
            session.move_gear(who, button, to)
    assert session._latest is None and session._state.entities[ann].attrs["hp"] == 1


def test_nothing_is_undone_while_a_roll_waits(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _campaign(data, tmp_path / "undo.sqlite3")
    session.move_gear(session._state.party[0], "gear:wear:Spear")
    with monkeypatch.context() as waits:
        waits.setattr(CampaignSession, "_waiting_turn", lambda self: object())
        with pytest.raises(TurnWaitingError):
            session.undo_gear(1)
    assert _worn(session)["hand"] == "Spear"


def test_a_weapon_changed_in_a_fight_is_the_heros_action(data: Path, tmp_path: Path) -> None:
    session = _campaign(data, tmp_path / "fight.sqlite3")
    with session._open() as store:
        state = session._state
        brute = {"name": "Brute", "hp": 20, "max_hp": 20, "weapon": "Club"}
        state.add(Entity("brute", "character", brute))
        state.scene.present.append("brute")
        state.fight = {"first": "pcs", "round": 1, "foes": ["brute"]}
        store.replace_initial_state(state)
    session = CampaignSession.open(session.path, providers_factory=fake_providers, data_dir=data)
    turn = session.move_gear(session._state.party[0], "gear:wear:Spear")
    assert not isinstance(turn, str) and turn.turn == 1 and _worn(session)["hand"] == "Spear"
    assert [blow.attacker for blow in turn.attacks] == ["Brute"]  # the foes act, and
    assert session._state.fight == {"first": "pcs", "round": 2, "foes": ["brute"]}  # it goes on
    # It is settled at once like any other press, and the GM tells the round after it (D-253).
    assert turn.pressed and turn.result and not turn.narration and session.telling_due()
    assert session.tell().narration and _worn(session)["hand"] == "Spear"
    assert [step.turn for step in session.latest_turns(1)[0].steps] == [1]


def test_gear_moves_before_the_first_turn(data: Path, tmp_path: Path) -> None:
    session = _campaign(data, tmp_path / "early.sqlite3")
    session.move_gear(session._state.party[0], "gear:wear:Iron cap")
    assert _worn(session) == {"head": "Iron cap", "hand": "Club"}
    session.undo_gear(1)
    assert _worn(session) == {"hand": "Club"}
    session.move_gear(session._state.party[0], "gear:wear:Spear")
    session.play_turn("I look out over the harbour.")
    again = CampaignSession.open(session.path, providers_factory=fake_providers, data_dir=data)
    assert _worn(again)["hand"] == "Spear"


def test_a_find_brings_the_sentence_it_was_found_in(data: Path, tmp_path: Path) -> None:
    session = _campaign(data, tmp_path / "find.sqlite3")
    ann = session._state.party[0]
    session.play_turn("I look under the floorboards.")
    found = {"op": "set", "target": ann, "path": "items.brass key", "value": 1}
    told = "Dust falls. Under the boards lies a brass key. Someone is on the stairs."
    with closing(sqlite3.connect(session.path)) as store, store:
        store.execute("UPDATE events SET narration = ?, extracted = ?", (told, json.dumps([found])))
    again = CampaignSession.open(session.path, providers_factory=fake_providers, data_dir=data)
    stories = [hero.stories for hero in again.inventory().heroes]
    assert stories == [{"brass key": ("Under the boards lies a brass key.", 1)}, {}]


def test_a_gear_leg_is_no_voyage() -> None:
    leg = Leg(Resolution(True, "Ann puts on the hat"), gear=True)
    assert Leg.from_json(leg.to_json()) == leg
    assert "gear" not in Leg(Resolution(True, "Sailed")).to_json()  # old records are unchanged


def test_moving_gear_after_a_voyage_leaves_the_weather_in_the_story() -> None:
    sailed = Leg(Resolution(True, "The Gull sails on", details={"weather": "Fog"}))
    hat = Leg(Resolution(True, "Ann puts on the hat"), gear=True)
    assert passage_lines(Event(1, 7, legs=[sailed, hat])) == [
        "The Gull sails on. The weather now: Fog."
    ]


def test_the_storys_own_words_about_a_thing() -> None:
    told = "The *Gull* rocks. You prise the rusty key from the skeleton's grip. It is cold."
    assert sentence_with(told, "rusty key") == ("You prise the rusty key from the skeleton's grip.")
    assert sentence_with(told, "key ring") == ""


# --- the page ---------------------------------------------------------------------------


@pytest.fixture
def client(data: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    for key, value in {
        "AIGM_PASSWORD": "inventory-password",
        "AIGM_SECRET_KEY": "k" * 32,
        "AIGM_DATA_DIR": str(data),
        "AIGM_CONFIG": str(data / "aigm.toml"),
    }.items():
        monkeypatch.setenv(key, value)
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as signed_in:
        token = _csrf(signed_in.get("/login").text)
        signed_in.post("/login", data={"password": "inventory-password", "csrf": token})
        yield signed_in


def _csrf(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html)[1]


def test_the_page_moves_a_thing_and_takes_it_back(data: Path, client: TestClient) -> None:
    session = _campaign(data, data / "page.sqlite3")
    ann = session._state.party[0]
    session.play_turn("I look out over the harbour.")
    where = "/campaigns/page/inventory"
    page = client.get(f"{where}?hero={ann}&item=Spear").text
    assert 'value="|gear:wear:Spear"' in page and ">Take in hand<" in page
    form = {"csrf": _csrf(page), "after": "1", "hero": ann, "item": "Spear"}
    page = client.post(where, data={**form, "move": "|gear:wear:Spear"}).text
    assert "Spear in hand. Club put away." in page
    assert re.search(r'data-key="hand"[^>]*data-name="Spear"[^>]*aria-current="true"', page)
    assert "Spear in hand. Club put away." in client.get(where).text  # beside its Undo
    page = client.post(where, data={**form, "move": "undo|1"}).text
    assert "Undone." in page and _worn(session)["hand"] == "Club"
    refused = client.post(where, data={**form, "move": "|gear:wear:Crown"})
    assert refused.status_code == 400 and "That is no longer there." in refused.text
    assert client.post(where, data={**form, "csrf": "no", "move": "undo|0"}).status_code == 403


def test_nothing_moves_while_a_roll_waits(
    data: Path, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _campaign(data, data / "waits.sqlite3").play_turn("I look out over the harbour.")
    monkeypatch.setattr(CampaignSession, "_waiting_turn", lambda self: object())
    page = client.get("/campaigns/waits/inventory?item=Spear").text
    assert "settle the waiting roll first." in page and 'name="move"' not in page


def test_the_sheet_no_longer_lists_items(data: Path, client: TestClient) -> None:
    _campaign(data, data / "tabs.sqlite3").play_turn("I look out over the harbour.")
    page = client.get("/campaigns/tabs?say=I use the ration &actor=no-one").text
    assert 'name="actor" value="no-one"' not in page
    assert 'href="/campaigns/tabs/inventory"' in page and 'data-tab="Items"' not in page
    assert "I use the ration" in page


def test_a_ruleset_without_the_page_keeps_its_items_tab(data: Path, client: TestClient) -> None:
    CampaignSession.create(
        data / "plain.sqlite3", "simple_d6", "Wren", 7, providers_factory=fake_providers
    )
    assert client.get("/campaigns/plain/inventory").status_code == 404
    page = client.get("/campaigns/plain").text
    assert "/campaigns/plain/inventory" not in page

"""A fight on a board as data for the 3D view (D-254, issue #905): the map, the figures, what
happened in order, the squares in reach and the chances to hit, in both rulesets."""

from __future__ import annotations

import copy
import json
import re
import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_d20 import _push
from test_d20_board import RS as DRAGONS
from test_d20_fear import RULES as FEARS
from test_d20_fear import SEEDS
from test_d20_fear import _attack as _frighten
from test_d20_fear import _state as _fear_state
from test_d20_foe_moves import _round as _foe_moves_round
from test_d20_foe_moves import _state as _foe_moves_state
from test_d20_legendary import RS as LEGENDS
from test_d20_legendary import _state as _legendary_state
from test_d20_legendary import _wield
from test_d20_mishaps import _rules as _mishap_rules
from test_d20_new_abilities import _state as _ability_state
from test_d20_new_abilities import rules as many_abilities  # noqa: F401

from aigm.core import Event, GameState
from aigm.core.acts import AFTER, OWN, UPKEEP, acts_in
from aigm.core.board import parse_board, parse_square
from aigm.dice import Dice, Roll
from aigm.memory import MemoryStore
from aigm.pipeline import TurnPrompts, replay
from aigm.ruleset import Action, Foe, HitChances, Resolution
from aigm.rulesets.d20 import D20, _applied
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20_dr import with_rules_pack
from aigm.session import CampaignSession, WaitingView, fake_providers
from aigm.session.fight_data import fight_data
from aigm.web import create_app

RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
BORG = with_rules_pack(RULES / "d20_dr-sample")
FOES = (Foe("orc"),)
RAGE = SEEDS[5]


class Faces(Dice):
    """Dice where every d20 shows the given faces in turn, over and over, and any other die 1."""

    def __init__(self, *faces: int) -> None:
        super().__init__(0)
        self.faces = list(faces)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        out = []
        for _ in range(count):
            out.append(self.faces[0] if sides == 20 else 1)
            if sides == 20:
                self.faces.append(self.faces.pop(0))
        self.log.append(Roll(label, sides, tuple(out)))
        return tuple(out)


def _state(rs, grid: str, hero: str, orc: str, **board) -> dict:
    """Wren against an orc on the squares named, in either ruleset, on her turn."""
    ground = parse_board("yard", "A yard", grid, environment="yard", **board)
    at = {"pc": parse_square(hero), "orc": parse_square(orc)}
    sheet = {"kind": "character", **rs.new_character({"name": "Wren"}), "hp": 30, "max_hp": 30}
    foe = {"kind": "character", "name": "Orc", "hp": 20, "max_hp": 20}
    if rs is BORG:
        sheet |= {"weapon": "Club"}
        foe |= {"armor": 0}
        data = {**ground.to_json(), "size": 4, "unit": "feet"}
        fight = {"first": "pcs", "round": 1, "foes": ["orc"]}
        fight["board"] = {**data, "at": {e: list(sq) for e, sq in at.items()}}
    else:
        foe |= {"attack": 20, "damage": 2}
        fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
        fight = fights.on_board(fight, ground, 2, ["pc", "orc"])
        for eid, square in at.items():
            fight = fights._with_at(fight, eid, square)
        fight |= {"cards": {"pc": 1, "orc": 2}}
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "fight": fight,
        "entities": {"pc": sheet, "orc": foe},
        "party": ["pc"],
        "clock": 0,
        "turn": 1,
    }


def _turn(rs, state: dict, action: Action, dice: Dice):
    """One turn as the pipeline plays it, with everything it says happened."""
    first = rs.resolve_attacks(action, None, state, dice, "before")
    now = _applied(state, first.deltas) if first is not None else state
    mine = rs.resolve(action, now, dice)
    after = rs.resolve_attacks(action, mine, _applied(now, mine.deltas), dice, "after")
    end = _applied(now, (after or mine).deltas)
    acts = [*(acts_in(first.details) if first else ()), *acts_in((after or mine).details)]
    return end, acts


def _press(rs, state: dict, button: str, option: str | None, dice: Dice):
    return _turn(rs, state, rs.press("pc", button, option, state), dice)


def _data(rs, state: dict, actor: str | None = None) -> dict:
    data = fight_data(rs, GameState.from_json(state), ["pc"], [], actor)
    return json.loads(json.dumps(data))  # it is plain data


def _strikes(rs, state: dict) -> dict:
    """The row of the plain attack on the orc."""
    rows = _data(rs, state)["targets"]["orc"]
    return next(row for row in rows if row["button"] == "attack")


# --- a short fight in both rulesets --------------------------------------------------------


@pytest.mark.parametrize("rs", [DRAGONS, BORG], ids=["d20", "d20_dr"])
def test_the_map_the_figures_and_the_ways(rs) -> None:
    grid = "P....\n.#...\n....F"
    state = _state(rs, grid, "A1", "E1", objects=[{"at": "C3", "name": "crate"}])
    data = _data(rs, state)
    ground = data["map"]
    assert ground["rows"] == [".....", ".#...", "....."]  # no start marks
    assert ground["objects"] and (ground["size"], ground["unit"]) == (
        (4, "feet") if rs is BORG else (2, "m")
    )
    assert "reach" not in ground and "lying" not in ground and "at" not in ground
    wren, orc = data["figures"]
    assert (wren["name"], wren["party"], wren["at"], wren["facing"]) == ("Wren", True, "A1", 90)
    assert (orc["name"], orc["party"], orc["at"], orc["facing"]) == ("Orc", False, "E1", 270)
    assert wren["hp"] == [30, 30] and wren["lying"] is None
    assert data["actor"] == "pc"
    ways = {row["at"]: row for row in data["reach"]}
    assert "E1" not in ways and "B2" not in ways  # the orc stands there, and a wall
    size = ground["size"]
    assert ways["B1"]["cost"] == size and ways["B1"]["path"] == ["A1", "B1"]
    allowance = ways["B1"]["cost"] + ways["B1"]["left"]
    assert allowance > 0 and all(row["cost"] + row["left"] == allowance for row in ways.values())
    for square, row in ways.items():
        assert row["path"][0] == "A1" and row["path"][-1] == square
        assert "B2" not in row["path"]


@pytest.mark.parametrize("rs", [DRAGONS, BORG], ids=["d20", "d20_dr"])
def test_a_blow_and_what_it_does_come_in_order(rs) -> None:
    state = _state(rs, "P...F", "A1", "B1")
    state["entities"]["orc"]["hp"] = 1
    low = rs is DRAGONS  # there a low roll hits, here a high one
    end, acts = _press(rs, state, "attack", "orc", Faces(2 if low else 19))
    hit = next(a for a in acts if a["do"] == "attack" and a["who"] == "pc")
    assert hit["target"] == "orc" and hit["hit"] and hit["damage"] >= 1
    assert hit["how"] == "strike"
    fell = acts.index(next(a for a in acts if a["do"] == "fall"))
    assert acts[fell]["who"] == "orc" and fell > acts.index(hit)
    assert end["entities"]["orc"]["hp"] <= 0

    end, acts = _press(rs, state, "attack", "orc", Faces(19 if low else 2))
    miss = next(a for a in acts if a["do"] == "attack" and a["who"] == "pc")
    assert not miss["hit"] and miss["damage"] == 0
    if low:  # there the hero may still move, so her turn ends with another press
        acts += _press(rs, end, "hold", None, Faces(19))[1]
    # The orc, still up, takes its turn after hers.
    assert [a["who"] for a in acts if a["do"] == "attack"][:2] == ["pc", "orc"]


@pytest.mark.parametrize("rs", [DRAGONS, BORG], ids=["d20", "d20_dr"])
def test_who_walks_up_to_strike_moves_first(rs) -> None:
    _, acts = _press(rs, _state(rs, "P...F", "A1", "D1"), "attack", "orc", Faces(10))
    walk, blow = acts[:2]
    assert walk == {"do": "move", "who": "pc", "path": ["A1", "B1", "C1"]}
    assert (blow["do"], blow["who"], blow["target"]) == ("attack", "pc", "orc")


@pytest.mark.parametrize("rs", [DRAGONS, BORG], ids=["d20", "d20_dr"])
def test_a_foe_walks_up_too(rs) -> None:
    state = _state(rs, "P........F", "A1", "J1")
    if rs is BORG:
        action = rs.press("pc", "end_turn", None, state)
    else:
        action = rs.press("pc", "hold", None, state)
    end, acts = _turn(rs, state, action, Faces(10))
    walks = [a for a in acts if a["do"] == "move" and a["who"] == "orc"]
    assert walks and walks[0]["path"][0] == "J1"
    stands = end["fight"]["board"]["at"]["orc"]
    assert parse_square(walks[-1]["path"][-1]) == tuple(stands)


def test_a_climb_and_an_opened_door_are_acts_of_their_own() -> None:
    links = {"ladder": [["C1", "D1"]]}
    state = _state(DRAGONS, "P+...F", "A1", "F1", heights=["000333"], links=links)
    move = Action("move", "pc", {"to": "D1"}, foes=FOES)
    _, acts = _turn(DRAGONS, state, move, Faces(2))
    mine = [a for a in acts if a.get("who") != "orc"]
    kinds = [a["do"] for a in mine]
    assert "climb" in kinds, mine
    climb = mine[kinds.index("climb")]
    assert climb == {"do": "climb", "who": "pc", "path": ["C1", "D1"], "by": "ladder"}
    assert mine[kinds.index("climb") - 1] == {"do": "move", "who": "pc", "path": ["A1", "B1", "C1"]}


# --- the chances are the roll's own --------------------------------------------------------


def _hits(rs, state: dict, faces: tuple[int, ...]) -> bool:
    result = rs.resolve(rs.press("pc", "attack", "orc", state), state, Faces(*faces))
    return next(a["hit"] for a in acts_in(result.details) if a["do"] == "attack")


@pytest.mark.parametrize("rs", [DRAGONS, BORG], ids=["d20", "d20_dr"])
def test_the_chance_shown_is_the_chance_of_the_roll(rs) -> None:
    assert isinstance(rs, HitChances)
    state = _state(rs, "P...F", "A1", "B1")
    shown = _strikes(rs, state)
    assert shown["chance"] == 5 * sum(_hits(rs, state, (face,)) for face in range(1, 21))
    assert 0 < shown["chance"] < 100 and shown["reasons"]


def test_a_bane_or_a_boon_is_in_the_chance_with_its_reason() -> None:
    plain = _strikes(DRAGONS, _state(DRAGONS, "P...F", "A1", "B1"))
    found = {}
    for word, lying in (("Boon", "orc"), ("Bane", "pc")):
        state = _state(DRAGONS, "P...F", "A1", "B1")
        if lying == "orc":
            state["fight"] = {**state["fight"], "prone": ["orc"]}
        else:
            state["entities"]["pc"]["conditions"] = ["worn"]
        row = _strikes(DRAGONS, state)
        found[word] = row["chance"]
        assert any(r.startswith(f"{word}: ") for r in row["reasons"]), row
        pairs = [(a, b) for a in range(1, 21) for b in range(1, 21)]
        hits = sum(_hits(DRAGONS, state, pair) for pair in pairs)
        assert row["chance"] == round(100 * hits / 400)
    assert found["Bane"] < plain["chance"] < found["Boon"]


def test_what_shifts_the_difficulty_is_a_reason_in_d20_dr() -> None:
    state = _state(BORG, "P...F", "A1", "B1")
    plain = _strikes(BORG, state)
    state["entities"]["orc"]["defense_dr"] = 16
    state["entities"]["orc"]["hit_dr"] = 16
    row = _strikes(BORG, state)
    assert row["chance"] == 5 * sum(_hits(BORG, state, (face,)) for face in range(1, 21))
    assert plain["reasons"][0].startswith("Strength")


@pytest.mark.parametrize("rs", [DRAGONS, BORG], ids=["d20", "d20_dr"])
def test_asking_changes_nothing(rs) -> None:
    state = _state(rs, "P...F", "A1", "B1")
    before = copy.deepcopy(state)
    _data(rs, state)
    assert state == before


# --- a hidden foe --------------------------------------------------------------------------


def test_a_hidden_foe_is_nowhere_in_the_data_until_it_springs_out() -> None:
    state = _state(DRAGONS, "P...F\n....F", "A1", "B1")
    state["entities"]["boss"] = {**state["entities"]["orc"], "name": "Boss"}
    state["scene"]["present"].append("boss")
    fight = fights.join(None, ["pc", "orc", "boss"], ["pc"], Dice(1), late={"boss": 2})
    ground = parse_board("yard", "A yard", "P...F\n....F", environment="yard")
    fight = fights.on_board(fight, ground, 2, ["pc", "orc", "boss"])
    for eid, square in {"pc": (0, 0), "orc": (1, 0), "boss": (4, 1)}.items():
        fight = fights._with_at(fight, eid, square)
    state["fight"] = {**fight, "cards": {"pc": 1, "orc": 2}}
    data = _data(DRAGONS, state)
    told = json.dumps(data).lower()
    assert "boss" not in told and "late" not in told and "joining" not in told
    assert [f["id"] for f in data["figures"]] == ["pc", "orc"]
    end, acts = _press(DRAGONS, state, "hold", None, Faces(19))
    join = next(a for a in acts if a.get("who") == "boss")
    assert join == {"do": "join", "who": "boss", "at": "E2"}
    assert "boss" in [f["id"] for f in _data(DRAGONS, end)["figures"]]


# --- saved, replayed and sent --------------------------------------------------------------


def _session(tmp_path: Path) -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(RULES / "sample", data / "rules" / "sample")
    path = data / "duel.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 5, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        duel = _state(DRAGONS, "P.....F", "A1", "F1")
        state["entities"]["player"].update(hp=40, max_hp=40)
        state["entities"]["orc"] = duel["entities"]["orc"]
        state["scene"]["present"].append("orc")
        fight = json.dumps(duel["fight"]).replace('"pc"', '"player"')
        state["fight"] = json.loads(fight)
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def _play(session: CampaignSession, button: str, option: str | None = None) -> None:
    view = session.press_turn(button, option)
    while isinstance(view, WaitingView):
        view = session.choose(None)


def test_a_replay_from_the_seed_gives_the_same_events(tmp_path: Path) -> None:
    session = _session(tmp_path)
    for button in ("attack", "hold", "attack"):
        _play(session, button, "orc" if button == "attack" else None)
    told = session.fight_data(since=0)["events"]
    assert {e["turn"] for e in told} == {1, 2, 3}
    with MemoryStore(session.path) as store:
        events: list[Event] = list(store.iter_events())
        _, _, player, state = store.load_campaign()
    again = []
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        for event in events:
            result = replay(
                event, state, ruleset=session.ruleset, memory=scratch,
                prompts=TurnPrompts.load(), player_id=player,
            )  # fmt: skip
            state = result.state
            details = result.event.resolution.details
            again += [{"turn": event.turn, **act} for act in acts_in(details)]
    assert again == told


def test_the_web_app_sends_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = _session(tmp_path)
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path / "data"))
    app = create_app(providers_factory=fake_providers)
    with TestClient(app, base_url="https://testserver") as client:
        url = "/campaigns/duel/fight"
        assert client.get(url, follow_redirects=False).status_code != 200  # not logged in
        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text).group(1)
        client.post("/login", data={"password": "pw", "csrf": token})
        start = client.get(url).json()
        now = client.get("/campaigns/duel/scene").json()
        assert now["fight"] and now["scene"] == start["scene"]
        assert {p["id"] for p in now["people"]} == {f["id"] for f in start["figures"]}
        assert start["turn"] == 0 and start["events"] == [] and start["actor"] == "player"
        _play(session, "attack", "orc")
        _play(session, "hold")
        last = client.get(url).json()
        assert {e["turn"] for e in last["events"]} == {2}
        assert client.get(url, params={"since": 2}).json()["events"] == []
        every = client.get(url, params={"since": 0}).json()
        assert {e["turn"] for e in every["events"]} == {1, 2}
        assert every["figures"] == last["figures"]
        assert client.get("/campaigns/nobody/fight").status_code == 404


def test_a_fight_that_is_over_still_tells_how_it_ended() -> None:
    state = _state(DRAGONS, "P...F", "A1", "B1")
    state["entities"]["orc"]["hp"] = 1
    action = DRAGONS.press("pc", "attack", "orc", state)
    mine = DRAGONS.resolve(action, state, Faces(2))
    last = (
        DRAGONS.resolve_attacks(action, mine, _applied(state, mine.deltas), Faces(2), "after")
        or mine
    )
    end = _applied(state, last.deltas)
    end["fight"] = None
    data = fight_data(
        DRAGONS, GameState.from_json(end), ["pc"], [Event(1, 1, "", action, last)], None
    )
    assert data["map"] is None and data["figures"] == [] and data["targets"] == {}
    assert {"turn": 1, "do": "fall", "who": "orc", "how": "down"} in data["events"]


def test_a_push_writes_the_attack_again_and_the_foe_who_went_first_stays_out() -> None:
    state = _state(DRAGONS, "P...F", "A1", "B1")
    state["fight"] = {**state["fight"], "cards": {"orc": 1, "pc": 2}}
    action = DRAGONS.press("pc", "attack", "orc", state)
    first = DRAGONS.resolve_attacks(action, None, state, Faces(9), "before")
    assert [a["who"] for a in acts_in(first.details)] == ["orc"]
    now = _applied(state, first.deltas)
    miss = DRAGONS.resolve(action, now, Faces(19))
    pushed = DRAGONS.choose(action, miss, _push(), now, Faces(2))
    (blow,) = [a for a in acts_in(pushed.details) if a["do"] == "attack"]
    assert blow["who"] == "pc" and blow["hit"] and blow["damage"] > 0


@pytest.mark.parametrize("rs", [DRAGONS, BORG], ids=["d20", "d20_dr"])
def test_the_acts_lead_from_where_each_stood_to_where_they_stand(rs) -> None:
    for seed in range(8):
        state = _state(rs, "P....#...F\n..#......F\n..#...+..F\n....#....F", "A1", "J2")
        dice = Dice(seed)
        for _ in range(12):
            if state["fight"] is None:
                break
            on = {b.id: b for b in rs.panel("pc", state).buttons if b.enabled}
            button = next((b for b in ("attack", "move_in", "hold", "end_turn") if b in on), None)
            if button is None:
                break
            stood = state["fight"]["board"]["at"]
            option = on[button].options[0][0] if on[button].options else None
            state, acts = _press(rs, state, button, option, dice)
            for eid, at in stood.items():
                ways = [a["path"] for a in acts if a["do"] in ("move", "climb") and a["who"] == eid]
                for path in ways:
                    assert parse_square(path[0]) == tuple(at)
                    at = parse_square(path[-1])
                if state["fight"] is not None:
                    assert tuple(at) == tuple(state["fight"]["board"]["at"][eid])


def test_what_every_turn_brings_is_told_between_the_hero_and_the_foes() -> None:
    state = _state(DRAGONS, "P...F", "A1", "B1")
    wren = state["entities"]["pc"]
    wren["hp"] = 1
    wren["poisoned"] = {"kind": "lethal", "name": "Adder venom"}
    details = DRAGONS.upkeep(state, Faces(9)).details
    assert details[UPKEEP] == [
        {"do": "hurt", "who": "pc", "damage": 1},
        {"do": "fall", "who": "pc", "how": "down"},
    ]
    merged = {AFTER: [{"do": "c"}], UPKEEP: [{"do": "b"}], OWN: [{"do": "a"}]}
    assert [a["do"] for a in acts_in(merged)] == ["a", "b", "c"]

    state = _state(BORG, "P...F", "A1", "B1")
    state["entities"]["pc"].update(hp=0, bleeding={"dies_at": 0})
    details = BORG.upkeep(state, Dice(1)).details
    assert details[UPKEEP] == [{"do": "fall", "who": "pc", "how": "dead"}]


def test_the_chance_of_a_poisoned_blade_does_not_roll_for_ever() -> None:
    state = _legendary_state(weapon=None, items={"Sting": 1})
    state["entities"]["bones"]["hp"] = 20
    _wield(state, "Sting")
    chance = LEGENDS.hit_chance("pc", "attack", "bones", state)
    assert chance is not None and 0 < chance.percent <= 100


def _attacks(details: dict) -> list[tuple]:
    return [
        (a["who"], a["target"], a["hit"], a["damage"])
        for a in acts_in(details)
        if a["do"] == "attack"
    ]


def test_a_blow_struck_back_is_an_attack_and_not_just_harm() -> None:
    # The orc's parry shows a 1: it stops the blow and strikes back.
    state = _state(DRAGONS, "P...F", "A1", "B1")
    orc = {"foe_kind": "reeve", "weapon": "Spear", "skills": {"Blades": 14, "Evading": 9}}
    state["entities"]["orc"].update(orc)
    state["entities"]["pc"]["armor"] = None
    press = DRAGONS.press("pc", "attack", "orc", state)
    result = DRAGONS.resolve(DRAGONS.with_action_choice(press, "parry:Spear"), state, Faces(5, 1))
    lost = 30 - _applied(state, result.deltas)["entities"]["pc"]["hp"]
    assert lost > 0
    assert _attacks(result.details) == [("pc", "orc", False, 0), ("orc", "pc", True, lost)]
    assert "hurt" not in [a["do"] for a in acts_in(result.details)]


def test_a_free_attack_after_a_mishap_is_an_attack() -> None:
    rules = _mishap_rules("free_attack")
    state = _state(rules, "P...F", "A1", "B1")
    mine = rules.resolve(rules.press("pc", "attack", "orc", state), state, Faces(20, 5))
    blow = mine.details["mishap_blow"]["damage"]
    assert _attacks(mine.details) == [("pc", "orc", False, 0), ("orc", "pc", True, blow)]

    # And the hero gets one when the orc fumbles.
    state["entities"]["pc"]["weapon"] = "Sword"
    state["entities"]["orc"].update(foe_kind="cutpurse", weapon="Club", skills={"Blades": 11})
    del state["entities"]["orc"]["attack"], state["entities"]["orc"]["damage"]
    hold = rules.press("pc", "hold", None, state)
    stub = Resolution(True, "")
    after = rules.resolve_attacks(hold, stub, state, Faces(20, 5), "after")
    first, second = _attacks(after.details)
    assert first[:3] == ("orc", "pc", False) and second[:3] == ("pc", "orc", True)


def test_a_blow_at_a_foe_who_runs_is_an_attack() -> None:
    state = _state(DRAGONS, "P...F", "A1", "B1")
    rook = {"foe_kind": "cutpurse", "creature": "humanoid", "weapon": "Club", "hp": 7}
    state["entities"]["orc"].update(rook, skills={"Blades": 11, "Evading": 12})
    state["entities"]["pc"]["weapon"] = "Sword"
    picks = {"targets": [{"foe": "orc", "target": "flee", "phase": "after"}]}
    hold = DRAGONS.press("pc", "hold", None, state)
    after = DRAGONS.resolve_attacks(hold, Resolution(True, "", [], picks), state, Faces(20, 5))
    ((who, target, hit, _),) = _attacks(after.details)
    assert (who, target, hit) == ("pc", "orc", True)


def _on_board(state: dict, *who: str) -> dict:
    """A fight from another test's state, moved onto a small board."""
    ground = parse_board("yard", "A yard", "P..F\n...F", environment="yard")
    return {**state, "fight": fights.on_board(state["fight"], ground, 2, list(who))}


def test_every_throw_of_several_is_an_attack(many_abilities: D20) -> None:  # noqa: F811
    held = ["Javelin", "Javelin"]
    state = _on_board(_ability_state(many_abilities, weapon="Javelin", at_hand=held), "pc", "orc")
    params = {"target": "orc", "abilities": ["Knife storm"], "throws": 3}
    result = many_abilities.resolve(Action("attack", "pc", params), state, Dice(4))
    lost = 30 - _applied(state, result.deltas)["entities"]["orc"]["hp"]
    throws = _attacks(result.details)
    assert [t[:2] for t in throws] == [("pc", "orc")] * 3
    assert sum(t[3] for t in throws) == lost > 0 and {t[2] for t in throws} == {True, False}
    kinds = [a["do"] for a in acts_in(result.details)]
    assert "hurt" not in kinds
    assert json.loads(json.dumps(result.details)) == result.details  # as a saved turn has it


def test_a_foes_topple_is_an_attack() -> None:
    state = _on_board(_foe_moves_state(), "p", "ash", "rook", "jay")
    for eid, square in {"p": (0, 0), "ash": (0, 1), "rook": (1, 0), "jay": (1, 1)}.items():
        state["fight"] = fights._with_at(state["fight"], eid, square)
    for seed in range(30):
        after = _foe_moves_round(state, [{"foe": "rook", "target": "topple:p"}], Dice(seed))
        told = acts_in(after.details)
        tried = next(a for a in told if a["do"] == "attack" and a["who"] == "rook")
        assert (tried["target"], tried["how"], tried["damage"]) == ("p", "topple", 0)
        fell = {"do": "fall", "who": "p", "how": "prone"} in told
        assert tried["hit"] is fell
        if fell:
            break
    assert fell


def test_a_blow_struck_in_a_rage_is_an_attack() -> None:
    state, _, _ = _frighten(_fear_state(in_fight=True), RAGE)
    now = _on_board(state.to_json(), "pc", "rook")
    result = FEARS.resolve_compelled(Action("hold", "pc"), now, Dice(1))
    blow = next(a for a in acts_in(result.details) if a["do"] == "attack")
    assert (blow["who"], blow["target"], blow["hit"]) == ("pc", "rook", True)
    assert "hurt" not in [a["do"] for a in acts_in(result.details)]


def test_a_death_or_harm_before_the_action_is_told_in_d20_dr() -> None:
    # The hero's friend bleeds to death as the hero acts.
    state = _state(BORG, "P...F", "A1", "B1")
    state["entities"]["ash"] = {**state["entities"]["pc"], "name": "Ash", "hp": 0}
    state["entities"]["ash"]["bleeding"] = {"dies_at": 0}
    state["party"].append("ash")
    state["scene"]["present"].append("ash")
    state["fight"]["board"]["at"]["ash"] = [2, 0]
    died = {"do": "fall", "who": "ash", "how": "dead"}
    mine = BORG.resolve(BORG.press("pc", "attack", "orc", state), state, Faces(19))
    assert acts_in(mine.details)[0] == died
    state["entities"]["pc"].update(hp=0, bleeding={"dies_at": 0})
    refused = BORG.resolve(Action("attack", "pc", {"target": "orc"}), state, Faces(19))
    assert not refused.success and died in acts_in(refused.details)

    # A foe so awful that the sight of it hurts.
    state = _state(BORG, "P...F", "A1", "B1")
    state["fight"] = None
    state["entities"]["orc"]["terrify"] = {"damage": "d4"}
    ground = parse_board("yard", "A yard", "P...F", environment="yard").to_json()
    opening = Action("freeform", "pc", foes=FOES, board=ground)
    before = BORG.resolve_attacks(opening, None, state, Dice(1), "before")
    lost = 30 - _applied(state, before.deltas)["entities"]["pc"]["hp"]
    told = acts_in(before.details)
    assert (told[0]["do"], told[0]["who"]) == ("hurt", "pc") and told[0]["damage"] > 0
    struck = sum(a["damage"] for a in told if a["do"] == "attack")
    assert told[0]["damage"] + struck == lost


def test_a_foe_falls_before_the_next_blow() -> None:
    state = _state(DRAGONS, "P...F\n....F", "A1", "B1")
    state["entities"]["orc"]["hp"] = 1
    state["entities"]["imp"] = {**state["entities"]["orc"], "name": "Imp"}
    state["scene"]["present"].append("imp")
    fight = {**state["fight"], "cards": {"pc": 1, "orc": 2, "imp": 3}}
    fight["fighters"] = [*fight["fighters"], "imp"]
    state["fight"] = fights._with_at(fight, "imp", (0, 1))
    state["entities"]["pc"].update(weapon="Sword", wp=10, abilities=["Double cut"])
    params = {"target": "orc", "also": "imp", "abilities": ["Double cut"]}
    result = DRAGONS.resolve(Action("attack", "pc", params), state, Faces(2))
    told = [(a["do"], a.get("target") or a["who"]) for a in acts_in(result.details)]
    assert told == [("attack", "orc"), ("fall", "orc"), ("attack", "imp"), ("fall", "imp")]


@pytest.mark.parametrize("hits", [True, False])
def test_a_guard_who_strikes_first_attacks(many_abilities: D20, hits: bool) -> None:  # noqa: F811
    state = _ability_state(many_abilities, weapon="Hookblade", warding="Hold the line")
    fight = _on_board(state, "pc", "orc")["fight"]
    state["fight"] = fights._with_at(fight, "orc", (3, 1)) | {"cards": {"orc": 1, "pc": 2}}
    act = Action("test", "pc", {"skill": "Climbing"}, foes=FOES)
    dice = Faces(2 if hits else 19)
    after = many_abilities.resolve_attacks(act, None, state, dice, "before")
    told = acts_in(after.details)
    assert [(a["do"], a["who"]) for a in told[:3]] == [
        ("move", "orc"), ("attack", "pc"), ("attack", "orc"),
    ]  # fmt: skip
    assert told[1]["target"] == "orc" and told[1]["hit"] is hits
    assert "hurt" not in [a["do"] for a in told if a.get("who") == "orc"]


@pytest.mark.parametrize("face", [3, 19])
def test_a_riposte_is_an_attack_hit_or_miss(many_abilities: D20, face: int) -> None:  # noqa: F811
    state = _on_board(_ability_state(many_abilities, weapon="Sword"), "pc", "orc")
    state["fight"] = fights._with_at(state["fight"], "orc", (1, 0)) | {"cards": {"orc": 1, "pc": 2}}
    act = Action("test", "pc", {"skill": "Climbing"}, foes=FOES)
    picks = {"picks": [{"choice": "parry+Riposte", "option": None, "phase": "before"}]}
    stub = Resolution(True, "", [], picks)
    after = many_abilities.resolve_attacks(act, stub, state, Faces(3, 2, face), "before")
    first, back = _attacks(after.details)
    assert first == ("orc", "pc", False, 0)
    assert back[:3] == ("pc", "orc", face == 3) and (back[3] > 0) is (face == 3)

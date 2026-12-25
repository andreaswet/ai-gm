"""Nations keep a standing with the party, and it counts (D-256, issue #959)."""

from __future__ import annotations

import copy
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from charted import ROOT
from test_d20_dr_prizes import _state as _lashed
from test_d20_dr_seafight import SAMPLE, Script, _alongside, _turn
from test_d20_dr_seafight import _state as _at_sea
from test_sailing import _course, _sail, _state, pack, rules  # noqa: F401

from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.core.standing import holder, moved, nations, step
from aigm.dice import Dice
from aigm.pipeline.relations import group_deltas, nations_brief
from aigm.ruleset import Action, Foe, RulesPackError
from aigm.rulesets.d20_dr import D20DR, with_rules_pack
from aigm.session import CampaignSession, fake_providers
from aigm.session.campaign import new_pack_entities
from aigm.session.settings import SettingPackError, load_setting_pack

NORTH = {
    "kind": "faction",
    "name": "The North",
    "adjective": "Northern",
    "ports": ["gullhaven"],
    "rivals": ["south"],
    "members": [],
    "standing": {"score": 0},
}
SOUTH = {**NORTH, "name": "The South", "adjective": "Southern", "ports": [], "rivals": []}


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _world(state: dict, score: int = 0, price: int = 0) -> dict:
    state["entities"] |= copy.deepcopy({"north": NORTH, "south": SOUTH})
    state["entities"]["north"]["standing"] = {"score": score}
    if price:
        state["entities"]["north"]["prices_on_heads"] = {"player": {"silver": price}}
    if "raven" in state["entities"]:
        state["entities"]["raven"]["nation_flag"] = "north"
    return state


def _after(rs: D20DR, state: dict, result) -> dict:
    after = GameState.from_json(copy.deepcopy(state))
    for delta in result.deltas:
        assert rs.validate_delta(delta, after.to_json()), delta
        after = apply_delta(after, delta)
    return after.to_json()


def _scores(state: dict) -> tuple[int, int]:
    return tuple(state["entities"][n]["standing"]["score"] for n in ("north", "south"))  # type: ignore[return-value]


def test_a_wrecked_ship_costs_standing_and_pleases_rivals(rs):
    state = _world(_at_sea(rs, theirs={"hp": 1}))
    state["fight"] = _alongside(rs, state)
    orders = [{"order": "drop_anchor"}, {"order": "broadsides"}]
    result = _turn(rs, state, Script(6, 1, 20, 6, 6, 1), moves=[], orders=orders)
    after = _after(rs, state, result)
    assert _scores(after) == (-20, 8)
    assert "Your standing with The North falls to Wary." in result.details["notes"]


def test_a_ship_taken_on_deck_counts_once(rs):
    state = _world(_lashed(rs, theirs={"broken": False}), score=-20)
    down = {"kind": "character", "name": "Mate", "hp": 0, "max_hp": 4, "dead": True}
    state["entities"]["mate"] = down
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["mate"]}
    result = rs.resolve_attacks(Action("rest", "ann", {}, (Foe("mate"),)), None, state, Dice(1))
    assert any("ports are now shut" in n for n in result.details["notes"])
    after = _after(rs, state, result)
    assert _scores(after) == (-40, 8)
    press = rs.resolve(rs.press("ann", "prize:scuttle", "yes", after), after, Dice(1))
    assert _scores(_after(rs, after, press)) == (-40, 8)


def _in_port(rs: D20DR, score: int, price: int = 0) -> dict:
    state = _world(_at_sea(rs, mine={"hp": 10}), score, price)
    haven = {"kind": "place", "name": "Gullhaven", "scale": "location", "inside": "sea"}
    state["entities"]["gullhaven"] = haven
    state["entities"]["gull"]["inside"] = "gullhaven"
    state["entities"]["ann"]["coins"] = {"silver": 9000}
    held = state["entities"]["gull"]["ship"]
    state["entities"]["gull"]["ship"] = {**held, "cargo": 1, "hold": {"Barley": 1}}
    return state


WORKS = (
    ("sell_cargo", {}),
    ("provision", {"food": 3}),
    ("repair_ship", {"by": "shipwright", "days": 1}),
    ("upgrade_ship", {"upgrade": "canvas"}),
)


def test_an_unfriendly_nation_shuts_its_ports_until_it_is_won_back(rs):
    for kind, params in WORKS:
        no = rs.resolve(Action(kind, "ann", params), _in_port(rs, -40), Dice(1))
        assert not no.success and not no.deltas
        assert "The North is Unfriendly toward you" in no.summary
        assert rs.resolve(Action(kind, "ann", params), _in_port(rs, -39), Dice(1)).success
    crew = rs.resolve(Action("repair_ship", "ann", {"by": "crew"}), _in_port(rs, -90), Dice(1))
    assert crew.success
    buttons = {b.id: b for b in rs.panel("ann", _in_port(rs, -90)).buttons}
    assert not buttons["port:sell"].enabled and buttons["port:sell"].reason.endswith("is Hostile")
    assert [value for value, _ in buttons["port:mend"].options] == ["hull:crew"]


def test_a_friendly_nations_shipwrights_ask_less(rs):
    def cost(score: int) -> str:
        done = rs.resolve(Action(*WORKS[-1][:1], "ann", WORKS[-1][1]), _in_port(rs, score), Dice(1))
        return done.details["notes"][-1]

    assert cost(39).endswith("for 4000 silver, paid.")
    assert cost(40).endswith("for 3200 silver, paid.")


def _met(pack, rules, score: int, price: int = 0):  # noqa: F811
    """Voyages on which the sample's patrol, the only meeting left, is met."""
    sea = rules.pack.sea
    only = tuple(m for m in sea.meetings if m.id == "patrol")
    rules = D20DR(replace(rules.pack, sea=replace(sea, meetings=only)))
    state = _state(pack, rules)
    state.entities["gull"].attrs["ship"]["met"] = ["patrol"]  # it comes again
    for nid, nation in (("north", NORTH), ("south", SOUTH)):
        attrs = {k: v for k, v in nation.items() if k != "kind"}
        state.entities[nid] = Entity(nid, "faction", {**attrs, "standing": {"score": score}})
    if price:
        state.entities["north"].attrs["prices_on_heads"] = {"player": {"silver": price}}
    corner = pack.atlas.maps["isles"].point((13, 0))
    held = _course(pack, rules, state, None, corner, (100000, 100000), corner)
    for seed in range(40):
        after, done = _sail(rules, state, held, seed)
        if done.stop == "met":
            yield after, done


def test_ships_fly_flags_and_come_again(pack, rules):  # noqa: F811
    flags, made_up = set(), 0
    for after, done in _met(pack, rules, 0):
        ships = [e.attrs for e in after.places_in_sight(after.place_chain("gull"))]
        if not ships:
            made_up += 1
            assert "met" not in done.resolution.details
            continue
        (ship,) = ships
        flags.add(ship["nation_flag"])
        word = "Northern" if ship["nation_flag"] == "north" else "Southern"
        assert ship["label"].startswith(f"{word} ") and ship["sighted"]["mind"] == "hunts"
        assert word in nations_brief(after)
    assert flags == {"north", "south"} and made_up


def test_a_friendly_nations_ships_do_not_hunt(pack, rules):  # noqa: F811
    minds = {
        e.attrs["sighted"]["mind"]
        for after, _ in _met(pack, rules, 40)
        for e in after.places_in_sight(after.place_chain("gull"))
    }
    assert minds == {"holds"}


def test_a_hunter_in_sight_gives_up_when_its_nation_becomes_a_friend(pack, rules):  # noqa: F811
    after = next(a for a, _ in _met(pack, rules, 39) if a.places_in_sight(a.place_chain("gull")))
    (ship,) = after.places_in_sight(after.place_chain("gull"))

    assert rules.helm(after.to_json()).sights[0].does == "steers for you"
    after.entities[ship.attrs["nation_flag"]].attrs["standing"] = {"score": 40}
    assert rules.helm(after.to_json()).sights[0].does == "holds her course"


def test_who_holds_a_place():
    entities = {
        "north": NORTH,
        "gullhaven": {"inside": "isle"},
        "tavern": {"inside": "gullhaven"},
        "isle": {"inside": "tavern"},  # a loop never hangs
    }
    assert holder(entities, "tavern") == "north"
    assert holder({**entities, "north": SOUTH}, "tavern") is None
    assert holder(entities, None) is None


def test_standing_stays_in_range_and_remembers_what_it_lost():
    low = moved({"standing": {"score": -95}}, -20)
    assert low == {"score": -100, "lost": 5} and step(low["score"]) == "Hostile"


def test_the_story_does_not_count_a_ship_again():
    before = GameState(scene=Scene(None, []))
    before.add(Entity("north", "faction", {k: v for k, v in NORTH.items() if k != "kind"}))
    acts = {"acts": [{"id": "north", "kind": "real harm", "witness": "seen"}]}
    assert group_deltas(acts, before, before=before)
    after = before.copy()
    after.entities["north"].attrs["standing"] = {"score": -20, "lost": 20}  # by the rules
    assert group_deltas(acts, after, before=before) == []


def test_the_narrator_hears_of_a_shut_port():
    state = GameState(scene=Scene("gullhaven", []))
    state.add(Entity("gullhaven", "place", {"name": "Gullhaven", "scale": "location"}))
    assert nations_brief(state) == ""
    north = {k: v for k, v in NORTH.items() if k != "kind"}
    state.add(Entity("north", "faction", {**north, "standing": {"score": -50}}))
    text = nations_brief(state, with_rules_pack(SAMPLE))
    assert "Unfriendly toward the player" in text and "ports are shut" in text
    assert "shut" not in nations_brief(state)  # other rules shut nothing


NATIONS = """
[[nations]]
id = "north"
name = "The North"
adjective = "Northern"
ports = ["gullhaven"]
rivals = ["south"]
goal = "Rule every reef."

[[nations]]
id = "south"
name = "The South"
adjective = "Southern"
ports = ["thornkey"]
"""


def _saltreach(folder: Path, more: str) -> Path:
    shutil.copytree(ROOT / "settings" / "saltreach", folder)
    with (folder / "setting.toml").open("a") as file:
        file.write(more)
    return folder


def test_a_campaign_shows_its_nations_and_an_old_one_gets_them(tmp_path):
    folder = _saltreach(tmp_path / "settings" / "saltreach", NATIONS)
    shutil.copytree(SAMPLE, tmp_path / "rules" / "sea")
    path = tmp_path / "one.sqlite3"
    game = CampaignSession.create(
        path,
        "d20_dr",
        "Ann",
        providers_factory=fake_providers,
        setting_id="saltreach",
        rules_pack="sea",
        data_dir=tmp_path,
    )
    assert [(n.name, n.step, n.means) for n in game.nations()] == [
        ("The North", "Neutral", ()),
        ("The South", "Neutral", ()),
    ]
    setting = load_setting_pack(folder)
    known = dict.fromkeys((p.id for p in (*setting.places, *setting.people)), False)
    assert [e.id for e in new_pack_entities(setting, known)] == ["north", "south"]
    assert list(nations({e.id: e.attrs for e in setting.nations})) == ["north", "south"]


@pytest.mark.parametrize(
    ("old", "new", "why"),
    [
        ('["gullhaven"]', '["nowhere"]', "nowhere"),
        ('["thornkey"]', '["gullhaven"]', "only this nation"),
        ('["south"]', '["west"]', "other nations"),
        ('adjective = "Northern"\n', "", "adjective"),
        ("goal =", "wants =", "unknown fields"),
        ('id = "south"', 'id = "gullhaven"', "gullhaven"),
    ],
)
def test_a_bad_nation_is_refused(tmp_path, old, new, why):
    folder = _saltreach(tmp_path / "saltreach", NATIONS.replace(old, new, 1))
    with pytest.raises(SettingPackError, match=why):
        load_setting_pack(folder)


def test_a_bad_flag_is_refused(tmp_path):
    shutil.copytree(SAMPLE, tmp_path / "sea")
    file = tmp_path / "sea" / "rules.toml"
    file.write_text(file.read_text().replace("flag = true", 'flag = "north"'))
    with pytest.raises(RulesPackError, match="flag"):
        with_rules_pack(tmp_path / "sea")

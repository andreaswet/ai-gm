"""What a beaten enemy leaves behind in d20_dr (D-291, issue #976)."""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from pathlib import Path

import pytest

from aigm.core import GameState, apply_delta
from aigm.dice import BACKGROUND, Dice
from aigm.llm import Completion, Usage
from aigm.llm.fake import FakeProvider
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.items import item_deltas
from aigm.ruleset import Foe, IntentError
from aigm.rulesets.d20_dr import D20DR, fight, with_rules_pack, worn
from aigm.rulesets.d20_dr.sheet import Changes
from aigm.session.loot import loot_view

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _met(rs: D20DR, seed: int = 1, kind: str | None = "freebooter", **foe: object) -> dict:
    """The state once a foe of ``kind`` has begun to fight."""
    entities = {
        "road": {"kind": "place", "name": "The Quay", "scale": "location"},
        "ann": {"kind": "character", **rs.new_character({"name": "Ann"})},
        "foe": {"kind": "character", "label": "a freebooter", **foe},
    }
    state = {
        "entities": entities,
        "scene": {"location": "road", "present": ["ann", "foe"]},
        "party": ["ann"],
        "turn": 1,
        "clock": 0,
    }
    changes = Changes(state)
    rs._first_fight(changes, Foe("foe", "normal", kind=kind), Dice(seed))
    after = GameState.from_json(copy.deepcopy(state))
    for delta in changes.deltas:
        assert rs.validate_delta(delta, after.to_json()), delta
        after = apply_delta(after, delta)
    return after.to_json()


def _take(rs: D20DR, state: dict, *rows: dict) -> tuple[dict, list]:
    now = GameState.from_json(copy.deepcopy(state))
    plain = now.to_json()
    deltas, bad = item_deltas(
        {"items": [{"id": "ann", "change": "taken", "from": "foe", **row} for row in rows]},
        now,
        ["ann"],
        rs.coin_units(),
        beaten=lambda holder: rs.loot_refusal(holder, plain),
        gear=lambda holder: rs.worn_gear(holder, plain),
    )
    for delta in deltas:
        now = apply_delta(now, delta)
    return now.to_json(), [why for _, why in bad]


def test_a_foe_leaves_the_weapons_it_fought_with(rs):
    carried = set()
    for seed in range(12):
        foe = _met(rs, seed)["entities"]["foe"]
        names = [a.name for a in fight.foe_attacks(foe, rs.pack)]
        blade = next(n for n in names if n in ("Club", "Spear"))
        assert names == [blade, "Hand cannon", "Kick"]
        foe["items"].pop("bandages", None)  # one in four carries some (D-283)
        assert foe["items"] == {blade: 1, "Hand cannon": 1, "Padded coat": 1}
        carried.add(blade)
    assert carried == {"Club", "Spear"}  # one or the other, by the dice


def test_a_foes_armor_is_no_better_when_it_is_taken(rs):
    state = _met(rs)
    foe = state["entities"]["foe"]
    assert fight.tier(foe) == 1 and foe["wears"] == "Padded coat"
    bare = {**state, "entities": {**state["entities"], "foe": {**foe, "surrendered": True}}}
    after, _ = _take(rs, bare, {"item": "Padded coat"})
    assert fight.tier(after["entities"]["foe"]) == 0  # and he is no longer protected by it
    changes = Changes(copy.deepcopy(state))
    fight.drop_tier(changes, "foe")
    assert fight.tier(changes["foe"]) == 0 and "Padded coat" not in changes["foe"]["items"]

    foe |= {"armor": 2, "wears": "Ring vest", "items": {"Ring vest": 1}}
    changes = Changes(copy.deepcopy(state))
    fight.drop_tier(changes, "foe")
    changes.set("foe", "dead", True)
    now = GameState.from_json(copy.deepcopy(state))
    for delta in changes.deltas:
        assert rs.validate_delta(delta, now.to_json()), delta
        now = apply_delta(now, delta)
    after, _ = _take(rs, now.to_json(), {"item": "Ring vest"})
    changes = Changes(after)
    assert worn.wear(rs, changes, "ann", "Ring vest").success
    assert fight.tier(changes["ann"]) == 1  # still as damaged as on him


def test_natural_attacks_and_beasts_leave_nothing(rs):
    beast = _met(rs, kind="sea-beast")["entities"]["foe"]
    assert "items" not in beast and "coins" not in beast
    bones = _met(rs, kind="bone-walker")["entities"]["foe"]
    assert "items" not in bones and "coins" not in bones  # a person's shape, but penniless
    assert all("items" not in _met(rs, n, "bone-walker")["entities"]["foe"] for n in range(12))


def test_a_thing_is_taken_once_and_only_from_the_beaten(rs):
    state = _met(rs)
    gun = {"item": "Hand cannon"}
    assert _take(rs, state, gun)[1] == ["a freebooter is not beaten"]
    assert _take(rs, {**state, "fight": {"foes": ["foe"]}}, gun)[1] == [
        "a freebooter is still fighting"
    ]
    for beaten in ({"surrendered": True}, {"dead": True}, {"hp": 0}):
        down = copy.deepcopy(state)
        down["entities"]["foe"].update(beaten)
        after, bad = _take(rs, down, gun)
        assert bad == [] and after["entities"]["ann"]["items"]["Hand cannon"] == 1
        assert _take(rs, after, gun)[1] == ["a freebooter doesn't carry 1 Hand cannon"]
        left = [a.name for a in fight.foe_attacks(after["entities"]["foe"], rs.pack)]
        assert "Hand cannon" not in left and "Kick" in left  # nor can it shoot with it


def test_silver_is_rolled_once_and_logged(rs):
    def purse(seed: int, **foe: object) -> int:
        return _met(rs, seed, **foe)["entities"]["foe"]["coins"].get("silver", 0)

    ordinary = [purse(seed) for seed in range(20)]
    assert ordinary == [purse(seed) for seed in range(20)]
    assert min(ordinary) >= 2 and max(ordinary) <= 12
    assert max(purse(seed, name="Red Moll") for seed in range(20)) > 12
    assert purse(1, kind=None) >= 2  # a foe with no sheet of its own is a person too
    assert _met(rs, coins={"silver": 3})["entities"]["foe"]["coins"] == {"silver": 3}
    dice, state = Dice(1), _met(rs)
    del state["entities"]["foe"]["hp"]
    del state["entities"]["foe"]["coins"]
    rs._first_fight(Changes(state), Foe("foe", kind="freebooter"), dice)
    assert f"{BACKGROUND}a freebooter silver" in [r.label for r in dice.log]


def _sure(rs: D20DR, percent: int = 100) -> D20DR:
    """The same rules with every foe carrying a personal item, or none."""
    sure = replace(rs.pack.gear.spoils, keepsake=percent, leader_keepsake=percent)
    return D20DR(replace(rs.pack, gear=replace(rs.pack.gear, spoils=sure)))


def test_a_personal_item_is_rare_and_waits_for_the_end_of_the_fight(rs):
    met = [_met(rs, seed)["entities"]["foe"] for seed in range(400)]
    named = [_met(rs, seed, name="Red Moll")["entities"]["foe"] for seed in range(400)]
    assert 8 <= sum("keepsake" in foe for foe in met) <= 34  # 5 percent of 400 is 20
    assert 75 <= sum("keepsake" in foe for foe in named) <= 125  # 25 percent is 100
    assert "keepsake" not in _met(_sure(rs, 0))["entities"]["foe"]
    state = _met(_sure(rs))
    assert rs.keepsakes(state) == ()
    state["entities"]["foe"]["dead"] = True
    assert rs.keepsakes(state) == ("foe",)
    assert rs.keepsakes({**state, "fight": {"foes": ["foe"]}}) == ()


@pytest.mark.parametrize(
    ("item", "why"),
    [
        ("12 gold coins", "no money"),
        ("Silver", "no money"),
        ("a rusty club", "already have"),
        ("Padded coat", "already have"),
        ("Barley", "already have"),
        ("enchanted ring", "no powers"),
        ("a young prisoner", "a person"),
        ("a very long list of all his debts", "up to 6 words"),
        ("", "up to 6 words"),
        (["ring"], "up to 6 words"),
    ],
)
def test_code_refuses_a_personal_item_that_is_more_than_that(rs, item, why):
    state = _met(_sure(rs), dead=True)
    with pytest.raises(IntentError, match=why):
        rs.name_keepsake("foe", item, state)


def test_a_relic_is_no_personal_item_and_a_portrait_is(rs):
    state = _met(_sure(rs), dead=True)
    relic = next(iter(rs.pack.magic.relics))
    with pytest.raises(IntentError, match="already have"):
        rs.name_keepsake("foe", relic, state)
    items = rs.name_keepsake("foe", "portrait of a young priest", state)[0].value
    assert items["portrait of a young priest"] == 1
    with pytest.raises(IntentError, match="nobody beaten"):
        rs.name_keepsake(["foe"], "a key", state)


def test_the_gm_names_one_thing_and_the_loot_list_shows_it_all(rs):
    rules, usage = _sure(rs), Usage(0, 0, 0.0)
    report = {
        "deltas": [],
        "scene": {},
        "happened": "",
        "keepsakes": [{"from": "foe", "item": "a brass key"}, {"from": "foe", "item": "a pipe"}],
        "items": [{"id": "ann", "item": "a brass key", "change": "taken", "from": "foe"}],
    }
    story = FakeProvider([Completion("She turns him over.", usage)] * 2)
    notes = FakeProvider(
        [Completion(json.dumps(r), usage) for r in (report, {"deltas": [], "scene": {}})]
    )
    intent = FakeProvider([Completion('{"kind": "freeform"}', usage)] * 2)
    state = GameState.from_json(_met(rules, dead=True))
    with MemoryStore(":memory:") as memory:
        providers = Providers(intent, story, notes)
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "ann")
        first = pipeline.run("I go through his pockets.", state, 1)
        pipeline.run("I look around.", first.state, 2)
    foe, ann = (first.state.entities[e].attrs for e in ("foe", "ann"))
    assert ann["items"]["a brass key"] == 1 and "a brass key" not in foe["items"]
    assert not any("pipe" in item for item in foe["items"])  # one thing, once
    told = [c.messages[-1]["content"] for c in story.calls]
    asked = [c.messages[-1]["content"] for c in notes.calls]
    assert "- foe: a freebooter" in told[0] and "Personal items" in asked[0]
    assert "one personal item on them" not in told[1] and "Personal items" not in asked[1]
    assert "Hand cannon" in told[1]  # what is left is told as his
    view = loot_view(first.state, rules, ["ann"], "ann")
    assert view is not None
    where, things = view.lines[0]
    assert where == "On a freebooter" and "Hand cannon" in things and "Padded coat" in things
    assert any("silver" in thing for thing in things)


def test_a_fallen_companion_leaves_what_was_in_hand_and_on(rs):
    state = _met(rs)
    own = {"weapon": "Club", "armor_item": "Ring vest", "armor": 2, "dead": True, "items": {}}
    state["entities"]["foe"] = {**state["entities"]["ann"], "name": "Bo", **own}
    after, bad = _take(rs, state, {"item": "club"}, {"item": "Ring vest"})
    assert bad == [] and after["entities"]["foe"]["weapon"] is None
    assert after["entities"]["ann"]["items"]["Ring vest"] == 1
    assert "item_wear" not in after["entities"]["ann"]  # as good as new

    state["entities"]["foe"]["armor"] = 1  # hit hard before the fall
    after, _ = _take(rs, state, {"item": "Ring vest"})
    assert after["entities"]["ann"]["item_wear"] == {"Ring vest": [1]}
    changes = Changes(after)
    assert worn.wear(rs, changes, "ann", "Ring vest").success
    assert fight.tier(changes["ann"]) == 1

    state["entities"]["ann"] |= {"items": {"Ring vest": 1}, "item_wear": {"Ring vest": [0]}}
    after, _ = _take(rs, state, {"item": "Ring vest"})
    assert after["entities"]["ann"]["item_wear"] == {"Ring vest": [0, 1]}  # beside one like it


@pytest.mark.parametrize("ready", [{"loaded": ["Hand cannon"]}, {"reloading": {"Hand cannon": 1}}])
def test_a_gun_from_a_fallen_hand_is_as_ready_as_it_was(rs, ready):
    state = _met(rs)
    fallen = {**state["entities"]["ann"], "name": "Bo", "weapon": "Hand cannon", "dead": True}
    state["entities"]["foe"] = {**fallen, "loaded": [], "reloading": {}, "items": {}, **ready}
    after, bad = _take(rs, state, {"item": "Hand cannon"})
    assert bad == []
    changes = Changes(after)
    assert worn.wear(rs, changes, "ann", "Hand cannon").success
    for field, value in ready.items():
        assert changes["ann"][field] == value
        assert not after["entities"]["foe"][field]  # and it went with the gun

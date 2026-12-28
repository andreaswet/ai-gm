"""The treasure deck and special finds named once (D-134, D-135, issue #569)."""

from __future__ import annotations

import copy
import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from test_tables import ASKED, NAMED, _pack

from aigm import registry
from aigm.core import DeltaError, Entity, GameState, Scene, apply_delta
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.apply import _apply_checked
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.items import ITEMS, item_deltas
from aigm.ruleset import StateDelta
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import treasure as deck
from aigm.rulesets.d20.hoard import FINDS, draw_deltas, finds, named_deltas, used_up
from aigm.rulesets.d20.pack import load_rules_pack
from aigm.session.campaign import _replayed
from aigm.session.settings import SettingPack, SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"
SETTING = Path(__file__).parents[2] / "playtests" / "settings" / "brackenreach"
BASE = registry.load("d20", SAMPLE)
assert isinstance(BASE, D20)
USAGE = Usage(1, 1, 0.0)
# A made-up deck: one plain card and three special ones.
CARDS = """
[[treasures]]
id = "coins"
item = "mark"
count = "2d6"

[[treasures]]
id = "blade"
special = true
category = "weapon"
item = "Sword"
effect = "mastercrafted"

[[treasures]]
id = "scroll"
special = true
category = "carried"
item = "Scroll"
effect = "scroll"
spell = "Still water"

[[treasures]]
id = "open"
special = true
category = "weapon"
"""


def _rules(tmp_path: Path, cards: str = CARDS) -> Path:
    folder = shutil.copytree(SAMPLE, tmp_path / "rules")
    rules = folder / "rules.toml"
    rules.write_text(rules.read_text() + cards)
    return folder


_FOLDER: list[Path] = []


@pytest.fixture
def rs(tmp_path: Path) -> D20:
    rules = copy.copy(BASE)
    _FOLDER[:] = [_rules(tmp_path)]
    rules.pack = load_rules_pack(_FOLDER[0])
    return rules


def _state(treasure: int = 2) -> GameState:
    state = GameState(scene=Scene("vault", ["pc"]))
    state.add(Entity("vault", "place", {"name": "Vault", "scale": "area", "treasure": treasure}))
    state.add(Entity("pc", "character", {**BASE.new_character({"name": "Wren"})}))
    return state


def _apply(state: GameState, deltas: list) -> GameState:
    for delta in deltas:
        state = apply_delta(state, delta)
    return state


@pytest.mark.parametrize(
    ("card", "error"),
    [
        ('special = true\ncategory = "weapon"\neffect = "heal"', "a weapon may only have"),
        ('special = true\ncategory = "gem"', "category must be one of"),
        ('special = true\ncategory = "weapon"\nitem = "Plate"', "not a weapon the rules know"),
        ('special = true\ncategory = "potion"\neffect = "spell_once"\nspell = "Hex"', "spell"),
        (
            'special = true\ncategory = "armor"\neffect = "armor_bonus"\nspell = "Still water"',
            "one",
        ),
        ('item = "Rope"\ncount = "lots"', "count must be"),
        ('item = "Rope"\neffect = "heal"', "a plain card names an item"),
    ],
)
def test_a_card_off_its_category_list_is_refused_at_load(
    tmp_path: Path, card: str, error: str
) -> None:
    with pytest.raises(Exception, match=error):
        load_rules_pack(_rules(tmp_path, f'\n[[treasures]]\nid = "bad"\n{card}\n'))


def test_a_place_draws_its_cards_once_and_the_same_for_the_same_seed(rs: D20) -> None:
    draws = []
    for _ in range(2):
        state = _state()
        state = _apply(state, draw_deltas(state, rs, Dice(4)))
        draws.append((state.entities["vault"].attrs[ITEMS], finds(state)))
        assert state.entities["vault"].attrs["treasure"] is None
        assert draw_deltas(state, rs, Dice(4)) == []  # drawn on the first visit only
    assert draws[0] == draws[1]
    assert sum(draws[0][0].values()) >= 2


def test_a_card_may_roll_on_a_table_and_multiply_its_count(tmp_path: Path) -> None:
    cards = """
[[treasures]]
id = "purse"
item = "mark"
count = "2d6x10"

[[treasures]]
id = "gem"
table = ["2 mark", "Rope", "Sword"]

[[treasures]]
id = "fine"
special = true
category = "weapon"
effect = "mastercrafted"
table = ["Sword", "Club"]
"""
    rules = copy.copy(BASE)
    rules.pack = load_rules_pack(_rules(tmp_path, cards))
    purse, gem, fine = rules.pack.treasures
    assert (purse.count, purse.times) == ((2, 6), 10)
    assert gem.table == (("mark", 2), ("Rope", None), ("Sword", None))
    for seed in range(12):
        for find in rules.draw_treasure(3, [], Dice(seed)):
            if find.special is not None:
                assert find.item in ("Sword", "Club") and find.special["item"] == find.item
            elif find.item == "mark":
                assert find.count == 2 or find.count % 10 == 0
            else:
                assert find.item in ("Rope", "Sword") and find.count == 1
    bad = '\n[[treasures]]\nid = "x"\nspecial = true\ncategory = "weapon"\n'
    bad += 'table = ["Plate", "Sword"]\n'
    with pytest.raises(Exception, match="not a weapon the rules know"):
        load_rules_pack(_rules(tmp_path / "bad", bad))


def test_a_drawn_special_card_does_not_come_back(rs: D20) -> None:
    seen: list[str] = []
    for _ in range(3):
        for find in rs.draw_treasure(1, seen, Dice(len(seen))):
            if find.special is not None:
                assert find.special["card"] not in seen
                seen.append(find.special["card"])
    rs.pack = replace(rs.pack, treasures=tuple(c for c in rs.pack.treasures if c.category))
    assert rs.draw_treasure(5, ["blade", "scroll", "open"], Dice(1)) == []


def _found(rs: D20, card: str) -> GameState:
    """The vault with only ``card`` of the made-up deck, drawn."""
    full = load_rules_pack(_FOLDER[0]).treasures
    rs.pack = replace(rs.pack, treasures=tuple(c for c in full if c.id == card))
    state = _state(1)
    return _apply(state, draw_deltas(state, rs, Dice(1)))


def test_a_special_find_is_named_once(rs: D20) -> None:
    state = _found(rs, "blade")
    assert state.entities["vault"].attrs[ITEMS] == {"unusual sword": 1}
    row = {"item": "Unusual sword", "name": "Varga's Thorn", "history": "It broke a siege."}
    deltas, bad = named_deltas({"named_finds": [row]}, state, ["pc"], rs)
    state = _apply(state, deltas)
    assert bad == [] and state.entities["vault"].attrs[ITEMS] == {"Varga's Thorn": 1}
    kept = finds(state)["Varga's Thorn"]
    assert kept["history"] == "It broke a siege." and kept["effect"] == "mastercrafted"
    again = {"item": "Varga's Thorn", "name": "Dawnbreaker", "history": "Another tale."}
    _, bad = named_deltas({"named_finds": [again]}, state, ["pc"], rs)
    assert "already has its name" in bad[0][1]


def test_an_ordinary_find_takes_no_name(rs: D20) -> None:
    state = _found(rs, "coins")
    assert finds(state) == {}
    row = {"item": "mark", "name": "Lucky Coin", "history": "Old."}
    _, bad = named_deltas({"named_finds": [row]}, state, ["pc"], rs)
    assert "only a special find" in bad[0][1]


def test_an_open_card_takes_the_ais_pick_only_from_its_list(rs: D20) -> None:
    state = _found(rs, "open")
    assert state.entities["vault"].attrs[ITEMS] == {"unusual weapon": 1}
    assert "one of mastercrafted, spell, damage_bonus" in rs.describe_find(
        finds(state)["unusual weapon"]
    )
    row = {"item": "unusual weapon", "name": "Ash Fang", "history": "Old and keen."}
    for pick, error in (
        ({"base": "Sword", "effect": "heal"}, "a weapon may only have"),
        ({"base": "Plate", "effect": "damage_bonus"}, "not a weapon the rules know"),
        ({"base": "Sword", "effect": "spell"}, "spell must be one the rules know"),
    ):
        _, bad = named_deltas({"named_finds": [{**row, **pick}]}, state, ["pc"], rs)
        assert error in bad[0][1]
    pick = {"base": "Sword", "effect": "damage_bonus"}
    deltas, bad = named_deltas({"named_finds": [{**row, **pick}]}, state, ["pc"], rs)
    assert bad == []
    kept = finds(_apply(state, deltas))["Ash Fang"]
    assert (kept["item"], kept["effect"]) == ("Sword", "damage_bonus")


def test_a_scroll_is_gone_after_one_use_and_a_sword_is_never_used_up(rs: D20) -> None:
    for card, key in (("scroll", "unusual scroll"), ("blade", "unusual sword")):
        state = _found(rs, card)
        take = [{"id": "pc", "item": key, "change": "picked up"}]
        state = _apply(state, item_deltas({"items": take}, state, ["pc"])[0])
        special = used_up(state, rs)
        use = [{"id": "pc", "item": key, "change": "used"}]
        deltas, bad = item_deltas({"items": use}, state, ["pc"], finds=special)
        if card == "scroll":
            assert bad == [] and key not in _apply(state, deltas).entities["pc"].attrs[ITEMS]
        else:
            assert bad[0][1] == f"{key} is not used up"
        made = [{"id": "pc", "item": key, "change": "gained"}]
        _, bad = item_deltas({"items": made}, state, ["pc"], finds=special)
        assert "is a special find" in bad[0][1]


def test_a_turn_at_a_treasure_place_draws_and_names_the_find(rs: D20) -> None:
    rs.pack = replace(rs.pack, treasures=tuple(c for c in rs.pack.treasures if c.id == "blade"))
    extracted = {
        "deltas": [],
        "items": [{"id": "pc", "item": "unusual sword", "change": "picked up"}],
        "named_finds": [
            {"item": "unusual sword", "name": "Varga's Thorn", "history": "It broke a siege."}
        ],
    }
    narrator = FakeProvider([Completion("A sword gleams. Varga's Thorn, it is called.", USAGE)])
    extractor = FakeProvider([Completion(json.dumps(extracted), USAGE)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', USAGE)]), narrator, extractor
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rs, providers, memory, TurnPrompts.load(), "pc")
        after = pipeline.run("I search the vault.", _state(1), 7).state
    assert "A special find lies here" in json.dumps(narrator.calls[0].messages)
    call = extractor.calls[0]
    assert "named_finds" in call.json_schema["properties"]
    assert "unusual sword" in call.messages[-1]["content"]
    assert after.entities["pc"].attrs[ITEMS]["Varga's Thorn"] == 1
    assert after.campaign[FINDS]["Varga's Thorn"]["name"] == "Varga's Thorn"


def test_walking_into_a_treasure_place_lays_it_out_on_that_turn(rs: D20) -> None:
    rs.pack = replace(rs.pack, treasures=tuple(c for c in rs.pack.treasures if c.id == "blade"))
    state = _state(1)
    state.add(Entity("hall", "place", {"name": "Hall", "scale": "area"}))
    state.scene = Scene("hall", ["pc"])
    report = {
        "deltas": [],
        "scene": {"location": "vault", "came_along": []},
        "items": [{"id": "pc", "item": "unusual sword", "change": "picked up"}],
    }
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
        FakeProvider([Completion("You step into the vault; a sword lies there.", USAGE)]),
        FakeProvider([Completion(json.dumps(report), USAGE)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rs, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("I go into the vault.", state, 7)
    after = result.state
    assert after.scene.location == "vault" and after.entities["vault"].attrs["treasure"] is None
    assert after.entities["pc"].attrs[ITEMS].get("unusual sword") == 1
    assert (
        _replayed(state, result.event).entities["pc"].attrs[ITEMS]
        == after.entities["pc"].attrs[ITEMS]
    )


def test_a_draw_left_unnamed_is_kept_when_the_campaign_reopens(rs: D20) -> None:
    rs.pack = replace(rs.pack, treasures=tuple(c for c in rs.pack.treasures if c.id == "blade"))
    narrator = FakeProvider([Completion("Something glints in the dust.", USAGE)])
    extractor = FakeProvider([Completion('{"deltas": []}', USAGE)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', USAGE)]), narrator, extractor
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rs, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("I search the vault.", _state(1), 7)
    replayed = _replayed(_state(1), result.event)
    assert replayed.entities["vault"].attrs[ITEMS] == {"unusual sword": 1}
    assert replayed.entities["vault"].attrs["treasure"] is None
    assert finds(replayed) == finds(result.state)


def test_a_drawn_find_never_takes_the_key_of_an_item_already_there(rs: D20) -> None:
    full = load_rules_pack(_FOLDER[0]).treasures
    rs.pack = replace(rs.pack, treasures=tuple(c for c in full if c.id == "blade"))
    state = _state(1)
    state.entities["vault"].attrs[ITEMS] = {"Unusual sword": 3}
    state = _apply(state, draw_deltas(state, rs, Dice(1)))
    assert state.entities["vault"].attrs[ITEMS] == {"Unusual sword": 3, "unusual sword 2": 1}
    assert list(finds(state)) == ["unusual sword 2"]


def test_two_finds_cannot_take_the_same_name_in_one_report(rs: D20) -> None:
    full = load_rules_pack(_FOLDER[0]).treasures
    rs.pack = replace(rs.pack, treasures=tuple(c for c in full if c.id in ("blade", "scroll")))
    state = _state(2)
    state = _apply(state, draw_deltas(state, rs, Dice(1)))
    rows = [
        {"item": key, "name": "Same Name", "history": "Old."}
        for key in ("unusual sword", "unusual scroll")
    ]
    deltas, bad = named_deltas({"named_finds": rows}, state, ["pc"], rs)
    state = _apply(state, deltas)
    assert len(bad) == 1 and "new name" in bad[0][1]
    assert sum(state.entities["vault"].attrs[ITEMS].values()) == 2


def test_a_shield_can_be_an_armor_find(tmp_path: Path) -> None:
    card = '\n[[treasures]]\nid = "guard"\nspecial = true\ncategory = "armor"\nitem = "Buckler"\n'
    pack = load_rules_pack(_rules(tmp_path, card + 'effect = "armor_bonus"\n'))
    assert [c.item for c in pack.treasures] == ["Buckler"]
    rules = copy.copy(BASE)
    rules.pack = pack
    find = {"category": "armor", "item": None, "effect": "armor_bonus", "card": "x"}
    assert rules.check_find({**find, "item": "Buckler"}) is None
    assert rules.check_find({**find, "item": "Hookblade"}) is not None


def test_a_find_cannot_take_the_name_of_ordinary_gear(rs: D20) -> None:
    state = _found(rs, "blade")
    for name in ("mark", "healing draught", "Sword"):  # a plain card, an item, a weapon
        row = {"item": "unusual sword", "name": name, "history": "Old."}
        deltas, bad = named_deltas({"named_finds": [row]}, state, ["pc"], rs)
        assert deltas == [] and "new name" in bad[0][1]


def test_a_find_named_as_it_changes_hands_or_is_used_keeps_its_name(rs: D20) -> None:
    for card, change in (("blade", "given"), ("scroll", "used")):
        state = _found(rs, card)
        state.add(Entity("ally", "character", {"name": "Bram"}))
        state.scene.present.append("ally")
        key = next(iter(finds(state)))
        rows = [{"id": "pc", "item": key, "change": "picked up"}]
        rows.append({"id": "pc", "item": key, "change": change, "to": "ally"})
        seen = state
        deltas, bad = item_deltas({"items": rows}, state, ["pc"], finds=used_up(state, rs))
        state = _apply(state, deltas)
        assert bad == []
        row = {"item": key, "name": "Thorn", "history": "Old."}
        deltas, bad = named_deltas({"named_finds": [row]}, state, ["pc"], rs, seen)
        state = _apply(state, deltas)
        assert bad == [] and "Thorn" in finds(state) and key not in finds(state)
        if change == "given":
            assert state.entities["ally"].attrs[ITEMS] == {"Thorn": 1}


def test_a_find_cannot_be_named_after_a_coin(rs: D20) -> None:
    state = _found(rs, "blade")
    for name in ("Mark", "marks", "mark coins"):
        row = {"item": "unusual sword", "name": name, "history": "Old."}
        deltas, bad = named_deltas({"named_finds": [row]}, state, ["pc"], rs)
        assert deltas == [] and "new name" in bad[0][1]


def test_naming_a_lent_find_renames_the_loan(rs: D20) -> None:
    state = _found(rs, "blade")
    state.add(Entity("ally", "character", {**BASE.new_character({"name": "Bram"})}))
    state.scene.present.append("ally")
    rows = [
        {"id": "pc", "item": "unusual sword", "change": "picked up"},
        {"id": "pc", "item": "unusual sword", "change": "lent", "to": "ally"},
    ]
    deltas, bad = item_deltas({"items": rows}, state, ["pc", "ally"])
    state = _apply(state, deltas)
    assert bad == []
    row = {"item": "unusual sword", "name": "Thorn", "history": "Old."}
    deltas, bad = named_deltas({"named_finds": [row]}, state, ["pc", "ally"], rs)
    state = _apply(state, deltas)
    assert bad == [] and state.entities["ally"].attrs[ITEMS] == {"Thorn": 1}
    back = [{"id": "ally", "item": "Thorn", "change": "returned", "to": "pc"}]
    deltas, bad = item_deltas({"items": back}, state, ["pc", "ally"])
    assert bad == [] and _apply(state, deltas).entities["pc"].attrs[ITEMS] == {"Thorn": 1}


def test_the_extractor_cannot_make_a_place_with_treasure(rs: D20) -> None:
    state = _state(1)
    place = {"kind": "place", "name": "Hoard", "scale": "area", "treasure": 100}
    for delta in (
        StateDelta("create", "hoard", "", place),
        StateDelta("create", "vault", "specials", [{"card": "legend"}]),
        StateDelta("create", "vault", "traps", []),
    ):
        with pytest.raises(DeltaError, match="rejected by ruleset"):
            _apply_checked(rs, state, delta)
    rewrite = StateDelta("set", "vault", "treasure", "a heap of gold")
    assert check_extracted(rewrite, state, ["pc"])


def test_a_setting_place_may_hold_treasure_cards(tmp_path: Path) -> None:
    pack = shutil.copytree(SETTING, tmp_path / "brackenreach")
    manifest = pack / "setting.toml"
    anchor = "x = 30, y = 45 }"
    manifest.write_text(manifest.read_text().replace(anchor, anchor + "\ntreasure = 2", 1))
    places = {p.id: p for p in load_setting_pack(pack).places}
    assert places["alderbank"].attrs["treasure"] == 2
    manifest.write_text(manifest.read_text().replace("treasure = 2", "treasure = 0", 1))
    with pytest.raises(SettingPackError, match="treasure needs"):
        load_setting_pack(pack)


def test_a_row_of_an_asked_table_may_give_treasure_cards(tmp_path: Path) -> None:
    def pack(folder: str, text: str) -> SettingPack:
        return load_setting_pack(_pack(tmp_path / folder, text))

    asked = ASKED.replace('cache" }', 'cache", treasure = 2 }')
    assert pack("a", asked).tables["cache"].rows[0].gives == (("treasure", 2),)
    with pytest.raises(SettingPackError, match="treasure must be 0 to 6"):
        pack("b", asked.replace("treasure = 2", "treasure = 9"))
    nothing = pack("c", asked.replace("treasure = 2", "treasure = 0"))
    assert nothing.tables["cache"].rows[0].gives == ()
    stray = NAMED.replace('{ text = "Eel fishers" }', '{ text = "Eel fishers", treasure = 1 }')
    with pytest.raises(SettingPackError, match="treasure rows may only be"):
        pack("d", stray)


def test_the_deck_module_lists_every_category() -> None:
    assert set(deck.EFFECTS) == {"weapon", "armor", "worn", "carried", "potion", "clue"}


def test_an_asked_table_row_lays_treasure_cards_here(rs: D20) -> None:
    from aigm.pipeline.tables import Asked, Row, Table

    usage = Usage(0, 0, 0.0)
    state = _state(0)
    state.add(Entity("deep", "place", {"name": "Deep", "scale": "region"}))
    state.entities["vault"].attrs["inside"] = "deep"
    providers = Providers(
        FakeProvider([Completion('{"kind": "freeform", "table": "cache"}', usage)]),
        FakeProvider([Completion("You find a cache.", usage)]),
        FakeProvider([Completion('{"deltas": []}', usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rs, providers, memory, TurnPrompts.load(), "pc")
        pipeline.tables = {"cache": Table((Row("A hidden cache", gives=(("treasure", 2),)),))}
        pipeline.asks = {"deep": (Asked("cache", "when the party searches"),)}
        result = pipeline.run("I search the vault.", state, 4)
    assert sum(result.state.entities["vault"].attrs[ITEMS].values()) >= 2

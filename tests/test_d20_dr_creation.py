"""Character creation for the d20_dr ruleset (D-122, issue #482)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.ruleset import CharacterCreation, Coins, CreationError, RulesPackError, StateDelta
from aigm.rulesets.d20_dr import D20DR, with_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _step(rs: D20DR, draft: dict, step: str):
    return next(s for s in rs.creation_steps(draft) if s.id == step)


def test_it_offers_creation_and_coins(rs):
    assert isinstance(rs, CharacterCreation) and isinstance(rs, Coins)
    assert rs.coin_units() == {"silver": 1}
    steps = rs.creation_steps({})
    assert [s.id for s in steps] == [
        "class",
        "abilities",
        "kit",
        "trait:habit",
        "trait:look",
        "name",
    ]
    assert {o.id for o in steps[0].options} == {
        "drifter",
        "brawler",
        "diver",
        "chaplain",
        "hexer",
        "cursed",
        "fable",
        "roll",
    }
    assert all(s.open == 1 for s in steps)


def test_steps_go_in_order(rs):
    with pytest.raises(CreationError):
        rs.apply_creation_choice({}, "abilities", "roll", Dice(1))
    draft = rs.apply_creation_choice({}, "class", "brawler", Dice(1))
    with pytest.raises(CreationError):
        rs.apply_creation_choice(draft, "kit", "roll", Dice(1))
    with pytest.raises(CreationError):
        rs.finish(draft)
    with pytest.raises(CreationError):
        rs.apply_creation_choice({}, "class", "pirate king", Dice(1))


def test_abilities_take_the_class_change_and_stay_in_range(rs):
    low, high = rs.pack.ability_range
    for seed in range(40):
        draft = rs.apply_creation_choice({"class": "brawler"}, "abilities", "roll", Dice(seed))
        scores = draft["abilities"]
        assert all(low <= v <= high for v in scores.values())
    step = _step(rs, draft, "abilities")
    assert step.open == 0 and len(step.facts) == 5
    with pytest.raises(CreationError):
        rs.apply_creation_choice(draft, "abilities", "roll", Dice(1))


def test_a_new_class_clears_the_rolls(rs):
    draft = rs.roll_rest({"class": "brawler"}, Dice(3))
    again = rs.apply_creation_choice(draft, "class", "diver", Dice(3))
    assert "abilities" not in again and "kit" not in again
    same = rs.apply_creation_choice(draft, "class", "brawler", Dice(3))
    assert same["kit"] == draft["kit"]


def test_a_rolled_character_is_a_whole_sheet(rs):
    for seed in range(30):
        sheet = rs.finish(rs.roll_rest({}, Dice(seed)))
        assert sheet["name"] in {"Mara Gull", "Old Tobin", "Ysolde Reef", "Pike"}
        assert sheet["hp"] == sheet["max_hp"] >= 1
        assert 1 <= sheet["luck"] <= sheet["luck_die"]
        assert sheet["class"] in rs.pack.creation.classes
        assert [t["table"] for t in sheet["traits"]] == ["habit", "look"]
        assert set(sheet["coins"]) == {"silver"}
        for path, value in sheet.items():
            if path in ("hp", "max_hp", "luck", "luck_die", "armor", "coins", "class"):
                assert rs.validate_delta(StateDelta("set", "pc", path, value), {"entities": {}})


def test_a_fixed_weapon_features_and_items_come_with_the_class(rs):
    sheet = rs.finish(rs.roll_rest({"class": "diver", "name": "Nell"}, Dice(5)))
    assert sheet["name"] == "Nell"
    assert sheet["weapon"] == "Throwing stars" and "loaded" not in sheet
    assert sheet["items"]["rope"] == 1
    assert sheet["features"][-1] in {"deep breath", "north sense"}


def test_gun_users_start_loaded_with_shot(rs):
    for seed in range(200):
        draft = rs.roll_rest({"class": "drifter", "name": "Gunner"}, Dice(seed))
        sheet = rs.finish(draft)
        if sheet.get("weapon") in ("Hand cannon", "Scattergun"):
            break
    else:
        raise AssertionError("no gun rolled")
    shot = rs.pack.gear.shot
    assert sheet["loaded"] == [sheet["weapon"]]
    assert sheet["items"][shot] == max(0, 3 + sheet["presence"])


def test_armor_and_hats_from_the_tables(rs):
    seen = set()
    for seed in range(200):
        sheet = rs.finish(rs.roll_rest({"class": "drifter", "name": "B"}, Dice(seed)))
        if sheet.get("armor_item"):
            assert sheet["armor"] == rs.pack.gear.armor[sheet["armor_item"]].tier
            seen.add("armor")
        else:
            assert sheet["armor"] == 0
        if sheet.get("hat"):
            seen.add("hat")
    assert seen == {"armor", "hat"}


def test_a_small_class_die_reaches_only_the_first_rows(rs):
    for seed in range(60):
        sheet = rs.finish(rs.roll_rest({"class": "brawler", "name": "B"}, Dice(seed)))
        assert "hat" not in sheet  # a d2 on the hat table rolls only "no hat"


def test_traits_can_be_picked_and_names_typed(rs):
    draft = rs.apply_creation_choice({}, "trait:habit", "3", Dice(1))
    assert _step(rs, draft, "trait:habit").picked == ("3",)
    with pytest.raises(CreationError):
        rs.apply_creation_choice({}, "trait:habit", "9", Dice(1))
    draft = rs.apply_creation_choice(draft, "name", "  Captain   Rook ", Dice(1))
    assert draft["name"] == "Captain Rook"
    sheet = rs.finish(rs.roll_rest(draft, Dice(2)))
    assert sheet["traits"][0]["text"] == "never sits with their back to a door"
    assert sheet["name"] == "Captain Rook"


def test_the_model_cannot_set_coins_it_does_not_know(rs):
    state: dict = {"entities": {}}
    assert not rs.validate_delta(StateDelta("set", "pc", "coins", {"gold": 3}), state)
    assert not rs.validate_delta(StateDelta("create", "pc", "class", "drifter"), state)


def test_rolling_is_replayable(rs):
    assert rs.roll_rest({}, Dice(11)) == rs.roll_rest({}, Dice(11))


def test_join_late_keeps_the_sheet(rs):
    sheet = rs.finish(rs.roll_rest({}, Dice(4)))
    assert rs.join_late(sheet, {"entities": {}}, Dice(1)) == (sheet, [])


def test_a_pack_without_classes_keeps_the_name_only_form(tmp_path):
    folder = tmp_path / "rules"
    shutil.copytree(SAMPLE, folder)
    text = (folder / "rules.toml").read_text()
    (folder / "rules.toml").write_text(text.split("# --- character creation")[0])
    assert with_rules_pack(folder).creation_steps({}) == []


def test_bad_table_names_are_refused(tmp_path):
    folder = tmp_path / "rules"
    shutil.copytree(SAMPLE, folder)
    text = (folder / "rules.toml").read_text()
    (folder / "rules.toml").write_text(text.replace('traits = ["habit", "look"]', 'traits = ["x"]'))
    with pytest.raises(RulesPackError):
        with_rules_pack(folder)


def test_a_pet_row_gives_the_pet_as_an_item(rs):
    found = False
    for seed in range(60):
        draft = rs.roll_rest({"class": "diver", "name": "Nell"}, Dice(seed))
        lines = " ".join(draft["kit"]["lines"])
        sheet = rs.finish(draft)
        for pet in ("grumpy parrot", "three-legged cat"):
            if pet in lines:
                assert sheet["items"][pet] >= 1
                found = True
    assert found


def test_empty_clothing_or_hat_rows_are_not_items(rs):
    for seed in range(30):
        sheet = rs.finish(rs.roll_rest({"class": "brawler", "name": "Bo"}, Dice(seed)))
        assert "no hat" not in sheet["items"]
        assert "nothing but pockets" not in sheet["items"]


def test_the_sheet_keeps_each_feature_s_words(rs):
    sheet = rs.finish(rs.roll_rest({"class": "diver", "name": "Nell"}, Dice(5)))
    for name in sheet["features"]:
        assert sheet["feature_text"][name] == rs.pack.features[name].text
    assert not rs.validate_delta(StateDelta("create", "x", "feature_text", {}), {"entities": {}})


READY = """
[creation.ready."Wren Hollis"]
name = "Wren Hollis"
text = "A diver who came up alone."
class = "diver"
abilities = { strength = 0, agility = 2, presence = 1, toughness = 0, spirit = -1 }
hp = 7
luck = 1
silver = 30
items = { rope = 1, candle = 3 }
traits = { habit = 1, look = 1 }
facts = ["Wren's sister never came up."]
"""


def _with_ready(tmp_path: Path, text: str = READY) -> D20DR:
    shutil.copytree(SAMPLE, tmp_path / "p")
    toml = tmp_path / "p" / "rules.toml"
    toml.write_text(toml.read_text() + text)
    return with_rules_pack(tmp_path / "p")


def test_a_ready_made_hero_is_taken_whole(tmp_path):
    rs = _with_ready(tmp_path)
    step = rs.creation_steps({})[0]
    assert (step.id, step.open, [o.id for o in step.options]) == ("ready", 0, ["Wren Hollis"])
    draft = rs.apply_creation_choice({"party_size": 2}, "ready", "Wren Hollis", Dice(1))
    assert draft["party_size"] == 2 and not any(s.open for s in rs.creation_steps(draft))
    sheet = rs.finish(draft)
    assert (sheet["name"], sheet["class"], sheet["agility"]) == ("Wren Hollis", "diver", 2)
    assert (sheet["hp"], sheet["max_hp"], sheet["coins"]) == (7, 7, {"silver": 30})
    assert sheet["items"] == {"rope": 1, "candle": 3}
    assert sheet["player_facts"] == ["Wren's sister never came up."]
    with pytest.raises(CreationError):
        rs.apply_creation_choice({}, "ready", "Nobody", Dice(1))


def test_a_ready_made_hero_can_leave_name_and_past_to_the_player(tmp_path):
    text = READY.replace('name = "Wren Hollis"\n', "").replace("habit = 1, ", "")
    rs = _with_ready(tmp_path, text)
    draft = rs.apply_creation_choice({}, "ready", "Wren Hollis", Dice(1))
    assert [s.id for s in rs.creation_steps(draft) if s.open] == ["name"]
    draft = rs.apply_creation_choice(draft, "name", "Bo", Dice(1))
    assert [t["table"] for t in rs.finish(draft)["traits"]] == ["look"]
    draft = rs.apply_creation_choice(draft, "trait:habit", "1", Dice(1))
    assert [t["table"] for t in rs.finish(draft)["traits"]] == ["habit", "look"]
    typed = rs.apply_creation_choice({"name": "Bo"}, "ready", "Wren Hollis", Dice(1))
    assert typed["name"] == "Bo"


def test_another_class_leaves_the_ready_made_hero_behind(tmp_path):
    rs = _with_ready(tmp_path)
    draft = rs.apply_creation_choice({}, "ready", "Wren Hollis", Dice(1))
    draft = rs.apply_creation_choice(draft, "class", "brawler", Dice(1))
    assert not {"ready", "facts", "kit", "abilities"} & set(draft)
    assert "player_facts" not in rs.finish(rs.roll_rest(draft, Dice(1)))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('class = "diver"', 'class = "cursed"'),
        ("spirit = -1", "spirits = -1"),
        ("spirit = -1", "spirit = -9"),
        ("silver = 30", 'silver = 30\nprayers = ["Moonbeam"]'),
        ("look = 1", "look = 99"),
        ("luck = 1", "luck = 99"),
        ("hp = 7", "hp = 0"),
        ("candle = 3", "candle = 0"),
        ("silver = 30", 'silver = 30\nweapon = "Moonbeam"'),
    ],
)
def test_a_ready_made_hero_must_be_whole(tmp_path, old, new):
    assert old in READY
    with pytest.raises((RulesPackError, ValueError)):
        _with_ready(tmp_path, READY.replace(old, new))

"""Optional classes: a kind rolled on the class's table, on top of a class (#488)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20_dr import D20DR, with_rules_pack

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.ruleset import CreationError

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "d20_dr-sample"


class Script(Dice):
    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if self.values:
            out = tuple(self.values.pop(0) for _ in range(count))
            assert all(1 <= v <= sides for v in out), (label, out, sides)
            self.log.append(DiceRoll(label, sides, out))
            return out
        return super().roll(count, sides, label)


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _class_step(rs, draft):
    return next(s for s in rs.creation_steps(draft) if s.id == "class")


def test_an_optional_class_rolls_its_kind_and_a_main_class(rs):
    main = rs.pack.creation.main()
    assert "cursed" not in main and "cat" not in main
    # Affliction d2: 1; then a main class: brawler.
    draft = rs.apply_creation_choice({}, "class", "cursed", Script(1, main.index("brawler") + 1))
    assert draft["calling"] == {"rows": [["afflictions", 1]], "base": "brawler"}
    facts = _class_step(rs, draft).facts
    assert facts[:2] == ("Afflictions: a drowned sailor's voice", "Main class: Brawler")
    sheet = rs.finish(rs.roll_rest({**draft, "name": "Wren"}, Dice(4)))
    assert sheet["class"] == "brawler"
    assert sheet["_calling"] == {"class": "cursed", "kinds": ["a drowned sailor's voice"]}
    assert rs.sheet_facts(sheet) == (
        ("Cursed", "a drowned sailor's voice"),
        ("Main class", "Brawler"),
    )
    assert "drowned voice" in sheet["features"]
    assert sheet["luck_die"] == rs.pack.creation.classes["brawler"].luck_die
    assert [t["table"] for t in sheet["traits"]] == ["habit", "look"]
    kit = rs.roll_rest({**draft, "name": "Wren"}, Dice(4))["kit"]
    assert not any("drowned" in line for line in kit["lines"])  # shown once, with the class


def test_a_nested_kind_can_change_abilities_and_name_a_hidden_class(rs):
    main = rs.pack.creation.main()
    eel = rs.apply_creation_choice({}, "class", "fable", Script(2, 1, main.index("diver") + 1))
    assert eel["calling"]["rows"] == [["fables", 2], ["halfkin", 1]]
    # Abilities: 3d6 of 3s each (a -3 modifier at most); the eel adds +1 Agility.
    plain = rs.apply_creation_choice({"class": "diver"}, "abilities", "roll", Script(*[3] * 15))[
        "abilities"
    ]
    rolled = rs.apply_creation_choice(eel, "abilities", "roll", Script(*[3] * 15))["abilities"]
    assert rolled["agility"] == plain["agility"] + 1
    cat = rs.apply_creation_choice({}, "class", "fable", Script(3, 1))
    assert cat["calling"] == {"rows": [["fables", 3], ["beasts", 1]], "base": "cat"}
    sheet = rs.finish(rs.roll_rest({**cat, "name": "Tom"}, Dice(2)))
    assert sheet["class"] == "cat" and sheet["weapon"] == "Claws"
    assert sheet["luck_die"] == 4
    assert ("Main class", "Ship's cat") in rs.sheet_facts(sheet)
    assert ("Fable", "a talking beast, ship's cat") in rs.sheet_facts(sheet)


def test_a_kind_can_give_a_random_ritual(rs):
    main = rs.pack.creation.main()
    deep = rs.apply_creation_choice({}, "class", "fable", Script(2, 2, main.index("diver") + 1))
    sheet = rs.finish(rs.roll_rest({**deep, "name": "Ula"}, Dice(7)))
    assert len(sheet["rituals"]) == 1 and sheet["rituals"][0] in rs.pack.magic.rituals


def test_hidden_classes_are_never_offered(rs):
    offered = {o.id for o in _class_step(rs, {}).options}
    assert "cat" not in offered
    with pytest.raises(CreationError):
        rs.apply_creation_choice({}, "class", "cat", Dice(1))
    for seed in range(40):
        assert rs.apply_creation_choice({}, "class", "roll", Dice(seed))["class"] != "cat"


def test_a_new_class_drops_the_old_calling(rs):
    draft = rs.apply_creation_choice({}, "class", "cursed", Dice(1))
    again = rs.apply_creation_choice(draft, "class", "diver", Dice(1))
    assert "calling" not in again
    assert rs.apply_creation_choice(draft, "class", "cursed", Dice(9)) == draft


def test_a_row_must_name_a_known_class(tmp_path):
    import shutil

    shutil.copytree(SAMPLE, tmp_path / "p")
    toml = tmp_path / "p" / "rules.toml"
    toml.write_text(toml.read_text().replace('class = "cat"', 'class = "dog"'))
    with pytest.raises(Exception, match="unknown class 'dog'"):
        with_rules_pack(tmp_path / "p")


def test_a_kind_with_no_class_keeps_the_optional_class_and_its_kind(rs):
    from dataclasses import replace

    from aigm_d20_dr.creation import Row, Table

    tables = dict(rs.pack.creation.tables)
    tables["afflictions"] = Table("afflictions", 1, (Row(1, 1, "a cold touch"),))
    rs = D20DR(replace(rs.pack, creation=replace(rs.pack.creation, tables=tables)))
    draft = rs.apply_creation_choice({}, "class", "cursed", Script(1))
    assert draft["calling"] == {"rows": [["afflictions", 1]], "base": "cursed"}
    sheet = rs.finish(rs.roll_rest({**draft, "name": "Ash"}, Dice(3)))
    assert sheet["class"] == "cursed"
    assert rs.sheet_facts(sheet) == (("Cursed", "a cold touch"),)

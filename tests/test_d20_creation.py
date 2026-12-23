"""d20 character creation, step by step (D-055, issue #223)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import CharacterCreation, CreationError, StateDelta
from aigm.rulesets.d20 import D20

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


def _open(draft: dict) -> dict[str, int]:
    return {s.id: s.open for s in RS.creation_steps(draft)}


def test_every_step_in_order_and_open_counts() -> None:
    assert isinstance(RS, CharacterCreation)
    steps = [s.id for s in RS.creation_steps({})]
    assert steps == [
        "ready",
        "kin",
        "profession",
        "age",
        "name",
        "gender",
        "nickname",
        "attributes",
        "derived",
        "skills",
        "ability",
        "weakness",
        "gear",
        "memento",
        "look",
    ]  # fmt: skip  (gear choices show only once a kit has some, issue #535)
    assert sum(_open({}).values()) == 11  # every step but the derived ratings
    kitted = [s.id for s in RS.creation_steps({"profession": "ferryhand", "kit": "kit2"})]
    assert "picks" in kitted
    draft = {"profession": "ferryhand", "age": "adult"}
    assert _open(draft)["skills"] == 6  # four from the profession plus two for an adult


def test_choices_by_hand_and_refusals() -> None:
    dice = Dice(3)
    draft: dict = {}
    for step, choice in (
        ("kin", "marsh-folk"), ("profession", "ferryhand"), ("age", "young"),
        ("name", "  Orrin   Reed "), ("attributes", "roll"),
        ("ability", "River-wise"), ("weakness", "none"), ("gear", "kit2"), ("picks", "0:Eel trap"),
        ("memento", "A cracked whistle"), ("look", "Short and sunburnt"),
    ):  # fmt: skip
        draft = RS.apply_creation_choice(draft, step, choice, dice)
    assert draft["name"] == "Orrin Reed"
    with pytest.raises(CreationError, match="tap two scores"):  # D-202
        RS.apply_creation_choice(draft, "attributes", "swap:GRT:WIT", dice)
    with pytest.raises(CreationError, match="already rolled"):
        RS.apply_creation_choice(draft, "attributes", "roll", dice)
    with pytest.raises(CreationError, match="not an option"):
        RS.apply_creation_choice(draft, "kin", "sky-folk", dice)
    draft = RS.apply_creation_choice(draft, "skills", "Sneaking", dice)  # the one extra
    with pytest.raises(CreationError, match="outside the profession"):
        RS.apply_creation_choice(draft, "skills", "Blades", dice)
    for skill in ("Swimming", "Lifting", "Noticing", "Tracking"):
        draft = RS.apply_creation_choice(draft, "skills", skill, dice)
    with pytest.raises(CreationError, match="only 5 skills"):
        RS.apply_creation_choice(draft, "skills", "Mending", dice)
    with pytest.raises(CreationError, match="words at most"):
        RS.apply_creation_choice(draft, "look", "word " * 31, dice)
    sheet = RS.finish(draft)
    assert sheet["weapon"] == "Spear" and "armor" not in sheet and sheet["items"]
    assert sheet["abilities"] == ["Reed-sense", "River-wise"] and "weakness" not in sheet
    rolled = draft["rolled"]
    assert sheet["FIN"] == min(20, rolled["FIN"] + 1) and sheet["WIT"] == max(1, rolled["WIT"] - 1)
    assert sheet["skills"]["Sneaking"] == 2 * RS.pack.base(sheet["FIN"])


def test_a_new_profession_clears_what_depended_on_it() -> None:
    draft = {"profession": "ferryhand", "age": "adult", "skills": ["Swimming"], "ability": "x"}
    new = RS.apply_creation_choice(draft, "profession", "drifter", Dice(1))
    assert "skills" not in new and "ability" not in new


def test_roll_the_rest_is_seeded_logged_and_valid() -> None:
    dice = Dice(7)
    draft = RS.roll_rest({"name": "Hedda", "kin": "hill-folk"}, dice)
    assert draft["name"] == "Hedda" and draft["kin"] == "hill-folk"
    assert not any(_open(draft).values())
    assert RS.roll_rest({"name": "Hedda", "kin": "hill-folk"}, Dice(7)) == draft
    assert sum(r.label.endswith(" roll") for r in dice.log) == len(RS.pack.attributes)
    sheet = RS.finish(draft)
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(sheet, RS.character_schema())
    with pytest.raises(CreationError, match="still open"):
        RS.finish({"name": "Hedda"})


def test_a_kit_gives_items_kept_by_code() -> None:
    draft = RS.roll_rest({"name": "Hedda"}, Dice(2))
    items = RS.finish(draft).get("items")
    assert items is None or all(n == 1 for n in items.values())
    assert RS.validate_delta(StateDelta("set", "pc", "items", {"Rope": 2}), {})
    assert not RS.validate_delta(StateDelta("set", "pc", "items", {"Rope": 0}), {})


def test_rolls_are_weighted_and_names_follow_the_kin() -> None:  # issue #325
    kins = [RS.apply_creation_choice({}, "kin", "roll", Dice(n))["kin"] for n in range(80)]
    assert kins.count("marsh-folk") > kins.count("hill-folk") > 0  # weights 3 and 1
    names = {o.id for o in _step({"kin": "marsh-folk"}, "name").options} - {"roll"}
    assert names == {"Wenna", "Coll"}
    draft = RS.apply_creation_choice({"kin": "marsh-folk"}, "name", "roll", Dice(1))
    assert draft["name"] in names


def _step(draft: dict, step: str):
    return next(s for s in RS.creation_steps(draft) if s.id == step)


def test_a_kit_with_a_pick_one_line_rolled_food_coins_and_movement() -> None:
    dice = Dice(4)
    draft = {"kin": "marsh-folk", "profession": "ferryhand", "age": "old", "name": "Coll"}
    draft = RS.apply_creation_choice(draft, "gear", "kit2", dice)
    assert 1 <= draft["food"] <= 4 and 2 <= draft["coins"] <= 12
    assert _step(draft, "picks").open == 1
    draft = RS.apply_creation_choice(draft, "nickname", "Wet-boots", dice)
    draft = RS.roll_rest(draft, dice)
    sheet = RS.finish(draft)
    assert sheet["weapon"] == "Spear" and sheet["at_hand"] == ["Club"]
    assert sheet["items"]["Trail ration"] == draft["food"]
    assert sum(sheet["items"].get(x, 0) for x in ("Dried fish", "Eel trap")) == 1
    assert sheet["coins"] == {"mark": draft["coins"]} and sheet["nickname"] == "Wet-boots"
    assert sheet["languages"] == ["Reedspeech"]
    fin = sheet["FIN"]
    assert sheet["movement"] == 10 + (-2 if fin <= 6 else 0 if fin <= 12 else 2)
    assert min(sheet[a] for a in RS.pack.attributes) >= 3  # the pack's floor
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(sheet, RS.character_schema())


def test_a_ready_made_character_is_taken_whole() -> None:
    draft = RS.apply_creation_choice({}, "ready", "Pell", Dice(1))
    assert not any(_open(draft).values())
    sheet = RS.finish(draft)
    assert sheet["name"] == "Pell" and sheet["weapon"] == "Sword" and sheet["FIN"] == 15


def test_professions_in_a_group_are_variants_of_one_choice(tmp_path: Path) -> None:
    """D-126: a profession's ``group`` names the one card its variants share."""
    import shutil

    pack = tmp_path / "sample"
    shutil.copytree(SAMPLE, pack)
    rules = pack / "rules.toml"
    text = rules.read_text()
    for job in ("ferryhand", "tide-witch"):
        head = f"[creation.professions.{job}]\n"
        text = text.replace(head, head + 'group = "River"\n')
    rules.write_text(text)
    rs = registry.load("d20", pack)
    step = next(s for s in rs.creation_steps({}) if s.id == "profession")
    variants = {o.id: o.variant_of for o in step.options}
    assert variants["ferryhand"] == variants["tide-witch"] == "River"
    assert variants["drifter"] == ""


def test_a_pack_default_age_needs_no_pick(tmp_path: Path) -> None:  # D-174
    import shutil

    pack = tmp_path / "sample"
    shutil.copytree(SAMPLE, pack)
    rules = pack / "rules.toml"
    text = rules.read_text().replace("[creation]\n", '[creation]\ndefault_age = "adult"\n', 1)
    rules.write_text(text)
    rs = registry.load("d20", pack)
    age = {s.id: s for s in rs.creation_steps({})}["age"]
    assert age.open == 0 and age.picked == ("adult",)
    assert rs.roll_rest({}, Dice(3))["age"] == "adult"
    young = rs.apply_creation_choice({}, "age", "young", Dice(1))
    assert rs.roll_rest(young, Dice(3))["age"] == "young"
    rules.write_text(text.replace('default_age = "adult"', 'default_age = "ancient"'))
    with pytest.raises(ValueError, match="default_age"):
        registry.load("d20", pack)


def test_the_skills_step_counts_profession_and_free_picks() -> None:  # D-174
    draft = {"kin": "marsh-folk", "profession": "ferryhand", "age": "young"}
    step = {s.id: s for s in RS.creation_steps(draft)}["skills"]
    assert step.tallies == (("profession", 0, 4), ("other", 0, 1))
    draft = RS.apply_creation_choice(draft, "skills", "Sneaking", Dice(1))
    step = {s.id: s for s in RS.creation_steps(draft)}["skills"]
    assert step.tallies == (("profession", 0, 4), ("other", 1, 1))
    assert len(step.picked) + step.open == 5


def test_abilities_past_the_professions_are_grouped_and_folded(tmp_path: Path) -> None:
    """D-174: the profession's own come first, the rest by kind, folded; each has its text."""
    import shutil

    pack = tmp_path / "sample"
    shutil.copytree(SAMPLE, pack)
    rules = pack / "rules.toml"
    text = rules.read_text().replace(
        '[abilities."Quick exit"]\n', '[abilities."Quick exit"]\ngroup = "defending"\n'
    )
    rules.write_text(text)
    rs = registry.load("d20", pack)
    draft = {"kin": "marsh-folk", "profession": "ferryhand", "age": "young", "party_size": 2}
    step = {s.id: s for s in rs.creation_steps(draft)}["ability"]
    families = [o.family for o in step.options]
    assert families[:2] == ["profession", "profession"] and families[2] == "defending"
    assert step.folded == ("defending", "other")
    assert all(o.description for o in step.options)
    with pytest.raises(ValueError, match="group must be text"):
        rules.write_text(text.replace('group = "defending"', "group = 3"))
        registry.load("d20", pack)


def test_a_kin_can_give_several_abilities(tmp_path: Path) -> None:  # issue #455
    import shutil

    pack = tmp_path / "sample"
    shutil.copytree(SAMPLE, pack)
    rules = pack / "rules.toml"
    text = rules.read_text().replace(
        'ability = "Sure-footed"\nmovement = 8',
        'abilities = ["Sure-footed", "Reed-sense"]\nmovement = 8',
    )
    rules.write_text(text)
    rs = registry.load("d20", pack)
    kin = next(s for s in rs.creation_steps({}) if s.id == "kin")
    hill = next(o for o in kin.options if o.id == "hill-folk")
    # Each kin ability shows whole on the card: name, WP cost, what it does.
    assert {
        "Sure-footed (1 WP): A boon when climbing.",
        "Reed-sense (1 WP): Ask the marsh where the safe path lies.",
    } <= set(hill.facts)
    draft = rs.roll_rest({"name": "Hedda", "kin": "hill-folk", "ability": "River-wise"}, Dice(5))
    abilities = rs.finish(draft)["abilities"]
    assert abilities[:2] == ["Sure-footed", "Reed-sense"]
    both = 'ability = "Sure-footed"\nabilities = ["Sure-footed", "Reed-sense"]'
    rules.write_text(text.replace('abilities = ["Sure-footed", "Reed-sense"]', both))
    with pytest.raises(ValueError, match="not both"):
        registry.load("d20", pack)


def test_a_kit_can_offer_a_choice_of_weapon(tmp_path: Path) -> None:  # issue #457
    import shutil

    pack = tmp_path / "sample"
    shutil.copytree(SAMPLE, pack)
    rules = pack / "rules.toml"
    rules.write_text(
        rules.read_text().replace(
            '{ weapon = "Club", items = ["Rope", "Lantern"], armor = "Plate" }',
            '{ weapons = [["Club", "Sword", "Greataxe"], "Spear"], items = ["Rope"] }',
        )
    )
    rs = registry.load("d20", pack)
    draft = {"kin": "marsh-folk", "profession": "ferryhand", "age": "old", "name": "Coll"}
    gear = next(s for s in rs.creation_steps(draft) if s.id == "gear")
    assert len(gear.options) == 3  # two kits and the roll: the choice is one kit
    assert "Club / Sword / Greataxe" in gear.options[0].facts
    draft = rs.apply_creation_choice(draft, "gear", "kit1", Dice(1))
    picks = next(s for s in rs.creation_steps(draft) if s.id == "picks")
    assert {o.id for o in picks.options} == {"0:Club", "0:Sword", "0:Greataxe"}
    draft = rs.apply_creation_choice(draft, "picks", "0:Sword", Dice(1))
    sheet = rs.finish(rs.roll_rest(draft, Dice(2)))
    assert sheet["weapon"] == "Sword" and sheet["at_hand"] == ["Spear"]
    assert sheet["items"] == {"Rope": 1}
    held = set()
    for seed in range(40):
        rolled = rs.roll_rest(
            {"name": "Coll", "profession": "ferryhand", "kit": "kit1"}, Dice(seed)
        )
        held.add(rs.finish(rolled)["weapon"])
    assert held == {"Club", "Sword", "Greataxe"}


def test_a_mages_school_is_one_of_the_profession_skills() -> None:  # issue #457, D-101
    def picked(job: str) -> dict:
        return RS.roll_rest({"name": "Ysolde", "profession": job, "age": "adult"}, Dice(3))

    mage, plain = picked("tide-witch"), picked("ferryhand")
    assert len(plain["skills"]) == 6  # four from the profession plus two for an adult
    assert len(mage["skills"]) == 5 and "Tidecraft" not in mage["skills"]
    assert "Tidecraft" in RS.finish(mage)["skills"]  # the school is the sixth


def test_the_creator_is_quicker_on_a_phone() -> None:
    """Issue #535: one panel for age and name, profession skills first, the hero's numbers
    with damage bonuses, no empty gear choices. D-174: each score shows once."""
    draft = RS.roll_rest({"party_size": 1}, Dice(5))
    steps = {s.id: s for s in RS.creation_steps(draft)}
    assert {steps[k].panel for k in ("age", "name", "gender", "nickname")} == {"Age and name"}
    assert steps["derived"].summary and "Derived" not in steps["derived"].title
    assert len(steps["attributes"].options) == 6  # tap two to swap them (D-202)
    assert all(not o.description for o in steps["attributes"].options)
    assert not any(f.startswith("MIG ") for f in steps["derived"].facts)
    families = [o.family for o in steps["skills"].options]
    assert families == sorted(families, key=lambda f: f != "profession")
    bonus = RS.creation_steps({**draft, "rolled": {**draft["rolled"], "MIG": 18}})
    summary = next(s for s in bonus if s.summary)
    assert any(f.startswith("Damage bonus MIG: +D") for f in summary.facts)


def test_an_overloaded_hero_is_warned_on_the_last_step() -> None:
    draft = RS.roll_rest({"party_size": 1}, Dice(5))
    weak = {**draft, "rolled": {**draft["rolled"], "MIG": 3}, "coins": 5000}
    assert any("Too much to carry" in f for f in RS.creation_steps(weak)[-1].facts)
    assert not any("Too much to carry" in f for f in RS.creation_steps(draft)[-1].facts)


def test_gender_is_an_optional_choice_on_the_age_and_name_panel() -> None:
    """The player may pick a listed gender, not type one; it goes on the sheet."""
    draft = RS.roll_rest({"party_size": 1}, Dice(5))
    step = {s.id: s for s in RS.creation_steps(draft)}["gender"]
    assert step.open == 0 and not step.free_text and step.panel == "Age and name"
    assert [o.id for o in step.options] == ["Female", "Male", "Non-binary"]
    assert "gender" not in RS.finish(draft)
    picked = RS.apply_creation_choice(draft, "gender", "Non-binary", Dice(1))
    assert RS.finish(picked)["gender"] == "Non-binary"
    with pytest.raises(CreationError):
        RS.apply_creation_choice(draft, "gender", "something else", Dice(1))


def test_a_kit_lists_repeated_items_once_with_a_count(tmp_path: Path) -> None:  # #565
    import shutil

    pack = tmp_path / "sample"
    shutil.copytree(SAMPLE, pack)
    rules = pack / "rules.toml"
    rules.write_text(
        rules.read_text().replace(
            '{ weapon = "Club", items = ["Rope", "Lantern"], armor = "Plate" }',
            '{ weapon = "Club", items = ["Rope", "Lantern", "Rope", "Rope"], armor = "Plate" }',
        )
    )
    rs = registry.load("d20", pack)
    draft = {"kin": "marsh-folk", "profession": "ferryhand", "age": "old", "name": "Coll"}
    gear = next(s for s in rs.creation_steps(draft) if s.id == "gear")
    facts = [f for o in gear.options for f in o.facts]
    assert "Rope × 3" in facts and "Rope" not in facts and "Lantern" in facts


def test_a_profession_card_shows_its_heroic_abilities_whole() -> None:
    profession = next(s for s in RS.creation_steps({}) if s.id == "profession")
    ferry = next(o for o in profession.options if o.id == "ferryhand")
    assert "Heroic ability (pick one), Steady oar (1 WP): A boon on Swimming." in ferry.facts
    assert any(
        f.startswith("Heroic ability (pick one), River-wise (2 WP): After") for f in ferry.facts
    )


def test_one_swap_of_two_rolled_scores() -> None:
    """D-202 (amends D-174): tap a score, then another, to swap the rolled scores once."""
    dice = Dice(3)
    draft = RS.roll_rest({"party_size": 1}, dice)
    rolled = dict(draft["rolled"])
    first, second = list(rolled)[:2]
    step = next(s for s in RS.creation_steps(draft) if s.id == "attributes")
    assert [o.id for o in step.options][:2] == [f"swap:{first}", f"swap:{second}"]
    marked = RS.apply_creation_choice(draft, "attributes", f"swap:{first}", dice)
    step = next(s for s in RS.creation_steps(marked) if s.id == "attributes")
    assert step.picked == () and step.options[0].tags == ("Swap with…",)
    again = RS.apply_creation_choice(marked, "attributes", f"swap:{first}", dice)
    assert "swap_from" not in again and again["rolled"] == rolled  # a second tap unmarks
    done = RS.apply_creation_choice(marked, "attributes", f"swap:{second}", dice)
    assert done["rolled"][first] == rolled[second] and done["rolled"][second] == rolled[first]
    assert done["swapped"] and "swap_from" not in done
    step = next(s for s in RS.creation_steps(done) if s.id == "attributes")
    assert step.options == () and len(step.facts) == 6
    with pytest.raises(CreationError, match="one swap"):
        RS.apply_creation_choice(done, "attributes", f"swap:{first}", dice)
    RS.finish(done)

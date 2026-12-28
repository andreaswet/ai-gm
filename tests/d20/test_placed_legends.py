"""Legendary items only where a setting places them, by card ID (issue #623)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.ruleset import RulesPackError
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import treasure as deck
from aigm.rulesets.d20.finds import FINDS
from aigm.rulesets.d20.hoard import DRAWN, draw_deltas
from aigm.rulesets.d20.pack import load_rules_pack
from aigm.session.campaign import _check_places
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"
SETTING = Path(__file__).resolve().parents[2] / "playtests" / "settings" / "brackenreach"
LEGEND = """
[[treasures]]
id = "legend"
special = true
deck = false
category = "weapon"
item = "Javelin"
effect = "recall"
wp = 2
name = "Homing spear"
history = "Thrown by a storm-rider, it always came back."
more = [{ effect = "slayer", against = "undead", dice = [1, 6] }]
"""


def _rules(tmp_path: Path, extra: str = LEGEND) -> D20:
    (tmp_path / "rules.toml").write_text((SAMPLE / "rules.toml").read_text() + extra)
    rules = registry.load("d20", tmp_path)
    assert isinstance(rules, D20)
    return rules


def _at(place: Entity, campaign: dict | None = None) -> GameState:
    return GameState(
        scene=Scene(location=place.id, present=()),
        entities={place.id: place},
        campaign=campaign,
    )


def test_a_card_out_of_the_deck_is_never_drawn(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    for seed in range(30):
        drawn = deck.draw(rules.pack.treasures, 20, [], Dice(seed))
        assert all((f.special or {}).get("card") != "legend" for f in drawn)


def test_a_setting_place_lays_the_card_with_every_power_once(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    hall = Entity("hall", "place", {"treasure": 1, "specials": [{"card": "legend"}]})
    deltas = draw_deltas(_at(hall), rules, Dice(3))
    record = next(d.value for d in deltas if d.path == "")
    legend = record[FINDS]["Homing spear"]
    assert legend["history"].startswith("Thrown by a storm-rider") and legend["wp"] == 2
    assert legend["more"][0]["effect"] == "slayer" and "legend" in record[DRAWN]
    items = next(d.value for d in deltas if d.target == "hall" and d.path == "items")
    assert items.get("Homing spear") == 1
    # Already laid this game: another place naming it lays nothing.
    crypt = Entity("crypt", "place", {"specials": [{"card": "legend"}]})
    again = draw_deltas(_at(crypt, record), rules, Dice(3))
    assert not any(d.path == "" for d in again)
    assert next(d.value for d in again if d.path == "items") == {}


@pytest.mark.parametrize(
    "extra",
    [
        LEGEND.replace("deck = false", 'deck = "no"'),
        '\n[[treasures]]\nid = "coins"\nitem = "Stones"\ndeck = false\n',
    ],
)
def test_deck_is_a_yes_or_no_on_a_special_card_only(tmp_path: Path, extra: str) -> None:
    (tmp_path / "rules.toml").write_text((SAMPLE / "rules.toml").read_text() + extra)
    with pytest.raises((RulesPackError, ValueError), match="deck"):
        load_rules_pack(tmp_path)


def _setting(tmp_path: Path, row: str) -> Path:
    pack = shutil.copytree(SETTING, tmp_path / "brackenreach")
    toml = pack / "setting.toml"
    text = toml.read_text()
    at = text.index('id = "alderbank"')
    at = text.index("\n[[", at)
    toml.write_text(text[:at] + f"\nspecials = [{row}]\n" + text[at:])
    return pack


def test_only_a_special_card_with_one_fixed_item_can_be_placed(tmp_path: Path) -> None:
    open_card = '\n[[treasures]]\nid = "open"\nspecial = true\ncategory = "weapon"\n'
    rules = _rules(tmp_path, LEGEND + open_card)
    assert rules.treasure_card("legend") is not None
    assert rules.treasure_card("open") is None  # the item is left to the AI (Codex, PR 635)


def test_a_setting_card_must_be_in_the_rules_pack(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    good = load_setting_pack(_setting(tmp_path / "a", '{ card = "legend" }'))
    _check_places(good, rules)  # no error
    bad = load_setting_pack(_setting(tmp_path / "b", '{ card = "no-such-card" }'))
    with pytest.raises(SettingPackError, match="no-such-card"):
        _check_places(bad, rules)
    with pytest.raises(SettingPackError, match="names only its card"):
        load_setting_pack(_setting(tmp_path / "c", '{ card = "legend", name = "Spear" }'))

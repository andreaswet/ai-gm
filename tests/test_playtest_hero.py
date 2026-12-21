"""A play-test hero made by the creator, with the items and coins its story assumes (#834)."""

from pathlib import Path

import pytest

from aigm.cli.playtest import _equip
from aigm.cli.playtest_scenario import load_scenario
from aigm.session import CampaignSession, fake_providers

ROOT = Path(__file__).parents[1] / "playtests"
HEAD = """name = "Hero"
ruleset = "d20"
rules = "sample"
player = "Mira"
seed = 96
"""
TURN = "\n[[turns]]\nsay = 'Wait.'\nrolled = false\n"


def test_the_d20_evening_hero_is_a_ferryhand_with_a_key_and_coins(tmp_path: Path) -> None:
    scenario = load_scenario(ROOT / "evening-d20.toml")
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        scenario.ruleset,
        scenario.player,
        scenario.seed,
        providers_factory=fake_providers,
        setting_id=scenario.setting,
        rules_pack=scenario.rules,
        data_dir=ROOT,
        build=True,
    )
    _equip(session, scenario)
    assert session.creating() is None
    hero = session._state.entities[session._player_id].attrs
    assert hero["name"] == "Mira" and hero["profession"] == "ferryhand"
    assert hero["items"]["Silver key"] == 1
    assert hero["coins"] == {"mark": 3, "penny": 12}
    # Saved before turn 1, so the campaign opens with them.
    reopened = CampaignSession.open(
        tmp_path / "c.sqlite3", providers_factory=fake_providers, data_dir=ROOT
    )
    assert reopened._state.entities[session._player_id].attrs["coins"] == hero["coins"]


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ("hero = 'ferryhand'\n", "hero must be a table"),
        ("items = { key = 0 }\n", "items counts must be whole numbers"),
        ("coins = {}\n", "coins must be a table"),
    ],
)
def test_bad_hero_items_and_coins_are_refused(tmp_path: Path, extra: str, message: str) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text(HEAD + extra + TURN, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_scenario(bad)

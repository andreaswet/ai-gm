"""The roll a button press makes, shown on the button before the press (issue #583, D-165)."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_d20_magic import _state as mage_state

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import RollPreviews
from aigm.rulesets.d20 import fight as fights
from aigm.session import CampaignSession, fake_providers
from aigm.web import create_app

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
FOES = ("orc", "imp", "gob", "rat")


def _foe(name: str) -> dict:
    return {"kind": "character", "name": name, "hp": 6, "max_hp": 6, "attack": 1, "damage": 2}


def _state() -> dict:
    entities = {
        "player": {"kind": "character", **RS.new_character({"name": "Wren"})},
        **{f: _foe(f.title()) for f in FOES},
    }
    return {
        "scene": {"location": None, "present": list(entities), "summary": ""},
        "fight": fights.join(None, ["player", *FOES], ["player"], Dice(1)),
        "entities": entities,
    }


def _shown(state: dict, button: str, option: str | None) -> tuple[str, int]:
    skill, number = RS.roll_preview("player", button, option, state)[0].split(" ")
    return skill, int(number)


def test_the_d20_ruleset_offers_previews_and_others_need_not() -> None:
    assert isinstance(RS, RollPreviews)
    assert not isinstance(registry.load("simple_d6"), RollPreviews)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_the_shown_skill_and_number_are_the_roll_then_made(seed: int) -> None:
    state = _state()
    skill = RS.pack.weapons[state["entities"]["player"]["weapon"]].skill
    level = state["entities"]["player"]["skills"][skill]
    assert RS.roll_preview("player", "attack", "orc", state) == (f"{skill} {level}",)
    dice = Dice(seed)
    done = RS.resolve(RS.press("player", "attack", "orc", state), state, dice)
    assert (done.details["skill"], done.details["chance"]) == _shown(state, "attack", "orc")
    attack = next(r for r in dice.log if r.label == f"{skill} attack")
    assert attack.sides == 20 and len(attack.results) == 1  # no boon or bane: one die


def test_known_boons_and_banes_are_shown_and_rolled() -> None:
    state = _state()
    me = state["entities"]["player"]
    skill = RS.pack.weapons[me["weapon"]].skill
    attribute = RS.pack.skills[skill]
    condition = next(c for c, a in RS.pack.conditions.items() if a == attribute)
    me["conditions"] = [condition]
    state["fight"] = fights.with_prone(state["fight"], "imp", True)
    level = me["skills"][skill]
    bane = f"bane: {condition} condition"
    assert RS.roll_preview("player", "attack", "orc", state) == (f"{skill} {level}", bane)
    shown = RS.roll_preview("player", "attack", "imp", state)
    assert shown == (f"{skill} {level}", "boon: Imp is prone", bane)
    dice = Dice(9)
    done = RS.resolve(RS.press("player", "attack", "imp", state), state, dice)
    assert done.details["boons"] == ["Imp is prone"]
    assert done.details["banes"] == [f"{condition} condition"]
    attack = next(r for r in dice.log if r.label == f"{skill} attack")
    assert len(attack.results) == 1  # the boon and the bane cancel


def test_buttons_without_a_roll_and_refused_presses_show_none() -> None:
    state = _state()
    for button, option in (("hold", None), ("move_away", None), ("attack", "ghost")):
        assert RS.roll_preview("player", button, option, state) == ()


def _campaign(tmp_path: Path, prone: bool) -> tuple[Path, Path]:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "fight.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 5, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        for f in FOES:
            state["entities"][f] = _foe(f.title())
            state["scene"]["present"].append(f)
        fight = fights.join(None, ["player", *FOES], ["player"], Dice(1))
        state["fight"] = fights.with_prone(fight, "imp", prone)
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return path, data


def test_the_session_puts_the_shared_roll_on_a_button_and_the_rest_on_a_target(
    tmp_path: Path,
) -> None:
    path, data = _campaign(tmp_path, prone=True)
    session = CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)
    buttons = {b.id: b for b in session.panel().buttons}
    attack, grapple, hold = buttons["attack"], buttons["grapple"], buttons["hold"]
    assert re.fullmatch(r"\w+ \d+", attack.roll)
    extra = dict(zip([v for v, _ in attack.options], attack.option_rolls, strict=True))
    assert extra == {"orc": "", "imp": "boon: Imp is prone", "gob": "", "rat": ""}
    assert grapple.roll and grapple.option_rolls == ()  # the same roll at every foe
    assert hold.roll == "" and hold.option_rolls == ()
    assert all(not b.roll and not b.option_rolls for b in buttons.values() if not b.enabled)


def test_the_play_page_shows_the_roll_on_the_buttons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, data = _campaign(tmp_path, prone=True)
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(data))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "aigm.toml"))
    session = CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)
    attack = next(b for b in session.panel().buttons if b.id == "attack")
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as client:
        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text)[1]
        client.post("/login", data={"password": "pw", "csrf": token})
        page = client.get("/campaigns/fight").text
    summary = '<summary class="button secondary"><span>Attack<span class="fight-roll">'
    assert f"{summary}{attack.roll}</span></span></summary>" in page
    assert 'Imp<span class="fight-roll">boon: Imp is prone</span>' in page
    assert 'Orc<span class="fight-roll">' not in page  # nothing more than the shared roll


def test_a_cast_button_shows_the_school_roll_and_a_trick_none() -> None:
    state = mage_state()
    assert RS.roll_preview("pc", "cast:Salt circle", None, state) == ("Tidecraft 12",)
    done = RS.resolve(RS.press("pc", "cast:Salt circle", None, state), state, Dice(3))
    assert (done.details["skill"], done.details["target"]) == ("Tidecraft", 12)
    assert RS.roll_preview("pc", "cast:Drip", None, state) == ()  # a trick needs no roll

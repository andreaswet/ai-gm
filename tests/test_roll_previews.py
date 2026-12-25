"""The roll a button press makes, shown on the button before the press (issue #583, D-165)."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jinja2 import Environment, FileSystemLoader
from test_d20_death import DOWN
from test_d20_death import _state as death_state
from test_d20_magic import _state as mage_state

from aigm import registry, web
from aigm.dice import Dice
from aigm.ruleset import Button, RollPreview, RollPreviews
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
    skill, number = RS.roll_preview("player", button, option, state).parts[0].split(" ")
    return skill, int(number)


def test_the_d20_ruleset_offers_previews_and_others_need_not() -> None:
    assert isinstance(RS, RollPreviews)
    assert not isinstance(registry.load("simple_d6"), RollPreviews)


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_the_shown_skill_and_number_are_the_roll_then_made(seed: int) -> None:
    state = _state()
    skill = RS.pack.weapons[state["entities"]["player"]["weapon"]].skill
    level = state["entities"]["player"]["skills"][skill]
    assert RS.roll_preview("player", "attack", "orc", state) == RollPreview((f"{skill} {level}",))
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
    bane = f"Bane: {condition} condition"
    shown = RS.roll_preview("player", "attack", "orc", state)
    assert shown == RollPreview((f"{skill} {level}", "bane"), (bane,))
    shown = RS.roll_preview("player", "attack", "imp", state)
    assert shown == RollPreview((f"{skill} {level}", "boon", "bane"), ("Boon: prone", bane))
    dice = Dice(9)
    done = RS.resolve(RS.press("player", "attack", "imp", state), state, dice)
    assert done.details["boons"] == ["prone"]
    assert done.details["banes"] == [f"{condition} condition"]
    attack = next(r for r in dice.log if r.label == f"{skill} attack")
    assert len(attack.results) == 1  # the boon and the bane cancel


def test_buttons_without_a_roll_and_refused_presses_show_none() -> None:
    state = _state()
    for button, option in (("hold", None), ("move_away", None), ("attack", "ghost")):
        assert RS.roll_preview("player", button, option, state) is None


def _campaign(tmp_path: Path, prone: bool, worn: bool = False) -> tuple[Path, Path]:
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
        if worn:  # a bane on every roll of the weapon's attribute
            me = state["entities"]["player"]
            attribute = RS.pack.skills[RS.pack.weapons[me["weapon"]].skill]
            me["conditions"] = [c for c, a in RS.pack.conditions.items() if a == attribute][:1]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return path, data


def test_the_session_puts_the_shared_roll_on_a_button_and_the_rest_on_a_target(
    tmp_path: Path,
) -> None:
    path, data = _campaign(tmp_path, prone=True)
    session = CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)
    buttons = {b.id: b for b in session.panel().buttons}
    attack, grapple, hold = buttons["attack"], buttons["grapple"], buttons["hold"]
    extra = dict(zip([v for v, _ in attack.options], attack.option_rolls, strict=True))
    # Each target shows the very chance the press rolls against (D-280).
    state = json.loads(json.dumps(session._state.to_json()))
    chances = {f: RS.hit_chance("player", "attack", f, state).percent for f in FOES}
    assert chances["imp"] > chances["orc"]
    assert extra == {f: f"{c}% to hit" + " · boon" * (f == "imp") for f, c in chances.items()}
    whys = dict(zip([v for v, _ in attack.options], attack.option_whys, strict=True))
    assert whys == {"orc": "", "imp": "Boon: prone", "gob": "", "rat": ""}
    assert re.fullmatch(r"\w+ \d+", attack.why)
    assert grapple.roll and grapple.option_rolls == ()  # the same roll at every foe
    assert hold.roll == "" and hold.option_rolls == ()
    assert all(not b.roll and not b.option_rolls for b in buttons.values() if not b.enabled)


def _page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, data: Path) -> str:
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(data))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "aigm.toml"))
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as client:
        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text)[1]
        client.post("/login", data={"password": "pw", "csrf": token})
        return client.get("/campaigns/fight").text


def test_the_play_page_shows_the_roll_on_the_buttons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, data = _campaign(tmp_path, prone=True)
    session = CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)
    attack = next(b for b in session.panel().buttons if b.id == "attack")
    page = _page(tmp_path, monkeypatch, data)
    page = re.sub(r"\s*(<span)", r"\1", page)
    for (_, label), shown in zip(attack.options, attack.option_rolls, strict=True):
        assert f'<span>{label}</span><span class="fight-roll">{shown}</span>' in page
    # The reason sits in the pick and explains its target's button (D-287).
    line = re.search(
        r'<p class="fight-why" id="(why-attack-\d+)"><strong>Imp</strong> · Boon: prone</p>', page
    )
    assert line and re.search(rf'aria-describedby="[^"]*{line[1]}"><span>Imp', page)


def test_each_button_with_targets_says_its_own_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, data = _campaign(tmp_path, prone=False, worn=True)
    session = CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)
    rolled = [b for b in session.panel().buttons if b.why and b.id != "attack"]
    assert len(rolled) > 1 and len({b.why for b in rolled}) == 1
    assert all(b.roll.endswith(" · bane") and "worn" not in b.roll for b in rolled)
    page = _page(tmp_path, monkeypatch, data)
    # They share a picture, and so one line that says it for all of them.
    names = ", ".join(b.label for b in rolled)
    assert f'<p class="fight-why"><strong>{names}</strong> {rolled[0].why}</p>' in page
    assert f'<span class="fight-roll">{rolled[0].roll}</span>' in page


def test_buttons_pressed_directly_share_one_fold_of_reasons() -> None:
    templates = Path(web.__file__).parent / "templates"
    env = Environment(loader=FileSystemLoader(templates), autoescape=True)
    fold = env.get_template("_fight_reasons.html").module.loose_reasons
    one, two = (Button(i, i.title(), why="Bane: worn condition") for i in ("shove", "trip"))
    aimed = replace(one, id="hit", label="Hit", options=(("a", "Imp"), ("b", "Orc")))
    page = str(fold([one, two, aimed], "fight-locked"))
    assert "Why these rolls (1)" in page and "<strong>Shove, Trip:</strong>" in page
    spaced = str(
        env.get_template("_fight_reasons.html").module.explained_by(replace(aimed, id="a:b c"), 0)
    )
    assert spaced == ' aria-describedby="why-a-b_c"'  # a space would split the reference
    assert "Hit" not in page and "Why" not in str(fold([aimed], "fight-locked"))


def test_a_cast_button_shows_the_school_roll_and_a_trick_none() -> None:
    state = mage_state()
    assert RS.roll_preview("pc", "cast:Salt circle", None, state) == RollPreview(("Tidecraft 12",))
    done = RS.resolve(RS.press("pc", "cast:Salt circle", None, state), state, Dice(3))
    assert (done.details["skill"], done.details["target"]) == ("Tidecraft", 12)
    assert RS.roll_preview("pc", "cast:Drip", None, state) is None  # a trick needs no roll


def test_many_banes_count_on_the_button_and_each_has_a_reason() -> None:
    state = _state()
    me = state["entities"]["player"]
    skill = RS.pack.weapons[me["weapon"]].skill
    attribute = RS.pack.skills[skill]
    condition = next(c for c, a in RS.pack.conditions.items() if a == attribute)
    me["conditions"] = [condition]
    me["injuries"] = [{"text": "a deep cut", "bane": [attribute]}]
    me["injuries"] += [{"text": "a cracked rib", "bane": [attribute]}]
    shown = RS.roll_preview("player", "attack", "orc", state)
    assert shown is not None and shown.parts == (f"{skill} {me['skills'][skill]}", "3 banes")
    assert shown.reasons == (
        f"Bane: {condition} condition",
        "Bane: a deep cut (injury)",  # one colon: no "bane: injury: ..."
        "Bane: a cracked rib (injury)",
    )


def test_rally_and_saving_a_life_show_their_roll() -> None:
    state = death_state(**DOWN)
    save = RS.roll_preview("ash", "save_life", "pc", state)
    assert save == RollPreview((f"{RS.pack.death.heal_skill} 6", "bane"), ("Bane: no bandages",))
    rally = RS.roll_preview("ash", "rally", "pc", state)
    assert rally is not None and rally.parts[0].startswith(RS.pack.death.rally_skill)
    alone = RS.roll_preview("pc", "rally", "pc", state)
    assert alone is not None and alone.reasons == ("Bane: rallying without help",)

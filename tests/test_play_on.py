"""Playing on after every player character died (D-055, issue #406): taking over a companion,
a new character who joins caught up, and companions making death rolls (D-035)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import PARTY_TARGET, DeltaError, Entity, GameState, Scene, apply_delta
from aigm.core.state import WAS_HERO
from aigm.dice import Dice
from aigm.ruleset import CharacterCreation, StateDelta
from aigm.rulesets.d20 import D20, _Changes
from aigm.rulesets.d20 import fight as fights
from aigm.session import CampaignSession, fake_providers

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


def _campaign(tmp_path: Path, **companion: object) -> tuple[Path, Path]:
    """A d20 campaign whose only player character is dead, with a living companion, Mara."""
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "fallen.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 3, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(hp=0, dead=True)
        mara = {"kind": "character", **RS.new_character({"name": "Mara"}), "companion": True}
        mara["companionship"] = {"agreed_by": "player", "approves": "kindness"}
        state["entities"]["mara"] = {**mara, **companion}
        state["scene"]["present"].append("mara")
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return path, data


def _open(path: Path, data: Path) -> CampaignSession:
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def test_the_party_delta_sets_the_player_characters_whole() -> None:
    state = GameState(
        entities={
            "a": Entity("a", "character", {"name": "A"}),
            "inn": Entity("inn", "place", {"name": "Inn"}),
        },
        scene=Scene(),
    )
    assert apply_delta(state, StateDelta("set", PARTY_TARGET, "", ["a"])).party == ["a"]
    for bad in (
        StateDelta("set", PARTY_TARGET, "", []),
        StateDelta("set", PARTY_TARGET, "", ["a", "a"]),
        StateDelta("set", PARTY_TARGET, "", ["ghost"]),
        StateDelta("set", PARTY_TARGET, "", ["inn"]),
        StateDelta("add", PARTY_TARGET, "", ["a"]),
    ):
        with pytest.raises(DeltaError):
            apply_delta(state, bad)


def test_a_living_companion_can_take_up_the_tale(tmp_path: Path) -> None:
    path, data = _campaign(tmp_path)
    session = _open(path, data)
    assert session.ended and session.successors() == (("mara", "Mara"),)
    with pytest.raises(LookupError):
        session.take_over("player")
    session.take_over("mara")
    assert not session.ended and session.successors() == ()
    summary = session.summary()
    assert summary.player_name == "Mara" and summary.player_id == "mara"
    reopened = _open(path, data)  # replayed from the recorded turn
    mara = reopened.scene_snapshot().player
    assert mara.id == "mara" and not reopened.ended
    fallen = {e.id for e in reopened._state.entities.values() if WAS_HERO in e.attrs}
    assert fallen == {"player"}  # so nothing in the story raises them (D-336)
    assert reopened.history()[-1].narration == "Mara takes up the tale."
    reopened.undo_turn()
    assert reopened.ended and reopened.successors() == (("mara", "Mara"),)


def test_a_dead_companion_cannot_take_over(tmp_path: Path) -> None:
    path, data = _campaign(tmp_path, dead=True, hp=0)
    assert _open(path, data).successors() == ()


FOE = {"name": "Grub", "hp": 9, "max_hp": 9, "skills": {"Spears": 11}, "creature": "humanoid"}


def _only(path: Path, record: dict[str, object]) -> None:
    """The companion's whole record is ``record``."""
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["mara"] = {"kind": "character", "companion": True, **record}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))


def test_a_companion_with_a_foes_numbers_gets_a_heros(tmp_path: Path) -> None:
    path, data = _campaign(tmp_path)
    _only(path, FOE)
    session = _open(path, data)
    session.take_over("mara")
    hero = _open(path, data)._state.entities["mara"].attrs
    pack, rules = RS.pack, RS.pack.npc
    assert rules is not None
    assert hero[pack.hp_attribute] == 9  # read from the max HP they had
    assert all(hero[a] >= 1 for a in pack.attributes)
    assert hero["hp"] == hero["max_hp"] == 9 and hero["wp"] == hero["max_wp"]
    assert hero["skills"]["Spears"] == 11  # what they had stays
    assert set(hero["skills"]) >= set(pack.common_skills())
    assert not set(hero["skills"]) & set(pack.schools)
    down = {**hero, "hp": 0, "death": {"ok": 0, "fail": 0}}
    state = {"entities": {"mara": down}, "scene": {"present": ["mara"]}, "party": ["mara"]}
    assert RS.upkeep(state, Dice(1)) is not None  # a death roll no longer fails


def test_a_fallen_companion_with_a_foes_numbers_rolls_for_death() -> None:
    down = {"kind": "character", "companion": True, **FOE, "hp": 0}
    down["death"] = {"ok": 0, "fail": 0, "fresh": False}
    state = {"entities": {"grub": down}, "scene": {"present": ["grub"]}, "party": ["pc"]}
    result = RS.upkeep(state, Dice(1))
    assert result is not None
    assert any(d.target == "grub" and d.path == "death" for d in result.deltas)


def test_no_animal_takes_up_the_tale(tmp_path: Path) -> None:
    path, data = _campaign(tmp_path)
    for creature in ("animal", "monster"):
        _only(path, {**FOE, "creature": creature})
        assert _open(path, data).successors() == ()


def test_a_pirate_companion_who_never_fought_can_be_hurt() -> None:
    rules = registry.load("d20_dr", SAMPLE.parent / "d20_dr-sample")
    assert isinstance(rules, CharacterCreation)
    hero = rules.play_on({"label": "the cook", "companion": True, "agility": 2})
    assert hero is not None and "name" not in hero
    assert hero["hp"] == hero["max_hp"] == 6 and hero["agility"] == 2 and hero["strength"] == 0
    assert rules.play_on({"label": "Ann's dog", "pet_of": "player"}) is None


def test_a_new_character_is_made_and_joins_in_one_turn(tmp_path: Path) -> None:
    path, data = _campaign(tmp_path)
    session = _open(path, data)
    assert session.creating() is None
    pc = session.start_new_character("  Moss  ")
    assert pc == "pc2" and session.creating() == "pc2"
    assert session.creation("pc2").name == "Moss"
    session.create_step("pc2", "roll_rest")
    session.create_step("pc2", "finish")
    assert session.creating() is None and not session.ended
    assert session.summary().player_name == "Moss"
    reopened = _open(path, data)
    assert reopened._state.entities["player"].attrs[WAS_HERO] is True
    assert reopened.scene_snapshot().player.id == "pc2" and "pc2" in [
        e.id for e in reopened.scene_snapshot().present
    ]


def test_a_new_character_needs_the_party_to_have_fallen(tmp_path: Path) -> None:
    path, data = _campaign(tmp_path)
    session = _open(path, data)
    session.take_over("mara")
    with pytest.raises(Exception, match="still alive"):
        session.start_new_character("Moss")


def test_a_late_joiner_catches_up_on_sessions_and_heroic_abilities() -> None:
    sheet = {**RS.new_character({"name": "Moss"}), "profession": next(iter(_professions()))}
    sheet["abilities"] = []
    earlier = {
        "kind": "character",
        **RS.new_character({"name": "Wren"}),
        "session": {"n": 4, "since": 30},
        "abilities": [n for n, a in RS.pack.abilities.items() if not a.kin][:2],
    }
    state = {"turn": 40, "party": ["player"], "entities": {"player": earlier}}
    out, lines = RS.join_late(sheet, state, Dice(5))
    assert out["session"] == {"n": 4, "since": 40}
    assert sum(1 for line in lines if "improves" in line or "stays" in line) == 3
    heroic = [a for a in out["abilities"] if not RS.pack.abilities[a].kin]
    assert len(heroic) == 2
    alone, _ = RS.join_late(sheet, {"turn": 1, "entities": {}}, Dice(5))
    assert alone["session"]["n"] == 1 and alone["abilities"] == []


def _professions() -> dict:
    assert RS.pack.creation is not None
    return RS.pack.creation.professions


def test_a_companion_at_0_hp_makes_death_rolls_like_a_player_character() -> None:
    mara = {"kind": "character", **RS.new_character({"name": "Mara"}), "companion": True}
    mara["hp"] = 2
    wren = {"kind": "character", **RS.new_character({"name": "Wren"})}
    orc = {"kind": "character", "name": "Orc", "hp": 12, "max_hp": 12, "attack": 20}
    state = {
        "scene": {"location": None, "present": ["pc", "mara", "orc"], "summary": ""},
        "entities": {"pc": wren, "mara": mara, "orc": orc},
    }
    state["fight"] = fights.join(None, ["pc", "mara", "orc"], ["pc"], Dice(1))
    harm: list = []
    changes = _Changes(state)
    RS._hurt(changes, "mara", 5, RS._party(state["fight"], "mara", mara), True, harm)
    for d in changes.deltas:
        state["entities"][d.target][d.path] = d.value
    assert state["entities"]["mara"]["death"]["ok"] == 0 and harm[0]["what"] == "falls"
    state["entities"]["mara"]["death"]["fresh"] = False
    result = RS.upkeep(state, Dice(2))
    assert result is not None and result.details["deaths"][0]["name"] == "Mara"

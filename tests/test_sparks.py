"""Made-up people, rumors and quests grow from the live world (D-225)."""

from pathlib import Path

import pytest

from aigm.core import Entity, GameState
from aigm.core.state import Scene
from aigm.dice import Dice
from aigm.llm.prompts import load_fragment
from aigm.pipeline.prepared import Rumor
from aigm.pipeline.sparks import EXAMPLE_ROWS, pack_covers, spark_brief
from aigm.session.settings import SettingPack, SettingPackError, load_setting_pack

SALTREACH = Path(__file__).parent.parent / "playtests" / "settings" / "saltreach"
GUIDE, EXAMPLES = load_fragment("sparks", 1), load_fragment("spark_examples", 1)


@pytest.fixture(scope="module")
def pack() -> SettingPack:
    return load_setting_pack(SALTREACH)


def _state(pack: SettingPack) -> GameState:
    entities = {p.id: Entity(p.id, p.kind, dict(p.attrs)) for p in pack.places}
    state = GameState(entities=entities, scene=Scene("gullhaven", ["pc", "marra"]))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("marra", "character", {"name": "Marra Quill"}))
    state.add(Entity("osk", "character", {"name": "Osk the smuggler", "knows_player": "met"}))
    state.add(Entity("job_1", "job", {"goal": "Find the lost bell", "giver": "marra"}))
    return state


def _brief(pack: SettingPack, state: GameState, seed: int = 1, rumors: tuple = ()) -> str:
    return spark_brief(
        state,
        rumors,
        pack.atlas,
        pack.tables,
        pack.sparks or (),
        ["A storm drove two ships onto the Teeth."],
        ["pc"],
        Dice(seed),
        GUIDE,
        EXAMPLES,
    )


def test_a_seed_ties_new_ideas_to_the_live_world(pack: SettingPack) -> None:
    brief = _brief(pack, _state(pack))
    assert "Sparks (D-225)" in brief and "- Lean towards: " in brief
    assert "- A place on the map: " in brief
    assert "- Someone the party has met: Osk the smuggler." in brief
    assert "- Lately: A storm drove two ships onto the Teeth." in brief
    assert "The last quests were a job: Find the lost bell. Make this one different." in brief
    rows = {r.text for t in pack.tables.values() for r in t.rows}
    shown = [line[2:] for line in brief.split("learn its range")[1].splitlines()[1:]]
    assert shown and len(shown) <= EXAMPLE_ROWS and set(shown) <= rows
    assert brief == _brief(pack, _state(pack))  # the same seed, the same pieces
    assert len({_brief(pack, _state(pack), seed) for seed in range(8)}) > 1


def test_no_seed_without_someone_to_tell_or_in_a_fight(pack: SettingPack) -> None:
    alone = _state(pack)
    alone.scene = Scene("gullhaven", ["pc"])
    assert _brief(pack, alone) == ""
    fighting = _state(pack)
    fighting.fight = {"round": 1}
    assert _brief(pack, fighting) == ""


def test_no_seed_where_the_pack_wrote_rumors(pack: SettingPack) -> None:
    state = _state(pack)
    elsewhere = (Rumor("r1", "Gold on Thornkey.", "thorn_landing"),)
    assert not pack_covers(state, elsewhere) and _brief(pack, state, rumors=elsewhere)
    written = (Rumor("r2", "A wreck off Gull Island.", "gull_island"),)
    assert pack_covers(state, written)
    assert _brief(pack, state, rumors=written) == ""


def test_sparks_examples_must_name_tables(tmp_path: Path) -> None:
    folder = tmp_path / "bad"
    folder.mkdir()
    manifest = (
        (SALTREACH / "setting.toml")
        .read_text()
        .replace('examples = ["sea_rumors", "port_folk"]', 'examples = ["nothing"]')
    )
    (folder / "setting.toml").write_text(manifest)
    (folder / "isles.toml").write_text((SALTREACH / "isles.toml").read_text())
    with pytest.raises(SettingPackError) as error:
        load_setting_pack(folder)
    assert "sparks examples name no table nothing" in str(error.value.problems)

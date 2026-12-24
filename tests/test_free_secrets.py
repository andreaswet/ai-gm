"""Free secrets and pack checks at load (D-195, issue #768)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.free_secrets import (
    Secret,
    found,
    offered_secrets,
    secret_deltas,
    secrets_schema,
)
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
USAGE = Usage(0, 0, 0.0)
PACK = (
    Secret("deed", "The mill deed was forged by the sister of the miller."),
    Secret("gold", "Gold lies under the old ford stones."),
)


def _state() -> GameState:
    state = GameState(scene=Scene("mill", ["pc", "hob"]))
    state.add(Entity("mill", "place", {"name": "Mill", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("hob", "character", {"name": "Hob", "description": "The miller."}))
    state.party = ["pc"]
    state.campaign = {"secrets": [{"id": "s1", "text": "The miller owes the guild."}]}
    return state


def test_only_secrets_that_fit_the_scene_are_offered() -> None:
    state = _state()
    offer = offered_secrets(state, PACK, "I ask Hob about the deed.", stalled=False)
    assert [s.id for s in offer] == ["deed", "s1"]
    assert offered_secrets(state, PACK, "", stalled=False)[0].id == "deed"  # mill, miller
    state.scene = Scene(None, ["pc"])
    assert offered_secrets(state, PACK, "I sing.", stalled=False) == []
    assert [s.id for s in offered_secrets(state, PACK, "I sing.", stalled=True)] == ["deed"]


def test_a_revealed_secret_is_marked_found_once_and_never_offered_again() -> None:
    state = _state()
    offer = offered_secrets(state, PACK, "the deed", stalled=False)
    told, ids = "Hob sighs. The deed is forged.", [s.id for s in offer]
    row = {"id": "deed", "quote": "the deed is forged"}
    for wrong in ("deed", {"id": "deed"}, {**row, "quote": "she did it"}, {**row, "id": "gold"}):
        deltas, bad = secret_deltas({"secrets_found": [wrong]}, state, ids, told)
        assert deltas == [] and len(bad) == 1  # no quote, not told, or not offered
    deltas, bad = secret_deltas({"secrets_found": [row]}, state, ids, told)
    assert bad == []
    state.campaign = deltas[0].value
    assert found(state) == {"deed"}
    assert "deed" not in [s.id for s in offered_secrets(state, PACK, "the deed", stalled=True)]
    assert secret_deltas({"secrets_found": [row]}, state, ["deed"], told) == ([], [])


def test_the_extractor_field_names_each_offered_id_with_its_text() -> None:
    field = secrets_schema(PACK[:1])["secrets_found"]
    assert (
        field["items"]["properties"]["id"]["enum"] == ["deed"] and "forged" in field["description"]
    )
    assert secrets_schema(()) == {}


def test_a_turn_offers_a_fitting_secret_and_keeps_it_found() -> None:
    report = {"deltas": [], "secrets_found": [{"id": "deed", "quote": "his sister"}]}
    narrator = FakeProvider([Completion("Hob mutters about his sister.", USAGE)])
    extractor = FakeProvider([Completion(json.dumps(report), USAGE)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', USAGE)]), narrator, extractor
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.secrets = PACK
        after = pipeline.run("I ask Hob about the deed.", _state(), 1).state
    assert "(deed) The mill deed" in narrator.calls[0].messages[-1]["content"]
    assert "## Secrets" in extractor.calls[0].messages[-1]["content"]
    assert found(after) == {"deed"}


HEAD = (
    'name = "Vale"\n'
    '[[places]]\nid = "mill"\nname = "Mill"\nscale = "location"\ndescription = "A mill."\n'
    '[[places]]\nid = "ford"\nname = "Ford"\nscale = "location"\ndescription = "A ford."\n'
    '[[rumors]]\nid = "r1"\ntext = "Gold at the ford."\nsite = "ford"\n'
    '[[starts]]\nid = "dawn"\ntitle = "Dawn"\nsituation = "You wake at the mill."\n'
    'place = "mill"\npace = "relaxed"\n'
)


def test_the_pack_loader_warns_on_a_site_with_one_way_in(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    folder = tmp_path / "vale"
    folder.mkdir()
    (folder / "setting.toml").write_text(HEAD)
    with caplog.at_level(logging.WARNING):
        pack = load_setting_pack(folder)
    assert "site ford has only 1 way in; give it 3 (rumors, plan moves or path steps)" in (
        pack.warnings
    )
    assert "start dawn has no opening event" in pack.warnings
    assert "site ford has only 1 way in" in caplog.text
    more = "".join(
        f'[[rumors]]\nid = "r{n}"\ntext = "More at the ford."\nsite = "ford"\n' for n in (2, 3)
    )
    opening = HEAD.replace('pace = "relaxed"\n', 'pace = "relaxed"\nopening = "A boy runs in."\n')
    (folder / "setting.toml").write_text(opening + more)
    pack = load_setting_pack(folder)
    assert pack.warnings == ()
    assert "As play begins: A boy runs in." in pack.starts[0].summary


def test_pack_secrets_load_and_bad_ones_are_refused(tmp_path: Path) -> None:
    folder = tmp_path / "vale"
    folder.mkdir()
    (folder / "setting.toml").write_text(HEAD + '[[secrets]]\nid = "deed"\ntext = "Forged."\n')
    assert load_setting_pack(folder).secrets == (Secret("deed", "Forged."),)
    (folder / "setting.toml").write_text(HEAD + '[[secrets]]\nid = "s1"\ntext = "Forged."\n')
    with pytest.raises(SettingPackError):
        load_setting_pack(folder)

"""Setting lore (D-014, D-173): entries in a pack's lore folder, the most relevant few given
to the narrator, and a campaign's own version of an entry winning over the pack's."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.lore import LoreEntry, current, lore_brief, lore_change_deltas, pick_lore
from aigm.session import CampaignSession
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "settings" / "brackenreach"
USAGE = Usage(0, 0, 0.0)


def _entry(eid: str, title: str, tags: tuple[str, ...], summary: str) -> LoreEntry:
    return LoreEntry(eid, title, tags, summary, "More about it.")


ENTRIES = (
    _entry("toll", "The ferry toll", ("ferry", "toll"), "A copper a head to cross."),
    _entry("floods", "The spring floods", ("flood", "river"), "The river covers the low road."),
    _entry("bells", "Temple bells", ("temple",), "Bells ring at dusk in every town."),
)


def _state(summary: str = "A grey morning.") -> GameState:
    state = GameState()
    state.add(Entity("bank", "place", {"name": "Alderbank"}))
    state.add(Entity("osk", "character", {"name": "Osk"}))
    state.scene = Scene("bank", ["osk"], summary)
    return state


def test_the_sample_pack_loads_its_lore() -> None:
    pack = load_setting_pack(SAMPLE)
    assert [e.id for e in pack.lore] == ["ferry-toll", "reed-folk", "spring-floods"]
    toll = pack.lore[0]
    assert toll.title == "The ferry toll" and "alderbank" in toll.tags
    assert toll.summary.startswith("Crossing the river")


def test_a_pack_without_a_lore_folder_has_none(tmp_path: Path) -> None:
    pack = shutil.copytree(SAMPLE, tmp_path / "brackenreach")
    shutil.rmtree(pack / "lore")
    assert load_setting_pack(pack).lore == ()


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ('id = "a"\ntitle = "A"\nsummary = "S"\nbody = "B"\ncolour = "red"', "unknown fields"),
        ('id = "Bad ID"\ntitle = "A"\nsummary = "S"\nbody = "B"', "id must be"),
        ('id = "a"\ntitle = "A"\nsummary = "S"', "body must be text"),
        ('id = "a"\ntitle = "A"\nsummary = "S"\nbody = "' + "word " * 251 + '"', "over 250"),
        ('id = "a"\ntitle = "A"\ntags = "x"\nsummary = "S"\nbody = "B"', "tags must be"),
        ('id = "ferry-toll"\ntitle = "A"\nsummary = "S"\nbody = "B"', "listed twice"),
        ("id = ", "lore/zz.toml"),
    ],
)
def test_bad_lore_entries_are_refused(tmp_path: Path, text: str, problem: str) -> None:
    pack = shutil.copytree(SAMPLE, tmp_path / "brackenreach")
    (pack / "lore" / "zz.toml").write_text(text)
    with pytest.raises(SettingPackError) as caught:
        load_setting_pack(pack)
    assert problem in str(caught.value)


def test_the_most_relevant_entries_are_picked() -> None:
    state = _state()
    picked = pick_lore(ENTRIES, state, ["I pay the ferry toll and cross the river."])
    assert [e.id for e in picked] == ["toll", "floods"]  # title and tag words count most
    assert pick_lore(ENTRIES, state, ["I pay the ferry toll."], limit=1)[0].id == "toll"
    assert pick_lore(ENTRIES, state, ["I sit and wait."]) == []
    # The scene counts too: its summary and the names of the place and the people present.
    assert [e.id for e in pick_lore(ENTRIES, _state("Bells ring in the temple."), [])] == ["bells"]


def test_the_campaign_version_wins_and_the_pack_is_untouched() -> None:
    state = _state()
    toll = ENTRIES[0]
    row = {"entry": "toll", "summary": "The toll is gone.", "body": "The rope  burned."}
    deltas, bad = lore_change_deltas({"lore_changes": [row]}, ENTRIES[:1], state, 4)
    assert bad == []
    changed = apply_delta(state, deltas[0])
    assert current(toll, changed).summary == "The toll is gone."
    assert current(toll, state) is toll and toll.summary == "A copper a head to cross."
    picked = pick_lore(ENTRIES, changed, ["the ferry toll"])
    assert picked[0].body == "The rope burned."
    assert "- The ferry toll (toll): The toll is gone. The rope burned." in lore_brief(
        picked, "Lore:"
    )
    assert changed.campaign == {
        "lore": {"toll": {"summary": "The toll is gone.", "body": "The rope burned.", "turn": 4}}
    }


def test_only_lore_given_this_turn_changes_within_the_limits() -> None:  # #43
    state = _state()
    ok = {"entry": "toll", "summary": "Gone.", "body": "Burned."}
    rows = [
        {"entry": "floods", "summary": "Dry.", "body": "No more."},  # not given this turn
        {"entry": "toll", "summary": "", "body": "Burned."},
        {"entry": "toll", "summary": "Gone.", "body": "word " * 251},
        ok,
        ok,
        "toll",
        {"entry": []},
    ]
    deltas, bad = lore_change_deltas({"lore_changes": rows}, ENTRIES[:1], state, 2)
    assert [why for _, why in bad] == [
        "names no lore entry given this turn",
        "summary must be text",
        "body is over 250 words",
        "changes toll twice",
        "names no lore entry given this turn",
        "names no lore entry given this turn",
    ]
    assert len(deltas) == 1
    assert lore_change_deltas({"lore_changes": []}, ENTRIES, state, 2) == ([], [])


def _digest(folder: Path) -> dict[str, str]:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def test_the_narrator_gets_lore_and_play_never_writes_the_pack(tmp_path: Path) -> None:
    narrators: list[FakeProvider] = []

    def providers(text: str) -> Providers:
        narrator = FakeProvider([Completion("The ferry keeper holds out a hand.", USAGE)])
        narrators.append(narrator)
        extracted = {"deltas": [], "scene": {"came_along": []}}
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
            narrator,
            FakeProvider([Completion(json.dumps(extracted), USAGE)]),
        )

    pack = shutil.copytree(SAMPLE, tmp_path / "data" / "settings" / "brackenreach")
    before = _digest(pack)
    game = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "simple_d6",
        "Ash",
        3,
        providers_factory=providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
    )
    game.play_turn("I ask what the ferry toll is.")
    sent = json.dumps(narrators[-1].calls[0].messages)
    assert "Setting lore" in sent and "The ferry toll (ferry-toll)" in sent
    # The toll matches the words; the reed folk only the region the ferry village is in.
    assert sent.index("(ferry-toll)") < sent.index("(reed-folk)")
    assert _digest(pack) == before


def test_a_lasting_change_reaches_later_turns_and_replay(tmp_path: Path) -> None:  # #43
    narrators: list[FakeProvider] = []
    extractors: list[FakeProvider] = []
    burned = {
        "entry": "ferry-toll",
        "summary": "The ferry burned; nobody collects a toll now.",
        "body": "Travellers wade at the ford or wait for a fisher's boat.",
    }
    reports = [{"lore_changes": [burned, {**burned, "entry": "nowhere"}]}, {}]

    def providers(text: str) -> Providers:
        narrator = FakeProvider([Completion("Flames take the ferry.", USAGE)])
        extractor = FakeProvider(
            [
                Completion(
                    json.dumps({"deltas": [], "scene": {"came_along": []}, **reports.pop(0)}), USAGE
                )
            ]
        )
        narrators.append(narrator)
        extractors.append(extractor)
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', USAGE)]), narrator, extractor
        )

    pack = shutil.copytree(SAMPLE, tmp_path / "data" / "settings" / "brackenreach")
    before = _digest(pack)
    path = tmp_path / "c.sqlite3"
    game = CampaignSession.create(
        path,
        "simple_d6",
        "Ash",
        3,
        providers_factory=providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
    )
    game.play_turn("I set fire to the ferry and its toll box.")
    asked = json.dumps(extractors[0].calls[0].messages)
    assert "lore_changes" in asked and "changed it for good" in asked
    assert "The ferry toll (ferry-toll): Crossing the river" in asked  # ID and current text
    game.play_turn("I ask what crossing the ferry costs now.")
    sent = json.dumps(narrators[-1].calls[0].messages)
    assert "nobody collects a toll now" in sent and "a copper a head" not in sent
    assert _digest(pack) == before
    reopened = CampaignSession.open(path, providers_factory=providers, data_dir=tmp_path / "data")
    lore = (reopened._state.campaign or {})["lore"]
    assert list(lore) == ["ferry-toll"] and lore["ferry-toll"]["turn"] == 1
    assert lore == (game._state.campaign or {})["lore"]

"""The library of ready-made looks for player characters (D-358, #1149)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from aigm.core.state import LOOK_ID
from aigm.memory import RetrievedMemory
from aigm.pipeline.extraction import extractor_entities
from aigm.pipeline.render import _render_intent_entities
from aigm.ruleset import CreationError
from aigm.session import (
    LOOK,
    PAST,
    CampaignSession,
    PortraitError,
    add_look,
    fake_providers,
    list_looks,
    read_look_picture,
    remove_look,
)

RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
PNG = b"\x89PNG\r\n\x1a\n"


def _new(data: Path, name: str = "c", ruleset: str = "d20_dr") -> CampaignSession:
    pack = {"d20_dr": "d20_dr-sample", "d20": "sample"}[ruleset]
    shutil.copytree(RULES / pack, data / "rules" / ruleset, dirs_exist_ok=True)
    return CampaignSession.create(
        data / f"{name}.sqlite3",
        ruleset,
        "Wren",
        3,
        providers_factory=fake_providers,
        rules_pack=ruleset,
        data_dir=data,
        build=True,
    )


def test_the_library_keeps_looks_by_game_and_group(tmp_path: Path) -> None:
    red = add_look(tmp_path, "d20_dr", " Red  coat ", "Women", PNG + b"1")
    grey = add_look(tmp_path, "d20_dr", "Grey beard", "Men", PNG + b"2")
    add_look(tmp_path, "d20", "Green cloak", "", PNG + b"3")
    assert [(x.id, x.words) for x in list_looks(tmp_path, "d20_dr")] == [
        (grey, "Grey beard"),
        (red, "Red coat"),
    ]
    assert len(list_looks(tmp_path)) == 3
    assert read_look_picture(tmp_path, red) == (PNG + b"1", "image/png")
    # The same picture again is the same look, with the newer words.
    assert add_look(tmp_path, "d20_dr", "Long red coat", "Women", PNG + b"1") == red
    assert [x.words for x in list_looks(tmp_path, "d20_dr")] == ["Grey beard", "Long red coat"]
    remove_look(tmp_path, red)
    assert read_look_picture(tmp_path, red) is None and len(list_looks(tmp_path)) == 2


def test_a_look_that_cannot_be_shown_is_not_offered(tmp_path: Path) -> None:
    for words, picture in (("", PNG), ("x" * 161, PNG), ("Red coat", b"GIF89a")):
        with pytest.raises(PortraitError):
            add_look(tmp_path, "d20_dr", words, "", picture)
    look = add_look(tmp_path, "d20_dr", "Red coat", "", PNG)
    (tmp_path / "looks" / look / "portrait.png").unlink()
    (tmp_path / "looks" / "stray").mkdir()
    assert list_looks(tmp_path) == ()
    assert read_look_picture(tmp_path, "../" + look) is None


@pytest.mark.parametrize("ruleset", ["d20_dr", "d20"])
def test_a_hero_only_points_to_a_look(tmp_path: Path, ruleset: str) -> None:
    add_look(tmp_path, ruleset, "Red coat, short grey hair", "", PNG)
    (look,) = list_looks(tmp_path)
    for name in ("one", "two"):  # two heroes may share it
        session = _new(tmp_path, name, ruleset)
        pc = session.creating()
        steps = session.creation(pc, looks=True).steps
        assert [s.id for s in steps[-2:]] == [LOOK, PAST] and not steps[-2].open
        assert LOOK not in [s.id for s in session.creation(pc).steps]
        session.set_look(pc, look)
        session.create_step(pc, "roll_rest")  # leaves it alone
        assert session.creation(pc, looks=True).look == look.id
        session.create_step(pc, "finish")
        assert session.looks() == {pc: look.id}
        attrs = session._state.entities[pc].attrs
        assert attrs["looks"] if ruleset == "d20" else attrs["looks"] == look.words
        told = json.loads(_render_intent_entities(session._state, RetrievedMemory([], [])))
        assert all(LOOK_ID not in row for row in told)
        assert LOOK_ID not in extractor_entities(session._state, found=[pc])[pc]


def test_no_look_and_start_over_clear_the_pick(tmp_path: Path) -> None:
    add_look(tmp_path, "d20_dr", "Red coat", "", PNG)
    (look,) = list_looks(tmp_path)
    session = _new(tmp_path)
    pc = session.creating()
    session.set_look(pc, look)
    session.set_look(pc, None)
    assert session.creation(pc, looks=True).look == ""
    session.set_look(pc, look)
    session.create_step(pc, "start_over")
    session.create_step(pc, "roll_rest")
    session.create_step(pc, "finish")
    assert session.looks() == {} and "looks" not in session._state.entities[pc].attrs
    with pytest.raises((CreationError, KeyError)):
        session.set_look(pc, look)

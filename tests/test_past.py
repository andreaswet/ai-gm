"""People from a hero's past, made at character creation (D-276, #994)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aigm.pipeline.companions import bond
from aigm.pipeline.relations import relationship, step
from aigm.pipeline.returns import candidates
from aigm.ruleset import CreationError
from aigm.session import PAST, CampaignSession, fake_providers
from aigm.session.past import checked

RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
ROWS = [
    ("companion", "Mara Vell", "We grew up on the same boat."),
    ("rival", "Osk", ""),
    ("enemy", "Captain  Rook", "Burned my home."),
]


def _new(tmp_path: Path, ruleset: str = "d20_dr", pack: str = "d20_dr-sample") -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(RULES / pack, data / "rules" / "pack")
    return CampaignSession.create(
        data / "c.sqlite3",
        ruleset,
        "Wren",
        3,
        providers_factory=fake_providers,
        rules_pack="pack",
        data_dir=data,
        build=True,
    )


def _finish(session: CampaignSession) -> None:
    pc = session.creating()
    assert pc is not None
    session.create_step(pc, "roll_rest")
    session.create_step(pc, "finish")


@pytest.mark.parametrize("ruleset, pack", [("d20_dr", "d20_dr-sample"), ("d20", "sample")])
def test_each_kind_starts_in_the_right_place_with_the_right_standing(
    tmp_path: Path, ruleset: str, pack: str
) -> None:
    session = _new(tmp_path, ruleset, pack)
    pc = session.creating()
    session.set_past(pc, ROWS)
    view = session.creation(pc)
    assert view.steps[-1].id == PAST and view.steps[-1].picked == (
        "Mara Vell",
        "Osk",
        "Captain Rook",
    )
    _finish(session)
    state = session._state
    feels = {e: step(relationship(state, e)["score"]) for e in ("mara_vell", "osk", "captain_rook")}
    assert feels == {"mara_vell": "Warm", "osk": "Unfriendly", "captain_rook": "Hostile"}
    assert "mara_vell" in state.scene.present and bond(state, "mara_vell")["agreed_by"] == pc
    assert not {"osk", "captain_rook"} & set(state.scene.present)
    assert state.entities["captain_rook"].attrs["description"] == "Burned my home."
    units = session.ruleset.clock_units()
    state.clock += 8 * units[-1].size
    assert candidates(state, [pc], units) == ["captain_rook", "osk"]  # they can turn up (D-147)


def test_skipping_it_changes_nothing(tmp_path: Path) -> None:
    session = _new(tmp_path)
    pc = session.creating()
    before = set(session._state.entities)
    assert session.creation(pc).open == len([s for s in session.creation(pc).steps[:-1] if s.open])
    _finish(session)
    assert {e for e in session._state.entities if e not in before} == set()


def test_rows_that_cannot_be_used_are_refused_with_a_reason() -> None:
    assert checked([("", "", ""), ("family", " Ada ", "")]) == [
        {"kind": "family", "name": "Ada", "line": ""}
    ]
    for rows in (
        [("rival", "", "")],
        [("", "Ada", "")],
        [("ghost", "Ada", "")],
        [("rival", "A" * 41, "")],
        [("rival", "Ada", "x" * 121)],
        [("companion", "Ada", ""), ("companion", "Bo", "")],
    ):
        with pytest.raises(CreationError):
            checked(rows)


def test_starting_over_clears_them(tmp_path: Path) -> None:
    session = _new(tmp_path)
    pc = session.creating()
    session.set_past(pc, ROWS)
    session.create_step(pc, "start_over")
    assert session.creation(pc).past == ()

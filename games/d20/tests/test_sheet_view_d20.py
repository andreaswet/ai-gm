"""The parts of ``tests/test_sheet_view.py`` that play with the d20 rules."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

from aigm.session import CampaignSession, fake_providers

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"


def _d20(tmp_path: Path, **wren: object) -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = tmp_path / "c.sqlite3"
    CampaignSession.create(
        path,
        "d20",
        "Wren",
        3,
        providers_factory=fake_providers,
        rules_pack="sample",
        data_dir=data,
        more_names=["Brine"],
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(wren)
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def test_d20_sheet_groups_skills_under_their_attribute_and_marks_trained(
    tmp_path: Path,
) -> None:
    session = _d20(
        tmp_path,
        kin="half_folk",
        age="old",
        conditions=["worn", "not a condition"],
        marks=["Sneaking"],
        weapon="Club",
        max_wp=9,
        session=4,
    )
    sheets = session.summary().sheets
    assert [s.id for s in sheets] == ["player", "pc2"]
    card = sheets[0]
    view = card.view
    assert card.name == "Wren" and card.health is not None
    assert view.line == "Half folk · Old"
    assert view.conditions == ("worn: bane on MIG rolls",)
    boxes = {b.short: b for b in view.boxes}
    assert list(boxes) == ["MIG", "GRT", "FIN", "WIT", "RES", "PRE"]
    assert boxes["MIG"].harmed == "worn" and not boxes["GRT"].harmed
    skills = next(s for s in view.sections if s.title == "Skills")
    assert "marked to improve" in skills.legend
    rows = {r.label: (group, r) for group, rs in skills.groups for r in rs}
    pack = session.ruleset.pack
    group, sneaking = rows["Sneaking"]
    assert group == pack.skills["Sneaking"]
    assert sneaking.mark.endswith("✓") and sneaking.note.startswith("Base chance ")
    assert all(r.mark.startswith("◆") == ("training" in r.note) for _, r in rows.values())
    assert [s.title for s in view.sections] == ["Skills"]  # gear is on the Items tab (D-175)
    high = _d20(tmp_path / "high", MIG=99).summary().sheets[0].view  # past the base table
    assert next(b for b in high.boxes if b.short == "MIG").value == "99"
    shown = repr(view)
    assert "max_wp" not in shown and "session" not in shown

"""D-071's play-test checks and the narrator's D-071 rules (issue #253, D-189)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm.cli.playtest import playtest
from aigm.cli.playtest_style import evaluate_style
from aigm.llm import load_prompt
from aigm.session import EntityView, SceneSnapshot

PLAYTESTS = Path(__file__).resolve().parents[1] / "playtests"


def _checks(narration: str, scene: SceneSnapshot | None = None, spent=None) -> dict:
    style = evaluate_style(narration, "Ash", scene or SceneSnapshot(1, None, (), ()), set(), spent)
    return {check.kind: check for check in style.checks}


@pytest.mark.parametrize(
    ("narration", "found"),
    [
        ("The smith wipes his hands and nods.", ""),
        ("The smith nods — then laughs.", "—"),
        ("A vibrant market, a tapestry of noise.", ""),  # the word list is gone (D-189)
    ],
)
def test_dashes(narration: str, found: str) -> None:
    check = _checks(narration)["banned words"]
    assert (check.text, check.passed) == (found, not found)


@pytest.mark.parametrize(
    ("narration", "passed"),
    [
        ("You eat. The stew is good and the fire is warm.", True),
        ("You eat. Somewhere in the dark, something is watching.", False),
        ("The shadows by the door seem to move. You finish your stew.", True),  # not last
        ('The smith: "Something for you?"', True),  # dialogue is not the narration's ending
    ],
)
def test_ominous_last_sentence(narration: str, passed: bool) -> None:
    assert _checks(narration)["ominous ending"].passed is passed


def test_props_are_spent_for_the_scene_but_not_elsewhere() -> None:
    forge = SceneSnapshot(1, EntityView("forge", "The Forge"), (), ())
    mill = SceneSnapshot(2, EntityView("mill", "The Mill"), (), ())
    spent: dict = {}
    assert _checks("Brannoc taps the cracked anvil twice.", forge, spent)["spent in scene"].passed
    again = _checks("Brannoc taps the cracked anvil again.", forge, spent)["spent in scene"]
    assert not again.passed and "brannoc taps the cracked anvil" in again.text
    assert _checks("Tova taps the cracked anvil too.", mill, spent)["spent in scene"].passed


def test_place_words_a_scene_repeats_are_not_spent() -> None:
    dock = SceneSnapshot(1, EntityView("dock", "The Dock"), (), ())
    spent: dict = {}
    _checks("Rain hangs over the far bank, and the lane runs down to the dock.", dock, spent)
    later = "Gulls work the pilings. Beyond them, the far bank, and down the lane, the forge."
    assert _checks(later, dock, spent)["spent in scene"].passed


def test_narrator_v14_has_the_d071_rules_and_a_credit_line() -> None:
    system = " ".join(load_prompt("narrator", 14).system.split())
    for rule in (
        "A quiet turn ends inside the moment.",
        "Never invent danger.",
        "You decide what is in the world, not the player",
        "is used up",
        "No em or en dashes.",
        "adapted from Voyage (used with permission)",
    ):
        assert rule in system
    assert "When the player names a threat" not in system  # D-077: the GM owns the world
    for word in ("d20", "dungeon", "hit points", "armor class", "D&D"):
        assert word.casefold() not in system.casefold()


@pytest.mark.parametrize("version", [14])
def test_the_runner_reports_the_new_checks_per_narrator_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: int
) -> None:
    monkeypatch.delenv("AIGM_DATA_DIR", raising=False)
    config = tmp_path / "fake.toml"
    config.write_text("[playtest]\nfake = true\n", encoding="utf-8")
    out = tmp_path / "report"
    playtest(
        PLAYTESTS / "smoke.toml", runs=1, config=config, out=out, max_turns=10, narrator=version
    )
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["narrator"] == version
    assert {"banned words", "ominous ending", "spent in scene"} <= report["style_totals"][
        "checks_passed"
    ].keys()
    assert f"**Narrator prompt** · v{version}" in (out / "report.md").read_text(encoding="utf-8")

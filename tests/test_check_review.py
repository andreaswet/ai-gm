"""The check that a pull request carries the reviewer's PASS for its latest commit (D-401)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HEAD = "a3b424a0c39de40bf46706ca83720a1bd88e094e"
OLD = "0bff343c39de40bf46706ca83720a1bd88e094e0"


def _check(body: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_review.py")],
        env={**os.environ, "PR_BODY": body, "HEAD_SHA": HEAD},
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "line",
    [
        f"Reviewer: PASS at {HEAD}",
        f"- Reviewer: PASS at {HEAD[:12]}",
        f"**Reviewer:** PASS at `{HEAD}`",
    ],
)
def test_a_pass_for_the_latest_commit_goes_through(line: str) -> None:
    result = _check(f"Closes #1\r\n\r\n{line}\r\n\r\n## Notes")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ("", "has 0"),
        (f"<!-- Reviewer: PASS at {HEAD} -->", "has 0"),
        (f"Reviewer: PASS at {HEAD}\nReviewer: FIX FIRST at {HEAD}", "has 2"),
        ("Reviewer:\n\nPASS", "doesn't say"),
        (f"Reviewer: FIX FIRST at {HEAD}", "doesn't say"),
        (f"Reviewer: PASS at {HEAD} but FIX FIRST", "doesn't say"),
        (f"Reviewer: not yet, will PASS at {HEAD}", "doesn't say"),
        ("Reviewer: PASS", "doesn't say"),
        (f"Reviewer: PASS at {HEAD[:7]}", "doesn't say"),
        (f"Reviewer: PASS at {OLD}", "latest commit is a3b424a0c39d"),
    ],
)
def test_anything_else_is_stopped(body: str, why: str) -> None:
    result = _check(body)
    assert result.returncode != 0
    assert why in result.stderr


def test_the_template_alone_is_stopped() -> None:
    template = (ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    assert "doesn't say" in _check(template).stderr

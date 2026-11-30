import subprocess
import sys
from pathlib import Path

from aigm.memory import MemoryStore


def run_cli(cwd: Path, *args: str, script: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "aigm.cli", *args],
        cwd=cwd,
        input=script,
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_offline_play_resumes_turns_rolls_and_state(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite3"
    created = run_cli(tmp_path, "new", "--ruleset", "simple_d6", "--seed", "2")
    assert created.returncode == 0, created.stderr
    overwrite = run_cli(tmp_path, "new", "--ruleset", "simple_d6")
    assert overwrite.returncode == 1

    action = '{"kind":"attack","params":{"target":"player"}}'
    first = run_cli(
        tmp_path,
        "play",
        path.name,
        "--fake",
        script=f"/rolls\n{action}\n/rolls\n/save\n/quit\n",
    )
    assert first.returncode == 0, first.stderr
    assert "No turns played yet." in first.stdout
    assert "Turn 1 cost: $0.000000 USD" in first.stdout
    assert "reflex test (2d6): 2, 5" in first.stdout
    assert first.stdout.count(f"Saved {path.name}.") == 2

    resumed = run_cli(tmp_path, "play", "--fake", path.name, script=f"/rolls\n{action}\n")
    assert resumed.returncode == 0, resumed.stderr
    assert "Rolls for turn 1:" in resumed.stdout
    assert "reflex test (2d6): 2, 5" in resumed.stdout
    assert "Turn 2 cost: $0.000000 USD" in resumed.stdout
    assert list(tmp_path.iterdir()) == [path]

    with MemoryStore(path) as store:
        first_event, second_event = store.iter_events()
    assert first_event.resolution is not None and second_event.resolution is not None
    assert first_event.resolution.deltas[0].value == 9
    assert second_event.resolution.deltas[0].value == 8


def test_play_missing_campaign_does_not_create_a_file(tmp_path: Path) -> None:
    result = run_cli(tmp_path, "play", "missing.sqlite3", "--fake")
    assert result.returncode == 1
    assert "Campaign not found" in result.stderr
    assert list(tmp_path.iterdir()) == []

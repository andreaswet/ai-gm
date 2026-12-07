import sqlite3
import subprocess
import sys
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path

import pytest

from aigm.cli import create_campaign
from aigm.cli.play import play
from aigm.llm import Completion, CompletionError, FakeProvider, Message, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, turn_seed
from aigm.ruleset import JSON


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


def test_new_with_setting_and_offline_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AIGM_DATA_DIR", str(Path(__file__).parents[1] / "playtests"))
    created = run_cli(tmp_path, "new", "--ruleset", "simple_d6", "--setting", "brackenreach")
    assert created.returncode == 0, created.stderr
    campaign = tmp_path / "campaign.sqlite3"
    with MemoryStore(campaign) as store:
        assert store.campaign_setting_id() == "brackenreach"
        _, _, _, state = store.load_campaign()
        assert state.scene.location == "alderbank"
    resumed = run_cli(tmp_path, "play", campaign.name, "--fake", script="/quit\n")
    assert resumed.returncode == 0, resumed.stderr


def test_play_missing_campaign_does_not_create_a_file(tmp_path: Path) -> None:
    result = run_cli(tmp_path, "play", "missing.sqlite3", "--fake")
    assert result.returncode == 1
    assert "Campaign not found" in result.stderr
    assert list(tmp_path.iterdir()) == []


def test_play_does_not_modify_an_unrelated_database(tmp_path: Path) -> None:
    path = tmp_path / "other.sqlite3"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE notes (text TEXT)")
        connection.execute("INSERT INTO notes VALUES ('keep me')")
    original = path.read_bytes()

    result = run_cli(tmp_path, "play", path.name, "--fake")

    assert result.returncode == 1
    assert "File does not contain an initialized aigm campaign" in result.stderr
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


def test_play_explains_intent_error_without_raw_log(tmp_path: Path) -> None:
    path = tmp_path / "quiet.sqlite3"
    create_campaign(path, "simple_d6", "Adventurer", 2)

    result = run_cli(
        tmp_path,
        "play",
        path.name,
        "--fake",
        script='{"kind":"attack","params":{"target":"missing"}}\n/rolls\n/quit\n',
    )

    assert result.returncode == 0
    assert "I couldn't resolve that action. Try rephrasing or naming your target." in result.stdout
    assert "No rolls on turn 1." in result.stdout
    assert result.stderr == ""


def test_play_recovers_from_a_failed_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class ScriptedNarrator(FakeProvider):
        def complete(
            self, messages: Sequence[Message], *, json_schema: JSON | None = None
        ) -> Completion:
            completion = super().complete(messages, json_schema=json_schema)
            if completion.text == "truncated":
                raise CompletionError("Narrator response was truncated", completion.usage)
            return completion

    path = tmp_path / "campaign.sqlite3"
    create_campaign(path, "simple_d6", "Adventurer", 2)
    usage = Usage(0, 0, 0.0)
    action = Completion('{"kind":"attack","params":{"target":"player"}}', usage)
    providers = Providers(
        FakeProvider([action] * 3),
        ScriptedNarrator([Completion(text, usage) for text in ("First", "truncated", "Retried")]),
        FakeProvider([Completion('{"deltas":[]}', usage)] * 2),
    )
    monkeypatch.setattr("aigm.cli.play.live_providers", lambda _: providers)
    inputs = iter(("attack", "attack again", "/rolls", "retry attack", "/quit"))
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    play(path, fake=False, config=tmp_path / "unused.toml")

    output = capsys.readouterr()
    assert "Narrator response was truncated" in output.err
    assert "Rolls for turn 1:" in output.out
    assert "Turn 2 cost:" in output.out
    assert "Saved" in output.out
    with MemoryStore(path) as store:
        first, retried = store.iter_events()
    assert first.turn == 1
    assert retried.turn == 2
    assert retried.player_input == "retry attack"
    assert retried.seed == turn_seed(2, 2)
    assert retried.resolution is not None
    assert retried.resolution.deltas[0].value == 8


def test_play_on_an_ended_campaign_says_so_and_keeps_the_story_readable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import json
    import shutil

    sample = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
    data = tmp_path / "data"
    shutil.copytree(sample, data / "rules" / "sample")
    path = tmp_path / "over.sqlite3"
    monkeypatch.setenv("AIGM_DATA_DIR", str(data))
    create_campaign(path, "d20", "Wren", 2, rules_pack="sample")
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(hp=0, dead=True)
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    inputs = iter(("I wake", "/rolls", "/quit"))
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    play(path, fake=True, config=None)

    output = capsys.readouterr().out
    assert "The campaign has ended" in output and "No turns played yet." in output

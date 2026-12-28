"""Copies of the campaigns and restoring one (D-406)."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient
from test_web import create_campaign, login

from aigm.memory import MemoryStore
from aigm.session import fake_providers, save_portrait
from aigm.web import backups, create_app
from aigm.web import storage as web_storage
from conftest import MB

NOW = datetime(2026, 12, 28, 6, 40, 5, tzinfo=UTC)
PNG = b"\x89PNG\r\n\x1a\n"


def roomy() -> int:
    return 10**9


def play(client: TestClient, token: str, name: str) -> None:
    page = client.post(f"/campaigns/{name}/turn", data={"action": "Look around", "csrf": token})
    assert page.status_code == 200


def turns(path: Path) -> int:
    with MemoryStore(path, read_only=True) as store:
        return store.usage_totals().turns


def restore(client: TestClient, token: str, name: str, copy: str, **kwargs: bool):
    data = {"csrf": token, "name": name, "copy_id": copy}
    return client.post("/backups/restore", data=data, **kwargs)


def save(data_dir: Path, value: int, name: str = "first") -> None:
    data_dir.mkdir(exist_ok=True)
    with closing(sqlite3.connect(data_dir / f"{name}.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS campaign (v)")
        db.execute("INSERT INTO campaign VALUES (?)", ("x" * 9000 + str(value),))


def test_a_restored_campaign_plays_on_and_the_old_one_is_unchanged(
    client: TestClient, tmp_path: Path
) -> None:
    data_dir = tmp_path / "campaigns"
    token = login(client)
    create_campaign(client, token)
    play(client, token, "first")
    save_portrait(data_dir, "first", "player", PNG)
    assert backups.back_up(data_dir, "first", roomy, NOW)
    play(client, token, "first")
    played = (data_dir / "first.sqlite3").read_bytes()

    page = client.get("/admin").text
    assert "first (1 copy)" in page and "28 Dec 2026, 06:40:05 UTC" in page
    response = restore(client, token, "first", "2026-12-28-064005", follow_redirects=False)
    assert response.status_code == 303
    assert (
        "as a new campaign, “first 2026 12 28 064005”"
        in client.get(response.headers["location"]).text
    )

    new = data_dir / "first-2026-12-28-064005.sqlite3"
    assert (turns(data_dir / "first.sqlite3"), turns(new)) == (2, 1)
    play(client, token, "first-2026-12-28-064005")
    assert turns(new) == 2
    assert (data_dir / "first.sqlite3").read_bytes() == played
    assert (data_dir / "portraits" / "first-2026-12-28-064005" / "player.png").is_file()

    again = restore(client, token, "first", "2026-12-28-064005")
    assert again.status_code == 409 and "already in your campaign list" in again.text
    assert turns(new) == 2


def test_a_lost_campaign_comes_back(client: TestClient, tmp_path: Path) -> None:
    data_dir = tmp_path / "campaigns"
    token = login(client)
    create_campaign(client, token)
    backups.back_up(data_dir, "first", roomy, NOW)
    (data_dir / "first.sqlite3").unlink()
    restore(client, token, "first", "2026-12-28-064005")
    assert client.get("/campaigns/first-2026-12-28-064005").status_code == 200


def test_starting_the_server_copies_what_changed(web_config: Path) -> None:
    data_dir = web_config.parent / "campaigns"
    save(data_dir, 1)
    save(data_dir, 1, "second")
    for _ in range(2):  # the second start finds nothing new
        with TestClient(create_app(providers_factory=fake_providers)):
            pass
    assert {k: len(v) for k, v in backups.list_copies(data_dir).items()} == {
        "first": 1,
        "second": 1,
    }


def test_a_copy_is_made_every_day(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(backups, "SECONDS_BETWEEN", 0.01)
    save(tmp_path, 1)
    rounds, stop, failed = [], Event(), set()

    def round_(*_: object) -> set[str]:
        rounds.append(1)
        if len(rounds) == 4:
            stop.set()
        return {"first"} if len(rounds) == 1 else set()

    monkeypatch.setattr(backups, "back_up_all", round_)
    backups.start_backups(tmp_path, roomy, stop, failed)
    assert stop.wait(10)
    assert failed == set()


def test_old_copies_are_thinned(tmp_path: Path) -> None:
    for hour in range(0, 24 * 20, 6):  # four copies a day for 20 days
        save(tmp_path, hour)
        assert backups.back_up(tmp_path, "first", roomy, NOW + timedelta(hours=hour))
    copies = backups.list_copies(tmp_path)["first"]
    last = NOW + timedelta(hours=24 * 20 - 6)
    assert copies[:5] == [(last - timedelta(hours=6 * n)).strftime(backups.STAMP) for n in range(5)]
    assert len({copy[:10] for copy in copies}) == 14
    assert len(copies) <= 19


def _bad_page(path: Path) -> None:
    data = bytearray(path.read_bytes())
    data[4096:8192] = b"\xff" * 4096
    path.write_bytes(data)


@pytest.mark.parametrize(
    "damage",
    [lambda p: p.write_bytes(b"not a database" * 100), lambda p: p.write_bytes(b""), _bad_page],
    ids=["garbage", "empty", "bad page"],
)
def test_a_damaged_campaign_never_replaces_a_good_copy(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, damage: Callable[[Path], object]
) -> None:
    save(tmp_path, 1)
    save(tmp_path, 1, "second")
    backups.back_up(tmp_path, "first", roomy, NOW)
    damage(tmp_path / "first.sqlite3")
    assert backups.back_up_all(tmp_path, lambda: 10_000_000) == {"first"}
    assert backups.list_copies(tmp_path)["first"] == ["2026-12-28-064005"]
    assert "second" in backups.list_copies(tmp_path)
    assert "Could not back up campaign first" in caplog.text


def test_old_copies_make_way_when_storage_runs_short(tmp_path: Path) -> None:
    room = 400_000

    def free() -> int:
        return room - sum(p.stat().st_size for p in tmp_path.rglob("*.sqlite3"))

    save(tmp_path, 0, "resting")
    backups.back_up(tmp_path, "resting", free, NOW - timedelta(days=99))
    for day in range(12):  # far more than fits
        save(tmp_path, day)
        assert backups.back_up(tmp_path, "first", free, NOW + timedelta(days=day))
        assert free() >= 0
    copies = backups.list_copies(tmp_path)
    assert copies["first"][0] == (NOW + timedelta(days=11)).strftime(backups.STAMP)
    assert 1 < len(copies["first"]) < 12
    assert len(copies["resting"]) == 1  # the oldest of all, but its campaign's only one


@pytest.mark.parametrize("damaged", [False, True])
def test_a_copy_that_fails_drops_no_old_ones(tmp_path: Path, damaged: bool) -> None:
    for day in range(6):
        for name in ("first", "second"):
            save(tmp_path, day, name)
            backups.back_up(tmp_path, name, roomy, NOW + timedelta(days=day))
    kept = backups.list_copies(tmp_path)
    save(tmp_path, 7)
    if damaged:
        _bad_page(tmp_path / "first.sqlite3")
    free = 0 if damaged else -(10**7)  # old copies could make room, or not nearly enough
    assert backups.back_up_all(tmp_path, lambda: free) == {"first"}
    assert backups.list_copies(tmp_path) == kept


def test_copies_stop_before_they_can_pause_play(
    web_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web_storage, "disk_usage", lambda _: (100 * MB, 81 * MB, 19 * MB))
    save(web_config.parent / "campaigns", 1)
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as client:
        login(client)
        assert "The latest copy failed for: first." in client.get("/admin").text
    assert backups.list_copies(web_config.parent / "campaigns") == {}


@pytest.mark.parametrize("free", [None, 10])
def test_no_copy_uses_the_storage_kept_for_play(tmp_path: Path, free: int | None) -> None:
    save(tmp_path, 1)
    with pytest.raises(backups.NoRoomError):
        backups.back_up(tmp_path, "first", lambda: free, NOW)
    backups.back_up(tmp_path, "first", roomy, NOW)
    with pytest.raises(backups.NoRoomError):
        backups.restore(tmp_path, "first", "2026-12-28-064005", lambda: free)
    assert [p.name for p in tmp_path.glob("*.sqlite3")] == ["first.sqlite3"]


def test_a_restore_leaves_room_for_the_portraits_too(tmp_path: Path) -> None:
    save(tmp_path, 1)
    backups.back_up(tmp_path, "first", roomy, NOW)
    save_portrait(tmp_path, "first", "player", PNG + b"x" * 50_000)
    with pytest.raises(backups.NoRoomError):
        backups.restore(tmp_path, "first", "2026-12-28-064005", lambda: 40_000)


def test_two_copies_from_one_minute_can_both_be_restored(tmp_path: Path) -> None:
    for second in range(2):
        save(tmp_path, second)
        backups.back_up(tmp_path, "first", roomy, NOW + timedelta(seconds=second))
    copies = backups.list_copies(tmp_path)["first"]
    assert len({backups.restore(tmp_path, "first", copy, roomy) for copy in copies}) == 2


def test_restore_refuses_bad_requests(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    create_campaign(client, token)
    assert restore(client, "wrong", "first", "x").status_code == 403
    assert restore(client, token, "../first", "x").status_code == 400
    missing = restore(client, token, "first", "../../first")
    assert missing.status_code == 409 and "Nothing was changed" in missing.text


def test_a_long_name_still_fits(tmp_path: Path) -> None:
    assert len(backups.restored_name("a" * 64, "2026-12-28-064005")) == 64


def test_deleting_a_campaign_deletes_its_copies(client: TestClient, tmp_path: Path) -> None:
    data_dir = tmp_path / "campaigns"
    token = login(client)
    create_campaign(client, token)
    backups.back_up(data_dir, "first", roomy, NOW)
    client.post("/campaigns/delete", data={"csrf": token, "name": "first", "confirmation": "first"})
    assert backups.list_copies(data_dir) == {}

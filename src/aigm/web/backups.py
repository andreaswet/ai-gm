"""Copies of the campaign files, and bringing a campaign back from one (D-406).

Each campaign's copies are in ``<data dir>/backups/<campaign>/``, named by the UTC time they
were made. A restore adds a new campaign; it never writes to an existing one.
"""

import logging
import os
import re
import shutil
import sqlite3
import tempfile
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Lock, Thread

from aigm.web.storage import folder_size, storage_entries

LOG = logging.getLogger(__name__)
NEWEST = 5
DAYS = 14
SECONDS_BETWEEN = 24 * 60 * 60
STAMP = "%Y-%m-%d-%H%M%S"
COPY_ID = re.compile(r"\d{4}-\d{2}-\d{2}-\d{6}")
NAME_ROOM = 46
"""Characters of the old name a restored campaign keeps, so the time still fits."""
_LOCK = Lock()  # One copy, restore or removal at a time.

FreeBytes = Callable[[], int | None]
"""Bytes that may be used without taking the space kept for play, or ``None`` if unknown."""


class NoRoomError(OSError):
    """Copying would use the storage kept free for play."""


def _folder(data_dir: Path, campaign: str) -> Path:
    folder = data_dir / "backups" / campaign
    if folder.parent.is_symlink() or folder.is_symlink():
        raise OSError("The backups folder must not be a symbolic link.")
    return folder


def _copies(folder: Path) -> list[Path]:
    """A campaign's copies, newest first."""
    return sorted(
        (p for p in folder.glob("*.sqlite3") if COPY_ID.fullmatch(p.stem) and p.is_file()),
        reverse=True,
    )


def copy_time(copy_id: str) -> datetime:
    return datetime.strptime(copy_id, STAMP).replace(tzinfo=UTC)


def list_copies(data_dir: Path) -> dict[str, list[str]]:
    """The ids of every campaign's copies, newest first. A lost campaign's are there too."""
    root = data_dir / "backups"
    if root.is_symlink() or not root.is_dir():
        return {}
    found = {
        folder.name: [copy.stem for copy in _copies(folder)]
        for folder in sorted(root.iterdir())
        if folder.is_dir() and not folder.is_symlink()
    }
    return {name: copies for name, copies in found.items() if copies}


def _check_room(size: int, free_bytes: FreeBytes) -> None:
    free = free_bytes()
    if free is None or free < size:
        raise NoRoomError("Not enough free storage for a copy.")


def _make_room(data_dir: Path, size: int, free_bytes: FreeBytes) -> None:
    """Drop the oldest copies of all campaigns until ``size`` fits, but never a campaign's
    only copy. Raises ``NoRoomError`` if that isn't enough."""
    folders = [(_folder(data_dir, name), ids) for name, ids in list_copies(data_dir).items()]
    spare = [folder / f"{copy}.sqlite3" for folder, ids in folders for copy in ids[1:]]
    free = free_bytes()
    # Nothing is dropped unless it helps: old copies are what a mistake is undone with.
    if free is None or free + sum(copy.stat().st_size for copy in spare) < size:
        raise NoRoomError("Not enough free storage for a copy.")
    for copy in sorted(spare, key=lambda copy: copy.stem):
        if free >= size:
            break
        free += copy.stat().st_size
        copy.unlink()


def _check_whole(campaign: sqlite3.Connection) -> None:
    if (problem := campaign.execute("PRAGMA quick_check(1)").fetchone()[0]) != "ok":
        raise sqlite3.DatabaseError(problem)
    if campaign.execute("SELECT 1 FROM campaign").fetchone() is None:
        raise sqlite3.DatabaseError("The file has no campaign in it.")


def back_up(data_dir: Path, campaign: str, free_bytes: FreeBytes, now: datetime) -> bool:
    """Copy the campaign unless its newest copy is up to date, then drop copies too old to
    keep. A damaged or empty file is refused, so it can't push out the good copies."""
    with _LOCK:
        source = data_dir / f"{campaign}.sqlite3"
        folder = _folder(data_dir, campaign)
        before = source.stat()
        copies = _copies(folder)
        if copies and copies[0].stat().st_mtime_ns == before.st_mtime_ns:
            return False
        partial = folder / ".partial"
        try:
            with closing(sqlite3.connect(source.absolute().as_uri() + "?mode=rw", uri=True)) as old:
                _check_whole(old)
                partial.unlink(missing_ok=True)  # Left if the server stopped during a copy.
                _make_room(data_dir, before.st_size, free_bytes)
                folder.mkdir(parents=True, exist_ok=True)
                with closing(sqlite3.connect(partial)) as new:
                    old.backup(new)  # Whole even if a turn is being saved at the moment.
            # The same time as the campaign: shows it is up to date, and when it was played.
            os.utime(partial, ns=(before.st_atime_ns, before.st_mtime_ns))
            os.replace(partial, folder / f"{now.strftime(STAMP)}.sqlite3")
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        copies = _copies(folder)
        newest_of_day: dict[str, Path] = {}
        for copy in copies:
            newest_of_day.setdefault(copy.stem[:10], copy)
        for copy in set(copies[NEWEST:]) - set(list(newest_of_day.values())[:DAYS]):
            copy.unlink()
        return True


def back_up_all(data_dir: Path, free_bytes: FreeBytes) -> set[str]:
    """Copy every changed campaign and return those that failed. A failure is logged and
    stops neither the other copies nor the server."""
    failed = set()
    files, _ = storage_entries(data_dir)
    for path in files:
        if path.suffix == ".sqlite3":
            try:
                back_up(data_dir, path.stem, free_bytes, datetime.now(UTC))
            except Exception:
                LOG.exception("Could not back up campaign %s", path.stem)
                failed.add(path.stem)
    return failed


def start_backups(data_dir: Path, free_bytes: FreeBytes, stop: Event, failed: set[str]) -> None:
    """Back up now, before a new version of the game touches a save, and then once a day
    until ``stop`` is set. ``failed`` holds the campaigns the latest round could not copy."""
    failed |= back_up_all(data_dir, free_bytes)

    def daily() -> None:
        while not stop.wait(SECONDS_BETWEEN):
            latest = back_up_all(data_dir, free_bytes)
            failed.clear()
            failed.update(latest)

    Thread(target=daily, name="backups", daemon=True).start()


def restored_name(campaign: str, copy_id: str) -> str:
    return f"{campaign[:NAME_ROOM]}-{copy_id}"


def restore(data_dir: Path, campaign: str, copy_id: str, free_bytes: FreeBytes) -> str:
    """Add a copy as a new campaign and return its name. Raises ``FileNotFoundError`` for an
    unknown copy and ``FileExistsError`` if that copy is already restored."""
    with _LOCK:
        copy = next((c for c in _copies(_folder(data_dir, campaign)) if c.stem == copy_id), None)
        if copy is None:
            raise FileNotFoundError(copy_id)
        name = restored_name(campaign, copy_id)
        target = data_dir / f"{name}.sqlite3"
        portraits = folder_size(data_dir / "portraits" / campaign) or 0  # copied next
        _check_room(copy.stat().st_size + portraits, free_bytes)
        staging = Path(tempfile.mkdtemp(prefix=".restore-", dir=data_dir))
        try:
            shutil.copy2(copy, staging / target.name)
            os.link(staging / target.name, target)  # Fails if the name is taken.
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return name


def delete_copies(data_dir: Path, campaign: str) -> None:
    """Remove a campaign's copies, as when the player deletes the campaign."""
    with _LOCK:
        folder = _folder(data_dir, campaign)
        if folder.is_dir():
            shutil.rmtree(folder)

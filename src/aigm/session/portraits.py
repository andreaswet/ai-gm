"""Portrait pictures the player uploads for their characters (D-066).

Each campaign keeps its portraits in ``<data dir>/portraits/<campaign>/``, one
file per player character, named ``<character id>.<png|jpg|webp>``.
"""

import os
import shutil
import tempfile
from pathlib import Path
from threading import Lock

from aigm.core.delta import ENTITY_ID

PORTRAIT_LIMIT = 2_000_000
"""Largest portrait file the server keeps, in bytes."""

_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}
_LOCK = Lock()  # One replace or removal at a time, so a reader never sees two files.


class PortraitError(ValueError):
    """An upload that is not a usable portrait. The message is shown to the player."""


def picture_type(suffix: str) -> str:
    """The media type for a picture file's suffix, or empty when it isn't one we keep."""
    return _TYPES.get(suffix, "")


def picture_suffix(header: bytes) -> str | None:
    """The file type from the picture's first bytes; the file name is never trusted."""
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if header.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return ".webp"
    return None


def _folder(data_dir: Path, campaign: str) -> Path:
    return data_dir / "portraits" / campaign


def _files(folder: Path, character: str) -> list[Path]:
    return [folder / f"{character}{suffix}" for suffix in _TYPES]


def _check_character(character: str) -> None:
    if ENTITY_ID.fullmatch(character) is None:
        raise PortraitError("Unknown character.")


def save_portrait(data_dir: Path, campaign: str, character: str, data: bytes) -> None:
    """Keep ``data`` as the character's portrait, replacing any earlier one."""
    _check_character(character)
    if len(data) > PORTRAIT_LIMIT:
        raise PortraitError("The picture must be 2 MB or smaller.")
    suffix = picture_suffix(data)
    if suffix is None:
        raise PortraitError("Choose a PNG, JPEG or WebP picture.")
    folder = _folder(data_dir, campaign)
    if folder.parent.is_symlink() or folder.is_symlink():
        raise OSError("The portraits folder must not be a symbolic link.")
    with _LOCK:
        folder.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=folder, prefix=".upload-")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(data)
            target = folder / f"{character}{suffix}"
            os.replace(temporary, target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
        for old in _files(folder, character):
            if old != target:
                old.unlink(missing_ok=True)


def remove_portrait(data_dir: Path, campaign: str, character: str) -> None:
    _check_character(character)
    with _LOCK:
        for path in _files(_folder(data_dir, campaign), character):
            path.unlink(missing_ok=True)


def read_portrait(data_dir: Path, campaign: str, character: str) -> tuple[bytes, str] | None:
    """The portrait's bytes and media type, or ``None`` when there is none."""
    if ENTITY_ID.fullmatch(character) is None:
        return None
    folder = _folder(data_dir, campaign)
    if folder.parent.is_symlink() or folder.is_symlink():
        return None
    with _LOCK:
        for path in _files(folder, character):
            if path.is_symlink() or not path.is_file():
                continue
            data = path.read_bytes()
            if picture_suffix(data) == path.suffix:
                return data, _TYPES[path.suffix]
    return None


def portrait_ids(data_dir: Path, campaign: str) -> frozenset[str]:
    """IDs of the campaign's characters that have a portrait."""
    folder = _folder(data_dir, campaign)
    try:
        return frozenset(
            path.stem
            for path in folder.iterdir()
            if path.suffix in _TYPES and ENTITY_ID.fullmatch(path.stem) and path.is_file()
        )
    except OSError:
        return frozenset()


def delete_portraits(data_dir: Path, campaign: str) -> None:
    """Remove all of a campaign's portraits, as when the campaign is deleted."""
    folder = _folder(data_dir, campaign)
    with _LOCK:
        if folder.is_symlink():
            folder.unlink()
        elif folder.is_dir():
            shutil.rmtree(folder)
        try:
            folder.parent.rmdir()  # Only succeeds when no campaign has portraits left.
        except OSError:
            pass

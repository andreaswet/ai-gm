"""Stage, validate, and publish ZIP uploads without exposing partial packs."""

import ctypes
import os
import shutil
import stat
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import BinaryIO

from aigm.session.settings import (
    _SETTINGS_LOCK,
    SettingPackError,
    load_setting_pack,
    validate_setting_id,
)

SETTING_UPLOAD_LIMIT = 20_000_000
_PICTURE_SIGNATURES = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".gif": (b"GIF87a", b"GIF89a"),
    ".webp": (b"RIFF",),
}
_AT_FDCWD = -100
_RENAME_EXCHANGE = 2


class SettingUploadTooLarge(SettingPackError):
    """The uploaded or unpacked ZIP exceeds the size limit."""


class SettingUploadNoSpace(OSError):
    """The unpacked files would exceed the available storage budget."""


def install_setting_archive(source: BinaryIO, data_dir: Path, *, available_bytes: int) -> None:
    """Validate an archive and atomically install its pack."""
    if source.seek(0, os.SEEK_END) > SETTING_UPLOAD_LIMIT:
        raise SettingUploadTooLarge("The ZIP must be 20 MB or smaller.")
    source.seek(0)

    root = data_dir / "settings"
    if root.is_symlink():
        raise SettingPackError("The settings folder must not be a symbolic link.")
    try:
        with zipfile.ZipFile(source) as archive:
            setting_id, files = _archive_files(archive)
            unpacked = sum(info.file_size for info in files.values())
            if unpacked > SETTING_UPLOAD_LIMIT:
                raise SettingUploadTooLarge("The ZIP must unpack to 20 MB or less.")
            # Many tiny files still take space on the volume while the pack is staged.
            block_size = getattr(data_dir.stat(), "st_blksize", 4096)
            allocated = sum(
                ((info.file_size + block_size - 1) // block_size) * block_size
                for info in files.values()
            )
            if allocated > available_bytes:
                raise SettingUploadNoSpace("Server storage is too full to install this setting.")

            root.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(
                dir=root, prefix=".upload-", ignore_cleanup_errors=True
            ) as work:
                staged = Path(work) / setting_id
                staged.mkdir()
                for name, info in files.items():
                    _unpack(archive, info, staged / name)
                load_setting_pack(staged)
                _publish(staged, root / setting_id)
    except (zipfile.BadZipFile, EOFError, NotImplementedError, UnicodeError, zlib.error) as exc:
        raise SettingPackError("The ZIP is invalid or damaged.") from exc


def _archive_files(archive: zipfile.ZipFile) -> tuple[str, dict[str, zipfile.ZipInfo]]:
    roots: set[str] = set()
    files: dict[str, zipfile.ZipInfo] = {}
    seen: set[str] = set()
    for info in archive.infolist():
        path = info.orig_filename
        parts = path.removesuffix("/").split("/")
        if any(part in ("", ".", "..") for part in parts) or any(
            c in path for c in ("\\", "\x00", ":")
        ):
            raise SettingPackError(f"Unsafe path in ZIP: {path!r}.")
        file_type = stat.S_IFMT(info.external_attr >> 16)
        expected = stat.S_IFDIR if info.is_dir() else stat.S_IFREG
        if file_type not in (0, expected):
            raise SettingPackError(
                f"The ZIP must contain only regular files and folders: {path!r}."
            )
        if _is_finder_metadata(parts, info.is_dir()):
            continue

        setting_id, *rest = parts
        validate_setting_id(setting_id)
        roots.add(setting_id)
        if info.is_dir() and not rest:
            continue
        if info.is_dir() or len(rest) != 1:
            raise SettingPackError("Put setting.toml and pictures directly inside one pack folder.")
        (name,) = rest
        if name != "setting.toml" and Path(name).suffix.lower() not in _PICTURE_SIGNATURES:
            raise SettingPackError(f"Unsupported file type in ZIP: {name!r}.")
        key = name.casefold()
        if key in seen:
            raise SettingPackError(f"Duplicate file in ZIP: {name!r}.")
        if info.flag_bits & 1 or info.compress_type not in (
            zipfile.ZIP_STORED,
            zipfile.ZIP_DEFLATED,
        ):
            raise SettingPackError("Use a regular ZIP without encryption or special compression.")
        seen.add(key)
        files[name] = info
    if len(roots) != 1 or "setting.toml" not in files:
        raise SettingPackError("The ZIP must contain one pack folder with a setting.toml file.")
    return roots.pop(), files


def _is_finder_metadata(parts: list[str], is_dir: bool) -> bool:
    # Finder adds these when compressing folders. They never reach the installed pack.
    return parts[-1] == ".DS_Store" or (
        parts[0] == "__MACOSX" and (is_dir or parts[-1].startswith("._"))
    )


def _unpack(archive: zipfile.ZipFile, info: zipfile.ZipInfo, destination: Path) -> None:
    with archive.open(info) as reader, destination.open("xb") as writer:
        suffix = destination.suffix.lower()
        if suffix in _PICTURE_SIGNATURES:
            header = reader.read(12)
            if not header.startswith(_PICTURE_SIGNATURES[suffix]) or (
                suffix == ".webp" and header[8:12] != b"WEBP"
            ):
                raise SettingPackError(
                    f"Picture {destination.name!r} does not match its file type."
                )
            writer.write(header)
        shutil.copyfileobj(reader, writer, length=64 * 1024)


def _publish(staged: Path, destination: Path) -> None:
    with _SETTINGS_LOCK:
        if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
            raise SettingPackError(f"Setting {destination.name!r} is not a regular folder.")
        if not destination.exists():
            staged.rename(destination)
            return
        _exchange_directories(staged, destination)
        # The temporary-directory cleanup removes the previous version after the swap.


def _exchange_directories(staged: Path, destination: Path) -> None:
    # Linux renameat2 exchanges non-empty directories in a single filesystem operation.
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is None:
        raise OSError("This server cannot replace a setting atomically.")
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(
        _AT_FDCWD, os.fsencode(staged), _AT_FDCWD, os.fsencode(destination), _RENAME_EXCHANGE
    ):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(destination))

"""Stage, validate, and publish ZIP uploads without exposing partial packs."""

import os
import shutil
import stat
import tempfile
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from aigm import registry
from aigm.ruleset import RulesPackError
from aigm.session.settings import (
    _PICTURE_FILE,
    _PICTURE_TYPES,
    _SETTINGS_LOCK,
    PICTURE_SIZES,
    SettingPackError,
    load_setting_pack,
    parse_picture_sizes,
    picture_media_type,
    validate_setting_id,
)

SETTING_UPLOAD_LIMIT = 20_000_000


class SettingUploadTooLarge(SettingPackError):
    """The uploaded or unpacked ZIP exceeds the size limit."""


class SettingUploadNoSpace(OSError):
    """The unpacked files would exceed the available storage budget."""


def install_setting_archive(source: BinaryIO, data_dir: Path, *, available_bytes: int) -> None:
    """Validate an archive and install its pack under the settings lock."""
    _install(source, data_dir, "settings", "setting.toml", load_setting_pack, available_bytes)


def install_rules_archive(source: BinaryIO, data_dir: Path, *, available_bytes: int) -> None:
    """Validate a rules pack archive, ``rules.toml`` and an optional ``pictures`` folder
    (D-121), and install it."""
    _install(source, data_dir, "rules", "rules.toml", _check_rules_pack, available_bytes)


def _check_rules_pack(folder: Path) -> None:
    """Refuse a staged rules pack that no ruleset can read, with that ruleset's reasons."""
    problems: list[str] = []
    for ruleset_id in registry.available():
        if registry.uses_rules_pack(ruleset_id):
            try:
                registry.load(ruleset_id, folder)
                break
            except RulesPackError as exc:
                problems.append(f"{ruleset_id}: {exc}")
    else:
        raise SettingPackError("No ruleset can read this rules.toml", tuple(problems))
    sizes = folder / "pictures" / PICTURE_SIZES
    if sizes.is_file():
        try:
            parse_picture_sizes(sizes.read_text(encoding="utf-8"))
        except (UnicodeError, RulesPackError) as exc:
            raise SettingPackError(str(exc)) from exc


def _install(
    source: BinaryIO,
    data_dir: Path,
    kind: str,
    manifest: str,
    check: Callable[[Path], object],
    available_bytes: int,
) -> None:
    if source.seek(0, os.SEEK_END) > SETTING_UPLOAD_LIMIT:
        raise SettingUploadTooLarge("The ZIP must be 20 MB or smaller.")
    source.seek(0)

    root = data_dir / kind
    if root.is_symlink():
        raise SettingPackError(f"The {kind} folder must not be a symbolic link.")
    try:
        with zipfile.ZipFile(source) as archive:
            setting_id, files = _archive_files(archive, manifest)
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
                what = "setting" if kind == "settings" else "rules pack"
                raise SettingUploadNoSpace(f"Server storage is too full to install this {what}.")

            root.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(
                dir=root, prefix=".upload-", ignore_cleanup_errors=True
            ) as work:
                staged = Path(work) / setting_id
                staged.mkdir()
                for name, info in files.items():
                    (staged / name).parent.mkdir(exist_ok=True)
                    _unpack(archive, info, staged / name)
                check(staged)
                _publish(staged, root / setting_id)
    except (zipfile.BadZipFile, EOFError, NotImplementedError, UnicodeError, zlib.error) as exc:
        raise SettingPackError("The ZIP is invalid or damaged.") from exc


def _archive_files(
    archive: zipfile.ZipFile, manifest: str
) -> tuple[str, dict[str, zipfile.ZipInfo]]:
    """The pack's ID and its files by path inside the pack folder. A setting pack holds
    ``setting.toml`` and pictures; a rules pack holds ``rules.toml`` and pictures in a
    ``pictures`` folder (D-121)."""
    rules = manifest == "rules.toml"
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
        if info.is_dir() and (not rest or (rules and rest == ["pictures"])):
            continue
        if rules and not info.is_dir() and len(rest) == 2 and rest[0] == "pictures":
            if rest[1] == PICTURE_SIZES:
                pass
            elif not _PICTURE_FILE.fullmatch(rest[1]) or Path(rest[1]).suffix not in _PICTURE_TYPES:
                raise SettingPackError(
                    f"Picture {rest[1]!r} can't be used. Name pictures with lower-case letters, "
                    "digits and hyphens, ending in .png, .jpg, .gif or .webp."
                )
        elif info.is_dir() or len(rest) != 1:
            raise SettingPackError(
                "Put rules.toml directly inside one pack folder, and pictures in its "
                "pictures folder."
                if rules
                else "Put setting.toml, map files and pictures directly inside one pack folder."
            )
        elif rest[0] != manifest and (
            rules or Path(rest[0]).suffix.lower() not in (*_PICTURE_TYPES, ".toml", ".terrain")
        ):  # a setting's other .toml files are its world maps (D-217), .terrain their charts
            raise SettingPackError(f"Unsupported file type in ZIP: {rest[0]!r}.")
        name = "/".join(rest)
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
    if len(roots) != 1 or manifest not in files:
        raise SettingPackError(f"The ZIP must contain one pack folder with a {manifest} file.")
    return roots.pop(), files


def _is_finder_metadata(parts: list[str], is_dir: bool) -> bool:
    # Finder adds these when compressing folders. They never reach the installed pack.
    return parts[-1] == ".DS_Store" or (
        parts[0] == "__MACOSX" and (is_dir or parts[-1].startswith("._"))
    )


def _unpack(archive: zipfile.ZipFile, info: zipfile.ZipInfo, destination: Path) -> None:
    with archive.open(info) as reader, destination.open("xb") as writer:
        suffix = destination.suffix.lower()
        if suffix in _PICTURE_TYPES:
            header = reader.read(12)
            if picture_media_type(destination, header) is None:
                raise SettingPackError(
                    f"Picture {destination.name!r} does not match its file type."
                )
            writer.write(header)
        shutil.copyfileobj(reader, writer, length=64 * 1024)


def _publish(staged: Path, destination: Path) -> None:
    with _SETTINGS_LOCK:
        if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
            raise SettingPackError(f"Pack {destination.name!r} is not a regular folder.")
        if not destination.exists():
            staged.rename(destination)
            return
        # Keep the backup outside the upload staging tree in case rollback itself fails.
        backup_dir = Path(tempfile.mkdtemp(dir=destination.parent, prefix=".previous-"))
        previous = backup_dir / destination.name
        installed = False
        try:
            destination.rename(previous)
            staged.rename(destination)
            installed = True
        except BaseException:
            if previous.exists():
                previous.rename(destination)
            raise
        finally:
            if installed or not previous.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)

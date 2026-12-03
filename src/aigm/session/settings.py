"""Read-only setting packs, shared by campaign creation and play-tests."""

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from aigm.core.delta import DeltaError, validate_place
from aigm.core.state import PLACE_SCALES, Entity, GameState

_PACK_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]*")
_PLACE_ID = re.compile(r"[a-z0-9][a-z0-9_]*")


class SettingPackError(ValueError):
    """A missing or invalid setting pack."""


@dataclass(frozen=True)
class SettingPack:
    id: str
    name: str
    places: tuple[Entity, ...]
    start: str | None
    picture: Path | None


def data_directory(default: Path = Path("data")) -> Path:
    return Path(os.environ.get("AIGM_DATA_DIR") or default).resolve()


def load_setting(setting_id: str, data_dir: Path | None = None) -> SettingPack:
    if _PACK_ID.fullmatch(setting_id) is None:
        raise SettingPackError(f"Invalid setting ID {setting_id!r}.")
    return load_setting_pack((data_dir or data_directory()) / "settings" / setting_id)


def list_settings(data_dir: Path) -> tuple[list[SettingPack], list[str]]:
    """Return selectable packs and diagnostics for any broken packs."""
    directory = data_dir / "settings"
    try:
        folders = sorted(path for path in directory.iterdir() if path.is_dir())
    except FileNotFoundError:
        return [], []
    except OSError as exc:
        return [], [f"Could not list settings: {exc}"]
    packs, errors = [], []
    for folder in folders:
        try:
            packs.append(load_setting(folder.name, data_dir))
        except SettingPackError as exc:
            errors.append(str(exc))
    return packs, errors


def load_setting_pack(folder: Path) -> SettingPack:
    """Load and validate a pack folder, including one staged for installation."""
    manifest = folder / "setting.toml"
    try:
        if _PACK_ID.fullmatch(folder.name) is None:
            raise ValueError("the folder name must be a valid setting ID")
        if folder.is_symlink() or manifest.is_symlink():
            raise ValueError("the pack folder and setting.toml must not be symbolic links")
        if not manifest.is_file():
            raise FileNotFoundError(manifest)
        with manifest.open("rb") as file:
            data = tomllib.load(file)
        name = _text(data.get("name"), "name")
        start = _text(data["start"], "start") if "start" in data else None
        picture = _picture(folder, data.get("picture"))
        rows = data.get("places")
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("places must be a list of place tables")

        state = GameState()
        for row in rows:
            state.add(_place(row))
        for place in state.entities.values():
            try:
                validate_place(state, place)
            except DeltaError as exc:
                raise ValueError(f"{place.id}: {exc}") from exc
        if start is not None and start not in state.entities:
            raise ValueError(f"start must name an existing place, got {start!r}")
    except FileNotFoundError as exc:
        raise SettingPackError(f"Setting {folder.name!r} is missing its setting.toml.") from exc
    except (OSError, ValueError) as exc:
        raise SettingPackError(f"Setting {folder.name!r}: {exc}") from exc
    return SettingPack(folder.name, name, tuple(state.entities.values()), start, picture)


def _picture(folder: Path, value: object) -> Path | None:
    if value is None:
        return None
    name = _text(value, "picture")
    if Path(name).name != name or name in (".", "..") or "\\" in name:
        raise ValueError("picture must be a filename inside the pack folder")
    path = folder / name
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"picture file {name!r} is missing or is not a regular file")
    return path


def _place(row: dict[str, object]) -> Entity:
    place_id = _text(row.get("id"), "place ID")
    if _PLACE_ID.fullmatch(place_id) is None or place_id == "player":
        raise ValueError(f"invalid place ID {place_id!r}")
    name = _text(row.get("name"), f"{place_id} name")
    scale = row.get("scale")
    if scale not in PLACE_SCALES:
        raise ValueError(f"{place_id}: invalid scale {scale!r}")
    description = _text(row.get("description"), f"{place_id} description")
    if len(description.split()) > 60:
        raise ValueError(f"{place_id}: description must be at most 60 words")
    attrs = {"name": name, "scale": scale, "description": description}
    if "inside" in row:
        attrs["inside"] = _text(row["inside"], f"{place_id} inside")
    if "position" in row:
        position = row["position"]
        if (
            not isinstance(position, dict)
            or position.keys() != {"x", "y"}
            or not all(
                type(value) in (int, float) and 0 <= value <= 100 for value in position.values()
            )
        ):
            raise ValueError(f"{place_id}: position needs x and y percentages from 0 to 100")
        attrs["position"] = position
    return Entity(place_id, "place", attrs)


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be non-empty text")
    return value.strip()

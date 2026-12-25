"""Read-only setting packs, shared by campaign creation and play-tests."""

import logging
import os
import re
import tomllib
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from threading import Lock

from aigm import registry
from aigm.core import market
from aigm.core.board import MAP_FIELDS, Board, BoardError, parse_board
from aigm.core.decks import Decks, parse_decks
from aigm.core.delta import DeltaError, validate_place
from aigm.core.mapmaker import COAST, Kind, parse_kind
from aigm.core.standing import ADJECTIVE, PORTS, RIVALS, STANDING
from aigm.core.state import PLACE_SCALES, Entity, GameState
from aigm.core.terrain import Terrain
from aigm.core.worldmap import (
    NO_LAND,
    Atlas,
    WorldMap,
    check_atlas,
    parse_terrain,
    parse_world_map,
)
from aigm.pipeline.charts import UNHEARD
from aigm.pipeline.curses import Curse
from aigm.pipeline.endings import Ending
from aigm.pipeline.extraction import FACTION, FACTION_LIMIT, GOAL_LIMIT, PLACE_LIMIT
from aigm.pipeline.free_secrets import Secret
from aigm.pipeline.intent import START_FOE
from aigm.pipeline.items import NAME_LIMIT
from aigm.pipeline.lore import LoreEntry, load_lore
from aigm.pipeline.paths import Waypoint
from aigm.pipeline.people import PERSONALITIES, Personality
from aigm.pipeline.plan import Clue, Move, Plan
from aigm.pipeline.prep import KINDS
from aigm.pipeline.prepared import RUMOR_LIMIT, Goal, Rumor
from aigm.pipeline.rooms import Way, rooms
from aigm.pipeline.sites import TYPES
from aigm.pipeline.skies import CLIMATES
from aigm.pipeline.tables import ROW_LIMIT, Asked, Row, Table
from aigm.pipeline.threats import Threat
from aigm.pipeline.treasure import amount
from aigm.pipeline.walks import BY_BOAT, SIZE_MILES
from aigm.pipeline.when import When
from aigm.ruleset import (
    BREAK_POINTS,
    DAY_OR_NIGHT,
    FIGHTS_AS,
    FOE_AIM,
    FOE_AIMS,
    FOE_BREAKS,
    FOE_DISTANCE_MAX,
    FOE_PURPOSE,
    FOE_WHEN,
    JSON,
    START_DISTANCE,
    START_JOINS,
    RulesPackError,
)

log = logging.getLogger(__name__)
WAYS_IN = 3
"""Rumors, plan moves and path steps a site should have pointing to it (D-195)."""
MIN_PLAN_MOVES = 3
OPENING_LIMIT = 60
SECRET_LIMIT = 40

_PACK_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]*")
_PLACE_ID = re.compile(r"[a-z0-9][a-z0-9_]*")
_SETTINGS_LOCK = Lock()  # A load sees one complete version while an upload publishes another.

_PICTURE_TYPES = {
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".gif": ("image/gif", (b"GIF87a", b"GIF89a")),
    ".webp": ("image/webp", (b"RIFF",)),
}


def picture_media_type(path: Path, header: bytes) -> str | None:
    suffix = path.suffix.lower()
    if suffix not in _PICTURE_TYPES:
        return None
    media_type, signatures = _PICTURE_TYPES[suffix]
    if header.startswith(signatures) and (suffix != ".webp" or header[8:12] == b"WEBP"):
        return media_type
    return None


class SettingPackError(ValueError):
    """A missing or invalid setting pack."""

    def __init__(self, message: str, problems: tuple[str, ...] = ()) -> None:
        self.problems = problems or (message,)
        super().__init__(f"{message}: {'. '.join(problems)}" if problems else message)


class SoloStartError(ValueError):
    """A start for one player character, chosen for a bigger party (D-156)."""


PACES = {
    "relaxed": "Start gently: let the player look around and choose what to do.",
    "action": "Start in the middle of the action: something is already happening.",
}
"""A start's pace and what it tells the narrator (issue #233)."""

START_KEY = "start"
"""The campaign record's key for the start whose own story a campaign plays (D-161)."""

PARTY = "party"
"""A start foe count of one per player character (D-129)."""


@dataclass(frozen=True)
class StartFoe:
    """Foes present when play begins, by a foe kind from the rules pack (D-129)."""

    kind: str
    count: int | str
    """A number, or :data:`PARTY` for one per player character."""
    name: str
    distance: int = 0
    """Meters from the party as the fight begins; 0 is melee (issue #620)."""
    purpose: str = ""
    """What they are there for, in one line, for the narrator (D-198)."""
    breaks: str = ""
    """When they give up the fight: one of ``BREAK_POINTS``, or empty for the rules' own
    morale (D-198)."""
    aim: str = ""
    """How they move on a fight board: one of ``FOE_AIMS``, or empty for what their weapon
    says (D-310)."""
    joins: int = 1
    """The fight round they join in, hidden until then and striking by surprise (D-208)."""
    when: str = ""
    """For a place's foe there only by day or by night: one of ``DAY_OR_NIGHT`` (D-335)."""


def without_pace(summary: str) -> str:
    """``summary`` without a start's pace hint: the hint is for the narrator, not the
    player (issue #533)."""
    for hint in PACES.values():
        if summary.endswith(hint):
            return summary[: -len(hint)].rstrip()
    return summary


@dataclass(frozen=True)
class Start:
    """A ready-made starting situation, not a plot (issue #233)."""

    id: str
    title: str
    situation: str
    place: str
    people: tuple[str, ...]
    pace: str
    foes: tuple[StartFoe, ...] = ()
    """Foes present when play begins (D-129)."""
    solo: bool = False
    """Only for a campaign with one player character (D-156)."""
    background: str | None = None
    """Its own hidden background, in place of the pack's (D-161)."""
    rumors: tuple[str, ...] = ()
    """Its own rumors by ID, handed out in this order (D-161)."""
    goal: bool = True
    """False: no goal of pieces and no omens in a campaign begun here (D-161)."""
    opening: str | None = None
    """What happens as play begins, pulling the party in (D-195)."""
    ship: str | None = None
    """The place that is the party's own ship from the start (D-238)."""

    @property
    def own_story(self) -> bool:
        """Whether a campaign begun here plays its own story, not the pack's (D-161)."""
        return self.background is not None or bool(self.rumors) or not self.goal

    @property
    def summary(self) -> str:
        """The opening scene summary the narrator reads."""
        opening = f" As play begins: {self.opening}" if self.opening else ""
        return f"{self.situation}{opening} {PACES[self.pace]}"


@dataclass(frozen=True)
class SettingPack:
    id: str
    name: str
    places: tuple[Entity, ...]
    start: str | None
    picture: Path | None
    personalities: dict[str, tuple[Personality, ...]] | None = None
    people: tuple[Entity, ...] = ()
    names: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """Overused first names, each with replacements (issue #232)."""
    starts: tuple[Start, ...] = ()
    """Ready-made starting situations with a pace (issue #233)."""
    job_examples: tuple[str, ...] = ()
    """The setting's own kinds of job, shown beside the engine's neutral list (D-064)."""
    show_dots: bool = True
    """False hides the place dots on a map that already prints its names (D-103)."""
    boards: tuple[Board, ...] = ()
    """Square-grid fight boards, for a place or generic by environment (D-040, D-120)."""
    folder: Path | None = None
    """The pack folder, where board pictures are read from."""
    place_notes: dict[str, str] = field(default_factory=dict)
    """Hidden GM notes by place ID, only the AI reads them (D-127). Kept out of game state."""
    background: str | None = None
    """The campaign's hidden background, given to the narrator every turn (D-127)."""
    rumors: tuple[Rumor, ...] = ()
    """Leads the party may hear, each pointing to a site; code releases them (D-127)."""
    goal: Goal | None = None
    """The campaign's goal of hidden pieces, kept by code (D-127)."""
    gates: dict[str, dict[str, int]] = field(default_factory=dict)
    """Places shut until the party holds these items, by place ID (D-127)."""
    encounters: dict[str, Table] = field(default_factory=dict)
    """Encounter tables by region place ID (D-128, D-167)."""
    omens: tuple[Row, ...] = ()
    """The omen table, used until the goal is reached (D-128)."""
    place_maps: dict[str, Path] = field(default_factory=dict)
    """Site maps by place ID, shown on the Map tab while the party is there (D-130)."""
    plan: Plan | None = None
    """The campaign's hidden plan, moving on the game clock (D-144)."""
    rumors_in_order: bool = False
    """Rumors open one at a time in the listed order, not shuffled (D-156)."""
    threats: dict[str, Threat] = field(default_factory=dict)
    """Dangers that grow while the party lingers, by place ID (D-160)."""
    new_places: dict[str, Table] = field(default_factory=dict)
    """Tables for a new place the GM asks for, by region place ID (D-167)."""
    tables: dict[str, Table] = field(default_factory=dict)
    """Named tables that rows and tables lead on to, by table ID (D-167)."""
    lore: tuple[LoreEntry, ...] = ()
    """The pack's lore entries from its ``lore`` folder, read-only (D-014, D-173)."""
    place_foes: dict[str, tuple[StartFoe, ...]] = field(default_factory=dict)
    """Foes waiting at a place, met the first time the party is there (D-180)."""
    waypoints: dict[str, Waypoint] = field(default_factory=dict)
    """Mission waypoints the party must reach in order, by place ID (D-184)."""
    sites: dict[str, tuple[Way, ...]] = field(default_factory=dict)
    """The ways between the rooms of a site, by the site's place ID (D-339)."""
    asks: dict[str, tuple[Asked, ...]] = field(default_factory=dict)
    """Named tables the GM may ask for, by region place ID (D-186)."""
    adventure_kinds: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """The setting's own words for an adventure's kind, by list (D-195)."""
    secrets: tuple[Secret, ...] = ()
    """Free secrets, not tied to a place; code keeps which are found (D-195)."""
    sparks: tuple[str, ...] | None = None
    """``None`` without sparks; else the named tables the AI reads as examples of the
    setting's people, rumors, jobs and quests when it makes new ones, never rolled (D-225)."""
    warnings: tuple[str, ...] = ()
    atlas: Atlas | None = None
    """The pack's world maps that code reads its geography from (D-217); ``None`` without."""
    """Load-time warnings: too few ways into a site, a start with no opening (D-195)."""
    nations: tuple[Entity, ...] = ()
    """The powers that hold its ports, as groups in the world (D-256)."""
    place_kinds: tuple[Kind, ...] = ()
    """The kinds of place code makes fight maps of, each from its own file (D-245)."""
    decks: Decks | None = None
    """The ships' deck plans, for boarding fights (D-261)."""
    climate: str | None = None
    """How warm its land is, for the seasons (D-285); ``None`` leaves them out."""
    curse: Curse | None = None
    """What makes the dead of a region rise, until it is lifted (D-336)."""
    endings: tuple[Ending, ...] = ()
    """The ways its adventure can end, the first that comes about being the one (D-337)."""
    side_stories: tuple[Ending, ...] = ()
    """Smaller stories beside the adventure, each with what brings it to its end (D-344)."""

    @property
    def has_map_tab(self) -> bool:
        """Whether the campaign shows a Map tab: a setting map, any site map or a
        site with rooms."""
        return self.picture is not None or bool(self.place_maps or self.sites)

    def find_start(self, start_id: str) -> Start:
        """The start with this ID; ``KeyError`` when the pack has none."""
        for start in self.starts:
            if start.id == start_id:
                return start
        raise KeyError(f"no start {start_id!r} in this setting")

    def for_start(self, start_id: str | None) -> "SettingPack":
        """The pack as a campaign begun at ``start_id`` sees it (D-161). A start with its own
        story brings its background, its rumors in order, and maybe no goal or omens. Any
        other campaign leaves out the rumors some start claims as its own."""
        start = next((s for s in self.starts if s.id == start_id), None)
        if start is not None and start.rumors:
            by_id = {r.id: r for r in self.rumors}
            rumors = tuple(by_id[rid] for rid in start.rumors if rid in by_id)
            story = replace(self, rumors=rumors, rumors_in_order=True)
        else:
            claimed = {rid for s in self.starts for rid in s.rumors}
            story = replace(self, rumors=tuple(r for r in self.rumors if r.id not in claimed))
        if start is None or not start.own_story:
            return story
        story = replace(story, background=start.background or self.background)
        return story if start.goal else replace(story, goal=None, omens=())

    """People who belong at a place: each has a ``home`` (D-032, issue #231)."""
    """The setting's own personality types by rarity, replacing the defaults (D-068)."""

    def read_picture(self) -> tuple[bytes, str] | None:
        """Read a raster map while pack replacement is paused."""
        return _read_picture(self.picture)

    def read_place_map(self, place_id: str) -> tuple[bytes, str] | None:
        """Read a site map (D-130), if the pack gives this place one."""
        return _read_picture(self.place_maps.get(place_id))

    def read_board_picture(self, board_id: str) -> tuple[bytes, str] | None:
        """Read a board's artwork (D-120), if the pack has the board and the picture."""
        board = next((b for b in self.boards if b.id == board_id), None)
        if board is None or board.picture is None or self.folder is None:
            return None
        return _read_picture(self.folder / board.picture)


def _read_picture(picture: Path | None) -> tuple[bytes, str] | None:
    """A pack picture's bytes and media type, read while pack replacement is paused."""
    if picture is None:
        return None
    with _SETTINGS_LOCK:
        if picture.parent.is_symlink() or picture.is_symlink() or not picture.is_file():
            return None
        try:
            with picture.open("rb") as file:
                header = file.read(12)
                media_type = picture_media_type(picture, header)
                if media_type is not None:
                    return header + file.read(), media_type
        except FileNotFoundError:
            return None
    return None


def data_directory(default: Path = Path("data")) -> Path:
    return Path(os.environ.get("AIGM_DATA_DIR") or default).resolve()


def rules_pack_folder(pack_id: str, data_dir: Path | None = None) -> Path:
    """Where rules data pack ``pack_id`` lives: ``<data dir>/rules/<id>`` (D-024)."""
    if _PACK_ID.fullmatch(pack_id) is None:
        raise RulesPackError(f"Invalid rules pack ID {pack_id!r}.")
    return (data_dir or data_directory()) / "rules" / pack_id


_PICTURE_FILE = re.compile(r"[a-z0-9][a-z0-9-]*\.[a-z]+")


def picture_slug(name: str) -> str:
    """The file stem of a pack's picture for a thing called ``name`` (D-121): its letters and
    digits in lower case, joined by hyphens."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def rules_pictures(pack_id: str | None, data_dir: Path | None = None) -> dict[str, str]:
    """The pictures in a rules pack's ``pictures`` folder (D-121), as file stem to file name."""
    if pack_id is None:
        return {}
    try:
        files = sorted((rules_pack_folder(pack_id, data_dir) / "pictures").iterdir())
    except OSError:
        return {}
    return {
        file.stem: file.name
        for file in files
        if _PICTURE_FILE.fullmatch(file.name) and file.suffix in _PICTURE_TYPES
    }


PICTURE_SIZES = "sizes.toml"


def parse_picture_sizes(text: str) -> dict[str, float]:
    """A rules pack's ``pictures/sizes.toml`` (D-131): picture name to a size between 0.25
    and 4, such as ``halfling = 0.8``. Raises RulesPackError when it can't be used."""
    try:
        table = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RulesPackError(f"pictures/sizes.toml is not valid TOML: {exc}") from exc
    sizes: dict[str, float] = {}
    for name, size in table.items():
        if picture_slug(name) != name or isinstance(size, bool):
            raise RulesPackError(f"pictures/sizes.toml: {name!r} is not a picture name.")
        if not isinstance(size, int | float) or not 0.25 <= size <= 4:
            raise RulesPackError(f"pictures/sizes.toml: {name} must be a number from 0.25 to 4.")
        sizes[name] = float(size)
    return sizes


def rules_picture_sizes(pack_id: str | None, data_dir: Path | None = None) -> dict[str, float]:
    """The sizes in a rules pack's ``pictures/sizes.toml`` (D-131); empty if it has none."""
    if pack_id is None:
        return {}
    path = rules_pack_folder(pack_id, data_dir) / "pictures" / PICTURE_SIZES
    try:
        return parse_picture_sizes(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, RulesPackError):
        return {}


def read_rules_picture(
    pack_id: str | None, name: str, data_dir: Path | None = None
) -> tuple[bytes, str] | None:
    """One picture of a rules pack (D-121): its bytes and media type, or None."""
    if pack_id is None or _PICTURE_FILE.fullmatch(name) is None:
        return None
    return _read_picture(rules_pack_folder(pack_id, data_dir) / "pictures" / name)


def list_rules_packs(data_dir: Path) -> list[str]:
    """IDs of the rules pack folders in the data directory that have a ``rules.toml``."""
    try:
        folders = sorted((data_dir / "rules").iterdir())
    except OSError:
        return []
    return [
        folder.name
        for folder in folders
        if _PACK_ID.fullmatch(folder.name) and (folder / "rules.toml").is_file()
    ]


def validate_setting_id(setting_id: str) -> None:
    if _PACK_ID.fullmatch(setting_id) is None:
        raise SettingPackError(f"Invalid setting ID {setting_id!r}.")


def load_setting(setting_id: str, data_dir: Path | None = None) -> SettingPack:
    validate_setting_id(setting_id)
    with _SETTINGS_LOCK:
        return load_setting_pack((data_dir or data_directory()) / "settings" / setting_id)


def list_settings(data_dir: Path) -> tuple[list[SettingPack], list[str]]:
    """Return selectable packs and diagnostics for any broken packs."""
    directory = data_dir / "settings"
    with _SETTINGS_LOCK:
        try:
            folders = sorted(
                path
                for path in directory.iterdir()
                if not path.name.startswith(".") and path.is_dir()
            )
        except FileNotFoundError:
            return [], []
        except OSError as exc:
            return [], [f"Could not list settings: {exc}"]
        packs, errors = [], []
        for folder in folders:
            try:
                packs.append(load_setting_pack(folder))
            except SettingPackError as exc:
                errors.append(str(exc))
    return packs, errors


def load_setting_pack(folder: Path) -> SettingPack:
    """Load and validate a pack folder, including one staged for installation."""
    manifest = folder / "setting.toml"
    validate_setting_id(folder.name)
    try:
        if folder.is_symlink() or manifest.is_symlink():
            raise ValueError("the pack folder and setting.toml must not be symbolic links")
        if not manifest.is_file():
            raise FileNotFoundError(manifest)
        with manifest.open("rb") as file:
            data = tomllib.load(file)
    except FileNotFoundError as exc:
        raise SettingPackError(f"Setting {folder.name!r} is missing its setting.toml.") from exc
    except (OSError, ValueError) as exc:
        raise SettingPackError(f"Setting {folder.name!r}: {exc}") from exc

    errors: list[str] = []
    name = _text(data.get("name"), "name", errors)
    background = _limited(data, "background", "background", BACKGROUND_LIMIT, errors)
    start = _text(data["start"], "start", errors) if "start" in data else None
    picture = None
    try:
        picture = _picture(folder, data.get("picture"))
    except (OSError, ValueError) as exc:
        errors.append(str(exc))

    state = GameState()
    place_notes: dict[str, str] = {}
    place_maps: dict[str, Path] = {}
    gates: dict[str, dict[str, int]] = {}
    threats: dict[str, Threat] = {}
    place_foes: dict[str, tuple[StartFoe, ...]] = {}
    waypoints: dict[str, Waypoint] = {}
    doors: dict[str, object] = {}
    rows = data.get("places")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        errors.append("places must be a list of place tables")
    else:
        for index, row in enumerate(rows, 1):
            place = _place(index, row, errors)
            if place is not None and "gate" in row:
                gate = row["gate"]
                if (
                    not isinstance(gate, dict)
                    or not gate
                    or not all(
                        isinstance(k, str) and k.strip() and type(n) is int and n >= 1
                        for k, n in gate.items()
                    )
                ):
                    errors.append(f"{place.id}: gate needs item names with counts of 1 or more")
                else:
                    gates[place.id] = {k.strip(): n for k, n in gate.items()}
            if place is not None and "map" in row:
                try:
                    if (site_map := _picture(folder, row["map"])) is not None:
                        place_maps[place.id] = site_map
                except (OSError, ValueError) as exc:
                    errors.append(f"{place.id} map: {exc}")
            if place is not None and "threat" in row:
                if (threat := _threat(row["threat"], place.id, errors)) is not None:
                    threats[place.id] = threat
            if place is not None and "foes" in row:  # waiting there for the party (D-180)
                foes = _start_foes(row["foes"], place.id, errors)
                if any(foe.distance for foe in foes):
                    errors.append(f"{place.id}: a place's foes take no distance")
                elif foes:
                    place_foes[place.id] = foes
            if place is not None and "path" in row:  # a mission waypoint (D-184)
                if (point := _waypoint(row["path"], place.id, errors)) is not None:
                    waypoints[place.id] = point
            if place is not None and "ways" in row:
                doors[place.id] = row["ways"]
            if place is not None and "notes" in row:
                note = _limited(row, "notes", f"{place.id} notes", PLACE_NOTES_LIMIT, errors)
                if note is not None:
                    place_notes[place.id] = note
            if place is not None:
                try:
                    state.add(place)
                except ValueError as exc:
                    errors.append(str(exc))
        for place in state.entities.values():
            parent = state.entities.get(place.attrs.get("inside", ""))
            if place.scale is None or (parent is not None and parent.scale is None):
                continue  # The invalid scale was already reported.
            try:
                validate_place(state, place)
            except DeltaError as exc:
                errors.append(f"{place.id}: {exc}")
        if start is not None and start not in state.entities:
            errors.append(f"start must name an existing place, got {start!r}")
        for pid, point in waypoints.items():
            if point.after not in state.entities:
                errors.append(f"{pid} path: after must name a place, got {point.after!r}")
    sites = {site: _ways(site, raw, state, errors) for site, raw in doors.items()}
    personalities = _personalities(data.get("personalities"), errors)
    names = _names(data.get("rarer_names", {}), errors)
    places = tuple(state.entities.values())
    people: list[Entity] = []
    rows = data.get("people", [])
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        errors.append("people must be a list of person tables")
    else:
        for index, row in enumerate(rows, 1):
            person = _person(index, row, state, errors)
            if person is not None:
                try:
                    state.add(person)
                except ValueError as exc:
                    errors.append(str(exc))
                else:
                    people.append(person)
    nations = _nations(data.get("nations", []), state, errors)
    starts = _starts(data.get("starts", []), state, errors)
    examples = data.get("job_examples", [])
    if not isinstance(examples, list) or not all(
        isinstance(e, str) and e.strip() for e in examples
    ):
        errors.append("job_examples must be a list of short texts")
        examples = []
    show_dots = data.get("dots", True)
    if not isinstance(show_dots, bool):
        errors.append("dots must be true or false")
    boards = _boards(folder, data.get("boards", []), state, errors)
    rumors = _rumors(data.get("rumors", []), state, errors)
    goal = _goal(data.get("goal"), state, errors)
    tables = _tables(data.get("tables", []), errors)
    encounters = _by_region(data.get("encounters", []), "encounters", tables, state, errors)
    new_places = _by_region(data.get("new_places", []), "new_places", tables, state, errors)
    asks = _asks(data.get("asks", []), tables, state, errors)
    _no_stray_treasure([*encounters.values(), *new_places.values()], tables, errors)
    omens = _rows(data.get("omens", []), "omens", errors)
    plan = _plan(data["plan"], state, errors) if "plan" in data else None
    curse = _curse(data["curse"], plan, state, errors) if "curse" in data else None
    endings = _endings(data.get("endings", []), "ending", plan, state, errors)
    if endings and plan is None:
        errors.append("endings need a [plan] to end")
    stories = _endings(data.get("side_stories", []), "side story", plan, state, errors)
    adventure_kinds = _adventure_kinds(data.get("adventure_kinds", {}), errors)
    secrets = _secrets(data.get("secrets", []), errors)
    sparks = _sparks(data.get("sparks"), tables, errors)
    climate = data.get("climate")
    if climate is not None and climate not in CLIMATES:
        errors.append(f"climate must be one of {', '.join(CLIMATES)}")
    in_order = data.get("rumors_in_order", False)
    if not isinstance(in_order, bool):
        errors.append("rumors_in_order must be true or false")
    rumor_ids = {r.id for r in rumors}
    ordered = rumor_ids if in_order else {rid for s in starts for rid in s.rumors}
    if late := [r.id for r in rumors if r.told_in is not None and r.id in ordered]:
        errors.append(f"{', '.join(late)}: rumors told in order can't have told_in")
    for chosen in starts:
        if unknown := [rid for rid in chosen.rumors if rid not in rumor_ids]:
            errors.append(f"{chosen.id}: rumors names no rumor {', '.join(unknown)}")
    lore = load_lore(folder, errors)
    atlas = _atlas(folder, data.get("maps", []), [p.id for p in places], errors)
    place_kinds = _place_kinds(folder, data.get("place_kinds", []), places, atlas, errors)
    decks = _decks(folder, data["decks"], errors) if "decks" in data else None
    if errors:
        raise SettingPackError(f"Setting {folder.name!r}", tuple(errors))
    assert name is not None
    return SettingPack(
        folder.name,
        name,
        places,
        start,
        picture,
        personalities,
        tuple(people),
        names,
        starts,
        tuple(" ".join(e.split()) for e in examples),
        show_dots,
        boards,
        folder,
        place_notes,
        background,
        rumors,
        goal,
        gates,
        encounters,
        omens,
        place_maps,
        plan,
        in_order is True,
        threats,
        new_places,
        tables,
        lore,
        place_foes=place_foes,
        waypoints=waypoints,
        sites=sites,
        asks=asks,
        adventure_kinds=adventure_kinds,
        secrets=secrets,
        warnings=_warnings(starts, rumors, plan, waypoints, places, atlas),
        atlas=atlas,
        sparks=sparks,
        place_kinds=place_kinds,
        decks=decks,
        nations=nations,
        climate=climate,
        curse=curse,
        endings=endings,
        side_stories=stories,
    )


def _sparks(raw: object, tables: Mapping[str, Table], errors: list[str]) -> tuple[str, ...] | None:
    """Optional ``[sparks]``: the AI makes up people, rumors, jobs and quests where the pack
    wrote no rumors, from a seed code picks, with ``examples``, named tables it reads for
    range and tone (D-225)."""
    if raw is None:
        return None
    examples = raw.get("examples", []) if isinstance(raw, dict) else None
    if not isinstance(examples, list) or not all(isinstance(t, str) for t in examples):
        errors.append("sparks must be a table with examples, a list of table IDs")
        return None
    if unknown := [t for t in examples if t not in tables]:
        errors.append(f"sparks examples name no table {', '.join(unknown)}")
    return tuple(examples)


def _own_files(folder: Path, key: str, files: object, errors: list[str]) -> dict[Path, str]:
    """The text of the TOML files a pack lists under ``key``, each in the pack folder."""
    if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
        errors.append(f"{key} must be a list of file names")
        return {}
    found = {}
    for name in files:
        path = folder / name
        if Path(name).name != name or not name.endswith(".toml") or path.is_symlink():
            errors.append(f"{key}: {name!r} must be a .toml file inside the pack folder")
            continue
        try:
            found[path] = path.read_text(encoding="utf-8")
        except (OSError, ValueError) as exc:
            errors.append(f"{key}: {name!r}: {exc}")
    return found


def _place_kinds(
    folder: Path,
    files: object,
    places: Sequence[Entity],
    atlas: Atlas | None,
    errors: list[str],
) -> tuple[Kind, ...]:
    """Optional ``place_kinds``: the files that describe the kinds of place code makes fight
    maps of, see :mod:`aigm.core.mapmaker` (D-245)."""
    known = {p.id for p in places} | {str(p.attrs.get("type")) for p in places} | {COAST, *TYPES}
    known |= {
        land.type
        for world in (atlas.maps if atlas else {}).values()
        for land in world.lands.values()
    }
    kinds = []
    for path, text in _own_files(folder, "place_kinds", files, errors).items():
        try:
            kind = _place_kind(path.stem, text)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if unknown := sorted(kind.fits - known):
            errors.append(
                f"place kind {kind.id!r}: fits names no place or land {', '.join(unknown)}"
            )
        kinds.append(kind)
    return tuple(kinds)


@lru_cache(maxsize=32)
def _place_kind(kind_id: str, text: str) -> Kind:
    """A kind from its file's text, kept between page loads: a pack is read afresh for each."""
    return parse_kind(kind_id, tomllib.loads(text))


def _decks(folder: Path, name: object, errors: list[str]) -> Decks | None:
    """Optional ``decks``: the file of the ships' deck plans, see :mod:`aigm.core.decks`."""
    for text in _own_files(folder, "decks", [name], errors).values():
        try:
            return _deck_plans(text)
        except ValueError as exc:
            errors.append(str(exc))
    return None


@lru_cache(maxsize=8)
def _deck_plans(text: str) -> Decks:
    return parse_decks(tomllib.loads(text))


def _atlas(folder: Path, files: object, place_ids: list[str], errors: list[str]) -> Atlas | None:
    """Optional ``maps``: the pack's world map files, each a TOML file in the pack folder
    whose name without ``.toml`` is the map's ID (D-217)."""
    maps = {}
    for path, text in _own_files(folder, "maps", files, errors).items():
        try:
            data = tomllib.loads(text)
        except ValueError as exc:
            errors.append(f"map file {path.name!r}: {exc}")
            continue
        if (world := parse_world_map(path.stem, data, errors)) is not None:
            if "terrain" in data:
                world = _with_terrain(folder, world, data["terrain"], errors)
            maps[world.id] = world
    if not maps:
        return None
    atlas = Atlas(maps)
    check_atlas(atlas, place_ids, errors)
    return atlas


def _with_terrain(folder: Path, world: WorldMap, table: object, errors: list[str]) -> WorldMap:
    """The map with its fine chart (D-238): a file of map characters, one per cell, row by
    row from the north-west, packed with zlib."""
    label = f"map {world.id}"
    if (found := parse_terrain(table, world.lands, label, errors)) is None:
        return world
    name, sizes = found
    path = folder / name
    if Path(name).name != name or path.is_symlink() or not path.is_file():
        errors.append(f"{label}: terrain file {name!r} must be a file inside the pack folder")
        return world
    try:
        about = path.stat()
        terrain = _terrain(path, about.st_mtime_ns, about.st_size, **sizes)
    except (OSError, ValueError, zlib.error) as exc:
        errors.append(f"{label}: terrain file {name!r}: {exc}")
        return world
    return replace(world, terrain=terrain)


@lru_cache(maxsize=2)
def _terrain(
    path: Path, changed: int, size: int, *, width: int, height: int, cell: int, unit: float,
    costs: bytes,
) -> Terrain:  # fmt: skip
    """The chart in a file, kept between page loads: a pack is read afresh for each one.
    ``changed`` and ``size`` are only there so a new file is read again."""
    unpack = zlib.decompressobj()
    cells = unpack.decompress(path.read_bytes(), width * height + 1)
    if len(cells) != width * height:
        raise ValueError(f"needs exactly {width} by {height} cells")
    paid = cells.translate(costs)
    if (at := paid.find(NO_LAND)) >= 0:
        raise ValueError(f"uses a character with no land type: {chr(cells[at])!r}")
    return Terrain(width, height, cell, unit, paid)


def _secrets(rows: object, errors: list[str]) -> tuple[Secret, ...]:
    """Optional ``[[secrets]]``: an ``id`` and a short ``text`` each (D-195). IDs like
    ``s1`` are kept for the secrets the prep step writes."""
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        errors.append("secrets must be a list of tables with id and text")
        return ()
    out: list[Secret] = []
    for index, row in enumerate(rows, 1):
        sid = row.get("id")
        text = _limited(row, "text", f"secret {index} text", SECRET_LIMIT, errors)
        if not isinstance(sid, str) or not re.fullmatch(r"[a-z][a-z0-9_-]*", sid):
            errors.append(f"secret {index}: id must be a lowercase ID")
        elif re.fullmatch(r"s\d+", sid):
            errors.append(f"secret {sid}: IDs like s1 are kept for secrets written in play")
        elif any(s.id == sid for s in out):
            errors.append(f"secret {sid} is listed twice")
        elif text is None:
            errors.append(f"secret {sid} needs text")
        else:
            out.append(Secret(sid, text))
    return tuple(out)


def _warnings(
    starts: Sequence[Start],
    rumors: Sequence[Rumor],
    plan: Plan | None,
    waypoints: dict[str, Waypoint],
    places: Sequence[Entity],
    atlas: Atlas | None,
) -> tuple[str, ...]:
    """Prep checks (D-195): each site a rumor points to has at least ``WAYS_IN`` rumors,
    plan moves or path steps leading there; each start has an opening event; a plan has
    at least ``MIN_PLAN_MOVES`` moves; a region's spot on the picture is where its map puts
    it, or places made in play land in the wrong spot (D-303). Logged, never refused."""
    ways: dict[str, int] = {}
    for rumor in rumors:
        ways[rumor.site] = ways.get(rumor.site, 0) + 1
    for move in plan.moves if plan else ():
        if move.place in ways:
            ways[move.place] += 1
    for place, point in waypoints.items():
        if place in ways:
            ways[place] += 1
        if point.after in ways:
            ways[point.after] += 1
    found = [
        f"site {site} has only {n} way{'s' if n > 1 else ''} in; give it {WAYS_IN} "
        "(rumors, plan moves or path steps)"
        for site, n in sorted(ways.items())
        if n < WAYS_IN
    ]
    found += [f"start {s.id} has no opening event" for s in starts if not s.opening]
    if plan is not None and len(plan.moves) < MIN_PLAN_MOVES:
        found.append(f"the plan has only {len(plan.moves)} moves; give it {MIN_PLAN_MOVES}")
    for world in atlas.maps.values() if atlas and len(atlas.maps) == 1 else ():
        far = 2 * (world.percent((1, 0))[0] - world.percent((0, 0))[0])
        for place in places:
            spot = place_position(place.attrs.get("position"))
            if place.id in world.places and spot and place.scale == "region":
                x, y = world.percent(world.places[place.id])
                if max(abs(spot[0] - x), abs(spot[1] - y)) > far:
                    found.append(
                        f"{place.id} is at {spot[0]}, {spot[1]} on the picture and at {x}, {y} "
                        "by the map file: the picture must show exactly the map's grid"
                    )
    for line in found:
        log.warning("setting pack: %s", line)
    return tuple(found)


def _curse(table: object, plan: Plan | None, state: GameState, errors: list[str]) -> Curse | None:
    """The optional ``[curse]``: its ``region``, ``rises_as`` a foe sheet, ``lifted`` what is
    seen when it ends, ``returns`` people and the places they come back at, and ``ends``: any
    of ``dead`` people, plan ``moves`` and ``tasks`` (D-336)."""
    keys = {"region", "rises_as", "lifted", "returns", "ends"}
    if not isinstance(table, dict) or not table.keys() <= keys:
        errors.append(f"curse must be a table with only {', '.join(sorted(keys))}")
        return None
    start = len(errors)
    region = table.get("region")
    place = state.entities.get(region) if isinstance(region, str) else None
    if place is None or place.kind != "place":
        errors.append("curse region must be a place ID in the pack")
    rises_as = _text(table.get("rises_as"), "curse rises_as", errors)
    lifted = _text(table.get("lifted"), "curse lifted", errors)
    returns = table.get("returns", {})
    if not _placed(returns, state):
        errors.append("curse returns must give people in the pack a place each")
    ends = _ends_on(table.get("ends"), "curse ends", plan, state, errors)
    if len(errors) > start:
        return None
    return Curse(str(region), str(rises_as), str(lifted), returns, ends)


def _endings(
    rows: object, name: str, plan: Plan | None, state: GameState, errors: list[str]
) -> tuple[Ending, ...]:
    """Optional ``[[endings]]`` of the pack's ``[plan]`` or its ``[[side_stories]]``, each a
    ``name``: ``id``, ``text``, what it comes ``on``, and what it changes: who ``dies`` or
    ``goes`` where, ``places`` with their new descriptions, and the ``standing`` of groups
    and people (D-337, D-344)."""
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        errors.append(f"each {name} must be a table in a list")
        return ()
    kinds = {eid: e.kind for eid, e in state.entities.items()}
    out: list[Ending] = []
    for index, row in enumerate(rows, 1):
        label = f"{name} {row.get('id') or index}"
        if unknown := row.keys() - ENDING_KEYS:
            errors.append(f"{label}: unknown fields {', '.join(sorted(unknown))}")
        eid = _text(row.get("id"), f"{label} id", errors)
        if eid in {e.id for e in out}:
            errors.append(f"{label}: {name} IDs must be unique")
        text = _limited(row, "text", f"{label} text", ENDING_LIMIT, errors)
        if "text" not in row:
            errors.append(f"{label} text must be non-empty text")
        on = _ends_on(row.get("on"), f"{label} on", plan, state, errors)
        dies = _ids(row.get("dies", []), f"{label} dies", errors)
        goes, places = row.get("goes", {}), row.get("places", {})
        felt = row.get("standing", {})
        needs = _ids(row.get("needs", []), f"{label} needs", errors)
        for key, people in (("dies", dies), ("needs", needs)):
            if any(kinds.get(who) != "character" for who in people):
                errors.append(f"{label} {key} must name people in the pack")
        if not _placed(goes, state):
            errors.append(f"{label} goes must give people in the pack a place each")
        if not isinstance(places, dict) or any(
            kinds.get(p) != "place"
            or not isinstance(d, str)
            or not 0 < len(d.split()) <= PLACE_LIMIT
            for p, d in places.items()
        ):
            errors.append(
                f"{label} places must give places in the pack a description of at most "
                f"{PLACE_LIMIT} words each"
            )
        if not isinstance(felt, dict) or any(
            kinds.get(who) not in ("character", FACTION) or type(points) is not int
            for who, points in felt.items()
        ):
            errors.append(f"{label} standing must give people or groups in the pack points each")
        if not errors:
            out.append(
                Ending(
                    str(eid),
                    on,
                    " ".join(str(text).split()),
                    dies,
                    tuple(goes.items()),
                    places,
                    felt,
                    needs,
                )
            )
    return tuple(out)


def _ends_on(
    table: object, label: str, plan: Plan | None, state: GameState, errors: list[str]
) -> When:
    """What code waits for: any of ``dead`` people, plan ``moves``, ``tasks``, and people
    ``at`` a place (D-336)."""
    known: dict[str, set[str]] = {
        "dead": {e.id for e in state.entities.values() if e.kind == "character"},
        "moves": {m.id for m in plan.moves} if plan else set(),
        "tasks": {t["id"] for e in state.entities.values() for t in e.attrs.get("tasks") or ()},
    }
    if not isinstance(table, dict) or not table or not table.keys() <= {*known, "at"}:
        errors.append(f"{label} needs at least one of dead, moves, tasks and at")
        return When()
    ids = {k: v for k, v in table.items() if k != "at"}
    for key, value in ids.items():
        if not isinstance(value, list) or not value or not {str(i) for i in value} <= known[key]:
            errors.append(f"{label} {key} must list IDs in the pack")
            return When()
    at = table.get("at", {})
    if not _placed(at, state):
        errors.append(f"{label} at must give people in the pack a place each")
        return When()
    return When(**{key: tuple(value) for key, value in ids.items()}, at=at)


def _placed(table: object, state: GameState) -> bool:
    """Whether a table gives people in the pack a place each."""
    kinds = {eid: e.kind for eid, e in state.entities.items()}
    return isinstance(table, dict) and all(
        kinds.get(who) == "character" and isinstance(at, str) and kinds.get(at) == "place"
        for who, at in table.items()
    )


def _adventure_kinds(table: object, errors: list[str]) -> dict[str, tuple[str, ...]]:
    """Optional ``[adventure_kinds]``: more words for each of the general lists (D-195)."""
    if not isinstance(table, dict):
        errors.append("adventure_kinds must be a table of word lists")
        return {}
    kinds: dict[str, tuple[str, ...]] = {}
    for key, words in table.items():
        if key not in KINDS:
            errors.append(f"adventure_kinds: no list {key!r}; use {', '.join(KINDS)}")
        elif not isinstance(words, list) or not all(
            isinstance(w, str) and 0 < len(w.split()) <= 3 for w in words
        ):
            errors.append(f"adventure_kinds.{key} must be a list of words")
        else:
            kinds[key] = tuple(" ".join(w.split()).lower() for w in words)
    return kinds


def _rows(rows: object, label: str, errors: list[str], hours: bool = False) -> tuple[Row, ...]:
    """Table rows: each a ``text``, an optional whole-number ``weight``, optional
    ``then``, the IDs of tables rolled after it (D-128, D-167), and optional ``treasure``,
    the cards code draws when it comes up (D-186). With ``hours`` a row may say ``when`` it
    can come up (D-335)."""
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        errors.append(f"{label} must be a list of row tables")
        return ()
    out: list[Row] = []
    for index, row in enumerate(rows, 1):
        where = f"{label} row {index}"
        known = {"text", "weight", "then", "treasure"} | ({"when"} if hours else set())
        if unknown := row.keys() - known:
            errors.append(f"{where}: unknown fields {', '.join(sorted(unknown))}")
        if "text" not in row:
            errors.append(f"{where} text must be non-empty text")
        text = _limited(row, "text", f"{where} text", ROW_LIMIT, errors)
        weight = row.get("weight", 1)
        then = _ids(row.get("then", []), f"{where} then", errors)
        treasure = row.get("treasure", 0)
        if type(weight) is not int or weight < 1:
            errors.append(f"{where}: weight must be a whole number of at least 1")
        elif not (type(treasure) is int and 0 <= treasure <= 6):
            errors.append(f"{where}: treasure must be 0 to 6 cards")
        elif text is not None:
            when = _when(row, where, errors)
            out.append(Row(" ".join(text.split()), weight, then, treasure, when))
    return tuple(out)


def _ids(value: object, label: str, errors: list[str]) -> tuple[str, ...]:
    """A list of table IDs."""
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        errors.append(f"{label} must be a list of table IDs")
        return ()
    return tuple(value)


_TABLE_FIELDS = {"id", "rows", "added", "times", "then"}


def _table(raw: dict[str, object], label: str, errors: list[str]) -> Table | None:
    """The rows of one table: the book's ``rows`` then any ``added`` rows, kept apart in the
    pack so new ideas can grow the table (D-167). ``times``: rolled one to that many times."""
    hours = label.startswith("encounters")
    rows = _rows(raw.get("rows", []), label, errors, hours)
    rows += _rows(raw.get("added", []), f"{label} added", errors, hours)
    times = raw.get("times", 1)
    if type(times) is not int or times < 1:
        errors.append(f"{label}: times must be a whole number of at least 1")
        return None
    then = _ids(raw.get("then", []), f"{label} then", errors)
    if not rows:
        errors.append(f"{label}: needs rows")
        return None
    return Table(rows, times, then)


def _tables(raw: object, errors: list[str]) -> dict[str, Table]:
    """Optional ``[[tables]]``: named tables that rows and tables lead on to (D-167)."""
    if not isinstance(raw, list) or not all(isinstance(t, dict) for t in raw):
        errors.append("tables must be a list of tables")
        return {}
    out: dict[str, Table] = {}
    for index, entry in enumerate(raw, 1):
        tid = entry.get("id")
        label = f"tables {tid or index}"
        if unknown := entry.keys() - _TABLE_FIELDS:
            errors.append(f"{label}: unknown fields {', '.join(sorted(unknown))}")
        if not isinstance(tid, str) or not _PLACE_ID.fullmatch(tid):
            errors.append(f"{label}: id must be lowercase letters, digits and _")
        elif tid in out:
            errors.append(f"{label}: two tables with this id")
        elif (table := _table(entry, label, errors)) is not None:
            out[tid] = table
    for tid, table in out.items():
        for row in table.rows:
            for name in (*row.then, *table.then):
                if name not in out:
                    errors.append(f"tables {tid}: then names no table {name!r}")
    if not errors:
        _no_loops(out, errors)
    return out


def _no_loops(tables: dict[str, Table], errors: list[str]) -> None:
    """A table may not lead back to itself, or a roll would never end."""

    def leads(tid: str) -> set[str]:
        table = tables[tid]
        return {*table.then, *(t for row in table.rows for t in row.then)}

    for start in tables:
        seen, todo = set(), list(leads(start))
        while todo:
            tid = todo.pop()
            if tid == start:
                errors.append(f"tables {start}: leads back to itself")
                break
            if tid not in seen:
                seen.add(tid)
                todo += leads(tid)


def _no_stray_treasure(
    starts: Sequence[Table], tables: dict[str, Table], errors: list[str]
) -> None:
    """Only an asked table draws treasure cards (D-186): a ``treasure`` row an encounter
    or a new place could reach would give nothing, so the pack is refused."""
    todo, seen = list(starts), set()
    while todo:
        table = todo.pop()
        if any(row.treasure for row in table.rows):
            errors.append("treasure rows may only be in tables the GM asks for (asks)")
            return
        for tid in {*table.then, *(t for row in table.rows for t in row.then)}:
            if tid not in seen and tid in tables:
                seen.add(tid)
                todo.append(tables[tid])


ASK_LIMIT = 30
"""Words in a table's ``ask``."""


def _asks(
    raw: object, tables: dict[str, Table], state: GameState, errors: list[str]
) -> dict[str, tuple[Asked, ...]]:
    """Optional ``[[asks]]``: a ``region``, a named ``table`` the GM may ask for there,
    ``ask`` (when to ask) and ``on_success`` (rolled only after a success) (D-186)."""
    if not isinstance(raw, list) or not all(isinstance(t, dict) for t in raw):
        errors.append("asks must be a list of tables")
        return {}
    out: dict[str, list[Asked]] = {}
    for index, entry in enumerate(raw, 1):
        region, table = entry.get("region"), entry.get("table")
        where = f"asks {table or index}"
        if unknown := entry.keys() - {"region", "table", "ask", "on_success"}:
            errors.append(f"{where}: unknown fields {', '.join(sorted(unknown))}")
        place = state.entities.get(str(region))
        if place is None or place.kind != "place" or place.scale != "region":
            errors.append(f"{where}: region must name a region in the pack")
            continue
        if not isinstance(table, str) or table not in tables:
            errors.append(f"{where}: table must name one of the pack's tables")
            continue
        ask = _limited(entry, "ask", f"{where} ask", ASK_LIMIT, errors)
        on_success = entry.get("on_success", False)
        if ask is None or not isinstance(on_success, bool):
            errors.append(f"{where}: needs ask text, and on_success true or false")
            continue
        if any(a.table == table for a in out.get(region, [])):
            errors.append(f"{where}: asked twice in one region")
            continue
        out.setdefault(region, []).append(Asked(table, " ".join(ask.split()), on_success))
    return {k: tuple(v) for k, v in out.items()}


def _by_region(
    raw: object, label: str, tables: dict[str, Table], state: GameState, errors: list[str]
) -> dict[str, Table]:
    """Optional ``[[encounters]]`` or ``[[new_places]]``: a ``region`` (a region place ID)
    and its table, either its own ``rows`` (and ``added`` rows, ``times``, ``then``) or a
    named ``table``. An encounter table may be ``always`` used (D-128, D-167)."""
    if not isinstance(raw, list) or not all(isinstance(t, dict) for t in raw):
        errors.append(f"{label} must be a list of tables")
        return {}
    allowed = _TABLE_FIELDS - {"id"} | {"region", "table"}
    if label == "encounters":
        allowed |= {"always"}
    out: dict[str, Table] = {}
    for index, entry in enumerate(raw, 1):
        region = entry.get("region")
        place = state.entities.get(str(region))
        where = f"{label} {region or index}"
        if unknown := entry.keys() - allowed:
            errors.append(f"{where}: unknown fields {', '.join(sorted(unknown))}")
        always = entry.get("always", False)
        if not isinstance(always, bool):
            errors.append(f"{where}: always must be true or false")
        site = label == "encounters"  # a site may have encounters of its own (D-339)
        if place is None or place.kind != "place" or not (site or place.scale == "region"):
            what = "place" if site else "region"
            errors.append(f"{where}: region must name a {what} in the pack")
            continue
        if region in out:
            errors.append(f"{where}: one table per region")
            continue
        if "table" in entry:
            if entry.keys() & (_TABLE_FIELDS - {"id"}):
                errors.append(f"{where}: give either a table or rows, not both")
                continue
            table = tables.get(str(entry["table"]))
            if table is None:
                errors.append(f"{where}: table names no table {entry['table']!r}")
                continue
        else:
            table = _table(entry, where, errors)
            if table is None:
                continue
            if missing := [
                t
                for t in (*table.then, *(t for r in table.rows for t in r.then))
                if t not in tables
            ]:
                errors.append(f"{where}: then names no table {', '.join(missing)}")
                continue
        out[place.id] = replace(table, always=always is True)
    return out


def _goal(table: object, state: GameState, errors: list[str]) -> Goal | None:
    """Optional ``[goal]``: the piece's item name, how many pieces, the sites that may hold
    one and how many the party starts with (D-127)."""
    if table is None:
        return None
    if not isinstance(table, dict):
        errors.append("goal must be a table")
        return None
    unknown = table.keys() - {"item", "pieces", "sites", "given"}
    if unknown:
        errors.append(f"goal: unknown fields {', '.join(sorted(unknown))}")
    item = _text(table.get("item"), "goal item", errors)
    pieces, given, sites = table.get("pieces"), table.get("given", 0), table.get("sites")
    if type(pieces) is not int or pieces < 1:
        errors.append("goal pieces must be a whole number of at least 1")
        return None
    if type(given) is not int or not 0 <= given <= pieces:
        errors.append("goal given must be a whole number from 0 to the number of pieces")
        return None
    if (
        not isinstance(sites, list)
        or len(set(map(str, sites))) != len(sites)
        or any(getattr(state.entities.get(str(s)), "kind", None) != "place" for s in sites)
    ):
        errors.append("goal sites must list different places in the pack")
        return None
    if len(sites) < pieces - given:
        errors.append("goal needs at least one site for each piece not given")
        return None
    if item is not None and len(item.split()) > NAME_LIMIT:
        errors.append(f"goal item must be at most {NAME_LIMIT} words, like any item name")
        return None
    return Goal(" ".join(item.split()), pieces, tuple(sites), given) if item is not None else None


ENDING_LIMIT = 60
ENDING_KEYS = {"id", "on", "text", "needs", "dies", "goes", "places", "standing"}
"""Words in how an adventure ended (D-337)."""
MOVE_KEYS = {"id", "day", "place", "what", "trace", "final", "needs", "after", "dies", "goes"}
PLAN_LIMITS = {"who": 60, "what": 40, "trace": 40, "text": 40}
"""Words in each text of a hidden plan (D-144)."""


def _plan(table: object, state: GameState, errors: list[str]) -> Plan | None:
    """Optional ``[plan]``: ``who`` wants what and why, the ``foe`` behind it if a pack
    person is, ``[[plan.moves]]`` (id, day, place, what, trace, ``final`` on the last, and
    who ``needs``, ``dies`` and ``goes`` name, D-332) and ``[[plan.clues]]`` (place, text)."""
    if not isinstance(table, dict) or set(table) - {"who", "foe", "moves", "clues"}:
        errors.append("plan needs who, moves and optional foe and clues")
        return None
    start = len(errors)

    def text(row: dict[str, object], key: str, label: str) -> str:
        value = _text(row.get(key), f"{label} {key}", errors)
        if value is not None and len(value.split()) > PLAN_LIMITS[key]:
            errors.append(f"{label} {key} must be at most {PLAN_LIMITS[key]} words")
        return " ".join((value or "").split())

    def place(row: dict[str, object], label: str) -> str:
        pid = row.get("place")
        entity = state.entities.get(pid) if isinstance(pid, str) else None
        if entity is None or entity.kind != "place":
            errors.append(f"{label}: place must be a place ID in the pack")
        return str(pid)

    def people(value: object, label: str) -> tuple[str, ...]:
        """Pack person IDs; no value is nobody."""
        ids = value if isinstance(value, list) else [value] if value is not None else []
        folk = {e.id for e in state.entities.values() if e.kind == "character"}
        found = tuple(e for e in ids if isinstance(e, str) and e in folk)
        if len(found) != len(ids):
            errors.append(f"{label} must name people in the pack")
        return found

    who = text(table, "who", "plan")
    foe = next(iter(people(table.get("foe"), "plan foe")), None)
    moves: list[Move] = []
    rows = table.get("moves")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        errors.append("plan needs a list of [[plan.moves]]")
        rows = []
    for index, row in enumerate(rows, 1):
        label = f"plan move {row.get('id') or index}"
        mid, day, final = row.get("id"), row.get("day"), row.get("final", False)
        if unknown := set(row) - MOVE_KEYS:
            errors.append(f"{label}: unknown fields {', '.join(sorted(unknown))}")
        if not isinstance(mid, str) or not _PLACE_ID.fullmatch(mid) or mid in {m.id for m in moves}:
            errors.append(f"{label}: needs a unique lowercase id")
        if type(day) is not int or day < 1:
            errors.append(f"{label}: day must be a whole number from 1")
        if not isinstance(final, bool):
            errors.append(f"{label}: final must be true or false")
        after = row.get("after")
        days = {m.id: m.day for m in moves}
        first = days.get(after) if isinstance(after, str) else None
        if after is not None and (first is None or type(day) is int and day < first):
            errors.append(f"{label}: after must name a move listed before it, on no later day")
        goes = row.get("goes", {})
        if not isinstance(goes, dict):
            errors.append(f"{label}: goes must be a table of people and places")
            goes = {}
        moves.append(
            Move(
                str(mid),
                day if type(day) is int else 0,
                place(row, label),
                text(row, "what", label),
                text(row, "trace", label),
                final is True,
                people(row.get("needs"), f"{label} needs"),
                after if isinstance(after, str) else None,
                people(row.get("dies"), f"{label} dies"),
                tuple(
                    (eid, place({"place": pid}, f"{label} goes"))
                    for eid, pid in goes.items()
                    if people(eid, f"{label} goes")
                ),
            )
        )
    finals = [m for m in moves if m.final]
    if len(finals) > 1 or (finals and any(m.day > finals[0].day for m in moves)):
        errors.append("plan: at most one final move, on the last day")
    clues = []
    rows = table.get("clues", [])
    for index, row in enumerate(rows if isinstance(rows, list) else [None], 1):
        if not isinstance(row, dict):
            errors.append("plan clues must be a list of tables with place and text")
            continue
        clues.append(
            Clue(place(row, f"plan clue {index}"), text(row, "text", f"plan clue {index}"))
        )
    return Plan(who, tuple(moves), tuple(clues), foe=foe) if len(errors) == start else None


def _rumors(rows: object, state: GameState, errors: list[str]) -> tuple[Rumor, ...]:
    """Optional ``[[rumors]]``: id, text and the site (a place ID) it points to (D-127)."""
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        errors.append("rumors must be a list of rumor tables")
        return ()
    rumors: list[Rumor] = []
    for index, row in enumerate(rows, 1):
        label = str(row.get("id") or f"rumor {index}")
        unknown = row.keys() - {"id", "text", "site", "told_in"}
        if unknown:
            errors.append(f"{label}: unknown fields {', '.join(sorted(unknown))}")
        rumor_id = _text(row.get("id"), f"{label} id", errors)
        text = _limited(row, "text", f"{label} text", RUMOR_LIMIT, errors)
        if "text" not in row:
            errors.append(f"{label} text must be non-empty text")
        site = row.get("site")
        if getattr(state.entities.get(str(site)), "kind", None) != "place":
            errors.append(f"{label}: site must name a place in the pack")
        told_in = row.get("told_in")
        known = state.entities.get(told_in) if isinstance(told_in, str) else None
        if "told_in" in row and (known is None or known.kind != "place"):
            errors.append(f"{label}: told_in must name a place in the pack")
        if rumor_id is not None and any(r.id == rumor_id for r in rumors):
            errors.append(f"{label}: rumor IDs must be unique")
        elif rumor_id is not None and text is not None and isinstance(site, str):
            rumors.append(Rumor(rumor_id, " ".join(text.split()), site, told_in))
    return tuple(rumors)


def _boards(folder: Path, rows: object, state: GameState, errors: list[str]) -> tuple[Board, ...]:
    """Optional ``[[boards]]``: id, name, place or environment, grid, tags, picture and the
    optional parts :mod:`aigm.core.board` describes."""
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        errors.append("boards must be a list of board tables")
        return ()
    boards: list[Board] = []
    for index, row in enumerate(rows, 1):
        label = str(row.get("id") or f"board {index}")
        known = {"id", "name", "place", "environment", "grid", "tags", "picture", *MAP_FIELDS}
        unknown = row.keys() - known
        if unknown:
            errors.append(f"{label}: unknown fields {', '.join(sorted(unknown))}")
        board_id = _text(row.get("id"), f"{label} id", errors)
        name = _text(row.get("name"), f"{label} name", errors)
        place = row.get("place")
        if place is not None and getattr(state.entities.get(str(place)), "kind", None) != "place":
            errors.append(f"{label}: place must name a place in the pack")
        if board_id is not None and board_id in {b.id for b in boards}:
            errors.append(f"{label}: two boards share this id")
        grid, tags, environment = row.get("grid"), row.get("tags", {}), row.get("environment")
        if not isinstance(grid, str) or not isinstance(tags, dict):
            errors.append(f"{label}: grid must be text and tags a table")
            continue
        try:
            picture = _picture(folder, row.get("picture"))
        except (OSError, ValueError) as exc:
            errors.append(f"{label}: {exc}")
            continue
        if board_id is None or name is None:
            continue
        try:
            boards.append(
                parse_board(
                    board_id,
                    name,
                    grid,
                    tags,
                    str(place) if place is not None else None,
                    environment if isinstance(environment, str) or environment is None else "",
                    picture.name if picture is not None else None,
                    **{key: row[key] for key in MAP_FIELDS if key in row},
                )
            )
        except BoardError as exc:
            errors.append(str(exc))
    return tuple(boards)


def _starts(rows: object, state: GameState, errors: list[str]) -> tuple[Start, ...]:
    """Optional ``[[starts]]``: id, title, situation, place, people, pace, foes (#233, D-129),
    ``solo`` (D-156), and its own story: ``background``, ``rumors`` and ``goal`` (D-161)."""
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        errors.append("starts must be a list of start tables")
        return ()
    starts: list[Start] = []
    for index, row in enumerate(rows, 1):
        label = str(row.get("id") or f"start {index}")
        keys = {"id", "title", "situation", "place", "people", "pace", "foes", "solo"}
        keys |= {"background", "rumors", "goal", "opening", "ship"}
        unknown = row.keys() - keys
        if unknown:
            errors.append(f"{label}: unknown fields {', '.join(sorted(unknown))}")
        texts = {k: _text(row.get(k), f"{label} {k}", errors) for k in ("id", "title", "situation")}
        place = state.entities.get(str(row.get("place")))
        if place is None or place.kind != "place":
            errors.append(f"{label}: place must name a place in the pack")
        people = row.get("people", [])
        if not isinstance(people, list) or any(
            not isinstance(p, str) or getattr(state.entities.get(p), "kind", None) != "character"
            for p in people
        ):
            errors.append(f"{label}: people must list people in the pack")
            people = []
        if row.get("pace") not in PACES:
            errors.append(f"{label}: pace must be one of {', '.join(PACES)}")
        foes = _start_foes(row.get("foes", []), label, errors)
        if any(foe.when for foe in foes):
            errors.append(f"{label}: a start's foes take no when")
        solo = row.get("solo", False)
        if not isinstance(solo, bool):
            errors.append(f"{label}: solo must be true or false")
        if any(s.id == texts["id"] for s in starts):
            errors.append(f"{label}: start IDs must be unique")
        background = _limited(row, "background", f"{label} background", BACKGROUND_LIMIT, errors)
        rumors = row.get("rumors", [])
        if not isinstance(rumors, list) or not all(isinstance(r, str) for r in rumors):
            errors.append(f"{label}: rumors must list rumor IDs")
            rumors = []
        elif len(set(rumors)) != len(rumors):
            errors.append(f"{label}: rumors must not repeat")
        goal = row.get("goal", True)
        if not isinstance(goal, bool):
            errors.append(f"{label}: goal must be true or false")
        opening = _limited(row, "opening", f"{label} opening", OPENING_LIMIT, errors)
        ship = state.entities.get(str(row["ship"])) if "ship" in row else None
        if "ship" in row and (ship is None or "ship" not in ship.attrs):
            errors.append(f"{label}: ship must name a place in the pack with a ship type")
        if None not in texts.values() and place is not None and row.get("pace") in PACES:
            starts.append(
                Start(
                    texts["id"],
                    texts["title"],
                    texts["situation"],
                    place.id,
                    tuple(people),
                    row["pace"],
                    foes,
                    solo is True,
                    background,
                    tuple(rumors),
                    goal is not False,
                    opening,
                    ship.id if ship is not None else None,
                )
            )
    return tuple(starts)


def start_foes(start: Start, party_size: int) -> list[Entity]:
    """The characters a start's foes are, present when play begins (D-129)."""
    return foe_entities(f"{start.id}_foe", start.foes, party_size)


def foe_entities(prefix: str, foes: Sequence[StartFoe], party_size: int) -> list[Entity]:
    """The characters ``foes`` are, with IDs ``<prefix>_1`` and on (D-129, D-180).

    Each keeps its foe kind under :data:`START_FOE`, so the first fight gives it the rules
    pack's sheet. Several of one kind are numbered.
    """
    made: list[Entity] = []
    for foe in foes:
        count = party_size if foe.count == PARTY else int(foe.count)
        for n in range(1, count + 1):
            name = f"{foe.name} {n}" if count > 1 else foe.name
            made.append(
                Entity(
                    f"{prefix}_{len(made) + 1}",
                    "character",
                    {
                        "name": name,
                        START_FOE: foe.kind,
                        **({START_DISTANCE: foe.distance} if foe.distance else {}),
                        **({FOE_PURPOSE: foe.purpose} if foe.purpose else {}),
                        **({FOE_BREAKS: foe.breaks} if foe.breaks else {}),
                        **({FOE_AIM: foe.aim} if foe.aim else {}),
                        **({FOE_WHEN: foe.when} if foe.when else {}),
                        **({START_JOINS: foe.joins} if foe.joins > 1 else {}),
                    },
                )
            )
    return made


PURPOSE_WORDS = 20
JOINS_MAX = 5
"""The latest round a hidden start foe may join a fight in (D-208)."""


def _start_foes(rows: object, label: str, errors: list[str]) -> tuple[StartFoe, ...]:
    """A start's ``foes``: each a ``kind``, a ``count``, an optional ``name`` (D-129), an
    optional ``distance`` in meters (issue #620), an optional ``purpose`` and ``breaks``
    (D-198), an optional ``aim`` (D-310), and an optional ``joins``: the round a hidden foe
    joins the fight in (D-208).

    The kind is the rules pack's; the ruleset checks it when the fight begins.
    """
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        errors.append(f"{label}: foes must be a list of tables")
        return ()
    foes: list[StartFoe] = []
    for row in rows:
        known = {"kind", "count", "name", "distance", "purpose", "breaks", "aim", "joins", "when"}
        if row.keys() - known:
            errors.append(f"{label}: a foe has unknown fields")
            continue
        kind = _text(row.get("kind"), f"{label} foe kind", errors)
        count = row.get("count", 1)
        if count != PARTY and not (type(count) is int and 1 <= count <= 12):
            errors.append(f"{label}: foe count must be 1 to 12 or {PARTY!r}")
            continue
        name = row.get("name") or (kind or "").replace("-", " ").replace("_", " ").capitalize()
        name = _text(name, f"{label} foe name", errors)
        distance = row.get("distance", 0)
        if not (type(distance) is int and 0 <= distance <= FOE_DISTANCE_MAX):
            errors.append(f"{label}: foe distance must be 0 to {FOE_DISTANCE_MAX} meters")
            continue
        purpose, breaks = row.get("purpose", ""), row.get("breaks", "")
        if not isinstance(purpose, str) or len(purpose.split()) > PURPOSE_WORDS:
            errors.append(f"{label}: a foe's purpose is one line of at most {PURPOSE_WORDS} words")
            continue
        if breaks not in ("", *BREAK_POINTS):
            errors.append(f"{label}: a foe breaks at one of {', '.join(BREAK_POINTS)}")
            continue
        aim = row.get("aim", "")
        if aim not in ("", *FOE_AIMS):
            errors.append(f"{label}: a foe's aim is one of {', '.join(FOE_AIMS)}")
            continue
        joins = row.get("joins", 1)
        if not (type(joins) is int and 1 <= joins <= JOINS_MAX):
            errors.append(f"{label}: a foe joins the fight in round 1 to {JOINS_MAX}")
            continue
        when = _when(row, f"{label}: a foe", errors)
        if kind is not None and name is not None:
            purpose = " ".join(purpose.split())
            foes.append(StartFoe(kind, count, name, distance, purpose, breaks, aim, joins, when))
    return tuple(foes)


def _when(row: Mapping[str, object], label: str, errors: list[str]) -> str:
    """An optional ``when``: there only by day or by night (D-335)."""
    when = row.get("when", "")
    if when not in ("", *DAY_OR_NIGHT):
        errors.append(f"{label}'s when is one of {', '.join(DAY_OR_NIGHT)}")
        return ""
    return str(when)


def _names(table: object, errors: list[str]) -> dict[str, tuple[str, ...]]:
    """Optional ``[rarer_names]``: an overused first name = a list of replacements (#232)."""
    ok = isinstance(table, dict) and all(
        isinstance(v, list) and v and all(isinstance(n, str) and n.strip() for n in v)
        for v in table.values()
    )
    if not ok:
        errors.append("rarer_names must map each name to a list of replacement names")
        return {}
    return {k: tuple(v) for k, v in table.items()}


def _own_fields(
    row: Mapping[str, object],
    own: Mapping[str, Callable[[object], tuple[object, str | None]]],
    attrs: dict[str, object],
    label: str,
    errors: list[str],
) -> None:
    """The fields only one game reads, checked by that game (D-383)."""
    for key, check in own.items():
        if key in row:
            attrs[key], why = check(row[key])
            if why:
                errors.append(f"{label}: {why}")


def _person(
    index: int, row: dict[str, object], state: GameState, errors: list[str]
) -> Entity | None:
    """A person who usually is at a place, with the two texts of D-032 and a ``home``."""
    person_id = _text(row.get("id"), "person ID", errors)
    if person_id is not None and (_PLACE_ID.fullmatch(person_id) is None or person_id == "player"):
        errors.append(f"invalid person ID {person_id!r}")
        person_id = None
    label = person_id or f"person {index}"
    own = registry.pack_fields("person")
    unknown = row.keys() - {
        "id",
        "name",
        "label",
        "description",
        "notes",
        "home",
        FIGHTS_AS,
        *own,
    }
    if unknown:
        errors.append(f"{label}: unknown fields {', '.join(sorted(unknown))}")
    attrs: dict[str, object] = {"name": _text(row.get("name"), f"{label} name", errors)}
    for key, limit in (("label", None), ("description", 100), ("notes", 200)):
        if key in row:
            text = _text(row[key], f"{label} {key}", errors)
            if text is not None and limit is not None and len(text.split()) > limit:
                errors.append(f"{label}: {key} must be at most {limit} words")
            attrs[key] = text
    if FIGHTS_AS in row:  # the ruleset checks the kind when they fight, as with a start's foe
        attrs[FIGHTS_AS] = _text(row[FIGHTS_AS], f"{label} {FIGHTS_AS}", errors)
    _own_fields(row, own, attrs, label, errors)
    home = _text(row.get("home"), f"{label} home", errors)
    place = state.entities.get(home or "")
    if home is not None and (place is None or place.kind != "place"):
        errors.append(f"{label}: home must name a place in the pack, got {home!r}")
    attrs["home"] = home
    return Entity(person_id, "character", attrs) if person_id is not None else None


def _nations(rows: object, state: GameState, errors: list[str]) -> tuple[Entity, ...]:
    """Optional ``[[nations]]``: the powers of the setting, with the places each holds (D-256)."""
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        errors.append("nations must be a list of nation tables")
        return ()
    out: list[Entity] = []
    ids = {row.get("id") for row in rows if isinstance(row.get("id"), str)}
    held: set[str] = set()
    for index, row in enumerate(rows, 1):
        nid = _text(row.get("id"), f"nation {index} ID", errors)
        label = nid or f"nation {index}"
        if nid is not None and _PLACE_ID.fullmatch(nid) is None:
            errors.append(f"invalid nation ID {nid!r}")
        known = {"id", "name", ADJECTIVE, PORTS, RIVALS, "description", "goal"}
        if unknown := row.keys() - known:
            errors.append(f"{label}: unknown fields {', '.join(sorted(unknown))}")
        ports = _ids(row.get(PORTS, []), f"{label} ports", errors)
        rivals = _ids(row.get(RIVALS, []), f"{label} rivals", errors)
        for pid in ports:
            place = state.entities.get(pid)
            if place is None or place.kind != "place" or pid in held:
                errors.append(f"{label}: {pid!r} is not a place that only this nation holds")
            held.add(pid)
        if nid in rivals or set(rivals) - ids:
            errors.append(f"{label}: rivals must name other nations")
        attrs: JSON = {
            "name": _text(row.get("name"), f"{label} name", errors),
            ADJECTIVE: _text(row.get(ADJECTIVE), f"{label} adjective", errors),
            PORTS: list(ports),
            RIVALS: list(rivals),
            "members": [],
            STANDING: {"score": 0},
        }
        for key, limit in (("description", FACTION_LIMIT), ("goal", GOAL_LIMIT)):
            if (text := _limited(row, key, f"{label} {key}", limit, errors)) is not None:
                attrs[key] = text
        if nid is None:
            continue
        nation = Entity(nid, FACTION, attrs)
        try:
            state.add(nation)
        except ValueError as exc:
            errors.append(str(exc))
        else:
            out.append(nation)
    return tuple(out)


def _personalities(rows: object, errors: list[str]) -> dict[str, tuple[Personality, ...]] | None:
    """Optional ``[[personalities]]``: name, wants, wins_over and a rarity (D-068)."""
    if rows is None:
        return None
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        errors.append("personalities must be a list of tables")
        return None
    tiers: dict[str, list[Personality]] = {}
    for index, row in enumerate(rows, 1):
        texts = [_text(row.get(k), f"personality {index} {k}", errors) for k in Personality.KEYS]
        rarity = row.get("rarity")
        if rarity not in PERSONALITIES:
            errors.append(f"personality {index} rarity must be one of {', '.join(PERSONALITIES)}")
        elif all(texts):
            tiers.setdefault(rarity, []).append(Personality(*texts))  # type: ignore[arg-type]
    return {tier: tuple(types) for tier, types in tiers.items()}


def _picture(folder: Path, value: object) -> Path | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("picture must be non-empty text")
    name = value.strip()
    if Path(name).name != name or name in (".", "..") or "\\" in name:
        raise ValueError("picture must be a filename inside the pack folder")
    path = folder / name
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"picture file {name!r} is missing or is not a regular file")
    with path.open("rb") as file:
        if picture_media_type(path, file.read(12)) is None:
            raise ValueError(f"picture file {name!r} must be a PNG, JPEG, GIF, or WebP image")
    return path


def place_position(value: object) -> tuple[float, float] | None:
    if (
        isinstance(value, dict)
        and value.keys() == {"x", "y"}
        and all(type(point) in (int, float) and 0 <= point <= 100 for point in value.values())
    ):
        return value["x"], value["y"]
    return None


def _place(index: int, row: dict[str, object], errors: list[str]) -> Entity | None:
    place_id = _text(row.get("id"), "place ID", errors)
    if place_id is not None and (_PLACE_ID.fullmatch(place_id) is None or place_id == "player"):
        errors.append(f"invalid place ID {place_id!r}")
        place_id = None
    label = place_id or f"place {index}"
    name = _text(row.get("name"), f"{label} name", errors)
    scale = row.get("scale")
    if scale not in PLACE_SCALES:
        errors.append(f"{label}: invalid scale {scale!r}")
    # Keep a valid ID in the lookup even when its own fields fail validation.
    description = _text(row.get("description"), f"{label} description", errors)
    if description is not None and len(description.split()) > 60:
        errors.append(f"{label}: description must be at most 60 words")
    attrs = {"name": name, "scale": scale, "description": description}
    if "inside" in row:
        inside = _text(row["inside"], f"{label} inside", errors)
        if inside is not None:
            attrs["inside"] = inside
    if "position" in row:
        position = row["position"]
        if place_position(position) is None:
            errors.append(f"{label}: position needs x and y percentages from 0 to 100")
        else:
            attrs["position"] = position
    if SIZE_MILES in row:  # its map is to scale, so walks on it take time (D-335)
        size = row[SIZE_MILES]
        if not (
            isinstance(size, list)
            and len(size) == 2
            and all(type(n) in (int, float) and n > 0 for n in size)
            and "map" in row
        ):
            errors.append(f"{label}: {SIZE_MILES} needs a map and its miles across and down")
        else:
            attrs[SIZE_MILES] = size
    if BY_BOAT in row:
        if not isinstance(row[BY_BOAT], bool):
            errors.append(f"{label}: {BY_BOAT} must be true or false")
        attrs[BY_BOAT] = row[BY_BOAT]
    if "hidden" in row:  # off the player's map until they hear of it (D-345)
        if not isinstance(row["hidden"], bool):
            errors.append(f"{label}: hidden must be true or false")
        elif row["hidden"]:
            attrs[UNHEARD] = True
    if "kin" in row:  # who lives here, weighting the ruleset's kin for new people (D-068)
        kin = row["kin"]
        if (
            not isinstance(kin, dict)
            or not kin
            or not all(isinstance(k, str) and type(w) is int and w >= 0 for k, w in kin.items())
        ):
            errors.append(f"{label}: kin needs whole-number weights of 0 or more by kin name")
        else:
            attrs["kin"] = dict(kin)
    if "items" in row:  # what lies here from the start, kept by code (D-087, issue #569)
        if (items := _amounts(row["items"], f"{label}: items", errors)) is not None:
            attrs["items"] = items
    if "law" in row:  # who keeps the law here, or "none" (D-143)
        law = _text(row["law"], f"{label} law", errors)
        if law is not None and len(law.split()) > LAW_LIMIT:
            errors.append(f"{label}: law must be at most {LAW_LIMIT} words")
        elif law is not None:
            attrs["law"] = " ".join(law.split())
    if market.MARKET in row:  # what is cheap and dear in this port (D-352)
        if why := market.problem(row[market.MARKET]):
            errors.append(f"{label}: {why}")
        else:
            attrs[market.MARKET] = row[market.MARKET]
    if "tasks" in row:  # hard tasks with steps, counted by code (D-145)
        tasks = _tasks(row["tasks"], label, errors)
        if tasks:
            attrs["tasks"] = tasks
    _own_fields(row, registry.pack_fields("place"), attrs, label, errors)
    if "treasure" in row:  # cards drawn from the rules pack's deck on first entry (D-134)
        if type(row["treasure"]) is not int or not 1 <= row["treasure"] <= 10:
            errors.append(f"{label}: treasure needs a whole number of cards from 1 to 10")
        else:
            attrs["treasure"] = row["treasure"]
    if "ship" in row:  # its type in the rules pack, which gives its numbers (D-123)
        ship = row["ship"] if isinstance(row["ship"], dict) else {"type": row["ship"]}
        if _text(ship.get("type"), f"{label} ship type", errors) is not None:
            attrs["ship"] = dict(ship)
    if "specials" in row:  # named treasures placed by hand, checked by the rules (D-138)
        specials = _specials(row["specials"], label, errors)
        if specials:
            attrs["specials"] = specials
    return Entity(place_id, "place", attrs) if place_id is not None else None


SPECIAL_KEYS = ("name", "history", "category", "item", "effect", "spell", "skill", "points_to")
CARD = "card"
"""A hand-placed treasure given only as a rules-pack card's ID (issue #623)."""


def _specials(value: object, label: str, errors: list[str]) -> list[dict[str, str]]:
    """A place's hand-placed treasures: each a name, a one-line history and a category,
    with the item, effect and what they need. The rules check them when they are laid."""
    if not isinstance(value, list) or not 1 <= len(value) <= 10:
        errors.append(f"{label}: specials needs a list of 1 to 10 treasures")
        return []
    rows = []
    for i, row in enumerate(value):
        where = f"{label} specials[{i}]"
        if isinstance(row, dict) and CARD in row:  # a card from the rules pack, by its ID
            card = _text(row[CARD], f"{where} card", errors)
            if set(row) != {CARD}:
                errors.append(f"{where}: a card treasure names only its card")
            elif card is not None:
                rows.append({CARD: card.strip()})
            continue
        if not isinstance(row, dict) or set(row) - set(SPECIAL_KEYS):
            errors.append(f"{where}: a treasure has only {', '.join(SPECIAL_KEYS)}")
            continue
        texts = {k: _text(v, f"{where} {k}", errors) for k, v in row.items()}
        if any(v is None for v in texts.values()):
            continue
        if not all(texts.get(k) for k in ("name", "history", "category", "item", "effect")):
            errors.append(f"{where}: needs name, history, category, item and effect")
        elif len(texts["name"].split()) > 6 or len(texts["history"].split()) > 30:
            errors.append(f"{where}: a name of up to 6 words and a history of up to 30")
        else:
            rows.append({k: " ".join(v.split()) for k, v in texts.items() if v})
    return rows


def _amounts(value: object, label: str, errors: list[str]) -> JSON | None:
    """Item names with how many of each; dice are kept until a campaign begins (D-338)."""
    counts = {k: amount(n) for k, n in value.items()} if isinstance(value, dict) else {}
    if not isinstance(value, dict) or not all(str(k).strip() and n for k, n in counts.items()):
        errors.append(
            f"{label} needs a whole-number count of 1 or more, or dice like 3d6 x 100, by item name"
        )
        return None
    if long := [k for k in counts if len(k.split()) > NAME_LIMIT]:  # nobody could pick it up
        errors.append(f"{label}: {long[0]!r} must be at most {NAME_LIMIT} words")
        return None
    return {" ".join(k.split()): n for k, n in counts.items()}


def _tasks(value: object, label: str, errors: list[str]) -> list[JSON]:
    """A place's hard tasks: id, name, roll, successes, and optional failures, time, points,
    item, done, failed, a ``key`` that does it at once and what it ``opens`` (D-338). The
    rules check the roll and the costs when a try is made."""
    if not isinstance(value, list) or not 1 <= len(value) <= 5:
        errors.append(f"{label}: tasks needs a list of 1 to 5 tasks")
        return []
    rows: list[JSON] = []
    for i, row in enumerate(value):
        where = f"{label} tasks[{i}]"
        if not isinstance(row, dict) or set(row) - set(TASK_KEYS):
            errors.append(f"{where}: a task has only {', '.join(TASK_KEYS)}")
            continue
        texts = {
            k: _text(row.get(k), f"{where} {k}", errors) for k in ("id", "name", "roll", "done")
        }
        failed = row.get("failed")
        whole = {k: row.get(k) for k in ("successes", "failures") if k in row}
        time, points, item = row.get("time"), row.get("points"), row.get("item")
        key = row.get("key")
        opens = _amounts(row["opens"], f"{where}: opens", errors) if "opens" in row else None
        if any(v is None for v in texts.values()):
            continue
        if any(type(n) is not int or not 1 <= n <= 20 for n in whole.values()) or (
            "successes" not in whole
        ):
            errors.append(f"{where}: successes (and failures) are whole numbers from 1 to 20")
        elif time is not None and not (
            isinstance(time, dict)
            and set(time) == {"amount", "unit"}
            and type(time["amount"]) is int
            and time["amount"] >= 1
            and isinstance(time["unit"], str)
        ):
            errors.append(f"{where}: time needs a whole amount and a clock unit's name")
        elif points is not None and not (
            isinstance(points, dict)
            and points
            and all(isinstance(k, str) and type(n) is int and n >= 1 for k, n in points.items())
        ):
            errors.append(f"{where}: points needs whole amounts of 1 or more by name, such as hp")
        elif item is not None and not (isinstance(item, str) and item.strip()):
            errors.append(f"{where}: item must be an item's name")
        elif key is not None and not (isinstance(key, str) and key.strip()):
            errors.append(f"{where}: key must be an item's name")
        elif failed is not None and not (isinstance(failed, str) and failed.strip()):
            errors.append(f"{where}: failed must be text")
        elif "blocks" in row and not isinstance(row["blocks"], bool):
            errors.append(f"{where}: blocks must be true or false")
        elif "trap" in row and _task_trap(row["trap"]) is None:
            errors.append(
                f"{where}: trap needs a skill and damage dice like 2d6, or a severity table"
            )
        elif any(t["id"] == texts["id"] for t in rows):
            errors.append(f"{where}: task IDs must be unique at a place")
        else:
            task: JSON = {k: " ".join(v.split()) for k, v in texts.items() if v}
            task.update(whole)
            extras = {"time": time, "points": points, "item": item, "key": key, "opens": opens}
            task.update({k: v for k, v in extras.items() if v is not None})
            if failed is not None:
                task["failed"] = " ".join(failed.split())
            if row.get("blocks") is True:
                task["blocks"] = True
            if "trap" in row:
                task["trap"] = _task_trap(row["trap"])
            rows.append(task)
    return rows


def _task_trap(value: object) -> JSON | None:
    """A task's trap (D-183): the roll to avoid it and its damage, kept as [count, sides]
    like a treasure's trap; ``None`` when it isn't one. The damage may instead be a severity
    table (D-185): rows of ``up_to``, ``name`` and ``dice``, rolled on a die as big as the
    last row's ``up_to``, kept as ``severity`` rows of [up_to, name, [count, sides]]."""
    if not isinstance(value, dict) or set(value) != {"skill", "damage"}:
        return None
    skill, damage = value["skill"], value["damage"]
    if not isinstance(skill, str) or not skill.strip():
        return None
    if not isinstance(damage, list):
        dice = _dice(damage)
        return None if dice is None else {"skill": skill.strip(), "damage": dice}
    rows, last = [], 0
    for row in damage:
        if not isinstance(row, dict) or set(row) != {"up_to", "name", "dice"}:
            return None
        up_to, name, dice = row["up_to"], row["name"], _dice(row["dice"])
        if type(up_to) is not int or up_to <= last or dice is None:
            return None
        if not isinstance(name, str) or not name.strip():
            return None
        rows.append([up_to, name.strip(), dice])
        last = up_to
    return {"skill": skill.strip(), "severity": rows} if rows else None


def _dice(value: object) -> list[int] | None:
    """Dice like 2d6 as [count, sides]."""
    m = re.fullmatch(r"\s*([1-9]\d?)d([1-9]\d?)\s*", value) if isinstance(value, str) else None
    return None if m is None else [int(m[1]), int(m[2])]


TASK_KEYS = (
    "id",
    "name",
    "roll",
    "successes",
    "failures",
    "time",
    "points",
    "item",
    "done",
    "failed",
    "blocks",
    "trap",
    "key",
    "opens",
)
LAW_LIMIT = 12
"""Words in who keeps a place's law, such as "the town watch" (D-143)."""
PLACE_NOTES_LIMIT = 200
"""Words in a place's hidden notes, as for a person's (D-032, D-127)."""
BACKGROUND_LIMIT = 300
"""Words in the hidden campaign background (D-127)."""


THREAT_LIMIT = 30
"""Words in each text of a place's threat (D-160)."""


def _threat(table: object, place: str, errors: list[str]) -> Threat | None:
    """A place's threat: what the danger is and what happens when it strikes."""
    if not isinstance(table, dict) or table.keys() != {"text", "strikes"}:
        errors.append(f"{place} threat needs text and strikes, and nothing else")
        return None
    text = _limited(table, "text", f"{place} threat text", THREAT_LIMIT, errors)
    strikes = _limited(table, "strikes", f"{place} threat strikes", THREAT_LIMIT, errors)
    return Threat(text, strikes) if text and strikes else None


ROOM_GAP = (17, 10)
"""How far apart two rooms of a site are drawn at least, in percent across and down."""


def _ways(site: str, raw: object, state: GameState, errors: list[str]) -> tuple[Way, ...]:
    """A site's ``ways``: the ``ends`` of each, two places in the site or the site itself for
    the outside, ``by`` what they join, and ``after`` which task it is found (D-339)."""
    if not isinstance(raw, list) or not raw or not all(isinstance(row, dict) for row in raw):
        errors.append(f"{site}: ways must be a list of tables with ends and by")
        return ()
    inside = {
        e.id: e for e in state.entities.values() if site in {p.id for p in state.place_chain(e.id)}
    }
    tasks = [t["id"] for e in inside.values() for t in e.attrs.get("tasks") or ()]
    ways: list[Way] = []
    for index, row in enumerate(raw, 1):
        label, ends = f"{site} way {index}", row.get("ends")
        if unknown := row.keys() - {"ends", "by", "after"}:
            errors.append(f"{label}: unknown fields {', '.join(sorted(unknown))}")
        if (
            not isinstance(ends, list)
            or not all(isinstance(end, str) and end in inside for end in ends)
            or len(set(ends)) != 2
        ):
            errors.append(f"{label}: ends must name two places of the site")
            continue
        by, after = _text(row.get("by"), f"{label} by", errors), row.get("after")
        if after is not None and tasks.count(after) != 1:
            errors.append(f"{label}: after must name one task in the site")
        ways.append(Way((ends[0], ends[1]), " ".join((by or "").split()), after))
    reached, grew = {site}, True
    while grew:
        ends = {end for way in ways if reached & {*way.ends} for end in way.ends}
        grew = not ends <= reached
        reached |= ends
    # A place that is neither a room of the site nor in one could never be entered.
    named = {*rooms(ways)} - {site}
    loose = [e for e in inside if e != site and not named & {p.id for p in state.place_chain(e)}]
    if apart := [*(room for room in rooms(ways) if room not in reached), *loose]:
        errors.append(f"{site}: no way leads from outside to {', '.join(apart)}")
    spots = {r: place_position(inside[r].attrs.get("position")) for r in rooms(ways) if r != site}
    if missing := [room for room, spot in spots.items() if spot is None]:
        errors.append(f"{site}: each room needs a position: {', '.join(missing)}")
    if edge := [r for r, s in spots.items() if s and not (8 <= s[0] <= 92 and 5 <= s[1] <= 95)]:
        errors.append(f"{site}: rooms too near the edge of the plan: {', '.join(edge)}")
    close = [
        f"{a} and {b}"
        for (a, one), (b, two) in combinations(spots.items(), 2)
        if one and two and abs(one[0] - two[0]) < ROOM_GAP[0] and abs(one[1] - two[1]) < ROOM_GAP[1]
    ]
    if close:
        errors.append(f"{site}: rooms drawn over each other: {'; '.join(close)}")
    return tuple(ways)


def _waypoint(table: object, place: str, errors: list[str]) -> Waypoint | None:
    """A place's ``path``: the waypoint before it and how many unknown places come
    between (D-184)."""
    if not isinstance(table, dict) or not table.keys() <= {"after", "unknown"}:
        errors.append(f"{place} path has only after and unknown")
        return None
    after, unknown = table.get("after"), table.get("unknown", 0)
    if not isinstance(after, str) or not after.strip() or after == place:
        errors.append(f"{place} path needs after, another place's ID")
        return None
    if not (type(unknown) is int and 0 <= unknown <= 6):
        errors.append(f"{place} path unknown must be 0 to 6")
        return None
    return Waypoint(after, unknown)


def _limited(
    row: dict[str, object], key: str, field: str, limit: int, errors: list[str]
) -> str | None:
    """Optional text of at most ``limit`` words, as one tidy line."""
    if key not in row:
        return None
    text = _text(row[key], field, errors)
    if text is not None and len(text.split()) > limit:
        errors.append(f"{field} must be at most {limit} words")
        return None
    return text


def _text(value: object, field: str, errors: list[str]) -> str | None:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{field} must be non-empty text")
        return None
    return value.strip()

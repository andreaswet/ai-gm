"""The 3D fight page (D-236, D-259): what it shows, the built view's files, the finished places
of a setting and the test scene.

The view itself is the Godot project in ``fight3d/``. It draws the fight data (D-254) and says
what the mouse points at; every word and every button is HTML made here, and every click ends
as a press of one of those buttons.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from aigm.session import Button, CampaignSession, Panel, TurnView, fighter_marks, square_name

JSON = dict[str, object]

BUILD = Path(__file__).parent / "fight3d"
"""Where ``fight3d/build.py`` puts the built view. It is made, never committed."""
MEDIA = {".js": "text/javascript", ".wasm": "application/wasm", ".pck": "application/octet-stream"}
PLACES = "places3d"
"""The folder in the data folder with each setting's finished places, ``<setting>/<place>.zip``.
They are far larger than a setting pack, so they lie beside the settings, not in them."""
GROUPS = ("", "attack", "defend", "end")
"""The groups whose buttons each stand alone; the buttons of any other share one picture."""
AT_ONCE = 6
"""Buttons shown at once, folds and all (UI guide, section 4)."""


@dataclass(frozen=True)
class Build:
    """The built view: its files, gzipped, by the name the browser asks for."""

    files: dict[str, Path]
    version: str


def built(folder: Path = BUILD) -> Build | None:
    """The built view, or ``None`` when this server has none: the flat board is then all."""
    files = {p.name.removesuffix(".gz"): p for p in sorted(folder.glob("index.*.gz"))}
    if not {"index.js", "index.wasm", "index.pck"} <= files.keys():
        return None
    return Build(files, sha256(b"".join(p.read_bytes() for p in files.values())).hexdigest()[:12])


def place_file(data_dir: Path, setting: str, place: str) -> tuple[Path, str] | None:
    """The finished place with this ID, which the view can draw a fight in (#1097), and its
    version. The file is looked up, so no name from outside becomes a path."""
    for file in (data_dir / PLACES).glob("*/*.zip"):
        if (file.parent.name, file.stem) == (setting, place):
            found = file.stat()
            return file, f"{found.st_mtime_ns:x}-{found.st_size:x}"
    return None


def place_model(data_dir: Path, data: JSON) -> dict[str, str] | None:
    """The smallest place the party is in that has a file, as its address needs it (D-347)."""
    for place in data["scene"]["places"]:
        if found := place_file(data_dir, data["setting"], place["id"]):
            return {"setting": data["setting"], "place": place["id"], "version": found[1]}
    return None


def media_type(file: str) -> str:
    return MEDIA.get(Path(file).suffix, "application/octet-stream")


@dataclass(frozen=True)
class Group:
    """Buttons of the action bar that lie behind one fold, or none (``title`` empty).
    ``walk`` is the page's own "Walk to a square", which goes with the moves."""

    title: str
    buttons: tuple[Button, ...]
    walk: bool = False

    @property
    def size(self) -> int:
        return len(self.buttons) + self.walk


def bar(buttons: tuple[Button, ...], walk: bool = False, beside: int = 0) -> list[Group]:
    """The buttons that can be pressed, as the action bar shows them: all of them when they
    are few. Else a fold for each other kind, what ends the turn, and as many attacks as there
    is room for. ``beside`` is how many more buttons stand in the same bar."""
    live = [b for b in buttons if b.enabled]
    attacks, defences, others, end = (
        tuple(b for b in live if (b.group if b.group in GROUPS else "") == kind)
        for kind in ("attack", "defend", "", "end")
    )
    if len(live) + walk + beside <= AT_ONCE:
        groups = [Group("", (*attacks, *defences, *others), walk), Group("", end)]
    else:
        folds = [
            g for g in (_fold("Defence", defences), _fold("Other moves", others, walk)) if g.size
        ]
        room = AT_ONCE - beside - len(folds) - len(end)
        first = attacks if len(attacks) <= room else attacks[: max(room - 1, 0)]
        more = _fold("More attacks" if first else "Attacks", attacks[len(first) :])
        groups = [Group("", first), more, *folds, Group("", end)]
    return [group for group in groups if group.size]


def _fold(title: str, buttons: tuple[Button, ...], walk: bool = False) -> Group:
    """One thing alone needs no fold: it takes no more room than the fold would."""
    return Group(title if len(buttons) + walk > 1 else "", buttons, walk)


@dataclass(frozen=True)
class Plate:
    """One picture in the action bar of the play screens (D-354): a button, or a whole group
    such as all the ways to move (``fold``). With no ``buttons`` it can't be pressed now, and
    ``why`` says why. ``locked`` are those of the group that can't."""

    icon: str
    title: str
    buttons: tuple[Button, ...]
    walk: bool = False
    why: str = ""
    fold: bool = False
    locked: tuple[Button, ...] = ()


def plates(buttons: tuple[Button, ...], walk: bool = False) -> list[Plate]:
    """The bar's pictures: the attack and moving first, so that they keep their keys, and the
    rest in the ruleset's order. What can't be pressed keeps its place."""
    out, seen = [], {"end"}
    main = next((b for b in buttons if b.icon in ("strike", "shoot")), None)
    for button in sorted(buttons, key=lambda b: b is not main and b.group != "move"):
        group, fold = button.group, button.group not in GROUPS
        if group in seen:
            continue
        same = [b for b in buttons if b.group == group] if fold else [button]
        if fold:
            seen.add(group)
        live = tuple(b for b in same if b.enabled)
        title = group.replace("_", " ").capitalize() if fold else button.label
        why = "" if live else button.reason
        locked = tuple(b for b in same if not b.enabled) if live else ()
        plate = Plate(
            button.icon or group, title, live, walk and group == "move", why, fold, locked
        )
        out.append(plate)
    return out


def _chances(data: JSON) -> dict[tuple[str, str], int]:
    return {
        (row["button"], row["option"]): row["chance"]
        for rows in data["targets"].values()
        for row in rows
    }


def on_stage(
    session: CampaignSession, panel: Panel | None, since: int | None, actor: str | None
) -> dict[str, object]:
    """What a fight adds to the pirate game's play screens (D-354). ``since`` is the turn a
    page that sent a press shows already. The first hero may be down: the buttons are then for
    the hero the fight itself names."""
    data = session.fight_data(session.summary().turn if since is None else since, actor)
    if data["actor"] and data["actor"] != actor:
        actor = data["actor"]
        panel = session.panel(actor)
    return {
        "data": data,
        "actor": actor,
        "panel": panel,
        "plates": plates(panel.buttons, bool(data["reach"])) if panel else [],
        "ending": next((b for b in panel.buttons if b.group == "end"), None) if panel else None,
        "chances": _chances(data),
        "marks": _strip_marks(session, panel) if panel else {},
    }


def _strip_marks(session: CampaignSession, panel: Panel) -> dict[str, str]:
    """The letter or number of everyone in the turn order: the ones on the flat board, or the
    same made up here in a fight without one."""
    if board := session.board_view():
        return {marker.id: marker.mark for marker in board.markers}
    party = {pc for pc, _, _ in session.summary().party}
    return fighter_marks({row.id: row.name for row in panel.rows}, party)


def hud(session: CampaignSession, since: int | None, actor: str | None) -> dict[str, object]:
    """Everything the page's template needs besides the request."""
    summary = session.summary()
    party = [pc for pc, _, _ in summary.party]
    data = session.fight_data(since, actor)
    who = data["actor"] or (actor if actor in party else next(iter(party), None))
    waiting = session.waiting()
    recent = session.latest_turns(1)
    told = next((t for t in recent if t.narration), None)
    after = [t for t in recent if t is not told]
    presses = [*(told.steps if told else ()), *after]
    last = waiting.turn if waiting else presses[-1] if presses else None
    panel = session.panel(who) if session.in_fight() else None
    return {
        "summary": summary,
        "data": data,
        "over": data["map"] is None,
        "actor": who,
        "turn_of": session.turn_of(),
        "waiting": waiting,
        "ended": session.ended,
        "telling_due": session.telling_due(),
        "panel": panel,
        "groups": bar(panel.buttons, bool(data["reach"]), bool(summary.abilities)) if panel else [],
        "locked": [b for b in panel.buttons if not b.enabled] if panel else [],
        "chances": _chances(data),
        "told": told,
        "told_new": told is not None and not after and waiting is None,
        "last": last,
        "diced": _with_dice([*presses, *([told] if told else ()), *([last] if waiting else ())]),
    }


def _with_dice(turns: list[TurnView | None]) -> list[TurnView]:
    return [turn for turn in turns if turn is not None and turn.rolls]


# -- the test scene ----------------------------------------------------------------------------


LIGHTS = ("day", "dusk", "night", "before")
"""The lights the view has (``fight3d/light/``). "before" is the look it had until D-323."""


def test_scene(count: int = 20, light: str = "day") -> JSON:
    """A fight of ``count`` figures on a large board where everyone walks, strikes and some
    fall, for measuring the view (D-236's gate) and seeing it in each ``light``. Nothing here
    is played by any rules."""
    wide, high = 28, 20
    rows = ["".join(_ground(x, y) for x in range(wide)) for y in range(high)]
    levels = ["".join(str(_level(x, y)) for x in range(wide)) for y in range(high)]
    things = [("tree", 4, 3), ("tree", 23, 4), ("tree", 5, 16), ("crate", 7, 6), ("rock", 15, 14)]
    things += [("barrel", 6, 6), ("bush", 9, 14), ("bush", 19, 5), ("tree", 25, 15)]
    walls = [f"{square_name((x, 9))}n" for x in range(11, 17) if x != 14]
    board: JSON = {
        "id": "speed_test",
        "name": "Speed test",
        "size": 2,
        "unit": "m",
        "rows": rows,
        "tags": {"s": "sand", "w": "water", "r": "rough"},
        "heights": levels,
        "edges": {"wall": walls, "door": [f"{square_name((14, 9))}n"]},
        "objects": [{"at": square_name((x, y)), "name": name} for name, x, y in things],
        "counts_as": {"crate": "half_wall", "barrel": "half_wall", "rock": "wall"},
    }
    figures: list[JSON] = []
    for n in range(count):
        side, row = n % 2, n // 2
        figures.append(
            {
                "id": f"f{n}",
                "name": f"{'Foe' if side else 'Friend'} {row + 1}",
                "party": not side,
                "at": square_name((17 if side else 8, 4 + row)),
                "facing": 270 if side else 90,
                "hp": [12, 12],
                "lying": None,
            }
        )
    return {
        "turn": 0,
        "scene": {"places": [], "light": light if light in LIGHTS else "day", "weather": ""},
        "map": board,
        "figures": figures,
        "actor": "f0",
        "reach": [],
        "targets": {},
        "events": list(_brawl(count)),
    }


def _ground(x: int, y: int) -> str:
    return "w" if y > 17 else "s" if y > 14 else "r" if (x * 7 + y * 3) % 11 == 0 else "."


def _level(x: int, y: int) -> int:
    return max(0, 3 - y // 2) if x > 6 else max(0, 2 - y // 3)


def _brawl(count: int) -> Iterator[JSON]:
    """Each pair closes in and trades blows; every third foe falls."""
    for pair in range(count // 2):
        friend, foe, y = f"f{pair * 2}", f"f{pair * 2 + 1}", 4 + pair
        for who, start, step in ((friend, 8, 1), (foe, 17, -1)):
            path = [square_name((start + step * n, y)) for n in range(5)]
            yield {"turn": 1, "do": "move", "who": who, "path": path}
        falls = pair % 3 == 2
        for who, target, damage in ((foe, friend, 3), (friend, foe, 12 if falls else 4)):
            yield {"turn": 1, "do": "attack", "who": who, "target": target, "how": "strike"} | {
                "hit": True,
                "damage": damage,
            }
        if falls:
            yield {"turn": 1, "do": "fall", "who": foe, "how": "dead"}

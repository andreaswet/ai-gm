"""One campaign as a game session: create, open, play turns and read history.

Front ends (the CLI, the web app) only do input and output; everything else
goes through :class:`CampaignSession` (D-012). Results come back as plain,
UI-agnostic views so a front end never needs to read events or rulesets.

The session opens the campaign database only for the length of each call, so
it can be used from any thread. Turns on one campaign file are serialized by a
process-wide lock (SQLite has one writer), and every call first catches up
with turns another session may have committed to the same file.
"""

from __future__ import annotations

import copy
import itertools
import json
import secrets
import shutil
import stat
import tempfile
import threading
import tomllib
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

from aigm import registry
from aigm.coins import purse
from aigm.core import (
    FIGHT_TARGET,
    PARTY_TARGET,
    SCENE_TARGET,
    Entity,
    Event,
    GameState,
    NarratorInput,
    Scene,
    display_name,
    entity_label,
    entity_name,
    entity_title,
    hexes,
    initial,
    market,
)
from aigm.core.board import Board, Square
from aigm.core.clock import clock_label, clock_part, is_dark
from aigm.core.delta import apply_deltas, apply_recorded_delta, apply_recorded_in_place
from aigm.core.hexes import HexBoard
from aigm.core.standing import group_score, nations, step
from aigm.core.state import LOOK_ID, WAS_HERO
from aigm.dice import BACKGROUND, Dice
from aigm.finds import IN_USE, in_use
from aigm.llm import load_prompt
from aigm.memory import MemoryStore
from aigm.pipeline import (
    DroppedDelta,
    Providers,
    TurnPipeline,
    TurnPrompts,
    TurnResult,
    Waiting,
    turn_seed,
)
from aigm.pipeline.bonds import LINE_WORDS, bonds_of, set_bond
from aigm.pipeline.charts import AREA, AT, locate, unheard, vague
from aigm.pipeline.companions import BOND, COMPANION
from aigm.pipeline.deaths import dead
from aigm.pipeline.deeds import memories
from aigm.pipeline.details import FACTS, open_about
from aigm.pipeline.extraction import LAST_PLACE, matters, shortened
from aigm.pipeline.intent import START_FOE, place_foe_deltas
from aigm.pipeline.items import ITEMS, carried
from aigm.pipeline.jobs import OPEN, STATUSES, jobs, next_step
from aigm.pipeline.moments import shared
from aigm.pipeline.pace import PACES, pace, set_pace
from aigm.pipeline.plan import today
from aigm.pipeline.prepared import heard_rumors, start_goal, start_rumors
from aigm.pipeline.rooms import RoomPlan, room_plan, site_of
from aigm.pipeline.rounds import (
    fighters,
    is_telling,
    round_starts,
    tells_now,
    told_and_untold,
    untold,
)
from aigm.pipeline.sites import made_rumors, piece_count, torn_map
from aigm.pipeline.story import latest_story
from aigm.pipeline.threats import threat_line
from aigm.pipeline.treasure import roll_amounts
from aigm.pipeline.unread import Overfull, marked, unread_in
from aigm.pipeline.walks import on_foot, walk_deltas, walk_time
from aigm.pipeline.world import world_of
from aigm.ruleset import (
    JSON,
    ONWARD,
    START_JOINS,
    UNDER,
    WALK_TO,
    AbilityLists,
    AbilityRow,
    AttackRecord,
    Bar,
    Button,
    CargoHolds,
    CharacterCreation,
    Choice,
    Coins,
    CreationError,
    CreationStep,
    ExtraBars,
    FightBoards,
    GearSlots,
    GearView,
    HexBoards,
    HitChances,
    IntentError,
    Inventory,
    ItemHints,
    NationRules,
    Panel,
    Pets,
    Pick,
    PlayScreens,
    Resolution,
    RollCard,
    RollPreview,
    RollPreviews,
    Ruleset,
    RulesPackError,
    Sails,
    SheetLayout,
    SheetView,
    StateDelta,
    Terms,
    TreasureDeck,
    WornItems,
)
from aigm.session.fight_data import fight_data
from aigm.session.inventory import HeroGear, InventoryView, sentence_with
from aigm.session.legs import as_leg
from aigm.session.looks import LOOK, Look
from aigm.session.loot import FindView, LootView, carried_finds, loot_view
from aigm.session.past import PAST, bring_in, checked
from aigm.session.sailing import AT_SEA, CourseView, Order, Sea, SeaView, VoyageView, passage_text
from aigm.session.scene_data import surroundings
from aigm.session.settings import (
    CARD,
    START_KEY,
    SettingPack,
    SettingPackError,
    SoloStartError,
    foe_entities,
    list_rules_packs,
    load_setting,
    place_position,
    rules_pack_folder,
    start_foes,
    without_pace,
)

HERO = "Your hero"
"""What the creator calls a character before the Name step (issue #535)."""
CREATION = "creation"
"""A player character's unfinished creation: the ruleset's draft and the dice used (#223)."""
HIDDEN = (
    "notes",
    LOOK_ID,
    FACTS,  # shown in the sheet's Details tab only (D-201)
    "sheet",
    "sheet_tries",
    "more_tries",
    "relationship",
    "remembers",
    "shared",
    "item_pasts",
    "knows_player",
    "companionship",
    "stays",
    "creation",
    "promises",
    "standing",
    "crimes",
    "believes",
    "misled",
    "past_wants",
)
"""Fields only the AI reads: hidden notes (D-032), the full people sheet (D-068), the raw
relationship record (D-067), what they know (D-070) and a companion's record (D-067). What
they remember has its own place on the People tab (D-273)."""
"""A character's hidden text (D-032): the AI reads it, the player never sees it."""

INTENT_ERROR_MESSAGE = "I couldn't resolve that action. Try rephrasing or naming your target."
RULES_ERROR_MESSAGE = "The rules couldn't resolve that action, so it was narrated without dice."


def refusal_message(reason: str) -> str:
    """The rules' reason for refusing an action, as a sentence for the player (#559)."""
    reason = reason.strip().rstrip(".")
    return f"Not possible now. {reason[:1].upper()}{reason[1:]}."


WAITING_MESSAGE = "Your last roll is waiting: choose what to do, or continue."
OPENING_SCENE = "Your adventure begins. What do you do?"
PLAYER_ID = "player"
MAX_PARTY = 6
"""Player characters at the start of a campaign (D-035)."""
FIGHT_EVENTS = 50
"""The most turns whose fight acts are given at once."""

ProvidersFactory = Callable[[str], Providers]
"""Returns the providers for one turn, given the player's input for that turn."""


@dataclass(frozen=True)
class RollView:
    label: str
    sides: int
    results: tuple[int, ...]


@dataclass(frozen=True)
class RoleCost:
    role: str
    """The model role: intent, narrator or extractor."""
    cost_usd: float
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class TurnView:
    """What a player sees for one turn."""

    turn: int
    player_input: str
    narration: str
    outcome: str | None
    """The ruleset's plain summary of the mechanical result, if anything was resolved."""
    rolls: tuple[RollView, ...]
    intent_error: str | None
    """A player-facing message when the action couldn't be resolved (live turns only)."""
    cost_usd: float
    cost_by_role: tuple[RoleCost, ...] = ()
    """This turn's model cost per role, in call order; a role called twice is summed."""
    roll_odds: str | None = None
    roll_success: bool | None = None
    location: EntityView | None = None
    """Location after this turn, with the title known at that point in the story."""
    place_chain: tuple[EntityView, ...] = ()
    facts_saved: int | None = field(default=None, compare=False)
    """Model-proposed facts saved on a live turn, for play-test reports."""
    rejected: tuple[DroppedDelta, ...] = field(default=(), compare=False)
    """Rejected extraction proposals on a live turn, for play-test reports."""
    player_rolled: bool | None = field(default=None, compare=False)
    """Whether the player's own action rolled dice on a live turn; foes' attacks don't count."""
    attacks: tuple[AttackRecord, ...] = ()
    combat_test: str | None = None
    slip: tuple[tuple[str, str], ...] = ()
    """Rows the ruleset adds to the roll slip, such as each boon with its reason (D-037)."""
    cards: tuple[RollCard, ...] = ()
    """The dice panel's cards for this turn's rolls (D-065)."""
    sailed: tuple[str, ...] = ()
    """What the party sailed after this turn, before the next one (D-238), oldest first."""
    item_changes: tuple[ItemChange, ...] = ()
    """What the party gained or lost this turn, from the deltas code applied (issue #283)."""
    actor_name: str | None = None
    """Who acted this turn, for the story's turn heading (#565)."""
    entered: EntityView | None = None
    """The place this turn moved the party to, with its description then (D-177)."""
    walk: str = ""
    """How long the walk there took, such as "2 hours on foot" (D-335)."""
    unread: tuple[str, ...] = ()
    """Parts of the player's message that were not acted on, in their own words (D-270)."""

    @property
    def said(self) -> tuple[tuple[str, bool], ...]:
        """The player's message in pieces, each with whether it was left out (D-270)."""
        return marked(self.player_input, self.unread)

    pressed: bool = False
    """The turn came from a button, not from the player's own words."""
    result: str = ""
    """What a press that the rules settled did, in their plain words, while the GM hasn't told
    it in this turn (D-253, D-294)."""
    telling: bool = False
    """The turn only tells the presses before it (D-253)."""
    steps: tuple[TurnView, ...] = ()
    """The presses told in this turn's narration, oldest first (:meth:`latest_turns`)."""


@dataclass(frozen=True)
class WaitingView:
    """A turn paused after the player's roll (D-038). Nothing is saved yet."""

    turn: TurnView
    """The turn so far: the action and its roll slip, with no narration."""
    choices: tuple[Choice, ...]
    defence: bool = False
    """The wait is for a defence against a foe's hit, not for the player's own roll."""


class CampaignEndedError(RuntimeError):
    """The campaign has ended: no player character is left to play (D-035)."""

    def __init__(self) -> None:
        super().__init__("The campaign has ended: no player character is left.")


class TurnWaitingError(RuntimeError):
    """A new turn was asked for while the last roll waits for the player's choice."""

    def __init__(self) -> None:
        super().__init__(WAITING_MESSAGE)


@dataclass(frozen=True)
class UsageView:
    """Model usage over the whole campaign."""

    turns: int
    total_cost_usd: float
    total_tokens: int

    @property
    def average_cost_usd(self) -> float:
        return self.total_cost_usd / self.turns if self.turns else 0.0


@dataclass(frozen=True)
class InputSection:
    name: str
    tokens: int
    """Estimated: characters ÷ 4."""


@dataclass(frozen=True)
class SceneView:
    """The scene in the current game state, after turn ``turn``, as display labels."""

    turn: int
    location: str | None
    present: tuple[str, ...]


@dataclass(frozen=True)
class EntityView:
    """Entity identity and text used to refer to it in scene checks."""

    id: str
    name: str | None = None
    label: str | None = None
    role: str | None = None
    scale: str | None = None
    description: str | None = None
    health: tuple[int, int] | None = None
    """Current and max HP from the ruleset, where the snapshot asked for it (D-033)."""
    bars: tuple[Bar, ...] = ()
    """More pools for a party member's plate, such as willpower (issue #282)."""
    foe: bool = False
    """Fighting the party now, or waiting to as a start's foe (issue #537)."""
    companion: bool = False
    """Travels with the party (D-067), so the bar lists them with it (issue #537)."""
    dead: bool = False
    """Has died: the plate says Dead instead of HP (issue #453)."""

    @property
    def title(self) -> str:
        return self.name or self.label or self.id

    @property
    def display_name(self) -> str:
        return display_name(self.id, self.title)


@dataclass(frozen=True)
class SceneSnapshot:
    """Scene and known entities captured from the same committed turn."""

    turn: int
    location: EntityView | None
    present: tuple[EntityView, ...]
    entities: tuple[EntityView, ...]
    place_chain: tuple[EntityView, ...] = ()
    place_ancestors: dict[str, tuple[str, ...]] = field(default_factory=dict)
    player: EntityView | None = None
    clock: str | None = None
    """Game time in the ruleset's two largest units, such as "Day 3, evening" (D-039, D-204)."""
    clock_part: tuple[int, int] | None = None
    """The part of the day from 1 and the parts in a day, such as (3, 4), when the ruleset
    names them; the page draws one mark per part (D-204)."""
    threat: str | None = None
    """The danger level where the party is, such as "Danger here: 3 of 6" (D-160)."""

    def display(self) -> SceneView:
        return SceneView(
            turn=self.turn,
            location=self.location.display_name if self.location else None,
            present=tuple(entity.display_name for entity in self.present),
        )


@dataclass(frozen=True)
class ItemChange:
    """One item a party member gained (``count`` above 0) or lost in a turn (issue #283)."""

    who: str
    item: str
    count: int


@dataclass(frozen=True)
class CreationView:
    """One player character's creation, as the creator page shows it (#223)."""

    pc: str
    name: str
    steps: tuple[CreationStep, ...]
    number: int
    """Which of the party's characters this is, from 1."""
    of: int
    past: tuple[JSON, ...] = ()
    """The people from their past so far: ``kind``, ``name`` and ``line`` (D-276)."""
    look: str = ""
    """The look picked from the library, or empty (D-358)."""

    @property
    def open(self) -> int:
        """Steps with a choice left, not the picks in them (issue #535)."""
        return sum(1 for s in self.steps if s.open)


@dataclass(frozen=True)
class MapPoint:
    id: str
    name: str
    description: str
    x: float
    y: float
    made: bool = False
    """Put on the map in play (D-217): the picture prints no name for it, so its dot
    stays shown on a map whose dots are hidden (D-103)."""
    radius: float = 0.0
    """A vague lead's soft circle, in percent of the picture's width, or 0 for a dot."""
    pieces: tuple[int, int] | None = None
    """Pieces held and in all of the map that leads here, when it is in pieces (D-257)."""
    held: tuple[str, ...] = ()
    """What each piece held is."""
    walk: str = ""
    """How long the walk there takes from where the party is, such as "2 hours on foot"."""
    trade: tuple[str, ...] = ()
    """What the only port there is known to sell cheaply and pay well for (D-352)."""


@dataclass(frozen=True)
class PersonView:
    """One character the player has met, as the People tab shows them (D-032)."""

    id: str
    name: str
    place: str | None
    health: tuple[int, int] | None
    description: str
    role: str | None = None
    foe: bool = False
    """Fighting the party now, or placed as a start's foe (issue #453)."""
    dead: bool = False
    remembers: tuple[tuple[str, str], ...] = ()
    """What they remember the player for, newest first: the deed, and where and when (D-273)."""


@dataclass(frozen=True)
class NationView:
    """How one of the setting's nations stands with the party (D-256)."""

    name: str
    step: str
    means: tuple[str, ...]
    """What that does now, in the rules' words, and what it has settled (D-376), a line each."""


@dataclass(frozen=True)
class BoardMarker:
    id: str
    name: str
    mark: str
    """One or two characters drawn on the marker: an initial, or a number among look-alikes."""
    party: bool
    square: Square
    current: bool = False


@dataclass(frozen=True)
class HexMarker:
    id: str
    name: str
    mark: str
    party: bool
    hex: tuple[int, int]
    facing: int
    look: str = ""
    """What to draw: "small" or "large" for a ship, "beast" or "fort"."""


@dataclass(frozen=True)
class HexView:
    """A hex-board fight as the play page shows it (D-123)."""

    board: HexBoard
    markers: tuple[HexMarker, ...]
    note: str


@dataclass(frozen=True)
class BoardView:
    """The fight board as the play page shows it (D-120)."""

    board: Board
    markers: tuple[BoardMarker, ...]
    reach: frozenset[Square]
    """The squares the character whose turn it is can still walk to this turn."""
    size: int
    picture: bool
    unit: str = "m"


@dataclass(frozen=True)
class MapView:
    name: str
    points: tuple[MapPoint, ...]
    marker: MapPoint | None
    show_dots: bool = True
    place: str | None = None
    """The site whose map this is (D-130), or None for the setting's map."""
    other: str | None = None
    """The name of the other map the player can switch to, if there is one."""
    found: tuple[MapPoint, ...] = ()
    """Beyond the map (D-141): the places found there, the current one first, then newest
    first. Their ``x`` and ``y`` are unused. Empty on a map."""
    beyond: bool = False
    """Whether the party is beyond the map, so the setting's map links back to the list."""
    jobs: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """The goals of the open jobs that lead to each place shown, by place ID (issue #585)."""
    plan: RoomPlan | None = None
    """The rooms found of the site the party is in, instead of a picture (D-339)."""
    around: bool = False
    """The party is in a room of a site on this map, and ``other`` is that site's plan."""


@dataclass(frozen=True)
class NarratorView:
    """What the narrator was sent on one turn, as display labels."""

    turn: int
    sections: tuple[InputSection, ...]
    location: str | None
    present: tuple[str, ...]
    memories: tuple[str, ...]
    """Retrieved memories: "turn N" for events, entity labels for entities."""

    @property
    def total_tokens(self) -> int:
        return sum(section.tokens for section in self.sections)


@dataclass(frozen=True)
class StoryPage:
    """A page of the full story, newest turn first."""

    turns: tuple[TurnView, ...]
    page: int
    pages: int
    total_turns: int


@dataclass(frozen=True)
class TurnRolls:
    turn: int
    rolls: tuple[RollView, ...]


@dataclass(frozen=True)
class SheetCard:
    """One player character's sheet (D-157): the ruleset's layout with HP and bars."""

    id: str
    name: str
    health: tuple[int, int] | None
    bars: tuple[Bar, ...]
    view: SheetView
    dead: bool = False


@dataclass(frozen=True)
class AbilityOwner:
    """One hero's part of the Abilities drawer (issue #584): the rows with a Use button,
    under their group headings such as a spell school, then the rows used another way,
    then the rows not possible now."""

    id: str
    name: str
    bar: Bar | None
    """The ruleset's first bar, such as willpower, shown by the hero's name."""
    groups: tuple[tuple[str, tuple[AbilityRow, ...]], ...]
    """``(heading, rows)`` of the rows with a usable Use button, in the ruleset's order;
    the hero's own abilities have no heading."""
    shut: tuple[AbilityRow, ...]
    """Rows whose Use button is greyed, each with the ruleset's reason."""
    notes: tuple[AbilityRow, ...] = ()
    """Rows without a Use button, used another way, such as always on or named on a roll."""


WAITING_REASON = "Not now: settle the waiting roll first."


def sort_abilities(
    rows: Sequence[AbilityRow],
) -> tuple[
    tuple[tuple[str, tuple[AbilityRow, ...]], ...], tuple[AbilityRow, ...], tuple[AbilityRow, ...]
]:
    """Split the drawer's rows into groups usable now, the rows not possible now and the
    rows used another way (issue #584). The ruleset decides which, by giving a row a Use
    button or not, and by greying the button with a reason."""
    first = {group: n for n, group in reversed(list(enumerate(r.group for r in rows)))}
    usable = sorted((r for r in rows if r.use and r.use.enabled), key=lambda r: first[r.group])
    groups = tuple((g, tuple(rs)) for g, rs in itertools.groupby(usable, lambda r: r.group))
    shut = tuple(r for r in rows if r.use and not r.use.enabled)
    return groups, shut, tuple(r for r in rows if r.use is None)


@dataclass(frozen=True)
class SessionSummary:
    ruleset_id: str
    ruleset_name: str
    turn: int
    scene: str
    player_name: str
    sheet: JSON
    """The player character's attributes, for display."""
    party: tuple[tuple[str, str, JSON], ...] = ()
    """``(id, name, sheet)`` of each player character when the player plays a party."""
    player_id: str = ""
    terms: Mapping[str, str] = field(default_factory=dict)
    """The rules' words, each with a line on what it means (D-281)."""
    item_hints: dict[str, str] = field(default_factory=dict)
    """How a player would use each carried item, where the ruleset says (issue #229)."""
    sheets: tuple[SheetCard, ...] = ()
    """Each player character's sheet, the leader first (D-157)."""
    jobs: tuple[JobView, ...] = ()
    """The party's jobs, open ones first (D-064)."""
    rumors: tuple[tuple[str, str, tuple[int, int] | None], ...] = ()
    """``(text, site, map pieces held and in all)`` of each rumor the party has heard, in
    order (D-127, D-257)."""
    abilities: tuple[AbilityOwner, ...] = ()
    """Each party member with abilities (D-093)."""
    bonds: tuple[tuple[str, str, str, str, str], ...] = ()
    """``(PC, other PC, other's name, level, line)`` for each pair in the party (D-102)."""
    loot: LootView | None = None
    """What the party can take here (issue #569), or ``None``."""
    special_items: dict[str, FindView] = field(default_factory=dict)
    """The special finds the party carries, by item name (D-134)."""
    gear: dict[str, GearView] = field(default_factory=dict)
    """Each player character's gear by slot, where the ruleset gives it (issue #582)."""
    details: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    """``(ID, name, facts)`` for each character and place with details the player added,
    player characters first, then the place here, then other places by name (D-201)."""
    open_question: bool = False
    """Whether the latest turn ended with a question that invites a detail (D-201)."""
    sailed: tuple[str, ...] = ()
    """What the party sailed before its first turn, a line for each stretch (D-238)."""


@dataclass(frozen=True)
class JobView:
    """One job as the Jobs list shows it (D-064)."""

    id: str
    giver: str
    goal: str
    asked: str
    reward: str
    status: str
    steps: tuple[tuple[str, str, bool], ...]
    """``(step, done when, done)`` for each step."""
    reason: str = ""
    place: str | None = None
    """The name of the saved place the job leads to (issue #585)."""
    map_link: tuple[str, bool] | None = None
    """``(place ID, whole)``: the plotted place the Map marks for this job, and whether it is
    on the setting's map rather than the site map the party is at."""
    pinned: bool = False
    next_step: str | None = None


def create_campaign(
    path: Path,
    ruleset_id: str,
    name: str,
    seed: int,
    *,
    setting_id: str | None = None,
    rules_pack: str | None = None,
    data_dir: Path | None = None,
    more_names: Sequence[str] = (),
    start: str | None = None,
    build: bool = False,
) -> Ruleset:
    """Create a campaign file. Never overwrites a file.

    ``more_names`` adds player characters to the party (at most :data:`MAX_PARTY` in all).
    """
    ruleset = load_ruleset(ruleset_id, rules_pack, data_dir)
    setting = load_setting(setting_id, data_dir) if setting_id is not None else None
    _initialize_campaign(path, ruleset, name, seed, setting, rules_pack, more_names, start, build)
    return ruleset


def campaign_rules_pack(path: Path) -> str | None:
    """The rules pack a campaign was made with, read without replaying its turns."""
    with _campaign_lock(path), MemoryStore(path, require_campaign=True) as store:
        return store.campaign_rules_pack()


def campaign_progress(path: Path) -> tuple[int, str | None]:
    """Turns played and the party's place now, for the saved-campaign list (issue #452).
    Read without the campaign lock or a replay, so a turn in progress never holds it up."""
    with MemoryStore(path, read_only=True) as store:
        return store.usage_totals().turns, store.place_now()


@dataclass(frozen=True)
class RulesChoice:
    """One game rules option on the new-campaign form: a ruleset, with a rules pack that
    fits it if it reads one (issue #452)."""

    ruleset: str
    pack: str | None
    name: str

    @property
    def value(self) -> str:
        return f"{self.ruleset}:{self.pack}" if self.pack else self.ruleset


def rules_choices(data_dir: Path) -> list[RulesChoice]:
    """Every ruleset, by its name; one that reads a rules pack once per pack that loads for
    it, by the pack's name."""
    choices = []
    packs = list_rules_packs(data_dir)
    for ruleset_id in registry.available():
        if not registry.uses_rules_pack(ruleset_id):
            choices.append(RulesChoice(ruleset_id, None, registry.load(ruleset_id).name))
            continue
        for pack in packs:
            folder = rules_pack_folder(pack, data_dir)
            try:
                ruleset = registry.load(ruleset_id, folder)
                with (folder / "rules.toml").open("rb") as file:
                    name = tomllib.load(file).get("name")
            except (RulesPackError, OSError, ValueError):
                continue  # made for another ruleset, or broken
            choices.append(RulesChoice(ruleset_id, pack, name or ruleset.name))
    return choices


def _marks(names: Mapping[str, str], party: Collection[str]) -> dict[str, str]:
    """What stands on each marker: the initial, or for a foe who shares it with someone a
    number that no other foe has. "Sailor 4" has its 4 already."""
    firsts = Counter(initial(name) for name in names.values())
    own = {eid: name.rsplit(" ", 1)[-1] for eid, name in names.items()}
    free = (str(n) for n in itertools.count(1) if str(n) not in own.values())
    marks = {}
    for eid, name in names.items():
        first = initial(name)
        if own[eid].isdecimal():
            marks[eid] = own[eid]
        else:
            marks[eid] = next(free) if eid not in party and firsts[first] > 1 else first or "?"
    return marks


def load_ruleset(
    ruleset_id: str, rules_pack: str | None = None, data_dir: Path | None = None
) -> Ruleset:
    """The ruleset, with rules pack ``rules_pack`` from the data directory if given (D-024)."""
    folder = None if rules_pack is None else rules_pack_folder(rules_pack, data_dir)
    return registry.load(ruleset_id, folder)


def _initialize_campaign(
    path: Path,
    ruleset: Ruleset,
    name: str,
    seed: int,
    setting: SettingPack | None,
    rules_pack: str | None = None,
    more_names: Sequence[str] = (),
    start: str | None = None,
    build: bool = False,
) -> GameState:
    if len(more_names) + 1 > MAX_PARTY:
        raise ValueError(f"a party has at most {MAX_PARTY} player characters")
    if setting is not None:
        _check_cards(setting, ruleset)
        _check_markets(setting, ruleset)
    if start is not None and setting is None:
        raise KeyError("a start needs a setting")
    chosen = setting.find_start(start) if setting is not None and start is not None else None
    if chosen is not None and chosen.solo and more_names:
        raise SoloStartError(f"{chosen.title!r} is a solo start: make one character only")
    if setting is not None:
        setting = setting.for_start(start)  # a start may carry its own story (D-161)
    typed = [name, *more_names]
    # A blank name gets a stand-in; the Name step asks for the real one when building.
    members = [
        Entity(
            PLAYER_ID if i == 1 else f"pc{i}",
            "character",
            ruleset.new_character({"name": typed_name or ("Hero" if i == 1 else f"Hero {i}")}),
        )
        for i, typed_name in enumerate(typed, start=1)
    ]
    player = members[0]
    if build and isinstance(ruleset, CharacterCreation) and ruleset.creation_steps({}):
        for member, typed_name in zip(members, typed, strict=True):  # made before turn 1 (#223)
            # A typed name fills the Name step; the player may change it (#564).
            draft = {"party_size": len(members), **({"name": typed_name} if typed_name else {})}
            member.attrs[CREATION] = {"draft": draft, "n": 0, "rolls": []}
    scene = Scene(present=[m.id for m in members], summary=OPENING_SCENE)
    state = GameState(entities={m.id: m for m in members}, scene=scene)
    if more_names:
        state.party = [m.id for m in members]
    if setting is not None:
        for place in (*setting.places, *setting.people, *setting.nations):
            state.add(copy.deepcopy(place))
        dice = Dice(turn_seed(seed, 0))
        for place in setting.places:
            roll_amounts(state.entities[place.id].attrs, dice)  # once, for good (D-338)
        scene.location = setting.start
        if chosen is not None:  # a ready-made start sets the place, people and pace (#233)
            scene.location = chosen.place
            scene.present += [p for p in chosen.people if p not in scene.present]
            scene.summary = chosen.summary
            for foe in start_foes(chosen, len(members)):
                state.add(foe)
                scene.present.append(foe.id)
        state.has_map = setting.picture is not None
        # A prepared campaign's hidden record, rolled from the campaign seed (D-127).
        record = {
            "rumors": start_rumors(setting.rumors, dice, setting.rumors_in_order),
            "goal": start_goal(setting.goal, dice),
        }
        if chosen is not None and chosen.own_story:  # which story to play, every turn (D-161)
            record[START_KEY] = chosen.id
        state.campaign = {k: v for k, v in record.items() if v is not None} or None
        if setting.goal is not None and setting.goal.given:  # pieces the party starts with
            items = player.attrs.setdefault(ITEMS, {})
            items[setting.goal.item] = items.get(setting.goal.item, 0) + setting.goal.given
        if chosen is not None and chosen.ship is not None:  # the party's own (D-238)
            try:
                if not isinstance(ruleset, Sails):
                    raise IntentError("the rules have no ships")
                gifts = ruleset.give_ship(state.to_json(), chosen.ship)
            except IntentError as exc:
                raise SettingPackError(f"{chosen.id}: {exc}") from exc
            for delta in gifts:
                apply_recorded_in_place(state, delta)
                making = state.entities[delta.target].attrs.get(CREATION)
                if making is not None:  # kept for the finished sheet, which replaces this one
                    making.setdefault("gifts", {})[delta.path] = delta.value
        # Foes waiting where play begins are there before the first action (D-180).
        for delta in place_foe_deltas(
            state,
            _waiting_foes(setting, len(members)),
            dark=is_dark(state.clock, ruleset.clock_units()),
        ):
            apply_recorded_in_place(state, delta)
    with _campaign_lock(path):
        # Reserve the path exclusively so creating can never overwrite a campaign.
        path.touch(exist_ok=False)
        try:
            with MemoryStore(path) as store:
                store.initialize_campaign(
                    ruleset.id,
                    seed,
                    player.id,
                    state,
                    setting_id=setting.id if setting else None,
                    rules_pack=rules_pack,
                )
        except BaseException:
            path.unlink()
            raise
    return state


def _check_cards(setting: SettingPack, ruleset: Ruleset) -> None:
    """Every treasure a setting places by card ID is a special card in the rules pack
    (issue #623)."""
    for place in setting.places:
        for row in place.attrs.get("specials") or []:
            card = row.get(CARD) if isinstance(row, dict) else None
            if card is None:
                continue
            if not isinstance(ruleset, TreasureDeck) or ruleset.treasure_card(card) is None:
                raise SettingPackError(
                    f"{place.id}: specials names the card {card!r}, which the rules pack's "
                    "treasure deck has no special card with one item for"
                )


def _check_markets(setting: SettingPack, ruleset: Ruleset) -> None:
    """Every port trades in goods that the rules know, when they know any (D-352)."""
    goods = ruleset.trade_goods() if isinstance(ruleset, CargoHolds) else {}
    known = {name.casefold() for name in goods}
    for place in setting.places:
        for what in place.attrs.get(market.MARKET, {}).get(market.PRICES, {}):
            if known and what.casefold() not in known:
                raise SettingPackError(f"{place.id}: the rules know no trade goods {what!r}")


def _use_markets(setting: SettingPack | None, state: GameState) -> None:
    """A port's prices are always the pack's, also in a campaign that began before (D-352)."""
    for place in setting.places if setting is not None else ():
        if place.id in state.entities:
            kept = state.entities[place.id].attrs
            kept.pop(market.MARKET, None)
            if market.MARKET in place.attrs:
                kept[market.MARKET] = copy.deepcopy(place.attrs[market.MARKET])


def new_pack_entities(setting: SettingPack, known: dict[str, bool]) -> list[Entity]:
    """The pack's places and people whose IDs the campaign never had, parents first, so a
    pack that grew gives running campaigns its new lands (D-141). Places already in the
    campaign, and IDs it made up in play, are left as they are; a new pack place whose
    parent's ID the campaign made up beyond the map is left out, with what is in it."""
    places = {p.id: p for p in setting.places if p.id not in known}
    ordered: list[Entity] = []
    done: set[str] = set()
    added: set[str] = set()

    def visit(place: Entity) -> None:
        if place.id in done:
            return
        done.add(place.id)
        inside = place.attrs.get("inside", "")
        if (parent := places.get(inside)) is not None:
            visit(parent)
            if parent.id not in added:
                return
        elif known.get(inside):  # the campaign made up a place beyond the map with this ID
            return
        added.add(place.id)
        ordered.append(place)

    for place in places.values():
        visit(place)
    people = [
        p
        for p in setting.people
        if p.id not in known and (p.attrs.get("home") not in places or p.attrs["home"] in added)
    ]
    return ordered + people + [n for n in setting.nations if n.id not in known]


_locks: dict[Path, threading.RLock] = {}
_locks_guard = threading.Lock()
_waiting: dict[Path, Waiting] = {}
_overfull: dict[Path, Overfull] = {}
"""Typed messages with more acts than one turn plays, by campaign file, while the player
decides. In memory only, like a waiting roll: nothing has happened yet (D-270)."""
_refusals: dict[Path, tuple[int, str]] = {}
_answers: dict[Path, tuple[int, str, str]] = {}
"""The latest question to the GM per campaign: ``(turn, question, answer)``, shown until the
next turn. Not saved: a question is not a turn (D-223)."""
"""The rules' reason for the latest refused turn, shown after the page reloads (#559)."""
"""Turns paused at a waiting roll, by campaign file. Kept in memory only, under the
campaign's lock: a restart drops them and the player sends the action again (D-038)."""


_undos: dict[Path, int] = {}
"""How many turns were undone in each campaign file, so an open session that saw the
turn before the undo rebuilds its state (D-085)."""


def _campaign_lock(path: Path) -> threading.RLock:
    key = path.resolve()
    with _locks_guard:
        return _locks.setdefault(key, threading.RLock())


class CampaignBusyError(RuntimeError):
    """The campaign is already in use in this process."""


@contextmanager
def campaign_access(path: Path, *, timeout: float = -1) -> Iterator[None]:
    """Keep a campaign available across a front end's sequence of session calls.

    With a ``timeout`` in seconds, raise ``CampaignBusyError`` if the campaign stays busy."""
    lock = _campaign_lock(path)
    if not lock.acquire(timeout=timeout):
        raise CampaignBusyError
    try:
        yield
    finally:
        lock.release()


def delete_campaign(path: Path) -> None:
    """Remove a save and its SQLite sidecars without opening the database."""
    lock = _campaign_lock(path)
    if not lock.acquire(blocking=False):
        raise CampaignBusyError
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise FileNotFoundError(path)
        files = [path]
        for suffix in ("-journal", "-wal", "-shm"):
            sidecar = path.with_name(path.name + suffix)
            try:
                mode = sidecar.lstat().st_mode
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(mode):
                raise ValueError("A campaign side file is not a regular file.")
            files.append(sidecar)

        # Detach the complete save before unlinking any piece, so a failed move
        # can restore the database and sidecars together.
        staging = Path(tempfile.mkdtemp(prefix=".delete-", dir=path.parent))
        moved: list[Path] = []
        try:
            for source in files:
                source.rename(staging / source.name)
                moved.append(source)
        except OSError:
            for source in reversed(moved):
                (staging / source.name).rename(source)
            staging.rmdir()
            raise
        shutil.rmtree(staging)
        _waiting.pop(path.resolve(), None)
        _overfull.pop(path.resolve(), None)
        _refusals.pop(path.resolve(), None)
    finally:
        lock.release()


def _shared(rows: list[tuple[str, ...]]) -> tuple[str, tuple[str, ...]]:
    """The parts every row has, joined with " · ", and what each row adds to them."""
    shared = [part for part in rows[0] if all(part in row for row in rows)]
    extra = tuple(" · ".join(p for p in row if p not in shared) for row in rows)
    return " · ".join(shared), extra


class CampaignSession:
    """A campaign that is open for play. Use :meth:`open` or :meth:`create`."""

    def __init__(
        self,
        path: Path,
        ruleset: Ruleset,
        campaign_seed: int,
        player_id: str,
        state: GameState,
        providers_factory: ProvidersFactory,
        *,
        setting: SettingPack | None = None,
    ) -> None:
        self.path = path
        self.ruleset = ruleset
        if setting is not None:  # the story of the start the campaign began at (D-161)
            setting = setting.for_start((state.campaign or {}).get(START_KEY))
        self.setting = setting
        # Plotted places by the map they sit on: the site map of the nearest place above
        # them that has one, else the setting's map (None) (D-030, D-130).
        self._map_points: dict[str | None, dict[str, MapPoint]] = {}
        if setting is not None and setting.has_map_tab:
            # At this point state still holds only the player and copied places.
            ports: dict[str, list[tuple[str, ...]]] = {}
            for place in state.entities.values():
                known = market.words(place.attrs)
                if known and isinstance(ruleset, CargoHolds):
                    for around in state.place_chain(place.id):
                        ports.setdefault(around.id, []).append(known)
            # An island says it for its only port, whose own dot may be on another map.
            trade = {pid: found[0] for pid, found in ports.items() if len(found) == 1}
            for place in state.entities.values():
                position = place_position(place.attrs.get("position"))
                if place.kind == "place" and position is not None:
                    above = state.place_chain(place.id)[1:]
                    if any(p.id in setting.sites for p in above):
                        continue  # a room, drawn on its site's plan (D-339)
                    holder = next((p.id for p in above if p.id in setting.place_maps), None)
                    self._map_points.setdefault(holder, {})[place.id] = MapPoint(
                        place.id,
                        entity_title(place.attrs) or place.id,
                        place.place_description or "",
                        *position,
                        trade=trade.get(place.id, ()),
                    )
        self._campaign_seed = campaign_seed
        self._player_id = player_id
        self._state = state
        self._latest: Event | None = None
        self._round_start: GameState | None = None  # before the first press still to be told
        self._locations: dict[int, tuple[EntityView, ...]] = {}
        self._leads: dict[int, str] = {}  # the party's first character, by turn
        self._record_location(state)  # where the party starts, so turn 1 can show a move
        self._item_changes: dict[int, tuple[ItemChange, ...]] = {}
        self._providers_factory = providers_factory
        self._prompts = TurnPrompts.load()
        self._lock = _campaign_lock(path)
        self._undos = _undos.get(path.resolve(), 0)

    @classmethod
    def open(
        cls, path: Path, *, providers_factory: ProvidersFactory, data_dir: Path | None = None
    ) -> CampaignSession:
        """Load a campaign and replay its logged turns without calling any model."""
        if not path.is_file():
            raise FileNotFoundError(f"Campaign not found: {path}")
        with _campaign_lock(path), MemoryStore(path, require_campaign=True) as store:
            ruleset_id, campaign_seed, player_id, state = store.load_campaign()
            if ruleset_id not in registry.available():
                raise ValueError(f"Campaign ruleset is unavailable: {ruleset_id}")
            ruleset = load_ruleset(ruleset_id, store.campaign_rules_pack(), data_dir)
            setting_id = store.campaign_setting_id()
            setting = load_setting(setting_id, data_dir) if setting_id is not None else None
            state.has_map = setting is not None and setting.picture is not None
            if setting is not None and (added := new_pack_entities(setting, store.entity_ids())):
                added = copy.deepcopy(added)
                for entity in added:
                    roll_amounts(entity.attrs, Dice(turn_seed(campaign_seed, 0)))
                store.add_to_initial_state(added)  # the pack grew since (D-141)
                for entity in added:
                    state.add(copy.deepcopy(entity))
            _use_markets(setting, state)
            session = cls(
                path, ruleset, campaign_seed, player_id, state, providers_factory, setting=setting
            )
            session._catch_up(store)
        return session

    @classmethod
    def create(
        cls,
        path: Path,
        ruleset_id: str,
        name: str,
        seed: int | None = None,
        *,
        providers_factory: ProvidersFactory,
        setting_id: str | None = None,
        rules_pack: str | None = None,
        data_dir: Path | None = None,
        more_names: Sequence[str] = (),
        start: str | None = None,
        build: bool = False,
    ) -> CampaignSession:
        """Create and open a campaign, generating a seed when none is supplied."""
        ruleset = load_ruleset(ruleset_id, rules_pack, data_dir)
        setting = load_setting(setting_id, data_dir) if setting_id is not None else None
        campaign_seed = secrets.randbits(63) if seed is None else seed
        state = _initialize_campaign(
            path, ruleset, name, campaign_seed, setting, rules_pack, more_names, start, build
        )
        return cls(
            path, ruleset, campaign_seed, PLAYER_ID, state, providers_factory, setting=setting
        )

    def creating(self) -> str | None:
        """The first player character still being made step by step, if any (#223), or the
        new character being made after the party fell (issue #406)."""
        pcs = self._state.party or [self._player_id]
        first = next((pc for pc in pcs if CREATION in self._state.entities[pc].attrs), None)
        if first is None:
            with self._open() as store:
                record = store.successor_draft() if self._ended() else None
            first = None if record is None else record["pc"]
        return first

    def creation(self, pc: str, *, looks: bool = False) -> CreationView:
        """What the creator page shows for ``pc``. ``looks``: the library has looks for this
        game, so there is an optional page to pick one (D-358)."""
        with self._open() as store:
            successor = self._successor_record(store, pc)
            record = successor or self._record(pc)
            assert isinstance(self.ruleset, CharacterCreation)
            steps = tuple(self.ruleset.creation_steps(record["draft"]))
            past = () if successor else tuple(record.get(PAST, ()))
            if looks:
                steps += (CreationStep(LOOK, "Figure"),)
            if not successor:  # an optional last page, whatever the ruleset (D-276)
                named = tuple(person["name"] for person in past)
                steps += (CreationStep(PAST, "Your past", picked=named),)
            pcs = [pc] if successor else self._state.party or [self._player_id]
            name, look = record["draft"].get("name") or HERO, record.get(LOOK, {})
            return CreationView(
                pc, name, steps, pcs.index(pc) + 1, len(pcs), past, look.get("id", "")
            )

    def set_look(self, pc: str, look: Look | None) -> None:
        """Give the unfinished ``pc`` a look from the library, or none (D-358)."""
        with self._open() as store:
            successor = self._successor_record(store, pc)
            record = {**(successor or self._record(pc))}
            record.pop(LOOK, None)
            if look is not None:
                record[LOOK] = {"id": look.id, "words": look.words}
            if successor:
                store.set_successor_draft(record)
            else:
                self._state.entities[pc].attrs[CREATION] = record
                store.replace_initial_state(self._state)

    def looks(self) -> dict[str, str]:
        """Which look of the library each character has, by character ID."""
        with self._open():
            held = {eid: e.attrs.get(LOOK_ID) for eid, e in self._state.entities.items()}
            return {eid: look for eid, look in held.items() if isinstance(look, str)}

    def set_past(self, pc: str, rows: Sequence[tuple[str, str, str]]) -> None:
        """Keep the people from ``pc``'s past, each ``(kind, name, line)`` (D-276). Raises
        :class:`CreationError` for a row that can't be used."""
        with self._open() as store:
            record = self._record(pc)
            self._state.entities[pc].attrs[CREATION] = {**record, PAST: checked(rows)}
            store.replace_initial_state(self._state)

    def _successor_record(self, store: MemoryStore, pc: str) -> JSON | None:
        record = store.successor_draft() if self._ended() else None
        return record if record is not None and record["pc"] == pc else None

    def successors(self) -> tuple[tuple[str, str], ...]:
        """Whom the player may play on as once every player character is dead (D-055, issue
        #406): each living companion in the scene, as ``(id, name)``."""
        with self._open():
            return self._successors(self._state)

    def _successors(self, state: GameState) -> tuple[tuple[str, str], ...]:
        if not self._ended():
            return ()
        out = []
        for eid in state.scene.present:
            entity = state.entities.get(eid)
            attrs = entity.attrs if entity is not None else {}
            if attrs.get(COMPANION) is not True or attrs.get("dead"):
                continue
            if self._as_hero(attrs) is not None:
                out.append((eid, entity_title(attrs) or eid))
        return tuple(out)

    def _as_hero(self, attrs: JSON) -> JSON | None:
        ruleset = self.ruleset
        return ruleset.play_on(attrs) if isinstance(ruleset, CharacterCreation) else attrs

    def take_over(self, eid: str) -> None:
        """Play on as a living companion once every player character is dead (D-055): they
        stop being a companion and become the party. Raises ``LookupError`` for anyone else."""
        with self._open() as store:
            if self._waiting_turn() is not None:
                raise TurnWaitingError
            name = dict(self._successors(self._state)).get(eid)
            if name is None:
                raise LookupError(f"{eid} can't take up the tale")
            attrs = self._state.entities[eid].attrs
            hero = self._as_hero(attrs) or {}
            deltas = [StateDelta("set", eid, k, v) for k, v in hero.items() if attrs.get(k) != v]
            deltas += [StateDelta("remove", eid, key) for key in (COMPANION, BOND) if key in attrs]
            self._join(store, eid, f"I play on as {name}.", f"{name} takes up the tale.", deltas)

    def start_new_character(self, name: str) -> str:
        """Begin making a new player character once every player character is dead (D-055,
        issue #406). The draft is kept beside the story; finishing it records one turn."""
        name = " ".join(name.split())
        with self._open() as store:
            if not self._ended():
                raise CreationError("Your characters are still alive.")
            if not name or len(name) > 100:
                raise CreationError("Enter a name of 1 to 100 characters.")
            ruleset = self.ruleset
            if not isinstance(ruleset, CharacterCreation) or not ruleset.creation_steps({}):
                raise CreationError("This game has no character creation.")
            pc = next(f"pc{n}" for n in range(2, 1000) if f"pc{n}" not in self._state.entities)
            store.set_successor_draft({"pc": pc, "draft": {"name": name}, "n": 0, "rolls": []})
            return pc

    def _join(
        self,
        store: MemoryStore,
        pc: str,
        text: str,
        line: str,
        deltas: list[StateDelta],
        dice: Dice | None = None,
    ) -> None:
        """Record one turn in which ``pc`` becomes the party, ending any fight their fallen
        friends lost."""
        state = self._state
        deltas = [*deltas, *(StateDelta("set", old, WAS_HERO, True) for old in self._pcs())]
        deltas.append(StateDelta("set", PARTY_TARGET, "", [pc]))
        if state.fight is not None:
            deltas.append(StateDelta("set", FIGHT_TARGET, "", None))
        if pc not in state.scene.present:
            deltas.append(StateDelta("add", SCENE_TARGET, "present", pc))
        ruleset = self.ruleset
        if isinstance(ruleset, Sails) and (helm := ruleset.helm(state.to_json())) is not None:
            joined = state.copy()  # the fallen party's ship is theirs now (D-346)
            for delta in deltas:
                apply_recorded_in_place(joined, delta)
            deltas += ruleset.give_ship(joined.to_json(), helm.ship)
            ship, name = joined.entities[helm.ship], joined.entities[pc]
            what = "a hand on" if UNDER in ship.attrs else "captain of"
            line += f" {entity_title(name.attrs)} is now {what} {entity_title(ship.attrs)}."
        turn = state.turn + 1
        event = Event(
            turn,
            turn_seed(self._campaign_seed, turn),
            text,
            resolution=Resolution(True, line, deltas, {}),
            narration=line,
            rolls=list(dice.log) if dice else [],
        )
        after = _replayed(state, event)
        store.save_turn(event, [after.entities[pc]])
        self._catch_up(store)

    def create_step(self, pc: str, action: str, step: str = "", choice: str = "") -> None:
        """Make a creation choice for ``pc``: ``choose``, ``roll_rest``, ``start_over`` or
        ``finish``. Dice are seeded from the campaign and logged with the draft. Raises
        :class:`CreationError` when the rules refuse it."""
        with self._open() as store:
            if (successor := self._successor_record(store, pc)) is not None:
                return self._successor_step(store, successor, action, step, choice)
            if self._state.turn:
                raise CreationError("The campaign has already started.")
            record = copy.deepcopy(self._record(pc))
            assert isinstance(self.ruleset, CharacterCreation)
            dice = Dice(self._campaign_seed + 7919 * (self._pcs().index(pc) + 1) + record["n"])
            entity = self._state.entities[pc]
            if action == "choose":
                record["draft"] = self.ruleset.apply_creation_choice(
                    record["draft"], step, choice, dice
                )
            elif action == "roll_rest":
                record["draft"] = self.ruleset.roll_rest(record["draft"], dice)
            elif action == "start_over":
                old = record["draft"]
                record.pop(PAST, None)
                record.pop(LOOK, None)
                named = any(s.id == "name" for s in self.ruleset.creation_steps({}))
                name = old.get("name") or (None if named else entity.attrs["name"])
                record["draft"] = {
                    **({"name": name} if name else {}),
                    **({"party_size": old["party_size"]} if "party_size" in old else {}),
                }
            elif action == "finish":
                # Pieces the setting gave at the start stay (D-127); the rest of the
                # provisional sheet is replaced by the finished character.
                goal = self.setting.goal if self.setting is not None else None
                given = carried(entity.attrs).get(goal.item, 0) if goal is not None else 0
                gifts = record.get("gifts", {})  # and what the start gave, such as a ship
                sheet = _with_look(self.ruleset.finish(record["draft"]), record)
                entity.attrs = {**sheet, **gifts}
                bring_in(self._state, pc, record.get(PAST, ()), self.ruleset.clock_units())
                if goal is not None and given:
                    items = entity.attrs.setdefault(ITEMS, {})
                    items[goal.item] = items.get(goal.item, 0) + min(given, goal.given)
                if isinstance(self.ruleset, Pets):
                    for delta in self.ruleset.pets(self._state.to_json()):
                        apply_recorded_in_place(self._state, delta)
                store.replace_initial_state(self._state)
                return
            else:
                raise CreationError(f"unknown action {action!r}")
            record["n"] += 1
            record["rolls"] += [[r.label, r.sides, list(r.results)] for r in dice.log]
            entity.attrs[CREATION] = record
            store.replace_initial_state(self._state)

    def _successor_step(
        self, store: MemoryStore, record: JSON, action: str, step: str, choice: str
    ) -> None:
        """A creation step for the character made after the party fell (issue #406)."""
        assert isinstance(self.ruleset, CharacterCreation)
        record = copy.deepcopy(record)
        pc, turn = record["pc"], self._state.turn
        dice = Dice(turn_seed(self._campaign_seed, turn + 1) + 7919 * (record["n"] + 1))
        if action == "choose":
            record["draft"] = self.ruleset.apply_creation_choice(
                record["draft"], step, choice, dice
            )
        elif action == "roll_rest":
            record["draft"] = self.ruleset.roll_rest(record["draft"], dice)
        elif action == "start_over":
            record["draft"] = {"name": record["draft"].get("name") or pc}
            record.pop(LOOK, None)
        elif action == "finish":
            sheet = _with_look(self.ruleset.finish(record["draft"]), record)
            dice = Dice(turn_seed(self._campaign_seed, turn + 1))
            sheet, lines = self.ruleset.join_late(sheet, self._state.to_json(), dice)
            name = entity_title(sheet) or pc
            line = " ".join([f"{name} joins the story.", *(f"{x}." for x in lines)])
            create = StateDelta("create", pc, "", {"kind": "character", **sheet})
            self._join(store, pc, f"I play on as a new character, {name}.", line, [create], dice)
            store.set_successor_draft(None)
            return
        else:
            raise CreationError(f"unknown action {action!r}")
        record["n"] += 1
        record["rolls"] += [[r.label, r.sides, list(r.results)] for r in dice.log]
        store.set_successor_draft(record)

    def set_bond(self, pc: str, other: str, level: str, line: str) -> None:
        """The player sets ``pc``'s bond with ``other`` on the sheet: a level and a starting
        line (D-102, D-104). Before the first turn it changes the start; after that it is
        saved as a turn of its own with no model call, so undo and replay keep it. Raises
        ``ValueError`` for a bad level or line."""
        with self._open() as store:
            if self._waiting_turn() is not None:
                raise TurnWaitingError
            delta = set_bond(self._state, pc, other, level, line)
            if not self._state.turn:
                self._state = apply_recorded_delta(self._state, delta)
                # The start is as it was before anything was sailed (D-238).
                store.replace_initial_state(apply_recorded_delta(store.load_campaign()[3], delta))
                if self._latest is not None:
                    store.save_legs(self._latest, self._state.entities.values())
                return
            turn = self._state.turn + 1
            after = apply_recorded_delta(self._state.copy(), delta)
            names = [entity_title(self._state.entities[e].attrs) or e for e in (pc, other)]
            said = f"(Sheet) {names[0]}'s bond with {names[1]}: {level}."
            event = Event(turn, turn_seed(self._campaign_seed, turn), said, extracted=[delta])
            store.save_turn(event, [after.entities[pc]])
            self._catch_up(store)

    def plot_pace(self) -> str:
        """How hard the hidden plot pushes (D-277)."""
        return pace(self._state)

    def set_plot(self, chosen: str) -> None:
        """The player changes how hard the plot pushes, from today on. Saved as
        :meth:`set_bond` saves, so undo and replay keep it; before the first turn but after
        a voyage, with that voyage. Raises ``ValueError`` for an unknown choice."""
        with self._open() as store:
            if self._waiting_turn() is not None:
                raise TurnWaitingError
            units = self.ruleset.clock_units()
            deltas = set_pace(self._state, chosen, today(self._state, units) if units else 0)
            if not deltas:
                return
            if not self._state.turn:
                latest = self._latest
                if latest is not None and latest.sailed:
                    # It counts the days sailed, so it goes with that voyage, undo included.
                    last = max(n for n, leg in enumerate(latest.legs) if not leg.gear)
                    legs, done = [*latest.legs], latest.legs[last].resolution
                    done = replace(done, deltas=[*done.deltas, *deltas])
                    legs[last] = replace(legs[last], resolution=done)
                    self._latest = replace(latest, legs=legs)
                    store.save_legs(self._latest, [])
                    self._changed_past()
                else:
                    start = store.load_campaign()[3]
                    store.replace_initial_state(apply_recorded_delta(start, *deltas))
                self._state = apply_recorded_delta(self._state, *deltas)
                return
            turn = self._state.turn + 1
            said = f"Plot: {PACES[chosen][0]}"
            event = Event(turn, turn_seed(self._campaign_seed, turn), said, extracted=deltas)
            store.save_turn(event, [])
            self._catch_up(store)

    def suggest_bond(self, pc: str, other: str) -> str:
        """An AI suggestion for ``pc``'s starting line about ``other``; nothing is saved."""
        with self._lock:
            state = self._state
            if pc == other or pc not in state.party or other not in state.party:
                raise ValueError("a bond is between two of the party's player characters")
            sides = [_bond_side(state.entities[e].attrs) for e in (pc, other)]
        messages = load_prompt("bond_line", 1).render(pc=sides[0], other=sides[1])
        try:
            text = self._providers_factory("").intent.complete(messages).text
        except Exception as exc:  # any provider failure: the player can write the line
            raise ValueError("The AI could not suggest a line. Try again or write one.") from exc
        return " ".join(text.strip().strip('"').split()[:LINE_WORDS])

    def _pcs(self) -> list[str]:
        return self._state.party or [self._player_id]

    def _record(self, pc: str) -> JSON:
        if pc not in self._pcs() or CREATION not in self._state.entities[pc].attrs:
            raise KeyError(pc)
        return self._state.entities[pc].attrs[CREATION]

    def play_turn(self, text: str, actor: str | None = None) -> TurnView:
        """Run one turn and commit it, taking any waiting roll as it fell.

        Raises ``CompletionError`` or ``TurnError`` if the turn can't be
        completed; nothing is saved then and the player can try again. Raises
        :class:`TurnWaitingError` while a turn waits for the player's choice.
        """
        view = self._play(text, wait=False, actor=actor)
        assert isinstance(view, TurnView)
        return view

    def start_turn(
        self, text: str, actor: str | None = None, *, ask: bool = False
    ) -> TurnView | WaitingView | Overfull:
        """Like :meth:`play_turn`, but stop when the player's roll offers choices (D-038).

        With ``ask``, a message with more acts than one turn plays comes back unplayed
        (D-270). Sent again without it, it is played from the same reading."""
        return self._play(text, wait=True, actor=actor, ask=ask)

    def overfull(self) -> Overfull | None:
        """The message the player is asked about, while nothing was played since (D-270)."""
        with self._open():
            return self._asked_about()

    def _asked_about(self) -> Overfull | None:
        asked = _overfull.get(self.path.resolve())
        return asked if asked and asked.state.to_json() == self._state.to_json() else None

    def _play(
        self,
        text: str,
        *,
        wait: bool,
        actor: str | None,
        pressed: tuple[str, str | None] | None = None,
        ask: bool = False,
    ) -> TurnView | WaitingView | Overfull:
        with self._open() as store:
            if self._ended():
                raise CampaignEndedError
            if self._waiting_turn() is not None:
                raise TurnWaitingError
            action = None
            if pressed is not None:
                actor = actor or self._due(self._state)
                state = self._state.to_json()
                action = self.ruleset.press(actor, *pressed, state)
                panel = self.ruleset.panel(actor, state)
                button = (
                    next((b for b in panel.buttons if b.id == pressed[0]), None) if panel else None
                )
                if button is not None and button.intent:
                    option = dict(button.options).get(pressed[1])
                    text = f"{button.label} ({option})" if option else button.label
                    action = None  # the GM judges the scene via the ordinary intent step
            pipeline = self._pipeline(store, text)
            seed = turn_seed(self._campaign_seed, self._state.turn + 1)
            if not wait:
                return self._after(pipeline.run(text, self._state, seed, actor, action))
            key = self.path.resolve()
            asked = self._asked_about()
            same = asked is not None and (asked.player_input, asked.actor) == (text, actor)
            reading = asked.reading if asked and same else None
            result = pipeline.start(
                text, self._state, seed, actor, action, ask=ask, reading=reading
            )
            if isinstance(result, Overfull):
                _overfull[key] = result
                return result
            _overfull.pop(key, None)
            return self._after(result)

    def telling_due(self) -> bool:
        """Whether a round has ended, or something big happened, that the GM has still to
        tell (D-253)."""
        with self._open() as store:
            return self._telling_due(store)

    def _telling_due(self, store: MemoryStore) -> bool:
        if self._round_start is None or self._waiting_turn() is not None:
            return False
        results = [e.resolution for e in told_and_untold(store, 1)[1] if e.resolution]
        return tells_now(self.ruleset, self._round_start, self._state, results)

    def tell(self) -> TurnView:
        """The GM tells the fight presses since the last telling, as a turn of its own
        (D-253). Also after the last player character fell. Raises ``LookupError`` when no
        telling is due, and what :meth:`play_turn` raises when the model fails; the presses
        are saved either way."""
        with self._open() as store:
            if not self._telling_due(store):
                raise LookupError("nothing is waiting to be told")
            seed = turn_seed(self._campaign_seed, self._state.turn + 1)
            view = self._after(self._pipeline(store, "").tell(self._state, seed))
            assert isinstance(view, TurnView)
            return view

    def panel(self, actor: str | None = None) -> Panel | None:
        """The fight panel for ``actor``, if any. By default it is for the character whose turn
        it is in a fight, else the first player character."""
        with self._open():
            state = self._state
        actor = actor or self._due(state)
        raw = state.to_json()
        panel = self.ruleset.panel(actor, raw)
        if panel is None:
            return None
        return replace(panel, buttons=tuple(self._with_roll(b, actor, raw) for b in panel.buttons))

    def _with_roll(self, button: Button, actor: str, state: JSON) -> Button:
        """The button with the roll a press makes, when the ruleset can tell (D-165): one
        short line and its reasons, what every option shares on the button, the rest on
        each option. An attack's chance to hit stands in place of its roll (D-280)."""
        if not button.enabled or button.intent:
            return button
        values = [value for value, _ in button.options] or [None]
        previews = [self._preview(actor, button.id, value, state) for value in values]
        if not any(previews):  # no roll to tell: the button's own prices and amounts stay
            return button
        rolls, roll_extra = _shared([p.parts if p else () for p in previews])
        whys, why_extra = _shared([p.reasons if p else () for p in previews])
        return replace(
            button,
            roll=rolls,
            option_rolls=roll_extra if button.options and any(roll_extra) else (),
            why=whys,
            option_whys=why_extra if button.options and any(why_extra) else (),
        )

    def _preview(
        self, actor: str, button: str, option: str | None, state: JSON
    ) -> RollPreview | None:
        roll = None
        if isinstance(self.ruleset, RollPreviews):
            roll = self.ruleset.roll_preview(actor, button, option, state)
        if isinstance(self.ruleset, HitChances):
            chance = self.ruleset.hit_chance(actor, button, option, state)
            if chance is not None:  # a short count such as "bane" stays beside it
                count = roll.parts[1:] if roll else ()
                return RollPreview((f"{chance.percent}% to hit", *count), chance.reasons)
        return roll

    def in_fight(self) -> bool:
        """Whether a fight is underway, in any ruleset (#181)."""
        with self._open():
            return self._state.fight is not None

    def turn_of(self) -> str | None:
        """The player character whose turn it is in a fight, or ``None`` (D-044)."""
        with self._open():
            return self.ruleset.turn_of(self._state.to_json())

    def _due(self, state: GameState) -> str:
        return self.ruleset.turn_of(state.to_json()) or state.pcs(self._player_id)[0]

    def press_turn(
        self, button: str, option: str | None = None, actor: str | None = None
    ) -> TurnView | WaitingView:
        """Play a turn from a fight panel button. Raises ``IntentError`` for a button the
        panel doesn't offer or has greyed out (D-035)."""
        panel = self.panel(actor)
        label = (
            next((b.label for b in panel.buttons if b.id == button), button) if panel else button
        )
        if button.startswith("ability:"):  # a Use button in the Abilities drawer (D-093)
            label = f"I use {button.removeprefix('ability:')}"
        elif button.startswith("cast:"):  # a Cast button in the same drawer (D-101)
            label = f"I cast {button.removeprefix('cast:')}"
        elif button.startswith("gear:"):  # Take in hand or Put away in the Items drawer (#582)
            label = self._gear_label(button, actor)
        elif button == WALK_TO:  # a click on a square of the board (D-259)
            label = f"Walk to {option}"
        return self._play(label, wait=True, actor=actor, pressed=(button, option))

    @property
    def ended(self) -> bool:
        """Whether the campaign is over: the story stays readable, but no turn can be played."""
        with self._open():
            return self._ended()

    def _ended(self) -> bool:
        return self.ruleset.campaign_over(self._state.to_json(), self._state.pcs(self._player_id))

    def waiting(self) -> WaitingView | None:
        """The turn waiting for the player's choice, if any."""
        with self._open():
            waiting = self._waiting_turn()
            return None if waiting is None else self._waiting_view(waiting)

    def choose(
        self, choice: str | None, option: str | None = None, text: str = ""
    ) -> TurnView | WaitingView:
        """Go on from the waiting roll with a choice's ``id``, or ``None`` to go on.

        Raises ``LookupError`` when no turn waits and ``IntentError`` for a pick
        that isn't offered.
        """
        return self._go_on(choice, option, text)

    def _go_on(self, choice: str | None, option: str | None, text: str) -> TurnView | WaitingView:
        with self._open() as store:
            waiting = self._waiting_turn()
            if waiting is None:
                raise LookupError("no turn is waiting")
            pick = None if choice is None else Pick(choice, option, text)
            pipeline = self._pipeline(store, text or waiting.player_input)
            return self._after(pipeline.resume(waiting, pick))

    def _pipeline(self, store: MemoryStore, text: str) -> TurnPipeline:
        providers = self._providers_factory(text)
        pipeline = TurnPipeline(self.ruleset, providers, store, self._prompts, self._player_id)
        if self.setting is not None:
            use_setting(pipeline, self.setting, self._state)
        pipeline.campaign_seed = self._campaign_seed
        pipeline.round_start = self._round_start
        return pipeline

    def refusal(self, turn: int) -> str | None:
        """The rules' reason the action of ``turn`` was refused, if this server saw it."""
        kept = _refusals.get(self.path.resolve())
        return kept[1] if kept and kept[0] == turn else None

    def _waiting_turn(self) -> Waiting | None:
        """The waiting turn, if it still follows the latest saved turn. Call under the lock."""
        key = self.path.resolve()
        waiting = _waiting.get(key)
        if waiting is not None and waiting.state.turn != self._state.turn:
            del _waiting[key]  # another session saved a turn since
            waiting = None
        return waiting

    def _after(self, result: TurnResult | Waiting) -> TurnView | WaitingView:
        """Keep a waiting turn, or commit a finished one and show it. Call under the lock."""
        key = self.path.resolve()
        if isinstance(result, Waiting):
            _waiting[key] = result
            return self._waiting_view(result)
        _waiting.pop(key, None)
        party = self._state.party or [self._player_id]
        before = {pc: self._things(self._state, pc) for pc in party}
        self._item_changes[result.event.turn] = self._changed(result.state, before)
        self._round_start = round_starts(result.event, self._state, self._round_start)
        self._state, self._latest = result.state, result.event
        self._record_location(result.state)
        view = replace(
            self._view(result.event),
            facts_saved=result.facts_saved,
            rejected=tuple(result.dropped),
            player_rolled=any(
                roll.results for roll in result.event.rolls[result.pre_rolls : result.action_rolls]
            ),
        )
        _refusals.pop(key, None)  # a turn number can come back after an undo
        if result.refusal:
            _refusals[key] = (result.event.turn, refusal_message(result.refusal))
            view = replace(view, intent_error=_refusals[key][1])
        elif result.intent_error is not None:
            view = replace(view, intent_error=INTENT_ERROR_MESSAGE)
        elif result.resolution_failed:
            view = replace(view, intent_error=RULES_ERROR_MESSAGE)
        return view

    def _waiting_view(self, waiting: Waiting) -> WaitingView:
        resolution = waiting.resolution
        if waiting.phase == "before":  # only the foes who go first have rolled (#565)
            details = {**resolution.details, "pre_rolls": len(waiting.dice.log)}
            resolution = replace(resolution, details=details)
        so_far = Event(
            turn=waiting.turn,
            seed=waiting.seed,
            player_input=waiting.player_input,
            action=waiting.action,
            resolution=resolution,
            rolls=list(waiting.dice.log),
            llm_calls=waiting.calls,
        )
        # What was left out is known once the turn is played.
        seen = replace(self._view(so_far), unread=())
        if not resolution.summary:  # the turn itself is still to come: nothing to report yet
            seen = replace(seen, result="")
        return WaitingView(seen, waiting.choices, defence=waiting.defence)

    def latest(self) -> TurnView | None:
        """The most recent turn, or None before the first turn."""
        with self._open():
            latest = self._latest
        return None if latest is None or latest.turn == 0 else self._view(latest)

    def latest_rolls(self) -> TurnRolls | None:
        """The dice rolled on the most recent turn, or None before the first turn."""
        view = self.latest()
        return None if view is None else TurnRolls(view.turn, view.rolls)

    def history(self, limit: int | None = None) -> list[TurnView]:
        """Played turns, oldest first; only the last ``limit`` if given."""
        if limit is not None and limit <= 0:
            return []
        with self._open() as store:
            if limit is None:
                events = list(store.iter_events())
            else:
                events = store.recent_events(limit)[::-1]
        return [self._view(event) for event in events]

    def latest_turns(self, limit: int) -> list[TurnView]:
        """The last ``limit`` turns, oldest first. Presses in a fight that a turn tells are
        its ``steps``; those still to be told follow on their own and don't count (D-253)."""
        with self._open() as store:
            events: list[Event] = []
            while sum(not untold(e) for e in events) <= limit and (
                more := store.recent_events(limit + 6, len(events))
            ):
                events += more
        turns: list[TurnView] = []
        steps: list[TurnView] = []
        for event in reversed(events):
            view = self._view(event)
            if untold(event):
                steps.append(view)
            elif event.narration:
                turns.append(replace(view, steps=tuple(steps)))
                steps = []
            else:
                turns.append(view)
        return turns[-limit:] + steps

    def story(self, page: int = 1, per_page: int = 50) -> StoryPage:
        """One page of every played turn, newest first. Pages are numbered from 1."""
        if page < 1 or per_page < 1:
            raise ValueError("page and per_page must be positive")
        with self._open() as store:
            total = store.usage_totals().turns
            events = store.recent_events(per_page, (page - 1) * per_page)
        return StoryPage(
            turns=tuple(self._view(event) for event in events),
            page=page,
            pages=max(1, -(-total // per_page)),
            total_turns=total,
        )

    def last_time(self) -> str:
        """The newest story so far (D-085), for the "Last time" recap on return (#868).
        Empty before the first one is written. No model call."""
        with self._open() as store:
            return latest_story(store, store.usage_totals().turns)

    def ask(self, question: str) -> str:
        """Answer a question to the GM outside the story (D-223): no turn, no dice, no time
        passes, nothing saved. Raises ``CompletionError`` if the model fails."""
        with self._open() as store:
            if self._ended():
                raise CampaignEndedError
            answer = self._pipeline(store, question).answer(self._state, question, _for_player)
            _answers[self.path.resolve()] = (self._state.turn, question, answer)
        return answer

    def asked(self) -> tuple[str, str] | None:
        """The question asked since the latest turn and its answer, if this server saw it."""
        kept = _answers.get(self.path.resolve())
        return (kept[1], kept[2]) if kept and kept[0] == self._state.turn else None

    def usage(self) -> UsageView:
        """Turns played and model cost and tokens summed over the campaign."""
        with self._open() as store:
            totals = store.usage_totals()
        return UsageView(totals.turns, totals.cost, totals.tokens)

    def narrator_input(self, turn: int | None = None) -> NarratorView | None:
        """What the narrator saw on ``turn`` (default: the latest).

        None before the first turn, and for a turn saved without it.
        """
        with self._open() as store:
            turn = self._state.turn if turn is None else turn
            recorded = store.narrator_input(turn) if turn > 0 else None
        return None if recorded is None else _narrator_view(turn, recorded)

    def scene_now(self) -> SceneView:
        """Where the player is and who is present now, shown "Name (id)" or "label (id)".

        See D-018 and D-025.
        """
        with self._open():
            state = self._state

        location = state.scene.location
        return SceneView(
            turn=state.turn,
            location=None if location is None else _entity_view(state, location).display_name,
            present=tuple(_entity_view(state, eid).display_name for eid in state.scene.present),
        )

    def scene_snapshot(self) -> SceneSnapshot:
        """Read the scene and entity identities together for display or checks."""
        with self._open():
            state = self._state
        location = state.scene.location

        pcs = state.party or [self._player_id]
        extra = self.ruleset if isinstance(self.ruleset, ExtraBars) else None

        fighting = fighters(state.fight)
        fight = state.fight if isinstance(state.fight, dict) else {}

        def view(eid: str) -> EntityView:
            entity = state.entities.get(eid)
            health = self.ruleset.health(entity.to_json()) if entity else None
            bars = extra.bars(entity.to_json()) if extra and entity and eid in pcs else ()
            ally = bool(entity and entity.attrs.get(COMPANION) is True)
            return replace(
                _entity_view(state, eid),
                health=health,
                bars=bars,
                foe=_foe(state, eid, pcs),
                companion=ally,
                dead=dead(state, eid),
            )

        def shown(eid: str) -> bool:
            """The dead leave the bar once they are out of the fight (issue #537). A start
            foe hiding until a later round stays off it before play starts and while the
            fight keeps it waiting (``late``), until it springs out (D-208)."""
            entity = state.entities.get(eid)
            if entity is not None and entity.attrs.get(START_JOINS):
                if eid in fight.get("late", {}) or (state.turn == 0 and not fight):
                    return False
            return eid in pcs or eid in fighting or not dead(state, eid)

        return SceneSnapshot(
            turn=state.turn,
            location=None if location is None else _entity_view(state, location),
            present=tuple(view(eid) for eid in state.scene.present if shown(eid)),
            entities=tuple(view(eid) for eid in state.entities),
            place_chain=_place_views(state),
            place_ancestors={
                entity.id: tuple(parent.id for parent in state.place_chain(entity.id)[1:])
                for entity in state.entities.values()
                if entity.kind == "place" and "inside" in entity.attrs
            },
            player=view(state.pcs(self._player_id)[0]),
            clock=clock_label(state.clock, self.ruleset.clock_units()),
            clock_part=clock_part(state.clock, self.ruleset.clock_units()),
            threat=threat_line(state, self.setting.threats) if self.setting else None,
        )

    def hex_view(self) -> HexView | None:
        """The hex board of the fight in progress and where each marker is, if any."""
        if not isinstance(self.ruleset, HexBoards):
            return None
        with self._open():
            state = self._state
            data = self.ruleset.hex_board(state.to_json())
        if data is None:
            return None
        there = data["markers"]
        # With those that are gone, so that a mark stays the same (as in ``board_view``).
        fleet = {*there, *data.get("lost", ())}
        names = {e: entity_title(at.attrs) or e for e, at in state.entities.items() if e in fleet}
        marks = _marks(names, {eid for eid, m in there.items() if m.get("party")})
        markers = []
        for eid, m in there.items():
            at = hexes.parse_hex(str(m.get("at", "")))
            if at is None or eid not in names:
                continue
            party, look = bool(m.get("party")), str(m.get("look") or "")
            markers.append(
                HexMarker(eid, names[eid], marks[eid], party, at, int(m["facing"]), look)
            )
        board = HexBoard.from_json(data["board"])
        return HexView(board, tuple(markers), str(data.get("note") or ""))

    def board_view(self) -> BoardView | None:
        """The fight board and who stands where, when the fight in progress is on one."""
        if not isinstance(self.ruleset, FightBoards):
            return None
        with self._open():
            state = self._state
            view = self.ruleset.fight_board(state.to_json())
        if view is None:
            return None
        data, positions = view
        board = Board.from_json(data)
        party = set(data.get("party", []))
        # In an order that no turn changes and with the fallen, so that a mark stays the same.
        there = {*positions, *party, *(data.get("lying") or {})}
        names = {e: entity_title(at.attrs) or e for e, at in state.entities.items() if e in there}
        marks = _marks(names, party)
        reach = data.get("reach") or {}
        markers = [
            BoardMarker(eid, names[eid], marks[eid], eid in party, square, eid in reach)
            for eid, square in positions.items()
            if eid in names
        ]
        reach_squares = frozenset(tuple(sq) for found in reach.values() for sq in found)
        picture = (
            board.picture is not None
            and self.setting is not None
            and any(b.id == board.id and b.picture for b in self.setting.boards)
        )
        size, unit = int(data.get("size", 2)), str(data.get("unit", "m"))
        return BoardView(board, tuple(markers), reach_squares, size, picture, unit)

    def fight_data(self, since: int | None = None, actor: str | None = None) -> JSON:
        """The fight on a square board as data for a 3D view, with what happened after turn
        ``since``, or on the last turn (D-254). A turn that waits for the player's choice is
        shown as far as it has come, and nothing can be pressed meanwhile (D-259). See
        :mod:`aigm.session.fight_data`."""
        with self._open() as store:
            state = self._state
            since = state.turn - 1 if since is None else since
            count = min(max(0, state.turn - since), FIGHT_EVENTS)
            events = [e for e in store.recent_events(count) if e.turn > since][::-1]
            waiting = self._waiting_turn()
        if waiting is not None:
            so_far = waiting.resolution
            state = waiting.acting_state if waiting.lead and waiting.acting_state else state
            state = apply_deltas(state, so_far.deltas)
            events.append(Event(waiting.turn, waiting.seed, "", resolution=so_far))
        pcs = state.pcs(self._player_id)
        data = fight_data(self.ruleset, state, pcs, events, actor)
        if waiting is not None:
            data |= {"reach": [], "targets": {}}
        # The map holds names; which setting's looks go with them is said beside it.
        return {**data, **self._surroundings(state)}

    def scene_data(self) -> JSON:
        """Where the party is and who is there as data for a 3D view, in a fight or not
        (D-347). The people are those the Play page lists. See
        :mod:`aigm.session.scene_data`."""
        with self._lock:  # both looks are at the same turn
            seen = self.scene_snapshot()
            state = self._state
        party = {*(state.party or [self._player_id])}
        people = [
            {
                "id": who.id,
                "name": who.title,
                "party": who.id in party,
                "companion": who.companion,
                "foe": who.foe,
                "down": who.dead or (who.health is not None and who.health[0] <= 0),
            }
            for who in seen.present
        ]
        fight = state.fight is not None
        return {"turn": state.turn, "fight": fight, "people": people, **self._surroundings(state)}

    def _surroundings(self, state: GameState) -> JSON:
        pack = self.setting
        atlas, climate = (pack.atlas, pack.climate) if pack is not None else (None, None)
        where = surroundings(self.ruleset, state, atlas, climate, self._campaign_seed)
        return {"setting": pack.id if pack is not None else "", "scene": where}

    def board_picture(self, board_id: str) -> tuple[bytes, str] | None:
        return self.setting.read_board_picture(board_id) if self.setting is not None else None

    def _points(self, holder: str | None, state: GameState) -> dict[str, MapPoint]:
        """The plotted places on one map: the pack's, and on the setting's own map the
        places made in play that code put on its world map (D-217)."""
        # One the party has yet to hear of stays off it (D-303, D-345), unless they are there.
        here = {p.id for p in state.place_chain(state.scene.location)}
        off = {pid for pid in state.entities if pid not in here and unheard(state, pid)}
        points = {p: at for p, at in self._map_points.get(holder, {}).items() if p not in off}
        atlas = self.setting.atlas if self.setting is not None else None
        if holder is not None or atlas is None or len(atlas.maps) != 1:
            return points  # a picture lines up with one grid only
        (world,) = atlas.maps.values()
        made = dict(points)
        column = world.percent((1, 0))[0] - world.percent((0, 0))[0]
        for entity in state.entities.values():
            place = entity.kind == "place" and entity.id not in off
            found = locate(state, atlas, entity.id, known=True) if place else None
            if found is not None and entity.id not in made and AT in entity.attrs:
                area = entity.attrs.get(AREA) if vague(state, entity.id) else None
                made[entity.id] = MapPoint(
                    entity.id,
                    entity_title(entity.attrs) or entity.id,
                    entity.place_description or "",
                    *world.percent(found[1]),
                    made=True,
                    radius=column * area["radius"] if isinstance(area, dict) else 0.0,
                    pieces=piece_count(state, entity.id),
                    held=tuple(torn[1]) if (torn := torn_map(state, entity.id)) else (),
                )
        return made

    def _walked(self, event: Event, start: str, to: str) -> str:
        """How long the party walked in ``event``, in words, when it did."""
        ticks = walk_time(self.ruleset, self._state, start, to)
        walked = ticks and walk_deltas(ticks)[0] in event.extracted
        return on_foot(ticks, self.ruleset.clock_units()) if walked else ""

    def map_view(self, *, whole: bool = False) -> MapView | None:
        """The map of the site the party is at, or the setting's map when there is none or
        ``whole`` asks for it (D-030, D-130), with its plotted places and current marker."""
        setting = self.setting
        if setting is None or not setting.has_map_tab:
            return None
        with self._open():
            chain = self._state.place_chain(self._state.scene.location)
            beyond = self._state.beyond_map()
            found = [
                MapPoint(e.id, entity_title(e.attrs) or e.id, e.place_description or "", 0, 0)
                for e in self._state.entities.values()
                if e.kind == "place" and e.attrs.get("beyond") is True
            ]
            open_jobs = jobs(self._state, OPEN)
            leads = {j: self._state.place_chain(job.get("place")) for j, job in open_jobs.items()}

        def marks(shown: Collection[str]) -> dict[str, tuple[str, ...]]:
            """Each open job's goal under the most specific place of its chain shown here."""
            goals: dict[str, tuple[str, ...]] = {}
            for jid, places in leads.items():
                if at := next((p.id for p in places if p.id in shown), None):
                    goals[at] = (*goals.get(at, ()), open_jobs[jid]["goal"])
            return goals

        beyond = beyond and setting.picture is not None  # past the setting's map (D-141)
        if beyond and not whole:
            here = chain[0].id
            found = sorted(found[::-1], key=lambda p: p.id != here)  # here, then newest
            return MapView(
                "Beyond the map",
                (),
                None,
                other=setting.name,
                found=tuple(found),
                jobs=marks({p.id for p in found}),
            )
        inside = site_of(self._state, setting.sites)
        if inside is not None and not whole:
            plan = room_plan(self._state, inside, setting.sites[inside])
            return MapView(
                entity_title(self._state.entities[inside].attrs) or inside,
                (),
                None,
                place=inside,
                other=self._around(chain),
                jobs=marks({room.id for room in plan.rooms}),
                plan=plan,
            )
        whole = whole and inside is None  # from a room, the next map is the one around it
        site = next((place for place in chain if place.id in setting.place_maps), None)
        if site is None and setting.picture is None:
            return None
        shown = None if site is None or (whole and setting.picture is not None) else site
        points = self._points(shown.id if shown else None, self._state)
        marker = next((points[place.id] for place in chain if place.id in points), None)
        rooms = entity_title(self._state.entities[inside].attrs) or inside if inside else None
        if shown is None:
            other = entity_title(site.attrs) or site.id if site is not None else rooms
            return MapView(
                setting.name,
                tuple(points.values()),
                marker,
                setting.show_dots,
                None,
                None if beyond else other,
                beyond=beyond,
                jobs=marks(points),
                around=inside is not None,
            )
        units, here = self.ruleset.clock_units(), self._state.scene.location
        points = {  # with the walk there, on a map to scale (D-335)
            pid: replace(
                point, walk=on_foot(walk_time(self.ruleset, self._state, here, pid), units)
            )
            for pid, point in points.items()
        }
        marker = points[marker.id] if marker is not None else None
        other = rooms or (setting.name if setting.picture is not None else None)
        name = entity_title(shown.attrs) or shown.id
        return MapView(
            name,
            tuple(points.values()),
            marker,
            True,
            shown.id,
            other,
            jobs=marks(points),
            around=inside is not None,
        )

    def _around(self, chain: Sequence[Entity]) -> str | None:
        """The name of the map around the site whose rooms the party is in, if any."""
        setting = self.setting
        if setting is None:
            return None
        place = next((p for p in chain if p.id in setting.place_maps), None)
        if place is not None:
            return entity_title(place.attrs) or place.id
        return setting.name if setting.picture is not None else None

    # --- sailing freely (D-238) ---

    def _sea(self) -> Sea | None:
        atlas = self.setting.atlas if self.setting is not None else None
        legs = self._latest.sailed if self._latest is not None else ()
        refusal = ""
        party = self._state.party or [self._player_id]
        if any(CREATION in self._state.entities[pc].attrs for pc in party):
            refusal = "The characters are not ready yet"
        elif self._ended():
            refusal = "The campaign has ended"
        elif self._waiting_turn() is not None:
            refusal = "A roll waits in the story"
        pcs = self._state.pcs(self._player_id)
        return world_of(self.ruleset).sea(
            self.ruleset,
            self._state,
            atlas,
            pcs,
            legs[-1] if legs else None,
            refusal,
            self._campaign_seed,
        )

    def _ready_sea(self, clock: int) -> Sea:
        """The ship ready for an order given at ``clock``. Raises :class:`IntentError` when it
        can't sail or the game has moved on since."""
        sea = self._sea()
        if sea is None:
            raise IntentError("the party has no ship to sail here")
        if self._state.clock != clock:
            raise IntentError("the game has moved on; load the map again")
        return sea

    def sea_view(self) -> SeaView | None:
        """The party's ship on the setting's map, or ``None`` when it can't sail freely."""
        with self._open():
            sea = self._sea()
            return sea.view() if sea is not None else None

    def plot(self, order: Order, clock: int) -> CourseView:
        """The course an order means. Nothing is sailed or saved."""
        with self._open():
            return self._ready_sea(clock).plot(order)

    def voyage(self, order: Order, clock: int) -> VoyageView:
        """The voyage an order leads to, up to its first event. Nothing is saved until the
        browser has played it and :meth:`stop_ship` is told when it stopped."""
        with self._open():
            return self._ready_sea(clock).voyage(order)

    def stop_ship(self, order: Order, clock: int, until: int) -> tuple[str, ...]:
        """Sail an order from ``clock`` to ``until`` and save it with the latest turn. No
        model is called. Returns what happened, in plain sentences."""
        with self._open() as store:
            sea = self._ready_sea(clock)
            passage, _ = sea.passage(order, until)
            state, leg, touched = sea.sailed(passage)
            latest = self._latest or Event(0, self._campaign_seed)  # before the first turn
            event = replace(latest, legs=[*latest.legs, leg])
            store.save_legs(event, [state.entities[eid] for eid in touched])
            self._state, self._latest = state, event
            self._changed_past()
            return passage_text(passage.resolution)

    def _changed_past(self) -> None:
        """Tell other sessions of this campaign that a saved turn changed, so they replay."""
        key = self.path.resolve()
        _undos[key] = self._undos = _undos.get(key, 0) + 1

    def pin_job(self, job: str) -> None:
        """Pin an accepted job on top of the Jobs drawer, or unpin with ``""`` (issue #585).
        Kept beside the story, not in it (D-172). Raises ``ValueError`` for any other job."""
        with self._open() as store:
            if job and job not in jobs(self._state, ("accepted",)):
                raise ValueError("Only a job the party has accepted can be pinned.")
            store.set_pinned_job(job or None)

    def _job_link(self, state: GameState, place: str | None) -> tuple[str, bool] | None:
        """``(place ID, whole)`` for a job's place: the most specific place of its chain
        plotted on the site map the party is at, else on the setting's map, if any."""
        setting = self.setting
        if setting is None or not setting.has_map_tab or state.beyond_map():
            return None
        here = state.place_chain(state.scene.location)
        site = next((p.id for p in here if p.id in setting.place_maps), None)
        whole = self._points(None, state) if setting.picture is not None else {}
        near = self._points(site, state) if site is not None else {}
        if (inside := site_of(state, setting.sites)) is not None:  # the plan, then around it
            whole = near or whole
            near = {r.id: r for r in room_plan(state, inside, setting.sites[inside]).rooms}
        for p in state.place_chain(place):
            if p.id in near:
                return p.id, False
            if p.id in whole:
                return p.id, True
        return None

    def _job_views(self, state: GameState) -> tuple[JobView, ...]:
        """Every job: the pinned one first, then accepted, offered, done, failed and dropped
        (D-064)."""
        order = ("accepted", "offered", *(s for s in STATUSES if s not in OPEN))
        with self._open() as store:
            pinned = store.pinned_job()
        views = []
        for jid, job in jobs(state).items():
            giver = state.entities.get(job["giver"])
            place = state.entities.get(job.get("place") or "")
            views.append(
                JobView(
                    jid,
                    (entity_title(giver.attrs) if giver else None) or job["giver"],
                    job["goal"],
                    job["asked"],
                    job["reward"],
                    job["status"],
                    tuple((s["text"], s["done_when"], s["done"]) for s in job["steps"]),
                    job.get("reason", ""),
                    (entity_title(place.attrs) or place.id) if place else None,
                    self._job_link(state, job.get("place")),
                    jid == pinned and job["status"] == "accepted",
                    next_step(job),
                )
            )
        return tuple(sorted(views, key=lambda v: (not v.pinned, order.index(v.status))))

    def people(self) -> list[PersonView]:
        """Everyone the player has met, newest first: anyone who has been in the scene with
        them, so code keeps a last known place for them. Hidden fields stay out (D-032)."""
        with self._open():
            state = self._state
        pcs = set(state.pcs(self._player_id))
        people = []
        for eid, entity in state.entities.items():
            place_id = entity.attrs.get(LAST_PLACE)
            if entity.kind != "character" or eid in pcs or not isinstance(place_id, str):
                continue
            seen = _for_player(entity.attrs)
            place = state.entities.get(place_id)
            description = seen.get("description")
            role = seen.get("role")
            if isinstance(description, str) and not matters(entity.attrs):
                description = shortened(description)  # one short line until they matter (D-152)
            people.append(
                PersonView(
                    eid,
                    entity_title(seen) or eid,
                    entity_title(place.attrs) if place else None,
                    self.ruleset.health(entity.to_json()),
                    description if isinstance(description, str) else "",
                    role.strip() if isinstance(role, str) and role.strip() else None,
                    _foe(state, eid, pcs),
                    dead(state, eid),
                    tuple(
                        self._memory(state, m)
                        for m in sorted(
                            [*memories(state, eid), *shared(state, eid)],
                            key=lambda m: -m.get("turn", 0),
                        )
                    ),
                )
            )
        return people[::-1]

    def _memory(self, state: GameState, memory: JSON) -> tuple[str, str]:
        place = state.entities.get(memory.get("place") or "")
        day = clock_label(memory.get("at", 0), self.ruleset.clock_units()[-1:])
        where = [entity_title(place.attrs) if place else None, day]
        return memory["what"], " · ".join(filter(None, where))

    def nations(self) -> list[NationView]:
        """The setting's nations and how each stands with the party (D-256)."""
        with self._open():
            found = nations({eid: e.attrs for eid, e in self._state.entities.items()})
        rules, names = self.ruleset, {nid: str(n["name"]) for nid, n in found.items()}
        return [
            NationView(
                names[nid],
                step(group_score(nation)),
                rules.nation_means(nation, names) if isinstance(rules, NationRules) else (),
            )
            for nid, nation in found.items()
        ]

    def summary(self) -> SessionSummary:
        with self._open() as store:
            opening = store.opening()
            state = self._state
            waiting = self._waiting_turn() is not None
        lead = state.pcs(self._player_id)[0]  # a successor leads once the first fell (#406)
        player = state.entities.get(lead)
        sheet = _for_player(player.attrs) if player else {}
        hints: dict[str, str] = {}
        if isinstance(self.ruleset, ItemHints):
            for pc in state.party or [self._player_id]:
                for item in carried(state.entities[pc].attrs):
                    if (line := self.ruleset.item_hint(item)) is not None:
                        hints[item] = line
        return SessionSummary(
            item_hints=hints,
            terms=self.ruleset.terms() if isinstance(self.ruleset, Terms) else {},
            sheets=tuple(self._sheet(state, pc) for pc in state.pcs(self._player_id)),
            ruleset_id=self.ruleset.id,
            ruleset_name=self.ruleset.name,
            turn=state.turn,
            scene=without_pace(state.scene.summary),
            player_name=entity_title(sheet) or lead,
            sheet=sheet,
            party=tuple(self._party(state)) if state.party else (),
            player_id=lead,
            jobs=self._job_views(state),
            rumors=(
                *(
                    (*rumor, None)
                    for rumor in heard_rumors(state, self.setting.rumors if self.setting else ())
                ),
                *made_rumors(state),
            ),
            abilities=self._abilities(state, waiting),
            bonds=_bond_views(state),
            loot=loot_view(state, self.ruleset, state.pcs(self._player_id), lead),
            special_items=carried_finds(state, self.ruleset, state.pcs(self._player_id)),
            gear=self._gear(state),
            details=_details(state, state.pcs(self._player_id)),
            open_question=open_about(state, state.turn + 1) is not None,
            sailed=_sailed(opening) if opening else (),
        )

    def _gear_label(self, button: str, actor: str | None) -> str:
        """The story line for an Items drawer or Inventory button: its label and the item's
        name."""
        with self._open():
            state = self._state
        moves = self._gear_moves(actor or self._due(state), state.to_json())
        return next((f"{m.label}: {name}" for m, name in moves if m.id == button), button)

    def _gear_moves(self, pc: str, raw: JSON) -> list[tuple[Button, str]]:
        """Each button for a hero's things, in the Items drawer or on the Inventory page, with
        the name of its thing."""
        if isinstance(self.ruleset, GearSlots):
            slots = self.ruleset.gear_view(pc, raw).slots
            return [(r.move, r.name) for _, rows in slots for r in rows if r.move]
        if isinstance(self.ruleset, Inventory):
            page = self.ruleset.gear_page(pc, raw)
            things = (*(p.item for p in page.body if p.item), *page.pack)
            return [(m, t.name) for t in things for m in t.moves]
        return []

    def _gear(self, state: GameState) -> dict[str, GearView]:
        if not isinstance(self.ruleset, GearSlots):
            return {}
        raw = state.to_json()
        return {pc: self.ruleset.gear_view(pc, raw) for pc in state.pcs(self._player_id)}

    def _abilities(self, state: GameState, waiting: bool = False) -> tuple[AbilityOwner, ...]:
        if not isinstance(self.ruleset, AbilityLists):
            return ()
        raw = state.to_json()
        out = []
        for pc in state.party or [self._player_id]:
            rows = tuple(
                replace(r, use=self._with_roll(r.use, pc, raw)) if r.use else r
                for r in self.ruleset.ability_rows(pc, raw)
            )
            if waiting:  # no ability can be used until the waiting roll is settled
                rows = tuple(
                    replace(r, use=replace(r.use, enabled=False, reason=WAITING_REASON))
                    if r.use and r.use.enabled
                    else r
                    for r in rows
                )
            if rows:
                attrs = state.entities[pc].attrs
                bars = self.ruleset.bars(attrs) if isinstance(self.ruleset, ExtraBars) else ()
                name = entity_title(attrs) or pc
                out.append(AbilityOwner(pc, name, bars[0] if bars else None, *sort_abilities(rows)))
        return tuple(out)

    def _sheet(self, state: GameState, pc: str) -> SheetCard:
        attrs = state.entities[pc].attrs
        # A special find in use shows by its name, as everywhere the player looks (D-136).
        attrs = {**attrs, **{slot: row["find"] for slot, row in in_use(attrs).items()}}
        ruleset = self.ruleset
        return SheetCard(
            pc,
            entity_title(attrs) or pc,
            ruleset.health(attrs),
            ruleset.bars(attrs) if isinstance(ruleset, ExtraBars) else (),
            ruleset.sheet_view(attrs) if isinstance(ruleset, SheetLayout) else SheetView(),
            attrs.get("dead") is True,
        )

    @staticmethod
    def _party(state: GameState) -> Iterator[tuple[str, str, JSON]]:
        for pc in state.party:
            attrs = _for_player(state.entities[pc].attrs)
            yield pc, entity_title(attrs) or pc, attrs

    @contextmanager
    def _open(self) -> Iterator[MemoryStore]:
        """Hold the campaign lock with the store open and the state up to date."""
        with self._lock, MemoryStore(self.path, require_campaign=True) as store:
            if self._undos != _undos.get(self.path.resolve(), 0):
                self._restart(store)  # another session undid a turn
            self._catch_up(store)
            yield store

    def _restart(self, store: MemoryStore) -> None:
        """Forget the played turns and replay them from the start state."""
        has_map = self._state.has_map
        self._state = store.load_campaign()[3]
        self._state.has_map = has_map
        _use_markets(self.setting, self._state)
        self._latest = None
        self._round_start = None
        self._locations.clear()
        self._leads.clear()
        self._record_location(self._state)
        self._item_changes.clear()
        self._undos = _undos.get(self.path.resolve(), 0)
        self._catch_up(store)

    def undo_turn(self, turn: int | None = None, legs: int | None = None) -> None:
        """Take back the latest turn (D-085): delete it, put back the records it wrote,
        and rebuild the state from the turns before it. ``turn``, if given, must be the
        latest turn, so a repeated request doesn't undo two. When the party sailed since
        that turn, the latest passage is taken back instead (D-238); ``legs``, if given, must
        be how many there are. A turn that only told a fight's round goes together with the
        press before it, which made it due (D-253). Raises :class:`TurnWaitingError` while a roll
        waits, and ``LookupError`` with no turn."""
        with self._open() as store:
            if self._waiting_turn() is not None:
                raise TurnWaitingError
            last = self._state.turn
            latest = self._latest
            if latest is None or (turn is not None and turn != last):
                raise LookupError("There is no such turn to undo.")
            if legs is not None and len(latest.sailed) != legs:
                raise LookupError("There is no such voyage to undo.")
            if latest.sailed:
                last_sailed = max(n for n, leg in enumerate(latest.legs) if not leg.gear)
                return self._undo_legs(store, latest, last_sailed)
            if last == 0:  # only gear was moved before the first turn
                raise LookupError("There is no such turn to undo.")
            self._take_back(store, last)
            if is_telling(latest):
                self._take_back(store, last - 1)
            self._restart(store)

    def _take_back(self, store: MemoryStore, last: int) -> None:
        """Delete turn ``last``, the latest, and put back the records it wrote."""
        touched = store.written_on(last)  # the records the undone turn wrote
        seen = dict.fromkeys(touched, 0)
        before = store.load_campaign()[3]
        for event in store.iter_events(after_turn=-1):
            if event.turn == last:
                break
            old = {eid: _dump(before, eid) for eid in touched}
            _replay(before, event)
            seen.update({e: event.turn for e in touched if _dump(before, e) != old[e]})
        store.undo_turn(
            last,
            [(before.entities[eid], seen[eid]) for eid in touched if eid in before.entities],
            [eid for eid in touched if eid not in before.entities],
        )
        key = self.path.resolve()
        _undos[key] = _undos.get(key, 0) + 1
        _refusals.pop(key, None)

    def _undo_legs(self, store: MemoryStore, latest: Event, keep: int) -> None:
        """Take back what was done since the latest turn, but for the first ``keep``."""
        kept, undone = latest.legs[:keep], latest.legs[keep:]
        before = store.load_campaign()[3]
        for event in store.iter_events(after_turn=-1):
            _replay(before, replace(event, legs=kept) if event.turn == latest.turn else event)
        touched = {d.target for leg in undone for d in leg.resolution.deltas}
        entities = [before.entities[eid] for eid in sorted(touched & before.entities.keys())]
        store.save_legs(replace(latest, legs=kept), entities)
        self._changed_past()
        self._restart(store)

    def move_gear(
        self, actor: str, button: str, option: str | None = None, count: int = 1
    ) -> str | TurnView | WaitingView:
        """Do what a button on the Inventory page says (D-250). In a fight it plays a turn;
        otherwise code alone does it at once, saves it with the latest turn, and what was
        done comes back in a line. Raises ``IntentError`` when it can't be done, and for
        anyone but a player character or any button but that page's."""
        with self._open() as store:
            if self._ended():
                raise CampaignEndedError
            if self._waiting_turn() is not None:
                raise TurnWaitingError
            raw, pcs = self._state.to_json(), self._state.pcs(self._player_id)
            moves = self._gear_moves(actor, raw) if self.has_inventory and actor in pcs else []
            if button not in {move.id for move, _ in moves}:
                raise IntentError("That is no longer there")
            if self._state.fight is not None:
                return self.press_turn(button, option, actor)
            action = self.ruleset.press(actor, button, option, raw)
            action = replace(action, params={**action.params, "count": count})
            seed = turn_seed(self._campaign_seed, self._state.turn)
            resolution = self.ruleset.resolve(action, raw, Dice(seed))
            if not resolution.success:
                raise IntentError(resolution.summary)
            state, leg, touched = as_leg(self.ruleset, self._state, resolution, gear=True)
            latest = self._latest or Event(0, self._campaign_seed)  # before the first turn
            event = replace(latest, legs=[*latest.legs, leg])
            store.save_legs(event, [state.entities[eid] for eid in touched])
            self._state, self._latest = state, event
            self._changed_past()
            return _done(resolution)

    def undo_gear(self, legs: int) -> None:
        """Take back the last thing moved on the Inventory page, when the latest turn still
        has ``legs`` records after it and the last one is such a move. Raises
        :class:`TurnWaitingError` while a roll waits, and ``LookupError`` with no such move."""
        with self._open() as store:
            if self._waiting_turn() is not None:
                raise TurnWaitingError
            latest = self._latest
            last = latest.legs[-1] if latest is not None and latest.legs else None
            if latest is None or last is None or len(latest.legs) != legs or not last.gear:
                raise LookupError("There is nothing to undo.")
            self._undo_legs(store, latest, legs - 1)

    @property
    def has_inventory(self) -> bool:
        """Whether the ruleset gives its heroes an Inventory page (D-250)."""
        return isinstance(self.ruleset, Inventory)

    @property
    def play_screens(self) -> tuple[str, ...]:
        """The play screens the player may switch to, the first by default (D-354)."""
        return self.ruleset.play_screens() if isinstance(self.ruleset, PlayScreens) else ()

    def inventory(self) -> InventoryView | None:
        """The Inventory page of each hero, or ``None`` when the ruleset has none (D-250)."""
        if not isinstance(self.ruleset, Inventory):
            return None
        with self._open() as store:
            state, latest = self._state, self._latest
            waiting, ended = self._waiting_turn() is not None, self._ended()
            raw, pcs = state.to_json(), state.pcs(self._player_id)
            gained = {pc: self._gained(state, pc) for pc in pcs}
            turns = {turn for found in gained.values() for turn in found.values()}
            told = {e.turn: e.narration for e in store.iter_events() if e.turn in turns}
        blocked = "The campaign is over" if ended else WAITING_REASON if waiting else ""
        units = self.ruleset.coin_units() if isinstance(self.ruleset, Coins) else {}
        heroes = tuple(
            HeroGear(
                pc,
                entity_title(state.entities[pc].attrs) or pc,
                self.ruleset.gear_page(pc, raw),
                {
                    item: (line, turn)
                    for item, turn in gained[pc].items()
                    if (line := sentence_with(told.get(turn, ""), item))
                },
                purse(state.entities[pc].attrs, units),
            )
            for pc in pcs
        )
        fighting = state.fight is not None
        if latest is None or not latest.legs or not latest.legs[-1].gear:
            return InventoryView(heroes, blocked, fighting)
        return InventoryView(
            heroes, blocked, fighting, len(latest.legs), _done(latest.legs[-1].resolution)
        )

    def _gained(self, state: GameState, pc: str) -> dict[str, int]:
        """The turn each thing a hero has now was last gained on, as code recorded it."""
        name = entity_title(state.entities[pc].attrs) or pc
        return {
            change.item: turn
            for turn, changes in sorted(self._item_changes.items())
            for change in changes
            if change.who == name and change.count > 0
        }

    def _things(self, state: GameState, pc: str) -> dict[str, int]:
        """What a party member has: carried, worn and in hand."""
        attrs = state.entities[pc].attrs if pc in state.entities else {}
        held = carried(attrs)
        if isinstance(self.ruleset, WornItems):
            for name in self.ruleset.worn_items(attrs):
                held[name] = held.get(name, 0) + 1
        return held

    def _changed(
        self, state: GameState, before: dict[str, dict[str, int]]
    ) -> tuple[ItemChange, ...]:
        """What each party member's items changed by in a turn, gains first (issue #283)."""
        changes = []
        for pc, had in before.items():
            entity, now = state.entities.get(pc), self._things(state, pc)
            name = (entity_title(entity.attrs) if entity else None) or pc
            for item in dict.fromkeys([*had, *now]):
                if (diff := now.get(item, 0) - had.get(item, 0)) != 0:
                    changes.append(ItemChange(name, item, diff))
        return tuple(sorted(changes, key=lambda c: c.count < 0))

    def _catch_up(self, store: MemoryStore) -> None:
        """Apply turns committed since this session last looked, in order."""
        state = None  # one copy for all the new turns, so a bad record leaves ours as it was
        after = -1 if self._latest is None else self._state.turn
        for event in store.iter_events(after_turn=after):
            if state is None:
                state = self._state.copy()
            party = state.party or [self._player_id]
            before = {pc: self._things(state, pc) for pc in party}
            self._round_start = round_starts(event, state, self._round_start, copy=True)
            _replay_turn(state, event)
            self._item_changes[event.turn] = self._changed(state, before)
            self._latest = event
            self._record_location(state)  # where it was played, not where the ship then went
            _replay_legs(state, event)
        if state is not None:
            self._state = state

    def _record_location(self, state: GameState) -> None:
        self._leads[state.turn] = state.pcs(self._player_id)[0]
        if state.scene.location is not None:
            self._locations[state.turn] = _place_views(state)

    def _view(self, event: Event) -> TurnView:
        resolution = event.resolution
        player_attack = resolution.player_attack if resolution else None
        foe_attacks = resolution.foe_attacks if resolution else ()
        roll_odds = None
        roll_success = None
        combat_test = None
        slip: tuple[tuple[str, str], ...] = ()
        # The foes who went first rolled before the action (initiative cards included):
        # the action's own test comes after them (#565).
        own = event.rolls[resolution.details.get("pre_rolls", 0) :] if resolution else []
        if (
            own
            and resolution
            and event.action is not None
            and not resolution.details.get("refused")
        ):
            # Without a player action, the rolls are only the foes' attacks (D-033).
            roll_success = resolution.success
            odds = resolution.details.get("odds")
            roll_odds = odds if odds in ("easier", "normal", "harder") else None
            slip = _slip(resolution.details.get("slip"))
            if foe_attacks and player_attack is None and (roll_odds is not None or slip):
                # A test or flee in a fight: the player's roll comes before the attacks.
                combat_test = own[0].label
            if isinstance(test := resolution.details.get("test_label"), str):
                combat_test = test  # the ruleset names its main roll, which may not be first
            if combat_test is None and not (player_attack or foe_attacks):
                combat_test = own[0].label  # the action's own roll, after the foes' (#565)
        details = resolution.details if resolution else {}
        if details.get("test_label") == "" and not details.get("refused"):
            # Something was found or taken without a test, and maybe without a die (D-290).
            combat_test, roll_success, slip = "", None, _slip(details.get("slip"))
        chain = self._locations.get(event.turn, ())
        before = self._locations.get(event.turn - 1)
        moved = bool(chain and before and chain[0].id != before[0].id)
        actor = event.action.actor if event.action is not None else None
        actor = (resolution.details.get("actor") if resolution else None) or actor
        lead = self._leads.get(event.turn)
        if actor is None and lead not in self._pcs():  # a hero who has fallen since (D-055)
            actor = lead
        known = self._state.entities.get(actor) if isinstance(actor, str) else None
        results = [resolution] if resolution else []  # then a trip after a getaway (D-227)
        for row in resolution.details.get(ONWARD, []) if resolution else []:
            results.append(Resolution(row["success"], row["summary"], [], row["details"]))
        return TurnView(
            turn=event.turn,
            actor_name=entity_title(known.attrs) if known else None,
            player_input="" if event.player_input.startswith(AT_SEA) else event.player_input,
            narration=event.narration,
            outcome="\n".join(map(self.ruleset.narration_brief, results)) if results else None,
            rolls=tuple(
                RollView(roll.label or "Roll", roll.sides, tuple(roll.results))
                for roll in event.rolls
                if not roll.label.startswith(BACKGROUND)  # a new person's hidden picks
            ),
            intent_error=None,
            cost_usd=sum(call.cost_usd for call in event.llm_calls),
            cost_by_role=_cost_by_role(event),
            roll_odds=roll_odds,
            roll_success=roll_success,
            location=chain[0] if chain else None,
            place_chain=chain,
            entered=chain[0] if moved else None,
            walk=self._walked(event, before[0].id, chain[0].id) if moved and before else "",
            attacks=(player_attack, *foe_attacks) if player_attack else foe_attacks,
            combat_test=combat_test,
            slip=slip,
            cards=tuple(c for r in results for c in self.ruleset.roll_cards(r))
            if event.rolls
            else (),
            item_changes=self._item_changes.get(event.turn, ()),
            sailed=_sailed(event),
            unread=tuple(unread_in(event, self._state.pcs(self._player_id))),
            pressed=(event.action is not None or untold(event) or not event.llm_calls)
            and not any(call.role == "intent" for call in event.llm_calls),
            # No summary: the foes who went first left the hero unable to do it.
            result=(resolution.summary or "Nothing came of it")
            if resolution and untold(event)
            else "",
            telling=is_telling(event),
        )


def _sailed(event: Event) -> tuple[str, ...]:
    """What was sailed after a turn, a line for each stretch."""
    return tuple(" ".join(passage_text(leg.resolution)) for leg in event.sailed)


def _done(moved: Resolution) -> str:
    """What moving a thing did, in the ruleset's own line for the player."""
    return str(moved.details.get("done", f"{moved.summary}."))


def use_setting(pipeline: TurnPipeline, setting: SettingPack, state: GameState) -> None:
    """Give ``pipeline`` the setting's content for a turn from ``state``: a live turn and its
    :func:`~aigm.pipeline.replay` read the same tables, plan and foes, so they roll the same."""
    if setting.personalities:
        pipeline.personalities = setting.personalities
    pipeline.names = setting.names
    pipeline.job_examples = setting.job_examples
    pipeline.sparks = setting.sparks
    pipeline.boards = setting.boards
    pipeline.place_kinds = setting.place_kinds
    pipeline.decks = setting.decks
    pipeline.place_notes = setting.place_notes
    pipeline.place_foes = _waiting_foes(setting, len(state.pcs(pipeline.player_id)))
    pipeline.background = setting.background
    pipeline.lore = setting.lore
    pipeline.rumors = setting.rumors
    pipeline.goal = setting.goal
    pipeline.gates = setting.gates
    pipeline.encounters = setting.encounters
    pipeline.new_places = setting.new_places
    pipeline.tables = setting.tables
    pipeline.asks = setting.asks
    pipeline.omens = setting.omens
    pipeline.hidden_plan = setting.plan
    pipeline.curse = setting.curse
    pipeline.endings = setting.endings
    pipeline.side_stories = setting.side_stories
    pipeline.adventure_kinds = setting.adventure_kinds
    pipeline.secrets = setting.secrets
    pipeline.threats = setting.threats
    pipeline.waypoints = setting.waypoints
    pipeline.sites = setting.sites
    pipeline.pack_places = frozenset(p.id for p in setting.places)
    pipeline.atlas = setting.atlas
    pipeline.climate = setting.climate


def _waiting_foes(setting: SettingPack, party: int) -> dict[str, list[Entity]]:
    """Each place's waiting foes, made for a party of ``party`` (D-180)."""
    return {
        place: foe_entities(f"{place}_waiting_foe", foes, party)
        for place, foes in setting.place_foes.items()
    }


def _replayed(state: GameState, event: Event) -> GameState:
    """A copy of ``state`` after ``event``'s logged deltas."""
    state = state.copy()
    _replay(state, event)
    return state


def _replay(state: GameState, event: Event) -> None:
    """Apply ``event``'s logged deltas to ``state`` itself, as reopening a campaign does.
    One copy per delta made a long campaign slow to open (issue #322)."""
    _replay_turn(state, event)
    _replay_legs(state, event)


def _replay_turn(state: GameState, event: Event) -> None:
    for delta in event.resolution.deltas if event.resolution else ():
        apply_recorded_in_place(state, delta)
    for delta in event.extracted:
        apply_recorded_in_place(state, delta)
    state.turn = event.turn


def _replay_legs(state: GameState, event: Event) -> None:
    for leg in event.legs:
        for delta in leg.resolution.deltas:
            apply_recorded_in_place(state, delta)


def _dump(state: GameState, eid: str) -> str | None:
    entity = state.entities.get(eid)
    return None if entity is None else json.dumps(entity.to_json(), sort_keys=True)


def _slip(rows: object) -> tuple[tuple[str, str], ...]:
    """The ruleset's roll slip rows; anything not a pair of texts is left out."""
    if not isinstance(rows, list):
        return ()
    return tuple(
        (row[0], row[1])
        for row in rows
        if isinstance(row, list | tuple)
        and len(row) == 2
        and all(isinstance(text, str) and text for text in row)
    )


def _cost_by_role(event: Event) -> tuple[RoleCost, ...]:
    totals: dict[str, RoleCost] = {}
    for call in event.llm_calls:
        old = totals.get(call.role, RoleCost(call.role, 0.0, 0, 0))
        totals[call.role] = RoleCost(
            call.role,
            old.cost_usd + call.cost_usd,
            old.input_tokens + call.input_tokens,
            old.output_tokens + call.output_tokens,
        )
    return tuple(totals.values())


def _foe(state: GameState, eid: str, pcs: Collection[str]) -> bool:
    """Fighting the party now, or waiting to as a start's foe (issues #537, #453)."""
    entity = state.entities.get(eid)
    if entity is None or eid in pcs or entity.attrs.get(COMPANION) is True:
        return False
    return START_FOE in entity.attrs or eid in fighters(state.fight)


def _entity_view(state: GameState, entity_id: str) -> EntityView:
    entity = state.entities.get(entity_id)
    attrs = entity.attrs if entity else {}
    role = attrs.get("role")
    return EntityView(
        entity_id,
        entity_name(attrs),
        entity_label(attrs),
        role.strip() if isinstance(role, str) and role.strip() else None,
        entity.scale if entity else None,
        entity.place_description if entity else None,
    )


def _place_views(state: GameState) -> tuple[EntityView, ...]:
    location = state.scene.location
    if location is None:
        return ()
    return tuple(_entity_view(state, place.id) for place in state.place_chain(location)) or (
        _entity_view(state, location),
    )


def _narrator_view(turn: int, recorded: NarratorInput) -> NarratorView:
    def label(entity_id: str) -> str:
        return display_name(entity_id, recorded.names.get(entity_id))

    memories = [f"turn {t}" for t in recorded.memory_turns]
    memories += [label(eid) for eid in recorded.memory_entities]
    return NarratorView(
        turn=turn,
        sections=tuple(InputSection(n, t) for n, t in recorded.sections.items()),
        location=None if recorded.location is None else label(recorded.location),
        present=tuple(label(eid) for eid in recorded.present),
        memories=tuple(memories),
    )


def _bond_views(state: GameState) -> tuple[tuple[str, str, str, str, str], ...]:
    rows = []
    for pc in state.party:
        bonds = bonds_of(state, pc)
        for other in state.party:
            if other != pc:
                bond = bonds.get(other) if isinstance(bonds.get(other), dict) else {}
                name = entity_title(state.entities[other].attrs) or other
                rows.append((pc, other, name, step(bond.get("score", 0)), bond.get("line", "")))
    return tuple(rows)


def _with_look(sheet: JSON, record: JSON) -> JSON:
    """The finished ``sheet`` with the look that was picked (D-358): its ID, and what is seen
    for the GM, unless the player wrote their own."""
    look = record.get(LOOK)
    if not look:
        return sheet
    return {**sheet, LOOK_ID: look["id"], "looks": sheet.get("looks") or look["words"]}


def _bond_side(attrs: JSON) -> str:
    """Who a player character is, for a bond suggestion: their name and public text."""
    keys = ("kin", "profession", "age", "gender", "looks", "weakness", "memento", "description")
    parts = [f"{k}: {attrs[k]}" for k in keys if isinstance(attrs.get(k), str)]
    return "; ".join([entity_title(attrs) or "unnamed", *parts])


def _details(state: GameState, pcs: Sequence[str]) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """The details the player added (D-201), for the sheet."""
    rows = []
    for entity in state.entities.values():
        facts = entity.attrs.get(FACTS)
        if isinstance(facts, list) and (entity.id in pcs or entity.kind == "place"):
            kept = tuple(f for f in facts if isinstance(f, str))
            if kept:
                rows.append((entity.id, entity_title(entity.attrs) or entity.id, kept))

    def order(row: tuple[str, str, tuple[str, ...]]) -> tuple[int, str]:
        rank = 0 if row[0] in pcs else 1 if row[0] == state.scene.location else 2
        return rank, row[1].lower()

    return tuple(sorted(rows, key=order))


def _for_player(attrs: JSON) -> JSON:
    """A copy of a character's attributes the player may see: hidden ``notes`` and the
    ``sheet`` are only for the AI and never reach the browser (D-032, D-068). A field whose
    name starts with ``_`` is a ruleset's bookkeeping, such as a day's count of uses."""
    shown = {
        k: copy.deepcopy(v)
        for k, v in attrs.items()
        if k not in HIDDEN and k != IN_USE and not k.startswith("_")
    }
    for slot, row in in_use(attrs).items():  # a special find by its name (D-136)
        shown[slot] = row["find"]
    return shown

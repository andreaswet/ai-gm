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
import logging
import secrets
import shutil
import stat
import tempfile
import threading
import tomllib
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path

from aigm import registry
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
    initial,
)
from aigm.core.board import Board
from aigm.core.board import reach as board_reach
from aigm.core.clock import clock_days, clock_label, clock_part
from aigm.core.delta import apply_recorded_delta, apply_recorded_in_place
from aigm.core.weather import Squall, Weather
from aigm.dice import BACKGROUND, Dice, ThrowNeeded, TurnChanged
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
from aigm.pipeline.companions import BOND, COMPANION
from aigm.pipeline.deaths import dead
from aigm.pipeline.details import FACTS, open_about
from aigm.pipeline.extraction import LAST_PLACE, matters, shortened
from aigm.pipeline.intent import START_FOE, place_foe_deltas
from aigm.pipeline.items import ITEMS, carried
from aigm.pipeline.jobs import OPEN, STATUSES, jobs, next_step
from aigm.pipeline.minds import KNOWS_PLAYER
from aigm.pipeline.own import (
    NO_SYSTEMS,
    BoardCell,
    BoardData,
    BoardPiece,
    ItemCard,
    OwnBoard,
    OwnSystems,
    own_systems,
)
from aigm.pipeline.prepared import heard_rumors, start_goal, start_rumors
from aigm.pipeline.relations import RELATIONSHIP, relationship, step
from aigm.pipeline.relations import start as met
from aigm.pipeline.threats import threat_line
from aigm.ruleset import (
    JSON,
    AbilityLists,
    AbilityRow,
    AttackRecord,
    Bar,
    Button,
    CharacterCreation,
    Choice,
    CreationError,
    CreationStep,
    ExtraBars,
    FightBoards,
    GearSlots,
    GearView,
    IntentError,
    ItemHints,
    Panel,
    Pick,
    Resolution,
    RollCard,
    RollPreviews,
    Ruleset,
    RulesPackError,
    SheetLayout,
    SheetView,
    StateDelta,
)
from aigm.session.held import Held, play, silent
from aigm.session.loot import LootView, carried_finds, loot_view
from aigm.session.settings import (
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
from aigm.session.skies import climate_here, weather_here, weather_in

HERO = "Your hero"
"""What the creator calls a character before the Name step (issue #535)."""
CREATION = "creation"
"""A player character's unfinished creation: the ruleset's draft and the dice used (#223)."""
HIDDEN = (
    "notes",
    FACTS,  # shown in the sheet's Details tab only (D-201)
    "sheet",
    "sheet_tries",
    "more_tries",
    "relationship",
    "knows_player",
    "companionship",
    "creation",
    "promises",
    "standing",
    "crimes",
    "believes",
    "past_wants",
)
"""Fields only the AI reads: hidden notes (D-032), the full people sheet (D-068), the raw
relationship record (D-067; the People tab shows its step), what they know (D-070) and a
companion's record (D-067)."""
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
    item_changes: tuple[ItemChange, ...] = ()
    """What the party gained or lost this turn, from the deltas code applied (issue #283)."""
    actor_name: str | None = None
    """Who acted this turn, for the story's turn heading (#565)."""
    entered: EntityView | None = None
    """The place this turn moved the party to, with its description then (D-177)."""
    pressed: bool = False
    """The turn came from a button, so ``player_input`` is its label, not the player's words."""


@dataclass(frozen=True)
class WaitingView:
    """A turn paused for the player: at a choice after a roll (D-038) or for a throw."""

    turn: TurnView
    """The turn so far: the action and its roll slip, with no narration."""
    choices: tuple[Choice, ...]
    defence: bool = False
    """The wait is for a defence against a foe's hit, not for the player's own roll."""
    throw: ThrowView | None = None
    """The dice a player must throw before the turn goes on (D-412); then no choices."""


@dataclass(frozen=True)
class ThrowView:
    """A roll that waits for a hero's player to throw it. ``id`` is this throw's own, so a
    second or late press can't make the next one, in this turn or another."""

    id: str
    hero: str
    label: str
    count: int
    sides: int


class CampaignEndedError(RuntimeError):
    """The campaign has ended: no player character is left to play (D-035)."""

    def __init__(self) -> None:
        super().__init__("The campaign has ended: no player character is left.")


class TurnWaitingError(RuntimeError):
    """A new turn was asked for while the last roll waits for the player's choice."""

    def __init__(self) -> None:
        super().__init__(WAITING_MESSAGE)


class TurnChangedError(RuntimeError):
    """The waiting turn no longer plays as it did, so it was dropped (D-412)."""

    def __init__(self) -> None:
        super().__init__(
            "The game was updated while your last turn waited, so that turn can't go on. "
            "Nothing from it was saved. Please play it again."
        )


@dataclass(frozen=True)
class Dropped:
    """A waiting turn that was dropped: what to tell the players, and the words they sent,
    to offer again. A turn from a button has no words."""

    line: str
    words: str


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
    hour: float | None = None
    """The hour of the day from 0 up to 24, for the light (D-413)."""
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


@dataclass(frozen=True)
class PersonView:
    """One character the player has met, as the People tab shows them (D-032)."""

    id: str
    name: str
    place: str | None
    step: str | None
    score: int | None
    health: tuple[int, int] | None
    description: str
    role: str | None = None
    foe: bool = False
    """Fighting the party now, or placed as a start's foe (issue #453)."""
    dead: bool = False


@dataclass(frozen=True)
class BoardMarker:
    id: str
    name: str
    mark: str
    """One or two characters drawn on the marker: an initial, or a number among look-alikes."""
    party: bool
    square: tuple[int, int]
    current: bool = False


@dataclass(frozen=True)
class BoardView:
    """The fight board as the play page shows it (D-120)."""

    board: Board
    markers: tuple[BoardMarker, ...]
    reach: frozenset[tuple[int, int]]
    """The squares the character whose turn it is can still walk to this turn."""
    size: int
    picture: bool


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
    item_hints: dict[str, str] = field(default_factory=dict)
    """How a player would use each carried item, where the ruleset says (issue #229)."""
    sheets: tuple[SheetCard, ...] = ()
    """Each player character's sheet, the leader first (D-157)."""
    jobs: tuple[JobView, ...] = ()
    """The party's jobs, open ones first (D-064)."""
    rumors: tuple[tuple[str, str], ...] = ()
    """``(text, site)`` of each rumor the party has heard, in order (D-127)."""
    abilities: tuple[AbilityOwner, ...] = ()
    """Each party member with abilities (D-093)."""
    bonds: tuple[tuple[str, str, str, str, str], ...] = ()
    """``(PC, other PC, other's name, level, line)`` for each pair in the party (D-102)."""
    loot: LootView | None = None
    """What the party can take here (issue #569), or ``None``."""
    special_items: dict[str, ItemCard] = field(default_factory=dict)
    """The special finds the party carries, by item name (D-134)."""
    gear: dict[str, GearView] = field(default_factory=dict)
    """Each player character's gear by slot, where the ruleset gives it (issue #582)."""
    details: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    """``(ID, name, facts)`` for each character and place with details the player added,
    player characters first, then the place here, then other places by name (D-201)."""
    open_question: bool = False
    """Whether the latest turn ended with a question that invites a detail (D-201)."""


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
        _check_places(setting, ruleset)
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
        for place in (*setting.places, *setting.people):
            state.add(copy.deepcopy(place))
        scene.location = setting.start
        if chosen is not None:  # a ready-made start sets the place, people and pace (#233)
            scene.location = chosen.place
            scene.present += [p for p in chosen.people if p not in scene.present]
            for person, lines in chosen.companions.items():  # already with the party (D-434)
                bond = {"agreed_by": player.id, **lines, "step": 0}
                state.entities[person].attrs |= {
                    COMPANION: True,
                    BOND: bond,
                    KNOWS_PLAYER: "name",
                    RELATIONSHIP: met("welcoming"),
                }
            scene.summary = chosen.summary
            for foe in start_foes(chosen, len(members)):
                state.add(foe)
                scene.present.append(foe.id)
        state.has_map = setting.picture is not None
        # A prepared campaign's hidden record, rolled from the campaign seed (D-127).
        dice = Dice(turn_seed(seed, 0))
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
        # Foes waiting where play begins are there before the first action (D-180).
        for delta in place_foe_deltas(state, _waiting_foes(setting, len(members))):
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


def _check_places(setting: SettingPack, ruleset: Ruleset) -> None:
    """The game's own systems can play every place of the setting."""
    own = own_systems(ruleset)
    for place in setting.places:
        if why := own.refuses(place.attrs):
            raise SettingPackError(f"{place.id}: {why}")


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
    return ordered + people


log = logging.getLogger(__name__)
_locks: dict[Path, threading.RLock] = {}
_locks_guard = threading.Lock()
_waiting: dict[Path, tuple[Held, Waiting | ThrowNeeded]] = {}
"""Turns that wait for a player, by campaign file, so that a look at one needn't run it
again. The campaign file keeps what went into it (D-412)."""
_refusals: dict[Path, tuple[int, str]] = {}
"""The rules' reason for the latest refused turn, shown after the page reloads (#559)."""
_dropped: dict[Path, Dropped] = {}
"""A waiting turn that couldn't go on after an update, until the next turn is played."""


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
        _refusals.pop(path.resolve(), None)
        _dropped.pop(path.resolve(), None)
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
        reading: bool = False,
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
            for place in state.entities.values():
                position = place_position(place.attrs.get("position"))
                if place.kind == "place" and position is not None:
                    above = state.place_chain(place.id)[1:]
                    holder = next((p.id for p in above if p.id in setting.place_maps), None)
                    self._map_points.setdefault(holder, {})[place.id] = MapPoint(
                        place.id,
                        entity_title(place.attrs) or place.id,
                        place.place_description or "",
                        *position,
                    )
        self._campaign_seed = campaign_seed
        self._player_id = player_id
        self._state = state
        self._latest: Event | None = None
        self._locations: dict[int, tuple[EntityView, ...]] = {}
        self._record_location(state)  # where the party starts, so turn 1 can show a move
        self._item_changes: dict[int, tuple[ItemChange, ...]] = {}
        self._providers_factory = providers_factory
        self._prompts = TurnPrompts.load()
        self._reading = reading
        self._lock: AbstractContextManager[object] = (
            nullcontext() if reading else _campaign_lock(path)
        )
        self._undos = _undos.get(path.resolve(), 0)

    @classmethod
    def open(
        cls,
        path: Path,
        *,
        providers_factory: ProvidersFactory,
        data_dir: Path | None = None,
        reading: bool = False,
    ) -> CampaignSession:
        """Load a campaign and replay its logged turns without calling any model.

        ``reading`` is for looking back in the story: the session can't write, and it never
        waits for a turn that is being played (#1403)."""
        if not path.is_file():
            raise FileNotFoundError(f"Campaign not found: {path}")
        lock = nullcontext() if reading else _campaign_lock(path)
        with lock, MemoryStore(path, require_campaign=True, read_only=reading) as store:
            ruleset_id, campaign_seed, player_id, state = store.load_campaign()
            if ruleset_id not in registry.available():
                raise ValueError(f"Campaign ruleset is unavailable: {ruleset_id}")
            ruleset = load_ruleset(ruleset_id, store.campaign_rules_pack(), data_dir)
            setting_id = store.campaign_setting_id()
            setting = load_setting(setting_id, data_dir) if setting_id is not None else None
            state.has_map = setting is not None and setting.picture is not None
            if setting is not None and (added := new_pack_entities(setting, store.entity_ids())):
                if not reading:
                    store.add_to_initial_state(added)  # the pack grew since (D-141)
                for entity in added:
                    state.add(copy.deepcopy(entity))
            session = cls(
                path,
                ruleset,
                campaign_seed,
                player_id,
                state,
                providers_factory,
                setting=setting,
                reading=reading,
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

    def creation(self, pc: str) -> CreationView:
        """What the creator page shows for ``pc``."""
        with self._open() as store:
            successor = self._successor_record(store, pc)
            record = successor or self._record(pc)
            assert isinstance(self.ruleset, CharacterCreation)
            steps = tuple(self.ruleset.creation_steps(record["draft"]))
            pcs = [pc] if successor else self._state.party or [self._player_id]
            return CreationView(
                pc, record["draft"].get("name") or HERO, steps, pcs.index(pc) + 1, len(pcs)
            )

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
            if attrs.get(COMPANION) is True and not attrs.get("dead"):
                out.append((eid, entity_title(attrs) or eid))
        return tuple(out)

    def take_over(self, eid: str) -> None:
        """Play on as a living companion once every player character is dead (D-055): they
        stop being a companion and become the party. Raises ``LookupError`` for anyone else."""
        with self._open() as store:
            if self._waiting_turn(store) is not None:
                raise TurnWaitingError
            name = dict(self._successors(self._state)).get(eid)
            if name is None:
                raise LookupError(f"{eid} can't take up the tale")
            attrs = self._state.entities[eid].attrs
            deltas = [StateDelta("remove", eid, key) for key in (COMPANION, BOND) if key in attrs]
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
        deltas = [*deltas, StateDelta("set", PARTY_TARGET, "", [pc])]
        if state.fight is not None:
            deltas.append(StateDelta("set", FIGHT_TARGET, "", None))
        if pc not in state.scene.present:
            deltas.append(StateDelta("add", SCENE_TARGET, "present", pc))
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
                entity.attrs = self.ruleset.finish(record["draft"])
                if goal is not None and given:
                    items = entity.attrs.setdefault(ITEMS, {})
                    items[goal.item] = items.get(goal.item, 0) + min(given, goal.given)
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
        elif action == "finish":
            sheet = self.ruleset.finish(record["draft"])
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
            if self._waiting_turn(store) is not None:
                raise TurnWaitingError
            delta = set_bond(self._state, pc, other, level, line)
            if not self._state.turn:
                self._state = apply_recorded_delta(self._state, delta)
                store.replace_initial_state(self._state)
                return
            turn = self._state.turn + 1
            after = apply_recorded_delta(self._state.copy(), delta)
            names = [entity_title(self._state.entities[e].attrs) or e for e in (pc, other)]
            said = f"(Sheet) {names[0]}'s bond with {names[1]}: {level}."
            event = Event(turn, turn_seed(self._campaign_seed, turn), said, extracted=[delta])
            store.save_turn(event, [after.entities[pc]])
            self._catch_up(store)

    def suggest_bond(self, pc: str, other: str) -> str:
        """An AI suggestion for ``pc``'s starting line about ``other``; nothing is saved."""
        with self._lock:
            state = self._state
            if pc == other or pc not in state.party or other not in state.party:
                raise ValueError("a bond is between two of the party's player characters")
            about = own_systems(self.ruleset).about
            sides = [_bond_side(state.entities[e].attrs, about) for e in (pc, other)]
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
        self,
        text: str,
        actor: str | None = None,
        heroes: Collection[str] | None = None,
        *,
        throwing: bool = False,
    ) -> TurnView | WaitingView:
        """Like :meth:`play_turn`, but stop when the player's roll offers choices (D-038).
        ``heroes`` are the ones the sender may act for; ``None`` for all of them (D-410).
        With ``throwing`` it also stops before each roll of a player's hero (D-412)."""
        return self._play(text, wait=True, actor=actor, heroes=heroes, throwing=throwing)

    def _play(
        self,
        text: str,
        *,
        wait: bool,
        actor: str | None,
        pressed: tuple[str, str | None] | None = None,
        heroes: Collection[str] | None = None,
        throwing: bool = False,
    ) -> TurnView | WaitingView:
        with self._open() as store:
            if self._ended():
                raise CampaignEndedError
            if self._waiting_turn(store) is not None:
                raise TurnWaitingError
            if pressed is not None:
                actor = actor or self._due(self._state)
                state = self._state.to_json()
                self.ruleset.press(actor, *pressed, state)  # refuses one it doesn't offer
                panel = self.ruleset.panel(actor, state)
                button = (
                    next((b for b in panel.buttons if b.id == pressed[0]), None) if panel else None
                )
                if button is not None and button.intent:
                    option = dict(button.options).get(pressed[1])
                    text = f"{button.label} ({option})" if option else button.label
                    pressed = None  # the GM judges the scene via the ordinary intent step
            seed = turn_seed(self._campaign_seed, self._state.turn + 1)
            if not wait:
                return self._finished(
                    self._pipeline(store, text).run(text, self._state, seed, actor)
                )
            mine = None if heroes is None else tuple(sorted(heroes))
            held = Held(self._state.turn + 1, seed, text, actor, pressed, mine, throwing)
            return self._run(store, held)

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
        each option."""
        if not isinstance(self.ruleset, RollPreviews) or not button.enabled or button.intent:
            return button
        values = [value for value, _ in button.options] or [None]
        previews = [self.ruleset.roll_preview(actor, button.id, v, state) for v in values]
        rolls, roll_extra = _shared([p.parts if p else () for p in previews])
        whys, why_extra = _shared([p.reasons if p else () for p in previews])
        return replace(
            button,
            roll=rolls,
            option_rolls=roll_extra if button.options and any(roll_extra) else (),
            why=whys,
            option_whys=why_extra if button.options and any(why_extra) else (),
        )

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
        self,
        button: str,
        option: str | None = None,
        actor: str | None = None,
        heroes: Collection[str] | None = None,
        *,
        throwing: bool = False,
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
        return self._play(
            label,
            wait=True,
            actor=actor,
            pressed=(button, option),
            heroes=heroes,
            throwing=throwing,
        )

    @property
    def ended(self) -> bool:
        """Whether the campaign is over: the story stays readable, but no turn can be played."""
        with self._open():
            return self._ended()

    def _ended(self) -> bool:
        return self.ruleset.campaign_over(self._state.to_json(), self._state.pcs(self._player_id))

    def waiting(self) -> WaitingView | None:
        """The turn waiting for a player's choice or throw, if any."""
        with self._open() as store:
            waiting = self._waiting_turn(store)
            return None if waiting is None else self._waiting_view(*waiting)

    def choose(
        self, choice: str | None, option: str | None = None, text: str = ""
    ) -> TurnView | WaitingView:
        """Go on from the waiting roll with a choice's ``id``, or ``None`` to go on, which
        makes a waiting throw.

        Raises ``LookupError`` when no turn waits, ``IntentError`` for a pick that isn't
        offered and :class:`TurnChangedError` for a turn that can't go on.
        """
        with self._open() as store:
            waiting = self._waiting_turn(store)
            if waiting is None:
                raise LookupError("no turn is waiting")
            held, at = waiting
            if isinstance(at, ThrowNeeded):
                if choice is not None:
                    raise IntentError("the dice must be thrown first")
                return self._run(store, replace(held, throws=(*held.throws, at.throw)))
            pick = None if choice is None else Pick(choice, option, text)
            return self._run(store, replace(held, picks=(*held.picks, pick)), new_pick=True)

    def throw(self, throw_id: str) -> tuple[TurnView | WaitingView, RollView]:
        """Throw the dice the turn waits for, and what they showed (D-412). ``throw_id``
        is the waiting throw's own. Raises ``LookupError`` when that throw isn't waiting, as after a
        second press, and :class:`TurnChangedError` for a turn that can't go on."""
        with self._open() as store:
            waiting = self._waiting_turn(store)
            if waiting is None or not isinstance(waiting[1], ThrowNeeded):
                raise LookupError("no throw is waiting")
            held, at = waiting
            if throw_id != held.throw_id:
                raise LookupError("that throw is made")
            made = replace(held, throws=(*held.throws, at.throw))
            landed: list[RollView] = []
            view = self._run(store, made, landed=landed)
            return view, landed[0]

    def _run(
        self,
        store: MemoryStore,
        held: Held,
        *,
        new_pick: bool = False,
        landed: list[RollView] | None = None,
    ) -> TurnView | WaitingView:
        """Play a turn up to where it must wait next, or to its end. A failed step leaves
        what was kept as it was, so the player can try again. Call under the lock."""
        key = self.path.resolve()
        try:
            held, result = play(
                held, self._pipeline(store, held.text), self._state, new_pick=new_pick
            )
        except TurnChanged:
            self._drop_waiting(store, held.to_json())
            raise TurnChangedError from None
        if landed is not None:
            thrown = held.throws[-1]
            landed.append(RollView(thrown.label or "Roll", thrown.sides, thrown.results or ()))
        if isinstance(result, TurnResult):
            view = self._finished(result)
            self._drop_waiting(store)
            return view
        store.set_waiting_turn(held.to_json())
        _waiting[key] = held, result
        _dropped.pop(key, None)
        return self._waiting_view(held, result)

    def _drop_waiting(self, store: MemoryStore, lost: JSON | None = None) -> None:
        """Forget the waiting turn; ``lost``, what was kept of it, when an update dropped it,
        to tell the players."""
        key = self.path.resolve()
        store.set_waiting_turn(None)
        _waiting.pop(key, None)
        _dropped.pop(key, None)
        if lost is not None:
            log.warning("a waiting turn of %s changed: dropped", key.stem)
            words = "" if lost.get("pressed") else str(lost.get("text") or "")
            _dropped[key] = Dropped(str(TurnChangedError()), words)

    def _pipeline(
        self, store: MemoryStore, text: str, providers: Providers | None = None
    ) -> TurnPipeline:
        providers = providers or self._providers_factory(text)
        pipeline = TurnPipeline(self.ruleset, providers, store, self._prompts, self._player_id)
        pipeline.climate = partial(climate_here, self.setting, self.ruleset, self._campaign_seed)
        if self.setting is not None and self.setting.personalities:
            pipeline.personalities = self.setting.personalities
        if self.setting is not None:
            pipeline.names = self.setting.names
            pipeline.job_examples = self.setting.job_examples
            pipeline.boards = self.setting.boards
            pipeline.place_notes = self.setting.place_notes
            party = len(self._state.pcs(self._player_id))
            pipeline.place_foes = _waiting_foes(self.setting, party)
            pipeline.background = self.setting.background
            pipeline.lore = self.setting.lore
            pipeline.rumors = self.setting.rumors
            pipeline.goal = self.setting.goal
            pipeline.gates = self.setting.gates
            pipeline.encounters = self.setting.encounters
            pipeline.new_places = self.setting.new_places
            pipeline.tables = self.setting.tables
            pipeline.asks = self.setting.asks
            pipeline.omens = self.setting.omens
            pipeline.hidden_plan = self.setting.plan
            pipeline.adventure_kinds = self.setting.adventure_kinds
            pipeline.secrets = self.setting.secrets
            pipeline.threats = self.setting.threats
            pipeline.waypoints = self.setting.waypoints
            pipeline.pack_places = frozenset(p.id for p in self.setting.places)
        return pipeline

    def _weather_here(self, state: GameState) -> Weather | None:
        return weather_here(self.setting, self.ruleset, self._campaign_seed, state)

    def weather(self) -> tuple[Weather | None, dict[str, tuple[Weather, tuple[Squall, ...]]]]:
        """The weather where the party is, and the weather and squalls of every place with a
        climate on the setting's own map, which leaves out those plotted on a site map (D-130,
        D-413, D-416)."""
        with self._open():
            state = self._state
        sites = self.setting.place_maps if self.setting else {}
        everywhere = {
            place: weather
            for place, weather in weather_in(
                self.setting, self.ruleset, self._campaign_seed, state
            ).items()
            if not any(above.id in sites for above in state.place_chain(place)[1:])
        }
        return self._weather_here(state), everywhere

    def refusal(self, turn: int) -> str | None:
        """The rules' reason the action of ``turn`` was refused, if this server saw it."""
        kept = _refusals.get(self.path.resolve())
        return kept[1] if kept and kept[0] == turn else None

    def _waiting_turn(self, store: MemoryStore) -> tuple[Held, Waiting | ThrowNeeded] | None:
        """The turn that waits, if it still follows the latest saved turn. After a restart it
        is run again up to where it waited, with no new AI call. One that can't be is dropped,
        whatever the reason: a turn must never lock its campaign. Call under the lock."""
        record = store.waiting_turn()
        if record is None:
            return None
        if record.get("turn") != self._state.turn + 1:  # it was saved just before a crash
            self._drop_waiting(store)
            return None
        key = self.path.resolve()
        try:
            held = Held.from_json(record)
            known = _waiting.get(key)
            if known is not None and known[0] == held:
                return known
            pipeline = self._pipeline(store, held.text, silent(held))
            _, at = play(held, pipeline, self._state, waits=True)
            assert not isinstance(at, TurnResult)
        except (Exception, TurnChanged):
            log.exception("could not bring back the waiting turn of %s", key.stem)
            self._drop_waiting(store, record)
            return None
        _waiting[key] = held, at
        return held, at

    def dropped(self) -> Dropped | None:
        """The waiting turn that an update dropped (D-412), until the next turn is played."""
        with self._open() as store:
            self._waiting_turn(store)
            return _dropped.get(self.path.resolve())

    def _finished(self, result: TurnResult) -> TurnView:
        """Take in a turn that was saved, and show it. Call under the lock."""
        key = self.path.resolve()
        _dropped.pop(key, None)
        party = self._state.party or [self._player_id]
        before = {pc: carried(self._state.entities[pc].attrs) for pc in party}
        self._item_changes[result.event.turn] = _item_changes(result.state, before)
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

    def _waiting_view(self, held: Held, waiting: Waiting | ThrowNeeded) -> WaitingView:
        if isinstance(waiting, ThrowNeeded):
            throw = waiting.throw
            so_far = Event(held.turn, held.seed, held.text, rolls=waiting.rolls)
            label = throw.label or "Roll"
            asked = ThrowView(held.throw_id, throw.hero, label, throw.count, throw.sides)
            so_far_view = replace(self._view(so_far), pressed=held.pressed is not None)
            return WaitingView(so_far_view, (), throw=asked)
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
        choices = tuple(
            replace(c, heroes=c.heroes or (waiting.action.actor,)) for c in waiting.choices
        )
        return WaitingView(self._view(so_far), choices, defence=waiting.defence)

    def latest(self) -> TurnView | None:
        """The most recent turn, or None before the first turn."""
        with self._open():
            latest = self._latest
        return None if latest is None else self._view(latest)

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

        fighters = _fighters(state)
        days = clock_days(state.clock, self.ruleset.clock_units())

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
            """The dead leave the bar once they are out of the fight (issue #537)."""
            return eid in pcs or eid in fighters or not dead(state, eid)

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
            hour=None if days is None else round(days % 1 * 24, 2) % 24,
            threat=threat_line(state, self.setting.threats) if self.setting else None,
        )

    def own_board(self) -> OwnBoard | None:
        """The board of the fight in progress when it is of the game's own kind."""
        with self._open():
            return own_systems(self.ruleset).board(self._state)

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
        names = {
            eid: entity_title(state.entities[eid].attrs) or eid
            for eid in positions
            if eid in state.entities
        }
        firsts = [initial(names[e]) for e in positions if e not in party and e in names]
        markers, counts = [], dict.fromkeys(firsts, 0)
        left = data.get("left") or {}
        for eid, square in positions.items():
            if eid not in names:
                continue
            mark = initial(names[eid]) or "?"
            if eid not in party and firsts.count(mark) > 1:
                counts[mark] += 1
                mark = str(counts[mark])
            markers.append(BoardMarker(eid, names[eid], mark, eid in party, square, eid in left))
        reach_squares: frozenset[tuple[int, int]] = frozenset()
        for eid, meters in left.items():
            if eid in positions and isinstance(meters, int) and meters > 0:
                foes = {sq for e, sq in positions.items() if e not in party}
                taken = set(positions.values())
                steps = meters // int(data.get("size", 2))
                found = board_reach(board, positions[eid], steps, foes)
                reach_squares = frozenset(sq for sq in found if sq not in taken)
        picture = (
            board.picture is not None
            and self.setting is not None
            and any(b.id == board.id and b.picture for b in self.setting.boards)
        )
        return BoardView(board, tuple(markers), reach_squares, int(data.get("size", 2)), picture)

    def board_data(self) -> BoardData | None:
        """The board of the fight in progress as plain data, whichever kind it is (D-408)."""
        if (own := self.own_board()) is not None:
            return own.data
        view = self.board_view()
        if view is None:
            return None
        board, cells = view.board, []
        for y in range(board.height):
            for x in range(board.width):
                tag = board.tag((x, y))
                if not board.is_open((x, y)):
                    cells.append(BoardCell((x, y), "wall"))
                elif tag is not None:
                    fixed = tag in ("door", "ascent")
                    cells.append(
                        BoardCell((x, y), tag if fixed else "ground", "" if fixed else tag)
                    )
        return BoardData(
            board.name,
            "square",
            board.width,
            board.height,
            tuple(cells),
            tuple(
                BoardPiece(m.id, m.name, m.mark, m.party, m.square, current=m.current)
                for m in view.markers
            ),
            view.size,
            tuple(sorted(view.reach)),
            picture=board.id if view.picture else None,
        )

    def board_picture(self, board_id: str) -> tuple[bytes, str] | None:
        return self.setting.read_board_picture(board_id) if self.setting is not None else None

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
        site = next((place for place in chain if place.id in setting.place_maps), None)
        if site is None and setting.picture is None:
            return None
        shown = None if site is None or (whole and setting.picture is not None) else site
        points = self._map_points.get(shown.id if shown else None, {})
        marker = next((points[place.id] for place in chain if place.id in points), None)
        if shown is None:
            other = entity_title(site.attrs) or site.id if site is not None else None
            return MapView(
                setting.name,
                tuple(points.values()),
                marker,
                setting.show_dots,
                None,
                None if beyond else other,
                beyond=beyond,
                jobs=marks(points),
            )
        other = setting.name if setting.picture is not None else None
        name = entity_title(shown.attrs) or shown.id
        return MapView(
            name, tuple(points.values()), marker, True, shown.id, other, jobs=marks(points)
        )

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
        whole = self._map_points.get(None, {}) if setting.picture is not None else {}
        for p in state.place_chain(place):
            if site is not None and p.id in self._map_points.get(site, {}):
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
            seen = _for_player(entity.attrs, own_systems(self.ruleset))
            place = state.entities.get(place_id)
            rel = relationship(state, eid)
            description = seen.get("description")
            role = seen.get("role")
            if isinstance(description, str) and not matters(entity.attrs):
                description = shortened(description)  # one short line until they matter (D-152)
            people.append(
                PersonView(
                    eid,
                    entity_title(seen) or eid,
                    entity_title(place.attrs) if place else None,
                    step(rel["score"]) if rel else None,
                    rel["score"] if rel else None,
                    self.ruleset.health(entity.to_json()),
                    description if isinstance(description, str) else "",
                    role.strip() if isinstance(role, str) and role.strip() else None,
                    _foe(state, eid, pcs),
                    dead(state, eid),
                )
            )
        return people[::-1]

    def summary(self) -> SessionSummary:
        with self._open() as store:
            state = self._state
            waiting = self._waiting_turn(store) is not None
        lead = state.pcs(self._player_id)[0]  # a successor leads once the first fell (#406)
        player = state.entities.get(lead)
        sheet = _for_player(player.attrs, own_systems(self.ruleset)) if player else {}
        hints: dict[str, str] = {}
        if isinstance(self.ruleset, ItemHints):
            for pc in state.party or [self._player_id]:
                for item in carried(state.entities[pc].attrs):
                    if (line := self.ruleset.item_hint(item)) is not None:
                        hints[item] = line
        return SessionSummary(
            item_hints=hints,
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
            rumors=tuple(heard_rumors(state, self.setting.rumors if self.setting else ())),
            abilities=self._abilities(state, waiting),
            bonds=_bond_views(state),
            loot=loot_view(state, self.ruleset, state.pcs(self._player_id), lead),
            special_items=carried_finds(state, self.ruleset, state.pcs(self._player_id)),
            gear=self._gear(state),
            details=_details(state, state.pcs(self._player_id)),
            open_question=open_about(state, state.turn + 1) is not None,
        )

    def _gear_label(self, button: str, actor: str | None) -> str:
        """The story line for an Items drawer button: its label and the item's name."""
        with self._open():
            state = self._state
        if not isinstance(self.ruleset, GearSlots):
            return button
        view = self.ruleset.gear_view(actor or self._due(state), state.to_json())
        rows = (r for _, rows in view.slots for r in rows)
        row = next((r for r in rows if r.move and r.move.id == button), None)
        return f"{row.move.label}: {row.name}" if row and row.move else button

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
        attrs = {**attrs, **own_systems(self.ruleset).in_slots(attrs)}
        ruleset = self.ruleset
        return SheetCard(
            pc,
            entity_title(attrs) or pc,
            ruleset.health(attrs),
            ruleset.bars(attrs) if isinstance(ruleset, ExtraBars) else (),
            ruleset.sheet_view(attrs) if isinstance(ruleset, SheetLayout) else SheetView(),
            attrs.get("dead") is True,
        )

    def _party(self, state: GameState) -> Iterator[tuple[str, str, JSON]]:
        for pc in state.party:
            attrs = _for_player(state.entities[pc].attrs, own_systems(self.ruleset))
            yield pc, entity_title(attrs) or pc, attrs

    @contextmanager
    def _open(self) -> Iterator[MemoryStore]:
        """Hold the campaign lock with the store open and the state up to date."""
        with (
            self._lock,
            MemoryStore(self.path, require_campaign=True, read_only=self._reading) as store,
        ):
            if self._undos != _undos.get(self.path.resolve(), 0):
                self._restart(store)  # another session undid a turn
            self._catch_up(store)
            yield store

    def _restart(self, store: MemoryStore) -> None:
        """Forget the played turns and replay them from the start state."""
        has_map = self._state.has_map
        self._state = store.load_campaign()[3]
        self._state.has_map = has_map
        self._latest = None
        self._locations.clear()
        self._record_location(self._state)
        self._item_changes.clear()
        self._undos = _undos.get(self.path.resolve(), 0)
        self._catch_up(store)

    def drop_waiting(self, turn: int) -> None:
        """Drop ``turn``, which still waits, without running it: the way out if it can't go
        on (D-412). Raises ``LookupError`` when it waits no more, so that a late press can't
        take back a turn that was finished meanwhile."""
        with self._open() as store:
            if turn != self._state.turn + 1 or store.waiting_turn() is None:
                raise LookupError("That turn no longer waits.")
            self._drop_waiting(store)

    def undo_turn(self, turn: int | None = None) -> None:
        """Take back the latest turn (D-085): delete it, put back the records it wrote,
        and rebuild the state from the turns before it. ``turn``, if given, must be the
        latest turn, so a repeated request doesn't undo two. Raises
        :class:`TurnWaitingError` while a roll waits, and ``LookupError`` with no turn."""
        with self._open() as store:
            if self._waiting_turn(store) is not None:
                raise TurnWaitingError
            last = self._state.turn
            if last == 0 or (turn is not None and turn != last):
                raise LookupError("There is no such turn to undo.")
            touched = store.written_on(last)  # the records the undone turn wrote
            seen = dict.fromkeys(touched, 0)
            before = store.load_campaign()[3]
            for event in store.iter_events():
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
            _dropped.pop(key, None)
            self._restart(store)

    def _catch_up(self, store: MemoryStore) -> None:
        """Apply turns committed since this session last looked, in order."""
        state = None  # one copy for all the new turns, so a bad record leaves ours as it was
        for event in list(store.iter_events(after_turn=self._state.turn)):  # frees the file
            if state is None:
                state = self._state.copy()
            party = state.party or [self._player_id]
            before = {pc: carried(state.entities[pc].attrs) for pc in party}
            _replay(state, event)
            self._item_changes[event.turn] = _item_changes(state, before)
            self._latest = event
            self._record_location(state)
        if state is not None:
            self._state = state

    def _record_location(self, state: GameState) -> None:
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
        cards = self.ruleset.roll_cards(resolution) if resolution else []
        cards = [card for card in cards if event.rolls or card.line]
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
            told = player_attack or foe_attacks or any(card.line for card in cards)
            if combat_test is None and not told:
                combat_test = own[0].label  # the action's own roll, after the foes' (#565)
        chain = self._locations.get(event.turn, ())
        before = self._locations.get(event.turn - 1)
        moved = bool(chain and before and chain[0].id != before[0].id)
        actor = event.action.actor if event.action is not None else None
        actor = (resolution.details.get("actor") if resolution else None) or actor
        known = self._state.entities.get(actor) if isinstance(actor, str) else None
        return TurnView(
            turn=event.turn,
            actor_name=entity_title(known.attrs) if known else None,
            player_input=event.player_input,
            narration=event.narration,
            outcome=self.ruleset.narration_brief(resolution) if resolution else None,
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
            attacks=(player_attack, *foe_attacks) if player_attack else foe_attacks,
            combat_test=combat_test,
            slip=slip,
            cards=tuple(cards),
            item_changes=self._item_changes.get(event.turn, ()),
            pressed=event.action is not None
            and not any(call.role == "intent" for call in event.llm_calls),
        )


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
    for delta in event.resolution.deltas if event.resolution else ():
        apply_recorded_in_place(state, delta)
    for delta in event.extracted:
        apply_recorded_in_place(state, delta)
    state.turn = event.turn


def _dump(state: GameState, eid: str) -> str | None:
    entity = state.entities.get(eid)
    return None if entity is None else json.dumps(entity.to_json(), sort_keys=True)


def _item_changes(state: GameState, before: dict[str, dict[str, int]]) -> tuple[ItemChange, ...]:
    """What each party member's items changed by in a turn, gains first (issue #283)."""
    changes = []
    for pc, had in before.items():
        entity = state.entities.get(pc)
        now = carried(entity.attrs) if entity else {}
        name = (entity_title(entity.attrs) if entity else None) or pc
        for item in dict.fromkeys([*had, *now]):
            if (diff := now.get(item, 0) - had.get(item, 0)) != 0:
                changes.append(ItemChange(name, item, diff))
    return tuple(sorted(changes, key=lambda c: c.count < 0))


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


def _fighters(state: GameState) -> list[str]:
    """Everyone in the fight, joiners too; empty outside a fight."""
    fight = state.fight if isinstance(state.fight, dict) else {}
    return [*fight.get("fighters", []), *fight.get("joining", []), *fight.get("foes", [])]


def _foe(state: GameState, eid: str, pcs: Collection[str]) -> bool:
    """Fighting the party now, or waiting to as a start's foe (issues #537, #453)."""
    entity = state.entities.get(eid)
    if entity is None or eid in pcs or entity.attrs.get(COMPANION) is True:
        return False
    return START_FOE in entity.attrs or eid in _fighters(state)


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


def _bond_side(attrs: JSON, about: Sequence[str]) -> str:
    """Who a player character is, for a bond suggestion: their name and public text."""
    parts = [f"{k}: {attrs[k]}" for k in about if isinstance(attrs.get(k), str)]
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


def _for_player(attrs: JSON, own: OwnSystems = NO_SYSTEMS) -> JSON:
    """A copy of a character's attributes the player may see: hidden ``notes`` and the
    ``sheet`` are only for the AI and never reach the browser (D-032, D-068). A field whose
    name starts with ``_`` is a ruleset's bookkeeping, such as a day's count of uses."""
    shown = {
        k: copy.deepcopy(v)
        for k, v in attrs.items()
        if k not in HIDDEN and k not in own.hidden and not k.startswith("_")
    }
    shown.update(own.in_slots(attrs))  # a special item by its name (D-136)
    return shown

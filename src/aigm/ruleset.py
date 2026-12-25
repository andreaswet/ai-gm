"""The ruleset plug-in contract.

Everything the engine knows about a game system goes through this module.
Core code must depend on these types only, never on a concrete ruleset.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from aigm.dice import Dice, Roll

if TYPE_CHECKING:
    from aigm.core.board import Square, Ways
    from aigm.core.decks import Lashed
    from aigm.core.terrain import Terrain

JSON = dict[str, Any]

ITEM_NAMES = "item_names"
"""The attribute holding what the story calls items kept under a rules name: the item's
name to the story's, such as rations bought as a bag of apples (#923)."""

ITEM_WEAR = "item_wear"
"""The attribute holding how worn or ready carried things are, in the ruleset's own terms: by
name, a list with one number for each thing that isn't as new. Each goes where its thing goes,
so dropping and picking up repairs nothing (D-250)."""

START_FOE = "start_foe"
"""The attribute holding a start foe's kind from the rules pack (D-129)."""

FIGHTS_AS = "fights_as"
"""The attribute holding the foe kind from the rules pack that a setting's person fights as,
whatever kind the GM gives them (D-334)."""

START_DISTANCE = "start_distance"
"""The attribute holding how far, in meters, a start foe stands when the fight begins (#620)."""

FOE_PURPOSE = "foe_purpose"
"""The attribute holding what a setting's foe is there for, in one line (D-198)."""

FOE_BREAKS = "foe_breaks"
"""The attribute holding when a setting's foe gives up the fight: one of
:data:`BREAK_POINTS` (D-198). A ruleset that knows the idea applies it; others ignore it."""

ALLY = "fights_beside"
"""The attribute code sets on someone who fights on the party's side for this fight only
(D-279). They are no companion: they take no orders."""

STAYS = "stays"
"""The attribute holding the ID of the place a companion was told to stay at (D-282). Code
keeps them there, so they don't travel with the party until told to come along."""

TRAVELLERS = "travellers"
"""The detail listing who made a journey a ruleset resolved. It worked out the journey for
them alone, so nobody it left out turns up at its end (D-282)."""

BREAK_POINTS = ("first_blood", "half", "leader", "never")
"""``leader``: it flees once a leader on its side is down (D-208)."""

FOE_WHEN = "foe_when"
"""The attribute holding when a place's foe is there: one of :data:`DAY_OR_NIGHT` (D-335)."""

DAY_OR_NIGHT = ("day", "night")

FOE_AIM = "foe_aim"
"""The attribute holding how a setting's foe moves on a fight board: one of :data:`FOE_AIMS`
(D-310). A ruleset that knows the idea applies it; others ignore it."""

FOE_AIMS = ("close_in", "keep_distance", "hold", "protect")
"""``hold``: it stays about its first square. ``protect``: it stays by its side's leader."""

START_JOINS = "start_joins"
"""The attribute holding the round in which a hidden start foe joins the fight (D-208)."""

ONWARD = "onward"
"""On the details of a flight that got the party away: the trip played after it on the same
turn, as rows of its ``success``, ``summary`` and ``details`` (D-227, #922)."""

TYPED = "typed"
"""Set on a resolution's details when the action came from the player's own words, not a
button (D-226). Typed play has no End-turn button, so a ruleset may end a fight turn once
its action is used."""

FOE_DISTANCE_MAX = 100
"""The farthest a foe may start a fight from the party, in meters (#620)."""

DANGER_WORDS = ("weak", "normal", "tough")
"""How dangerous a character is the first time it fights, in words (D-033)."""

CREATURE_WORDS = ("humanoid", "animal", "monster")
"""What kind of creature a non-player character is (D-049). A ruleset decides what each
kind may do; a character without one counts as ``humanoid``."""


class RulesPackError(ValueError):
    """A rules data pack that is missing, invalid, or wrong for the ruleset (D-024)."""


class UnknownTargetError(KeyError):
    """The action names a target ID that is absent from the game state."""


class IntentError(ValueError):
    """The action chooses something the ruleset doesn't offer, such as an unknown skill
    or a helper who isn't present. The pipeline counts it as an intent failure (D-037).
    """


class StoryOnly(IntentError):
    """The action is no matter for the rules, such as walking to a spot in the same place
    or using an item with no rule effect (D-176). Outside a fight the turn goes on as
    story, with no refusal shown; in a fight it is refused like any intent failure."""


@dataclass(frozen=True)
class Foe:
    """A present character fighting the actor this turn, as the intent model named it.

    ``danger`` is one of :data:`DANGER_WORDS`, or ``None`` when the model gave
    none. A ruleset uses it only on the character's first fight (D-033). ``creature``
    is one of :data:`CREATURE_WORDS`, or ``None``, used the same way (D-049). ``kind`` is
    a foe kind the ruleset offers, or ``None``; the ruleset checks it (D-054).
    ``distance`` is how far from the party, in meters, the foe stands when a fight without
    a board begins; 0 is melee (issue #620).
    """

    id: str
    danger: str | None = None
    creature: str | None = None
    kind: str | None = None
    distance: int = 0


@dataclass(frozen=True)
class Action:
    """A mechanical action the intent parser extracted from player text."""

    kind: str
    actor: str
    params: JSON = field(default_factory=dict)
    foes: tuple[Foe, ...] = ()
    """Present characters fighting the actor this turn. Checked by the pipeline: each
    is an existing character in the scene, other than the actor."""
    surprise: tuple[str, ...] = ()
    """The characters who make a surprise attack as a new fight begins, as the AI as GM
    deemed it (D-047): all player characters or all foes, never both. Checked by the
    pipeline; empty when there is no surprise or a fight is already on."""
    board: JSON | None = field(default=None, kw_only=True)
    """The square-grid board a fight that begins this turn is fought on (D-120), as
    ``aigm.core.board.Board.to_json`` gives it; set by the pipeline, ``None`` without one."""
    route: JSON | None = field(default=None, kw_only=True)
    """The way to the place ``params["to"]`` names, worked out by code from the setting's
    map (D-217); set by the pipeline, ``None`` when either end is on no map. Keys: ``to``
    (place ID), ``unit``, ``hex_size``, and ``water`` and ``land``, each ``None`` or
    ``{"hexes", "length", "heading", "passes"}``. A ruleset takes a journey's length from
    it instead of the model's."""
    waters: JSON | None = field(default=None, kw_only=True)
    """The chart round the party's own ship when ``params["target"]`` names another place and
    no fight is on, as :meth:`aigm.core.terrain.Terrain.around` gives it (D-252); set by the
    pipeline, ``None`` without a chart. A sea fight that begins takes its shore from it."""


@dataclass(frozen=True)
class StateDelta:
    """One proposed change to game state, e.g. set entity attribute."""

    op: str  # "set" | "add" | "remove" | "create"
    target: str  # entity id
    path: str  # dotted attribute path, "" for whole entity
    value: Any = None


@dataclass
class Resolution:
    """Outcome of resolving an action. Facts only; no prose.

    For combat display, ``details["attack"]`` records the actor's own attack.
    It contains the display names ``name`` (attacker) and ``target``, a boolean
    ``hit`` and a nonnegative integer ``damage`` (zero on a miss).
    ``resolve_attacks`` preserves that record and adds ``details["attacks"]``
    in resolution order. Those rows have the same ``name``, ``hit`` and
    ``damage`` fields and share the target name in ``details["defender"]``.

    For the roll slip, ``details["slip"]`` may list ``[label, text]`` pairs the
    player sees under the test, in order, such as each boon with its reason
    (D-037). A ruleset that sends it for a test sends at least one row. With
    ``details["test_label"]`` as "" nothing was tested, and the rows stand alone (D-290).

    ``details["pays_most"]`` is the most coins anyone in the story may pay the party this turn
    on top of what the rules paid: 0 when they paid the whole price of a deal (D-292).

    ``details["settled"]`` is ``True`` for plain business that needs no words of the GM's own,
    such as cargo sold. Pressed as a button outside a fight it makes no model call, and the
    next turn that is told mentions it (D-294).

    ``details["acting"]`` may list the IDs of other characters who took part in the
    action, such as a group making one attempt together; the narrator is not told that
    they did nothing this turn.

    ``details["encounter"]`` is ``True`` when the ruleset rolled that a random encounter
    happens (D-119). The pipeline then writes ``details["encounter_source"]``: ``"table"``
    when the setting's encounter table gave it, else ``"made up"`` (D-128).

    ``details["setback"]`` is ``1`` when the action's roll failed outside a fight and ``2``
    when it came out at its worst (such as a demon): a mission's threat grows by that much
    (D-187). Rolls that didn't happen, and attacks in a fight, leave it out.

    ``details["picks"]`` is written by the pipeline, not the ruleset: the
    player's picks at a waiting roll, in order, so the turn can be replayed (D-038).
    ``details["actor"]`` is also the pipeline's: who acted, written only when the player
    plays a party, so a replay picks the same character (D-035).
    """

    success: bool
    summary: str
    deltas: list[StateDelta] = field(default_factory=list)
    details: JSON = field(default_factory=dict)

    @property
    def player_attack(self) -> AttackRecord | None:
        return AttackRecord.from_json(self.details.get("attack"))

    @property
    def foe_attacks(self) -> tuple[AttackRecord, ...]:
        rows = self.details.get("attacks")
        defender = self.details.get("defender")
        if not isinstance(rows, list) or not isinstance(defender, str) or not defender:
            return ()
        return tuple(  # a row names its own target when foes choose whom to attack (D-045)
            attack
            for row in rows
            if (attack := AttackRecord.from_json(row, None if row.get("target") else defender))
            is not None
        )


@dataclass(frozen=True)
class Choice:
    """Something the player may do after their own roll, before the turn goes on (D-038).

    The engine shows it as a button without knowing what it means. ``options``
    are ``(value, label)`` pairs; when there are any the player must pick one.
    When ``ask`` is set the player must also write a short answer to it.
    """

    id: str
    label: str
    hint: str = ""
    options: tuple[tuple[str, str], ...] = ()
    ask: str = ""
    enabled: bool = True
    """False for a choice shown greyed, with ``reason`` why it can't be picked now."""
    reason: str = ""
    default: bool = False
    """Picking it does what Continue does (D-163): the page shows it in Continue's place."""


@dataclass(frozen=True)
class Pick:
    """The player's pick at a waiting roll: a choice's ``id``, an option and the answer."""

    choice: str
    option: str | None = None
    text: str = ""


@dataclass(frozen=True)
class Button:
    """A button the ruleset offers the player's character (D-035).

    The engine draws it without knowing what it means. A greyed button (``enabled`` false)
    says why in ``reason``. ``options`` are ``(value, label)`` pairs, such as targets; when
    there are any the player must pick one before pressing.
    """

    id: str
    label: str
    enabled: bool = True
    reason: str = ""
    options: tuple[tuple[str, str], ...] = ()
    intent: bool = False
    """Send its label and selected option as player intent for a GM judgment (D-057)."""
    roll: str = ""
    """The roll a press makes, one short line from :class:`RollPreviews` (D-165): what every
    option shares."""
    option_rolls: tuple[str, ...] = ()
    """What each option adds to ``roll``, in the order of ``options`` (D-165)."""
    why: str = ""
    """The reasons for the roll's boons and banes that every option shares (D-165)."""
    option_whys: tuple[str, ...] = ()
    """What each option adds to ``why``, in the order of ``options`` (D-165)."""
    group: str = ""
    """Where the fight panel lists it: ``"attack"``, ``"defend"``, ``"move"``, ``"end"`` for the
    one that ends the turn (D-259) or ``""`` for anything else (D-200). The ruleset decides; the
    engine only sorts and styles by it."""
    icon: str = ""
    """What it does, in one word, for its picture on the play screens (D-354), such as
    ``"shoot"`` or ``"ram"``. The web app draws what it knows and a plain mark for the rest."""
    confirm: str = ""
    """What to know before pressing, for a choice hard to take back: its options then open
    below this line instead of one press doing it (D-255)."""
    option_lists: tuple[tuple[tuple[str, str], ...], ...] = ()
    """What each option brings, in the order of ``options``, as ``(thing, amount)`` rows. An
    option with rows opens a pop-up that lists them before anything happens, the last row being
    what they come to (D-290, D-292)."""
    go: str = "Take"
    """The word on the button in that pop-up."""


@dataclass(frozen=True)
class RollPreview:
    """A roll shown before the press (D-165), in player words written by the ruleset."""

    parts: tuple[str, ...]
    """Short parts for the one line on the button: first the skill and the number to roll
    against, then a short count such as "bane" or "3 banes"."""
    reasons: tuple[str, ...] = ()
    """One line for each boon or bane known now, such as "Bane: worn condition"."""


@runtime_checkable
class RollPreviews(Protocol):
    """Optional: the roll a button press will make, shown on the button before the press
    (D-165)."""

    def roll_preview(
        self, actor: str, button: str, option: str | None, state: JSON
    ) -> RollPreview | None:
        """The roll a press makes, or ``None`` when it makes no such roll."""
        ...


@dataclass(frozen=True)
class HitChance:
    """The chance that an attack hits, before the press (D-254), worked out by the ruleset."""

    target: str
    percent: int
    """Of the attack roll. What the target may still do about a hit, such as parry, is not
    in it."""
    reasons: tuple[str, ...] = ()
    """What makes the chance what it is, one line each: first the roll and its number."""


@runtime_checkable
class HitChances(Protocol):
    """Optional: the chance to hit of a button press that attacks someone (D-254)."""

    def hit_chance(
        self, actor: str, button: str, option: str | None, state: JSON
    ) -> HitChance | None:
        """The very chance the press then rolls against, or ``None`` when it makes no
        attack roll."""
        ...


@dataclass(frozen=True)
class PanelRow:
    """One line of the fight panel: who, how they stand, and their HP."""

    id: str
    name: str
    detail: str = ""
    hp: tuple[int, int] | None = None
    acted: bool = False
    """True once this fighter has acted this round: the order strip marks it (D-163)."""
    bar: Bar | None = None
    """A pool to show as a bar instead of ``hp``, such as a ship's hull (D-295)."""
    state: str = ""
    """A word that always shows, such as "surrendered"; ``detail`` may wait for a look."""
    look: str = ""
    """What to draw for a ship, as in ``HexBoards``, with "-down" for one whose sails are
    down; empty for a fighter."""


@dataclass(frozen=True)
class Panel:
    """What the fight panel shows: a heading, the order of action, and the buttons."""

    heading: str
    rows: tuple[PanelRow, ...]
    buttons: tuple[Button, ...] = ()
    log: tuple[str, ...] = ()
    """The round so far: each result in the order it happened (D-043)."""
    docked: bool = False
    """Whether it lies open beside the story as in a fight, for a decision that is waiting,
    and not in a drawer (D-255)."""
    note: str = ""
    """One line under the heading, such as what the party can pay with (D-292)."""
    moves: Bar | None = None
    """How far whoever acts can still move this turn, and in what unit (D-354)."""


@dataclass(frozen=True)
class FoeTurn:
    """A foe about to act who has a choice: among several player characters to attack
    (D-045), or to wait instead (D-049).

    ``targets`` are ``(id, name)`` pairs, the default first; ``waits`` are the ``(id,
    name)`` pairs the foe may swap cards with, empty when it can't wait; ``log`` is the
    round so far (D-043), which the AI as GM reads before it picks.
    """

    foe: str
    name: str
    targets: tuple[tuple[str, str], ...]
    log: tuple[str, ...] = ()
    waits: tuple[tuple[str, str], ...] = ()
    question: str = ""
    """When set, the offered options answer this question instead of choosing a target."""


@runtime_checkable
class GMActionChoices(Protocol):
    """A ruleset can ask the GM for a decision that applies during an action."""

    def action_choice(
        self, action: Action, state: JSON, pick: Pick | None = None
    ) -> FoeTurn | None: ...

    def with_action_choice(self, action: Action, option: str) -> Action: ...


@dataclass(frozen=True)
class ClockUnit:
    """A unit of game time: its name and its length in the ruleset's smallest unit.

    A ruleset lists its units smallest first; the first has ``size`` 1 and each
    one is a whole number of the one before (D-039). ``names``, when given, name each
    count of the unit within the next larger one, such as the parts of a day, and the
    clock then shows the name instead of a number (D-204). ``dark`` are those of the names
    when it is night outdoors (D-335).
    """

    name: str
    size: int
    names: tuple[str, ...] = ()
    dark: tuple[str, ...] = ()


@dataclass(frozen=True)
class CardPart:
    """One block of a roll card: a heading with its total, then the lines that make it up,
    such as a die and each modifier."""

    label: str
    total: str = ""
    lines: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class CardVersus:
    """The roll against the number it had to beat, and the margin in words."""

    roll: str
    target: str
    margin: str
    good: bool


@dataclass(frozen=True)
class CardHealth:
    """One character's HP before and after the roll."""

    name: str
    before: int
    after: int
    most: int


@dataclass(frozen=True)
class CardDie:
    """One die as it landed: how many sides it has and the face it shows."""

    sides: int
    face: int


@dataclass(frozen=True)
class RollCard:
    """What the dice panel shows for one roll (D-065). The ruleset writes every word; the
    engine draws it without knowing what it means.

    ``outcome`` is the badge, such as "Hit"; ``good`` colours it, from the roller's side
    (``None`` for neither). ``tags`` sit beside ``subtitle``, such as a weapon's damage.

    ``dice`` are the dice to show spinning (D-155). The play page spins the dice of a turn's
    first card that has any, so a ruleset gives them to the player's own rolls only.
    ``slip`` puts the title and the outcome on the roll slip under the turn as well, for what
    no attack there tells, such as HP lost to a wound.
    """

    title: str
    outcome: str
    good: bool | None = None
    subtitle: str = ""
    tags: tuple[str, ...] = ()
    parts: tuple[CardPart, ...] = ()
    versus: CardVersus | None = None
    health: tuple[CardHealth, ...] = ()
    notes: tuple[str, ...] = ()
    dice: tuple[CardDie, ...] = ()
    slip: bool = False


@dataclass(frozen=True)
class AttackRecord:
    attacker: str
    target: str
    hit: bool
    damage: int

    @classmethod
    def from_json(cls, row: object, defender: str | None = None) -> AttackRecord | None:
        if not isinstance(row, dict):
            return None
        attacker = row.get("name")
        target = defender if defender is not None else row.get("target")
        hit = row.get("hit")
        damage = row.get("damage")
        if (
            not isinstance(attacker, str)
            or not attacker
            or not isinstance(target, str)
            or not target
            or not isinstance(hit, bool)
            or type(damage) is not int
            or damage < 0
            or (not hit and damage != 0)
        ):
            return None
        return cls(attacker, target, hit, damage)


@runtime_checkable
class DeclinedChoices(Protocol):
    """Optional continuation when declining a roll choice still has consequences."""

    def decline_choice(
        self, action: Action, resolution: Resolution, state: JSON, dice: Dice
    ) -> Resolution | None:
        """Return the result of continuing, or None when the existing result stands."""
        ...


@runtime_checkable
class CompelledTurns(Protocol):
    """Optional rules that resolve a character's turn before their intended action."""

    def resolve_compelled(self, action: Action, state: JSON, dice: Dice) -> Resolution | None: ...


@runtime_checkable
class RelatedActions(Protocol):
    """Optional ruleset support for actions that share an interval in one message."""

    def resolve_followup(
        self, action: Action, state: JSON, dice: Dice, earlier: Sequence[tuple[JSON, Resolution]]
    ) -> Resolution:
        """Resolve an `also` action with earlier results and their before states."""
        ...


@runtime_checkable
class PeopleSeeds(Protocol):
    """Optional: who people are in this game (D-068). A ruleset without it still writes
    sheets, without these fields."""

    def person_seed(self, dice: Dice, local: Mapping[str, int]) -> dict[str, str]:
        """Picks code makes with ``dice`` when a person first gets a sheet, such as kin and
        age, as short texts the sheet writer reads. ``local`` holds the place's own kin
        weights, if the setting gives any."""
        ...


@dataclass(frozen=True)
class Bar:
    """A pool a character's plate shows under its HP, such as willpower (issue #282)."""

    label: str
    current: int
    maximum: int


@runtime_checkable
class ExtraBars(Protocol):
    """Optional: more bars for a party member's plate than :meth:`Ruleset.health`."""

    def bars(self, character: JSON) -> tuple[Bar, ...]: ...


@dataclass(frozen=True)
class SheetBox:
    """One attribute box across the top of the character sheet (D-157). ``short`` is the
    box's label (three letters or fewer), ``name`` the full word for screen readers and
    skill groups, ``note`` a short figure under the value ("+D4"), and ``harmed`` the
    condition that weighs on it now, if any."""

    short: str
    name: str
    value: str
    note: str = ""
    harmed: str = ""


@dataclass(frozen=True)
class SheetRow:
    """One line of a sheet section: a label, a value, a short ``mark`` before the label
    (such as trained) and a ``note`` on how the value is made, opened on a tap."""

    label: str
    value: str = ""
    mark: str = ""
    note: str = ""


@dataclass(frozen=True)
class SheetSection:
    """A titled part of the sheet, such as skills or weapons. ``groups`` are ``(title,
    rows)``; a section with one group may leave its title empty. ``legend`` explains the
    marks in one line."""

    title: str
    groups: tuple[tuple[str, tuple[SheetRow, ...]], ...]
    legend: str = ""


@dataclass(frozen=True)
class SheetView:
    """How the character sheet shows a player character, in the ruleset's own words
    (D-157): a ``line`` under the name ("Human · Fighter"), the active conditions with
    what they harm, the attribute boxes and the sections below them, in order."""

    line: str = ""
    conditions: tuple[str, ...] = ()
    boxes: tuple[SheetBox, ...] = ()
    sections: tuple[SheetSection, ...] = ()


@runtime_checkable
class SheetLayout(Protocol):
    """Optional: the character sheet's layout for a player character (D-157). Without it
    the sheet shows only the name, HP and bars."""

    def sheet_view(self, character: JSON) -> SheetView: ...


@dataclass(frozen=True)
class GearRow:
    """One line of the Items drawer (issue #582): the item, how many, one state word such
    as lit, and a button that moves it, such as "Take in hand". The button's id goes to
    :meth:`Ruleset.press` like an Abilities drawer button; with ``folded`` it sits behind
    a tap on the row, so a long list doesn't show a button per line."""

    name: str
    count: int = 1
    state: str = ""
    move: Button | None = None
    folded: bool = False


@dataclass(frozen=True)
class GearView:
    """A character's gear by where it is (issue #582): the ``load`` first, then ``slots``
    as ``(title, rows)`` in the ruleset's order and words, such as worn, in hand, pack."""

    load: Bar | None = None
    slots: tuple[tuple[str, tuple[GearRow, ...]], ...] = ()


@runtime_checkable
class GearSlots(Protocol):
    """Optional: the Items drawer as slots. Without it the drawer lists the items."""

    def gear_view(self, actor: str, state: JSON) -> GearView: ...


@runtime_checkable
class WornItems(Protocol):
    """Optional: what a character wears or holds, when the sheet keeps it apart from the items
    carried, so that a thing going from hand to pack isn't told as gained."""

    def worn_items(self, character: JSON) -> tuple[str, ...]: ...


@dataclass(frozen=True)
class GearFact:
    """One number of a thing on the Inventory page. ``better`` compares it with ``than``, the
    same number of what is worn or held in its place now: 1 better, -1 worse."""

    label: str
    value: str
    better: int = 0
    than: str = ""


@dataclass(frozen=True)
class GearItem:
    """One thing on the Inventory page (D-250): its ``group`` in the pack, one number or word
    for its tile (``stat``), a ``state`` such as broken, and what may be done with it now."""

    name: str
    count: int = 1
    group: str = ""
    kind: str = ""
    stat: str = ""
    state: str = ""
    facts: tuple[GearFact, ...] = ()
    text: str = ""
    moves: tuple[Button, ...] = ()
    """The main move first. A button's id goes to :meth:`Ruleset.press`; its options are who
    a thing can be given to."""


@dataclass(frozen=True)
class GearPlace:
    """A place on the body, such as the head: what is there, or the words for nothing."""

    id: str
    item: GearItem | None
    empty: str


@dataclass(frozen=True)
class GearPage:
    """Everything a character wears, holds and carries, for the Inventory page (D-250)."""

    body: tuple[GearPlace, ...]
    pack: tuple[GearItem, ...]
    load: Bar | None = None
    """How many things they carry, of the most they can. ``ease`` is how many cost nothing,
    and ``note`` says so, or what carrying more costs them now."""
    ease: int = 0
    note: str = ""

    @property
    def over(self) -> bool:
        return self.load is not None and self.load.current > self.ease


@runtime_checkable
class Inventory(Protocol):
    """Optional: an Inventory page of its own, for a ruleset that knows what sits where on
    the body (D-250). Its buttons are the ones ``press`` knows as ``gear:...``."""

    def gear_page(self, actor: str, state: JSON) -> GearPage: ...


@runtime_checkable
class PlayScreens(Protocol):
    """Rulesets whose game has play screens of its own (D-354)."""

    def play_screens(self) -> tuple[str, ...]:
        """The IDs of the web app's play screens the player may switch to. The first one shows
        until the player picks."""
        ...


@dataclass(frozen=True)
class AbilityRow:
    """One line of the Abilities drawer (D-093): what the ability costs and does, and its
    Use button when it is used on its own. ``note`` says how else it is used, such as on a
    roll or always on. A greyed Use button (``enabled`` false) folds the row under "Not
    possible now" with its ``reason`` (issue #584). ``group`` is the heading the row sits
    under, such as a spell's school; empty for the character's own abilities."""

    name: str
    text: str = ""
    cost: str = ""
    use: Button | None = None
    note: str = ""
    group: str = ""


@runtime_checkable
class AbilityLists(Protocol):
    """Optional: a character's abilities for the Abilities drawer. A Use button's id goes
    to :meth:`Ruleset.press` like a fight panel button."""

    def ability_rows(self, actor: str, state: JSON) -> tuple[AbilityRow, ...]: ...


@runtime_checkable
class HexBoards(Protocol):
    """Optional: the hex board of the fight in progress, for the AI and the play page
    (D-123): ``board`` (``aigm.core.hexes.HexBoard.to_json``), ``markers`` (by entity id:
    ``at``, a hex name, ``facing`` 0-5, ``party``, whether it is the player's side, and
    ``look``, what to draw: "small", "large", "beast" or "fort"), ``note``, the ruleset's own
    line about the board (such as the wind), and ``lost``, the ids of those already gone;
    ``None`` without a hex-board fight."""

    def hex_board(self, state: JSON) -> JSON | None: ...


WALK_TO = "walk_to"
"""The press that walks to a square of the board, named by its option (D-259). It is no button
of the panel: the squares it takes are the board's ``reach``."""


@runtime_checkable
class FightBoards(Protocol):
    """Optional: the square-grid board of the fight in progress, for the AI and the play
    page (D-120): the board's JSON with ``size`` (a square's side), ``unit`` (``m`` when left
    out), ``party`` (the ids on the player's side), ``reach`` (by id, the squares the
    character whose turn it is may still walk to, each with its
    :class:`aigm.core.board.Walk`), ``left`` (by id, how far that character may still walk, in
    ``unit``) and ``lying`` (by id, the square and the word for each who lies on the ground,
    D-254), and the square each fighter stands on; ``None`` without a board fight. ``actor``
    is who acts next, where the rules leave that to the player. With a board, ``press`` takes
    :data:`WALK_TO` too."""

    def fight_board(
        self, state: JSON, actor: str | None = None
    ) -> tuple[JSON, dict[str, Square]] | None: ...

    def board_ways(self) -> Ways | None:
        """What the names on a board do to walking and sight, so that code can make and
        check a fair map before the fight (D-245); ``None`` when fights here use no board."""
        ...


@runtime_checkable
class Boardings(Protocol):
    """Optional: two ships lashed together, so that a fight that begins now goes on across
    both their decks (D-261)."""

    def lashed_ships(self, state: JSON, actor: str) -> Lashed | None:
        """The two ships when ``actor`` is aboard one of them, else ``None``."""
        ...


@runtime_checkable
class ItemHints(Protocol):
    """Optional: an example of how a player would use an item, for the inventory (#229)."""

    def item_hint(self, name: str) -> str | None: ...


@runtime_checkable
class Terms(Protocol):
    """Optional: the rules' words with one plain line each, in the ruleset's own wording
    (D-281). A word the sheet shows as a box's ``name`` or a bar's ``label`` opens its line on
    a tap; Help lists them all."""

    def terms(self) -> Mapping[str, str]: ...


@runtime_checkable
class PersonStats(Protocol):
    """Optional: game stats the AI picks for a newly named person from the ruleset's lists,
    such as a profession and skills (#329). Code checks the picks and sets the numbers."""

    def person_stats_schema(self) -> JSON | None:
        """The JSON schema of the picks, or ``None`` when the ruleset has none to offer."""
        ...

    def person_stats(self, picks: object) -> tuple[JSON, str | None]:
        """The attributes to set from the picks, or ``({}, reason)`` when they don't fit."""
        ...


@runtime_checkable
class Coins(Protocol):
    """Optional: the coins characters carry, each with its worth in the smallest coin."""

    def coin_units(self) -> dict[str, int]: ...


@runtime_checkable
class Orders(Protocol):
    """Optional: the test a risky order to a companion needs (D-035, D-146)."""

    def order_test(self, actor: str, companion: str) -> Action | None:
        """The ruleset's action for ``actor`` persuading ``companion``, or ``None``."""
        ...


@runtime_checkable
class Tasks(Protocol):
    """Optional: rolls for a hard task a setting place names (D-145)."""

    def task_action(self, actor: str, roll: str) -> Action | None:
        """The ruleset's own action that rolls ``roll`` (a skill or attribute name) for
        ``actor``, or ``None`` when these rules have no such roll."""
        ...

    def task_points(
        self, actor: str, points: Mapping[str, int], state: JSON, most: bool = False
    ) -> list[StateDelta] | None:
        """Deltas taking ``points`` such as ``hp`` or ``wp`` from ``actor``, or ``None``
        when they can't be paid. With ``most``, take what can be taken instead: the try
        was paid for when it began, but the roll or a blow may have spent some since."""
        ...

    def task_time(
        self, actor: str, amount: int, state: JSON, dice: Dice
    ) -> tuple[list[StateDelta], list[str]]:
        """Deltas passing ``amount`` of the smallest clock unit, with everything these
        rules run as time passes (healing, lights, effects running out), and a line for
        the narrator for each such change."""
        ...


@runtime_checkable
class Errands(Protocol):
    """Optional: how an errand went when a person sent off by the party is due back (D-149).
    ``kind`` is ``ask``, ``buy``, ``scout`` or ``deliver``."""

    def errand(self, person: str, kind: str, state: JSON, dice: Dice) -> tuple[str, str]:
        """``done``, ``part`` (a lead), ``failed`` or ``held`` (caught, alive, until the
        party frees them), rolled with ``dice``, and a short line saying what was rolled."""
        ...

    def errand_mishap(
        self, person: str, kind: str, outcome: str, state: JSON, dice: Dice
    ) -> tuple[str, list[StateDelta]]:
        """What an errand that ended as ``outcome`` also turned into, and what it cost them
        (D-275): ``false`` (the news is wrong), ``hurt``, ``followed`` (by a stranger) or
        ``""`` for nothing more. Its dice are hidden ones."""
        ...

    def hired(self, person: str, state: JSON) -> bool:
        """Whether ``person`` works for the party under these rules, such as a hire."""
        ...


@runtime_checkable
class Sentences(Protocol):
    """Optional: what the law asks for a crime of each size, ``minor``, ``serious`` or
    ``grave`` (D-143): a fine in the smallest coin and a stay in the cells in the smallest
    clock unit. Without it, crimes are remembered but nobody fines the player."""

    def sentence(self, size: str) -> tuple[int, int]: ...


@dataclass(frozen=True)
class TakenOff(StateDelta):
    """A delta that takes one worn thing off its owner, and what is kept about that thing."""

    wear: int | None = None
    """Its number in ``ITEM_WEAR``, for whoever takes it, or ``None`` when it is as new."""
    also: tuple[StateDelta, ...] = ()
    """What else changes for the owner without it."""


@runtime_checkable
class Loot(Protocol):
    """Optional: whether the party may take what someone carries (issue #569)."""

    def loot_refusal(self, holder: str, state: JSON) -> str | None:
        """Why nothing can be taken from ``holder`` yet, or ``None`` once they are beaten.
        Without this protocol only the dead can be looted."""
        ...

    def worn_gear(self, holder: str, state: JSON) -> dict[str, list[StateDelta]]:
        """What ``holder`` has in hand or on, kept in the ruleset's own fields rather than
        in ``items``: each item's name with one delta per copy, each taking one off them. A
        copy that isn't as new is a :class:`TakenOff`."""
        ...


@runtime_checkable
class Keepsakes(Protocol):
    """Optional: beaten foes who now and then carry one personal thing the GM names (D-291)."""

    def keepsakes(self, state: JSON) -> tuple[str, ...]:
        """The beaten in the scene whose personal thing has no name yet."""
        ...

    def name_keepsake(self, holder: object, item: object, state: JSON) -> list[StateDelta]:
        """Lay the thing the GM named on ``holder``. Raises :class:`IntentError` with the
        reason when it isn't an ordinary thing, or not theirs to have."""
        ...


@dataclass(frozen=True)
class Find:
    """One card drawn from a treasure deck (D-134): a plain item and how many, or a special
    find. ``special`` holds what code knows of it: ``card``, ``category``, the base ``item``
    and the ``effect`` (``None`` when the card leaves the pick to the AI), and the effect's
    ``spell`` or ``skill``. A special find's ``item`` is empty until the AI picks one."""

    item: str
    count: int = 1
    special: JSON | None = None
    trap: JSON | None = None
    """A catch the finder may spring (issue #593): what to roll and the harm, for the rules'
    :meth:`Traps.spring_trap`. A trap with no ``item`` lays nothing."""
    hidden: JSON | None = None
    """Contents that show only once identified: ``{"name", "skill", "table"}``, with
    ``item`` the true contents (issue #593)."""
    spells: tuple[str, ...] | None = None
    """The spells a rolled grimoire holds (issue #593), maybe none; ``None`` for anything
    that is not a grimoire."""


@dataclass(frozen=True)
class FindLines:
    """A special find in the player's words (issue #569): ``kind`` ("Weapon · Sword"),
    ``effect`` in one line, and for a weapon or armor ``compare``: this find and what the
    hero has now, each "name · one number"."""

    kind: str
    effect: str
    compare: tuple[str, str] | None = None


@runtime_checkable
class TreasureDeck(Protocol):
    """Optional: a rules pack's treasure deck and the qualities a special find may have
    (D-134, D-135)."""

    def draw_treasure(self, count: int, drawn: Sequence[str], dice: Dice) -> list[Find]:
        """``count`` cards; special cards in ``drawn`` are out of the deck for this game."""
        ...

    def check_find(self, special: JSON) -> str | None:
        """Why a special find's item and effect are not allowed, or ``None``."""
        ...

    def used_up(self, special: JSON) -> bool:
        """Whether a special find is gone once used, such as a scroll or a potion."""
        ...

    def find_lines(self, special: JSON, character: JSON | None) -> FindLines:
        """What the player sees of a special find, next to ``character``'s own gear."""
        ...

    def describe_find(self, special: JSON) -> str:
        """A special find in a few words for the models: what code knows of it, and the
        choices it still leaves open."""
        ...

    def item_names(self) -> Collection[str]:
        """Every item the rules know by name, plain treasure cards included: a special
        find's name is never one of them, so it can't be mistaken for ordinary gear."""
        ...

    def treasure_card(self, card_id: str) -> Find | None:
        """The special card ``card_id`` as a find a setting may place by hand, with all
        its fixed powers, or ``None`` when the deck has no such card (issue #623)."""
        ...


@runtime_checkable
class Traps(Protocol):
    """Optional: springing a trap a treasure card laid (issue #593)."""

    def spring_trap(self, trap: JSON, victim: str, state: JSON, dice: Dice) -> Resolution:
        """The roll to avoid ``trap`` and its harm to ``victim`` on a failure."""
        ...


@runtime_checkable
class FailureCosts(Protocol):
    """Optional: what a failed roll outside a fight costs, when it cost nothing yet (D-197)."""

    def failure_cost(self, actor: str, state: JSON, dice: Dice) -> Resolution | None:
        """The cost of ``actor``'s failed roll this turn: a resolution whose deltas apply
        it and whose summary names it for the narrator, or ``None`` for no cost. The
        pipeline asks once a turn, only when the roll was a ``setback``, no time passed
        and no place threat took the failure up."""
        ...


@runtime_checkable
class Departures(Protocol):
    """Optional: whether the party may go to a place on the narration alone (#821)."""

    def departure_refusal(self, before: JSON, state: JSON, pcs: list[str], to: str) -> str | None:
        """Why the party can't move to ``to`` because the narration says so, or ``None``
        when it can. ``before`` is the state as the turn began, ``state`` after the rules.
        The pipeline refuses the extractor's move with this reason; such a move then goes
        through the ruleset's own actions, such as moving away from the foes in reach."""
        ...

    def flight(self, actor: str, state: JSON) -> Action | None:
        """The ruleset's action for ``actor`` getting away from the fight, such as moving
        away from the foes, or ``None`` when it has none (#837). The pipeline plays it when
        the player's words say the character leaves the fight; when the model picked an
        action of the same kind, its params are added to that one. A flight that gets the
        party away ends the fight in the ruleset (D-227)."""
        ...


@runtime_checkable
class FightLeaving(Protocol):
    """Optional: the end of a fight the party walked away from (D-304)."""

    def fight_left(self, state: JSON) -> Resolution | None:
        """What ends the fight once the party has moved to another place and none of the
        foes still up came along; ``None`` while the fight goes on. ``state`` is after the
        move."""
        ...


@runtime_checkable
class FightHelp(Protocol):
    """Optional: the ruleset plays the blows of those marked :data:`ALLY` in a fight."""

    def allies(self, state: JSON) -> list[str]:
        """Those who can fight on the party's side now, the party and companions left out."""
        ...


@runtime_checkable
class FightTelling(Protocol):
    """Optional: when the GM tells a fight played by buttons (D-253). With it, a press in a
    fight is settled with no narration; without it, every press is told."""

    def tells_now(self, before: JSON, now: JSON, results: list[Resolution]) -> bool:
        """Whether the GM tells what happened between ``before`` and ``now``: the round has
        ended, or something big happened, such as a death, a surrender or a player character
        falling. ``results`` are the presses since ``before``, in order. A fight that ended
        is told without asking."""
        ...


@runtime_checkable
class Company(Protocol):
    """Optional: nameless helpers who walk with the party (D-340)."""

    def company(self, state: JSON) -> str:
        """Who they are, such as "4 of The Gull's crew", or "" when there are none."""
        ...


@runtime_checkable
class Walks(Protocol):
    """Optional: walks between places on a map to scale take time (D-335). A ruleset with
    journeys of its own leaves this out."""

    def walk_time(self, miles: float) -> int:
        """How long the party walks for that many miles, in the clock's smallest unit."""
        ...

    def meets_on_foot(self, dice: Dice, room: bool = False) -> bool:
        """Whether the party meets someone or something on a walk, or in a ``room`` it
        enters for the first time (D-339)."""
        ...


@runtime_checkable
class CatchesUp(Protocol):
    """Optional: what the hour changes when time passed after the upkeep (D-341)."""

    def catch_up(self, state: JSON, dice: Dice) -> Resolution | None:
        """What the hour ends or renews by itself, with ``notes`` for the narrator. Nobody is
        hurt here: that waits for the next upkeep, which the narrator tells."""
        ...


@runtime_checkable
class Rises(Protocol):
    """Optional: the dead of a cursed region get up again (D-336)."""

    def can_rise(self, character: JSON) -> bool:
        """Whether this dead character is one to rise: what was undead already isn't."""
        ...

    def stand_up(self, character: JSON) -> JSON:
        """The attributes to set so that a dead character is back, whole again."""
        ...


@runtime_checkable
class Travels(Protocol):
    """Optional: whether the party is part way along a journey (D-217). The scene's place
    is then where they set out from, not where they are, so the game gives no spot on the
    world map until they arrive."""

    def under_way(self, state: JSON) -> bool: ...


@dataclass(frozen=True)
class Sight:
    """Another ship in sight of the party's (D-248)."""

    id: str
    name: str
    point: tuple[int, int]
    off: str
    """Where it is seen, such as "6 miles north-east"."""
    does: str
    """What it is seen to do, in the player's words, such as "steers for you"."""


@dataclass(frozen=True)
class Helm:
    """The party's ship as it lies now, for a map with a chart (D-238)."""

    ship: str
    """Its place ID."""
    point: tuple[int, int] | None
    """Where it is on the chart out at sea, or ``None`` in port."""
    port: str | None
    """The place it lies at, in port."""
    course: JSON | None
    """The course it holds, as :meth:`Sails.sail` takes it, or ``None``."""
    ahead: tuple[tuple[int, int], ...] = ()
    """What is left of that course: the ship's spot, the turns still to come and the end."""
    facts: tuple[tuple[str, str], ...] = ()
    """What the player sees beside the map, as (label, value), such as the food left."""
    refusal: str = ""
    """Why it can't sail now, in the player's words, or empty when it can."""
    remedy: str = ""
    """What the party can do about that, as a button and as the words of a turn, if one thing
    would do ("Go aboard The Gull"). Not empty exactly when the party isn't aboard."""
    sights: tuple[Sight, ...] = ()
    """The ships in sight that the party can close in on, nearest first."""
    warnings: tuple[str, ...] = ()
    """What the player must know before time passes at sea, one sentence each."""


@dataclass(frozen=True)
class Passage:
    """How a ship sailed a course, up to what stopped it (D-238)."""

    resolution: Resolution
    rolls: tuple[Roll, ...]
    clock: int
    """When it stopped."""
    stop: str
    """Why: ``arrived``, ``met`` (someone or something is met), ``event`` (anything else the
    player should know at once), ``warned`` (the player may want to change course, and nothing
    has happened yet; the resolution's ``advice`` says what can be done) or ``ordered`` (the
    time asked for)."""
    track: tuple[tuple[int, int, int], ...]
    """Where it was: (clock, x, y) at the start, at each turn of the way and change of pace,
    and at the end. Between two of them it goes at an even pace."""
    facts: tuple[tuple[int, tuple[tuple[str, str], ...]], ...] = ()
    """(clock, :attr:`Helm.facts`) each time they changed on the way."""
    others: tuple[tuple[str, tuple[tuple[int, int, int], ...]], ...] = ()
    """The place ID of each other ship in sight on the way, and its own ``track``, which ends
    early when the ship is lost from sight."""
    arrivals: tuple[tuple[int, int], ...] = ()
    """(clock, when the ship would get there) each time the weather changed that."""


@runtime_checkable
class NationRules(Protocol):
    """Optional: a nation's standing with the party counts in the rules (D-256)."""

    def nation_means(self, nation: JSON, names: Mapping[str, str]) -> tuple[str, ...]:
        """What its standing means for the party now, and what it has settled about the party
        and other nations (D-376), for the player, a line each. ``names`` are the nations'."""
        ...


@runtime_checkable
class Reckoned(Protocol):
    """Optional: what others at sea see of the party, for how captains weigh it (D-369)."""

    def reckoned(self, state: JSON) -> tuple[int, float, int]:
        """The size of the party's ship (0 for none, to 3 for a great one), how well it is
        manned from 0 to 1, and the party's name at sea from 0 to 100."""
        ...


@runtime_checkable
class Pets(Protocol):
    """Optional: characters may start with a living pet (D-243)."""

    def pets(self, state: JSON) -> list[StateDelta]:
        """Pets among the finished characters' things leave the bag as companions."""
        ...


@dataclass(frozen=True)
class Coming:
    """Somebody with a ship of their own who meets the party at sea (D-374)."""

    text: str
    """Who and why, for the GM."""
    size: int
    """The size of their ship, 1 to 3, as :meth:`Reckoned.reckoned` counts it."""
    manned: float
    """How well it is manned, from 0 to 1."""
    fights: bool
    """Whether they hunt the party, or only come up with it to talk."""
    ship: str | None = None
    """The place ID of the ship they had when last met, or ``None``."""


@dataclass(frozen=True)
class Vessel:
    """What has become of a ship met at sea, once the party is done with it (D-374)."""

    manned: float
    """How well it is manned, from 0 to 1."""
    beaten: bool = False
    """Whether its crew has given up."""
    lost: str = ""
    """``sunk``, ``taken`` (by the party) or empty."""


@runtime_checkable
class CaptainShips(Protocol):
    """Optional: captains of the campaign can be met at sea in ships of their own (D-374). For
    rules that are also :class:`Sails`."""

    def sail_to(self, state: JSON, course: JSON, chart: Terrain, seed: int, until: int | None,
                coming: Coming) -> Passage:  # fmt: skip
        """:meth:`Sails.sail`, on which ``coming`` is what the party meets on the first day
        that has room for it. The resolution's ``came`` is then their ship's place ID."""
        ...

    def vessel(self, state: JSON, ship: str) -> Vessel | None:
        """That ship now, or ``None`` when there is no such ship."""
        ...


UNDER = "under"
"""On a ship's place that the party sails but doesn't command: ``{"captain", "to"}``, who does
and the place IDs they let it sail to (D-382)."""


@dataclass(frozen=True)
class Payday:
    """What a captain shared out in port (D-382)."""

    earned: int
    """What the ship had earned, in silver."""
    share: int
    """Each hero's part, already in their purse."""
    captain: int
    """The captain's part, for the engine to keep."""
    deltas: list[StateDelta]


@runtime_checkable
class Berths(Protocol):
    """Optional: the heroes can be hands on a captain's ship (D-382). For rules that are also
    :class:`CaptainShips`."""

    def sign_on(self, state: JSON, captain: str, size: int, manned: float, ship: str | None,
                dice: Dice) -> tuple[str, list[StateDelta]]:  # fmt: skip
        """The captain's ship, moored where the party is, with the party as hands: the one last
        seen, or a new one of ``size``. Raises :class:`IntentError` when no ship can lie here."""
        ...

    def pay_off(self, state: JSON, ship: str) -> Payday | None:
        """What the captain does with the ship and her takings in port, or ``None`` when there
        is nothing to do or she is at sea."""
        ...

    def sign_off(self, state: JSON, ship: str) -> list[StateDelta]:
        """The party are no hands on it any more, and it goes its own way."""
        ...


@dataclass(frozen=True)
class ShipHold:
    """What another ship carries, as far as the GM needs it (D-264, D-268)."""

    ship: str
    """Its place ID."""
    name: str
    kind: str
    """What type of ship it is, in the player's words."""
    captured: bool
    """The party is aboard and may look in her hold; else she is only in sight."""
    rides: str
    """How deep she lies, which anyone who sees her can tell; empty when nobody has said."""
    goods: str = ""
    """What she carries, in words, once the GM has picked it."""
    waits: int = 0
    """The slots whose goods the GM has still to pick."""
    exact: bool = False
    """Whether exactly so many are full, or at most."""
    tends: str = ""
    """What a ship like her tends to carry, for the GM."""


@runtime_checkable
class Pursuers(Protocol):
    """Optional: ships that won't let the party's sail on (D-298)."""

    def pursuers(self, state: JSON) -> tuple[str, ...]:
        """The place IDs of those alongside, outside a fight."""
        ...

    def let_go(self, ship: str, state: JSON) -> list[StateDelta]:
        """One of them gives up on the party."""
        ...


@runtime_checkable
class CargoHolds(Protocol):
    """Optional: ships whose cargo the GM picks and code counts (D-264, D-268)."""

    def ship_holds(self, state: JSON) -> tuple[ShipHold, ...]:
        """The holds of the ships in sight and at the party's side."""
        ...

    def trade_goods(self) -> Mapping[str, str]:
        """The goods a ship may carry and a few words on each; empty for any goods at all."""
        ...

    def fill_holds(self, state: JSON, rows: Sequence[object]) -> tuple[list[StateDelta], list[str]]:
        """Put the goods the GM picked, each a ``{"ship", "goods", "slots"}``, in the holds
        that wait for them. Returns the changes and why any of them were refused."""
        ...


@runtime_checkable
class Sails(Protocol):
    """Optional: ships that sail freely on a map with a chart (D-238). Code outside plans
    the way round land; the ruleset knows how fast the ship goes and what happens on the way.

    A voyage cut into many passages must end exactly as one sailed through, so nothing may
    depend on where a passage starts: dice come from ``seed`` and the day, not from the turn.

    A course is ``map`` (its ID), ``way`` (points on its chart), ``to`` (the place ID at the
    end, or ``None`` for open water), ``unit`` (the map's unit: its name, and its length in
    the chart's decimetres) and ``done``, the ruleset's own count of how far along it is.
    With ``chase``, the ID of a ship in sight, the ruleset steers to come up with that ship
    and keeps ``way`` itself. Other ships in sight move as the ruleset has them."""

    def helm(self, state: JSON) -> Helm | None:
        """The party's own ship, or ``None`` when it has none."""
        ...

    def sail(
        self, state: JSON, course: JSON, chart: Terrain, seed: int, until: int | None = None
    ) -> Passage:
        """Sail ``course`` from now to the first event, or to the clock time ``until`` when
        that comes first. Raises :class:`IntentError` when the ship can't sail."""
        ...

    def forecast(
        self, state: JSON, course: JSON, chart: Terrain, seed: int
    ) -> tuple[tuple[int, int, int], ...]:
        """The :attr:`Passage.track` of ``course`` to its end, if nothing stops the ship and
        with no more of the weather than anyone aboard can know. Raises :class:`IntentError`
        when it would never come up with the ship it chases."""
        ...

    def weather(self, state: JSON, seed: int) -> str:
        """Today's weather at sea for the player, or "" when the rules have none."""
        ...

    def give_ship(self, state: JSON, ship: str) -> list[StateDelta]:
        """What makes the place ``ship`` the party's own ship as a campaign begins. Raises
        :class:`IntentError` when it is no ship the rules know."""
        ...


@runtime_checkable
class Sessions(Protocol):
    """Optional: the play session a player character is in, counted from 1, or ``None``
    when the rules keep no sessions (D-099). Bond scenes come at most once a session."""

    def session_of(self, actor: str, state: JSON) -> int | None: ...


class CreationError(ValueError):
    """A character creation choice the rules refuse, with a message for the player."""


@dataclass(frozen=True)
class CreationOption:
    """One thing a player can pick in a creation step (issue #223)."""

    id: str
    name: str
    family: str = ""
    """The group it is listed under, such as the options a profession offers first."""
    tags: tuple[str, ...] = ()
    """Short words a filter chip matches."""
    description: str = ""
    facts: tuple[str, ...] = ()
    variant_of: str = ""
    """A shared name for options that are one choice with variants, such as one profession
    with several schools: the creator shows them as one card (D-126)."""


@dataclass(frozen=True)
class CreationStep:
    """One step of character creation, as the ruleset sees the draft now."""

    id: str
    title: str
    options: tuple[CreationOption, ...] = ()
    open: int = 0
    """How many choices are still to make in this step."""
    picked: tuple[str, ...] = ()
    """The IDs (or the typed text) chosen so far."""
    free_text: bool = False
    """True when the player may type their own answer instead of picking an option."""
    facts: tuple[str, ...] = ()
    """What the step shows besides its options, such as rolled numbers."""
    panel: str | None = None
    """Steps with the same panel show together on one page under this title (issue #535)."""
    summary: bool = False
    """Only carries the hero's numbers for the creator's summary; it is no page of its own."""
    tallies: tuple[tuple[str, int, int], ...] = ()
    """``(option family, picked, limit)`` for families with their own limit, shown as "1/4"."""
    folded: tuple[str, ...] = ()
    """Option families shown only when the player asks for more (D-174)."""


@runtime_checkable
class CharacterCreation(Protocol):
    """Optional step-by-step character creation (D-055, issue #223). A draft is plain JSON the
    ruleset owns. A ruleset with no steps (an empty list) keeps the name-only form."""

    def creation_steps(self, draft: JSON) -> list[CreationStep]: ...

    def apply_creation_choice(self, draft: JSON, step: str, choice: str, dice: Dice) -> JSON:
        """The draft after ``choice`` in ``step``; raises :class:`CreationError` if refused."""
        ...

    def roll_rest(self, draft: JSON, dice: Dice) -> JSON:
        """The draft with every open choice made at random with ``dice``."""
        ...

    def finish(self, draft: JSON) -> JSON:
        """The finished character sheet; raises :class:`CreationError` while choices are open."""
        ...

    def join_late(self, sheet: JSON, state: JSON, dice: Dice) -> tuple[JSON, list[str]]:
        """A finished sheet for a character who joins a running campaign after the party fell
        (D-055, issue #406), caught up with the others, and lines saying what changed."""
        ...

    def play_on(self, sheet: JSON) -> JSON | None:
        """A companion's record as the player's own character once the party fell, with what
        it leaves out filled in (D-349), or ``None`` for one who can't be played, such as a
        pet."""
        ...


@runtime_checkable
class Ruleset(Protocol):
    id: str
    name: str
    version: str

    def character_schema(self) -> JSON:
        """JSON schema describing a character sheet."""
        ...

    def new_character(self, spec: JSON) -> JSON:
        """Build a valid character sheet from a (possibly partial) spec."""
        ...

    def action_schema(self) -> JSON:
        """JSON schema of actions the intent parser may emit."""
        ...

    def clock_units(self) -> tuple[ClockUnit, ...]:
        """The game's units of time, smallest first, or ``()`` for a game without a clock.

        The ruleset moves the clock with ``StateDelta("add", "@clock", "", n)``, counted
        in the first unit (D-039).
        """
        ...

    def resolve(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        """Resolve an action deterministically, raising UnknownTargetError for an absent target."""
        ...

    def choices(self, action: Action, resolution: Resolution, state: JSON) -> list[Choice]:
        """What the player may do after their own action resolved, before the turn goes on.

        An empty list means no pause. Asked only for the player's own action (D-038).
        """
        ...

    def choose(
        self, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
    ) -> Resolution:
        """Apply a pick of one of :meth:`choices` and return the action's new resolution.

        Raises ``IntentError`` for a pick that isn't offered.
        """
        ...

    def panel(self, actor: str, state: JSON) -> Panel | None:
        """The fight panel for ``actor``'s turn, or ``None`` when there is no fight or the
        ruleset has no panel. The buttons are the only way the panel acts (D-035)."""
        ...

    def turn_of(self, state: JSON) -> str | None:
        """The player character whose turn it is in a fight in progress, or ``None`` when the
        player may choose who acts (no fight, or a ruleset without a turn order). The
        pipeline plays the next turn for that character (D-044)."""
        ...

    def press(self, actor: str, button: str, option: str | None, state: JSON) -> Action:
        """The action a button press means, with no AI step. Raises ``IntentError`` for a
        button that isn't offered, is greyed, or lacks (or has a wrong) option."""
        ...

    def resolve_attacks(
        self,
        action: Action,
        resolution: Resolution | None,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> Resolution:
        """Resolve the attacks of ``action.foes`` on ``action.actor``, after the actor's action.

        ``phase`` is ``"before"`` for the foes who act ahead of the actor in the round's card
        order (D-041): called first, with ``resolution`` ``None``, it returns only their
        attacks, and the ruleset records who has acted so the ``"after"`` call, which gets the
        actor's action with these deltas first, runs the rest and ends the round. A ruleset
        with no card order returns an empty resolution for ``"before"``.

        ``resolution`` is the actor's own resolved action, or ``None`` when it had no
        mechanics (``action.kind`` is then ``"freeform"``); ``state`` already includes
        its deltas. Returns the whole turn's resolution: ``resolution``'s deltas first,
        unchanged, then the attacks'. Called when ``action.foes`` is not empty, and also
        when it is empty but ``state["fight"]`` is set, so the ruleset can end that fight.
        """
        ...

    def defence_choices(
        self,
        action: Action,
        resolution: Resolution,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> list[Choice]:
        """What the player's character may do when the next foe attack hits them, or ``[]``.

        ``phase`` is the one of the ``resolve_attacks`` call this pause is for (D-041).

        Asked after the player's own action, before the foes' attacks, with ``state`` as
        it stands after the action and ``dice`` a copy the ruleset may play on. The pick is
        written to ``resolution.details["picks"]``, and ``resolve_attacks`` reads it (D-035).
        When the player goes on without a pick, the entry has ``choice`` ``None`` and
        ``defence`` true, and the ruleset applies its own default.
        """
        ...

    def foe_target(
        self,
        action: Action,
        resolution: Resolution,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> FoeTurn | None:
        """The next foe in this phase that has a choice (whom to attack, or to wait) and no
        pick yet, or ``None`` (D-045, D-049). Asked like :meth:`defence_choices`, before it,
        with a copy of the dice. The pipeline writes the AI as GM's pick to
        ``resolution.details["targets"]`` as ``{"foe", "target", "phase"}``, or ``{"foe",
        "wait", "phase"}`` when the foe waits, in order, and ``resolve_attacks`` reads it. A
        ruleset whose foes have no choice returns ``None``."""
        ...

    def cannot_act(self, action: Action, state: JSON) -> str | None:
        """Why the actor can't do this now (such as lying at 0 HP), or ``None``. Asked for a
        typed turn with no mechanics too (``action.kind`` is ``"freeform"``): a character who
        can't act changes nothing in the scene."""
        ...

    def upkeep(self, state: JSON, dice: Dice) -> Resolution | None:
        """Rules that run once every turn whatever the player does, such as death rolls.

        Called after the player's action has been applied and before the foes' attacks, with
        ``state`` as it stands then. Returns the facts and deltas, or ``None`` when nothing runs.
        """
        ...

    def campaign_over(self, state: JSON, pcs: list[str]) -> bool:
        """Whether the campaign has ended: no player character is left to play (D-035)."""
        ...

    def health(self, character: JSON) -> tuple[int, int] | None:
        """A character's current and maximum HP, or ``None`` if it has none."""
        ...

    def validate_delta(self, delta: StateDelta, state: JSON) -> bool:
        """Reject state changes the rules don't allow."""
        ...

    def narration_brief(self, resolution: Resolution) -> str:
        """Plain-language facts the narrator must respect."""
        ...

    def roll_cards(self, resolution: Resolution) -> list[RollCard]:
        """The dice panel's cards for a resolved turn, in the order rolled (D-065).

        Built from ``resolution`` alone, so a saved turn shows the same cards when read
        back. Must not raise for a resolution saved by an older version: leave out what's
        missing. Rolls without a card still show in the turn's raw dice."""
        ...

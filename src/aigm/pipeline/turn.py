"""The turn loop: intent → resolve → apply → retrieve → narrate → extract → persist.

See docs/design/01-architecture.md and docs/decisions/D-008-turn-pipeline.md.

Only two things change state here (golden rule 4): the ruleset's resolution
deltas and the extractor's proposed deltas, and both must pass
``ruleset.validate_delta`` and :func:`aigm.core.apply_delta` before they touch
the state. A whole-entity ``create`` or ``set`` is also validated attribute by
attribute, so a model can't slip stats in inside a new entity. Entities are
saved to memory only from the resulting state, never straight from model
output, and the whole turn is saved in one transaction.

The steps' helpers live beside this file: intent.py, render.py, extraction.py
and apply.py.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from string import Template
from typing import Any, Protocol

from aigm.coins import purse
from aigm.core import (
    SCENE_TARGET,
    DeltaError,
    Entity,
    Event,
    GameState,
    LLMCall,
    NarratorInput,
    Scene,
    acts,
    apply_delta,
    apply_deltas,
    hexes,
)
from aigm.core.board import Board, board_for_place, describe, generic_board
from aigm.core.clock import hour_words, is_dark, span
from aigm.core.decks import Decks, Lashed, lash, man
from aigm.core.mapmaker import Kind, ask_schema, make_map, read_ask, start_again
from aigm.core.names import entity_title
from aigm.core.worldmap import Atlas
from aigm.dice import BACKGROUND, Dice
from aigm.llm import (
    Completion,
    FakeProvider,
    Message,
    PromptTemplate,
    Provider,
    Usage,
    load_fragment,
    load_prompt,
)
from aigm.memory import EntityRecord, RetrievedMemory
from aigm.pipeline.aims import aim_brief, foe_purposes_brief
from aigm.pipeline.alert import alert_deltas, guarded_surprise
from aigm.pipeline.apply import _apply_checked, _committed_delta
from aigm.pipeline.appointments import (
    appointment_deltas,
    appointments_brief,
    clock_text,
    missed_deltas,
)
from aigm.pipeline.arrivals import (
    ARRIVALS,
    ARRIVALS_SCHEMA,
    arrival_deltas,
    arrivals_brief,
    together_deltas,
)
from aigm.pipeline.barriers import (
    BARRIER_SCHEMA,
    BARRIERS,
    OBSTACLE,
    OBSTACLE_ROLLED,
    barrier_deltas,
    barrier_lines,
    barrier_refusal,
    barrier_schema,
    claimed_deltas,
    gone_deltas,
    met_deltas,
    obstacle_schema,
    open_barriers,
)
from aigm.pipeline.battlefields import kept_maps, map_deltas
from aigm.pipeline.beliefs import belief_deltas
from aigm.pipeline.bonds import (
    BOND_ACTS_SCHEMA,
    acts_asked,
    bond_deltas,
    bond_scene,
    bonds_brief,
)
from aigm.pipeline.captains import (
    CAPTAIN_SCHEMA,
    CAPTAINS,
    captain_lines,
    captain_slots,
    captains_brief,
    in_port_deltas,
    party_weight,
    risen_deltas,
    start_deltas,
)
from aigm.pipeline.changes import change_deltas, ending_brief, return_brief
from aigm.pipeline.charts import here_on_map, map_brief, spot_names
from aigm.pipeline.companions import bond, companion_deltas, travelling_companions
from aigm.pipeline.crimes import crime_deltas, crimes_brief
from aigm.pipeline.crowns import (
    crown_brief,
    crown_deltas,
    crown_lines,
    crown_schema,
    crown_upkeep,
)
from aigm.pipeline.curses import Curse, curse_deltas, curse_told, death_notes
from aigm.pipeline.deaths import dead, death_deltas
from aigm.pipeline.deeds import (
    REPAID,
    REPAID_SCHEMA,
    due,
    due_brief,
    memory_deltas,
    repaid_deltas,
)
from aigm.pipeline.details import (
    DETAIL_SCHEMA,
    answer_brief,
    answer_deltas,
    ask_brief,
    asked_deltas,
    open_about,
    question_due,
    subject,
)
from aigm.pipeline.developments import (
    DEVELOPMENTS_SCHEMA,
    days_due,
    development_deltas,
    development_slots,
    entrance_deltas,
)
from aigm.pipeline.endings import Ending, ending_deltas, side_story_brief, side_story_deltas
from aigm.pipeline.errands import (
    ERRAND_SCHEMA,
    FALSE_NEWS,
    FALSE_NEWS_SCHEMA,
    FREED_SCHEMA,
    away_deltas,
    errand_deltas,
    errand_fields,
    errand_upkeep,
    errands_brief,
    twist_lines,
)
from aigm.pipeline.extraction import (
    MISSING_CAME_ALONG,
    DroppedDelta,
    SceneReport,
    _apply_extracted,
    _apply_scene,
    _extractor_output,
    _parents_first,
    _parse_delta,
    _presence_deltas,
    _proposals,
    _scene_report,
    check_extracted,
    dead_here,
    extractor_entities,
    faction_upkeep,
    founded,
    goal_history,
    last_place_deltas,
    player_factions,
    short_description,
    shown_deltas,
    usually_here_brief,
    world_faction,
)
from aigm.pipeline.focus import (
    FOCUS,
    FOCUS_SCHEMA,
    focus_brief,
    focus_deltas,
    focus_open,
    ignored_schema,
)
from aigm.pipeline.free_secrets import (
    FIELD as SECRETS_FIELD,
)
from aigm.pipeline.free_secrets import (
    Secret,
    offered_secrets,
    secret_deltas,
    secret_rows,
    secrets_brief,
    secrets_schema,
)
from aigm.pipeline.groups import deed_deltas, goal_upkeep, stale_days
from aigm.pipeline.habits import habit_brief, latest_events
from aigm.pipeline.holds import CARGO, CARGO_SCHEMA, cargo_deltas, holds_brief, holds_report
from aigm.pipeline.intent import (
    FREEFORM,
    LEAVES,
    LEAVES_SCHEMA,
    TRIES_SCHEMA,
    _intent_data,
    _intent_schema,
    _parse_action,
    _parse_also,
    _parse_foes,
    _parse_surprise,
    foe_signs,
    loose_id,
    place_foe_deltas,
    start_foes_in,
    tried_items,
    tried_move,
    with_loose_target,
)
from aigm.pipeline.items import (
    ITEMS,
    Beaten,
    Gear,
    Move,
    Told,
    bookkeeping,
    carried,
    coin,
    earned_by_rules,
    got_by_rules,
    item_deltas,
    items_brief,
    spent_by_rules,
    told_refusals,
)
from aigm.pipeline.jobs import job_deltas, jobs_brief
from aigm.pipeline.keepsakes import (
    KEEPSAKES,
    KEEPSAKES_SCHEMA,
    keepsake_deltas,
    keepsakes_text,
)
from aigm.pipeline.law import (
    LAW_SCHEMA,
    YIELD_SCHEMA,
    gives_up,
    law_brief,
    law_deltas,
    law_here,
    law_open,
    law_upkeep,
)
from aigm.pipeline.lore import (
    LORE_CHANGE_SCHEMA,
    LORE_CHANGES,
    MAX_ENTRIES,
    LoreEntry,
    lore_brief,
    lore_change_deltas,
    pick_lore,
)
from aigm.pipeline.meetings import vessel_deltas
from aigm.pipeline.minds import (
    EXTRACTOR_OUTPUT,
    knowledge_deltas,
    logged_minds,
    parse_minds,
    people_brief,
    people_sheets,
)
from aigm.pipeline.mix import MIX_TURNS, play_mix
from aigm.pipeline.moments import shared_deltas
from aigm.pipeline.names import rarer_names
from aigm.pipeline.orders import (
    PERSUADED,
    TEST,
    order_marks,
    orders_brief,
    parse_orders,
    persuaded,
    unmarked,
)
from aigm.pipeline.pace import pace_upkeep
from aigm.pipeline.passages import (
    helm_of,
    passage_lines,
    passages_brief,
    ship_weather,
    with_waters,
    with_way,
)
from aigm.pipeline.pasts import past_deltas, pasts_brief
from aigm.pipeline.paths import Waypoint, path_brief, path_refusal, trail_deltas
from aigm.pipeline.people import (
    MORE_SCHEMA,
    MORE_TRIES,
    PERSONALITIES,
    SHEET,
    SHEET_TRIES,
    SHEETS_PER_TURN,
    STATS,
    Personality,
    check_more,
    check_sheet,
    local_kin,
    more_deltas,
    more_slots,
    need_more,
    need_sheet,
    pick_personality,
    sheet_deltas,
    sheet_schema,
    sheet_slots,
    stats_deltas,
)
from aigm.pipeline.plan import (
    Plan,
    hasten_deltas,
    plan_brief,
    plan_day,
    plan_deltas,
    plan_schemas,
    plan_upkeep,
    plans_of,
)
from aigm.pipeline.plan import (
    today as clock_day,
)
from aigm.pipeline.prep import ROLE as PREP
from aigm.pipeline.prep import kinds_with, prep_deltas, prep_due, prep_schema, prep_slots
from aigm.pipeline.prep import parse as parse_prep
from aigm.pipeline.prepared import (
    Goal,
    Rumor,
    found_delta,
    gate_refusal,
    goal_brief,
    lead_sites,
    leads_brief,
    notes_brief,
    offered_rumor,
    piece_rows,
    rumor_deltas,
    rumors_brief,
    rumors_heard_schema,
)
from aigm.pipeline.promises import intent_deltas, promise_deltas, with_acts
from aigm.pipeline.pursuers import LET_GO, LET_GO_SCHEMA, hunting, let_go_deltas, pursuers_text
from aigm.pipeline.questions import RECENT_ASKED, Shown, question_slots
from aigm.pipeline.relations import (
    group_deltas,
    groups_brief,
    nations_brief,
    priced_acts,
    relation_deltas,
    relationship,
    step,
)
from aigm.pipeline.render import (
    _acting_pcs,
    _here_and_now,
    _narrator_input,
    _narrator_memory,
    _overlay,
    _passive_pcs,
    _render_actor,
    _render_intent_entities,
    _render_memory,
    _render_scene,
    _turn_line,
    _without_turns,
    fact_in,
    fact_of,
)
from aigm.pipeline.returns import QUIET_SCHEMA, parted_deltas, return_deltas
from aigm.pipeline.rooms import (
    Sites,
    new_room,
    wall_refusal,
    ways_brief,
    without_unknown_rooms,
)
from aigm.pipeline.rounds import (
    actor_of,
    business_brief,
    is_business,
    is_telling,
    round_brief,
    settles,
    told_and_untold,
    was_told,
)
from aigm.pipeline.sent_away import keep_away, sent_away_deltas
from aigm.pipeline.service import (
    bound_deltas,
    seeking_brief,
    service_brief,
    service_deltas,
    service_lines,
    service_schema,
    service_upkeep,
)
from aigm.pipeline.sites import (
    LEARNED,
    LEARNED_SCHEMA,
    MAP_PIECES,
    MAP_PIECES_SCHEMA,
    SITES,
    SITES_SCHEMA,
    false_brief,
    false_leads,
    learned_deltas,
    map_lines,
    open_leads,
    piece_deltas,
    prep_spots,
    site_deltas,
    told_deltas,
    vague_sites,
)
from aigm.pipeline.skies import sky_brief, sky_deltas, sky_words
from aigm.pipeline.sparks import spark_brief
from aigm.pipeline.stalls import (
    TALKING_SCHEMA,
    moves_brief,
    stall_deltas,
    talking,
    want_lines,
)
from aigm.pipeline.stalls import counted as stall_counted
from aigm.pipeline.stays import (
    STAYS_SCHEMA,
    TOLD,
    called_deltas,
    held_deltas,
    journeyed,
    order_deltas,
    stays_open,
)
from aigm.pipeline.story import ROLE as SUMMARY
from aigm.pipeline.story import (
    STORY_EVERY,
    capped,
    story_and_turn,
    story_due,
    story_turns,
)
from aigm.pipeline.tables import (
    NEW_PLACE_SCHEMA,
    OMEN_SCHEMA,
    Asked,
    Row,
    Table,
    asked_here,
    asked_schema,
    encounter,
    encounter_brief,
    encounter_mark,
    omen_mark,
    omen_open,
    region_table,
    roll_asked,
    roll_row,
    roll_table,
)
from aigm.pipeline.talk import talk_brief, talk_deltas
from aigm.pipeline.tasks import (
    TASK_LOST,
    TASK_ROLLED,
    TASK_TRIED,
    counted_try,
    open_tasks,
    pays_its_own,
    task_deltas,
    task_lines,
    task_schema,
    task_trap,
    task_try,
    way_refusal,
)
from aigm.pipeline.threats import Threat, threat_deltas, threat_place
from aigm.pipeline.treasure import (
    NAMED_SCHEMA,
    TOUCHES,
    TREASURE,
    clues_brief,
    draw_deltas,
    finds_brief,
    grimoires_brief,
    named_deltas,
    named_prompt,
    tell_deltas,
    touches_schema,
    trap_deltas,
    used_up,
)
from aigm.pipeline.undone import (
    OWN_DICE,
    UNDONE,
    UNDONE_SCHEMA,
    roll_failed,
    undone_line,
)
from aigm.pipeline.unread import (
    LATER,
    NOT_READ_SCHEMA,
    Overfull,
    played_words,
    unread_brief,
    unread_parts,
)
from aigm.pipeline.voices import companions as talkers
from aigm.pipeline.voices import voices_brief, voices_deltas
from aigm.pipeline.walks import walk_brief, walk_deltas, walk_time
from aigm.pipeline.wants import want_deltas
from aigm.pipeline.watch import watch_deltas, watch_leaves
from aigm.pipeline.works import (
    coins_moved,
    open_works,
    work_deltas,
    work_lines,
    work_schema,
    works_lines,
)
from aigm.ruleset import (
    JSON,
    ONWARD,
    TYPED,
    Action,
    Boardings,
    CaptainShips,
    CatchesUp,
    Choice,
    ClockUnit,
    Coins,
    Company,
    CompelledTurns,
    DeclinedChoices,
    Departures,
    FailureCosts,
    FightBoards,
    FightLeaving,
    Foe,
    FoeTurn,
    GMActionChoices,
    HexBoards,
    IntentError,
    Loot,
    PeopleSeeds,
    PersonStats,
    Pick,
    Reckoned,
    RelatedActions,
    Resolution,
    Ruleset,
    Sessions,
    StateDelta,
    StoryOnly,
    Travels,
    UnknownTargetError,
    Walks,
)

log = logging.getLogger(__name__)

OTHER = "other"
"""The kind of ground the GM names when no map that code can make fits the scene (D-245)."""
PAID = "_paid"
"""Marks a ruled row that pays someone outside the party (D-222, #892)."""
REASON_WORDS = 25
"""Most words kept of the AI as GM's reason for a foe's decision (issue #316)."""

ROLES = ("intent", "narrator", "extractor")
NO_MECHANICS = "No mechanics apply; nothing was rolled and nothing changed."
RECENT_TURNS = 2
"""How many of the latest turns' narration the narrator always sees (D-026)."""
ANSWER_LIMIT = 300
"""Most characters in the player's answer at a waiting roll."""
GM_ROLES = ("foe",)
"""Roles the intent model plays as the GM after the intent step (D-045)."""


HOUR_BROUGHT = "hour_brought"
"""In a resolution's details: what the hour changed after the story was told (D-341)."""

_SHAPE_WORDS = re.compile(r"\b(IDs?|lists?|objects?|must be|whole number)\b", re.IGNORECASE)


def refused_brief(last: Event | None, template: str) -> str:
    """The narrator's line for what code refused last turn that the story may have shown
    happening, so this turn sets it right (#867). Empty when nothing was refused."""
    if last is None or not last.refused:
        return ""
    return "\n" + Template(template).safe_substitute(lines="; ".join(last.refused))


def later_brief(last: Event | None, template: str) -> str:
    """The narrator's line for what the hour changed after last turn's story (D-341)."""
    lines = last.resolution.details.get(HOUR_BROUGHT) if last and last.resolution else None
    return "\n" + Template(template).safe_substitute(lines=" ".join(lines)) if lines else ""


def weeks_brief(passed: int, units: Sequence[ClockUnit], template: str) -> str:
    """The narrator's line when a week or more went by in one turn (D-364)."""
    if passed < 7 * units[-1].size:
        return ""
    return "\n" + Template(template).safe_substitute(time=span(passed, units).capitalize())


def ruled_brief(lines: Sequence[str], template: str) -> str:
    """The narrator's line for what code stopped this turn before the telling (D-222)."""
    if not lines:
        return ""
    return "\n" + Template(template).safe_substitute(lines="; ".join(lines))


def _readable(reason: str, state: GameState) -> str | None:
    """A ruleset's refusal for the player: each entity ID in it replaced by its name.

    ``None`` for a model slip not meant for the player: a raw ID still quoted in it, or
    a field name such as ``instead_of``, or a reason about the shape of the action's
    fields (IDs, lists, objects).
    """
    said: dict[str, str] = {}
    for entity_id, entity in state.entities.items():
        if entity_id in reason and (title := entity_title(entity.attrs)):
            said[entity_id] = title
            # A title already there stays whole: "guard" is an ID and part of "the guard".
            said |= {t: t for t in (title, title[:1].upper() + title[1:]) if t != entity_id}
    if said:
        longest = "|".join(re.escape(s) for s in sorted(said, key=len, reverse=True))
        reason = re.sub(rf"(?<![\w-])(?:{longest})(?![\w-])", lambda m: said[m[0]], reason)
    slip = (
        re.search(r"'[\w-]*[_\d][\w-]*'", reason)
        or re.search(r"\b[a-z]+_\w+", reason)  # a field name, such as instead_of
        or _SHAPE_WORDS.search(reason)
    )
    return None if slip or not reason.strip() else reason


class TurnError(RuntimeError):
    """The turn could not be completed; nothing was persisted."""


class Memory(Protocol):
    """The part of :class:`aigm.memory.MemoryStore` the pipeline uses."""

    def save_turn(
        self,
        event: Event,
        entities: Iterable[Entity],
        *,
        tokens: int = 0,
        cost: float = 0.0,
        narrator_input: NarratorInput | None = None,
    ) -> None:
        """Save the changed entities and the event atomically: all or nothing."""
        ...

    def retrieve(self, scene: Scene, query: str, k: int) -> RetrievedMemory: ...

    def recent_events(self, limit: int, offset: int = 0) -> list[Event]: ...

    def opening(self) -> Event | None: ...


@dataclass(frozen=True)
class TurnPrompts:
    """Templates for the model roles. Slots are listed in prompts/README.md.

    intent:    $player_input $actor $scene $action_schema $entities $recent $people
    narrator:  $player_input $scene $brief $people $memory, $sheets
    extractor: $player_input $narration $scene $entities
    foe:       $scene $foe $targets $log (the intent model, D-045)
    foe_choice: $scene $question $foe $options $log (the intent model)
    sheet:     $person $seed $setting $narration (D-068)
    sheet_more: $person $characters $narration (D-068)
    summary:   $story $turns (D-085)
    """

    intent: PromptTemplate
    narrator: PromptTemplate
    extractor: PromptTemplate
    foe: PromptTemplate
    foe_choice: PromptTemplate = field(default_factory=lambda: load_prompt("foe_choice", 3))
    sheet: PromptTemplate = field(default_factory=lambda: load_prompt("sheet", 4))
    sheet_more: PromptTemplate = field(default_factory=lambda: load_prompt("sheet_more", 3))
    summary: PromptTemplate = field(default_factory=lambda: load_prompt("summary", 1))
    prep: PromptTemplate = field(default_factory=lambda: load_prompt("prep", 8))
    """Writes the next adventure (D-195)."""
    captain: PromptTemplate = field(default_factory=lambda: load_prompt("captain", 2))
    """Thinks up the light captains at sea (D-371)."""
    developments: PromptTemplate = field(default_factory=lambda: load_prompt("developments", 1))
    """Decides what the captains do offstage (D-372)."""
    captains: Mapping[str, str] = field(default_factory=captain_lines)
    """What the narrator is told of captains, a line each (D-364)."""
    crowns: Mapping[str, str] = field(default_factory=crown_lines)
    """What is said of prices on heads, letters of marque and wars, a line each (D-376)."""
    works: Mapping[str, str] = field(default_factory=work_lines)
    service: Mapping[str, str] = field(default_factory=service_lines)
    """What is said of silver paid for something built together, a line each (D-364)."""
    question: PromptTemplate = field(default_factory=lambda: load_prompt("question", 1))
    """Answers a question to the GM, outside the story (D-223)."""
    secrets: str = field(default_factory=lambda: load_fragment("secrets", 1))
    """Unfound secrets that fit the scene, in the narrator's brief (#768)."""
    secrets_report: str = field(default_factory=lambda: "\n\n" + load_fragment("secrets_report", 2))
    """How to report a secret the narration revealed, for the extractor (#768)."""
    ending: str = field(default_factory=lambda: load_fragment("ending", 1))
    side_story: str = field(default_factory=lambda: load_fragment("side_story", 1))
    """An adventure that ended this turn and what changed, in the narrator's brief (#767)."""
    changed: str = field(default_factory=lambda: load_fragment("changed", 1))
    """What changed at a place since the party last heard, in the narrator's brief (#764)."""
    jobs: str = field(default_factory=lambda: load_fragment("jobs", 1))
    """How to make up a good job, added to the narrator's brief (D-064)."""
    gm_notes: str = field(default_factory=lambda: load_fragment("gm_notes", 1))
    lore: str = field(default_factory=lambda: load_fragment("lore", 1))
    lore_change: str = field(default_factory=lambda: "\n\n" + load_fragment("lore_change", 1))
    """How to use a prepared campaign's hidden notes, added to the narrator's brief (D-127)."""
    rumors: str = field(default_factory=lambda: load_fragment("rumors", 1))
    """How to offer a rumor, added to the narrator's brief with one rumor (D-127)."""
    leads: str = field(default_factory=lambda: load_fragment("leads", 1))
    map: str = field(default_factory=lambda: load_fragment("map", 1))
    false_leads: str = field(default_factory=lambda: load_fragment("false_leads", 1))
    sparks: str = field(default_factory=lambda: load_fragment("sparks", 2))
    torn_maps: str = field(default_factory=lambda: load_fragment("torn_maps", 1))
    """Treasure maps with pieces missing, added to the narrator's brief (D-257)."""
    spark_examples: str = field(default_factory=lambda: load_fragment("spark_examples", 1))
    """The map's distances and headings, added to the narrator's brief (D-217)."""
    """How to name the places the party's leads go to, added to the narrator's brief (D-177)."""
    encounter: str = field(default_factory=lambda: load_fragment("encounter", 2))
    """An encounter from the setting's table, added to the narrator's brief (D-128)."""
    company: str = field(default_factory=lambda: load_fragment("company", 1))
    """The nameless helpers with the party, added to the narrator's brief (D-340)."""
    walk: str = field(default_factory=lambda: load_fragment("walk", 1))
    """How long the walk ahead takes, added to the narrator's brief (D-335)."""
    hour: str = field(default_factory=lambda: load_fragment("hour", 1))
    """The time of day, added to the narrator's brief (D-335)."""
    encounter_own: str = field(default_factory=lambda: load_fragment("encounter_own", 1))
    """One the narrator makes up, on a walk that uses no row of the table (D-335)."""
    omen: str = field(default_factory=lambda: load_fragment("omen", 1))
    """An omen the GM asked for, added to the narrator's brief (D-128)."""
    new_place: str = field(default_factory=lambda: load_fragment("new_place", 1))
    asked: str = field(default_factory=lambda: load_fragment("asked", 1))
    """A table the GM asked for, rolled by code, for the narrator's brief (D-186)."""
    """A new place the GM asked for, rolled on the region's table (D-167)."""
    piece: str = field(default_factory=lambda: load_fragment("piece", 1))
    """How to handle a hidden piece at its site, added to the narrator's brief (D-127)."""
    shut: str = field(default_factory=lambda: load_fragment("shut", 1))
    later: str = field(default_factory=lambda: load_fragment("later", 1))
    """What the hour changed after last turn's story (D-341)."""
    weeks: str = field(default_factory=lambda: load_fragment("weeks", 1))
    refused: str = field(default_factory=lambda: load_fragment("refused", 1))
    sailed: str = field(default_factory=lambda: load_fragment("sailed", 4))
    ruled: str = field(default_factory=lambda: load_fragment("ruled", 1))
    """What code stopped this turn before the narrator told it (D-222)."""
    """What code refused last turn that the story may have shown (#867)."""
    """The places still shut to the party, added to the narrator's brief (D-127)."""
    unread: str = field(default_factory=lambda: load_fragment("unread", 1))
    """Parts of the message nobody acted on, for the narrator's brief (D-270)."""
    voices: str = field(default_factory=lambda: load_fragment("voices", 1))
    """Whose turn it is among the companions, and small moments, one line each (D-274)."""
    repay: str = field(default_factory=lambda: load_fragment("repay", 1))
    deed_back: str = field(default_factory=lambda: load_fragment("deed_back", 1))
    shared_back: str = field(default_factory=lambda: load_fragment("shared_back", 1))
    """Someone present may pay the player back for what they did (D-273)."""
    undone: str = field(default_factory=lambda: load_fragment("undone", 1))
    """A failed roll last turn's story showed as a success, among what was refused (D-272)."""
    undone_report: str = field(default_factory=lambda: "\n\n" + load_fragment("undone_report", 1))
    """How the extractor reports one, added on a turn whose own roll failed (D-272)."""
    errand_twists: Mapping[str, str] = field(default_factory=twist_lines)
    """What an errand that didn't go well turned into, a line each (D-275)."""
    habit: str = field(default_factory=lambda: load_fragment("habit", 1))
    """The narrator's worst habit in the last tellings, one a turn (D-269)."""
    round: str = field(default_factory=lambda: load_fragment("round", 2))
    business: str = field(default_factory=lambda: load_fragment("business", 1))
    """The fight presses told with this turn, for the narrator's brief (D-253)."""
    find: str = field(default_factory=lambda: load_fragment("find", 1))
    """A special find here still waiting for its name and history (D-134)."""
    named: str = field(default_factory=lambda: load_fragment("named", 1))
    """The extractor's part on naming special finds, added while one waits (D-134)."""
    hold: str = field(default_factory=lambda: load_fragment("hold", 2))
    """A captured ship whose cargo nobody has seen yet, for the narrator (D-264)."""
    hold_seen: str = field(default_factory=lambda: load_fragment("hold_seen", 1))
    hold_aboard: str = field(default_factory=lambda: load_fragment("hold_aboard", 1))
    """A ship in sight, and a captured one whose cargo is known (D-268)."""
    papers: str = field(default_factory=lambda: load_fragment("papers", 1))
    """What the narrator does with a captain's cabin just searched (D-268)."""
    captured: str = field(default_factory=lambda: load_fragment("captured", 1))
    """What the narrator does with a crew just taken prisoner (D-290)."""
    hold_report: str = field(default_factory=lambda: load_fragment("hold_report", 2))
    """How to report that cargo, for the extractor (D-264)."""
    keepsakes: str = field(default_factory=lambda: load_fragment("keepsakes", 1))
    """Beaten people with a personal item nobody has named, for the narrator (D-291)."""
    keepsakes_report: str = field(default_factory=lambda: load_fragment("keepsakes_report", 1))
    """How to report it, for the extractor (D-291)."""
    let_go: str = field(default_factory=lambda: load_fragment("let_go", 1))
    """How to report that a ship that hunts the party lets it go, for the extractor (D-298)."""
    clue: str = field(default_factory=lambda: load_fragment("clue", 1))
    """A clue the party holds and where it leads, added to the narrator's brief (D-138)."""
    grimoire: str = field(default_factory=lambda: load_fragment("grimoire", 1))
    """A found grimoire the party carries and its spells, for the narrator (issue #593)."""
    trap: str = field(default_factory=lambda: load_fragment("trap", 1))
    foe_purpose: str = field(default_factory=lambda: load_fragment("foe_purpose", 1))
    """What the setting's foes in the scene are there for (D-198)."""
    foe_purpose_end: str = field(default_factory=lambda: load_fragment("foe_purpose_end", 1))
    """The same, on the turn a fight with them ends (D-198)."""
    cost: str = field(default_factory=lambda: load_fragment("cost", 1))
    """What a failed roll cost, by the rules, for the narrator (D-197)."""
    """A treasure's trap that code sprang this turn, added to the narrator's brief (#593)."""
    tell: str = field(default_factory=lambda: load_fragment("tell", 1))
    """A trap's tell, shown the turn before it can spring (D-196)."""
    threat_sign: str = field(default_factory=lambda: load_fragment("threat_sign", 1))
    """The sign a threat shows one step before it strikes (D-196)."""
    foes_near: str = field(default_factory=lambda: load_fragment("foes_near", 1))
    """Waiting foes in a place next to the party's, to be seen or heard first (D-196)."""
    risen: str = field(default_factory=lambda: load_fragment("risen", 1))
    """The dead of a cursed region getting up before the party (D-336)."""
    dead_here: str = field(default_factory=lambda: load_fragment("dead_here", 1))
    """The dead whose home is where the party is (D-343)."""
    curse_lifted: str = field(default_factory=lambda: load_fragment("curse_lifted", 1))
    rooms: str = field(default_factory=lambda: load_fragment("rooms", 1))
    """The ways out of the room the party is in (D-339)."""
    bonds: str = field(default_factory=lambda: "\n\n" + load_fragment("bonds", 1))
    """How to report acts between player characters, added to the extractor's message on
    turns where one may have acted toward another (D-102)."""
    watch_comes: str = field(default_factory=lambda: load_fragment("watch_comes", 1))
    watch_goes: str = field(default_factory=lambda: load_fragment("watch_goes", 1))
    """The watch arriving to help in a fight, and leaving when it is over (D-279)."""
    law: str = field(default_factory=lambda: "\n\n" + load_fragment("law", 1))
    """How to report the player's answer to the law, added to the extractor's message while
    the law is at the party's place (D-143)."""
    order: str = field(default_factory=lambda: load_fragment("order", 1))
    """How to list orders to companions in ``also``, added to the intent message (D-146)."""
    task: str = field(default_factory=lambda: load_fragment("task", 1))
    """How to name work at a task here, added to the intent message (D-145)."""
    work: str = field(default_factory=lambda: load_fragment("work", 1))
    serve: str = field(default_factory=lambda: load_fragment("serve", 1))
    """How to name silver paid in and captains asked, added to the intent message (D-364)."""
    crown: str = field(default_factory=lambda: load_fragment("crown", 1))
    """How to name business with a port's officials, added to the intent message (D-376)."""
    task_trap: str = field(default_factory=lambda: load_fragment("task_trap", 1))
    """A failed task try's trap, rolled by code, for the narrator's brief (D-183)."""
    way: str = field(default_factory=lambda: load_fragment("way", 1))
    """While a task here blocks the way on, added to the narrator's brief (D-179)."""
    obstacle: str = field(default_factory=lambda: load_fragment("obstacle", 1))
    """How to say whether the player's action gets past a thing in the way (D-192)."""
    barred: str = field(default_factory=lambda: load_fragment("barred", 1))
    """While something is in the way here, added to the narrator's brief (D-192)."""
    move: str = field(default_factory=lambda: load_fragment("move", 1))
    detail: str = field(default_factory=lambda: load_fragment("detail", 2))
    """The ask for one question that invites the player to add a detail (D-201)."""
    """The ask for one move in a stalled scene, before the list code builds (D-193)."""
    path: str = field(default_factory=lambda: load_fragment("path", 1))
    """Unknown waypoints still to come on a mission path, for intent and narrator (D-184)."""
    plan: str = field(default_factory=lambda: load_fragment("plan", 1))
    """How to use the released parts of a hidden plan, in the narrator's brief (D-144)."""
    plan_report: str = field(default_factory=lambda: "\n\n" + load_fragment("plan_report", 1))
    """How to report plan moves shown and news heard, for the extractor (D-144)."""
    focus: str = field(default_factory=lambda: "\n\n" + load_fragment("focus", 1))
    """How to report habits that pull the scene off the player, added to the extractor's
    message while anyone but the PCs is present (D-148)."""
    errand: str = field(default_factory=lambda: "\n\n" + load_fragment("errand", 1))
    """How to report people sent off on errands and held people freed, added to the
    extractor's message while either can happen (D-149)."""

    @classmethod
    def load(
        cls,
        *,
        intent: int = 14,
        narrator: int = 14,
        extractor: int = 30,
        foe: int = 3,
        foe_choice: int = 3,
        sheet: int = 4,
        sheet_more: int = 3,
        summary: int = 1,
    ) -> TurnPrompts:
        """Load the given revision of each prompt from ``prompts/``; defaults are the latest."""
        return cls(
            load_prompt("intent", intent),
            load_prompt("narrator", narrator),
            load_prompt("extractor", extractor),
            load_prompt("foe", foe),
            load_prompt("foe_choice", foe_choice),
            load_prompt("sheet", sheet),
            load_prompt("sheet_more", sheet_more),
            load_prompt("summary", summary),
        )


@dataclass(frozen=True)
class Providers:
    intent: Provider
    narrator: Provider
    extractor: Provider
    sheet: Provider | None = None
    """Writes people sheets (D-068); live play uses the extractor's model. ``None`` writes
    no sheets."""
    summary: Provider | None = None
    """Rewrites the story so far (D-085); live play uses the intent model. ``None`` keeps
    none."""
    prep: Provider | None = None
    """Writes the next adventure (D-195); live play uses the narrator's model. ``None``
    writes none."""


@dataclass
class TurnResult:
    state: GameState
    event: Event
    usage: Usage
    dropped: list[DroppedDelta] = field(default_factory=list)
    intent_error: str | None = None
    """An unknown actor or target ID from the intent model. See D-010 and D-027."""
    narrator_input: NarratorInput | None = None
    """What the narrator was sent. Saved beside the event, not part of replay."""
    resolution_failed: bool = False
    """Whether the ruleset raised an error other than an unknown target (D-027)."""
    facts_saved: int = 0
    """Accepted model-proposed facts, before filling gaps in place records."""
    action_rolls: int = 0
    """How many of ``event.rolls`` come before the foes who act after the player's action."""
    pre_rolls: int = 0
    """How many of the first ``event.rolls`` the foes who acted before the action made."""
    refusal: str | None = None
    """The ruleset's reason for refusing the action, with names for IDs (#559). ``None``
    when the failure was a model slip, such as an unknown actor or target ID."""


@dataclass(frozen=True)
class _Plan:
    """What the intent step decided, kept while the foes who act first are played (D-041)."""

    actor: str | None
    pressed: Action | None
    pcs: list[str]
    data: Any
    action: Action | None
    foes: tuple[Foe, ...]
    acting: str
    surprise: tuple[str, ...] = ()
    """Who attacks by surprise as the fight begins (D-047)."""
    board: JSON | None = None
    """The board a fight that begins this turn is fought on (D-120)."""


@dataclass(frozen=True)
class Waiting:
    """A turn paused after the player's roll, until the player picks a choice or goes on.

    Nothing is saved while a turn waits (D-038).
    """

    player_input: str
    state: GameState
    """The state before the turn."""
    seed: int
    action: Action
    resolution: Resolution
    choices: tuple[Choice, ...]
    dice: Dice
    calls: list[LLMCall]
    recent: list[Event]
    defence: bool = False
    """Waiting for the player's defence against a foe's hit, not for their own roll."""
    pending: tuple[Action, ...] = ()
    """The other characters' actions, resolved after this roll is settled (issue 164)."""
    phase: str = "after"
    """``"before"`` for a defence against a foe who acts before the character (D-041)."""
    acting_state: GameState | None = None
    """The state the character's own action saw: after the foes who went first (D-041)."""
    plan: _Plan | None = None
    """The turn's intent, kept while a ``before`` defence waits, to play the rest of the turn."""
    lead: tuple[Action, Resolution, GameState | None] | None = None
    """While another character in a grouped message settles their own roll (issue #167): the
    lead's action, settled result and the state it saw. ``action`` is then that character's."""
    done: tuple[tuple[Action, Resolution], ...] = ()
    """The other characters whose rolls are settled already, in written order (issue #167)."""

    @property
    def turn(self) -> int:
        return self.state.turn + 1

    @property
    def picks(self) -> list[JSON]:
        return list(self.resolution.details.get("picks", []))


def turn_seed(campaign_seed: int, turn: int) -> int:
    """Derive a turn's dice seed from the campaign seed. Stable across Python runs."""
    digest = hashlib.sha256(f"{campaign_seed}:{turn}".encode()).digest()
    return int.from_bytes(digest[:8], "big") >> 1  # fits SQLite's signed INTEGER


@dataclass
class TurnPipeline:
    ruleset: Ruleset
    providers: Providers
    memory: Memory
    prompts: TurnPrompts
    player_id: str
    retrieve_k: int = 8
    personalities: Mapping[str, tuple[Personality, ...]] = field(
        default_factory=lambda: PERSONALITIES
    )
    """The setting's personality types, or the defaults (D-068)."""
    names: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """The setting's overused names, each with replacements (#232)."""
    job_examples: Sequence[str] = ()
    """The setting's own kinds of job (D-064)."""
    boards: Sequence[Board] = ()
    """The setting's fight boards (D-120)."""
    place_kinds: Sequence[Kind] = ()
    decks: Decks | None = None
    """The kinds of place code makes fight maps of (D-245)."""
    place_notes: Mapping[str, str] = field(default_factory=dict)
    """The setting's hidden GM notes by place ID (D-127)."""
    place_foes: Mapping[str, Sequence[Entity]] = field(default_factory=dict)
    """The setting's foes waiting at each place, made for this party (D-180)."""
    background: str | None = None
    """The setting's hidden campaign background (D-127)."""
    lore: Sequence[LoreEntry] = ()
    """The setting's lore entries (D-014, D-173)."""
    lore_max_entries: int = MAX_ENTRIES
    """Lore entries the narrator sees per turn at most (D-014)."""
    rumors: Sequence[Rumor] = ()
    """The setting's rumors, released by code (D-127)."""
    goal: Goal | None = None
    """The setting's campaign goal of hidden pieces (D-127)."""
    gates: Mapping[str, Mapping[str, int]] = field(default_factory=dict)
    """Places shut until the party holds these items, by place ID (D-127)."""
    encounters: Mapping[str, Table] = field(default_factory=dict)
    """The setting's encounter tables by region place ID (D-128)."""
    new_places: Mapping[str, Table] = field(default_factory=dict)
    """The setting's tables for a new place, by region place ID (D-167)."""
    tables: Mapping[str, Table] = field(default_factory=dict)
    """The setting's named tables, which rows and tables may lead on to (D-167)."""
    sparks: Sequence[str] | None = None
    """``None`` without sparks; else the named tables read as examples when the AI makes
    up people, rumors and quests where the pack wrote no rumors (D-225)."""
    asks: Mapping[str, Sequence[Asked]] = field(default_factory=dict)
    """Named tables the GM may ask for, by region place ID (D-186)."""
    omens: Sequence[Row] = ()
    """The setting's omen table, until the campaign goal is reached (D-128)."""
    threats: Mapping[str, Threat] = field(default_factory=dict)
    """Dangers that grow while the party lingers, by place ID (D-160)."""
    waypoints: Mapping[str, Waypoint] = field(default_factory=dict)
    """Mission waypoints the party must reach in order, by place ID (D-184)."""
    pack_places: frozenset[str] = frozenset()
    """The setting's own place IDs: any other place is one made in play (D-184)."""
    hidden_plan: Plan | None = None
    """The setting's hidden plan, moving on the game clock (D-144)."""
    curse: Curse | None = None
    """The setting's curse, under which the dead rise until it is lifted (D-336)."""
    sites: Sites = field(default_factory=dict)
    """The setting's sites with rooms, and the ways between those (D-339)."""
    endings: tuple[Ending, ...] = ()
    """The ways the setting's own adventure can end (D-337)."""
    side_stories: tuple[Ending, ...] = ()
    """The setting's smaller stories, each with what ends it (D-344)."""
    secrets: Sequence[Secret] = ()
    """The setting's free secrets, not tied to a place (D-195)."""
    adventure_kinds: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """The setting's own words for an adventure's kind, added to the general lists (D-195)."""
    climate: str | None = None
    """The setting's climate, for the seasons (D-285)."""
    campaign_seed: int = 0
    """For the weather a ruleset gives a ship."""
    atlas: Atlas | None = None
    """The setting's world maps that code reads its geography from (D-217)."""
    round_start: GameState | None = None
    """The state before the first fight press still to be told, if any (D-253)."""

    def tell(self, state: GameState, seed: int) -> TurnResult:
        """The GM tells the fight presses settled since the last telling, in one passage,
        and the notes are taken from it (D-253). A turn with no action and no rules: only
        what happened is told. Raises ``LookupError`` when there is nothing to tell."""
        recent, untold = told_and_untold(self.memory, RECENT_TURNS)
        if not untold:
            raise LookupError("nothing is waiting to be told")
        return self._finish(
            "",
            state,
            seed,
            None,
            None,
            (),
            Dice(seed),
            [],
            recent,
            acting=actor_of(untold[-1]) or state.pcs(self.player_id)[0],
            acting_state=self.round_start,
            telling=True,
        )

    def run(
        self,
        player_input: str,
        state: GameState,
        seed: int,
        actor: str | None = None,
        pressed: Action | None = None,
    ) -> TurnResult:
        """Play one turn, taking the roll as it falls at any waiting roll.

        ``state`` is not modified; the new state is returned. Memory is written
        only once every step has succeeded, so a failed model call leaves the
        store and the caller's state in agreement.
        """
        result = self.start(player_input, state, seed, actor, pressed)
        while not isinstance(result, TurnResult):  # decline every pause, one after another
            result = self.resume(result, None)
        return result

    def start(
        self,
        player_input: str,
        state: GameState,
        seed: int,
        actor: str | None = None,
        pressed: Action | None = None,
        ask: bool = False,
        reading: LLMCall | None = None,
    ) -> TurnResult | Waiting | Overfull:
        """Play one turn, or stop after the player's roll when the ruleset offers choices.

        ``actor`` is the player character the player chose to act, if they chose one;
        otherwise the intent model names who acts, and the first character is the default.
        ``pressed`` is the action a ruleset button meant (no intent step, no intent call).
        With ``ask``, a message with more acts than one turn plays stops before anything is
        rolled (D-270); ``reading`` is the intent answer to go on with after that.
        """
        pcs = state.pcs(self.player_id)
        if pressed is not None:
            actor = pressed.actor
        if actor is not None and actor not in pcs:
            raise ValueError(f"{actor!r} is not a player character")
        due = self.ruleset.turn_of(state.to_json())
        if due is not None:  # in a fight, the character whose card is next acts (D-044)
            if pressed is not None and pressed.actor != due:
                raise IntentError(f"it is {entity_title(state.entities[due].attrs) or due}'s turn")
            actor = due
        turn = state.turn + 1
        dice = Dice(seed)
        calls: list[LLMCall] = []
        world = without_unknown_rooms(state, self.sites)  # what the intent model is told (D-339)
        scene_text = _render_scene(
            world,
            self._board_text(state),
            opening=turn == 1,
            hunting=hunting(state, self.ruleset),
        )
        recent, untold = told_and_untold(self.memory, RECENT_TURNS)

        data: Any = None
        if pressed is None:
            # 1. Intent, with the IDs and names of the entities the player may mean
            known = self.memory.retrieve(state.scene, player_input, self.retrieve_k)
            messages = self.prompts.intent.render(
                player_input=player_input,
                actor=_render_actor(state, pcs, actor or pcs[0]) + bonds_brief(state, pcs),
                scene=scene_text,
                action_schema=json.dumps(self.ruleset.action_schema(), sort_keys=True),
                entities=_render_intent_entities(world, known),
                recent="\n".join(
                    [
                        *(line for e in recent[-1:] for line in (_turn_line(e), *passage_lines(e))),
                        *(_settled_line(e) for e in untold),
                    ]
                )
                or "\n".join(passage_lines(self.memory.opening()))
                or "(none)",
                people=people_brief(
                    state, pcs, logged_minds(recent[-1] if recent else None, state, pcs)
                )
                or "(none)",
            )
            if any(bond(state, e) is not None for e in state.scene.present):
                text = "\n\n" + self.prompts.order  # orders to companions (D-146)
                messages[-1] = {**messages[-1], "content": messages[-1]["content"] + text}
            tasks = task_schema(state)
            if tasks:  # open tasks here the player may work at (D-145)
                text = "\n\n" + self.prompts.task + "\n" + task_lines(state)
                messages[-1] = {**messages[-1], "content": messages[-1]["content"] + text}
            works = work_schema(state)
            if works:  # what is being built together here (D-364)
                text = "\n\n" + self.prompts.work + "\n" + works_lines(state)
                messages[-1] = {**messages[-1], "content": messages[-1]["content"] + text}
            crown = crown_schema(state, *self._bargains(state))
            if crown:  # what the officials here would settle with the player (D-376)
                text = "\n\n" + self.prompts.crown
                messages[-1] = {**messages[-1], "content": messages[-1]["content"] + text}
            serve = service_schema(state, self.ruleset)
            if serve:  # signing on with a captain here, or leaving (D-382)
                text = "\n\n" + self.prompts.serve
                messages[-1] = {**messages[-1], "content": messages[-1]["content"] + text}
            if found := seeking_brief(state, self.ruleset, self.prompts.service["seeking"]):
                messages[-1] = {**messages[-1], "content": messages[-1]["content"] + found}
            barred = obstacle_schema(state)
            if barred:  # things in the way here the player may try to get past (D-192)
                text = "\n\n" + self.prompts.obstacle + "\n" + barrier_lines(state)
                messages[-1] = {**messages[-1], "content": messages[-1]["content"] + text}
            if path := path_brief(
                state, self.waypoints, self.pack_places, self.prompts.path
            ):  # D-184
                messages[-1] = {**messages[-1], "content": messages[-1]["content"] + "\n" + path}
            if doors := ways_brief(state, self.sites, self.prompts.rooms):  # D-339
                messages[-1] = {**messages[-1], "content": messages[-1]["content"] + doors}
            if reading is None:
                self._call(
                    "intent",
                    messages,
                    calls,
                    json_schema=_intent_schema(
                        self._environments(state),
                        OMEN_SCHEMA
                        if omen_open(state, self.omens, self.goal, self.ruleset.clock_units())
                        else None,
                        {
                            **(tasks or {}),
                            **(barred or {}),
                            **works,
                            **crown,
                            **serve,
                            **QUIET_SCHEMA,  # every turn: a stall is not a quiet turn (D-193)
                            **TALKING_SCHEMA,  # nor a turn of talk with someone here
                            # The player may answer last turn's question with a detail (D-201).
                            **(DETAIL_SCHEMA if open_about(state, turn) else {}),
                            **(
                                YIELD_SCHEMA
                                if state.fight and law_here(state, self.ruleset)
                                else {}
                            ),
                            # A move and coins or items, ruled before the telling (D-222).
                            **TRIES_SCHEMA,
                            **NOT_READ_SCHEMA,  # what the answer leaves out (D-270)
                            # Running from a fight takes the rules' own way out (#837).
                            **(LEAVES_SCHEMA if self._flees_offered(state) else {}),
                            **(ignored_schema(state) or {}),
                            **(
                                {"new_place": NEW_PLACE_SCHEMA}
                                if region_table(state, self.new_places)
                                else {}
                            ),
                            **(asked_schema(asked_here(state, self.asks)) or {}),
                            # Who comes into the scene, cast before it is told (D-191).
                            **({} if state.fight else {ARRIVALS: ARRIVALS_SCHEMA}),
                            # A trap whose tell was shown springs when the find is touched (D-196).
                            **touches_schema(state),
                        },
                        ask_schema(kinds) if (kinds := self._kinds(state)) else None,
                        list(kept_maps(state)),
                    ),
                )
                reading = calls[-1]
            else:
                calls.append(reading)
            data = _intent_data(reading.text)
            # Who acts: the player's choice, else the model's pick if it is a PC, else the first PC.
            named = data.get("actor") if isinstance(data, dict) else None
            acting = actor or (named if named in pcs else pcs[0])
            action = _parse_action(data, acting)
            if action is not None and actor is not None:
                action = replace(action, actor=actor)  # the player's choice, not the model's
            elif action is not None and action.actor not in state.entities:
                action = replace(action, actor=loose_id(action.actor, state, pcs) or action.actor)
            if action is not None:
                action = with_loose_target(action, state)
            # Work at a task here: the ruleset's own roll for it (D-145).
            tried = task_try(data, state, acting, self.ruleset, self.ruleset.clock_units())
            if isinstance(tried, str):
                log.warning("turn %d: refused a task: %s", turn, tried)
            elif tried is not None:
                action = tried[1]
            if isinstance(data, dict) and data.get(LEAVES) is True:
                action = self._flight(action, acting, pcs, state, turn)
            # Foes fight the acting player; an unknown actor becomes freeform below.
            defender = action.actor if action and action.actor in state.entities else acting
            foes = start_foes_in(state, _parse_foes(data, state, defender, turn))
            surprise = _parse_surprise(data, state, pcs, foes, turn)
            # A place on guard after noise changes who strikes first (D-220).
            surprise = guarded_surprise(
                state, self.ruleset.clock_units(), surprise, [f.id for f in foes], pcs
            )
            if ask:
                fights = bool(foes or state.fight)
                lead = [] if action is None else [(action.actor, action.kind)]
                rest = [] if fights else _parse_also(data, pcs, {a for a, _ in lead}, turn)
                done = [*lead, *((a.actor, a.kind) for a in rest)]
                later = unread_parts(data, player_input, done, pcs, (LATER,))
                if later:
                    plays = played_words(data, player_input)
                    return Overfull(player_input, state, actor, reading, plays, tuple(later))
            if action is not None:
                action = replace(action, foes=foes, surprise=surprise)
        else:
            # A button press: the ruleset already made the action, so there is no intent step.
            acting, foes, surprise = pressed.actor, start_foes_in(state, pressed.foes), ()
            action = replace(pressed, foes=foes) if foes != pressed.foes else pressed
        board = self._fight_board(state, foes, surprise, dice, data, turn)
        if action is not None and board is not None:
            action = replace(action, board=board)
        if action is not None and not self._under_way(state):  # the way there by map (D-217)
            action = with_way(action, state, self.atlas, self.ruleset)
        if action is not None:
            action = with_waters(action, state, self.atlas, self.ruleset)

        who = action.actor if action is not None else acting
        plan = _Plan(actor, pressed, pcs, data, action, foes, acting, surprise, board)
        if who in pcs and (foes or state.fight):
            stub = Resolution(True, "")
            pause, stub = self._defence(
                player_input,
                state,
                seed,
                Action(FREEFORM, who, foes=foes, surprise=surprise, board=board),
                stub,
                foes,
                dice,
                calls,
                recent,
                phase="before",
                plan=plan,
            )
            if pause is not None:
                return pause
            return self._before(plan, player_input, state, seed, stub, dice, calls, recent)
        return self._act(plan, player_input, state, seed, recent, None, dice, calls)

    def _before(
        self,
        plan: _Plan,
        player_input: str,
        state: GameState,
        seed: int,
        stub: Resolution,
        dice: Dice,
        calls: list[LLMCall],
        recent: list[Event],
    ) -> TurnResult | Waiting:
        """Play the foes who act before the character, then the character's own action."""
        turn = state.turn + 1
        rolled = len(dice.log)
        pre: Resolution | None = None
        who = plan.action.actor if plan.action is not None else plan.acting
        try:
            action = Action(FREEFORM, who, foes=plan.foes, surprise=plan.surprise, board=plan.board)
            first = self.ruleset.resolve_attacks(action, stub, state.to_json(), dice, "before")
            _, committed = self._apply_resolution(state.copy(), first.deltas, turn)
            pre = replace(first, deltas=committed) if committed else None
        except TurnError:
            raise
        except Exception:
            log.exception("turn %d: ruleset %s failed on the foes first", turn, self.ruleset.id)
            del dice.log[rolled:]
        return self._act(plan, player_input, state, seed, recent, pre, dice, calls)

    def _act(
        self,
        plan: _Plan,
        player_input: str,
        state: GameState,
        seed: int,
        recent: list[Event],
        pre: Resolution | None,
        dice: Dice,
        calls: list[LLMCall],
    ) -> TurnResult | Waiting:
        """Steps 2 on: the character's action, then the rest of the round (D-041)."""
        actor, pressed, pcs, data = plan.actor, plan.pressed, plan.pcs, plan.data
        action, foes, acting = plan.action, plan.foes, plan.acting
        turn = state.turn + 1
        spent: str | None = None
        pre_rolls = len(dice.log)
        acting_state = state  # what the character's own action sees: after the foes who went first
        if pre is not None:
            acting_state, _ = self._apply_resolution(state.copy(), pre.deltas, turn)
            if action is not None:  # still recorded, so a replay presses the same button
                spent = self.ruleset.cannot_act(action, acting_state.to_json())

        # 2. Resolve (deterministic, seeded)
        kept = len(dice.log)
        resolution: Resolution | None = None
        intent_error: str | None = None
        refusal: str | None = None  # the rules' own reason, for the player (#559)
        resolution_failed = False
        story_only = False  # no rules matter: told as story, nothing refused (D-176)
        if action is not None and action.actor not in state.entities:
            intent_error = f"unknown actor {action.actor!r}"
        elif spent is None:
            state_json = acting_state.to_json()
            try:
                order = action or Action(FREEFORM, acting, foes=foes, board=plan.board)
                if isinstance(self.ruleset, CompelledTurns) and order.actor in state.entities:
                    resolution = self.ruleset.resolve_compelled(order, state_json, dice)
                    if resolution is not None and isinstance(data, dict) and data.get("task"):
                        details = {**resolution.details, TASK_LOST: True}
                        resolution = replace(resolution, details=details)
                if resolution is None and action is not None:
                    prepared = self._prepare_action(action, acting_state, calls)
                    resolution = self.ruleset.resolve(prepared, state_json, dice)
                    if (
                        isinstance(data, dict)
                        and data.get("task") is not None
                        and not resolution.details.get("refused")
                    ):
                        # The task's own roll resolved; a refusal rolled nothing (D-145).
                        details = {
                            **resolution.details,
                            TASK_ROLLED: True,
                            TASK_TRIED: data["task"],
                        }
                        resolution = replace(resolution, details=details)
                if resolution is not None:
                    # An obstacle this action gets past bars no move it makes (D-192).
                    # Only dice the action really rolled count as its roll.
                    diced = len(dice.log) > kept and not resolution.details.get("refused")
                    if diced:
                        details = {**resolution.details, OWN_DICE: True}
                        resolution = replace(resolution, details=details)
                    if diced and isinstance(data, dict) and OBSTACLE in data:
                        details = {**resolution.details, OBSTACLE_ROLLED: True}
                        resolution = replace(resolution, details=details)
                    opened = acting_state.copy()
                    rolled = resolution.success if diced else None
                    for delta in met_deltas(data, acting_state, rolled)[0]:
                        opened = apply_delta(opened, delta)
                    resolution = self._gated(resolution, opened, acting_state)
            except UnknownTargetError as exc:
                intent_error = f"unknown target ID {exc}"
            except StoryOnly as exc:
                if state.fight:
                    intent_error = str(exc)
                    refusal = _readable(intent_error, state)
                else:
                    story_only = True
                    log.info("turn %d: told as story, %s, in %r", turn, exc, action)
            except IntentError as exc:
                intent_error = str(exc)
                refusal = _readable(intent_error, state)
            except Exception:
                log.exception(
                    "turn %d: ruleset %s failed to resolve %r", turn, self.ruleset.id, action
                )
                resolution_failed = True
        if intent_error is not None:
            log.warning("turn %d: intent failure, %s, in %r", turn, intent_error, action)
        if pressed is None and resolution is not None and (foes or state.fight):
            # Typed words, not a button: the ruleset may end the fight turn after it (D-226).
            resolution = replace(resolution, details={**resolution.details, TYPED: True})
        first_actor = action.actor if action is not None else None
        if intent_error is not None or resolution_failed or story_only:
            action = None
            if pre is None:
                dice = Dice(seed)
            else:
                del dice.log[kept:]  # keep the foes' rolls, drop the failed action's
        if pre is not None:
            mine = resolution
            resolution = Resolution(
                mine.success if mine else True,
                mine.summary if mine else (spent or ""),
                [*pre.deltas, *(mine.deltas if mine else [])],
                {
                    **pre.details,
                    **(mine.details if mine else {}),
                    "pre_rolls": pre_rolls,
                    "pre_deltas": len(pre.deltas),
                    # An order the rules refused or failed on: the ruleset may keep the
                    # character's turn going (D-056).
                    **({"refused": True} if intent_error or resolution_failed else {}),
                },
            )

        if (
            action is not None
            and action.actor not in pcs
            and resolution is not None
            and isinstance(self.ruleset, DeclinedChoices)
        ):
            while (
                settled := self.ruleset.decline_choice(
                    action, resolution, acting_state.to_json(), dice
                )
            ) is not None:
                resolution = settled

        # 2a. Other player characters' actions in the same message, outside fights (issue 164).
        # Each is resolved with its own roll; the first action that resolves leads the turn.
        also: list[tuple[Action, Resolution]] = []
        # Orders to companions, in or out of a fight (D-146).
        orders = (
            parse_orders(data, state, pcs, first_actor or acting, self.ruleset, turn)
            if pressed is None
            else []
        )
        if pressed is None and (not (foes or state.fight) or orders):
            taken = {first_actor} if first_actor else set()
            more = [] if foes or state.fight else _parse_also(data, pcs, taken, turn)
            more += orders
            if action is not None and resolution is not None and more:
                # The lead's roll may offer choices (a push): settle it first, then the others.
                lead = tuple(self.ruleset.choices(action, resolution, acting_state.to_json()))
                if lead and action.actor in pcs:
                    return Waiting(
                        player_input,
                        state,
                        seed,
                        action,
                        resolution,
                        lead,
                        dice,
                        calls,
                        recent,
                        pending=tuple(more),
                        acting_state=acting_state,
                    )
            if action is not None and resolution is not None and action.actor in pcs:
                # Each other character's roll may offer a push too, in written order (#167).
                walked = self._walk_also(
                    player_input,
                    state,
                    seed,
                    (action, resolution, acting_state),
                    [],
                    more,
                    dice,
                    calls,
                    recent,
                )
                if isinstance(walked, Waiting):
                    return walked
                also = walked
            else:
                also = self._resolve_also(
                    more, state, [resolution] if resolution else [], dice, turn
                )
            in_fight = bool(foes or state.fight)
            if action is None and resolution is None and also and in_fight:
                # Orders never lead a fight turn: the hero stays the one the foes face (D-146).
                resolution = Resolution(True, "")
            if action is None and resolution is None and also:
                action, resolution = also.pop(0)
                acting = action.actor
                # A replay must parse the intent the same way, not force this actor on it.
                details = {**resolution.details, "lead_chosen": actor or ""}
                resolution = replace(resolution, details=details)

        # 2b. A waiting roll: the player's own roll may offer choices (D-038)
        if action is not None and resolution is not None and action.actor in pcs and not also:
            choices = tuple(self.ruleset.choices(action, resolution, acting_state.to_json()))
            if choices:
                return Waiting(
                    player_input,
                    state,
                    seed,
                    action,
                    resolution,
                    choices,
                    dice,
                    calls,
                    recent,
                    acting_state=acting_state,
                )
        # A refused action mid-fight leaves the fight as it was: no foe acts after it (D-133).
        refused = (intent_error is not None or resolution_failed) and resolution is None
        waiting, chosen = (
            (None, Resolution(True, ""))
            if refused and state.fight
            else self._defence(
                player_input,
                state,
                seed,
                action or Action(FREEFORM, acting, foes=foes, board=plan.board),
                resolution or Resolution(True, ""),
                foes,
                dice,
                calls,
                recent,
                acting_state=acting_state,
                also=also,
            )
        )
        if waiting is not None:
            return waiting
        if resolution is not None or "targets" in chosen.details:
            resolution = chosen  # with the foes' targets (D-045)
        return self._finish(
            player_input,
            state,
            seed,
            action,
            resolution,
            foes,
            dice,
            calls,
            recent,
            intent_error=intent_error,
            refusal=refusal,
            resolution_failed=resolution_failed,
            acting=action.actor if action is not None else acting,
            board=plan.board,
            also=also,
            acting_state=acting_state,
        )

    def _walk_also(
        self,
        player_input: str,
        state: GameState,
        seed: int,
        lead: tuple[Action, Resolution, GameState | None],
        done: list[tuple[Action, Resolution]],
        rest: list[Action],
        dice: Dice,
        calls: list[LLMCall],
        recent: list[Event],
    ) -> Waiting | list[tuple[Action, Resolution]]:
        """Resolve the other characters' actions one at a time, in written order. The first
        whose roll offers a choice (a push) pauses the turn for that character (issue #167);
        otherwise all of them, settled."""
        turn = state.turn + 1
        pcs = state.pcs(self.player_id)
        picks = lead[1].details.get("picks", [])
        done, rest = list(done), list(rest)
        if done:
            picks = done[-1][1].details.get("picks", picks)
        while rest:
            earlier = [lead[1], *(r for _, r in done)]
            resolved = self._resolve_also([rest.pop(0)], state, earlier, dice, turn)
            if not resolved:
                continue
            ((act, res),) = resolved
            if act.actor in pcs:
                seen = state.copy()
                for part in earlier:
                    seen, _ = self._apply_resolution(seen, part.deltas, turn)
                choices = tuple(self.ruleset.choices(act, res, seen.to_json()))
                if choices:
                    return Waiting(
                        player_input,
                        state,
                        seed,
                        act,
                        replace(res, details={**res.details, "picks": list(picks)}),
                        choices,
                        dice,
                        calls,
                        recent,
                        pending=tuple(rest),
                        acting_state=seen,
                        lead=lead,
                        done=tuple(done),
                    )
            done.append((act, res))
        return done

    def _resolve_also(
        self,
        actions: list[Action],
        state: GameState,
        before: Sequence[Resolution],
        dice: Dice,
        turn: int,
    ) -> list[tuple[Action, Resolution]]:
        """Resolve the other characters' actions in order, each on the state the last left.

        A ruleset can use the earlier results to coordinate shared intervals. An action the
        ruleset refuses or fails on is dropped and logged; the others still act.
        """
        done: list[tuple[Action, Resolution]] = []
        if not actions:
            return done
        scratch = state.copy()
        earlier = []
        lead = before[0] if before else None
        for resolution in before:  # the lead's result, then the others' already settled
            earlier.append((scratch.to_json(), resolution))
            scratch, _ = self._apply_resolution(scratch, resolution.deltas, turn)
            if resolution is lead and lead.details.get(TASK_ROLLED) is True:
                # The lead's task try counts before anyone moves on (D-179).
                scratch = counted_try(scratch, lead.details.get(TASK_TRIED), lead.success, state)
        ruleset = self.ruleset
        for action in actions:
            rolled = len(dice.log)
            action, risky = unmarked(action)
            action, test = unmarked(action, TEST)
            # Only the order's own passed test lets it go, not whatever resolved last.
            if risky and not (earlier and persuaded(earlier[-1][1])):
                log.warning("turn %d: dropped order %r: not persuaded", turn, action)
                continue
            try:
                if action.actor not in scratch.entities:
                    raise IntentError(f"unknown actor {action.actor!r}")
                before = scratch.to_json()
                if isinstance(ruleset, RelatedActions):
                    result = ruleset.resolve_followup(action, before, dice, earlier)
                else:
                    result = ruleset.resolve(action, before, dice)
                result = self._gated(result, scratch, state)
                if test:
                    result = replace(result, details={**result.details, PERSUADED: True})
                scratch, _ = self._apply_resolution(scratch, result.deltas, turn)
            except (IntentError, UnknownTargetError) as exc:
                log.warning("turn %d: dropped also action %r: %s", turn, action, exc)
            except TurnError:
                raise
            except Exception:
                log.exception("turn %d: ruleset %s failed on %r", turn, self.ruleset.id, action)
            else:
                done.append((action, result))
                earlier.append((before, result))
                continue
            del dice.log[rolled:]
        return done

    def _defence(
        self,
        player_input: str,
        state: GameState,
        seed: int,
        action: Action,
        resolution: Resolution,
        foes: tuple[Foe, ...],
        dice: Dice,
        calls: list[LLMCall],
        recent: list[Event],
        phase: str = "after",
        plan: _Plan | None = None,
        acting_state: GameState | None = None,
        also: Sequence[tuple[Action, Resolution]] = (),
    ) -> tuple[Waiting | None, Resolution]:
        """A pause for the player's defence when a foe's attack is about to hit a character.

        First the AI as GM picks the target of each foe up to that hit that has a choice
        (D-045); the picks are returned in the resolution. The ruleset plays the attacks on a
        copy of the dice up to the hit and offers the choices (D-035); nothing is saved.
        """
        if action.actor not in state.pcs(self.player_id):
            return None, resolution
        if not (foes or state.fight):
            return None, resolution
        after = state.copy()
        after.turn = state.turn + 1
        if also:  # the foes weigh what the others did, as they will in the turn itself
            rows = _also_rows(also, [extra for _, extra in also])
            resolution = replace(resolution, details={**resolution.details, "also": rows})
        try:
            ahead = copy.deepcopy(dice)  # the dry run plays the same rolls the turn will
            if phase == "after":  # the foes who go first (D-041) face the state as it stands
                after, _ = self._apply_resolution(after, resolution.deltas, after.turn)
                for _, extra in also:  # companions' orders, as the turn will apply them
                    after, _ = self._apply_resolution(after, extra.deltas, after.turn)
                after, _ = self._upkeep(after, None, ahead, after.turn)
            upkept = copy.deepcopy(ahead)  # the dice as the attacks will find them
            while (
                turn := self.ruleset.foe_target(
                    action, resolution, after.to_json(), copy.deepcopy(upkept), phase
                )
            ) is not None:
                entry = {"foe": turn.foe, **self._pick_target(turn, after, calls), "phase": phase}
                details = {**resolution.details}
                details["targets"] = [*details.get("targets", []), entry]
                resolution = replace(resolution, details=details)
            choices = tuple(
                self.ruleset.defence_choices(action, resolution, after.to_json(), upkept, phase)
            )
        except Exception:
            log.exception(
                "turn %d: ruleset %s failed to offer a defence", after.turn, self.ruleset.id
            )
            return None, resolution  # the attacks resolve without a pause
        if not choices:
            return None, resolution
        return Waiting(
            player_input,
            state,
            seed,
            action,
            resolution,
            choices,
            dice,
            calls,
            recent,
            defence=True,
            phase=phase,
            plan=plan,
            acting_state=acting_state,
            done=tuple(also),
        ), resolution

    def _pick_target(self, turn: FoeTurn, state: GameState, calls: list[LLMCall]) -> JSON:
        """The AI as GM's pick for a foe's turn, from the round so far: ``{"target": id}``,
        whom it attacks (D-045), or ``{"wait": id}``, whom it lets go first (D-049).

        Anything but one of the offered choices, or a failed call, gives the first target,
        the default. A failed call is logged with no text, so a replay makes the same pick.
        """
        ids = [eid for eid, _ in turn.targets]
        waits = {f"wait:{eid}": eid for eid, _ in turn.waits}
        options = "\n".join(f"{eid}: {name}" for eid, name in turn.targets)
        history = "\n".join(turn.log) or "(nothing yet this round)"
        try:
            prompt = (
                self.prompts.foe_choice.render(
                    scene=_render_scene(state, hunting=hunting(state, self.ruleset)),
                    question=turn.question,
                    foe=turn.name,
                    options=options,
                    log=history,
                )
                if turn.question
                else self.prompts.foe.render(
                    scene=_render_scene(state, hunting=hunting(state, self.ruleset)),
                    foe=turn.name,
                    targets=options,
                    waits="\n".join(f"wait:{eid}: {name}" for eid, name in turn.waits)
                    or "(the foe can't wait)",
                    log=history,
                )
            )
            completion = self._call(
                "foe",
                prompt,
                calls,
                json_schema={
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "enum": [*ids, *waits]},
                        "reason": {"type": "string"},
                    },
                    "required": ["target"],
                },
            )
        except Exception:
            log.exception("turn %d: the foe target call failed", state.turn)
            calls.append(LLMCall("foe", "", 0, 0, 0.0))
            return {"target": ids[0]}
        data = _intent_data(completion.text)
        target = data.get("target") if isinstance(data, dict) else None
        if isinstance(target, str) and target in waits:
            return {"wait": waits[target]}
        pick: JSON = {"target": target if target in ids else ids[0]}
        reason = data.get("reason") if isinstance(data, dict) and turn.question else None
        if isinstance(reason, str) and reason.strip() and target in ids:
            pick["reason"] = " ".join(reason.split()[:REASON_WORDS])
        return pick

    def _prepare_action(
        self, action: Action, state: GameState, calls: list[LLMCall], pick: Pick | None = None
    ) -> Action:
        if isinstance(self.ruleset, GMActionChoices) and (
            decision := self.ruleset.action_choice(action, state.to_json(), pick)
        ):
            option = self._pick_target(decision, state, calls)["target"]
            return self.ruleset.with_action_choice(action, option)
        return action

    def resume(self, waiting: Waiting, pick: Pick | None) -> TurnResult | Waiting:
        """Go on from a waiting roll with the player's pick, or with ``None`` to go on.

        Raises ``IntentError`` for a pick that isn't offered or lacks its option or
        answer. When the ruleset offers more choices, it waits again.
        """
        action, resolution = waiting.action, waiting.resolution
        # A copy, so a failed step can be retried with the same dice.
        dice, calls = copy.deepcopy(waiting.dice), list(waiting.calls)
        if pick is None:
            # A skipped pause is recorded too, so a replay skips it at the same step. A
            # skipped defence is marked, and the ruleset applies its own default (D-035).
            skip = {"choice": None, "option": None, "text": ""}
            if waiting.defence:
                skip["defence"] = True
                skip["asked"] = [c.id for c in waiting.choices]  # what was skipped, for the ruleset
                if waiting.phase == "before":
                    skip["phase"] = "before"
            details = {**resolution.details, "picks": [*waiting.picks, skip]}
            resolution = replace(resolution, details=details)
            if not waiting.defence and isinstance(self.ruleset, DeclinedChoices):
                state_json = (waiting.acting_state or waiting.state).to_json()
                settled = self.ruleset.decline_choice(action, resolution, state_json, dice)
                if settled is not None:
                    resolution = settled
                if settled is not None and (
                    choices := tuple(self.ruleset.choices(action, settled, state_json))
                ):
                    return replace(
                        waiting,
                        resolution=resolution,
                        choices=choices,
                        dice=dice,
                        calls=calls,
                    )
        if pick is not None:
            choice = next((c for c in waiting.choices if c.id == pick.choice), None)
            if choice is None:
                raise IntentError(f"no choice {pick.choice!r} now")
            if not choice.enabled:
                raise IntentError(choice.reason)
            labels = dict(choice.options)
            if choice.options and pick.option not in labels:
                raise IntentError(f"pick one of {', '.join(labels)}")
            text = " ".join(pick.text.split())
            if choice.ask and not 1 <= len(text) <= ANSWER_LIMIT:
                raise IntentError(f"answer in 1 to {ANSWER_LIMIT} characters")
            pick = Pick(choice.id, pick.option if choice.options else None, text)
            entry = {"choice": pick.choice, "option": pick.option, "text": text}
            if waiting.phase == "before":
                entry["phase"] = "before"
            picks = [*waiting.picks, entry]
            state_json = (waiting.acting_state or waiting.state).to_json()
            if not waiting.defence:  # a defence pick is read by the foes' attacks, not applied here
                prepared = self._prepare_action(
                    action, waiting.acting_state or waiting.state, calls, pick
                )
                resolution = self.ruleset.choose(prepared, resolution, pick, state_json, dice)
            resolution = replace(resolution, details={**resolution.details, "picks": picks})
            choices = (
                ()
                if waiting.defence
                else tuple(self.ruleset.choices(action, resolution, state_json))
            )
            if choices:
                return replace(
                    waiting,
                    resolution=resolution,
                    choices=choices,
                    dice=dice,
                    calls=calls,
                )
        if waiting.lead is not None or (waiting.pending and not waiting.defence):
            return self._after_lead(waiting, action, resolution, dice, calls)
        again, resolution = self._defence(
            waiting.player_input,
            waiting.state,
            waiting.seed,
            action,
            resolution,
            action.foes,
            dice,
            calls,
            waiting.recent,
            phase=waiting.phase,
            plan=waiting.plan,
            acting_state=waiting.acting_state,
            also=waiting.done,
        )
        if again is not None:
            return again
        if waiting.plan is not None:  # the foes who go first are settled: now the action
            return self._before(
                waiting.plan,
                waiting.player_input,
                waiting.state,
                waiting.seed,
                resolution,
                dice,
                calls,
                waiting.recent,
            )
        return self._finish(
            waiting.player_input,
            waiting.state,
            waiting.seed,
            None if action.kind == FREEFORM else action,
            resolution,
            action.foes,
            dice,
            calls,
            waiting.recent,
            acting=action.actor,
            pending=waiting.pending,
            acting_state=waiting.acting_state,
            also=waiting.done,
        )

    def _after_lead(
        self,
        waiting: Waiting,
        action: Action,
        resolution: Resolution,
        dice: Dice,
        calls: list[LLMCall],
    ) -> TurnResult | Waiting:
        """A grouped message goes on once a roll is settled: the next character rolls, and
        may push in turn (issue #167). When all are settled the turn finishes with every
        pick on the lead's result, so a replay makes them again in order."""
        if waiting.lead is None:
            lead, done = (action, resolution, waiting.acting_state), []
        else:
            lead, done = waiting.lead, [*waiting.done, (action, resolution)]
        walked = self._walk_also(
            waiting.player_input,
            waiting.state,
            waiting.seed,
            lead,
            done,
            list(waiting.pending),
            dice,
            calls,
            waiting.recent,
        )
        if isinstance(walked, Waiting):
            return walked
        lead_action, lead_result, seen = lead
        picks = (walked[-1][1] if walked else lead_result).details.get("picks", [])
        lead_result = replace(lead_result, details={**lead_result.details, "picks": picks})
        also = [
            (a, replace(r, details={k: v for k, v in r.details.items() if k != "picks"}))
            for a, r in walked
        ]
        return self._finish(
            waiting.player_input,
            waiting.state,
            waiting.seed,
            None if lead_action.kind == FREEFORM else lead_action,
            lead_result,
            lead_action.foes,
            dice,
            calls,
            waiting.recent,
            acting=lead_action.actor,
            also=also,
            acting_state=seen,
        )

    def _board_text(self, state: GameState) -> str | None:
        """The fight board as text for the AI, when the fight in progress is on one (D-120)."""
        if isinstance(self.ruleset, HexBoards) and state.fight is not None:
            sea = self.ruleset.hex_board(state.to_json())
            if sea is not None:
                return _hex_text(sea, state)
        if not isinstance(self.ruleset, FightBoards) or state.fight is None:
            return None
        view = self.ruleset.fight_board(state.to_json())
        if view is None:
            return None
        data, positions = view
        names = {
            eid: entity_title(state.entities[eid].attrs) or eid
            for eid in positions
            if eid in state.entities
        }
        size, unit = int(data.get("size", 2)), str(data.get("unit", "m"))
        return describe(Board.from_json(data), positions, names, size, unit)

    def _gated(
        self, resolution: Resolution, state: GameState, start: GameState | None = None
    ) -> Resolution:
        """The rules' result without its move when it moves the party to a place
        that is still shut (D-127): a journey can't walk past a gate either (#560). Done once,
        as the ruleset returns it, so every later step sees the result as it will be saved;
        ``shut`` in the details keeps the reason for the dropped list. ``start`` is the state
        as the turn began, when ``state`` is a later step's (D-179)."""
        moves = [
            d.value
            for d in resolution.deltas
            if d.target == SCENE_TARGET and d.path == "location" and d.op == "set"
        ]
        if not moves or not isinstance(moves[-1], str):
            return resolution
        # An open task here can block the way on too (D-179).
        shut = way_refusal(start or state, state, moves[-1])
        shut = shut or barrier_refusal(start or state, state, moves[-1])  # D-192
        if shut is None and self.gates:
            shut = gate_refusal(state, self.gates, state.pcs(self.player_id), moves[-1])
        shut = shut or wall_refusal(start or state, state, self.sites, moves[-1])  # D-339
        if shut is None and self.waypoints:  # a mission's waypoints in order (D-184)
            shut = path_refusal(state, self.waypoints, self.pack_places, moves[-1])
        if shut is None:
            return resolution
        kept = _without_move(resolution.deltas)
        details = {**resolution.details, "shut": {"location": moves[-1], "reason": shut}}
        return replace(resolution, deltas=kept, details=details)

    def _with_items(self, output: Any, state: GameState, was_at: str | None) -> GameState:
        """``state`` with the hidden pieces the party takes this turn, for checking a gate
        before the items step runs (D-127). Only a check: nothing is saved. Other items
        count only once held, as the items step checks them where the party ends up."""
        pcs = state.pcs(self.player_id)
        units = self.ruleset.coin_units() if isinstance(self.ruleset, Coins) else None
        _, claims, _ = piece_rows(output, state, self.goal, pcs, was_at)
        if not claims:
            return state
        held = state.copy()
        pieces = {"items": [row for row, _ in claims]}
        for delta in item_deltas(pieces, state, pcs, units)[0]:
            try:
                held = apply_delta(held, delta)
            except DeltaError:
                continue
        return held

    def _beaten(self, state: GameState) -> Beaten | None:
        """Who the party may loot, as the ruleset says (issue #569); else only the dead."""
        if not isinstance(self.ruleset, Loot):
            return None
        rules, plain = self.ruleset, state.to_json()
        return lambda holder: rules.loot_refusal(holder, plain)

    def _gear(self, state: GameState) -> Gear | None:
        """What someone has in hand or on, as the ruleset keeps it (issue #569)."""
        if not isinstance(self.ruleset, Loot):
            return None
        rules, plain = self.ruleset, state.to_json()
        return lambda holder: rules.worn_gear(holder, plain)

    def _environments(self, state: GameState) -> list[str]:
        """The kinds of ground the AI as GM may name, when a fight here would need a board:
        no fight yet, and no board for this place (D-120). They are the generic boards'
        environments, the kinds of map code can make here (D-245) and those kept from
        earlier fights (D-249)."""
        if state.fight is not None or self._place_board(state) is not None:
            return []
        if self._lashed(state) is not None:
            return []
        made = {kind.id for kind in self._kinds(state)} | kept_maps(state).keys()
        ready = {b.environment for b in self.boards if b.environment is not None}
        return [*sorted(made | ready), *([OTHER] if made else [])]

    def _kinds(self, state: GameState) -> list[Kind]:
        """The kinds of place whose maps code can make where the party is (D-245)."""
        if not self.place_kinds or not isinstance(self.ruleset, FightBoards):
            return []
        if state.fight is not None or self.ruleset.board_ways() is None:
            return []
        if self._place_board(state) is not None or self._lashed(state) is not None:
            return []
        names = spot_names(state, self.atlas)
        return [kind for kind in self.place_kinds if not kind.fits or kind.fits & names]

    def _place_board(self, state: GameState) -> Board | None:
        chain = [place.id for place in state.place_chain(state.scene.location)]
        return board_for_place(self.boards, chain)

    def _lashed(self, state: GameState) -> Lashed | None:
        """The two ships a fight here would be fought across, when both have a deck plan."""
        if self.decks is None or not isinstance(self.ruleset, Boardings):
            return None
        pair = self.ruleset.lashed_ships(state.to_json(), state.pcs(self.player_id)[0])
        if pair is None or not all(map(self.decks.plan, (pair.ours, pair.theirs))):
            return None
        return pair

    def _fight_board(
        self,
        state: GameState,
        foes: Sequence[Foe],
        surprise: Sequence[str],
        dice: Dice,
        data: Any,
        turn: int,
    ) -> JSON | None:
        """The board a fight that begins now is fought on: the place's, else one that code
        makes of the kind the AI as GM named, else a ready one of that environment (D-040,
        D-120, D-245); ``None`` when a fight is already on, nobody fights or there is none.
        Two ships lashed together come before all of these (D-261). A place that was fought
        on keeps its map (D-249)."""
        if not foes or state.fight is not None:
            return None
        ways = self.ruleset.board_ways() if isinstance(self.ruleset, FightBoards) else None
        fighting = [
            pc
            for pc in state.pcs(self.player_id)
            if pc in state.scene.present and state.entities[pc].attrs.get("dead") is not True
        ]
        sides = (max(len(fighting), 1), len(foes))
        pair = self._lashed(state)
        if pair is not None and self.decks is not None and ways is not None:
            known = kept_maps(state, pair.theirs.place).get(pair.map_id)
            board = man(known, pair, sides, ways) if known is not None else None
            board = board or lash(self.decks, pair, sides, ways, dice)
            if board is not None:
                return board.to_json()
        board = self._place_board(state)
        if board is not None:
            board = kept_maps(state, board.place).get(board.id, board)
        else:
            named = data.get("board") if isinstance(data, dict) else None
            named = dict(named) if isinstance(named, dict) else {}
            if surprise:  # whoever strikes by surprise ambushes, whatever the GM wrote
                side = "foes" if any(f.id in surprise for f in foes) else "party"
                named["start"] = f"{side}_ambush"
            environment = named.get("environment")
            if environment is not None and environment not in self._environments(state):
                log.warning("turn %d: refused board environment %r", turn, environment)
                environment = None
            kept, kinds = kept_maps(state), self._kinds(state)
            if environment is None and kept:
                environment = list(kept)[-1]
            board = kept.get(str(environment))
            ready = {b.id for b in self.boards}  # these keep their own start squares
            made = board is not None and board.first and board.id not in ready
            if board is not None and made and ways is not None:
                begins, high = named.get("start"), named.get("high_ground")
                board = start_again(board, begins, high, sides, ways, dice)
            if environment is None and kinds:  # nobody said, as when a button starts it
                environment = kinds[dice.roll(1, len(kinds), "board")[0] - 1].id
            for kind in kinds:
                if kind.id == environment and board is None and ways is not None:
                    board = make_map(kind, read_ask(kind, named, turn), sides, ways, dice)
            if board is None:
                board = generic_board(self.boards, environment, dice)
        return board.to_json() if board is not None else None

    def _finish(
        self,
        player_input: str,
        state: GameState,
        seed: int,
        action: Action | None,
        resolution: Resolution | None,
        foes: tuple[Foe, ...],
        dice: Dice,
        calls: list[LLMCall],
        recent: list[Event],
        *,
        acting: str,
        intent_error: str | None = None,
        refusal: str | None = None,
        resolution_failed: bool = False,
        also: Sequence[tuple[Action, Resolution]] = (),
        pending: Sequence[Action] = (),
        acting_state: GameState | None = None,
        board: JSON | None = None,
        telling: bool = False,
    ) -> TurnResult:
        """Steps 3 to 7: apply, the foes' attacks, narrate, extract and save. A press in a
        fight stops after the foes' attacks, untold; ``telling`` tells such presses and
        plays nothing itself (D-253)."""
        turn = state.turn + 1
        if pending:  # the others act once the lead's own roll is settled (issue 164)
            also = self._resolve_also(
                list(pending), state, [resolution] if resolution else [], dice, turn
            )
        defender = action.actor if action is not None else acting
        action_rolls = len(dice.log)
        dropped: list[DroppedDelta] = []
        unseen: list[str] = []  # what the story may have shown that code refused (#867)

        # 3. Apply resolution deltas
        new_state, resolution, parts = self._apply_results(state, resolution, also, turn, dropped)
        # A refused action leaves the fight and the hero's turn as they were (D-133);
        # decided before upkeep, whose own resolution must not count as the action's.
        refused = (intent_error is not None or resolution_failed) and resolution is None
        # 3a. Rules that run every turn, such as death rolls (D-035)
        if not telling:  # the presses it tells have had theirs
            new_state, resolution = self._upkeep(new_state, resolution, dice, turn)
        upkept = new_state.clock  # the hour the rules last looked at

        # 3b. The foes' attacks, after the player's action (D-033)
        # Giving up to the law that came to stop the fight: no more blows (D-143).
        intent_data = next((_intent_data(c.text) for c in calls if c.role == "intent"), None)
        yielded = gives_up(intent_data, state, self.ruleset)
        foes_act = not (telling or yielded or (refused and state.fight))
        if (foes or new_state.fight) and foes_act:
            new_state, resolution = self._resolve_attacks(
                action or Action(FREEFORM, defender, foes=foes, board=board),
                resolution,
                new_state,
                dice,
                dropped,
            )

        # 3b'. The party got away from the fight: the trip the player asked for goes ahead
        # on the same turn (D-227, #922).
        onward = self._onward(intent_data, action, acting, state, new_state)
        trip = self._resolve_also([onward], new_state, [], dice, turn) if onward else []
        if trip and resolution is not None:
            new_state, _, went = self._apply_results(new_state, None, trip, turn, dropped)
            also, parts = [*also, *trip], [*parts, *went]
            deltas = [*resolution.deltas, *(d for part in went for d in part.deltas)]
            # The trip's result and roll are kept with the turn, for its line and roll card.
            kept = [
                {"success": r.success, "summary": r.summary, "details": r.details} for r in went
            ]
            details = {**resolution.details, ONWARD: kept}
            resolution = replace(resolution, deltas=deltas, details=details)
        rules_location = new_state.scene.location

        if resolution is not None and len(state.pcs(self.player_id)) > 1:
            # The pipeline records who acted, so a replay picks the same character (D-035).
            resolution = replace(resolution, details={**resolution.details, "actor": acting})
        if resolution is not None and parts:
            rows = _also_rows(also, parts)
            resolution = replace(resolution, details={**resolution.details, "also": rows})

        # Who fell on cursed land just now, before a later round or a walk passes a sunset
        # (D-336). It is part of the result, which is all that a press in a fight saves.
        if resolution is not None and not telling:
            party, units = new_state.pcs(self.player_id), self.ruleset.clock_units()
            fell = death_notes(new_state, self.curse, self.ruleset, units, party)
            noted: list[StateDelta] = []
            new_state = _apply_scene(self.ruleset, new_state, fell, turn, noted, dropped)
            resolution = replace(resolution, deltas=[*resolution.deltas, *noted])

        # A press in a fight, or one for plain business, is settled here, with no model call.
        # The rest of the turn is played once, over all of them, when the GM tells them
        # (D-253, D-294).
        pressed = not telling and not any(call.role == "intent" for call in calls)
        if pressed and settles(self.ruleset, state, resolution):
            moved: list[StateDelta] = []  # where what changed hands came from (D-380)
            pcs = new_state.pcs(self.player_id)
            traced = past_deltas(self.ruleset, state, new_state, pcs)
            new_state = _apply_scene(self.ruleset, new_state, traced, turn, moved, dropped)
            if resolution is not None:
                resolution = replace(resolution, deltas=[*resolution.deltas, *moved])
            event = Event(
                turn=turn,
                seed=seed,
                player_input=player_input,
                action=action,
                resolution=resolution,
                rolls=list(dice.log),
                llm_calls=calls,
            )
            return self._saved(
                state,
                new_state,
                event,
                dropped,
                intent_error=intent_error,
                resolution_failed=resolution_failed,
                action_rolls=action_rolls,
                refusal=refusal,
            )
        waited = told_and_untold(self.memory, RECENT_TURNS)[1]
        business = [e for e in waited if is_business(e.resolution)]
        untold = [e for e in waited if e not in business]
        presses = [e.resolution for e in untold if e.resolution is not None]
        # What this turn's telling covers began here: the turn itself, or the first press
        # that is still to be told.
        start = self.round_start if untold and self.round_start is not None else state
        ruled_arrivals = _ruled_arrivals((*presses, resolution, *parts))

        # What was in the way and this action got past, opened by code (D-192); someone
        # who held a way and died this turn holds it no more.
        rolled = None
        if resolution is not None and resolution.details.get(OBSTACLE_ROLLED) is True:
            rolled = None if resolution.details.get("refused") else resolution.success
        opened, way_text = met_deltas(intent_data, state, rolled)
        laid: list[StateDelta] = []
        # Who the rules sent away this turn, after the foes' attacks, stays away while the
        # party is here; marks for a place the party has left are cleared (D-228).
        marks = sent_away_deltas(start, new_state, state.pcs(self.player_id))
        new_state = _apply_scene(self.ruleset, new_state, marks, turn, laid, dropped)
        new_state = _apply_scene(self.ruleset, new_state, opened, turn, laid, dropped)
        new_state = _apply_scene(
            self.ruleset, new_state, gone_deltas(new_state), turn, laid, dropped
        )

        # 3c. Treasure cards at a place the party is at for the first time (D-134).
        # Saved with the turn's extracted deltas, so a reopened campaign keeps the draw.
        drawn = draw_deltas(new_state, self.ruleset, dice)
        new_state = _apply_scene(self.ruleset, new_state, drawn, turn, laid, dropped)
        # Who the intent step cast into the scene, before the narrator tells it (D-191).
        foe_kinds = (self.ruleset.action_schema().get("foe_kinds") or {}).get("enum") or ()
        failed = action is not None and resolution is not None and not resolution.success
        cast, bad_cast, arrival_lines = arrival_deltas(
            intent_data, new_state, new_state.pcs(self.player_id), foe_kinds, failed
        )
        dropped += [DroppedDelta(row, reason) for row, reason in bad_cast]
        new_state = _apply_scene(self.ruleset, new_state, cast, turn, laid, dropped)
        # The foes the setting keeps here, before the narrator tells the scene (D-180). One
        # the intent step just cast is taken as that foe, never made twice.
        fresh_cast = [d.target for d in cast if d.op == "create"]
        waiting = place_foe_deltas(new_state, self.place_foes, fresh_cast, self._dark(new_state))
        new_state = _apply_scene(self.ruleset, new_state, waiting, turn, laid, dropped)
        # A trap among them springs on the first player character here (issue #593).
        # Only after its tell was shown, and when the find is touched or taken (D-196).
        touched = intent_data.get(TOUCHES) if isinstance(intent_data, dict) else None
        sprung, caught, trap_rows = trap_deltas(
            new_state, self.ruleset, dice, new_state.pcs(self.player_id), touched
        )
        new_state = _apply_scene(self.ruleset, new_state, sprung, turn, laid, dropped)
        told, tells = tell_deltas(new_state, new_state.pcs(self.player_id))
        new_state = _apply_scene(self.ruleset, new_state, told, turn, laid, dropped)
        if resolution is not None and trap_rows:  # the turn's outcome tells it (issue #622)
            resolution = replace(resolution, details={**resolution.details, "traps": trap_rows})
        # A failed roll costs something real (D-197): where no threat takes it up and no
        # time passed, the ruleset names the cost and its deltas apply it. Before the
        # clock's upkeep below, so a day the cost crosses is acted on this turn. A task
        # that sets its own price for a failed try keeps to that (D-145).
        setbacks = [
            r.details.get("setback")
            for r in (resolution, *parts)
            if r is not None and r.details.get("setback") in (1, 2)
        ]  # the worst of everyone's rolls this turn, not their sum
        setback = max(setbacks, default=None)
        noise = max(
            (
                r.details["noise"]
                for r in (*presses, resolution, *parts)
                if r is not None and r.details.get("noise") in (1, 2)
            ),
            default=None,
        )  # a failed sneak (D-220)
        cost_text = ""
        if (
            setback is not None
            and isinstance(self.ruleset, FailureCosts)
            and threat_place(new_state, self.threats) is None
            and new_state.clock == state.clock
            and not new_state.fight
            and not pays_its_own(intent_data, state)
        ):
            cost = self.ruleset.failure_cost(acting, new_state.to_json(), dice)
            if cost is not None:
                new_state = _apply_scene(
                    self.ruleset, new_state, list(cost.deltas), turn, laid, dropped
                )
                cost_text = "\n" + Template(self.prompts.cost).safe_substitute(what=cost.summary)
        # 3c'. Owed fines past their date, and crimes nobody saw coming to light (D-143).
        found_out = law_upkeep(new_state, dice, self.ruleset.clock_units())
        new_state = _apply_scene(self.ruleset, new_state, found_out, turn, laid, dropped)
        # 3c''. The hidden plans' moves whose day has come (D-144), and the next adventure
        # written when none is live (D-195).
        clock_units = self.ruleset.clock_units()
        if clock_units:  # the plans' own days, by how hard the plot pushes (D-277)
            counted_days = pace_upkeep(new_state, clock_day(new_state, clock_units))
            new_state = _apply_scene(self.ruleset, new_state, counted_days, turn, laid, dropped)
        moved_on = self._plans_go_on(new_state, clock_units)
        new_state = _apply_scene(self.ruleset, new_state, moved_on, turn, laid, dropped)
        if clock_units:  # groups whose goal day has come, before prep gives new ones (#766)
            reached = goal_upkeep(new_state, plan_day(new_state, clock_units))
            new_state = _apply_scene(self.ruleset, new_state, reached, turn, laid, dropped)
        if (
            self.providers.prep is not None
            and clock_units
            and prep_due(new_state, self.hidden_plan, turn)
        ):
            new_state = self._prep(new_state, turn, dice, calls, laid, dropped)
            moved_on = self._plans_go_on(new_state, clock_units)
            new_state = _apply_scene(self.ruleset, new_state, moved_on, turn, laid, dropped)
        if clock_units:  # the captains live the days that have passed (D-364)
            new_state = self._captains(new_state, turn, dice, calls, laid, dropped)
        # Companions told to stay are where they were told to be, whatever moved the party (D-282).
        kept = held_deltas(new_state)
        new_state = _apply_scene(self.ruleset, new_state, kept, turn, laid, dropped)
        # Errands whose time has come, rolled by the ruleset (D-149).
        came_home, errand_text = errand_upkeep(
            new_state, self.ruleset, dice, self.ruleset.clock_units(), self.prompts.errand_twists
        )
        new_state = _apply_scene(self.ruleset, new_state, came_home, turn, laid, dropped)

        # 4. Retrieve memory for this scene
        mechanics = self.ruleset.narration_brief(resolution) if resolution else NO_MECHANICS
        brief = "" if telling else mechanics
        if untold:
            rows = round_brief(untold, new_state, self.ruleset, self.prompts.round)
            brief = rows if telling else f"{rows}\n\nThen, this turn: {brief}"
            who = [*filter(None, map(actor_of, untold)), *([] if telling else [acting])]
            if len(set(who)) > 1 and not parts:
                brief += _acting_pcs(new_state, list(dict.fromkeys(who)))
        if business:
            brief = f"{business_brief(business, self.prompts.business)}\n\n{brief}"
        brief += "".join(
            "\n" + Template(self.prompts.trap).safe_substitute(what=line) for line in caught
        )
        if parts:
            names = [a.actor for a in (action, *(a for a, _ in also)) if a is not None]
            names = list(dict.fromkeys([*filter(None, map(actor_of, untold)), *names]))
            brief = "\n\n".join([brief, *(self.ruleset.narration_brief(r) for r in parts)])
            if len(set(names)) > 1:  # one hero's flight and trip are both "you"
                brief += _acting_pcs(new_state, names)
        brief += refused_brief(recent[-1] if recent else None, self.prompts.refused)
        brief += later_brief(recent[-1] if recent else None, self.prompts.later)
        if units := self.ruleset.clock_units():
            brief += weeks_brief(upkept - state.clock, units, self.prompts.weeks)
        sailed = recent[-1] if recent else self.memory.opening()
        brief += passages_brief(sailed, self.prompts.sailed)
        # 3c. An encounter the ruleset rolled: from the setting's table or made up (D-128).
        met: list[str] = []
        if any(r is not None and r.details.get("encounter") is True for r in (resolution, *parts)):
            source, row, met = encounter(
                new_state, self.encounters, dice, self.tables, self._dark(new_state)
            )
            brief += encounter_brief(row, self.prompts.encounter)
            if resolution is not None:
                details = {**resolution.details, "encounter_source": source}
                resolution = replace(resolution, details=details)
        units = self.ruleset.clock_units()
        intent_out = next((_intent_data(c.text) for c in calls if c.role == "intent"), None)
        # Someone the player knows may come back, once a game day (D-147).
        # Only an intent that answered "not quiet" lets it roll; a pressed button waits.
        quiet = not isinstance(intent_out, dict) or intent_out.get("quiet") is not False
        # A turn that is not quiet, with no roll and no fight, counts toward a stall (D-193).
        # Dice the player saw rolled, not the mere presence of a rules action.
        own_roll = any(not r.label.startswith(BACKGROUND) for r in dice.log)
        # Talk with someone present is a scene going on, never a stalled one.
        talked = talking(intent_out, player_input, state, state.pcs(self.player_id))
        calm = (
            not quiet
            and not talked
            and not own_roll
            and not (foes or start.fight or new_state.fight)
        )
        stall_count, move_due = stall_counted(state, calm)
        came_back: list[StateDelta] = []
        return_text = ""
        if units and not quiet:  # a captain who set out to meet the heroes walks in (D-372)
            now, size = plan_day(new_state, units), units[-1].size
            enters = self.prompts.captains["enters"]
            came_back, return_text = entrance_deltas(
                new_state, new_state.pcs(self.player_id), now, size, enters
            )
        if not return_text:
            new_state = _apply_scene(self.ruleset, new_state, came_back, turn, laid, dropped)
            came_back, return_text = return_deltas(
                new_state,
                new_state.pcs(self.player_id),
                units,
                dice,
                quiet,
                self.prompts.deed_back,
                self.prompts.shared_back,
            )
        new_state = _apply_scene(self.ruleset, new_state, came_back, turn, laid, dropped)
        # A try at a task here, counted and paid by code (D-145).
        task_text = ""
        tried = task_try(intent_out, state, acting, self.ruleset, units)
        rolled = resolution is not None and resolution.details.get(TASK_ROLLED) is True
        keyed = (  # needs no roll (D-338), but someone who can act
            isinstance(tried, tuple)
            and tried[0].keyed
            and not (resolution is not None and resolution.details.get(TASK_LOST))
            and self.ruleset.cannot_act(Action(FREEFORM, acting), (acting_state or state).to_json())
            is None
        )
        if isinstance(tried, tuple) and (keyed or (rolled and resolution is not None)):
            # Only a roll that happened; its result after any push (D-145).
            success = keyed or resolution.success
            counted, task_text = task_deltas(
                tried[0], success, new_state, self.ruleset, units, dice
            )
            new_state = _apply_scene(self.ruleset, new_state, counted, turn, laid, dropped)
            if not success:  # a failed try may spring the task's trap (D-183)
                hurt, trap_text, row = task_trap(
                    tried[0], new_state, self.ruleset, dice, self.prompts.task_trap
                )
                new_state = _apply_scene(self.ruleset, new_state, hurt, turn, laid, dropped)
                task_text += trap_text
                if row is not None:  # the turn's outcome tells it, as other traps (#622)
                    rows = [*(resolution.details.get("traps") or []), row]
                    resolution = replace(resolution, details={**resolution.details, "traps": rows})
                    # The rules' lines again, so who the trap dropped is told as they are now.
                    redone = self.ruleset.narration_brief(resolution)
                    brief, mechanics = brief.replace(mechanics, redone, 1), redone
        # Whom the party serves: orders closed since, and whether it still does (D-382).
        pcs_now = new_state.pcs(self.player_id)
        service_day = plan_day(new_state, units) if units else 0
        kept_up, works_text = service_upkeep(
            new_state, self.ruleset, pcs_now, service_day, self.prompts.service
        )
        new_state = _apply_scene(self.ruleset, new_state, kept_up, turn, laid, dropped)
        # Silver for what is built together here, and what a captain answers (D-364).
        works_coins: dict[str, dict[str, int]] = {}
        if units and (
            self.ruleset.cannot_act(Action(FREEFORM, acting), (acting_state or state).to_json())
            is None
        ):
            coins = self.ruleset.coin_units() if isinstance(self.ruleset, Coins) else {}
            laid_in, work_text = work_deltas(
                intent_out, new_state, acting, new_state.pcs(self.player_id), coins,
                plan_day(new_state, units), self.prompts.works,
            )  # fmt: skip
            works_text += work_text
            unpaid = new_state
            new_state = _apply_scene(self.ruleset, new_state, laid_in, turn, laid, dropped)
            served, service_text = service_deltas(  # signing on, shares in port, leaving (D-382)
                intent_out, new_state, self.ruleset, pcs_now, service_day, dice,
                self.prompts.service,
            )  # fmt: skip
            new_state = _apply_scene(self.ruleset, new_state, served, turn, laid, dropped)
            works_text += service_text
            works_coins = coins_moved(unpaid, new_state, new_state.pcs(self.player_id), coins)
            settled, crown_text = crown_deltas(  # with the officials of a port (D-376)
                intent_out, new_state, acting, new_state.pcs(self.player_id), coins,
                plan_day(new_state, units), *self._bargains(new_state), self.prompts.crowns,
            )  # fmt: skip
            new_state = _apply_scene(self.ruleset, new_state, settled, turn, laid, dropped)
            works_text += crown_text
        # A place's threat grows with time spent there, a task's time too (D-160), and
        # with a failed roll (D-187).
        brief += cost_text
        grown, threat_text = threat_deltas(
            start, new_state, self.threats, units, setback, self.prompts.threat_sign
        )
        new_state = _apply_scene(self.ruleset, new_state, grown, turn, laid, dropped)
        hastened = hasten_deltas(new_state, setback, units)  # the other side gains (#769)
        new_state = _apply_scene(self.ruleset, new_state, hastened, turn, laid, dropped)
        if hastened and clock_units:  # a move pulled onto today happens now
            moved_on = self._plans_go_on(new_state, clock_units)
            new_state = _apply_scene(self.ruleset, new_state, moved_on, turn, laid, dropped)
        # Which way the adventure went (D-337), after the plans and the tasks too.
        ended_so = self._ending(new_state)
        new_state = _apply_scene(self.ruleset, new_state, ended_so, turn, laid, dropped)
        aside = side_story_deltas(new_state, self.side_stories)
        new_state = _apply_scene(self.ruleset, new_state, aside, turn, laid, dropped)
        plans = plans_of(new_state, self.hidden_plan)
        # The dead of a cursed land get up at sunset, or the curse ends (D-336). After the
        # plans and the tasks, either of which may have ended it this turn.
        pcs_now = new_state.pcs(self.player_id)
        cursed, risen = curse_deltas(new_state, self.curse, self.ruleset, clock_units, pcs_now)
        new_state = _apply_scene(self.ruleset, new_state, cursed, turn, laid, dropped)
        began = bool(foes) and not state.fight  # a fight began here this turn
        alerted, alert_text = alert_deltas(new_state, units, noise, began)  # D-220
        new_state = _apply_scene(self.ruleset, new_state, alerted, turn, laid, dropped)
        # The watch comes to help, or leaves a fight that is over (D-279).
        results = [r for r in (resolution, *parts) if r is not None]
        fighting = [f.id for f in foes]
        help_deltas, help_text = watch_deltas(
            state,
            new_state,
            fighting,
            results,
            self.ruleset,
            dice,
            self.prompts.watch_comes,
            self.prompts.watch_goes,
        )
        new_state = _apply_scene(self.ruleset, new_state, help_deltas, turn, laid, dropped)
        brief += threat_text + alert_text + arrivals_brief(arrival_lines) + help_text
        # 3d to 3e'. What the GM asked for: an omen, a new place, a table.
        asked = (action, resolution, turn, dice, laid, dropped)
        new_state, asked_text, omen, asked_for, more = self._asked_rolls(
            intent_out, state, new_state, *asked
        )
        brief += asked_text
        tells += more
        brief += "".join(
            "\n" + Template(self.prompts.tell).safe_substitute(what=what) for what in tells
        )
        if risen:
            names = ", ".join(risen)
            brief += "\n" + Template(self.prompts.risen).safe_substitute(names=names)
        if self.curse is not None and (ended := curse_told(new_state)):
            new_state = _apply_scene(self.ruleset, new_state, ended, turn, laid, dropped)
            what = self.curse.lifted
            brief += "\n" + Template(self.prompts.curse_lifted).safe_substitute(what=what)
        world = without_unknown_rooms(new_state, self.sites)  # what the narrator is told (D-339)
        brief += foe_signs(world, self.place_foes, self.prompts.foes_near, self._dark(new_state))
        took_part = {acting, *(a.actor for a, _ in also), *filter(None, map(actor_of, untold))}
        pcs_then = state.pcs(self.player_id)
        # Others the ruleset says took part (issue #201).
        for done in (*presses, resolution, *parts):
            if done is not None:
                took_part.update(str(e) for e in done.details.get("acting", []))
        brief += _passive_pcs(new_state, self.player_id, took_part)
        brief += orders_brief(new_state, intent_out, new_state.pcs(self.player_id), took_part)
        # Last turn's habits that pulled the scene off the player (D-148).
        ignored = isinstance(intent_out, dict) and intent_out.get("ignored") is True
        brief += focus_brief(state, new_state, player_input, ignored)
        # The round the orders were given in, not the one the foes' attacks moved on to.
        marks = order_marks(state, [a.actor for a, _ in also if a.actor not in pcs_then])
        new_state = _apply_scene(self.ruleset, new_state, marks, turn, laid, dropped)
        brief += player_factions(new_state) + groups_brief(new_state)
        brief += nations_brief(new_state, self.ruleset) + crimes_brief(new_state)
        coins = self.ruleset.coin_units() if isinstance(self.ruleset, Coins) else {}
        brief += law_brief(new_state, self.ruleset, self.ruleset.clock_units(), coins)
        law_at = new_state.scene.location  # where the law met the player (D-143)
        brief += usually_here_brief(new_state, new_state.pcs(self.player_id))
        if late := dead_here(new_state, new_state.pcs(self.player_id)):
            brief += "\n" + Template(self.prompts.dead_here).safe_substitute(names=", ".join(late))
        job_text = jobs_brief(
            new_state, new_state.pcs(self.player_id), self.prompts.jobs, self.job_examples
        )
        due_text = appointments_brief(new_state, self.ruleset.clock_units())
        brief += job_text + due_text
        if self.sparks is not None:  # a seed from the live world for new ideas (D-225)
            lately = [f for e in reversed(recent) if (f := fact_of(e))]
            brief += spark_brief(
                world,
                self.rumors,
                self.atlas,
                self.tables,
                self.sparks,
                lately,
                new_state.pcs(self.player_id),
                dice,
                self.prompts.sparks,
                self.prompts.spark_examples,
            )
        units = self.ruleset.coin_units() if isinstance(self.ruleset, Coins) else None
        pcs_now = new_state.pcs(self.player_id)
        brief += items_brief(
            new_state, pcs_now, self._beaten(new_state), units, self._gear(new_state)
        )
        brief += pasts_brief(new_state, pcs_now, clock_units)
        brief += finds_brief(new_state, pcs_now, self.ruleset, self.prompts.find)
        brief += clues_brief(new_state, pcs_now, self.prompts.clue)
        brief += grimoires_brief(new_state, pcs_now, self.prompts.grimoire)
        brief += talk_brief(new_state)
        brief += notes_brief(new_state, self.place_notes, self.background, self.prompts.gm_notes)
        said = [player_input, recent[-1].narration if recent else ""]
        picked = pick_lore(self.lore, new_state, said, self.lore_max_entries)
        brief += lore_brief(picked, self.prompts.lore)
        rumor = offered_rumor(new_state, self.rumors, new_state.pcs(self.player_id))
        brief += rumors_brief(new_state, rumor, self.prompts.rumors)
        leads = list(dict.fromkeys([*lead_sites(new_state, self.rumors), *open_leads(new_state)]))
        brief += leads_brief(new_state, leads, self.prompts.leads)
        brief += false_brief(new_state, false_leads(new_state), self.prompts.false_leads)
        looks = (self.prompts.hold_seen, self.prompts.hold_aboard, self.prompts.hold)
        brief += holds_brief(new_state, self.ruleset, *looks)
        told_now = [r.details for r in (*presses, resolution) if r is not None]
        if any(d.get("papers") is True for d in told_now):  # D-268
            brief += f"\n{self.prompts.papers}"
        if any(d.get("captured") is True for d in told_now):  # D-290
            brief += f"\n{self.prompts.captured}"
        brief += keepsakes_text(new_state, self.ruleset, self.prompts.keepsakes)
        if torn := map_lines(new_state):
            brief += f"\n{self.prompts.torn_maps}\n{torn}"
        if not self._under_way(new_state):  # part way along, the scene is where they set out
            brief += map_brief(new_state, self.atlas, self.prompts.map, player_input)
        tellers = [e for e in new_state.scene.present if e not in pcs_now]
        plan_text, plan_offer = plan_brief(
            new_state, plans, tellers, self.prompts.plan, quiet=quiet
        )
        brief += plan_text + task_text + return_text + errand_text
        changed_text, told = return_brief(new_state, self.prompts.changed)  # D-195
        new_state = _apply_scene(self.ruleset, new_state, told, turn, laid, dropped)
        brief += changed_text
        if clock_units:  # what is said of the captains, and any who are here (D-364)
            now = plan_day(new_state, clock_units)
            heard, told = captains_brief(
                *(new_state, tellers, now, self.prompts.captains),
                party_weight(new_state, self.ruleset, new_state.pcs(self.player_id)),
            )
            new_state = _apply_scene(self.ruleset, new_state, told, turn, laid, dropped)
            brief += heard
            posted, told = crown_brief(  # what nations have settled, where it shows (D-376)
                new_state, now, tellers, *self._bargains(new_state), self.prompts.crowns
            )
            new_state = _apply_scene(self.ruleset, new_state, told, turn, laid, dropped)
            brief += posted
        if clock_units:  # the closing brief sees this turn's changes too (#767)
            now = change_deltas(start, new_state, plans, clock_day(new_state, clock_units))
            preview = _apply_scene(self.ruleset, new_state, now, turn, [], [])
            brief += ending_brief(preview, plans, self.prompts.ending)
        brief += side_story_brief(new_state, self.side_stories, self.prompts.side_story)
        stalled = move_due and new_state.scene.location == state.scene.location
        secret_offer = offered_secrets(new_state, self.secrets, player_input, stalled)
        brief += secrets_brief(secret_offer, self.prompts.secrets)  # free secrets (#768)
        brief += errands_brief(new_state, self.ruleset.clock_units(), self.prompts.errand_twists)
        if open_tasks(new_state):
            brief += "\nTasks here (code counts each try; a try is rolled):\n"
            brief += task_lines(new_state)
            if any(t.get("blocks") for _, t in open_tasks(new_state)):
                brief += "\n" + self.prompts.way
        if open_works(new_state):
            brief += "\nBeing built here together (code counts the silver):\n"
            brief += works_lines(new_state)
        brief += works_text + service_brief(new_state, self.prompts.service)
        if open_barriers(new_state):  # what the story put in the way (D-192)
            brief += "\n" + self.prompts.barred + "\n" + barrier_lines(new_state)
        brief += way_text
        path_text = path_brief(new_state, self.waypoints, self.pack_places, self.prompts.path)
        brief += path_text + aim_brief(new_state, path_text)
        brief += ways_brief(new_state, self.sites, self.prompts.rooms)
        purposes, settled = foe_purposes_brief(
            start,
            new_state,
            self.prompts.foe_purpose,
            self.prompts.foe_purpose_end,
        )
        brief += purposes
        new_state = _apply_scene(self.ruleset, new_state, settled, turn, laid, dropped)
        brief += goal_brief(
            new_state,
            self.goal,
            self.gates,
            new_state.pcs(self.player_id),
            (self.prompts.piece, self.prompts.shut),
        )
        # One move, only from what the game already holds (D-193); never on a turn the
        # rules took the party to another place: the arrival is the event.
        if move_due and new_state.scene.location == state.scene.location:
            moves = want_lines(new_state, pcs_now)
            if due_text:
                moves.append("- Something set for later comes closer, and it shows here.")
            if job_text:
                moves.append("- A job: someone here asks for help, or an open job presses.")
            if plan_text:
                moves.append("- The hidden plan's move, trace or news given above.")
            if secret_offer:
                moves.append("- A secret given above comes out, in a way that fits.")
            if rumor is not None:
                moves.append("- Someone here tells the rumour given above.")
            if threat_text:
                moves.append("- A sign of the danger code keeps here, never its strike.")
            brief += moves_brief(self.prompts.move, moves)
        # Now and then a question that invites the player to add a detail (D-201): only
        # in a calm moment with no fight, roll, stall move or arrival.
        # Last turn's question closes; an answer is kept as a fact before it is told.
        if (about := open_about(state, turn)) is not None and about in new_state.entities:
            answered, refused = answer_deltas(intent_out, new_state, about)
            if refused:
                log.warning("turn %d: refused a detail: %s", turn, refused)
            new_state = _apply_scene(self.ruleset, new_state, answered, turn, laid, dropped)
            brief += answer_brief(new_state, answered)
        ask_about = None
        quiet_now = not (own_roll or move_due or foes or start.fight or new_state.fight)
        if new_state.scene.location == state.scene.location and question_due(
            new_state, turn, quiet_now
        ):
            ask_about = subject(new_state, acting)
            if ask_about is not None:
                brief += ask_brief(new_state, ask_about, self.prompts.detail)
        # What the player tries that the rules don't allow is stopped before the telling,
        # with its reason, so the story never shows it happen (D-222). After every change
        # before the narration, such as a task done, so both checks see the same state.
        stopped = self._stopped(intent_out, state, new_state, ruled_arrivals)
        brief += ruled_brief(
            [r for why in stopped if (r := _readable(why, new_state))], self.prompts.ruled
        )
        # How long the way is, and now and then someone on it from the region's table (D-335).
        ahead = tried_move(intent_out, new_state)
        shut = ahead is None or self._move_refusal(state, new_state, ahead) is not None
        walk = 0 if shut else walk_time(self.ruleset, new_state, new_state.scene.location, ahead)
        if walk and ahead is not None:
            name = entity_title(new_state.entities[ahead].attrs) or ahead
            brief += walk_brief(self.prompts.walk, name, walk, new_state.clock, clock_units)
        enters = None if shut or not new_room(new_state, self.sites, str(ahead)) else ahead
        if (walk or enters) and isinstance(self.ruleset, Walks) and not (new_state.fight or met):
            # A room entered for the first time may hold someone, from its own table (D-339).
            table = region_table(new_state, self.encounters, enters)
            if table is not None and self.ruleset.meets_on_foot(dice, room=enters is not None):
                dark = self._dark(new_state)
                _, row, met = encounter(new_state, self.encounters, dice, self.tables, dark, enters)
                brief += encounter_brief(row, self.prompts.encounter)
                brief += "" if row else f"\n{self.prompts.encounter_own}"
        acts_done = [(a.actor, a.kind) for a in (action, *(a for a, _ in also)) if a is not None]
        unread = unread_parts(intent_out, player_input, acts_done, new_state.pcs(self.player_id))
        brief += unread_brief(unread, self.prompts.unread)
        brief += habit_brief(
            latest_events(self.memory),
            new_state,
            new_state.pcs(self.player_id),
            new_state.scene.location != state.scene.location,
            self.prompts.habit,
        )
        # Bonds between PCs, only while two share the scene (D-102, D-104).
        brief += bonds_brief(new_state, new_state.pcs(self.player_id))
        owed = due(new_state, new_state.pcs(self.player_id), turn)  # a deed to repay (D-273)
        brief += due_brief(new_state, owed, self.prompts.repay)
        session = None
        if isinstance(self.ruleset, Sessions):
            session = self.ruleset.session_of(acting, new_state.to_json())
        scene_text, bond_marks = bond_scene(new_state, new_state.pcs(self.player_id), session, dice)
        brief += scene_text
        # Companions take turns speaking, with a small moment now and then (D-274).
        # Nothing else set up by code: an arrival, a plan's move, a return, a danger, a table.
        events = (plan_offer.live, return_text, errand_text, threat_text, alert_text, changed_text)
        events += (
            arrival_lines,
            tells,
            help_text,
            caught,
            met,
            omen,
            asked_for,
            ask_about,
            scene_text,
            owed,
        )
        moved = new_state.scene.location != state.scene.location
        still = quiet_now and not moved and not any(events)
        now_json = new_state.to_json()
        silent = [  # asleep, knocked out or otherwise unable to do a thing
            eid
            for eid in talkers(new_state)
            if self.ruleset.cannot_act(Action("wait", eid), now_json) is not None
        ]
        voices, small_moment = voices_brief(
            new_state, player_input, still, turn, dice, self.prompts.voices, silent
        )
        brief += voices
        if isinstance(self.ruleset, Company) and (helpers := self.ruleset.company(now_json)):
            brief += "\n\n" + Template(self.prompts.company).safe_substitute(who=helpers)
        # The weather: the ship's own when the party has one at sea, else the land's (D-285).
        words = ship_weather(self.ruleset, new_state, self.atlas, self.campaign_seed)
        if not words:
            turned = sky_deltas(new_state, clock_units, dice)
            new_state = _apply_scene(self.ruleset, new_state, turned, turn, laid, dropped)
            words = sky_words(new_state, clock_units, self.climate)
        brief += sky_brief(words)
        if hour := hour_words(new_state.clock, clock_units):
            brief += "\n" + Template(self.prompts.hour).safe_substitute(hour=hour)
        # What the player did, for the models: the presses told, when there are no words.
        did = player_input or "; ".join(e.player_input for e in untold)
        done_now = [*presses, *([resolution] if resolution else [])]
        query = " ".join([did, *(r.summary for r in done_now)])
        world = without_unknown_rooms(new_state, self.sites)
        memory = _overlay(
            self.memory.retrieve(new_state.scene, query, self.retrieve_k), state, world
        )
        memory = _without_turns(memory, {e.turn for e in recent})
        story, story_turn = (
            story_and_turn(self.memory, state.turn) if self.providers.summary else ("", 0)
        )
        memory = _narrator_memory(_here_and_now(memory, world, query), story_turn)

        # 5. Narrate (prose only; cannot change state)
        # This turn's mind lines, from the intent call (D-070); a pressed button has none.
        minds, bad_minds = parse_minds(intent_out, state, state.pcs(self.player_id))
        dropped += [DroppedDelta(row, reason) for row, reason in bad_minds]
        # A narrator prompt with a $sheets slot gets the sheets apart, before its cache mark.
        apart = "$sheets" in self.prompts.narrator.user
        pcs_now = new_state.pcs(self.player_id)
        narrator_slots = {
            "player_input": did,
            "scene": _render_scene(
                world,
                self._board_text(new_state),
                opening=new_state.turn == 1,
                hunting=hunting(new_state, self.ruleset),
            ),
            "brief": brief,
            "people": people_brief(new_state, pcs_now, minds, sheets=not apart) or "(none)",
            "memory": _render_memory(memory, recent, story),
        }
        if apart:
            narrator_slots["sheets"] = people_sheets(new_state, pcs_now) or "(none)"
        narrator_messages = self.prompts.narrator.render(**narrator_slots)
        narrator_input = _narrator_input(
            narrator_messages, narrator_slots, memory, recent, new_state, story
        )
        narration = self._call("narrator", narrator_messages, calls).text
        told = set(new_state.entities)  # everyone code had made when the turn was told
        told_scene = replace(new_state.scene, present=list(new_state.scene.present))

        # 6. Extract new facts; each must validate and apply or it is dropped. The extractor
        # sees full records only for the scene and what memory search finds (D-032).
        found = self.memory.retrieve(
            new_state.scene, " ".join([did, narration]), self.retrieve_k
        ).hits
        hits = [h.entity.id for h in found if isinstance(h, EntityRecord)]
        extractor_messages = self.prompts.extractor.render(
            player_input=did,
            narration=narration,
            scene=_render_scene(
                new_state,
                opening=new_state.turn == 1,
                hunting=hunting(new_state, self.ruleset),
            ),
            clock=clock_text(new_state.clock, self.ruleset.clock_units()),
            entities=json.dumps(
                extractor_entities(new_state, hits, lead_sites(new_state, self.rumors)),
                sort_keys=True,
            ),
        )
        offered: JSON = {}  # optional fields open this turn, as their schema for this turn
        # The bond-act field only when one PC may have acted toward another (D-102).
        if acts_asked(new_state, pcs_now, acting, player_input):
            offered["bond_acts"] = BOND_ACTS_SCHEMA
            last = extractor_messages[-1]
            extractor_messages[-1] = {**last, "content": last["content"] + self.prompts.bonds}
        # Naming special finds, only while one here has no name (D-134).
        if naming := named_prompt(new_state, pcs_now, self.ruleset, self.prompts.named):
            offered["named_finds"] = NAMED_SCHEMA
            last = extractor_messages[-1]
            extractor_messages[-1] = {**last, "content": last["content"] + naming}
        # What a ship in sight or a captured one carries, until someone has said (D-268).
        if cargo := holds_report(new_state, self.ruleset, self.prompts.hold_report):
            offered[CARGO] = CARGO_SCHEMA
            last = extractor_messages[-1]
            extractor_messages[-1] = {**last, "content": last["content"] + cargo}
        if own := keepsakes_text(new_state, self.ruleset, self.prompts.keepsakes_report):
            offered[KEEPSAKES] = KEEPSAKES_SCHEMA
            last = extractor_messages[-1]
            extractor_messages[-1] = {**last, "content": last["content"] + own}
        if hunted := pursuers_text(new_state, self.ruleset, self.prompts.let_go):
            offered[LET_GO] = LET_GO_SCHEMA
            last = extractor_messages[-1]
            extractor_messages[-1] = {**last, "content": last["content"] + hunted}
        if law_open(new_state, self.ruleset):  # the law is here, or a fine is owed (D-143)
            offered["law"] = LAW_SCHEMA
            last = extractor_messages[-1]
            extractor_messages[-1] = {**last, "content": last["content"] + self.prompts.law}
        if plan_fields := plan_schemas(plan_offer, plans):  # what the plan released (D-144)
            offered.update(plan_fields)
            last = extractor_messages[-1]
            extractor_messages[-1] = {**last, "content": last["content"] + self.prompts.plan_report}
        if secret_fields := secrets_schema(secret_offer):  # free secrets (#768)
            offered.update(secret_fields)
            last = extractor_messages[-1]
            content = last["content"] + self.prompts.secrets_report
            extractor_messages[-1] = {**last, "content": content}
        if focus_open(new_state, pcs_now):  # habits that pull the scene off the player (D-148)
            offered[FOCUS] = FOCUS_SCHEMA
            last = extractor_messages[-1]
            extractor_messages[-1] = {**last, "content": last["content"] + self.prompts.focus}
        # What the narration puts in the party's way, at a saved place (D-192).
        if not new_state.fight and new_state.scene.location in new_state.entities:
            offered[BARRIERS] = barrier_schema(new_state)
            if listed := barrier_lines(new_state):
                last = extractor_messages[-1]
                content = last["content"] + "\n\nIn the way here now:\n" + listed
                extractor_messages[-1] = {**last, "content": content}
        if errand_schema := errand_fields(new_state, self.ruleset, pcs_now):  # D-149
            offered.update(errand_schema)
            last = extractor_messages[-1]
            extractor_messages[-1] = {**last, "content": last["content"] + self.prompts.errand}
        if stays_open(new_state, start.scene.present):
            offered[TOLD] = STAYS_SCHEMA
        if owed is not None:
            offered[REPAID] = REPAID_SCHEMA
        if roll_failed(resolution):  # was it told as a success all the same? (D-272)
            offered[UNDONE] = UNDONE_SCHEMA
            last = extractor_messages[-1]
            content = last["content"] + self.prompts.undone_report
            extractor_messages[-1] = {**last, "content": content}
        if rumor is not None:  # only when the brief offered one (D-127)
            offered["rumors_heard"] = rumors_heard_schema(rumor)
        if self.atlas and here_on_map(new_state, self.atlas) and not self._under_way(new_state):
            offered[SITES] = SITES_SCHEMA
        if vague_sites(new_state):  # D-217
            offered[LEARNED] = LEARNED_SCHEMA
        torn = map_lines(new_state)
        if torn or SITES in offered:  # a map told of this turn may come with a piece (D-257)
            offered[MAP_PIECES] = MAP_PIECES_SCHEMA
        if torn:
            last = extractor_messages[-1]
            content = last["content"] + "\n\nTreasure maps in pieces now:\n" + torn
            extractor_messages[-1] = {**last, "content": content}
        if picked:  # lore the narrator saw may change for good (#43, D-173)
            offered[LORE_CHANGES] = LORE_CHANGE_SCHEMA
            last = extractor_messages[-1]
            given = lore_brief(picked, "Lore entries given this turn, as they stand now:")
            content = last["content"] + self.prompts.lore_change + "\n" + given
            extractor_messages[-1] = {**last, "content": content}
        # The tool schema is the same every turn so the cached prompt holds (D-150); the
        # message says which optional fields are open, and code drops the rest.
        last = extractor_messages[-1]
        extractor_messages[-1] = {**last, "content": last["content"] + _open_fields(offered)}
        schema = EXTRACTOR_TOOL
        extraction = self._call("extractor", extractor_messages, calls, json_schema=schema)
        extracted: list[StateDelta] = laid
        past_goals: list[StateDelta] = []  # a group's replaced goals (D-080)
        output = _only_offered(_extractor_output(extraction.text, dropped), offered)
        facts_saved = 0
        proposals = _proposals(output, dropped)
        # Overused names become rarer, in the record and the narration alike (#232).
        extractor_narration = narration  # what the extractor quoted from (D-084)
        narration = rarer_names(proposals, narration, new_state, self.names, dice)
        parsed = [(proposal, *_parse_delta(proposal)) for proposal in proposals]
        pcs = new_state.pcs(self.player_id)
        # A character who can't act changes nothing in the scene (6b below).
        blocked = self.ruleset.cannot_act(
            action or Action(FREEFORM, acting), (acting_state or state).to_json()
        )
        # Someone who arrives this turn may join a faction in the same turn (D-059), but only
        # if the scene report will apply and doesn't also say they left.
        reported = output.get("scene") if isinstance(output, dict) else None
        arriving: list[str] = []
        if blocked is None and isinstance(reported, dict):
            came, gone = reported.get("arrived"), reported.get("left")
            gone = gone if isinstance(gone, list) else []
            if isinstance(came, list):
                arriving = [a for a in came if isinstance(a, str) and a not in gone]
        for proposal, delta, reason in _parents_first(parsed, new_state):
            if delta is not None and (
                reason := check_extracted(delta, new_state, pcs, player_input, arriving, narration)
            ):
                delta = None
            elif delta is not None:
                # The player founds a faction (D-059), or the story names a group (D-080).
                delta = short_description(founded(delta, acting), new_state)
                if old := goal_history(delta, new_state, turn):
                    past_goals.append(old)
            if delta is not None:
                try:
                    new_state, delta = _apply_extracted(self.ruleset, new_state, delta, dropped)
                except DeltaError as exc:
                    reason = str(exc)
                else:
                    committed_delta = _committed_delta(new_state, delta)
                    extracted.append(committed_delta)
                    facts_saved += (
                        1 if delta.path else len(delta.value.keys() & committed_delta.value.keys())
                    )
                    continue
            log.warning("turn %d: dropped extracted delta %r: %s", turn, proposal, reason)
            dropped.append(DroppedDelta(proposal, reason or "invalid"))

        # Where the party stood so far this turn goes on the trail before the extractor's
        # move is checked against it (D-184).
        if self.waypoints or self.sites:
            walked = trail_deltas(new_state, start.scene.location, *ruled_arrivals)
            new_state = _apply_scene(self.ruleset, new_state, walked, turn, extracted, dropped)
        # Who was here before anyone left: a job can be offered by someone who then goes.
        was_here = list(new_state.scene.present)
        # 6b. Scene changes, after new entities exist; each is validated like any delta. A
        # character who can't act (at 0 HP) changes nothing in the scene.
        report = _scene_report(output.get("scene") if isinstance(output, dict) else None, dropped)
        if blocked is not None:
            report = None
        # Where the rules left the party (a journey's arrival, #560): the extractor's move and
        # who comes along are measured from there, so code's travellers stay with the party.
        ruled = replace(start.scene, location=rules_location)
        if report is not None:
            new_state = self._scene_changes(
                *(start, ruled, new_state, report, output, state.pcs(self.player_id)),
                *(cast, told, stopped, unseen, turn, extracted, dropped),
            )
        # Who was told to wait, go home or come along, held to it after every report (D-282).
        heard = {*start.scene.present, *was_here}
        orders, bad_orders = order_deltas(
            output,
            new_state,
            heard,
            start.scene.location,
            player_input,
            journeyed((*presses, resolution, *parts)),
        )
        dropped += [DroppedDelta(row, reason) for row, reason in bad_orders]
        new_state = _apply_scene(self.ruleset, new_state, orders, turn, extracted, dropped)
        called = called_deltas(self.ruleset, new_state, orders, output)
        new_state = _apply_scene(self.ruleset, new_state, called, turn, extracted, dropped)
        kept = held_deltas(new_state)
        new_state = _apply_scene(self.ruleset, new_state, kept, turn, extracted, dropped)
        # The foes the setting keeps where the party now is, in the scene the first time
        # too (D-180), before code records where everyone present is (6c).
        fresh = [e for e in new_state.entities if e not in start.entities]
        # The way there took its time, before code looks who is there at that hour (D-335).
        gone_on = walk_deltas(
            walk_time(self.ruleset, new_state, ruled.location, new_state.scene.location)
        )
        new_state = _apply_scene(self.ruleset, new_state, gone_on, turn, extracted, dropped)
        waiting = place_foe_deltas(new_state, self.place_foes, fresh, self._dark(new_state))
        new_state = _apply_scene(self.ruleset, new_state, waiting, turn, extracted, dropped)
        # A fight the party walked away from is over, on this same turn (D-304).
        moved = new_state.scene.location != start.scene.location
        if new_state.fight and moved and isinstance(self.ruleset, FightLeaving):
            if (gone := self.ruleset.fight_left(new_state.to_json())) is not None:
                new_state = _apply_scene(
                    self.ruleset, new_state, gone.deltas, turn, extracted, dropped
                )
                stay = watch_leaves(new_state)  # the watch doesn't follow them (D-279)
                new_state = _apply_scene(self.ruleset, new_state, stay, turn, extracted, dropped)
        # Where the party now stands, on the trail too (D-184).
        if self.waypoints or self.sites:
            walked = trail_deltas(new_state)
            new_state = _apply_scene(self.ruleset, new_state, walked, turn, extracted, dropped)
        # 6b' and 6c. Deaths outside a fight, and where everyone was last seen.
        seen_here = list(dict.fromkeys([*start.scene.present, *was_here]))
        new_state, belonged = self._deaths_and_places(
            output, new_state, seen_here, turn, extracted, dropped
        )
        # A place the narration just moved the party to lays out its treasure now (D-134),
        # so it is there before the items below and in the next turn's brief.
        drawn = draw_deltas(new_state, self.ruleset, dice)
        new_state = _apply_scene(self.ruleset, new_state, drawn, turn, extracted, dropped)
        # 6c'. Who now knows the player, and who was told a secret (D-070).
        # How they feel about the player, priced by code (D-067).
        pcs = new_state.pcs(self.player_id)
        # A hidden piece is taken only where code put it (D-127); then it is an ordinary item.
        output, claims, bad_pieces = piece_rows(
            output, new_state, self.goal, pcs, start.scene.location
        )
        dropped += [DroppedDelta(row, reason) for row, reason in bad_pieces]
        learned, bad = knowledge_deltas(output, new_state, pcs)
        # Places told of for a job or a rumor, put on the map by code (D-217), so a job
        # below may lead to one.
        atlas = None if self._under_way(new_state) else self.atlas
        made, bad_sites = site_deltas(output, new_state, atlas, dice)
        dropped += [DroppedDelta(row, reason) for row, reason in bad_sites]
        new_state = _apply_scene(self.ruleset, new_state, made, turn, extracted, dropped)
        # Map pieces first (D-257): on the way the map is off, but a piece still counts.
        pieces, bad_pieces = piece_deltas(output, new_state, self.atlas, extractor_narration, dice)
        dropped += [DroppedDelta(row, reason) for row, reason in bad_pieces]
        new_state = _apply_scene(self.ruleset, new_state, pieces, turn, extracted, dropped)
        # A vague lead's spot told, or a made site reached (D-217).
        sharpened, bad_spots = learned_deltas(output, new_state, atlas, extractor_narration)
        dropped += [DroppedDelta(row, reason) for row, reason in bad_spots]
        new_state = _apply_scene(self.ruleset, new_state, sharpened, turn, extracted, dropped)
        told_of = told_deltas(new_state, narration)  # prep's sites, now on the map (D-303)
        new_state = _apply_scene(self.ruleset, new_state, told_of, turn, extracted, dropped)
        # Jobs people offer, accepted only in the player's own words (D-064). The giver's
        # standing counts as this turn's report leaves it, a first meeting too (D-219).
        felt_now = apply_deltas(new_state, relation_deltas(output, new_state, pcs)[0])
        work, bad_jobs = job_deltas(output, felt_now, pcs, player_input, was_here)
        # Promises both ways; a finished job's reward becomes one (D-079).
        done = [d.target for d in work if d.path == "status" and d.value == "done"]
        vows, broke, bad_vows = promise_deltas(
            output,
            new_state,
            pcs,
            player_input,
            narration,
            dice,
            turn,
            done_jobs=done,
            was_here=was_here,
        )
        acted = with_acts(output, broke)
        felt, bad_acts, counted = priced_acts(acted, new_state, pcs)
        # Big acts stay with them as memories, and one may be repaid once (D-273).
        settled, bad_paid = repaid_deltas(output, new_state, owed, extractor_narration)
        hero = acting if len(pcs) > 1 else None
        deeds, bad_deeds = memory_deltas(counted, apply_deltas(new_state, settled), turn, hero)
        bad_acts += [*bad_paid, *bad_deeds]
        # A group's standing moves with acts on it or its members (D-080).
        standing = group_deltas(acted, new_state, belonged, start)
        # Companions join by agreement and walk the reaction ladder (D-067).
        bonds, bad_bonds = companion_deltas(output, apply_deltas(new_state, felt), pcs)
        # What the beaten had on them, named before anyone takes it (D-291).
        own, bad_own = keepsake_deltas(output, new_state, self.ruleset)
        # Ships that hunted the party and gave up on it in the story (D-298).
        freed, bad_freed = let_go_deltas(output, new_state, self.ruleset)
        dropped += [DroppedDelta(row, reason) for row, reason in [*bad_own, *bad_freed]]
        new_state = _apply_scene(self.ruleset, new_state, [*own, *freed], turn, extracted, dropped)
        # Items change hands only through code (D-055, issue #271).
        units = self.ruleset.coin_units() if isinstance(self.ruleset, Coins) else None
        spent = spent_by_rules(start, new_state, self._gear(start), self._gear(new_state))
        earned = earned_by_rules(start, new_state, units, works_coins)  # nor paid twice
        taken = {eid: {u: -n for u, n in m.items()} for eid, m in works_coins.items()}
        for eid, paid in earned_by_rules(new_state, start, units, taken).items():  # they took
            spent.setdefault(eid, {}).update(paid)
        paid_in = {  # by worth, in whatever coin it is told
            eid: sum(n * (units or {}).get(u, 0) for u, n in m.items()) for eid, m in taken.items()
        }
        got = got_by_rules(start, new_state, self._gear(start), self._gear(new_state))
        beaten, gear = self._beaten(new_state), self._gear(new_state)
        # Here at the start of the turn: died since, or left behind as the party moved on.
        bodies = [e for e in was_here if e not in new_state.scene.present]
        special = used_up(new_state, self.ruleset)
        seen = new_state  # where finds lay before items moved, for naming them below
        limits = [r.details["pays_most"] for r in done_now if "pays_most" in r.details]
        hands: list[Move] = []  # each thing that changed hands, in order (D-380)
        moved, bad_items = item_deltas(
            *(output, new_state, pcs, units, spent, earned),
            *(beaten, gear, bodies, special, got, sum(limits) if limits else None, paid_in, hands),
        )
        unseen += [why for why in told_refusals(bad_items) if why not in stopped]
        found = found_delta(new_state, claims, bad_items)  # only pieces the party got
        new_state = _apply_scene(self.ruleset, new_state, found, turn, extracted, dropped)
        # Places remember the player's crimes, and who knows about them (D-083).
        clock = self.ruleset.clock_units()
        today = new_state.clock // clock[-1].size if clock else None
        wrongs, bad_crimes = crime_deltas(output, new_state, pcs, today)
        # Things set for a later time on the clock (D-084).
        dates, bad_dates = appointment_deltas(
            output, new_state, self.ruleset.clock_units(), extractor_narration
        )
        # What people believe after the player lied to them (D-088).
        lies, bad_lies = belief_deltas(output, acted, new_state, pcs, turn)
        bad += [*bad_acts, *bad_bonds, *bad_items, *bad_jobs, *bad_vows, *bad_crimes, *bad_dates]
        # A want that came true or became impossible gets a new one (D-089).
        hopes, bad_hopes = want_deltas(output, new_state, pcs, turn)
        # How one PC's acts toward another move their bond, priced like an NPC's (D-104).
        ties, bad_ties = bond_deltas(output, new_state, pcs, turn)
        # Rumors told and the next ones opened, kept by code (D-127).
        heard, bad_rumors = rumor_deltas(
            output, new_state, self.rumors, pcs, was_here, ruled.location
        )
        bad += [*bad_lies, *bad_hopes, *bad_ties, *bad_rumors]
        dropped += [DroppedDelta(row, reason) for row, reason in bad]
        new_state = _apply_scene(
            self.ruleset,
            new_state,
            [
                *learned,
                *felt,
                *settled,
                *deeds,
                *standing,
                *bonds,
                *moved,
                *work,
                *vows,
                *wrongs,
                *dates,
                *lies,
                *hopes,
                *ties,
                *bond_marks,
                *past_goals,
                *heard,
            ],
            turn,
            extracted,
            dropped,
        )
        # An order taken now is where the captain's ship may sail from now on (D-382).
        bound = bound_deltas(new_state)
        new_state = _apply_scene(self.ruleset, new_state, bound, turn, extracted, dropped)
        # The player's answer to the law, after this turn's coins and crimes (D-143).
        coins = self.ruleset.coin_units() if isinstance(self.ruleset, Coins) else {}
        fined, bad_law = law_deltas(
            output, new_state, self.ruleset, self.ruleset.clock_units(), coins, pcs, law_at
        )
        dropped += [DroppedDelta(row, reason) for row, reason in bad_law]
        new_state = _apply_scene(self.ruleset, new_state, fined, turn, extracted, dropped)
        # Plan moves shown and news heard (D-144).
        seen_plan, bad_plan = plan_deltas(output, new_state, plan_offer)
        dropped += [DroppedDelta(row, reason) for row, reason in bad_plan]
        new_state = _apply_scene(self.ruleset, new_state, seen_plan, turn, extracted, dropped)
        told, bad_told = secret_deltas(
            output, new_state, [x.id for x in secret_offer], extractor_narration
        )
        dropped += [DroppedDelta(row, reason) for row, reason in bad_told]
        new_state = _apply_scene(self.ruleset, new_state, told, turn, extracted, dropped)
        # Lore changed for good, on its own after the rest so the campaign record is current.
        lore_set, bad_lore = lore_change_deltas(output, picked, new_state, turn)
        dropped += [DroppedDelta(row, reason) for row, reason in bad_lore]
        new_state = _apply_scene(self.ruleset, new_state, lore_set, turn, extracted, dropped)
        # The scene's record of habits that pull it off the player (D-148).
        focused, bad_focus = focus_deltas(
            output, state, new_state, pcs, player_input, extractor_narration
        )
        dropped += [DroppedDelta(row, reason) for row, reason in bad_focus]
        new_state = _apply_scene(self.ruleset, new_state, focused, turn, extracted, dropped)
        spoke = voices_deltas(new_state, extractor_narration, turn if small_moment else None)
        new_state = _apply_scene(self.ruleset, new_state, spoke, turn, extracted, dropped)
        # What the narration put in the party's way, kept where the turn ended (D-192).
        # Never for a character who can't act, nor when a handover was refused.
        met_now = claimed_deltas(intent_data, new_state, bool(bad_items) or blocked is not None)
        new_state = _apply_scene(self.ruleset, new_state, met_now, turn, extracted, dropped)
        barred_now, bad_barred = barrier_deltas(output, new_state, pcs)
        dropped += [DroppedDelta(row, reason) for row, reason in bad_barred]
        new_state = _apply_scene(self.ruleset, new_state, barred_now, turn, extracted, dropped)
        new_state = _apply_scene(
            self.ruleset, new_state, gone_deltas(new_state), turn, extracted, dropped
        )
        # The stall count, back to nothing when the party moved (D-193).
        stalled = stall_deltas(state, new_state, stall_count)
        new_state = _apply_scene(self.ruleset, new_state, stalled, turn, extracted, dropped)
        if ask_about is not None:
            asked_now = asked_deltas(new_state, turn, ask_about, narration)
            new_state = _apply_scene(self.ruleset, new_state, asked_now, turn, extracted, dropped)
        # People sent off on errands, and held people freed (D-149); away means not here.
        sent, bad_sent = errand_deltas(
            output,
            new_state,
            self.ruleset,
            self.ruleset.clock_units(),
            pcs,
            player_input,
            extractor_narration,
            was_here,
        )
        dropped += [DroppedDelta(row, reason) for row, reason in bad_sent]
        new_state = _apply_scene(self.ruleset, new_state, sent, turn, extracted, dropped)
        kept_away = away_deltas(new_state)
        new_state = _apply_scene(self.ruleset, new_state, kept_away, turn, extracted, dropped)
        if met:  # no book encounter twice (D-206)
            marked = [encounter_mark(new_state, met)]
            new_state = _apply_scene(self.ruleset, new_state, marked, turn, extracted, dropped)
        if omen is not None:  # no second omen today (D-128)
            marked = [omen_mark(new_state, self.ruleset.clock_units())]
            new_state = _apply_scene(self.ruleset, new_state, marked, turn, extracted, dropped)
        # Appointments the brief showed as passed are missed now, unless closed above.
        missed = missed_deltas(new_state)
        new_state = _apply_scene(self.ruleset, new_state, missed, turn, extracted, dropped)

        # Special finds named by the narration, once, after the items moved (D-134).
        named, bad_named = named_deltas(output, new_state, pcs, self.ruleset, seen)
        dropped += [DroppedDelta(row, reason) for row, reason in bad_named]
        new_state = _apply_scene(self.ruleset, new_state, named, turn, extracted, dropped)

        laden, bad_cargo = cargo_deltas(output, new_state, self.ruleset)  # D-264
        dropped += [DroppedDelta(row, reason) for row, reason in bad_cargo]
        new_state = _apply_scene(self.ruleset, new_state, laden, turn, extracted, dropped)

        # What places say about the player, after this turn's crimes are saved (D-090).
        said, bad_said = talk_deltas(output, new_state)
        dropped += [DroppedDelta(row, reason) for row, reason in bad_said]
        new_state = _apply_scene(self.ruleset, new_state, said, turn, extracted, dropped)

        # 6d. People sheets (D-068): step 1 for the newly named, step 2 for those met again.
        new_state = self._people(state, new_state, narration, dice, calls, extracted, dropped)
        # 6e. The hidden intent of new promises, now that new people have a personality.
        intents = intent_deltas(new_state, dice)
        new_state = _apply_scene(self.ruleset, new_state, intents, turn, extracted, dropped)
        # 6f. The story so far, rewritten every few turns (D-085).
        if self.providers.summary is not None and story_due(turn, len(untold)):
            self._story(story, story_turn, turn, narration, calls)

        # 6f'. Time that passed since, as on a walk: what the hour ends or renews (D-341).
        if new_state.clock > upkept:
            new_state, resolution = self._catch_up(new_state, resolution, dice, extracted)

        # 6g. Groups' standing from deeds code keeps (#766), then the record of what
        # changed, from what code applied this turn (D-195).
        new_state = self._record_changes(
            start,
            new_state,
            (*presses, resolution, *parts),
            clock_units,
            turn,
            extracted,
            dropped,
        )

        # What those who were there went through with the heroes, if it was big (D-375).
        fact, outcomes = fact_in(output, extracted), (*presses, resolution, *parts)
        lived = shared_deltas(start, told_scene, new_state, pcs, fact, outcomes)
        new_state = _apply_scene(self.ruleset, new_state, lived, turn, extracted, dropped)
        # Where the things that changed hands came from (D-380).
        traced = past_deltas(self.ruleset, state, new_state, pcs, hands, fact)
        new_state = _apply_scene(self.ruleset, new_state, traced, turn, extracted, dropped)

        # 7. Persist: entities from the validated state only, then the event
        event = Event(
            turn=turn,
            seed=seed,
            player_input=player_input,
            action=action,
            resolution=resolution,
            narration=narration,
            rolls=list(dice.log),
            llm_calls=calls,
            extracted=extracted,
            refused=[
                *undone_line(output, extractor_narration, self.prompts.undone),
                *(line for r in unseen if (line := _readable(r, new_state))),
            ],
        )
        return self._saved(
            state,
            new_state,
            event,
            dropped,
            intent_error=intent_error,
            narrator_input=narrator_input,
            resolution_failed=resolution_failed,
            facts_saved=facts_saved,
            action_rolls=action_rolls,
            refusal=refusal,
        )

    def _saved(
        self,
        before: GameState,
        state: GameState,
        event: Event,
        dropped: list[DroppedDelta],
        *,
        narrator_input: NarratorInput | None = None,
        **result: Any,
    ) -> TurnResult:
        """Step 7: save the turn in one transaction, and its result."""
        usage = _total_usage(event.llm_calls)
        self.memory.save_turn(
            event,
            _changed_entities(before, state),
            tokens=usage.total_tokens,
            cost=usage.cost_usd,
            narrator_input=narrator_input,
        )
        pre_rolls = event.resolution.details.get("pre_rolls", 0) if event.resolution else 0
        return TurnResult(
            state,
            event,
            usage,
            dropped,
            narrator_input=narrator_input,
            pre_rolls=pre_rolls,
            **result,
        )

    def answer(self, state: GameState, question: str, shown: Shown) -> str:
        """The GM's answer to a question asked outside the story (D-223): from what the
        character could know, by the cheap model. Not a turn: no dice, no clock, nothing
        saved. ``shown`` filters a sheet to what the player sees."""
        pcs = state.pcs(self.player_id)
        units = self.ruleset.coin_units() if isinstance(self.ruleset, Coins) else None
        slots = question_slots(
            state,
            pcs,
            question,
            shown=shown,
            carried=items_brief(state, pcs, None, units, self._gear(state)),
            map_text=map_brief(state, self.atlas, self.prompts.map, question),
            story=story_and_turn(self.memory, state.turn)[0] if self.providers.summary else "",
            recent=self.memory.recent_events(RECENT_ASKED)[::-1],
        )
        completion = self.providers.intent.complete(self.prompts.question.render(**slots))
        return " ".join(completion.text.split())

    def _people(
        self,
        before: GameState,
        state: GameState,
        narration: str,
        dice: Dice,
        calls: list[LLMCall],
        extracted: list[StateDelta],
        dropped: list[DroppedDelta],
    ) -> GameState:
        """Write people sheets, at most ``SHEETS_PER_TURN`` a turn. A sheet that fails the
        checks is dropped whole; the person gets another try the next time they're due, up to
        ``MAX_SHEET_TRIES`` refused sheets for each step."""
        if self.providers.sheet is None:
            return state
        pcs = state.pcs(self.player_id)
        first = need_sheet(state, pcs)
        # Step 2 is also due when a relationship moves a step or someone joins (D-068).
        mattered = [
            eid
            for eid in state.scene.present
            if eid in before.entities
            and (
                # a first relationship record is no step moved (issue #534)
                _felt(before, eid) not in (None, _felt(state, eid))
                or (bond(state, eid) is not None and bond(before, eid) is None)
            )
        ]
        jobs = [(eid, True) for eid in first]
        jobs += [
            (eid, False) for eid in need_more(before, state, pcs, mattered) if eid not in first
        ]
        for eid, new in jobs[:SHEETS_PER_TURN]:
            if new:
                seed: JSON = {"personality": asdict(pick_personality(dice, self.personalities))}
                if isinstance(self.ruleset, PeopleSeeds):
                    seed.update(self.ruleset.person_seed(dice, local_kin(state, eid)))
                messages = self.prompts.sheet.render(**sheet_slots(state, eid, seed, narration))
            else:
                messages = self.prompts.sheet_more.render(**more_slots(state, eid, narration))
            picks = (
                self.ruleset.person_stats_schema()
                if new and isinstance(self.ruleset, PersonStats)
                else None
            )
            schema = sheet_schema(picks) if new else MORE_SCHEMA
            text = self._call("sheet", messages, calls, json_schema=schema).text
            data = _intent_data(text)
            check = check_sheet if new else check_more
            if reason := check(data, state, eid):
                log.warning("turn %d: dropped sheet for %r: %s", state.turn, eid, reason)
                dropped.append(DroppedDelta({"sheet": eid, "output": text}, reason))
                # count it, so a sheet that keeps failing stops costing a call
                key = SHEET_TRIES if new else MORE_TRIES
                tries = state.entities[eid].attrs.get(key, 0) + 1
                count = [StateDelta("set", eid, key, tries)]
                state = _apply_scene(self.ruleset, state, count, state.turn, extracted, dropped)
                continue
            old = state.entities[eid].attrs.get(SHEET, {})
            deltas = (
                sheet_deltas(
                    eid, data, seed, state.turn, state.entities[eid].attrs.get("description")
                )
                if new
                else more_deltas(eid, old, data, state.entities[eid].attrs.get("description"))
            )
            if picks is not None and isinstance(self.ruleset, PersonStats):
                stats, why = self.ruleset.person_stats(data.get(STATS))
                if why:  # the sheet stays; only the stats are dropped
                    dropped.append(DroppedDelta({STATS: eid, "output": data.get(STATS)}, why))
                deltas += stats_deltas(eid, stats, state.entities[eid].attrs)
            state = _apply_scene(self.ruleset, state, deltas, state.turn, extracted, dropped)
        return state

    def _plans_go_on(self, state: GameState, units: tuple[ClockUnit, ...]) -> list[StateDelta]:
        return plan_upkeep(state, plans_of(state, self.hidden_plan), units, self._ending)

    def _ending(self, state: GameState) -> list[StateDelta]:
        return ending_deltas(state, self.hidden_plan, self.endings)

    def _prep(
        self,
        state: GameState,
        turn: int,
        dice: Dice,
        calls: list[LLMCall],
        laid: list[StateDelta],
        dropped: list[DroppedDelta],
    ) -> GameState:
        """Write the next adventure and keep what code accepts of it (D-195). A failed call
        is logged with no text, so a replay fails the same way. Where the party's region
        has a new-place table (D-167), a new site is written from its roll (#784)."""
        assert self.providers.prep is not None
        pcs = state.pcs(self.player_id)
        now = plan_day(state, self.ruleset.clock_units())
        story = story_and_turn(self.memory, turn - 1)[0]  # the last saved turn
        table = region_table(state, self.new_places)
        roll = roll_table(table, self.tables, dice, "new site") if table is not None else ""
        slots = prep_slots(state, self.hidden_plan, pcs, now, story, roll)
        # What the player chose lately, as a weight for the next adventure (#869).
        slots["play_mix"] = play_mix(self.memory.recent_events(MIX_TURNS)) or "(too early to tell)"
        messages = self.prompts.prep.render(**slots)
        kinds = kinds_with(self.adventure_kinds)
        try:
            schema = prep_schema(kinds)
            completion = self.providers.prep.complete(messages, json_schema=schema)
            text, u = completion.text, completion.usage
        except Exception as exc:
            log.warning("turn %d: the next adventure was not written: %s", turn, exc)
            text, u = "", Usage(0, 0, 0.0)
        calls.append(LLMCall(PREP, text, u.input_tokens, u.output_tokens, u.cost_usd))
        deltas, bad = prep_deltas(parse_prep(text), state, self.hidden_plan, pcs, now, turn, kinds)
        dropped += [DroppedDelta(row, reason) for row, reason in bad]
        deltas = prep_spots(deltas, state, self.atlas, dice)
        return _apply_scene(self.ruleset, state, deltas, turn, laid, dropped)

    def _bargains(self, state: GameState) -> tuple[bool, list[str]]:
        """For business with a port's officials: whether the party has a ship, and who here
        can't resist being handed over."""
        now, pcs = state.to_json(), state.pcs(self.player_id)
        ship = isinstance(self.ruleset, Reckoned) and self.ruleset.reckoned(now)[0] > 0
        helpless = [
            c
            for c in state.scene.present
            if c not in pcs and self.ruleset.cannot_act(Action("wait", c), now) is not None
        ]
        return ship, helpless

    def _captains(
        self,
        state: GameState,
        turn: int,
        dice: Dice,
        calls: list[LLMCall],
        laid: list[StateDelta],
        dropped: list[DroppedDelta],
    ) -> GameState:
        """New captains when many are missing, or else what they did in the days that passed: at
        most one call a turn, both by the game master (D-371, D-372). A failed call is logged
        with no text, and the next day tries again."""
        day, pcs = plan_day(state, self.ruleset.clock_units()), state.pcs(self.player_id)
        ships = vessel_deltas(state, self.ruleset, day, self.prompts.captains)  # D-374
        state = _apply_scene(self.ruleset, state, ships, turn, laid, dropped)
        kept = crown_upkeep(state, day)  # letters that ended and heads to claim (D-376)
        state = _apply_scene(self.ruleset, state, kept, turn, laid, dropped)
        begun, wanted = start_deltas(state, day)
        deltas: list[StateDelta] = []
        bad: list[tuple[object, str]] = []
        if self.providers.prep is None:
            pass
        elif wanted:
            state = _apply_scene(self.ruleset, state, begun, turn, laid, dropped)
            slots = captain_slots(state, story_and_turn(self.memory, turn - 1)[0])
            text = self._prep_text(self.prompts.captain, slots, CAPTAIN_SCHEMA, turn, calls)
            deltas, bad = risen_deltas(text, state, day, dice)
        elif (days := days_due(state, day)) is not None:
            party = party_weight(state, self.ruleset, pcs)
            size = self.ruleset.clock_units()[-1].size
            story = story_and_turn(self.memory, turn - 1)[0]
            mix = play_mix(self.memory.recent_events(MIX_TURNS))
            sea = isinstance(self.ruleset, CaptainShips)
            sea = sea and helm_of(self.ruleset, state, self.atlas) is not None
            slots = development_slots(state, day, days, pcs, party, size, story, mix, sea)
            template = self.prompts.developments
            text = self._prep_text(template, slots, DEVELOPMENTS_SCHEMA, turn, calls)
            deltas, bad = development_deltas(text, state, day, days, pcs, sea, self.prompts.crowns)
        else:
            deltas = begun
        dropped += [DroppedDelta(row, why) for row, why in bad]
        state = _apply_scene(self.ruleset, state, deltas, turn, laid, dropped)
        in_port = in_port_deltas(state)  # somebody new to meet (D-371)
        return _apply_scene(self.ruleset, state, in_port, turn, laid, dropped)

    def _prep_text(
        self,
        template: PromptTemplate,
        slots: Mapping[str, str],
        schema: JSON,
        turn: int,
        calls: list[LLMCall],
    ) -> str:
        """What the prep model answers, logged; empty when the call failed."""
        assert self.providers.prep is not None
        try:
            completion = self.providers.prep.complete(template.render(**slots), json_schema=schema)
            text, u = completion.text, completion.usage
        except Exception as exc:
            log.warning("turn %d: nothing was written about the captains: %s", turn, exc)
            text, u = "", Usage(0, 0, 0.0)
        calls.append(LLMCall(CAPTAINS, text, u.input_tokens, u.output_tokens, u.cost_usd))
        return text

    def _story(
        self, story: str, since: int, turn: int, narration: str, calls: list[LLMCall]
    ) -> None:
        """Log a new story so far, capped by code, as a ``summary`` call (D-085). A failed
        call keeps the old one: the turn is worth more than its summary."""
        assert self.providers.summary is not None
        limit = min(turn - since - 1, 3 * STORY_EVERY)
        earlier = [e for e in self.memory.recent_events(limit)[::-1] if was_told(e)]
        messages = self.prompts.summary.render(
            story=story or "(none yet)", turns=story_turns(earlier, turn, narration)
        )
        try:
            completion = self.providers.summary.complete(messages)
        except Exception as exc:
            log.warning("turn %d: story so far not rewritten: %s", turn, exc)
            return
        u = completion.usage
        text = capped(completion.text)
        calls.append(LLMCall(SUMMARY, text, u.input_tokens, u.output_tokens, u.cost_usd))

    def _upkeep(
        self, state: GameState, resolution: Resolution | None, dice: Dice, turn: int
    ) -> tuple[GameState, Resolution | None]:
        """Apply what the ruleset runs every turn, and add its facts to the turn's resolution."""
        extra = self.ruleset.upkeep(state.to_json(), dice)
        if extra is None:
            return state, resolution
        state, committed = self._apply_resolution(state, extra.deltas, turn)
        if resolution is None:
            return state, Resolution(True, "", committed, extra.details)
        merged = {**resolution.details, **extra.details}
        notes = [*resolution.details.get("notes", ()), *extra.details.get("notes", ())]
        if notes:  # the action's notes and upkeep's both reach the narrator
            merged["notes"] = notes
        return state, replace(resolution, deltas=[*resolution.deltas, *committed], details=merged)

    def _catch_up(
        self,
        state: GameState,
        resolution: Resolution | None,
        dice: Dice,
        extracted: list[StateDelta],
    ) -> tuple[GameState, Resolution | None]:
        """Let the rules catch up with a clock that moved after the upkeep, so the player's
        next action meets the hour as it is. The narrator tells it on the next turn."""
        if not isinstance(self.ruleset, CatchesUp):
            return state, resolution
        done = self.ruleset.catch_up(state.to_json(), dice)
        if done is None:
            return state, resolution
        state, committed = self._apply_resolution(state, done.deltas, state.turn)
        extracted += committed
        if notes := done.details.get("notes"):
            resolution = resolution or Resolution(True, "")
            details = {**resolution.details, HOUR_BROUGHT: notes}
            resolution = replace(resolution, details=details)
        return state, resolution

    def _apply_results(
        self,
        state: GameState,
        resolution: Resolution | None,
        also: Sequence[tuple[Action, Resolution]],
        turn: int,
        dropped: list[DroppedDelta],
    ) -> tuple[GameState, Resolution | None, list[Resolution]]:
        """Step 3: a copy of ``state`` for turn ``turn`` with the lead's resolution, then the
        others' (issue 164), applied in order. Returns it, the lead's resolution carrying
        every committed delta in that order, so a reopened campaign restores them, and the
        others' resolutions with their own. A shut way goes on ``dropped``."""
        new_state = state.copy()
        new_state.turn = turn
        for part in (resolution, *(extra for _, extra in also)):
            if part is not None and (shut := part.details.get("shut")):
                dropped.append(DroppedDelta({"location": shut["location"]}, shut["reason"]))
        if resolution is not None:
            new_state, committed = self._apply_resolution(new_state, resolution.deltas, turn)
            resolution = replace(resolution, deltas=committed)
        parts: list[Resolution] = []
        for _, extra in also:
            new_state, committed = self._apply_resolution(new_state, extra.deltas, turn)
            parts.append(replace(extra, deltas=committed))
        if resolution is not None and parts:
            deltas = [*resolution.deltas, *(d for part in parts for d in part.deltas)]
            # The rest of the round sees what the others did too (D-271).
            details = {**resolution.details, "also": _also_rows(also, parts)}
            resolution = replace(resolution, deltas=deltas, details=details)
        return new_state, resolution, parts

    def _asked_rolls(
        self,
        intent: object,
        before: GameState,
        state: GameState,
        action: Action | None,
        resolution: Resolution | None,
        turn: int,
        dice: Dice,
        laid: list[StateDelta],
        dropped: list[DroppedDelta],
    ) -> tuple[GameState, str, str | None, bool, list[str]]:
        """Steps 3d to 3e': what the GM asked for in the intent call, rolled by code: an
        omen, a new place and a table. ``before`` is the state the turn began with. Returns
        the state, what the narrator is told, the omen, whether a place or a table was
        rolled, and the tells of traps among treasure a table gave."""
        text, omen, asked, tells = "", None, False, []
        if not isinstance(intent, dict):
            return state, text, omen, asked, tells
        # An omen, at most once a game day (D-128).
        if isinstance(intent.get("omen"), dict):
            if omen_open(before, self.omens, self.goal, self.ruleset.clock_units()):
                omen = roll_row(self.omens, dice, "omen")
                text += "\n" + Template(self.prompts.omen).safe_substitute(text=omen)
            else:
                log.warning("turn %d: refused an omen: none is due today", turn)
        # A new place, rolled on the region's table (D-167). The narrator names and writes
        # it from the roll; the extractor saves it as any place. A failed roll for the
        # action means the party doesn't get there this turn.
        if isinstance(intent.get("new_place"), dict):
            if resolution is not None and not resolution.success:
                log.info("turn %d: no new place: the action failed", turn)
            elif (table := region_table(before, self.new_places)) is not None:
                asked, row = True, roll_table(table, self.tables, dice, "new place")
                text += "\n" + Template(self.prompts.new_place).safe_substitute(text=row)
            else:
                log.warning("turn %d: refused a new place: no table here", turn)
        # A table; treasure it gives lies here (D-186).
        if "table" in intent:
            # Only the action's own roll counts: a freeform turn, or upkeep the pipeline
            # adds, succeeds at nothing.
            rolled = action is not None and action.kind != FREEFORM
            success = resolution.success if resolution is not None and rolled else None
            found = roll_asked(
                intent["table"], asked_here(before, self.asks), self.tables, success, dice
            )
            if found is None:
                log.info("turn %d: no table roll for %r", turn, intent["table"])
            else:
                asked, (row, cards), here = True, found, state.scene.location
                if cards and here in state.entities:
                    lies = [StateDelta("set", here, TREASURE, cards)]
                    state = _apply_scene(self.ruleset, state, lies, turn, laid, dropped)
                    drawn = draw_deltas(state, self.ruleset, dice)
                    state = _apply_scene(self.ruleset, state, drawn, turn, laid, dropped)
                    # A trap among the cards shows its tell first, as on a first visit (D-196).
                    told, tells = tell_deltas(state, state.pcs(self.player_id))
                    state = _apply_scene(self.ruleset, state, told, turn, laid, dropped)
                name = str(intent["table"]).replace("_", " ")
                text += "\n" + Template(self.prompts.asked).safe_substitute(name=name, text=row)
        return state, text, omen, asked, tells

    def _scene_changes(
        self,
        start: GameState,
        ruled: Scene,
        state: GameState,
        report: SceneReport,
        output: object,
        pcs: Sequence[str],
        cast: Sequence[StateDelta],
        told: set[str],
        stopped: Sequence[str],
        unseen: list[str],
        turn: int,
        extracted: list[StateDelta],
        dropped: list[DroppedDelta],
    ) -> GameState:
        """Step 6b: the extractor's report of who came, left and moved on, checked against
        ``start`` and ``ruled``, the scene as the rules left it. ``cast`` and ``told`` are who
        code made before the telling. A refused move that wasn't ``stopped`` before the
        narration goes on ``unseen``."""
        # The move goes first: who is left behind depends on whether it applied.
        moves = []
        if report.location and report.location != state.scene.location:
            # Hidden pieces taken this turn count at a gate, as they come before the move.
            gated = self._with_items(output, state, start.scene.location)
            if why := self._move_refusal(start, state, report.location, gated):
                dropped.append(DroppedDelta(report.raw, why))
                if why not in stopped:  # told already, before the narration (D-222)
                    unseen.append(why)
            else:
                moves.append(StateDelta("set", SCENE_TARGET, "location", report.location))
        state = _apply_scene(self.ruleset, state, moves, turn, extracted, dropped)
        if state.scene.location != ruled.location and report.came_along is None:
            # Missing or invalid on a move: fall back to D-019's rule. See D-021.
            log.warning("turn %d: move without a valid came_along list", turn)
            dropped.append(DroppedDelta(report.raw, MISSING_CAME_ALONG))
        for eid in [e for e in report.arrived if dead(state, e)]:
            dropped.append(DroppedDelta({"arrived": eid}, "the dead don't arrive"))
        for eid in [e for e in report.came_along or [] if dead(state, e)]:
            dropped.append(DroppedDelta({"came_along": eid}, "a body stays where it fell"))
        report = replace(
            report,
            arrived=[e for e in report.arrived if not dead(state, e)],
            came_along=None
            if report.came_along is None
            else [e for e in report.came_along if not dead(state, e)],
        )
        presence = _presence_deltas(
            ruled,
            state.scene,
            report,
            pcs,
            travelling_companions(self.ruleset, state, output),
        )
        presence = keep_away(presence, state, dropped)  # D-228
        state = _apply_scene(self.ruleset, state, presence, turn, extracted, dropped)
        # Everyone the narration shows is in the scene, made by code if need be (#725).
        # Only beings the extractor made: a group code cast is whole already (D-191).
        made = [e for e in state.entities if e not in told]
        shown, bad_shown = shown_deltas(report.raw, state, pcs, made)
        dropped += bad_shown
        shown = keep_away(shown, state, dropped)
        state = _apply_scene(self.ruleset, state, shown, turn, extracted, dropped)
        whole = keep_away(together_deltas(cast, state, report.left), state, dropped)
        state = _apply_scene(self.ruleset, state, whole, turn, extracted, dropped)
        return state

    def _deaths_and_places(
        self,
        output: object,
        state: GameState,
        seen_here: Sequence[str],
        turn: int,
        extracted: list[StateDelta],
        dropped: list[DroppedDelta],
    ) -> tuple[GameState, dict[str, list[str]]]:
        """Steps 6b' and 6c: deaths outside a fight (#305), checked by code, then where each
        character was last seen (D-032, golden rule 7). ``seen_here`` is everyone here at any
        point this turn, those the rules moved off too. Also returns who belonged to each
        group before the dead leave it: killing a member still counts toward their group's
        standing this turn (D-080)."""
        pcs, units = state.pcs(self.player_id), self.ruleset.clock_units()
        died, bad_deaths = death_deltas(output, state, pcs)
        dropped += [DroppedDelta(row, reason) for row, reason in bad_deaths]
        state = _apply_scene(self.ruleset, state, died, turn, extracted, dropped)
        here = last_place_deltas(state, pcs)
        here += parted_deltas(state, seen_here, pcs, units)  # who parted today (D-147)
        belonged = {
            eid: list(e.attrs.get("members") or [])
            for eid, e in state.entities.items()
            if world_faction(e)
        }
        here += faction_upkeep(state)  # the dead leave factions (D-059, D-080)
        state = _apply_scene(self.ruleset, state, here, turn, extracted, dropped)
        # On cursed land code notes by which sunset they died; they rise on a later turn (D-336).
        fell = death_notes(state, self.curse, self.ruleset, units, pcs)
        return _apply_scene(self.ruleset, state, fell, turn, extracted, dropped), belonged

    def _record_changes(
        self,
        before: GameState,
        state: GameState,
        results: Sequence[Resolution | None],
        clock_units: tuple[ClockUnit, ...],
        turn: int,
        extracted: list[StateDelta],
        dropped: list[DroppedDelta],
    ) -> GameState:
        """Step 6g: groups' standing from deeds code keeps (#766), then, on a ruleset with a
        clock, the record of what changed since ``before`` (D-195). Applied like any scene
        delta, onto ``extracted`` or ``dropped``."""
        attacked = any(
            done is not None and ("attack" in done.details or "attacks" in done.details)
            for done in results
        )
        deeds = stale_days(before, state) + deed_deltas(before, state, attacked)
        deeds += map_deltas(before, state, results)  # a fight that ended (D-249)
        state = _apply_scene(self.ruleset, state, deeds, turn, extracted, dropped)
        if clock_units:
            day = clock_day(state, clock_units)
            logged = change_deltas(before, state, plans_of(state, self.hidden_plan), day)
            state = _apply_scene(self.ruleset, state, logged, turn, extracted, dropped)
        return state

    def _apply_resolution(
        self, state: GameState, deltas: list[StateDelta], turn: int
    ) -> tuple[GameState, list[StateDelta]]:
        """Apply the ruleset's deltas. A bad one is a ruleset bug and aborts the turn."""
        committed = []
        for delta in deltas:
            try:
                state = _apply_checked(self.ruleset, state, delta)
            except DeltaError as exc:
                log.error("turn %d: rejected ruleset delta %r: %s", turn, delta, exc)
                raise TurnError(f"ruleset {self.ruleset.id!r} produced a bad delta: {exc}") from exc
            committed.append(_committed_delta(state, delta))
        return state, committed

    def _resolve_attacks(
        self,
        action: Action,
        resolution: Resolution | None,
        state: GameState,
        dice: Dice,
        dropped: list[DroppedDelta],
    ) -> tuple[GameState, Resolution | None]:
        """Let the ruleset resolve the foes' attacks and apply them.

        If the ruleset fails, the error is logged and reported in ``dropped``, and
        the turn goes on without the attacks; their partial rolls are dropped too.
        """
        rolled = len(dice.log)
        try:
            full = self.ruleset.resolve_attacks(action, resolution, state.to_json(), dice)
        except Exception as exc:
            log.exception(
                "turn %d: ruleset %s failed to resolve attacks", state.turn, self.ruleset.id
            )
            foes = [{"id": foe.id, "danger": foe.danger} for foe in action.foes]
            reason = f"ruleset failed to resolve the foes' attacks: {type(exc).__name__}: {exc}"
            dropped.append(DroppedDelta({"foes": foes}, reason))
            del dice.log[rolled:]
            return state, resolution
        done = resolution.deltas if resolution else []
        if full.deltas[: len(done)] != done:
            raise TurnError(f"ruleset {self.ruleset.id!r} changed the action's deltas")
        state, committed = self._apply_resolution(state, full.deltas[len(done) :], state.turn)
        return state, replace(full, deltas=[*done, *committed])

    def _flees_offered(self, state: GameState) -> bool:
        """Whether the intent step is asked if the character leaves the fight (#837)."""
        return bool(state.fight) and isinstance(self.ruleset, Departures)

    def _flight(
        self, action: Action | None, acting: str, pcs: list[str], state: GameState, turn: int
    ) -> Action | None:
        """The rules' own way out of the fight for a typed flight, in place of ``action``
        (#837). A player who runs, walks or travels off while a foe is in reach moves away
        from it, with its evade roll (D-035), instead of a freeform turn or a journey."""
        if not state.fight or not isinstance(self.ruleset, Departures):
            return action
        who = action.actor if action is not None and action.actor in pcs else acting
        flight = self.ruleset.flight(who, state.to_json())
        if flight is None:
            return action  # nothing holds them
        if action is not None and action.kind == flight.kind:
            # The model already chose the way out, a dash say: it keeps it, as a flight.
            return replace(action, params={**flight.params, **action.params})
        log.info("turn %d: %s leaves the fight: %s", turn, who, flight.kind)
        return flight

    def _onward(
        self,
        data: Any,
        action: Action | None,
        acting: str,
        before: GameState,
        state: GameState,
    ) -> Action | None:
        """The trip the intent model chose on a turn the player also ran from the fight:
        code played the flight in its place (#837), and the party got away (D-227)."""
        if not before.fight or state.fight or action is None or not isinstance(data, dict):
            return None
        meant = _parse_action(data, acting) if data.get(LEAVES) is True else None
        if meant is None or meant.kind == action.kind:
            return None
        if not isinstance(meant.params.get("to"), str):
            return None  # another try at getting away, not a trip
        return with_way(replace(meant, actor=action.actor), state, self.atlas, self.ruleset)

    def _dark(self, state: GameState) -> bool | None:
        return is_dark(state.clock, self.ruleset.clock_units())

    def _under_way(self, state: GameState) -> bool:
        """The party is part way along a journey, so its spot on the map is unknown (D-217)."""
        return isinstance(self.ruleset, Travels) and self.ruleset.under_way(state.to_json())

    def _move_refusal(
        self, before: GameState, state: GameState, to: str, gated: GameState | None = None
    ) -> str | None:
        """Why the party can't go to ``to`` now, or ``None``: one set of checks for a move
        the intent step tries (D-222) and one the extractor reports. Foes in reach hold the
        party and far places need a journey (#821, #822), an open task or a barrier blocks
        the way (D-179, D-192), a mission's waypoints come in order (D-184) and a gated
        place stays shut until the party holds its items (D-127), checked on ``gated``
        when given."""
        if why := self._departure_refusal(before, state, to):
            return why
        if why := way_refusal(before, state, to) or barrier_refusal(before, state, to):
            return why
        if self.waypoints and (why := path_refusal(state, self.waypoints, self.pack_places, to)):
            return why
        if why := wall_refusal(before, state, self.sites, to):  # rooms and their ways (D-339)
            return why
        if self.gates:
            return gate_refusal(gated or state, self.gates, state.pcs(self.player_id), to)
        return None

    def _stopped(
        self, data: Any, before: GameState, state: GameState, arrivals: Sequence[str] = ()
    ) -> list[str]:
        """What the intent says the player tries this turn that code refuses, each with its
        reason, before the narrator tells anything (D-222): a move to another place, and
        coins or items the player's characters pay, give, lend, use up or drop. Only what
        is sure to be refused: the same checks as the extractor's report, on the same state
        (the trail with the places the rules reached this turn, ``arrivals``, D-184). For
        items that is not carrying enough of something that can't come to hand this turn;
        who is there to take it depends on the story's telling and stays with the net."""
        if self.waypoints or self.sites:
            walked = state.copy()
            for delta in trail_deltas(state, before.scene.location, *arrivals):
                walked = apply_delta(walked, delta)
            state = walked
        pcs = state.pcs(self.player_id)
        why: list[str] = []
        to = tried_move(data, state)
        if to is not None and to != state.scene.location:
            # A piece hidden here or where the turn began may be taken on the way, which
            # can open a gate (D-127): only a gate that stays shut even then is refused.
            gated = None
            if self.goal is not None and pcs:
                claim = {"id": pcs[0], "item": self.goal.item, "change": "gained"}
                gated = self._with_items({ITEMS: [claim]}, state, before.scene.location)
            if refused := self._move_refusal(before, state, to, gated):
                why.append(refused)
        units = self.ruleset.coin_units() if isinstance(self.ruleset, Coins) else None

        def holdings(world: GameState, eid: str) -> tuple[object, object]:
            attrs = world.entities[eid].attrs if eid in world.entities else {}
            return carried(attrs), purse(attrs, units or {})

        # A character whose coins or items the rules changed this turn, such as a purchase,
        # has paid already: their rows are left to the extractor's net.
        traded = {eid for eid in pcs if holdings(before, eid) != holdings(state, eid)}
        if rows := [r for r in tried_items(data, pcs) if r.get("id") not in traded]:
            # Who is there to take it is for the story to show (someone may arrive, or be
            # where the move ends); what the character carries is not.
            rows = [
                {**r, "change": "dropped", "to": None, PAID: True}
                if r.get("change") in ("given", "lent") and r.get("to") not in pcs
                else r  # the party goes together, so a hand-over inside it stands
                for r in rows
            ]
            gear_before, gear = self._gear(before), self._gear(state)
            _, bad = item_deltas(
                {ITEMS: rows},
                state,
                pcs,
                units,
                spent_by_rules(before, state, gear_before, gear),
                earned_by_rules(before, state, units),
                self._beaten(state),
                gear,
                (),
                used_up(state, self.ruleset),
                got_by_rules(before, state, gear_before, gear),
            )
            # What could still come to hand this turn (lying here or where the move ends, or
            # with someone present) may be got first: not carrying it is not sure (D-222).
            holders = [*(p for p in (state.scene.location, to) if p), *state.scene.present]

            def could_get(row: Any) -> bool:
                name = " ".join(str(row.get("item", "")).lower().split())
                unit = coin(name, units or {})
                for eid in holders:
                    attrs = state.entities[eid].attrs if eid in state.entities else {}
                    if eid == row.get("id"):
                        continue
                    if unit and purse(attrs, units or {}):
                        return True
                    if any(" ".join(k.lower().split()) == name for k in carried(attrs)):
                        return True
                return False

            def unknown_coin(row: Any) -> bool:
                # A name that is no coin of the game and nothing anyone here carries may be
                # the story's word for coins the payer has ("a copper" for a penny): not sure.
                name = " ".join(str(row.get("item", "")).lower().split())
                eid = row.get("id")
                attrs = state.entities[eid].attrs if eid in state.entities else {}
                if not row.get(PAID):
                    return False  # only a payment to someone; used or dropped gear is sure
                if not units or coin(name, units) or not purse(attrs, units):
                    return False
                return not any(" ".join(k.lower().split()) == name for k in carried(attrs))

            why += [
                r
                for row, r in bad
                if isinstance(r, Told)
                and not bookkeeping(r)
                and not could_get(row)
                and not unknown_coin(row)
            ]
        return list(dict.fromkeys(why))

    def _departure_refusal(self, before: GameState, state: GameState, to: str) -> str | None:
        """Why the rules keep the party from going to ``to`` on the narration alone."""
        if not isinstance(self.ruleset, Departures):
            return None
        pcs = state.pcs(self.player_id)
        return self.ruleset.departure_refusal(before.to_json(), state.to_json(), pcs, to)

    def _call(
        self,
        role: str,
        messages: Sequence[Message],
        calls: list[LLMCall],
        json_schema: JSON | None = None,
    ) -> Completion:
        # The foe picks are the intent model acting as the GM (D-045).
        provider: Provider = getattr(self.providers, _provider_role(role))
        completion = provider.complete(messages, json_schema=json_schema)
        u = completion.usage
        calls.append(LLMCall(role, completion.text, u.input_tokens, u.output_tokens, u.cost_usd))
        return completion


_OPEN_ONLY = load_fragment("open_only", 1)
_OPEN_FIELDS = Template(load_fragment("open_fields", 1))


def _open_only(spec: JSON) -> JSON:
    text = spec.get("description")
    return {**spec, "description": f"{text} {_OPEN_ONLY}" if text else _OPEN_ONLY}


_ID_LIST: JSON = {"type": "array", "items": {"type": "string"}}
_RUMOR_ROWS: JSON = {
    "type": "array",
    "items": {
        "type": "object",
        "required": ["rumor", "teller"],
        "properties": {"rumor": {"type": "string"}, "teller": {"type": "string"}},
    },
}
OPTIONAL_FIELDS: JSON = {
    "bond_acts": BOND_ACTS_SCHEMA,
    "named_finds": NAMED_SCHEMA,
    CARGO: CARGO_SCHEMA,
    "law": LAW_SCHEMA,
    "plan_shown": _ID_LIST,
    "plan_heard": _ID_LIST,
    SECRETS_FIELD: secret_rows({"type": "string"}),
    FOCUS: FOCUS_SCHEMA,
    "errands": ERRAND_SCHEMA,
    "freed": FREED_SCHEMA,
    FALSE_NEWS: FALSE_NEWS_SCHEMA,
    "rumors_heard": _RUMOR_ROWS,
    SITES: SITES_SCHEMA,
    LEARNED: LEARNED_SCHEMA,
    MAP_PIECES: MAP_PIECES_SCHEMA,
    LORE_CHANGES: LORE_CHANGE_SCHEMA,
    BARRIERS: BARRIER_SCHEMA,
    UNDONE: UNDONE_SCHEMA,
    REPAID: REPAID_SCHEMA,
    TOLD: STAYS_SCHEMA,
}
EXTRACTOR_TOOL: JSON = {
    **EXTRACTOR_OUTPUT,
    "properties": {
        **EXTRACTOR_OUTPUT["properties"],
        **{name: _open_only(spec) for name, spec in OPTIONAL_FIELDS.items()},
    },
}
"""The extractor's schema on every turn: one fixed tool keeps the cached system prompt valid,
since a changed tool resets the provider's prompt cache (D-150)."""


def _open_fields(offered: JSON) -> str:
    """The message's list of optional fields open this turn. A field whose schema this turn
    is narrower than the fixed tool's (allowed IDs, the rumor's text) is given in full."""
    lines = [
        f"- {name}" if spec is OPTIONAL_FIELDS.get(name) else f"- {name}: {json.dumps(spec)}"
        for name, spec in offered.items()
    ]
    return "\n\n" + _OPEN_FIELDS.substitute(fields="\n".join(lines) or "- none")


def _only_offered(output: Any, offered: JSON) -> Any:
    """The extractor's output without optional fields that weren't open this turn."""
    if not isinstance(output, dict):
        return output
    return {k: v for k, v in output.items() if k not in OPTIONAL_FIELDS or k in offered}


def replay(
    event: Event,
    state: GameState,
    *,
    ruleset: Ruleset,
    memory: Memory,
    prompts: TurnPrompts,
    player_id: str,
    retrieve_k: int = 8,
    prepare: Callable[[TurnPipeline], None] | None = None,
    round_start: GameState | None = None,
    campaign_seed: int = 0,
) -> TurnResult:
    """Re-run a stored turn from the state before it, its seed and its logged LLM output.

    This diagnostic re-run uses current validation and defaults. Reopening a
    campaign restores its state from the committed deltas.

    ``memory`` receives the replayed writes; pass a scratch store to leave the
    campaign untouched. The player's picks at a waiting roll are made again in
    order (D-038). ``prepare`` gives the pipeline the setting's content as the turn had it
    (:func:`aigm.session.campaign.use_setting`): without it a turn that rolled the setting's
    tables or met its foes rolls otherwise (#786). A pressed action keeps the way it was stored
    with (D-217). A turn that told fight presses needs those presses in ``memory`` and the
    state before the first of them as ``round_start`` (D-253). Pass the ``campaign_seed`` for
    the narrator to be told the same weather (D-285).
    """
    scripted: dict[str, list[Completion]] = {role: [] for role in (*ROLES, "sheet", SUMMARY, PREP)}
    for call in event.llm_calls:
        usage = Usage(call.input_tokens, call.output_tokens, call.cost_usd)
        if call.role == "judge":  # turns before D-170 asked the GM to judge a push's reason
            continue
        # The foe picks are the intent model, called after the intent step.
        scripted[_provider_role(call.role)].append(Completion(call.text, usage))
    providers = Providers(*(FakeProvider(scripted[role]) for role in ROLES))
    if scripted["sheet"]:  # a turn played without a sheet writer is replayed without one
        providers = replace(providers, sheet=FakeProvider(scripted["sheet"]))
    if scripted[SUMMARY]:
        providers = replace(providers, summary=FakeProvider(scripted[SUMMARY]))
    if scripted[PREP]:
        providers = replace(providers, prep=FakeProvider(scripted[PREP]))
    pipeline = TurnPipeline(ruleset, providers, memory, prompts, player_id, retrieve_k)
    if prepare is not None:
        prepare(pipeline)
    pipeline.round_start = round_start
    pipeline.campaign_seed = campaign_seed
    if is_telling(event):
        return pipeline.tell(state, event.seed)
    actor = event.action.actor if event.action else None
    if event.resolution is not None:
        details = event.resolution.details
        # A promoted action: the player's original choice, not the actor who ended up acting.
        actor = (
            (details["lead_chosen"] or None)
            if "lead_chosen" in details
            else (actor or details.get("actor"))
        )
    if actor not in state.pcs(player_id):
        actor = None  # a model-named non-PC actor was never a choice of the player's
    no_intent = not any(call.role == "intent" for call in event.llm_calls)
    pressed = event.action if event.action and no_intent else None
    result = pipeline.start(event.player_input, state, event.seed, actor, pressed)
    picks = event.resolution.details.get("picks", []) if event.resolution else []
    for pick in picks:
        if isinstance(result, TurnResult):
            break
        taken = (
            None
            if pick["choice"] is None
            else Pick(pick["choice"], pick.get("option"), pick["text"])
        )
        result = pipeline.resume(result, taken)
    while not isinstance(result, TurnResult):
        result = pipeline.resume(result, None)
    return result


def _settled_line(event: Event) -> str:
    """A press not told yet, for the intent step."""
    assert event.resolution is not None
    return f"- turn {event.turn}: {event.resolution.summary or event.player_input}"


def _felt(state: GameState, eid: str) -> str | None:
    """The relationship step a character is on, if they have one (D-067)."""
    rel = relationship(state, eid)
    return step(rel["score"]) if rel else None


def _provider_role(role: str) -> str:
    """The provider a role's call goes to: the GM roles use the intent model (D-045),
    and the captains the one that prepares the plot."""
    if role == CAPTAINS:
        return PREP
    return "intent" if role in GM_ROLES else role


def _also_rows(
    also: Sequence[tuple[Action, Resolution]], parts: Sequence[Resolution]
) -> list[JSON]:
    """What each of the others did, for the turn's details."""
    kept = (acts.OWN, acts.HURT)
    return [
        {
            "actor": a.actor,
            "kind": a.kind,
            "success": r.success,
            "summary": r.summary,
            **{key: r.details[key] for key in kept if key in r.details},
        }
        for (a, _), r in zip(also, parts, strict=True)
    ]


def _ruled_arrivals(results: Sequence[Resolution | None]) -> list[str]:
    """Every place the rules moved the party to this turn, in order (D-184)."""
    return [
        d.value
        for part in results
        if part is not None
        for d in part.deltas
        if d.target == SCENE_TARGET
        and d.path == "location"
        and d.op == "set"
        and isinstance(d.value, str)
    ]


def _changed_entities(before: GameState, after: GameState) -> list[Entity]:
    changed = []
    for eid, entity in after.entities.items():
        old = before.entities.get(eid)
        if old is None or old.to_json() != entity.to_json():
            changed.append(entity)
    for eid in before.entities.keys() - after.entities.keys():
        # MemoryStore has no delete yet; the stored copy goes stale. See D-008.
        log.warning("entity %r was removed this turn but stays in memory", eid)
    return changed


def _total_usage(calls: list[LLMCall]) -> Usage:
    return Usage(
        sum(c.input_tokens for c in calls),
        sum(c.output_tokens for c in calls),
        sum(c.cost_usd for c in calls),
    )


def _hex_text(data: JSON, state: GameState) -> str:
    """A hex-board fight as text for the AI (D-123)."""
    markers = {
        eid: (hexes.parse_hex(m["at"]) or (0, 0), int(m.get("facing", 0)))
        for eid, m in data["markers"].items()
    }
    names = {
        eid: entity_title(state.entities[eid].attrs) or eid
        for eid in markers
        if eid in state.entities
    }
    text = hexes.describe(hexes.HexBoard.from_json(data["board"]), markers, names)
    return text + (f"\n{data['note']}" if data.get("note") else "")


def _without_move(deltas: list[StateDelta]) -> list[StateDelta]:
    """``deltas`` without the scene's moves and the departures listed right after each one.

    A ruleset lists who a move leaves behind straight after the location change; other
    scene changes in the same result, such as a summoned helper fading away, are kept."""
    kept: list[StateDelta] = []
    leaving = False
    for delta in deltas:
        scene = delta.target == SCENE_TARGET
        if scene and delta.path == "location" and delta.op == "set":
            leaving = True
            continue
        if leaving and scene and delta.path == "present" and delta.op == "remove":
            continue
        leaving = False
        kept.append(delta)
    return kept

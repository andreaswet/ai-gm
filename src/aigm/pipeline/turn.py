"""The turn loop: intent → resolve → apply → retrieve → narrate → extract → persist.

See docs/design/01-architecture.md and docs/decisions/D-008-turn-pipeline.md.

Only two things change state here (golden rule 4): the ruleset's resolution
deltas and the extractor's proposed deltas, and both must pass
``ruleset.validate_delta`` and :func:`aigm.core.apply_delta` before they touch
the state. A whole-entity ``create`` or ``set`` is also validated attribute by
attribute, so a model can't slip stats in inside a new entity. Entities are
saved to memory only from the resulting state, never straight from model
output, and the whole turn is saved in one transaction.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from aigm.core import (
    LABEL_KEY,
    NAME_KEY,
    SCENE_TARGET,
    DeltaError,
    Entity,
    Event,
    GameState,
    LLMCall,
    NarratorInput,
    Scene,
    apply_delta,
    entity_label,
    entity_name,
    entity_title,
    estimate_tokens,
)
from aigm.core.delta import PlaceLinkError
from aigm.core.events import delta_to_json
from aigm.core.state import KIND_KEY
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Message, PromptTemplate, Provider, Usage, load_prompt
from aigm.memory import EntityRecord, EventRecord, RetrievedMemory
from aigm.ruleset import (
    DANGER_WORDS,
    JSON,
    Action,
    Foe,
    Resolution,
    Ruleset,
    StateDelta,
    UnknownTargetError,
)

log = logging.getLogger(__name__)

FREEFORM = "freeform"
ROLES = ("intent", "narrator", "extractor")
NO_MECHANICS = "No mechanics apply; nothing was rolled and nothing changed."
RECENT_TURNS = 2
"""How many of the latest turns' narration the narrator always sees (D-026)."""

# Extractor output: proposed new facts only. See D-008 for why only "create".
# Scene changes come separately, as a "scene" report the pipeline turns into
# validated scene deltas. See D-019 and D-021: ``came_along`` is required so
# the model decides who comes along on every turn.
EXTRACTOR_OPS = ("create",)
EXTRACTOR_SCHEMA: JSON = {
    "type": "object",
    "required": ["deltas", "scene"],
    "properties": {
        "scene": {
            "type": "object",
            "required": ["came_along"],
            "properties": {
                "location": {"type": "string"},
                "came_along": {"type": "array", "items": {"type": "string"}},
                "arrived": {"type": "array", "items": {"type": "string"}},
                "left": {"type": "array", "items": {"type": "string"}},
            },
        },
        "deltas": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["op", "target", "path", "value"],
                "properties": {
                    "op": {"enum": list(EXTRACTOR_OPS)},
                    "target": {"type": "string"},
                    "path": {"type": "string"},
                    "value": {},
                },
            },
        },
    },
}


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


@dataclass(frozen=True)
class TurnPrompts:
    """Templates for the three model roles. Slots are listed in prompts/README.md.

    intent:    $player_input $actor $scene $action_schema $entities (v2+) $recent (v4+)
    narrator:  $player_input $scene $brief $memory
    extractor: $narration $scene $entities
    """

    intent: PromptTemplate
    narrator: PromptTemplate
    extractor: PromptTemplate

    @classmethod
    def load(cls, *, intent: int = 4, narrator: int = 4, extractor: int = 7) -> TurnPrompts:
        """Load the given revision of each prompt from ``prompts/``; defaults are the latest."""
        return cls(
            load_prompt("intent", intent),
            load_prompt("narrator", narrator),
            load_prompt("extractor", extractor),
        )


@dataclass(frozen=True)
class Providers:
    intent: Provider
    narrator: Provider
    extractor: Provider


@dataclass(frozen=True)
class DroppedDelta:
    """An extractor proposal that was not applied, and why."""

    proposal: Any
    reason: str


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
    """How many of ``event.rolls`` the player's own action made; foes' attacks follow."""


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

    def run(self, player_input: str, state: GameState, seed: int) -> TurnResult:
        """Play one turn. ``state`` is not modified; the new state is returned.

        Memory is written only once every step has succeeded, so a failed model
        call leaves the store and the caller's state in agreement.
        """
        turn = state.turn + 1
        dice = Dice(seed)
        calls: list[LLMCall] = []
        scene_text = _render_scene(state)
        recent = self.memory.recent_events(RECENT_TURNS)[::-1]

        # 1. Intent, with the IDs and names of the entities the player may mean
        known = self.memory.retrieve(state.scene, player_input, self.retrieve_k)
        intent = self._call(
            "intent",
            self.prompts.intent.render(
                player_input=player_input,
                actor=self.player_id,
                scene=scene_text,
                action_schema=json.dumps(self.ruleset.action_schema(), sort_keys=True),
                entities=_render_intent_entities(state, known),
                recent="\n".join(_turn_line(event) for event in recent[-1:]) or "(none)",
            ),
            calls,
            json_schema=self._intent_schema(),
        )
        data = _intent_data(intent.text)
        action = self._parse_action(data)
        # Foes fight the acting player; an unknown actor becomes freeform below.
        defender = action.actor if action and action.actor in state.entities else self.player_id
        foes = _parse_foes(data, state, defender, turn)
        if action is not None:
            action = replace(action, foes=foes)

        # 2. Resolve (deterministic, seeded)
        resolution: Resolution | None = None
        intent_error: str | None = None
        resolution_failed = False
        if action is not None and action.actor not in state.entities:
            intent_error = f"unknown actor {action.actor!r}"
        elif action is not None:
            state_json = state.to_json()
            try:
                resolution = self.ruleset.resolve(action, state_json, dice)
            except UnknownTargetError as exc:
                intent_error = f"unknown target ID {exc}"
            except Exception:
                log.exception(
                    "turn %d: ruleset %s failed to resolve %r", turn, self.ruleset.id, action
                )
                resolution_failed = True
        if intent_error is not None:
            log.warning("turn %d: intent failure, %s, in %r", turn, intent_error, action)
        if intent_error is not None or resolution_failed:
            action, dice = None, Dice(seed)

        action_rolls = len(dice.log)
        dropped: list[DroppedDelta] = []

        # 3. Apply resolution deltas
        new_state = state.copy()
        new_state.turn = turn
        if resolution is not None:
            new_state, committed = self._apply_resolution(new_state, resolution.deltas, turn)
            resolution = replace(resolution, deltas=committed)

        # 3b. The foes' attacks, after the player's action (D-033)
        if foes:
            new_state, resolution = self._resolve_attacks(
                action or Action(FREEFORM, defender, foes=foes),
                resolution,
                new_state,
                dice,
                dropped,
            )

        # 4. Retrieve memory for this scene
        brief = self.ruleset.narration_brief(resolution) if resolution else NO_MECHANICS
        query = " ".join([player_input, resolution.summary if resolution else ""])
        memory = _overlay(
            self.memory.retrieve(new_state.scene, query, self.retrieve_k), state, new_state
        )
        memory = _without_turns(memory, {e.turn for e in recent})

        # 5. Narrate (prose only; cannot change state)
        narrator_slots = {
            "player_input": player_input,
            "scene": _render_scene(new_state),
            "brief": brief,
            "memory": _render_memory(memory, recent),
        }
        narrator_messages = self.prompts.narrator.render(**narrator_slots)
        narrator_input = _narrator_input(
            narrator_messages, narrator_slots, memory, recent, new_state
        )
        narration = self._call("narrator", narrator_messages, calls).text

        # 6. Extract new facts; each must validate and apply or it is dropped
        extraction = self._call(
            "extractor",
            self.prompts.extractor.render(
                narration=narration,
                scene=_render_scene(new_state),
                entities=json.dumps(new_state.to_json()["entities"], sort_keys=True),
            ),
            calls,
            json_schema=EXTRACTOR_SCHEMA,
        )
        extracted: list[StateDelta] = []
        output = _extractor_output(extraction.text, dropped)
        facts_saved = 0
        parsed = [(proposal, *_parse_delta(proposal)) for proposal in _proposals(output, dropped)]
        for proposal, delta, reason in _parents_first(parsed, new_state):
            if delta is not None:
                try:
                    new_state, delta = self._apply_extracted(new_state, delta, dropped)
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

        # 6b. Scene changes, after new entities exist; each is validated like any delta
        report = _scene_report(output.get("scene") if isinstance(output, dict) else None, dropped)
        if report is not None:
            # The move goes first: who is left behind depends on whether it applied.
            moves = []
            if report.location and report.location != new_state.scene.location:
                moves.append(StateDelta("set", SCENE_TARGET, "location", report.location))
            new_state = self._apply_scene(new_state, moves, turn, extracted, dropped)
            if new_state.scene.location != state.scene.location and report.came_along is None:
                # Missing or invalid on a move: fall back to D-019's rule. See D-021.
                log.warning("turn %d: move without a valid came_along list", turn)
                dropped.append(DroppedDelta(report.raw, MISSING_CAME_ALONG))
            presence = _presence_deltas(state.scene, new_state.scene, report, self.player_id)
            new_state = self._apply_scene(new_state, presence, turn, extracted, dropped)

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
        )
        usage = _total_usage(calls)
        self.memory.save_turn(
            event,
            _changed_entities(state, new_state),
            tokens=usage.total_tokens,
            cost=usage.cost_usd,
            narrator_input=narrator_input,
        )
        return TurnResult(
            new_state,
            event,
            usage,
            dropped,
            intent_error,
            narrator_input,
            resolution_failed,
            facts_saved,
            action_rolls,
        )

    def _apply_resolution(
        self, state: GameState, deltas: list[StateDelta], turn: int
    ) -> tuple[GameState, list[StateDelta]]:
        """Apply the ruleset's deltas. A bad one is a ruleset bug and aborts the turn."""
        committed = []
        for delta in deltas:
            try:
                state = self._apply_checked(state, delta)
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

    def _apply_extracted(
        self, state: GameState, delta: StateDelta, dropped: list[DroppedDelta]
    ) -> tuple[GameState, StateDelta]:
        try:
            return self._apply_checked(state, delta), delta
        except PlaceLinkError as exc:
            if not _is_place_create(delta) or "inside" not in delta.value:
                raise
            # Keep the new place and apply the usual defaults without the bad link.
            value = dict(delta.value)
            link = StateDelta("create", delta.target, "inside", value.pop("inside"))
            log.warning("turn %d: dropped extracted place link %r: %s", state.turn, link, exc)
            dropped.append(DroppedDelta(delta_to_json(link), str(exc)))
            repaired = replace(delta, value=value)
            return self._apply_checked(state, repaired), repaired

    def _apply_scene(
        self,
        state: GameState,
        deltas: list[StateDelta],
        turn: int,
        extracted: list[StateDelta],
        dropped: list[DroppedDelta],
    ) -> GameState:
        """Apply scene deltas one by one; keep those that pass, drop and log the rest."""
        for delta in deltas:
            try:
                state = self._apply_checked(state, delta)
            except DeltaError as exc:
                log.warning("turn %d: dropped scene change %r: %s", turn, delta, exc)
                dropped.append(DroppedDelta(delta_to_json(delta), str(exc)))
            else:
                extracted.append(delta)
        return state

    def _call(
        self,
        role: str,
        messages: Sequence[Message],
        calls: list[LLMCall],
        json_schema: JSON | None = None,
    ) -> Completion:
        provider: Provider = getattr(self.providers, role)
        completion = provider.complete(messages, json_schema=json_schema)
        u = completion.usage
        calls.append(LLMCall(role, completion.text, u.input_tokens, u.output_tokens, u.cost_usd))
        return completion

    def _intent_schema(self) -> JSON:
        """The shape every intent answer must have, whatever the ruleset.

        The ruleset's own ``action_schema()`` goes into the prompt text, not
        here: provider tool schemas (Anthropic, OpenAI) reject ``oneOf``,
        ``anyOf`` and ``allOf`` at the top level, and rulesets commonly use them.
        Whether an action is legal is still decided by ``ruleset.resolve``.
        """
        return {
            "type": "object",
            "required": ["kind", "foes"],
            "properties": {
                "kind": {
                    "type": "string",
                    "description": f"An action kind from the ruleset, or {FREEFORM!r}.",
                },
                "actor": {"type": "string"},
                "params": {"type": "object"},
                "foes": {
                    "type": "array",
                    "description": "Present characters fighting the player this turn.",
                    "items": {
                        "type": "object",
                        "required": ["id"],
                        "properties": {
                            "id": {"type": "string"},
                            "danger": {"enum": list(DANGER_WORDS)},
                        },
                    },
                },
            },
        }

    def _parse_action(self, data: Any) -> Action | None:
        """Turn intent JSON into an Action, or ``None`` for freeform/unusable output.

        Whether the action is legal is for ``ruleset.resolve`` to decide.
        """
        if data is _NOT_JSON:
            return None
        if not isinstance(data, dict) or not isinstance(data.get("kind"), str):
            log.warning("intent output has no kind; treating turn as freeform: %r", data)
            return None
        if data["kind"] == FREEFORM:
            return None
        actor = data.get("actor") or self.player_id
        params = data.get("params") or {}
        if not isinstance(actor, str) or not isinstance(params, dict):
            log.warning("intent output is malformed; treating turn as freeform: %r", data)
            return None
        return Action(kind=data["kind"], actor=actor, params=params)

    def _apply_checked(self, state: GameState, delta: StateDelta) -> GameState:
        """Validate then apply. Returns the new state or raises DeltaError.

        A whole-entity ``create``/``set`` is validated as a whole and then once
        per attribute in its value (nested ones by dotted path), each as its own
        delta with the same op, so rulesets that check attributes by path also see the
        ones inside a new or replaced entity.
        """
        current = state.to_json()
        if not self.ruleset.validate_delta(delta, current):
            raise DeltaError("rejected by ruleset.validate_delta")
        for part in _attribute_deltas(delta):
            if not self.ruleset.validate_delta(part, current):
                raise DeltaError(f"attribute {part.path!r} rejected by ruleset.validate_delta")
        try:
            return apply_delta(state, delta)
        except PlaceLinkError:
            raise
        except DeltaError as exc:
            raise DeltaError(f"cannot apply: {exc}") from exc


def replay(
    event: Event,
    state: GameState,
    *,
    ruleset: Ruleset,
    memory: Memory,
    prompts: TurnPrompts,
    player_id: str,
    retrieve_k: int = 8,
) -> TurnResult:
    """Re-run a stored turn from the state before it, its seed and its logged LLM output.

    This diagnostic re-run uses current validation and defaults. Turns recorded
    before D-029 can produce different deltas. Reopening a campaign restores
    its state from the committed deltas.

    ``memory`` receives the replayed writes; pass a scratch store to leave the
    campaign untouched.
    """
    scripted: dict[str, list[Completion]] = {role: [] for role in ROLES}
    for call in event.llm_calls:
        usage = Usage(call.input_tokens, call.output_tokens, call.cost_usd)
        scripted[call.role].append(Completion(call.text, usage))
    providers = Providers(*(FakeProvider(scripted[role]) for role in ROLES))
    pipeline = TurnPipeline(ruleset, providers, memory, prompts, player_id, retrieve_k)
    return pipeline.run(event.player_input, state, event.seed)


def _attribute_deltas(delta: StateDelta) -> list[StateDelta]:
    """Split a whole-entity create/set into one delta per attribute path."""
    if delta.path != "" or delta.op not in ("create", "set") or not isinstance(delta.value, dict):
        return []
    parts: list[StateDelta] = []

    def walk(prefix: str, node: dict[Any, Any]) -> None:
        for key, value in node.items():
            path = f"{prefix}{key}"
            parts.append(StateDelta(delta.op, delta.target, path, value))
            if isinstance(value, dict):
                walk(f"{path}.", value)

    walk("", {k: v for k, v in delta.value.items() if k != KIND_KEY})
    return parts


def _committed_delta(state: GameState, delta: StateDelta) -> StateDelta:
    """Record the place as accepted by core so the log replays as written."""
    if _is_place_create(delta):
        return replace(delta, value=state.entities[delta.target].to_json())
    return delta


def _overlay(memory: RetrievedMemory, before: GameState, after: GameState) -> RetrievedMemory:
    """Show the narrator this turn's resolved entities instead of their stored copies.

    Memory is only written at the end of the turn, so retrieved records are
    pre-turn. Entities the turn changed are replaced with their current state,
    removed ones are dropped, and present ones missing from memory are added.
    """
    turn = after.turn

    def current(record: EntityRecord) -> EntityRecord | None:
        eid = record.entity.id
        if eid not in after.entities:
            return None if eid in before.entities else record
        entity = after.entities[eid]
        if eid in before.entities and before.entities[eid] == entity:
            return record
        return EntityRecord(entity, turn)

    scene = [r for r in map(current, memory.scene_entities) if r is not None]
    seen = {r.entity.id for r in scene}
    wanted = [*after.scene.present, *([after.scene.location] if after.scene.location else [])]
    for eid in sorted(set(wanted) - seen):
        if eid in after.entities:
            scene.append(EntityRecord(after.entities[eid], turn))
    hits: list[EventRecord | EntityRecord] = []
    for hit in memory.hits:
        updated = hit if isinstance(hit, EventRecord) else current(hit)
        if updated is not None:
            hits.append(updated)
    return RetrievedMemory(tuple(scene), tuple(hits), memory.open_threads)


_NOT_JSON = object()


def _intent_data(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        log.warning("intent output is not JSON; treating turn as freeform: %r", text)
        return _NOT_JSON


def _parse_foes(data: Any, state: GameState, defender: str, turn: int) -> tuple[Foe, ...]:
    """The intent model's ``foes``, checked. Bad entries are dropped and logged (D-033).

    A foe must be present in the scene and not the defender. A danger word that
    isn't one of :data:`DANGER_WORDS` is dropped, leaving the foe without one.
    """
    raw = data.get("foes") if isinstance(data, dict) else None
    if raw is None:
        return ()
    if not isinstance(raw, list):
        log.warning("turn %d: dropped intent foes, not a list: %r", turn, raw)
        return ()
    foes: dict[str, Foe] = {}
    for item in raw:
        eid = item.get("id") if isinstance(item, dict) else None
        if not isinstance(eid, str):
            reason = "no ID"
        elif eid not in state.entities:
            reason = "unknown ID"
        elif eid not in state.scene.present:
            reason = "not present"
        elif eid in (defender, state.scene.location):
            reason = "not a foe"
        else:
            danger = item.get("danger")
            if danger is not None and danger not in DANGER_WORDS:
                log.warning("turn %d: dropped danger word %r for foe %r", turn, danger, eid)
                danger = None
            foes.setdefault(eid, Foe(eid, danger))
            continue
        log.warning("turn %d: dropped intent foe %r: %s", turn, item, reason)
    return tuple(foes.values())


def _extractor_output(text: str, dropped: list[DroppedDelta]) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        log.warning("extractor output is not JSON; no facts extracted: %r", text)
        dropped.append(DroppedDelta(text, "extractor output is not JSON"))
        return _NOT_JSON


def _proposals(data: Any, dropped: list[DroppedDelta]) -> list[Any]:
    if data is _NOT_JSON:
        return []  # already reported
    if not isinstance(data, dict) or not isinstance(data.get("deltas"), list):
        log.warning("extractor output has no deltas list: %r", data)
        dropped.append(DroppedDelta(data, "extractor output has no deltas list"))
        return []
    return data["deltas"]


def _parse_delta(proposal: Any) -> tuple[StateDelta | None, str | None]:
    if not isinstance(proposal, dict):
        return None, "not an object"
    op, target, path = proposal.get("op"), proposal.get("target"), proposal.get("path", "")
    if op not in EXTRACTOR_OPS:
        return None, f"op {op!r} not allowed for the extractor"
    if not isinstance(target, str) or not target or not isinstance(path, str):
        return None, "target and path must be strings"
    return StateDelta(op, target, path, proposal.get("value")), None


def _is_place_create(delta: StateDelta) -> bool:
    return (
        delta.op == "create"
        and not delta.path
        and isinstance(delta.value, dict)
        and delta.value.get(KIND_KEY) == "place"
    )


def _parents_first(
    parsed: list[tuple[Any, StateDelta | None, str | None]], state: GameState
) -> Iterator[tuple[Any, StateDelta | None, str | None]]:
    """Pull proposed parents ahead of their children and preserve other proposal order."""
    creates: dict[str, int] = {}
    for index, (_, delta, _) in enumerate(parsed):
        if delta is not None and _is_place_create(delta) and delta.target not in state.entities:
            creates.setdefault(delta.target, index)
    remaining = set(range(len(parsed)))
    for start in range(len(parsed)):
        chain = []
        seen = set()
        index = start
        while index in remaining and index not in seen:
            chain.append(index)
            seen.add(index)
            _, delta, _ = parsed[index]
            parent = (
                delta.value.get("inside") if delta is not None and _is_place_create(delta) else None
            )
            if not isinstance(parent, str) or parent not in creates:
                break
            index = creates[parent]
        # A cycle leaves a link to a parent that hasn't been created. Core rejects
        # that link, so extraction can retry the place with the normal defaults.
        for index in reversed(chain):
            remaining.remove(index)
            yield parsed[index]


MISSING_CAME_ALONG = "scene 'came_along' missing or invalid on a move"


@dataclass(frozen=True)
class SceneReport:
    """The extractor's checked ``scene`` object. See D-019 and D-021."""

    raw: Any
    location: str | None
    arrived: list[str]
    left: list[str]
    came_along: list[str] | None
    """Present characters who move with the player; ``None`` if missing or invalid."""


def _scene_report(report: Any, dropped: list[DroppedDelta]) -> SceneReport | None:
    """Check the shape of the extractor's ``scene`` object. See D-019 and D-021.

    A missing or invalid ``came_along`` becomes ``None``; the caller reports it
    only when the player moved, since it changes nothing otherwise.
    """
    if report is None:
        return None
    if not isinstance(report, dict):
        dropped.append(DroppedDelta(report, "scene report is not an object"))
        return None
    location = report.get("location") or None
    if location is not None and not isinstance(location, str):
        dropped.append(DroppedDelta(report, "scene 'location' is not an ID"))
        location = None
    lists: list[list[str]] = []
    for key in ("arrived", "left"):
        value = report.get(key) or []
        if not _is_id_list(value):
            dropped.append(DroppedDelta(report, f"scene {key!r} is not a list of IDs"))
            value = []
        lists.append(list(dict.fromkeys(v for v in value if v)))
    came_along = report.get("came_along")
    came = list(dict.fromkeys(v for v in came_along if v)) if _is_id_list(came_along) else None
    return SceneReport(report, location, lists[0], lists[1], came)


def _is_id_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _presence_deltas(
    before: Scene, now: Scene, report: SceneReport, player_id: str
) -> list[StateDelta]:
    """Who joins and leaves the scene, given the scene ``now`` (after any move).

    People stay until they leave (``left``) or the location changes. A move
    keeps the player, those in ``came_along`` and anyone present who is also
    listed in ``arrived``; everyone else is left behind. If ``came_along`` is
    missing or invalid, only ``arrived`` counts, as in D-019. The player never
    arrives or leaves. IDs that aren't entities are rejected when the delta is
    applied. See D-019 and D-021.
    """
    arrived, left = report.arrived, report.left
    moved = now.location != before.location
    coming = set(arrived) | set(report.came_along or [])
    present = list(now.present)
    deltas: list[StateDelta] = []
    for eid in now.present:
        if eid == player_id:
            continue
        if eid in left or (moved and eid not in coming):
            deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
            present.remove(eid)
    for eid in arrived:
        if eid not in present and eid not in left and eid not in (now.location, player_id):
            deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
            present.append(eid)
    return deltas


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


def _scene_places(state: GameState) -> tuple[tuple[Entity, ...], tuple[Entity, ...]]:
    chain = state.place_chain(state.scene.location)
    location = next((place for place in chain if place.scale == "location"), None)
    return chain, state.places_inside(location.id) if location else ()


def _render_scene(state: GameState) -> str:
    scene = state.scene
    chain, nearby = _scene_places(state)

    def place_ref(place: Entity, *, describe: bool = False) -> JSON:
        ref = {
            "id": place.id,
            "title": entity_title(place.attrs) or place.id,
            "scale": place.scale,
        }
        if describe and (description := place.place_description) is not None:
            ref["description"] = description
        return ref

    return json.dumps(
        {
            "location": scene.location,
            "place_chain": [place_ref(place, describe=True) for place in chain],
            "places_inside_location": [place_ref(place) for place in nearby],
            "present": scene.present,
            "summary": scene.summary,
            "turn": state.turn,
        },
        sort_keys=True,
    )


def _render_intent_entities(state: GameState, memory: RetrievedMemory) -> str:
    """List the entities a player may refer to, for the intent model.

    Present entities and local places come first, then retrieved ones. Only
    entities in ``state`` are listed, since only those can be resolved. Each
    shows its ID, kind and text attributes (name, description...); numbers such
    as stats are left out because they don't help name a target. Core can't
    know a ruleset's fields, so "text-valued" is the rule. See D-010.
    """
    scene = state.scene
    ids = [*scene.present, *([scene.location] if scene.location else [])]
    chain, nearby = _scene_places(state)
    ids += [place.id for place in (*chain, *nearby)]
    ids += [r.entity.id for r in memory.scene_entities]
    ids += [h.entity.id for h in memory.hits if isinstance(h, EntityRecord)]
    listed: list[JSON] = []
    for eid in dict.fromkeys(ids):
        entity = state.entities.get(eid)
        if entity is None:
            continue
        line: JSON = {"id": eid, KIND_KEY: entity.kind}
        for key, value in sorted(entity.attrs.items()):
            if entity.kind == "place" and key in ("description", "scale"):
                continue
            if isinstance(value, str) and key not in line:
                line[key] = value
        if entity.scale is not None:
            line["scale"] = entity.scale
        listed.append(line)
    return json.dumps(listed, indent=1)


def _without_turns(memory: RetrievedMemory, turns: set[int]) -> RetrievedMemory:
    """Drop event hits for ``turns``, which the narrator sees as recent turns instead."""
    hits = tuple(
        h for h in memory.hits if not (isinstance(h, EventRecord) and h.event.turn in turns)
    )
    return RetrievedMemory(memory.scene_entities, hits, memory.open_threads)


def _render_memory(memory: RetrievedMemory, recent: Sequence[Event]) -> str:
    lines = ["Present:"]
    lines += [f"- {_entity_line(r)}" for r in memory.scene_entities] or ["- (none)"]
    lines.append("Open threads:")
    lines += [f"- {t.id}: {t.description}" for t in memory.open_threads] or ["- (none)"]
    lines.append("Related memories:")
    lines += [_hit_line(hit) for hit in memory.hits] or ["- (none)"]
    lines.append("Recent turns:")
    lines += [_turn_line(event) for event in recent] or ["- (none)"]
    return "\n".join(lines)


def _turn_line(event: Event) -> str:
    return f"- turn {event.turn}: {event.narration}"


def _hit_line(hit: EventRecord | EntityRecord) -> str:
    if isinstance(hit, EventRecord):
        return _turn_line(hit.event)
    return f"- {_entity_line(hit)}"


# Display names for the narrator input breakdown, in display order.
SECTION_INSTRUCTIONS = "instructions"
SECTION_PLAYER = "player input"
SECTION_SCENE = "scene"
SECTION_RULES = "rules result"
SECTION_ENTITIES = "entities"
SECTION_EVENTS = "retrieved events"
SECTION_THREADS = "open threads"


def _narrator_input(
    messages: Sequence[Message],
    slots: dict[str, str],
    memory: RetrievedMemory,
    recent: Sequence[Event],
    state: GameState,
) -> NarratorInput:
    """Estimate the size of each part of the narrator's input and list what it saw.

    Sizes use :func:`aigm.core.estimate_tokens` (characters ÷ 4). "Entities"
    covers present entities and entity search hits; "instructions" is
    everything that isn't a slot value (system prompt, headings, labels).
    "Retrieved events" covers search hits and the recent turns.
    """
    entity_text = [_entity_line(r) for r in memory.scene_entities]
    entity_text += [_hit_line(h) for h in memory.hits if isinstance(h, EntityRecord)]
    events = [h.event for h in memory.hits if isinstance(h, EventRecord)] + list(recent)
    event_text = [_turn_line(e) for e in events]
    thread_text = [f"{t.id}: {t.description}" for t in memory.open_threads]
    sizes = {
        SECTION_PLAYER: estimate_tokens(slots["player_input"]),
        SECTION_SCENE: estimate_tokens(slots["scene"]),
        SECTION_RULES: estimate_tokens(slots["brief"]),
        SECTION_ENTITIES: estimate_tokens("\n".join(entity_text)),
        SECTION_EVENTS: estimate_tokens("\n".join(event_text)),
        SECTION_THREADS: estimate_tokens("\n".join(thread_text)),
    }
    total = estimate_tokens("".join(m["content"] for m in messages))
    sections = {SECTION_INSTRUCTIONS: max(total - sum(sizes.values()), 0), **sizes}

    # Display titles: the proper name, else the label (D-025).
    names: dict[str, str] = {}
    for record in (*memory.scene_entities, *memory.hits):
        if isinstance(record, EntityRecord):
            title = entity_title(record.entity.attrs)
            if title:
                names[record.entity.id] = title
    for eid in [*state.scene.present, *([state.scene.location] if state.scene.location else [])]:
        title = entity_title(state.entities[eid].attrs) if eid in state.entities else None
        if title:
            names[eid] = title
    return NarratorInput(
        sections=sections,
        location=state.scene.location,
        present=tuple(state.scene.present),
        memory_turns=tuple(e.turn for e in events),
        memory_entities=tuple(h.entity.id for h in memory.hits if isinstance(h, EntityRecord)),
        open_threads=tuple(t.description or t.id for t in memory.open_threads),
        names=names,
    )


def _entity_line(record: EntityRecord) -> str:
    """One entity for the narrator, with its proper name and label marked (D-025).

    ``name: none yet`` tells the narrator that the label is only a description,
    so a character asked for their name can give one. Entities without a label
    (older records, player characters) keep only their ``name`` marking.
    """
    entity = record.entity
    name, label = entity_name(entity.attrs), entity_label(entity.attrs)
    marked = (NAME_KEY, LABEL_KEY) if name or label else ()
    attrs = {k: v for k, v in entity.attrs.items() if k not in marked}
    if entity.kind == "place":
        attrs.pop("description", None)  # Place descriptions are supplied in the scene chain.
        if entity.scale is not None:
            attrs["scale"] = entity.scale
    marks = []
    if name or label:
        marks.append(f"name: {name}" if name else "name: none yet")
    if label:
        marks.append(f"label: {label}")
    head = f"{entity.id} ({entity.kind})" + (f" [{'; '.join(marks)}]" if marks else "")
    return f"{head}: " + json.dumps(attrs, sort_keys=True)

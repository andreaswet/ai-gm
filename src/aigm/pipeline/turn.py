"""The turn loop: intent → resolve → apply → retrieve → narrate → extract → persist.

See docs/design/01-architecture.md and docs/decisions/D-008-turn-pipeline.md.

Only two things change state here (golden rule 4): the ruleset's resolution
deltas and the extractor's proposed deltas, and both must pass
``ruleset.validate_delta`` and :func:`aigm.core.apply_delta` before they touch
the state. Entities are saved to memory only from the resulting state, never
straight from model output.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from string import Template
from typing import Any, Protocol

from aigm.core import DeltaError, Entity, Event, GameState, LLMCall, Scene, apply_delta
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Message, Provider, Usage
from aigm.memory import EntityRecord, EventRecord, RetrievedMemory
from aigm.ruleset import JSON, Action, Resolution, Ruleset, StateDelta

log = logging.getLogger(__name__)

FREEFORM = "freeform"
ROLES = ("intent", "narrator", "extractor")
NO_MECHANICS = "No mechanics apply; nothing was rolled and nothing changed."

# Extractor output: proposed new facts only. See D-008 for why only "create".
EXTRACTOR_OPS = ("create",)
EXTRACTOR_SCHEMA: JSON = {
    "type": "object",
    "required": ["deltas"],
    "properties": {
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
        }
    },
}


class TurnError(RuntimeError):
    """The turn could not be completed; nothing was persisted."""


class Memory(Protocol):
    """The part of :class:`aigm.memory.MemoryStore` the pipeline uses."""

    def save_event(self, event: Event, *, tokens: int = 0, cost: float = 0.0) -> None: ...

    def save_entity(self, entity: Entity, *, last_seen_turn: int) -> None: ...

    def retrieve(self, scene: Scene, query: str, k: int) -> RetrievedMemory: ...


@dataclass(frozen=True)
class PromptTemplate:
    """A system and a user message with ``$slot`` placeholders (``string.Template``)."""

    system: str
    user: str

    def render(self, **slots: str) -> list[Message]:
        return [
            {"role": "system", "content": Template(self.system).substitute(slots)},
            {"role": "user", "content": Template(self.user).substitute(slots)},
        ]


@dataclass(frozen=True)
class TurnPrompts:
    """Templates for the three model roles. Slots are listed in D-008.

    intent:    $player_input $actor $scene $action_schema
    narrator:  $player_input $scene $brief $memory
    extractor: $narration $scene $entities
    """

    intent: PromptTemplate
    narrator: PromptTemplate
    extractor: PromptTemplate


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

        # 1. Intent
        intent = self._call(
            "intent",
            self.prompts.intent.render(
                player_input=player_input,
                actor=self.player_id,
                scene=scene_text,
                action_schema=json.dumps(self.ruleset.action_schema(), sort_keys=True),
            ),
            calls,
            json_schema=self._intent_schema(),
        )
        action = self._parse_action(intent.text)

        # 2. Resolve (deterministic, seeded)
        resolution: Resolution | None = None
        if action is not None:
            try:
                resolution = self.ruleset.resolve(action, state.to_json(), dice)
            except (KeyError, ValueError, TypeError) as exc:
                # The model named an action the rules can't resolve (unknown
                # kind, missing target...). Narrate it as freeform instead.
                log.warning(
                    "turn %d: cannot resolve %r (%r); treating as freeform", turn, action, exc
                )
                action, dice = None, Dice(seed)

        # 3. Apply resolution deltas
        new_state = state.copy()
        new_state.turn = turn
        for delta in resolution.deltas if resolution else []:
            new_state, reason = self._apply_checked(new_state, delta)
            if reason is not None:
                raise TurnError(f"ruleset {self.ruleset.id!r} produced a bad delta: {reason}")

        # 4. Retrieve memory for this scene
        brief = self.ruleset.narration_brief(resolution) if resolution else NO_MECHANICS
        query = " ".join([player_input, resolution.summary if resolution else ""])
        memory = self.memory.retrieve(new_state.scene, query, self.retrieve_k)

        # 5. Narrate (prose only; cannot change state)
        narration = self._call(
            "narrator",
            self.prompts.narrator.render(
                player_input=player_input,
                scene=_render_scene(new_state),
                brief=brief,
                memory=_render_memory(memory),
            ),
            calls,
        ).text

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
        dropped: list[DroppedDelta] = []
        for proposal in _proposals(extraction.text, dropped):
            delta, reason = _parse_delta(proposal)
            if delta is not None:
                new_state, reason = self._apply_checked(new_state, delta)
                if reason is None:
                    extracted.append(delta)
                    continue
            log.warning("turn %d: dropped extracted delta %r: %s", turn, proposal, reason)
            dropped.append(DroppedDelta(proposal, reason or "invalid"))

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
        for entity in _changed_entities(state, new_state):
            self.memory.save_entity(entity, last_seen_turn=turn)
        self.memory.save_event(event, tokens=usage.total_tokens, cost=usage.cost_usd)
        return TurnResult(new_state, event, usage, dropped)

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
        return {
            "type": "object",
            "required": ["kind"],
            "properties": {
                "kind": {"type": "string"},
                "actor": {"type": "string"},
                "params": {"type": "object"},
            },
            "anyOf": [
                self.ruleset.action_schema(),
                {"properties": {"kind": {"const": FREEFORM}}},
            ],
        }

    def _parse_action(self, text: str) -> Action | None:
        """Turn intent JSON into an Action, or ``None`` for freeform/unusable output.

        Whether the action is legal is for ``ruleset.resolve`` to decide.
        """
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            log.warning("intent output is not JSON; treating turn as freeform: %r", text)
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

    def _apply_checked(self, state: GameState, delta: StateDelta) -> tuple[GameState, str | None]:
        """Validate then apply. Returns the new state, or the old one and a reason."""
        if not self.ruleset.validate_delta(delta, state.to_json()):
            return state, "rejected by ruleset.validate_delta"
        try:
            return apply_delta(state, delta), None
        except DeltaError as exc:
            return state, f"cannot apply: {exc}"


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


def _proposals(text: str, dropped: list[DroppedDelta]) -> list[Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        log.warning("extractor output is not JSON; no facts extracted: %r", text)
        dropped.append(DroppedDelta(text, "extractor output is not JSON"))
        return []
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


def _render_scene(state: GameState) -> str:
    scene = state.scene
    return json.dumps(
        {
            "location": scene.location,
            "present": scene.present,
            "summary": scene.summary,
            "turn": state.turn,
        },
        sort_keys=True,
    )


def _render_memory(memory: RetrievedMemory) -> str:
    lines = ["Present:"]
    lines += [f"- {_entity_line(r)}" for r in memory.scene_entities] or ["- (none)"]
    lines.append("Open threads:")
    lines += [f"- {t.id}: {t.description}" for t in memory.open_threads] or ["- (none)"]
    lines.append("Related memories:")
    for hit in memory.hits:
        if isinstance(hit, EventRecord):
            lines.append(f"- turn {hit.event.turn}: {hit.event.narration}")
        else:
            lines.append(f"- {_entity_line(hit)}")
    if not memory.hits:
        lines.append("- (none)")
    return "\n".join(lines)


def _entity_line(record: EntityRecord) -> str:
    return f"{record.entity.id} ({record.entity.kind}): " + json.dumps(
        record.entity.attrs, sort_keys=True
    )

"""Events: the permanent record of what happened on a turn.

An event carries everything needed to replay the turn: the seed, the parsed
action, the resolution (with its deltas), the dice log, every LLM call's output
(LLM text cannot be reproduced from a seed) and the extracted deltas that were
applied.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from aigm.dice import Roll
from aigm.ruleset import JSON, Action, Foe, Resolution, StateDelta


@dataclass(frozen=True)
class LLMCall:
    """One model call made during a turn: which role made it, and what came back."""

    role: str  # "intent" | "narrator" | "extractor"
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


@dataclass(frozen=True)
class Leg:
    """What the ruleset alone resolved between two turns: a stretch travelled (D-238), or
    with ``gear`` a thing moved on the Inventory page (D-250)."""

    resolution: Resolution
    rolls: tuple[Roll, ...] = ()
    gear: bool = False

    def to_json(self) -> JSON:
        data: JSON = {
            "resolution": resolution_to_json(self.resolution),
            "rolls": [roll_to_json(r) for r in self.rolls],
        }
        return {**data, "gear": True} if self.gear else data

    @classmethod
    def from_json(cls, data: JSON) -> Leg:
        return cls(
            resolution_from_json(data["resolution"]),
            tuple(roll_from_json(r) for r in data.get("rolls", [])),
            data.get("gear") is True,
        )


@dataclass
class Event:
    turn: int
    seed: int
    player_input: str = ""
    action: Action | None = None
    resolution: Resolution | None = None
    narration: str = ""
    rolls: list[Roll] = field(default_factory=list)
    llm_calls: list[LLMCall] = field(default_factory=list)
    extracted: list[StateDelta] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    """What code refused that the story may have shown, for the next turn (#867)."""
    legs: list[Leg] = field(default_factory=list)
    """What the party travelled, and the gear they moved, after this turn and before the
    next one, in order (D-238, D-250)."""

    @property
    def sailed(self) -> list[Leg]:
        """The stretches travelled, without the gear moved."""
        return [leg for leg in self.legs if not leg.gear]

    def to_json(self) -> JSON:
        data: JSON = {
            "turn": self.turn,
            "seed": self.seed,
            "player_input": self.player_input,
            "action": action_to_json(self.action) if self.action else None,
            "resolution": resolution_to_json(self.resolution) if self.resolution else None,
            "narration": self.narration,
            "rolls": [roll_to_json(r) for r in self.rolls],
            "llm_calls": [llm_call_to_json(c) for c in self.llm_calls],
            "extracted": [delta_to_json(d) for d in self.extracted],
        }
        if self.refused:
            data["refused"] = list(self.refused)
        if self.legs:
            data["legs"] = [leg.to_json() for leg in self.legs]
        return data

    @classmethod
    def from_json(cls, data: JSON) -> Event:
        return cls(
            turn=int(data["turn"]),
            seed=int(data["seed"]),
            player_input=data.get("player_input", ""),
            action=action_from_json(data["action"]) if data.get("action") else None,
            resolution=(
                resolution_from_json(data["resolution"]) if data.get("resolution") else None
            ),
            narration=data.get("narration", ""),
            rolls=[roll_from_json(r) for r in data.get("rolls", [])],
            llm_calls=[llm_call_from_json(c) for c in data.get("llm_calls", [])],
            extracted=[delta_from_json(d) for d in data.get("extracted", [])],
            refused=[str(r) for r in data.get("refused", [])],
            legs=[Leg.from_json(leg) for leg in data.get("legs", [])],
        )


def action_to_json(a: Action) -> JSON:
    data: JSON = {"kind": a.kind, "actor": a.actor, "params": a.params}
    if a.foes:
        data["foes"] = [_foe_to_json(f) for f in a.foes]
    if a.route is not None:
        data["route"] = a.route  # the map's way there, so a replay sails as far (D-217)
    if a.waters is not None:
        data["waters"] = a.waters  # the chart there, so a replay gets the same shore (D-252)
    return data


def action_from_json(d: JSON) -> Action:
    return Action(
        kind=d["kind"],
        actor=d["actor"],
        params=dict(d.get("params", {})),
        foes=tuple(
            Foe(f["id"], f.get("danger"), f.get("creature"), f.get("kind"), f.get("distance", 0))
            for f in d.get("foes", [])
        ),
        route=dict(d["route"]) if isinstance(d.get("route"), dict) else None,
        waters=dict(d["waters"]) if isinstance(d.get("waters"), dict) else None,
    )


def _foe_to_json(f: Foe) -> JSON:
    """A foe as the event log keeps it; the creature word, kind and distance only when there
    is one (D-049, D-054, issue #620)."""
    data: JSON = {"id": f.id, "danger": f.danger}
    if f.creature is not None:
        data["creature"] = f.creature
    if f.kind is not None:
        data["kind"] = f.kind
    if f.distance:
        data["distance"] = f.distance
    return data


def delta_to_json(d: StateDelta) -> JSON:
    return {"op": d.op, "target": d.target, "path": d.path, "value": d.value}


def delta_from_json(d: JSON) -> StateDelta:
    return StateDelta(op=d["op"], target=d["target"], path=d.get("path", ""), value=d.get("value"))


def resolution_to_json(r: Resolution) -> JSON:
    return {
        "success": r.success,
        "summary": r.summary,
        "deltas": [delta_to_json(d) for d in r.deltas],
        "details": r.details,
    }


def resolution_from_json(d: JSON) -> Resolution:
    return Resolution(
        success=bool(d["success"]),
        summary=d["summary"],
        deltas=[delta_from_json(x) for x in d.get("deltas", [])],
        details=dict(d.get("details", {})),
    )


def roll_to_json(r: Roll) -> JSON:
    return {"label": r.label, "sides": r.sides, "results": list(r.results)}


def roll_from_json(d: JSON) -> Roll:
    return Roll(label=d.get("label", ""), sides=int(d["sides"]), results=tuple(d["results"]))


def llm_call_to_json(c: LLMCall) -> JSON:
    return {
        "role": c.role,
        "text": c.text,
        "input_tokens": c.input_tokens,
        "output_tokens": c.output_tokens,
        "cost_usd": c.cost_usd,
    }


def llm_call_from_json(d: JSON) -> LLMCall:
    return LLMCall(
        role=d["role"],
        text=d["text"],
        input_tokens=int(d.get("input_tokens", 0)),
        output_tokens=int(d.get("output_tokens", 0)),
        cost_usd=float(d.get("cost_usd", 0.0)),
    )


CHARS_PER_TOKEN = 4
"""Rough size estimate used for the narrator input breakdown: characters ÷ 4."""


def estimate_tokens(text: str) -> int:
    """Approximate token count of ``text`` (characters ÷ 4, rounded up)."""
    return -(-len(text) // CHARS_PER_TOKEN)


@dataclass(frozen=True)
class NarratorInput:
    """What the narrator was sent on one turn, for the human to inspect.

    Kept beside the event, not in it: it describes retrieval, which depends on
    the memory store, so it is not part of the replay record (D-008).
    ``sections`` maps a prompt section to its estimated size in tokens
    (:func:`estimate_tokens`). ``names`` maps entity IDs to display titles:
    the proper name, else the label (D-025).
    """

    sections: dict[str, int]
    location: str | None = None
    present: tuple[str, ...] = ()
    memory_turns: tuple[int, ...] = ()
    memory_entities: tuple[str, ...] = ()
    names: dict[str, str] = field(default_factory=dict)

    def to_json(self) -> JSON:
        return {
            "sections": dict(self.sections),
            "location": self.location,
            "present": list(self.present),
            "memory_turns": list(self.memory_turns),
            "memory_entities": list(self.memory_entities),
            "names": dict(self.names),
        }

    @classmethod
    def from_json(cls, data: JSON) -> NarratorInput:
        return cls(
            sections={str(k): int(v) for k, v in data.get("sections", {}).items()},
            location=data.get("location"),
            present=tuple(data.get("present", [])),
            memory_turns=tuple(int(t) for t in data.get("memory_turns", [])),
            memory_entities=tuple(data.get("memory_entities", [])),
            names={str(k): str(v) for k, v in data.get("names", {}).items()},
        )

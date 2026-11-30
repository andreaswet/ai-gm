"""Events: the permanent record of what happened on a turn.

An event carries everything needed to replay the turn: the seed, the parsed
action, the resolution (with its deltas), the dice log, every LLM call's output
(LLM text cannot be reproduced from a seed) and the extracted deltas that were
applied.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from aigm.dice import Roll
from aigm.ruleset import JSON, Action, Resolution, StateDelta


@dataclass(frozen=True)
class LLMCall:
    """One model call made during a turn: which role made it, and what came back."""

    role: str  # "intent" | "narrator" | "extractor"
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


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

    def to_json(self) -> JSON:
        return {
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
        )


def action_to_json(a: Action) -> JSON:
    return {"kind": a.kind, "actor": a.actor, "params": a.params}


def action_from_json(d: JSON) -> Action:
    return Action(kind=d["kind"], actor=d["actor"], params=dict(d.get("params", {})))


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

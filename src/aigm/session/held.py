"""A turn that waits for a player: a throw or a choice (D-412).

Only what went into the turn is kept, never a half-played one. To go on, the turn is run
again from its start with the same seed, the AI's replies so far and the player's picks and
throws, up to the next point where it must wait. So the save holds all it takes, and a
restart loses nothing.
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from aigm.core import GameState
from aigm.dice import Throw, ThrowNeeded, Throws, TurnChanged
from aigm.llm.provider import Completion, CompletionError, Message, Provider, Usage
from aigm.pipeline import Providers, TurnPipeline, TurnResult, Waiting
from aigm.ruleset import JSON, IntentError, Pick


@dataclass(frozen=True)
class Held:
    """What went into a turn so far."""

    turn: int
    seed: int
    text: str
    actor: str | None = None
    pressed: tuple[str, str | None] | None = None
    """The ruleset's button that the player pressed, and its option."""
    heroes: tuple[str, ...] | None = None
    """The player characters the sender may act for; ``None`` for all (D-410)."""
    throwing: bool = False
    """The players throw for their heroes; otherwise every roll is made at once."""
    picks: tuple[Pick | None, ...] = ()
    replies: tuple[JSON, ...] = ()
    throws: tuple[Throw, ...] = ()
    roles: tuple[str, ...] = ()
    """The AI roles that were on: a turn goes another way without one of them."""
    started: str = field(default_factory=lambda: secrets.token_hex(8))
    """Made anew each time a turn is started, so that a late press meant for one that was
    dropped or undone can't land on the same words played again. Not a game roll."""

    def to_json(self) -> JSON:
        return asdict(self)

    @property
    def throw_id(self) -> str:
        """Names the throw that comes next, in this start of the turn alone."""
        return f"{self.started}-{len(self.throws) + 1}"

    @classmethod
    def from_json(cls, row: JSON) -> Held:
        heroes, pressed = row["heroes"], row["pressed"]
        return cls(
            **{
                **row,
                "pressed": pressed and tuple(pressed),
                "heroes": None if heroes is None else tuple(heroes),
                "picks": tuple(pick and Pick(**pick) for pick in row["picks"]),
                "replies": tuple(row["replies"]),
                "roles": tuple(row["roles"]),
                "throws": tuple(
                    Throw(**{**t, "results": t["results"] and tuple(t["results"])})
                    for t in row["throws"]
                ),
            }
        )


@dataclass
class _Replies:
    """The AI's replies so far, given back in order before anything new is asked."""

    kept: list[JSON]
    at: int = 0

    def ask(
        self, role: str, provider: Provider, messages: Sequence[Message], schema: JSON | None
    ) -> Completion:
        if self.at < len(self.kept):
            row = self.kept[self.at]
            self.at += 1
            if row["role"] != role:
                raise TurnChanged
            usage = Usage(**row["usage"])
            if row["error"] is not None:  # it failed then, and the turn went on without it
                raise CompletionError(row["error"], usage)
            return Completion(row["text"], usage)
        row = {"role": role, "text": "", "usage": asdict(Usage(0, 0, 0.0)), "error": None}
        self.at += 1
        try:
            done = provider.complete(messages, json_schema=schema)
        except Exception as exc:
            self.kept.append({**row, "error": str(exc)})
            raise
        self.kept.append({**row, "text": done.text, "usage": asdict(done.usage)})
        return done


class _Silent:
    """Asked only if the turn has changed, since bringing one back needs no new reply."""

    def complete(
        self, messages: Sequence[Message], *, json_schema: JSON | None = None
    ) -> Completion:
        raise TurnChanged


def silent(held: Held) -> Providers:
    """For bringing a waiting turn back to where it waited: the roles it had, all silent."""
    return Providers(**{role: _Silent() for role in held.roles})


@dataclass
class _Kept:
    """One AI role whose replies are kept."""

    role: str
    provider: Provider
    replies: _Replies = field(repr=False)

    def complete(
        self, messages: Sequence[Message], *, json_schema: JSON | None = None
    ) -> Completion:
        return self.replies.ask(self.role, self.provider, messages, json_schema)


def play(
    held: Held,
    pipeline: TurnPipeline,
    state: GameState,
    *,
    new_pick: bool = False,
    waits: bool = False,
) -> tuple[Held, TurnResult | Waiting | ThrowNeeded]:
    """Run the turn to its end or to where it must wait, and what to keep if it waits.

    With ``new_pick`` the last pick is one the turn has not seen yet. Raises ``IntentError``
    for a button or a new pick that isn't offered, and ``TurnChanged``, with nothing saved,
    when the turn no longer plays as it did; with ``waits`` it must also stop again."""
    replies = _Replies(list(held.replies))
    providers: dict[str, Any] = {
        role: provider and _Kept(role, provider, replies)
        for role, provider in vars(pipeline.providers).items()
    }
    pipeline.providers = replace(pipeline.providers, **providers)
    pipeline.heroes = held.heroes
    throws = Throws(state.pcs(pipeline.player_id), held.throws)
    pipeline.throws = throws if held.throwing else None
    picked = 0

    def check() -> None:
        """All that went into the turn must have been used again."""
        throws.check()
        if replies.at < len(held.replies) or picked < len(held.picks):
            raise TurnChanged

    def before_save() -> None:
        check()
        if waits:
            raise TurnChanged

    pipeline.before_save = before_save
    result: TurnResult | Waiting | ThrowNeeded
    may_refuse = not (held.picks or held.replies or held.throws)  # the turn's first run
    try:
        action = None
        if held.pressed is not None and held.actor is not None:
            action = pipeline.ruleset.press(held.actor, *held.pressed, state.to_json())
        result = pipeline.start(held.text, state, held.seed, held.actor, action)
        for i, pick in enumerate(held.picks, 1):
            if isinstance(result, TurnResult):
                raise TurnChanged
            picked = i
            may_refuse = new_pick and i == len(held.picks)
            result = pipeline.resume(result, pick)
    except ThrowNeeded as stop:
        result = stop
    except IntentError as exc:
        if may_refuse:
            raise
        raise TurnChanged from exc
    check()
    held = replace(
        held,
        replies=tuple(replies.kept),
        throws=tuple(throws.made),
        roles=tuple(role for role, provider in providers.items() if provider),
    )
    return held, result

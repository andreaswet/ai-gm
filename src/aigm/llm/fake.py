"""Scripted completions for tests and offline use."""

from collections import deque
from collections.abc import Iterable, Sequence
from copy import deepcopy
from dataclasses import dataclass

from aigm.ruleset import JSON

from .provider import Completion, Message


@dataclass(frozen=True)
class Request:
    messages: tuple[Message, ...]
    json_schema: JSON | None


class FakeProvider:
    def __init__(self, completions: Iterable[Completion] = ()) -> None:
        self._completions = deque(completions)
        self.calls: list[Request] = []

    def complete(
        self, messages: Sequence[Message], *, json_schema: JSON | None = None
    ) -> Completion:
        self.calls.append(Request(deepcopy(tuple(messages)), deepcopy(json_schema)))
        if not self._completions:
            raise RuntimeError("FakeProvider has no scripted completion left")
        return self._completions.popleft()

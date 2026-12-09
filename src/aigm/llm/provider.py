"""Shared request, response, and pricing types."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Literal, Protocol, TypedDict

from aigm.ruleset import JSON


class Message(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    cost_usd: float

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True)
class Pricing:
    """USD rates per million tokens, before discounts or surcharges.

    Prompt-cache reads and writes cost the input rate unless their own rates are set.
    ``input_tokens`` passed to ``usage`` counts every prompt token, cached ones included.
    """

    input_per_million: float
    output_per_million: float
    cache_read_per_million: float | None = None
    cache_write_per_million: float | None = None

    def __post_init__(self) -> None:
        for rate in (
            self.input_per_million,
            self.output_per_million,
            self.cache_read_per_million,
            self.cache_write_per_million,
        ):
            if rate is not None and (not isfinite(rate) or rate < 0):
                raise ValueError("Token rates must be finite and nonnegative")

    def usage(
        self,
        input_tokens: int,
        output_tokens: int,
        *,
        cache_read_tokens: int = 0,
        cache_write_tokens: int = 0,
    ) -> Usage:
        if cache_read_tokens + cache_write_tokens > input_tokens:
            raise ValueError("Cached tokens are part of input_tokens")
        read = self.input_per_million
        if self.cache_read_per_million is not None:
            read = self.cache_read_per_million
        write = self.input_per_million
        if self.cache_write_per_million is not None:
            write = self.cache_write_per_million
        uncached = input_tokens - cache_read_tokens - cache_write_tokens
        cost = (
            uncached * self.input_per_million
            + cache_read_tokens * read
            + cache_write_tokens * write
            + output_tokens * self.output_per_million
        ) / 1_000_000
        return Usage(input_tokens, output_tokens, cost)


@dataclass(frozen=True)
class Completion:
    """Text, or serialized JSON for a schema request, with usage for the call."""

    text: str
    usage: Usage


class Provider(Protocol):
    def complete(
        self, messages: Sequence[Message], *, json_schema: JSON | None = None
    ) -> Completion:
        """Request text or a JSON object. Callers validate structured responses."""


class CompletionError(RuntimeError):
    """The vendor returned no usable completion or omitted usage.

    Zero usage represents unavailable accounting when the vendor omits it.
    """

    def __init__(self, message: str, usage: Usage) -> None:
        super().__init__(message)
        self.usage = usage

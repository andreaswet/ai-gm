"""Load versioned system and user prompt templates."""

import re
from dataclasses import dataclass
from importlib.resources import files
from importlib.resources.abc import Traversable
from string import Template

from .provider import Message

CACHE_MARK = "\n=== cache ===\n"
"""A line in a prompt's user text: the text above it is sent as its own message, which the
Anthropic adapter caches. Put slots that change rarely above it and the rest below."""


@dataclass(frozen=True)
class PromptTemplate:
    """System instructions and a user message with text slots."""

    system: str
    user: str

    def render(self, **slots: str) -> list[Message]:
        """Render the system message and the user text, raising KeyError if a required slot
        is missing. User text with a ``CACHE_MARK`` becomes two user messages."""
        parts = self.user.split(CACHE_MARK)
        if len(parts) > 1:
            parts = [part.strip() for part in parts]
        return [
            {"role": "system", "content": self.system},
            *({"role": "user", "content": Template(p).substitute(slots)} for p in parts),
        ]


def load_fragment(name: str, version: int, folder: Traversable | None = None) -> str:
    """A named revision of a prompt part that code adds to another prompt, as text. A game
    keeps its own in a ``folder`` of its own."""
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", name) or type(version) is not int or version < 1:
        raise ValueError("Expected a lowercase prompt name and a positive integer version")
    filename = f"{name}.v{version}.md"
    folder = files("aigm.llm._prompt_data") if folder is None else folder
    return folder.joinpath(filename).read_text(encoding="utf-8").strip()


def load_prompt(name: str, version: int, folder: Traversable | None = None) -> PromptTemplate:
    """Load a named revision. Unknown revisions raise FileNotFoundError."""
    source = load_fragment(name, version, folder)
    filename = f"{name}.v{version}.md"
    system, separator, user = source.partition("\n---\n")
    if not separator or not system.strip() or not user.strip():
        raise ValueError(f"{filename} must contain system and user text separated by ---")
    return PromptTemplate(system=system.strip(), user=user.strip())

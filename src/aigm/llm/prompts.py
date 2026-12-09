"""Load versioned system and user prompt templates."""

import re
from dataclasses import dataclass
from importlib.resources import files
from string import Template

from .provider import Message


@dataclass(frozen=True)
class PromptTemplate:
    """System instructions and a user message with text slots."""

    system: str
    user: str

    def render(self, **slots: str) -> list[Message]:
        """Render two messages, raising KeyError if a required slot is missing."""
        return [
            {"role": "system", "content": self.system},
            {"role": "user", "content": Template(self.user).substitute(slots)},
        ]


def load_fragment(name: str, version: int) -> str:
    """A named revision of a prompt part that code adds to another prompt, as text."""
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", name) or type(version) is not int or version < 1:
        raise ValueError("Expected a lowercase prompt name and a positive integer version")
    filename = f"{name}.v{version}.md"
    return files("aigm.llm._prompt_data").joinpath(filename).read_text(encoding="utf-8").strip()


def load_prompt(name: str, version: int) -> PromptTemplate:
    """Load a named revision. Unknown revisions raise FileNotFoundError."""
    source = load_fragment(name, version)
    filename = f"{name}.v{version}.md"
    system, separator, user = source.partition("\n---\n")
    if not separator or not system.strip() or not user.strip():
        raise ValueError(f"{filename} must contain system and user text separated by ---")
    return PromptTemplate(system=system.strip(), user=user.strip())

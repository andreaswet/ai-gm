"""The pirate game's own prompt parts, as versioned files beside this one (D-383)."""

from importlib.resources import files

from aigm import llm
from aigm.llm import PromptTemplate


def load_fragment(name: str, version: int) -> str:
    return llm.load_fragment(name, version, files(__name__))


def load_prompt(name: str, version: int) -> PromptTemplate:
    return llm.load_prompt(name, version, files(__name__))

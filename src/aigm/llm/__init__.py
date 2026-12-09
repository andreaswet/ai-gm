"""Provider interface, built-in adapters, model selection, and prompt templates."""

from .anthropic import AnthropicProvider
from .config import ModelSpec, load_models
from .fake import FakeProvider
from .openai import OpenAIProvider
from .prompts import PromptTemplate, load_fragment, load_prompt
from .provider import Completion, CompletionError, Message, Pricing, Provider, Usage

__all__ = [
    "AnthropicProvider",
    "Completion",
    "CompletionError",
    "FakeProvider",
    "Message",
    "ModelSpec",
    "OpenAIProvider",
    "Pricing",
    "PromptTemplate",
    "Provider",
    "Usage",
    "load_models",
    "load_fragment",
    "load_prompt",
]

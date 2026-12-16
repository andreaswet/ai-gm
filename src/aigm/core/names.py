"""How an entity is called: its proper ``name`` and its descriptive ``label``.

``name`` is a proper name ("Brannoc", "The Cold Anvil"), present only once the
story gives one. ``label`` is a short description ("the smith", "the tavern").
Entities stored before labels existed may have only a ``name``. See D-025.
"""

from __future__ import annotations

from aigm.ruleset import JSON

NAME_KEY = "name"
LABEL_KEY = "label"


def _text(attrs: JSON, key: str) -> str | None:
    value = attrs.get(key)
    return value if isinstance(value, str) and value.strip() else None


def entity_name(attrs: JSON) -> str | None:
    """The entity's proper name, if the story has given one."""
    return _text(attrs, NAME_KEY)


def entity_label(attrs: JSON) -> str | None:
    """The entity's short description, if it has one."""
    return _text(attrs, LABEL_KEY)


def entity_title(attrs: JSON) -> str | None:
    """What to call the entity: its name, else its label, else None."""
    return entity_name(attrs) or entity_label(attrs)


def display_name(entity_id: str, title: str | None) -> str:
    """An entity as "Title (id)", or just its ID when it has no other title."""
    return f"{title} ({entity_id})" if title and title != entity_id else entity_id


def initial(title: str) -> str:
    """The letter on a badge for ``title``: "the smith" gives "S", not "T" (issue #453)."""
    words = title.split()
    if len(words) > 1 and words[0].lower() in ("the", "a", "an"):
        words = words[1:]
    return words[0][:1].upper() if words else ""

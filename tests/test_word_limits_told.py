"""The models are told the word limits code checks (evening play-test, 2026-12-21).

Brenna's and Osk's sheets were refused twice each for a ``looks`` over 30 words and never
saved, because the schema never said 30.
"""

from aigm.pipeline.appointments import APPOINTMENT_SCHEMAS
from aigm.pipeline.appointments import LIMITS as DUE
from aigm.pipeline.minds import MIND_LIMIT, MINDS_SCHEMA
from aigm.pipeline.people import FIRST, LIMITS, MORE, MORE_SCHEMA, SHEET_SCHEMA
from aigm.pipeline.promises import LIMITS as PROMISED
from aigm.pipeline.promises import PROMISE_SCHEMAS


def _told(field: dict) -> str:
    return field.get("description", "")


def test_sheet_fields_carry_their_word_limit() -> None:
    for key in (*FIRST, "secret"):
        assert _told(SHEET_SCHEMA["properties"][key]) == f"At most {LIMITS[key]} words."
    for key in MORE:
        assert _told(MORE_SCHEMA["properties"][key]) == f"At most {LIMITS[key]} words."


def test_mind_promise_and_appointment_texts_carry_their_word_limit() -> None:
    assert str(MIND_LIMIT) in _told(MINDS_SCHEMA["items"]["properties"]["mind"])
    made = PROMISE_SCHEMAS["promises_made"]["items"]["properties"]
    assert str(PROMISED["what"]) in _told(made["what"])
    due = APPOINTMENT_SCHEMAS["appointments"]["items"]["properties"]
    assert str(DUE["what"]) in _told(due["what"])


def test_the_intent_model_is_told_who_gets_a_mind_line() -> None:
    """In one play-test 23 of 32 refused proposals were minds of unnamed people (#833)."""
    told = _told(MINDS_SCHEMA)
    assert "listed under People here, by their ID" in told and "without a name" in told

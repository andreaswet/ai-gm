"""The extractor's tool is the same every turn so its cached prompt holds (D-150)."""

from aigm.pipeline.minds import EXTRACTOR_OUTPUT
from aigm.pipeline.prepared import Rumor, rumors_heard_schema
from aigm.pipeline.turn import (
    OPTIONAL_FIELDS,
    _only_offered,
    _open_fields,
    extractor_tool,
)


def test_the_tool_holds_every_field_and_marks_the_optional_ones() -> None:
    own = {"cargo": {"type": "array", "description": "What is in the hold."}}  # a game's (D-383)
    fields = extractor_tool(own)["properties"]
    assert EXTRACTOR_OUTPUT["properties"].items() <= fields.items()
    for name in (*OPTIONAL_FIELDS, *own):
        assert "fields open this turn" in fields[name]["description"]
    assert "cargo" not in extractor_tool({})["properties"]


def test_fields_not_open_this_turn_are_dropped() -> None:
    output = {"facts": [], "bond_acts": [{"by": "a"}], "law": {"x": 1}}
    kept = _only_offered(output, {"law": OPTIONAL_FIELDS["law"]}, {})
    assert kept == {"facts": [], "law": {"x": 1}}
    assert _only_offered({"cargo": 1}, {}, {"cargo": {}}) == {}
    assert _only_offered("not json", {}, {}) == "not json"


def test_the_message_names_open_fields_and_spells_out_narrowed_ones() -> None:
    assert _open_fields({}, {}).endswith("\n- none")
    rumor = rumors_heard_schema(Rumor("r1", "The mill burned", "mill"))
    text = _open_fields({"law": OPTIONAL_FIELDS["law"], "rumors_heard": rumor}, {})
    assert "\n- law\n" in text
    assert "The mill burned" in text and '"r1"' in text

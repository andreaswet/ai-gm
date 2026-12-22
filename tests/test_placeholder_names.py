"""A model's stand-in for a name is never saved as one (d20 evening play-test, #836)."""

from aigm.pipeline.extraction import _parse_delta


def test_a_new_person_with_a_placeholder_name_is_kept_by_their_label() -> None:
    value = {"kind": "character", "name": "__skip__", "label": "the cutpurse with a club"}
    delta, why = _parse_delta({"op": "create", "target": "cutpurse", "path": "", "value": value})
    assert why is None and delta is not None
    assert delta.value == {"kind": "character", "label": "the cutpurse with a club"}


def test_a_placeholder_set_as_a_name_is_refused_and_a_real_name_kept() -> None:
    for bad in ("__skip__", "???", "none_given"):
        delta, why = _parse_delta({"op": "create", "target": "x", "path": "name", "value": bad})
        assert delta is None and why is not None
    delta, why = _parse_delta({"op": "create", "target": "x", "path": "name", "value": "Osk"})
    assert why is None and delta is not None and delta.value == "Osk"

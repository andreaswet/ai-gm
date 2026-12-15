"""Places beyond a setting's map (D-141, issue #606)."""

import pytest

from aigm.core import Entity, GameState, Scene
from aigm.core.delta import DeltaError, PlaceLinkError, apply_delta, beyond
from aigm.pipeline.extraction import check_extracted
from aigm.ruleset import StateDelta


def _vale() -> GameState:
    """A mapped setting: the party is in a border town of the Outskirt region."""
    state = GameState(scene=Scene(location="town", present=["pc"]), has_map=True)
    state.add(Entity("pc", "character", {"name": "Ash"}))
    state.add(Entity("outskirt", "place", {"scale": "region", "description": "Hills."}))
    state.add(Entity("town", "place", {"scale": "location", "inside": "outskirt"}))
    return state


def _create(target: str, **attrs: object) -> StateDelta:
    return StateDelta("create", target, "", {"kind": "place", "description": "A place.", **attrs})


def test_a_mapped_setting_adds_a_region_only_beyond_the_map() -> None:
    with pytest.raises(DeltaError, match="cannot add a region"):
        apply_delta(_vale(), _create("far_lands", scale="region"))
    state = apply_delta(_vale(), _create("far_lands", scale="region", beyond=True))
    assert state.entities["far_lands"].attrs.get("inside") is None


def test_a_far_town_is_not_linked_into_the_border_region() -> None:
    near = apply_delta(_vale(), _create("hamlet", scale="location"))
    assert near.entities["hamlet"].attrs["inside"] == "outskirt"
    far = apply_delta(_vale(), _create("temple", scale="location", beyond=True))
    assert "inside" not in far.entities["temple"].attrs


def test_beyond_and_on_the_map_never_nest() -> None:
    state = apply_delta(_vale(), _create("temple", scale="location", beyond=True))
    with pytest.raises(PlaceLinkError):  # a beyond place inside a pack place
        apply_delta(state, _create("shrine", scale="location", beyond=True, inside="outskirt"))
    with pytest.raises(PlaceLinkError):  # a pack place moved inside a beyond place
        apply_delta(state, StateDelta("set", "town", "inside", "temple"))
    with pytest.raises(DeltaError, match="beyond is true or false"):
        apply_delta(state, _create("odd", scale="location", beyond="yes"))


def test_a_place_inside_one_beyond_the_map_is_beyond_too() -> None:
    state = apply_delta(_vale(), _create("temple", scale="location", beyond=True))
    state = apply_delta(state, StateDelta("set", "@scene", "location", "temple"))
    state = apply_delta(state, _create("crypt", scale="area"))
    crypt = state.entities["crypt"].attrs
    assert crypt["inside"] == "temple" and crypt["beyond"] is True


def test_the_setting_map_does_not_help_beyond_it() -> None:
    state = apply_delta(_vale(), _create("village", scale="location", beyond=True))
    assert state.to_json()["has_map"] is True
    state = apply_delta(state, StateDelta("set", "@scene", "location", "village"))
    assert state.beyond_map() and "has_map" not in state.to_json()
    state = apply_delta(state, StateDelta("set", "@scene", "location", "town"))
    assert state.to_json()["has_map"] is True


def test_new_places_made_while_beyond_are_beyond_unless_said_otherwise() -> None:
    state = apply_delta(_vale(), _create("temple", scale="location", beyond=True))
    state = apply_delta(state, StateDelta("set", "@scene", "location", "temple"))
    state = apply_delta(state, _create("village", scale="location"))
    assert state.entities["village"].attrs["beyond"] is True
    state = apply_delta(state, _create("ford", scale="location", beyond=False))
    assert not beyond(state.entities["ford"])


def test_the_extractor_cannot_move_a_place_off_the_map() -> None:
    delta = StateDelta("create", "outskirt", "beyond", True)
    assert "set when it is made" in (check_extracted(delta, _vale(), ["pc"]) or "")

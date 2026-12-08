import pytest

from aigm import registry
from aigm.core import DeltaError, Entity, GameState, Scene, apply_delta, apply_deltas
from aigm.dice import Dice
from aigm.ruleset import Action, StateDelta


def _state() -> GameState:
    s = GameState(scene=Scene(location="inn", present=["pc", "npc"]))
    s.add(Entity("pc", "character", {"name": "Ash", "hp": 10, "inv": ["rope"]}))
    s.add(Entity("npc", "character", {"name": "Guard", "stats": {"hp": 8}}))
    return s


def d(op, target, path="", value=None) -> StateDelta:
    return StateDelta(op, target, path, value)


# --- set ---


def test_set_top_level():
    s = apply_delta(_state(), d("set", "pc", "hp", 4))
    assert s.entities["pc"].attrs["hp"] == 4


def test_set_dotted_path():
    s = apply_delta(_state(), d("set", "npc", "stats.hp", 3))
    assert s.entities["npc"].attrs["stats"] == {"hp": 3}


def test_set_creates_intermediate_dicts():
    s = apply_delta(_state(), d("set", "pc", "status.poison.turns", 2))
    assert s.entities["pc"].attrs["status"] == {"poison": {"turns": 2}}


def test_set_through_non_dict_fails():
    with pytest.raises(DeltaError):
        apply_delta(_state(), d("set", "pc", "hp.max", 3))


def test_set_whole_entity_keeps_kind():
    s = apply_delta(_state(), d("set", "pc", "", {"name": "Ash", "hp": 1}))
    assert s.entities["pc"] == Entity("pc", "character", {"name": "Ash", "hp": 1})


def test_set_whole_entity_can_change_kind():
    s = apply_delta(_state(), d("set", "npc", "", {"kind": "item", "name": "Guard"}))
    assert s.entities["npc"].kind == "item"


def test_set_whole_entity_rejects_a_kind_that_is_not_allowed():
    with pytest.raises(DeltaError, match="entity kind 'dragon' is not allowed"):
        apply_delta(_state(), d("set", "npc", "", {"kind": "dragon", "name": "Guard"}))


def test_set_whole_entity_keeps_an_older_kind():
    state = _state()
    state.add(Entity("old", "npc", {"name": "Old"}))
    s = apply_delta(state, d("set", "old", "", {"name": "Older"}))
    assert s.entities["old"].kind == "npc"


def test_set_kind_by_path_rejected():
    with pytest.raises(DeltaError):
        apply_delta(_state(), d("set", "pc", "kind", "place"))


# --- add ---


def test_add_number():
    s = apply_delta(_state(), d("add", "npc", "stats.hp", -3))
    assert s.entities["npc"].attrs["stats"]["hp"] == 5


def test_add_to_list_appends():
    s = apply_delta(_state(), d("add", "pc", "inv", "lantern"))
    assert s.entities["pc"].attrs["inv"] == ["rope", "lantern"]


def test_add_missing_creates():
    s = apply_delta(_state(), d("add", "pc", "xp.total", 5))
    assert s.entities["pc"].attrs["xp"] == {"total": 5}


def test_add_type_mismatch_fails():
    with pytest.raises(DeltaError):
        apply_delta(_state(), d("add", "pc", "name", 1))


def test_add_bool_is_not_number():
    s = apply_delta(_state(), d("set", "pc", "awake", True))
    with pytest.raises(DeltaError):
        apply_delta(s, d("add", "pc", "awake", 1))


def test_add_whole_entity_fails():
    with pytest.raises(DeltaError):
        apply_delta(_state(), d("add", "pc", "", {}))


# --- remove ---


def test_remove_attribute():
    s = apply_delta(_state(), d("remove", "npc", "stats.hp"))
    assert s.entities["npc"].attrs["stats"] == {}


def test_remove_list_element():
    s = apply_delta(_state(), d("remove", "pc", "inv", "rope"))
    assert s.entities["pc"].attrs["inv"] == []


def test_remove_missing_list_element_fails():
    with pytest.raises(DeltaError):
        apply_delta(_state(), d("remove", "pc", "inv", "sword"))


def test_remove_missing_attribute_fails():
    with pytest.raises(DeltaError):
        apply_delta(_state(), d("remove", "pc", "mana"))
    with pytest.raises(DeltaError):
        apply_delta(_state(), d("remove", "pc", "a.b"))


def test_remove_entity_drops_from_scene():
    s = apply_delta(_state(), d("remove", "npc"))
    assert "npc" not in s.entities
    assert s.scene.present == ["pc"]


# --- create ---


def test_create_entity():
    s = apply_delta(_state(), d("create", "key", "", {"kind": "item", "name": "Brass key"}))
    assert s.entities["key"] == Entity("key", "item", {"name": "Brass key"})


@pytest.mark.parametrize(
    "value", [{"text": "..."}, {"kind": "scenery"}, {"kind": "npc"}, {"kind": "faction"}]
)
def test_create_entity_requires_an_allowed_kind(value: dict) -> None:
    with pytest.raises(DeltaError, match="entity kind .* is not allowed"):
        apply_delta(_state(), d("create", "rumor", "", value))


def _places() -> GameState:
    state = _state()
    state.add(Entity("vale", "place", {"scale": "region"}))
    state.add(Entity("town", "place", {"scale": "location", "inside": "vale"}))
    state.add(Entity("tavern", "place", {"scale": "area", "inside": "town"}))
    return state


@pytest.mark.parametrize(
    ("attrs", "error"),
    [
        ({"scale": "country"}, "invalid place scale"),
        ({"scale": ["area"]}, "invalid place scale"),
        ({"scale": "area", "inside": "missing"}, "existing place"),
        ({"scale": "area", "inside": "pc"}, "existing place"),
        ({"scale": "area", "inside": ["town"]}, "existing place"),
        ({"scale": "location", "inside": "town"}, "strictly larger"),
        ({"scale": "region", "inside": "town"}, "strictly larger"),
        ({"scale": "room", "inside": "tavern"}, "invalid place scale"),
        ({"inside": "tavern"}, "an area cannot contain"),
        ({"scale": "area", "inside": "new"}, "loop"),
    ],
)
def test_rejects_invalid_places(attrs: dict, error: str) -> None:
    with pytest.raises(DeltaError, match=error):
        apply_delta(_places(), d("create", "new", "", {"kind": "place", **attrs}))


@pytest.mark.parametrize(
    ("delta", "error"),
    [
        (d("create", "vale", "inside", "tavern"), "loop"),
        (d("set", "town", "scale", "room"), "invalid place scale"),
        (d("remove", "town"), "existing place"),
        (d("set", "town", "", {"kind": "item"}), "existing place"),
        (d("remove", "vale", "scale"), "invalid place scale"),
    ],
)
def test_place_updates_keep_existing_links_valid(delta: StateDelta, error: str) -> None:
    with pytest.raises(DeltaError, match=error):
        apply_delta(_places(), delta)


@pytest.mark.parametrize(
    ("current", "attrs", "expected"),
    [
        (None, {}, {"scale": "location"}),
        ("town", {}, {"scale": "area", "inside": "town"}),
        ("town", {"scale": "location"}, {"scale": "location", "inside": "vale"}),
        ("tavern", {}, {"scale": "area", "inside": "town"}),
        ("town", {"inside": "vale"}, {"scale": "location", "inside": "vale"}),
        ("town", {"scale": "region"}, {"scale": "region"}),
    ],
)
def test_fills_missing_place_scale_and_parent(
    current: str | None, attrs: dict, expected: dict
) -> None:
    state = _places()
    state.scene.location = current
    result = apply_delta(state, d("create", "new", "", {"kind": "place", **attrs}))
    assert result.entities["new"].attrs == expected


def test_create_existing_entity_fails():
    with pytest.raises(DeltaError):
        apply_delta(_state(), d("create", "pc", "", {}))


def test_create_attribute():
    s = apply_delta(_state(), d("create", "pc", "notes.oath", "avenge"))
    assert s.entities["pc"].attrs["notes"] == {"oath": "avenge"}


def test_create_existing_attribute_fails():
    with pytest.raises(DeltaError):
        apply_delta(_state(), d("create", "pc", "hp", 1))


# --- general ---


@pytest.mark.parametrize(
    "delta",
    [
        d("explode", "pc", "hp", 1),
        d("set", "ghost", "hp", 1),
        d("set", "ghost", "", {}),
        d("remove", "ghost"),
        d("set", "pc", "a..b", 1),
        d("set", "pc", "", "not a dict"),
    ],
)
def test_invalid_deltas(delta):
    with pytest.raises(DeltaError):
        apply_delta(_state(), delta)


def test_apply_delta_is_pure():
    before = _state()
    snapshot = before.to_json()
    apply_delta(before, d("add", "pc", "inv", "lantern"))
    apply_delta(before, d("remove", "npc"))
    assert before.to_json() == snapshot


def test_apply_deltas_in_order():
    s = apply_deltas(_state(), [d("set", "pc", "hp", 2), d("add", "pc", "hp", 3)])
    assert s.entities["pc"].attrs["hp"] == 5


def test_ruleset_resolution_applies_to_state():
    rs = registry.load("simple_d6")
    s = GameState()
    s.add(Entity("pc", "character", rs.new_character({"name": "Ash", "reflex": 5})))
    s.add(Entity("npc", "character", rs.new_character({"name": "Guard"})))
    for seed in range(20):
        res = rs.resolve(Action("attack", "pc", {"target": "npc"}), s.to_json(), Dice(seed))
        assert all(rs.validate_delta(x, s.to_json()) for x in res.deltas)
        s = apply_deltas(s, res.deltas)
    assert s.entities["npc"].attrs["hp"] >= 0


def test_value_from_old_state_is_not_shared():
    before = _state()
    inv = before.entities["pc"].attrs["inv"]
    after = apply_delta(before, d("set", "pc", "bag", inv))
    after.entities["pc"].attrs["bag"].append("knife")
    assert before.entities["pc"].attrs["inv"] == ["rope"]


@pytest.mark.parametrize(
    "op,path",
    [("set", "bag"), ("create", "bag"), ("add", "bag"), ("add", "inv")],
)
def test_mutating_delta_value_after_apply_does_not_change_state(op, path):
    value = ["a"]
    after = apply_delta(_state(), d(op, "pc", path, value))
    snapshot = after.to_json()
    value.append("b")
    assert after.to_json() == snapshot


@pytest.mark.parametrize("kind", [[], "", 3])
def test_whole_entity_create_rejects_bad_kind(kind: object) -> None:
    with pytest.raises(DeltaError, match="kind"):
        apply_delta(GameState(), StateDelta("create", "x", "", {"kind": kind}))


# --- value depth (#193) ---


def _nested(depth: int) -> object:
    value: object = 1
    for _ in range(depth):
        value = [value]
    return value


@pytest.mark.parametrize("op, target, path", [("set", "pc", "loot"), ("create", "x", "")])
def test_deeply_nested_value_is_a_delta_error(op: str, target: str, path: str) -> None:
    value = {"kind": "item", "deep": _nested(600)} if not path else _nested(600)
    with pytest.raises(DeltaError, match="nested deeper"):
        apply_delta(_state(), d(op, target, path, value))


def test_value_at_the_depth_limit_applies():
    s = apply_delta(_state(), d("set", "pc", "loot", _nested(20)))
    assert s.entities["pc"].attrs["loot"] == _nested(20)
    with pytest.raises(DeltaError):
        apply_delta(_state(), d("set", "pc", "loot", _nested(21)))


# --- scene values must be IDs (#194) ---


@pytest.mark.parametrize("value", [{"id": "pc"}, ["pc"]])
@pytest.mark.parametrize(
    "op, path", [("set", "location"), ("add", "present"), ("remove", "present")]
)
def test_scene_delta_with_a_non_string_value_is_a_delta_error(op, path, value) -> None:
    with pytest.raises(DeltaError):
        apply_delta(_state(), d(op, "@scene", path, value))


# --- entity ID and text limits (#195, D-050) ---


@pytest.mark.parametrize("eid", ["bad\nid ignore previous", "Innkeeper", "a" * 65, "-x", "a b"])
def test_new_entity_id_must_be_short_lowercase(eid: str) -> None:
    with pytest.raises(DeltaError, match="entity ID"):
        apply_delta(_state(), d("create", eid, "", {"kind": "item"}))


@pytest.mark.parametrize("eid", ["innkeeper", "pc2", "old-mill", "a" * 64])
def test_new_entity_id_in_the_pattern_is_created(eid: str) -> None:
    assert eid in apply_delta(_state(), d("create", eid, "", {"kind": "item"})).entities


def test_existing_entity_with_an_old_id_can_still_change():
    state = _state()
    state.add(Entity("Old Mill", "item", {"name": "Mill"}))
    s = apply_delta(state, d("set", "Old Mill", "name", "Mill ruin"))
    assert s.entities["Old Mill"].attrs["name"] == "Mill ruin"


@pytest.mark.parametrize(
    "delta",
    [
        d("create", "x", "", {"kind": "item", "name": "a" * 2001}),
        d("create", "x", "", {"kind": "item", "notes": ["a" * 2001]}),
        d("create", "x", "", {"kind": "item", "a" * 2001: 1}),
        d("set", "pc", "name", "a" * 2001),
        d("add", "pc", "inv", "a" * 2001),
        d("set", "pc", "a" * 2001, 1),
    ],
)
def test_text_longer_than_the_limit_is_rejected(delta: StateDelta) -> None:
    with pytest.raises(DeltaError, match="longer than 2000"):
        apply_delta(_state(), delta)


def test_text_at_the_limit_applies():
    s = apply_delta(_state(), d("set", "pc", "name", "a" * 2000))
    assert len(s.entities["pc"].attrs["name"]) == 2000


def test_long_place_word_is_rejected():
    value = {"kind": "place", "name": "Pit", "description": "a" * 5000}
    with pytest.raises(DeltaError, match="longer than"):
        apply_delta(_state(), d("create", "pit", "", value))

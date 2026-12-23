"""Items left at a place and items lent out (D-087, issue #309)."""

from __future__ import annotations

from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.items import BORROWED, ITEMS, item_deltas, items_brief
from aigm.ruleset import StateDelta


def _state() -> GameState:
    state = GameState(scene=Scene("crypt", ["pc", "osk"]))
    state.add(Entity("crypt", "place", {"name": "The Crypt", "scale": "area"}))
    state.add(Entity("road", "place", {"name": "The Road", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren", ITEMS: {"Iron key": 1}}))
    state.add(Entity("osk", "character", {"name": "Osk", ITEMS: {"Horse": 1}}))
    return state


def _run(state: GameState, rows: list) -> tuple[GameState, list]:
    deltas, bad = item_deltas({"items": rows}, state, ["pc"])
    for delta in deltas:
        state = apply_delta(state, delta)
    return state, bad


def test_a_dropped_key_stays_in_the_crypt_and_can_be_picked_up_later() -> None:
    state, bad = _run(_state(), [{"id": "pc", "item": "Iron key", "change": "dropped"}])
    assert bad == [] and state.entities["crypt"].attrs[ITEMS] == {"Iron key": 1}
    assert state.entities["pc"].attrs[ITEMS] == {}
    state.scene = Scene("road", ["pc"])
    assert "Iron key" not in items_brief(state)
    # Picking up something that isn't here is refused with a reason.
    state, bad = _run(state, [{"id": "pc", "item": "Iron key", "change": "picked up"}])
    assert "no Iron key here" in bad[0][1]
    state.scene = Scene("crypt", ["pc"])  # back later
    assert "Items left here: Iron key." in items_brief(state)
    state, bad = _run(state, [{"id": "pc", "item": "iron key", "change": "picked up"}])
    assert bad == [] and state.entities["pc"].attrs[ITEMS] == {"Iron key": 1}
    assert state.entities["crypt"].attrs[ITEMS] == {}


def test_a_lent_horse_shows_its_owner_and_comes_back() -> None:
    state, bad = _run(_state(), [{"id": "osk", "item": "Horse", "change": "lent", "to": "pc"}])
    assert bad == [] and state.entities["pc"].attrs[ITEMS] == {"Iron key": 1, "Horse": 1}
    assert state.entities["pc"].attrs[BORROWED] == [{"item": "Horse", "count": 1, "owner": "osk"}]
    assert "- Wren has Horse, lent by Osk, who expects it back" in items_brief(state)
    # Only the borrower gives it back, and only to its owner.
    _, bad = _run(state, [{"id": "pc", "item": "Iron key", "change": "returned", "to": "osk"}])
    assert "didn't borrow" in bad[0][1]
    state, bad = _run(state, [{"id": "pc", "item": "Horse", "change": "returned", "to": "osk"}])
    assert bad == [] and state.entities["osk"].attrs[ITEMS] == {"Horse": 1}
    assert state.entities["pc"].attrs[BORROWED] == [] and "Lent" not in items_brief(state)


def test_the_extractor_cannot_write_a_places_items_or_a_loan() -> None:
    state = _state()
    rows = [
        StateDelta("create", "crypt", "items", {"Gold": 9}),
        StateDelta("set", "crypt", "items", {"Gold": 9}),
        StateDelta("create", "vault", "", {"kind": "place", "items": {"Gold": 9}}),
        StateDelta("create", "osk", "borrowed", []),
    ]
    assert all(check_extracted(delta, state, ["pc"]) for delta in rows)


def test_the_brief_tells_the_narrator_what_the_party_carries() -> None:
    """Evening play-test: Mira "paid" coppers she never had, because the narrator wasn't
    told what she carries."""
    state = _state()
    assert "Wren carries: Iron key." in items_brief(state, ["pc"])
    state.entities["pc"].attrs[ITEMS] = {}
    assert "Wren carries: nothing, and no coins." in items_brief(state, ["pc"])
    assert "Osk carries" not in items_brief(state, ["pc"])

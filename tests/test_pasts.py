"""Where a thing came from: who gave it, or who it was taken from (D-380, issue #1210)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.items import Move
from aigm.pipeline.pasts import PASTS, past_deltas, pasts, pasts_brief

RULES = registry.load("d20_dr", Path(__file__).parents[1] / "playtests/rules/d20_dr-sample")
DAY = RULES.clock_units()[-1].size
RING = "a ring of black glass"


def _state() -> GameState:
    state = GameState(scene=Scene("quay", ["pc", "bo", "tess", "nell"]))
    state.add(Entity("quay", "place", {"name": "The Quay", "scale": "area"}))
    for eid, name in (("pc", "Wren"), ("bo", "Bo"), ("tess", "Tess"), ("nell", "Nell")):
        sheet = {k: v for k, v in RULES.new_character({"name": name}).items() if k != "kind"}
        state.add(Entity(eid, "character", {**sheet, "items": {}, "weapon": None}))
    state.entities["tess"].attrs["items"] = {RING: 1}
    state.party = ["pc", "bo"]
    return state


def _hand(state: GameState, source: str | None, target: str | None, **told) -> GameState:
    """The ring goes from one to another, as any part of the game may move it."""
    after = state.copy()
    if source is not None:
        after.entities[source].attrs["items"] = {}
    if target is not None:
        after.entities[target].attrs["items"] = {RING: 1}
    for delta in past_deltas(RULES, state, after, ["pc", "bo"], **told):
        after = apply_delta(after, delta)
    return after


def test_a_gift_keeps_who_gave_it_wherever_it_goes() -> None:
    state = _hand(_state(), "tess", "pc", happened="Tess gave you her ring.")
    (row,) = pasts(state.entities["pc"].attrs)[RING]
    assert (row["from"], row["to"], row["place"]) == ("tess", "pc", "quay") and "taken" not in row
    # Through a friend's pack and a chest and back; those hands add nothing.
    for source, target in (("pc", "bo"), ("bo", "quay"), ("quay", "pc")):
        state = _hand(state, source, target)
        assert pasts(state.entities[source].attrs) == {}
        assert pasts(state.entities[target].attrs) == {RING: [row]}
    # Given away, it is known where the other has it from, and before that.
    state = _hand(state, "pc", "nell")
    assert [r["from"] for r in pasts(state.entities["nell"].attrs)[RING]] == ["tess", "pc"]
    # Gone when the thing is.
    assert pasts(_hand(state, "nell", None).entities["nell"].attrs) == {}


def test_what_is_taken_from_the_beaten_says_so_and_a_nameless_one_leaves_no_past() -> None:
    state = _state()
    state.entities["tess"].attrs["dead"] = True
    assert pasts(_hand(state, "tess", "pc").entities["pc"].attrs)[RING][0]["taken"] is True
    del state.entities["tess"].attrs["name"]
    assert pasts(_hand(state, "tess", "pc").entities["pc"].attrs) == {}


def test_what_is_paid_for_has_no_story_and_neither_has_one_more_of_the_same() -> None:
    state = _state()
    coin = next(iter(RULES.coin_units()))
    state.entities["pc"].attrs["coins"] = {coin: 9}
    after = state.copy()
    after.entities["pc"].attrs.update(coins={coin: 4}, items={RING: 1})
    after.entities["tess"].attrs["items"] = {}
    assert past_deltas(RULES, state, after, ["pc", "bo"]) == []
    state.entities["pc"].attrs["items"] = {RING: 1}
    after = state.copy()
    after.entities["pc"].attrs["items"] = {RING: 2}
    after.entities["tess"].attrs["items"] = {}
    assert past_deltas(RULES, state, after, ["pc", "bo"]) == []


def test_putting_a_thing_on_keeps_its_past() -> None:
    state = _hand(_state(), "tess", "pc")
    after = state.copy()
    after.entities["pc"].attrs.update(items={}, weapon=RING)
    assert past_deltas(RULES, state, after, ["pc", "bo"]) == []


def test_the_narrator_gets_a_few_first_those_of_who_is_here() -> None:
    state = _hand(_state(), "tess", "pc", happened="Tess gave you her ring.")
    state.clock = 40 * DAY
    rows = {f"knife {n}": [{"from": "nell", "to": "pc", "at": n, "turn": n}] for n in range(1, 9)}
    state.entities["pc"].attrs[PASTS].update(rows)
    state.scene.present.remove("nell")
    lines = pasts_brief(state, ["pc", "bo"], RULES.clock_units()).splitlines()[2:]
    assert lines[0] == (
        f'- Wren has {RING}, got from Tess at The Quay, 40 days ago: "Tess gave you her ring."'
    )
    assert len(lines) == 6 and "knife 8" in lines[1]
    assert pasts_brief(_state(), ["pc", "bo"], RULES.clock_units()) == ""


def _told(state: GameState, items: list[dict], deltas: list[dict]) -> GameState:
    report = {
        "deltas": deltas,
        "scene": {"came_along": [], "arrived": ["kit"] if deltas else [], "shown": []},
        "items": items,
        "happened": "She pressed her ring into your hand.",
    }
    replies = ('{"kind":"freeform"}', "She gives you her ring.", json.dumps(report))
    providers = Providers(*(FakeProvider([Completion(t, Usage(0, 0, 0.0))]) for t in replies))
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RULES, providers, memory, TurnPrompts.load(), "pc")
        return pipeline.run("I say goodbye.", state, 1).state


def test_a_whole_turn_records_a_gift_that_was_on_nobodys_sheet() -> None:
    state = _state()
    state.entities["tess"].attrs["items"] = {}
    state.scene.present.remove("nell")
    gift = {"id": "pc", "item": RING, "change": "gained", "from": "tess"}
    # Nell isn't here, so code refuses the second row, and it tells nothing.
    after = _told(state, [gift, {**gift, "from": "nell"}], [])
    (row,) = pasts(after.entities["pc"].attrs)[RING]
    assert (row["from"], row["turn"]) == ("tess", 1)
    assert row["what"] == "She pressed her ring into your hand."


def test_a_gift_from_somebody_new_this_turn() -> None:
    kit = {"kind": "character", "name": "Kit"}
    made = {"op": "create", "target": "kit", "path": "", "value": kit}
    gift = {"id": "pc", "item": RING, "change": "gained", "from": "kit"}
    state = _state()
    state.entities["tess"].attrs["items"] = {}
    after = _told(state, [gift], [made])
    (row,) = pasts(after.entities["pc"].attrs)[RING]
    assert row["from"] == "kit"


def test_a_thing_given_to_somebody_new_takes_its_past_along() -> None:
    kit = {"kind": "character", "name": "Kit"}
    made = {"op": "create", "target": "kit", "path": "", "value": kit}
    gift = {"id": "pc", "item": RING, "change": "given", "to": "kit"}
    after = _told(_hand(_state(), "tess", "pc"), [gift], [made])
    assert [r["from"] for r in pasts(after.entities["kit"].attrs)[RING]] == ["tess", "pc"]
    assert pasts(after.entities["pc"].attrs) == {}


def test_two_of_the_same_name_from_two_people_are_not_mixed_up() -> None:
    state = _state()
    state.entities["nell"].attrs["items"] = {RING: 1}
    told = [("pc", "tess"), ("bo", "nell")]
    gifts = [{"id": to, "item": RING, "change": "gained", "from": who} for to, who in told]
    after = _told(state, gifts, [])
    assert [pasts(after.entities[to].attrs)[RING][0]["from"] for to, _ in told] == ["tess", "nell"]
    # When nobody says which is whose, code doesn't guess.
    assert past_deltas(RULES, state, after, ["pc", "bo"]) == []


def test_what_was_found_on_the_beaten_and_taken_in_one_turn() -> None:
    state = _state()
    state.entities["tess"].attrs.update(items={}, dead=True)
    after = state.copy()
    after.entities["pc"].attrs["items"] = {RING: 1}
    loot = [Move(RING, "tess", "pc", taken=True)]
    (delta,) = past_deltas(RULES, state, after, ["pc", "bo"], loot)
    assert delta.value[RING][0]["from"] == "tess" and delta.value[RING][0]["taken"] is True


def test_a_gift_passed_on_in_one_turn_keeps_both_hands() -> None:
    state = _state()
    rows = [{"id": "pc", "item": RING, "change": "gained", "from": "tess"}]
    rows += [{"id": "pc", "item": RING, "change": "given", "to": to} for to in ("bo", "nell")]
    for row, froms in ((rows[1], ["tess"]), (rows[2], ["tess", "pc"])):
        after = _told(state, [rows[0], row], [])
        assert [r["from"] for r in pasts(after.entities[row["to"]].attrs)[RING]] == froms
    # From Tess to Wren to Nell and back to Wren: every hand counts, in order.
    back = {"id": "pc", "item": RING, "change": "gained", "from": "nell"}
    round_trip = pasts(_told(state, [rows[0], rows[2], back], []).entities["pc"].attrs)[RING]
    assert [r["from"] for r in round_trip] == ["tess", "pc", "nell"]
    # Dropped where they stand, it still knows; picked up later, it goes along.
    drop = {"id": "pc", "item": RING, "change": "dropped"}
    quay = _told(state, [rows[0], drop], [])
    assert [r["from"] for r in pasts(quay.entities["quay"].attrs)[RING]] == ["tess"]
    pick = {"id": "bo", "item": RING, "change": "picked up"}
    assert len(pasts(_told(quay, [pick], []).entities["bo"].attrs)[RING]) == 1
    # Someone who gave it and died the same turn was not robbed.
    after.entities["tess"].attrs["dead"] = True
    moves = [Move(RING, "tess", "pc"), Move(RING, "pc", "nell")]
    (delta,) = past_deltas(RULES, state, after, ["pc", "bo"], moves)
    assert "taken" not in delta.value[RING][0]


def test_a_thing_shown_and_handed_back_in_one_turn_keeps_its_past_as_it_was() -> None:
    state = _hand(_state(), "tess", "pc")
    rows = [{"id": "pc", "item": RING, "change": "given", "to": "nell"}]
    rows += [{"id": "pc", "item": RING, "change": "gained", "from": "nell"}]
    after = _told(state, rows, [])
    assert pasts(after.entities["pc"].attrs) == pasts(state.entities["pc"].attrs)
    assert pasts(after.entities["nell"].attrs) == {}


def test_a_gift_from_nobodys_sheet_begins_with_who_gave_it() -> None:
    # Wren's own ring, with a past, is used up as Tess gives Bo another one.
    state = _hand(_state(), "tess", "pc")
    rows = [{"id": "pc", "item": RING, "change": "used"}]
    rows += [{"id": "bo", "item": RING, "change": "gained", "from": "tess"}]
    after = _told(state, rows, [])
    (row,) = pasts(after.entities["bo"].attrs)[RING]
    assert (row["from"], row["to"]) == ("tess", "bo")
    assert pasts(after.entities["pc"].attrs) == {}

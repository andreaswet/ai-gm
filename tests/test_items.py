"""Items kept by code (D-055, issue #271)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.items import (
    ITEMS,
    earned_by_rules,
    got_by_rules,
    item_deltas,
    spent_by_rules,
    told_refusals,
)
from aigm.ruleset import StateDelta
from aigm.session import CampaignSession


def _state() -> GameState:
    state = GameState(scene=Scene("inn", ["pc", "osk"]))
    state.add(Entity("pc", "character", {"name": "Wren", ITEMS: {"Rope": 1, "Healing draught": 2}}))
    state.add(Entity("osk", "character", {"name": "Osk"}))
    state.add(Entity("tova", "character", {"name": "Tova"}))  # not here
    state.add(Entity("inn", "place", {"name": "Inn"}))
    return state


def _apply(state: GameState, rows: list) -> tuple[dict, list]:
    deltas, bad = item_deltas({"items": rows}, state, ["pc"])
    return {d.target: d.value for d in deltas}, bad


def test_the_extractor_cannot_hand_out_items_by_a_raw_delta() -> None:
    # Only the checked items list changes what someone carries (golden rule 7).
    state = _state()
    for target, path in (("pc", "items.Gold crown"), ("pc", "items.Rope"), ("osk", "items")):
        reason = check_extracted(StateDelta("create", target, path, 5), state, ["pc"])
        assert reason is not None and "items list" in reason


def test_using_giving_and_gaining_move_items() -> None:
    changed, bad = _apply(
        _state(),
        [
            {"id": "pc", "item": "healing draught", "change": "used"},
            {"id": "pc", "item": "Rope", "change": "given", "to": "osk"},
            {"id": "pc", "item": "Silver key", "change": "gained"},
            {"id": "osk", "item": "Fish", "change": "gained", "count": 3, "from": "pc"},
        ],
    )
    assert bad == [
        (
            {"id": "osk", "item": "Fish", "change": "gained", "count": 3, "from": "pc"},
            "gained from: someone present who is not a player character",
        )
    ]
    assert changed == {"pc": {"Healing draught": 1, "Silver key": 1}, "osk": {"Rope": 1}}


def test_proposals_for_items_not_carried_or_people_not_here_are_refused() -> None:
    changed, bad = _apply(
        _state(),
        [
            {"id": "pc", "item": "Lantern", "change": "used"},
            {"id": "pc", "item": "Healing draught", "change": "dropped", "count": 3},
            {"id": "tova", "item": "Coin", "change": "gained"},
            {"id": "pc", "item": "Rope", "change": "given", "to": "tova"},
            {"id": "pc", "item": "Rope", "change": "stolen"},
            {"id": "inn", "item": "Barrel", "change": "gained"},
        ],
    )
    assert changed == {} and len(bad) == 6
    assert "doesn't carry" in bad[0][1]
    # Only what the story may have shown reaches the player, not the report's slips (#867).
    assert told_refusals(bad) == [bad[0][1], bad[1][1]]


def test_coins_not_carried_and_finds_from_nowhere_are_told() -> None:
    """#867: a payment the hero can't afford and money from no one are lines for the
    next turn's narrator."""
    _, bad = _apply(
        _state(),
        [
            {"id": "pc", "item": "silver", "change": "given", "to": "osk", "count": 5},
            {"id": "pc", "item": "Gold idol", "change": "gained", "count": 3},
        ],
    )
    assert told_refusals(bad) == [
        "pc doesn't carry 5 silver",
        "Gold idol came from no one and wasn't lying there, so it wasn't gained",
    ]


def _rules_ate_one() -> tuple[GameState, GameState]:
    before = _state()
    before.entities["pc"].attrs[ITEMS]["Ration"] = 3
    after = before.copy()
    after.entities["pc"].attrs = {
        **after.entities["pc"].attrs,
        ITEMS: {"Rope": 1, "Healing draught": 2, "Ration": 2},
    }
    return before, after


def test_an_item_the_rules_used_up_is_not_taken_again() -> None:
    before, after = _rules_ate_one()
    spent = spent_by_rules(before, after)
    assert spent == {"pc": {"ration": 1}}
    rows = [{"id": "pc", "item": "ration", "change": "used"}]
    deltas, bad = item_deltas({"items": rows}, after, ["pc"], None, spent)
    assert deltas == [] and bad == [(rows[0], "the rules already used it up")]


def test_gear_in_hand_the_rules_used_up_counts_too() -> None:
    """A torch in hand that the rules put out is spent: not a spare taken again (D-176)."""
    before, after = _state(), _state()
    before.entities["pc"].attrs["weapon"] = "Torch"

    def gear(state: GameState):  # noqa: ANN202 - the test's stand-in for worn_gear
        return lambda eid: {w: [None]} if (w := state.entities[eid].attrs.get("weapon")) else {}

    assert spent_by_rules(before, after, gear(before), gear(after)) == {"pc": {"torch": 1}}


def test_only_the_rest_of_a_bigger_report_is_taken() -> None:
    before, after = _rules_ate_one()
    rows = [{"id": "pc", "item": "Ration", "change": "used", "count": 2}]
    deltas, bad = item_deltas({"items": rows}, after, ["pc"], None, spent_by_rules(before, after))
    assert bad == [] and deltas[0].value["Ration"] == 1


def test_coins_the_rules_paid_are_not_paid_again() -> None:
    before = _state()
    after = before.copy()
    after.entities["pc"].attrs = {**after.entities["pc"].attrs, "coins": {"silver": 100}}
    earned = earned_by_rules(before, after, {"silver": 1})
    assert earned == {"pc": {"silver": 100}}
    rows = [{"id": "pc", "item": "silver", "change": "gained", "count": 100}]
    deltas, bad = item_deltas({"items": rows}, after, ["pc"], {"silver": 1}, None, earned)
    assert deltas == [] and bad == [(rows[0], "the rules already paid it")]
    more = [{"id": "pc", "item": "silver", "change": "gained", "count": 130, "from": "osk"}]
    deltas, bad = item_deltas({"items": more}, after, ["pc"], {"silver": 1}, None, earned)
    assert bad == [] and deltas[0].value == {"silver": 130}


def test_no_report_changes_nothing() -> None:
    assert item_deltas({}, _state(), ["pc"]) == ([], [])


def test_a_turn_played_in_this_session_shows_its_item_changes(tmp_path: Path) -> None:
    report = {"deltas": [], "items": [{"id": "player", "item": "Silver key", "change": "gained"}]}

    def scripted(text: str) -> Providers:
        usage = Usage(0, 0, 0.0)
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', usage)]),
            FakeProvider([Completion("A key glints in the mud.", usage)]),
            FakeProvider([Completion(json.dumps(report), usage)]),
        )

    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=scripted
    )
    view = session.play_turn("I pick up the key")
    assert [(c.item, c.count) for c in view.item_changes] == [("Silver key", 1)]
    assert session.latest().item_changes == view.item_changes


def test_nothing_is_gained_out_of_nowhere() -> None:
    """#826: coins and goods need a giver; one ordinary item a turn may come with none."""
    rows = [
        {"id": "pc", "item": "crown", "change": "gained", "count": 5000},
        {"id": "pc", "item": "healing potion", "change": "gained", "count": 20},
        {"id": "pc", "item": "Pebble", "change": "gained"},
        {"id": "pc", "item": "Feather", "change": "gained"},
    ]
    state = _state()
    deltas, bad = item_deltas({"items": rows}, state, ["pc"], {"crown": 1})
    assert [row["item"] for row, _ in bad] == ["crown", "healing potion", "Feather"]
    assert all("nothing comes from nowhere" in why for _, why in bad)
    assert {d.target: d.value for d in deltas} == {
        "pc": {"Rope": 1, "Healing draught": 2, "Pebble": 1}
    }


def test_a_giver_pays_from_what_they_carry_and_else_off_the_sheet() -> None:
    state = _state()
    state.entities["osk"].attrs = {**state.entities["osk"].attrs, "items": {"Fish": 2}}
    state.entities["osk"].attrs["coins"] = {"crown": 10}
    rows = [
        {"id": "pc", "item": "Fish", "change": "gained", "count": 2, "from": "osk"},
        {"id": "pc", "item": "Letter", "change": "gained", "from": "osk"},
        {"id": "pc", "item": "crown", "change": "gained", "count": 4, "from": "osk"},
        {"id": "pc", "item": "crown", "change": "gained", "count": 1, "from": "tova"},
    ]
    deltas, bad = item_deltas({"items": rows}, state, ["pc"], {"crown": 1})
    assert bad == [(rows[3], "gained from: someone present who is not a player character")]
    changed = {(d.target, d.path): d.value for d in deltas}
    assert changed[("pc", "items")] == {"Rope": 1, "Healing draught": 2, "Fish": 2, "Letter": 1}
    assert changed[("osk", "items")] == {}
    assert changed[("pc", "coins")] == {"crown": 4} and changed[("osk", "coins")] == {"crown": 6}


def test_items_the_rules_gave_are_not_given_again() -> None:
    before = _state()
    after = before.copy()
    after.entities["pc"].attrs = {
        **after.entities["pc"].attrs,
        "items": {"Healing draught": 2, "Rope": 2},
    }
    got = got_by_rules(before, after)
    assert got == {"pc": {"rope": 1}}
    rows = [{"id": "pc", "item": "Rope", "change": "gained"}]
    deltas, bad = item_deltas({"items": rows}, after, ["pc"], None, got=got)
    assert deltas == [] and bad == [(rows[0], "the rules already gave it")]


def test_a_transfer_reported_from_both_sides_moves_once() -> None:
    """Codex on PR 829: the payer's ``given`` row and the payee's ``gained`` row are one."""
    state = _state()
    state.entities["osk"].attrs = {**state.entities["osk"].attrs, "coins": {"silver": 10}}
    rows = [
        {"id": "pc", "item": "silver", "change": "gained", "count": 4, "from": "osk"},
        {"id": "osk", "item": "silver coins", "change": "given", "count": 4, "to": "pc"},
    ]
    deltas, bad = item_deltas({"items": rows}, state, ["pc"], {"silver": 1})
    assert bad == [(rows[1], "the same transfer is already reported as gained")]
    changed = {d.target: d.value for d in deltas}
    assert changed == {"pc": {"silver": 4}, "osk": {"silver": 6}}


def test_odd_ids_on_a_transfer_are_refused_not_a_crash() -> None:
    """Codex on PR 829: a list where an ID belongs is a bad row, not an error."""
    rows = [
        {"id": "pc", "item": "silver", "change": "gained", "count": 1, "from": ["osk"]},
        {"id": ["osk"], "item": "Rope", "change": "given", "to": {"x": 1}},
    ]
    deltas, bad = item_deltas({"items": rows}, _state(), ["pc"], {"silver": 1})
    assert deltas == [] and len(bad) == 2

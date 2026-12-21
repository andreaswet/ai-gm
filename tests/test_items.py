"""Items kept by code (D-055, issue #271)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.items import ITEMS, earned_by_rules, item_deltas, spent_by_rules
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
            {"id": "osk", "item": "Fish", "change": "gained", "count": 3},
        ],
    )
    assert bad == []
    assert changed == {
        "pc": {"Healing draught": 1, "Silver key": 1},
        "osk": {"Rope": 1, "Fish": 3},
    }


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
    more = [{"id": "pc", "item": "silver", "change": "gained", "count": 130}]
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

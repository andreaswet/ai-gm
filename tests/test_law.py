"""The law answers the player's crimes in town (D-143, issue #637)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.crimes import CRIMES, crime_deltas, size
from aigm.pipeline.law import (
    DEBT_DAYS,
    gives_up,
    keeper,
    law_brief,
    law_deltas,
    law_here,
    law_open,
    law_upkeep,
)
from aigm.ruleset import Sentences
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
UNITS = RS.clock_units()
COINS = RS.coin_units()
DAY = UNITS[-1].size
FINE_MINOR, CELLS_MINOR = RS.sentence("minor")


def _state(*, coins: dict[str, int] | None = None, status: str = "wanted") -> GameState:
    state = GameState(scene=Scene("market", ["pc", "baker"]))
    town = {"name": "Eastwick", "scale": "location", "law": "the town watch"}
    state.add(Entity("town", "place", town))
    state.add(Entity("market", "place", {"name": "The Market", "scale": "area", "inside": "town"}))
    state.add(Entity("inn", "place", {"name": "The Inn", "scale": "area", "inside": "town"}))
    state.add(Entity("wilds", "place", {"name": "The Wilds", "scale": "location", "law": "none"}))
    pc = {"kind": "character", **RS.new_character({"name": "Wren"})}
    pc["coins"] = coins if coins is not None else {"mark": 20}
    state.add(Entity("pc", "character", {k: v for k, v in pc.items() if k != "kind"}))
    state.add(Entity("baker", "character", {"name": "Hob"}))
    state.party = ["pc"]
    crime = {"n": 1, "what": "Stole bread", "kind": "theft", "known_by": [], "status": status}
    state.entities["inn"].attrs[CRIMES] = [crime]
    return state


def _apply(state: GameState, deltas: list) -> GameState:
    for d in deltas:
        if d.target == "@clock":
            state.clock += d.value
        elif d.target == "@fight":
            state.fight = d.value
        else:
            state.entities[d.target].attrs[d.path] = d.value
    return state


def test_both_d20_rulesets_set_sentences_by_size() -> None:
    assert isinstance(RS, Sentences)
    dr = registry.load("d20_dr", SAMPLE.parent / "d20_dr-sample")
    for ruleset in (RS, dr):
        fines = [ruleset.sentence(s) for s in ("minor", "serious", "grave")]
        assert fines == sorted(fines) and all(f > 0 and t > 0 for f, t in fines)
    assert not isinstance(registry.load("simple_d6"), Sentences)


def test_a_place_without_law_uses_the_place_it_is_inside() -> None:
    state = _state()
    assert keeper(state, "market") == keeper(state, "inn") == "town"
    assert keeper(state, "wilds") is None


def test_the_law_comes_for_a_wanted_crime_anywhere_under_the_same_keeper() -> None:
    state = _state()
    text = law_brief(state, RS, UNITS, COINS)
    assert "The law here (the town watch) comes for the player" in text
    assert "Stole bread [wanted]" in text and "5 mark" in text and "1 day in the cells" in text
    state.entities["inn"].attrs[CRIMES][0]["status"] = "suspected"
    assert law_brief(state, RS, UNITS, COINS) == "" and law_here(state, RS) is None
    state.scene = Scene("wilds", ["pc"])
    state.entities["inn"].attrs[CRIMES][0]["status"] = "wanted"
    assert law_brief(state, RS, UNITS, COINS) == ""


def test_the_law_waits_for_a_fight_then_stops_it() -> None:
    state = _state()
    state.fight = {"round": 1}
    assert law_here(state, RS) is None and law_brief(state, RS, UNITS, COINS) == ""
    state.fight = {"round": 3}
    assert "arrive now to stop it" in law_brief(state, RS, UNITS, COINS)
    state.entities["inn"].attrs[CRIMES] = []  # even with no crime of the player's
    assert law_here(state, RS) == ("town", [])
    assert "arrive now to stop it" in law_brief(state, RS, UNITS, COINS)


def test_paying_takes_the_fine_and_settles_the_crime() -> None:
    state = _state()
    deltas, bad = law_deltas({"law": {"choice": "pay"}}, state, RS, UNITS, COINS, ["pc"])
    assert bad == []
    state = _apply(state, deltas)
    assert state.entities["pc"].attrs["coins"] == {"mark": 15}
    crime = state.entities["inn"].attrs[CRIMES][0]
    assert crime["status"] == "settled" and crime["reason"] == "fine paid to the law"
    assert law_brief(state, RS, UNITS, COINS) == ""


def test_what_the_party_cant_pay_is_owed_then_wanted_again() -> None:
    state = _state(coins={"penny": 20})
    state.clock = 2 * DAY
    deltas, _ = law_deltas({"law": {"choice": "pay"}}, state, RS, UNITS, COINS, ["pc"])
    state = _apply(state, deltas)
    crime = state.entities["inn"].attrs[CRIMES][0]
    assert state.entities["pc"].attrs["coins"] == {}
    assert crime["status"] == "owed" and crime["owed"] == FINE_MINOR - 20
    assert crime["due"] == 2 * DAY + DEBT_DAYS * DAY
    text = law_brief(state, RS, UNITS, COINS)
    assert "The player owes the law here (the town watch) 3 mark" in text
    assert law_here(state, RS) is None  # an owed fine brings no one yet
    state.clock = crime["due"]
    state = _apply(state, law_upkeep(state, Dice(seed=1), UNITS))
    crime = state.entities["inn"].attrs[CRIMES][0]
    assert crime["status"] == "wanted" and crime["owed"] == FINE_MINOR - 20
    assert "a fine of 3 mark" in law_brief(state, RS, UNITS, COINS)


def test_the_cells_move_the_clock_and_settle_the_crime() -> None:
    state = _state()
    deltas, bad = law_deltas({"law": {"choice": "cells"}}, state, RS, UNITS, COINS, ["pc"])
    assert bad == []
    state = _apply(state, deltas)
    assert state.clock == CELLS_MINOR
    crime = state.entities["inn"].attrs[CRIMES][0]
    assert crime["status"] == "settled" and "in the cells" in crime["reason"]
    assert state.entities["pc"].attrs["coins"] == {"mark": 20}


@pytest.mark.parametrize("choice", ["run", "fight"])
def test_running_or_fighting_changes_nothing_here(choice: str) -> None:
    state = _state()
    assert law_deltas({"law": {"choice": choice}}, state, RS, UNITS, COINS, ["pc"]) == ([], [])


def test_an_answer_with_no_law_here_is_dropped() -> None:
    state = _state(status="suspected")
    _, bad = law_deltas({"law": {"choice": "pay"}}, state, RS, UNITS, COINS, ["pc"])
    assert bad and "isn't here" in bad[0][1]
    _, bad = law_deltas({"law": {"choice": "bribe"}}, _state(), RS, UNITS, COINS, ["pc"])
    assert bad and "choice must be" in bad[0][1]


def test_a_crime_nobody_saw_may_come_to_light_once_a_day() -> None:
    state = _state(status="suspected")
    state = _apply(state, law_upkeep(state, Dice(seed=1), UNITS))
    assert state.entities["inn"].attrs[CRIMES][0]["checked"] == 0  # the same day rolls nothing
    dice = Dice(seed=1)
    assert law_upkeep(state, dice, UNITS) == [] and dice.log == []
    found = None
    for seed in range(40):
        later = _state(status="suspected")
        later.entities["inn"].attrs[CRIMES][0]["checked"] = 0
        later.clock = DAY
        dice = Dice(seed=seed)
        later = _apply(later, law_upkeep(later, dice, UNITS))
        assert len(dice.log) == 1  # one roll a day
        crime = later.entities["inn"].attrs[CRIMES][0]
        assert crime["checked"] == 1
        if crime["known_by"]:
            found = seed
            assert crime["known_by"] == ["common in inn"]
            break
    assert found is not None
    # The same seed gives the same answer: the roll replays.
    again = _state(status="suspected")
    again.entities["inn"].attrs[CRIMES][0]["checked"] = 0
    again.clock = DAY
    again = _apply(again, law_upkeep(again, Dice(seed=found), UNITS))
    assert again.entities["inn"].attrs[CRIMES][0]["known_by"] == ["common in inn"]


def test_each_crime_has_a_kind_and_a_size() -> None:
    state = _state()
    row = {"what": "Knocked out the baker", "place": "market", "seen_by": ["baker"]}
    deltas, bad = crime_deltas({"crimes": [{**row, "kind": "assault"}]}, state, ["pc"])
    assert bad == [] and size(deltas[0].value[-1]) == "serious"
    _, bad = crime_deltas({"crimes": [{**row, "kind": "jaywalking"}]}, state, ["pc"])
    assert bad and "kind must be" in bad[0][1]
    assert size({"what": "old record"}) == "minor"


def test_a_pack_place_may_name_who_keeps_the_law(tmp_path: Path) -> None:
    folder = tmp_path / "vale"
    folder.mkdir()
    (folder / "setting.toml").write_text(
        'name = "Vale"\n[[places]]\nid = "town"\nname = "Town"\nscale = "location"\n'
        'description = "A town."\nlaw = "the reeve\'s men"\n'
    )
    (place,) = load_setting_pack(folder).places
    assert place.attrs["law"] == "the reeve's men"
    (folder / "setting.toml").write_text(
        'name = "Vale"\n[[places]]\nid = "town"\nname = "Town"\nscale = "location"\n'
        'description = "A town."\nlaw = ""\n'
    )
    with pytest.raises(SettingPackError):
        load_setting_pack(folder)


def _turn(state: GameState, extracted: dict) -> tuple[GameState, FakeProvider, FakeProvider]:
    usage = Usage(0, 0, 0.0)
    narrator = FakeProvider([Completion("The watch arrives.", usage)])
    extractor = FakeProvider([Completion(json.dumps({"deltas": [], **extracted}), usage)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]), narrator, extractor
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        return pipeline.run("I hand over my coin.", state, 1).state, narrator, extractor


def test_a_turn_tells_the_narrator_and_takes_the_fine() -> None:
    state, narrator, extractor = _turn(_state(), {"law": {"choice": "pay"}})
    assert "comes for the player this turn or the next" in narrator.calls[0].messages[-1]["content"]
    assert "## The law" in extractor.calls[0].messages[-1]["content"]
    assert state.entities["pc"].attrs["coins"] == {"mark": 15}
    assert state.entities["inn"].attrs[CRIMES][0]["status"] == "settled"


def test_without_the_law_here_the_extractor_gets_no_law_part() -> None:
    state, _, extractor = _turn(_state(status="suspected"), {"law": {"choice": "pay"}})
    assert "## The law" not in extractor.calls[0].messages[-1]["content"]
    assert state.entities["pc"].attrs["coins"] == {"mark": 20}


def test_an_owed_fine_may_be_paid_before_its_date() -> None:
    state = _state(coins={"penny": 20})
    state = _apply(
        state, law_deltas({"law": {"choice": "pay"}}, state, RS, UNITS, COINS, ["pc"])[0]
    )
    assert law_here(state, RS) is None and law_open(state, RS)
    state.entities["pc"].attrs["coins"] = {"mark": 5}
    _, bad = law_deltas({"law": {"choice": "cells"}}, state, RS, UNITS, COINS, ["pc"])
    assert bad and "only pay" in bad[0][1]
    deltas, bad = law_deltas({"law": {"choice": "pay"}}, state, RS, UNITS, COINS, ["pc"])
    state = _apply(state, deltas)
    assert bad == [] and state.entities["pc"].attrs["coins"] == {"mark": 2}
    assert state.entities["inn"].attrs[CRIMES][0]["status"] == "settled"


def test_giving_up_to_the_law_in_a_fight_ends_the_fight() -> None:
    state = _state()
    state.fight = {"round": 4}
    deltas, bad = law_deltas({"law": {"choice": "cells"}}, state, RS, UNITS, COINS, ["pc"])
    assert bad == [] and deltas[-1].target == "@fight" and deltas[-1].value is None


def test_an_answer_counts_where_the_law_met_the_player() -> None:
    state = _state()
    state.scene = Scene("wilds", ["pc"])  # the extractor moved the party on
    report = {"law": {"choice": "pay"}}
    deltas, bad = law_deltas(report, state, RS, UNITS, COINS, ["pc"], "market")
    state = _apply(state, deltas)
    assert bad == [] and state.entities["pc"].attrs["coins"] == {"mark": 15}
    assert state.entities["inn"].attrs[CRIMES][0]["status"] == "settled"


def test_a_new_unseen_crime_keeps_its_day_for_the_first_roll() -> None:
    state = _state()
    row = {"what": "Took a loaf", "kind": "theft", "place": "market", "seen_by": "nobody"}
    deltas, _ = crime_deltas({"crimes": [row]}, state, ["pc"], today=0)
    state = _apply(state, deltas)
    assert state.entities["market"].attrs[CRIMES][0]["checked"] == 0
    state.clock = 2 * DAY  # a long rest: the first later day rolls
    dice = Dice(seed=3)
    law_upkeep(state, dice, UNITS)
    assert len(dice.log) == 1


def test_stopping_when_the_law_breaks_up_a_fight_ends_it_without_a_fine() -> None:
    state = _state()
    state.entities["inn"].attrs[CRIMES] = []
    state.fight = {"round": 3}
    deltas, bad = law_deltas({"law": {"choice": "pay"}}, state, RS, UNITS, COINS, ["pc"])
    assert bad == [] and [(d.target, d.value) for d in deltas] == [("@fight", None)]


def test_giving_up_to_the_law_stops_the_blows_that_turn() -> None:
    state = _state()
    state.fight = {"round": 3}
    assert gives_up({"yield_to_law": True}, state, RS)
    assert not gives_up({"yield_to_law": False}, state, RS)
    state.fight = {"round": 1}  # the law isn't here yet
    assert not gives_up({"yield_to_law": True}, state, RS)

"""A setting pack's hidden plan that moves on the calendar (D-144, issue #638)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.companions import COMPANION
from aigm.pipeline.extraction import HOME, LAST_PLACE
from aigm.pipeline.plan import (
    PLAN,
    PLANS,
    Clue,
    Move,
    Offer,
    Plan,
    plan_brief,
    plan_deltas,
    plan_schemas,
    plan_upkeep,
    plans_of,
)
from aigm.pipeline.stays import held_deltas
from aigm.ruleset import STAYS
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
UNITS = RS.clock_units()
DAY = UNITS[-1].size
GUIDE = "PLAN GUIDE"
PLAN_ = Plan(
    "A rival wants the mill.",
    (
        Move("fire", 2, "mill", "Smoke rises from the mill.", "The mill is burned."),
        Move("ford", 3, "ford", "Hirelings block the ford.", "A rope bars the ford."),
        Move("end", 5, "mill", "The rival comes for the deed.", "The deed is gone.", True),
    ),
    (Clue("mill", "A purse with the rival's mark."),),
)


def _state(where: str = "mill") -> GameState:
    state = GameState(scene=Scene(where, ["pc", "miller"]))
    state.add(Entity("vale", "place", {"name": "Vale", "scale": "region"}))
    for pid in ("mill", "ford", "inn"):
        state.add(
            Entity(pid, "place", {"name": pid.title(), "scale": "location", "inside": "vale"})
        )
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("miller", "character", {"name": "Hob"}))
    state.party = ["pc"]
    return state


def _upkeep(state: GameState) -> GameState:
    for delta in plan_upkeep(state, (PLAN_,), UNITS):
        state.campaign = delta.value
    return state


def _record(state: GameState) -> dict:
    return (state.campaign or {}).get(PLAN, {})


def test_twenty_turns_on_one_day_move_nothing_and_a_new_day_moves_only_the_due() -> None:
    state = _state()
    for turn in range(20):
        state.clock = turn  # rounds pass, still day 1
        assert plan_upkeep(state, (PLAN_,), UNITS) == []
    state.clock = DAY  # day 2
    state = _upkeep(state)
    assert _record(state)["done"] == ["fire"] and _record(state)["live"] == ["fire"]
    state.clock = 3 * DAY  # day 4: the ford's move, not the final one
    state = _upkeep(state)
    assert _record(state)["done"] == ["fire", "ford"]
    assert _record(state)["live"] == ["fire"]  # the ford is elsewhere


def test_the_narrator_sees_only_released_parts() -> None:
    state = _state("inn")
    text, offer = plan_brief(state, (PLAN_,), ["miller"], GUIDE)
    assert text == "" and offer == Offer()  # nothing done, no clue here
    state = _state()
    text, _ = plan_brief(state, (PLAN_,), ["miller"], GUIDE)
    assert "A purse with the rival's mark" in text and "A rival wants" not in text
    state.clock = DAY
    state = _upkeep(state)
    text, offer = plan_brief(state, (PLAN_,), ["miller"], GUIDE)
    assert text.startswith("\nPLAN GUIDE") and "Happening now (fire): Smoke rises" in text
    assert "Behind it: A rival wants the mill." in text and offer.live == ("fire",)
    assert "Hirelings" not in text and "deed" not in text


def test_a_move_elsewhere_leaves_a_trace_and_news() -> None:
    state = _state("inn")
    state.clock = 2 * DAY
    state = _upkeep(state)
    assert _record(state)["live"] == []
    text, offer = plan_brief(state, (PLAN_,), ["miller"], GUIDE)
    assert "News someone present may tell" in text and offer.news == "fire"
    assert plan_brief(state, (PLAN_,), [], GUIDE)[1].news is None  # nobody to tell it
    deltas, bad = plan_deltas({"plan_heard": ["fire"]}, state, offer)
    assert bad == []
    state.campaign = deltas[0].value
    assert plan_brief(state, (PLAN_,), ["miller"], GUIDE)[1].news == "ford"
    state.scene = Scene("mill", ["pc"])
    text, _ = plan_brief(state, (PLAN_,), [], GUIDE)
    assert "At Mill (mill), left behind: The mill is burned." in text


def test_a_live_move_stays_offered_until_shown_and_the_final_one_finds_the_party() -> None:
    state = _state()
    state.clock = DAY
    state = _upkeep(state)
    _, offer = plan_brief(state, (PLAN_,), [], GUIDE)
    assert plan_brief(state, (PLAN_,), [], GUIDE)[1].live == ("fire",)  # a quiet turn: still there
    deltas, bad = plan_deltas({"plan_shown": ["fire", "end"]}, state, offer)
    assert len(bad) == 1  # only what was offered
    state.campaign = deltas[0].value
    assert plan_brief(state, (PLAN_,), [], GUIDE)[1].live == ()
    state.scene = Scene("inn", ["pc"])
    state.clock = 4 * DAY
    state = _upkeep(state)
    text, offer = plan_brief(state, (PLAN_,), [], GUIDE)
    assert offer.live == ("end",) and "comes to a head" in text and "hard choice" in text


def test_a_missed_live_move_counts_as_shown_after_two_turns_on_offer() -> None:
    # #836: the extractor never reported the opening event, so it was replayed on turns 21
    # and 59 of the d20 evening. Quiet turns and fights don't count; the final move waits.
    state = _state()
    state.clock = DAY
    state = _upkeep(state)
    for quiet in (True, True):
        _, offer = plan_brief(state, (PLAN_,), [], GUIDE, quiet=quiet)
        assert plan_deltas({}, state, offer) == ([], [])
    state.fight = {"round": 1}
    _, offer = plan_brief(state, (PLAN_,), [], GUIDE)
    assert offer.lapse == () and plan_deltas({}, state, offer) == ([], [])
    state.fight = None
    _, offer = plan_brief(state, (PLAN_,), [], GUIDE)
    (delta,), _ = plan_deltas({}, state, offer)
    state.campaign = delta.value
    assert plan_brief(state, (PLAN_,), [], GUIDE)[1].live == ("fire",)  # one turn: still there
    (delta,), _ = plan_deltas({}, state, offer)
    state.campaign = delta.value
    text, offer = plan_brief(state, (PLAN_,), [], GUIDE)
    assert offer.live == () and "left behind: The mill is burned." in text
    state.scene = Scene("inn", ["pc"])
    state.clock = 4 * DAY
    state = _upkeep(state)
    for _ in range(3):
        _, offer = plan_brief(state, (PLAN_,), [], GUIDE)
        assert offer.live == ("end",) and offer.lapse == ()


PEOPLE = Plan(
    "The bailiff wants the ford.",
    (
        Move("duel", 2, "ford", "Hob fights at the ford.", "A cap floats.", dies=("miller",)),
        Move("flight", 3, "inn", "Ada flees.", "A shoe.", after="duel", goes=(("ada", "inn"),)),
        Move("end", 5, "mill", "The bailiff takes the mill.", "New locks.", True, dies=("ada",)),
    ),
    foe="bailiff",
)


def _people(where: str) -> GameState:
    state = _state(where)
    state.scene = Scene(where, ["pc"])
    for eid in ("ada", "bailiff"):
        state.add(Entity(eid, "character", {"name": eid.title(), "home": "mill"}))
    job = {"giver": "miller", "status": "accepted", "goal": "Fetch flour", "steps": []}
    state.add(Entity("job", "job", job))
    return state


def _days(state: GameState, *days: int) -> GameState:
    for day in days:
        state.clock = (day - 1) * DAY
        for delta in plan_upkeep(state, (PEOPLE,), UNITS):
            state = apply_delta(state, delta)
    return state


def test_a_move_the_party_misses_changes_the_people_it_names() -> None:
    state = _days(_people("inn"), 2)
    hob = state.entities["miller"].attrs
    assert hob["dead"] is True and hob[LAST_PLACE] == "ford"
    assert state.entities["job"].attrs["status"] == "failed"  # nobody left to pay for it
    state.scene = Scene("mill", ["pc"])
    state = _days(state, 3)
    ada = state.entities["ada"].attrs
    assert (ada[HOME], ada[LAST_PLACE], ada.get("dead")) == ("inn", "inn", None)
    # The final move is for the party to settle; only when its day passes does it play out.
    state = _days(state, 5)
    assert state.entities["ada"].attrs.get("dead") is None
    state = _days(state, 6)
    assert state.entities["ada"].attrs["dead"] is True
    assert _record(state)["ended"] == {"pack": "came to a head"}


def test_a_companion_who_waited_waits_where_a_move_takes_them() -> None:
    state = _people("vale")
    state.entities["ada"].attrs |= {COMPANION: True, STAYS: "mill"}
    state = _days(state, 2, 3)
    assert state.entities["ada"].attrs[STAYS] == "inn"
    for place, there in (("mill", False), ("inn", True)):
        state.scene = Scene(place, ["pc"])
        joins = [d.value for d in held_deltas(state) if d.path == "present"]
        assert ("ada" in joins) is there


def test_the_story_decides_a_move_that_happens_before_the_party() -> None:
    state = _days(_people("ford"), 2)
    assert _record(state)["live"] == ["duel"] and "dead" not in state.entities["miller"].attrs
    _, offer = plan_brief(state, (PEOPLE,), [], GUIDE)
    for delta in plan_deltas({"plan_shown": ["duel"]}, state, offer)[0]:
        state = apply_delta(state, delta)
    state.scene = Scene("inn", ["pc"])
    assert "dead" not in _days(state, 2).entities["miller"].attrs  # the party saw to it
    # Walking off without seeing it leaves him to it.
    state = _days(_people("ford"), 2)
    state.scene = Scene("inn", ["pc"])
    assert _days(state, 2).entities["miller"].attrs["dead"] is True


def test_a_move_waits_while_someone_it_changes_is_with_the_party() -> None:
    state = _people("inn")
    state.scene = Scene("inn", ["pc", "miller"])
    state = _days(state, 2)
    assert _record(state) == {} and "dead" not in state.entities["miller"].attrs
    state.scene = Scene("inn", ["pc"])
    assert _days(state, 2).entities["miller"].attrs["dead"] is True


def test_a_move_the_party_took_someone_from_waits_until_they_part() -> None:
    state = _people("ford")
    state.scene = Scene("ford", ["pc", "miller"])
    state = _days(state, 2)
    assert _record(state)["live"] == ["duel"]
    state.scene = Scene("inn", ["pc", "miller"])
    state = _days(state, 2)
    assert (_record(state)["done"], _record(state)["live"]) == ([], [])
    assert "dead" not in state.entities["miller"].attrs
    state.scene = Scene("inn", ["pc"])
    assert _days(state, 2).entities["miller"].attrs["dead"] is True


def test_a_beaten_plans_unseen_move_changes_nobody() -> None:
    state = _days(_people("ford"), 2)
    assert _record(state)["live"] == ["duel"]
    state.entities["bailiff"].attrs["dead"] = True
    state.scene = Scene("inn", ["pc"])
    state = _days(state, 2)
    assert _record(state)["ended"] == {"pack": "beaten"}
    assert "dead" not in state.entities["miller"].attrs


def _run(moves: tuple[Move, ...], state: GameState, *days: int) -> GameState:
    for day in days:
        state.clock = (day - 1) * DAY
        for delta in plan_upkeep(state, (Plan("The bailiff wants the mill.", moves),), UNITS):
            state = apply_delta(state, delta)
    return state


END = Move("end", 9, "mill", "He takes the mill.", "New locks.", True, needs=("ada",))


def test_an_unseen_move_that_lost_someone_it_needs_changes_nobody() -> None:
    duel = Move("duel", 2, "ford", "Ada ambushes Hob.", "x", dies=("miller",), needs=("ada",))
    state = _run((duel, END), _people("ford"), 2)
    assert _record(state)["live"] == ["duel"]
    state.entities["ada"].attrs["dead"] = True
    state.scene = Scene("inn", ["pc"])
    state = _run((duel, END), state, 2)
    assert (_record(state)["done"], _record(state)["stopped"]) == ([], ["duel"])
    assert "dead" not in state.entities["miller"].attrs


def test_what_follows_from_an_open_move_waits_until_it_is_settled() -> None:
    duel = Move("duel", 2, "ford", "Ada ambushes a rider.", "x", needs=("ada",))
    death = Move("death", 3, "mill", "Hob is killed for it.", "y", after="duel", dies=("miller",))
    state = _run((duel, death, END), _people("ford"), 2, 3)
    assert (_record(state)["done"], _record(state)["live"]) == (["duel"], ["duel"])
    lost = state.copy()
    lost.entities["ada"].attrs["dead"] = True
    lost = _run((duel, death, END), lost, 4)
    assert _record(lost)["stopped"][:2] == ["duel", "death"]
    assert "dead" not in lost.entities["miller"].attrs
    state.scene = Scene("inn", ["pc"])  # nobody stopped it, so both happen
    assert _run((duel, death, END), state, 4).entities["miller"].attrs["dead"] is True


def test_moves_happen_in_the_order_of_their_days_however_far_the_clock_jumps() -> None:
    death = Move("death", 3, "ford", "Hob dies.", "x", dies=("miller",))
    wedding = Move("wed", 2, "mill", "Hob weds.", "y", needs=("miller",))
    for days in ((4,), (2, 3, 4)):
        state = _run((death, wedding, END), _people("inn"), *days)
        assert _record(state)["done"] == ["wed", "death"]


def test_a_waiting_move_stays_waiting_while_the_plot_is_off() -> None:
    for day, move in ((2, "duel"), (6, "end")):
        who = "miller" if move == "duel" else "ada"
        state = _people("inn") if move == "duel" else _days(_people("inn"), 2, 3)
        state.scene = Scene("inn", ["pc", who])
        state = _days(state, *range(4, day + 1), day)
        state.campaign = {**(state.campaign or {}), "plot": {"pace": "off"}}
        state.scene = Scene("inn", ["pc"])
        state = _days(state, day)
        assert "dead" not in state.entities[who].attrs
        state.campaign = {**state.campaign, "plot": {"pace": "full"}}
        assert _days(state, day).entities[who].attrs["dead"] is True


def test_what_follows_a_waiting_move_waits_too() -> None:
    state = _people("inn")
    state.scene = Scene("inn", ["pc", "miller"])  # so the duel waits
    state = _days(state, 2, 3)
    assert _record(state) == {} and LAST_PLACE not in state.entities["ada"].attrs
    state.entities["miller"].attrs["dead"] = True  # some other way
    assert _record(_days(state, 3))["stopped"] == ["duel", "flight"]
    state.entities["miller"].attrs["dead"] = False
    state.scene = Scene("inn", ["pc"])
    assert _record(_days(state, 3))["done"] == ["duel", "flight"]


def test_a_plans_foe_killed_by_another_plan_ends_it_before_its_later_moves() -> None:
    kill = Move("kill", 2, "ford", "Ada dies.", "x", dies=("ada",))
    pack = Plan("The bailiff wants the mill.", (kill, END))
    for day in (2, 3):  # on the same day, or later
        hers = Plan("Ada wants the inn.", (Move("p1-m", day, "inn", "She takes it.", "y"),))
        plans = (pack, replace(hers, foe="ada", id="p1"))
        for days in ((4,), (2, 3, 4)):
            state = _people("inn")
            for now in days:
                state.clock = (now - 1) * DAY
                for delta in plan_upkeep(state, plans, UNITS):
                    state = apply_delta(state, delta)
            record = _record(state)
            assert (record["done"], record["ended"]) == (["kill"], {"p1": "beaten"})


def test_a_final_move_that_lost_someone_it_needs_never_plays_out() -> None:
    state = _run((END,), _people("inn"), 9)
    assert _record(state)["live"] == ["end"]
    state.entities["ada"].attrs["dead"] = True
    record = _record(_run((END,), state, 10))
    assert record["ended"] == {"pack": "beaten"}
    assert (record["done"], record["stopped"]) == ([], ["end"])  # so its trace is never news


def test_an_open_move_stops_once_someone_it_needs_dies_there() -> None:
    ambush = Move("ambush", 2, "ford", "Ada ambushes Hob.", "An arrow.", needs=("ada",))
    state = _run((ambush, END), _people("ford"), 2)
    assert _record(state)["live"] == ["ambush"]
    state.entities["ada"].attrs["dead"] = True
    record = _record(_run((ambush, END), state, 2))
    assert (record["live"], record["done"], record["stopped"]) == ([], [], ["ambush"])


@pytest.mark.parametrize("move", [END, replace(END, final=False, place="inn")])
def test_a_foe_killed_while_a_move_is_open_and_unseen_leaves_no_trace_of_it(move: Move) -> None:
    state, plan = _people("inn"), Plan("A lord.", (move,), (), foe="miller")
    for day in (9, 9, 10):
        state.clock = (day - 1) * DAY
        for delta in plan_upkeep(state, [plan], UNITS):
            state = apply_delta(state, delta)
        state.entities["miller"].attrs["dead"] = True
    record = _record(state)
    assert record["ended"] == {"pack": "beaten"}
    assert (record["done"], record["stopped"], record["live"]) == ([], ["end"], [])


def test_a_move_does_not_move_someone_who_died_before_it_was_left() -> None:
    state = _days(_people("ford"), 2)
    state.entities["miller"].attrs |= {"dead": True, LAST_PLACE: "mill"}
    state.scene = Scene("inn", ["pc"])
    assert _days(state, 2).entities["miller"].attrs[LAST_PLACE] == "mill"


def test_the_final_move_stays_open_while_someone_it_changes_is_with_the_party() -> None:
    state = _days(_people("inn"), 2, 3)
    state.scene = Scene("inn", ["pc", "ada"])
    state = _days(state, 5, 6)
    assert "end" in _record(state)["live"] and not _record(state).get("ended")
    state.scene = Scene("inn", ["pc"])
    state = _days(state, 7)
    assert state.entities["ada"].attrs["dead"] is True
    assert _record(state)["ended"] == {"pack": "came to a head"}


def test_moves_that_come_due_together_heed_who_died_in_the_earlier_ones() -> None:
    plan = Plan(
        "The bailiff wants the mill.",
        (
            Move("duel", 2, "ford", "Hob fights.", "A cap floats.", dies=("miller",)),
            Move("wed", 2, "mill", "Hob weds.", "Rice.", needs=("miller",)),
            Move("end", 9, "mill", "He takes the mill.", "New locks.", True),
        ),
    )
    state = _people("inn")
    state.clock = 3 * DAY
    for delta in plan_upkeep(state, (plan,), UNITS):
        state = apply_delta(state, delta)
    assert (_record(state)["done"], _record(state)["stopped"]) == (["duel"], ["wed"])


def test_a_move_that_needs_the_dead_never_comes_and_neither_does_what_follows() -> None:
    state = _people("inn")
    state.entities["miller"].attrs["dead"] = True
    state = _days(state, 2, 3)
    record = _record(state)
    assert record["stopped"] == ["duel", "flight"] and record["done"] == []
    assert plan_brief(state, (PEOPLE,), ["pc"], GUIDE)[0] == ""  # no trace and no news of it
    state.entities["ada"].attrs["dead"] = True
    assert _record(_days(state, 5))["ended"] == {"pack": "beaten"}  # its end can't come


def test_a_plan_added_to_the_pack_stays_out_of_a_campaign_with_plans_of_its_own() -> None:
    state = _people("inn")
    assert plans_of(state, PEOPLE) == (PEOPLE,)
    own = Plan("A smuggler wants the inn.", (Move("p1-m", 50, "inn", "x", "y"),), id="p1")
    state.campaign = {PLANS: [own.to_json()]}
    assert plans_of(state, PEOPLE) == (own,)
    state.campaign = {PLANS: [own.to_json()], PLAN: {"done": ["duel"]}}
    assert plans_of(state, PEOPLE) == (PEOPLE, own)  # it began here, and ran before the other


def test_beating_the_person_behind_a_packs_plan_ends_it() -> None:
    state = _people("inn")
    state.entities["bailiff"].attrs["dead"] = True
    state = _days(state, 5)
    assert _record(state)["ended"] == {"pack": "beaten"} and _record(state)["done"] == []


def test_a_pack_plan_loads_and_bad_ones_are_refused(tmp_path: Path) -> None:
    folder = tmp_path / "vale"
    folder.mkdir()
    head = (
        'name = "Vale"\n[[places]]\nid = "mill"\nname = "Mill"\nscale = "location"\n'
        'description = "A mill."\n'
    )
    plan = (
        '[plan]\nwho = "A rival wants the mill."\n[[plan.moves]]\nid = "fire"\nday = 2\n'
        'place = "mill"\nwhat = "Smoke."\ntrace = "Ash."\nfinal = true\n'
        '[[plan.clues]]\nplace = "mill"\ntext = "A purse."\n'
    )
    (folder / "setting.toml").write_text(head + plan)
    loaded = load_setting_pack(folder).plan
    assert loaded == Plan(
        "A rival wants the mill.",
        (Move("fire", 2, "mill", "Smoke.", "Ash.", True),),
        (Clue("mill", "A purse."),),
    )
    folk = "".join(f'[[people]]\nid = "{p}"\nname = "{p}"\nhome = "mill"\n' for p in ("hob", "ada"))
    more = plan.replace("[plan]\n", '[plan]\nfoe = "hob"\n').replace(
        "final = true\n",
        '[[plan.moves]]\nid = "flight"\nday = 3\nplace = "mill"\nwhat = "Off."\ntrace = "Gone."\n'
        'after = "fire"\nneeds = ["hob"]\ndies = ["hob"]\ngoes = { ada = "mill" }\n',
    )
    (folder / "setting.toml").write_text(head + folk + more)
    changed = load_setting_pack(folder).plan
    assert changed is not None and changed.foe == "hob"
    move = changed.moves[1]
    assert (move.after, move.needs, move.dies) == ("fire", ("hob",), ("hob",))
    assert move.goes == (("ada", "mill"),)
    for good, wrong in (
        ('foe = "hob"', 'foe = "nobody"'),
        ('after = "fire"', 'after = "flight"'),
        ('after = "fire"', 'after = ["fire"]'),
        ("day = 3", "day = 1"),  # before the move it follows
        ('dies = ["hob"]', 'dies = ["mill"]'),
        ('ada = "mill"', 'ada = "ada"'),
        ('ada = "mill"', 'nobody = "mill"'),
        ("needs =", "wants ="),
    ):
        (folder / "setting.toml").write_text(head + folk + more.replace(good, wrong))
        with pytest.raises(SettingPackError):
            load_setting_pack(folder)
    for bad in ("day = 2\n", 'place = "mill"\n'):
        (folder / "setting.toml").write_text(
            head + plan.replace(bad, bad.replace("2", "0").replace('"mill"', '"nowhere"'), 1)
        )
        with pytest.raises(SettingPackError):
            load_setting_pack(folder)


def test_a_turn_offers_the_move_and_marks_it_shown() -> None:
    usage = Usage(0, 0, 0.0)
    narrator = FakeProvider([Completion("Smoke rises from the mill.", usage)])
    report = {"deltas": [], "plan_shown": ["fire"]}
    extractor = FakeProvider([Completion(json.dumps(report), usage)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]), narrator, extractor
    )
    state = _state()
    state.clock = DAY
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.hidden_plan = PLAN_
        after = pipeline.run("I look at the mill.", state, 1).state
    assert "Happening now (fire)" in narrator.calls[0].messages[-1]["content"]
    assert "## The hidden plan" in extractor.calls[0].messages[-1]["content"]
    assert _record(after)["shown"] == ["fire"] and _record(after)["done"] == ["fire"]


def test_the_extractor_fields_name_each_offered_id_with_its_text() -> None:
    fields = plan_schemas(Offer(("fire",), "ford"), (PLAN_,))
    assert "fire: Smoke rises from the mill." in fields["plan_shown"]["description"]
    assert "ford: A rope bars the ford." in fields["plan_heard"]["description"]


def test_a_plans_move_leaves_no_room_for_a_companions_small_moment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calm = []

    def seen(state: GameState, said: str, still: bool, *rest: object) -> tuple[str, bool]:
        calm.append(still)
        return "", False

    monkeypatch.setattr("aigm.pipeline.turn.voices_brief", seen)
    done = Completion('{"kind":"freeform","deltas":[]}', Usage(0, 0, 0.0))
    for clock in (0, DAY):
        state = _state()
        state.clock = clock
        providers = Providers(*(FakeProvider([done]) for _ in range(3)))
        with MemoryStore(":memory:") as memory:
            pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
            pipeline.hidden_plan = PLAN_
            pipeline.run("I look at the mill.", state, 1)
    assert calm == [True, False]  # nothing is due on the first day; the mill burns on the next

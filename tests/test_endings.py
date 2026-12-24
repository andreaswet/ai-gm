"""The ways a setting pack's adventure can end, and what each changes (D-337)."""

import json
import re
import shutil
from dataclasses import replace
from functools import partial
from pathlib import Path

import pytest

from aigm.core import Entity, GameState, apply_delta
from aigm.core.standing import RELATIONSHIP, STANDING, group_score, standing
from aigm.core.state import LAST_PLACE, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.endings import Ending, ending_deltas
from aigm.pipeline.plan import (
    HEAD,
    PACK,
    Move,
    Offer,
    Plan,
    done_moves,
    ended,
    finished,
    plan_brief,
    plan_upkeep,
)
from aigm.pipeline.prep import prep_due
from aigm.pipeline.when import When
from aigm.rulesets.d20 import CLOCK_UNITS
from aigm.rulesets.d20_dr import with_rules_pack
from aigm.session import CampaignSession, fake_providers
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
RULES = SAMPLE.parents[1] / "rules" / "d20_dr-sample"
STORM = Move("storm", 3, "keep", "The mob storms the keep.", "The gate hangs open.", True)
PLAN = Plan("A lord wants the vale.", (STORM,), (), foe="lord")
FREED = Ending(
    "freed",
    When(dead=("lord",)),
    "The lord is dead and the vale is free.",
    goes=(("maid", "mill"),),
    places={"keep": "An empty keep."},
    standing={"guild": 30, "maid": 20, "reeve": 20},
)
BURNED = Ending(
    "burned", When(moves=("storm",)), "The mob burned the keep.", dies=("maid", "reeve")
)


def _state() -> GameState:
    state = GameState(scene=Scene("mill", ["pc", "reeve"]))
    for pid in ("mill", "keep"):
        state.add(Entity(pid, "place", {"name": pid, "description": "As ever."}))
    for eid in ("pc", "reeve", "maid", "lord"):
        state.add(Entity(eid, "character", {"name": eid, LAST_PLACE: "keep"}))
    state.entities["reeve"].attrs[RELATIONSHIP] = {"score": 90, "lost": 0}
    state.add(Entity("guild", "faction", {"name": "Guild", "members": []}))
    return state


def _played(state: GameState, day: int = 1) -> GameState:
    """One turn of the plan's upkeep and then its endings."""
    state.turn += 1
    state.clock = (day - 1) * CLOCK_UNITS[-1].size
    ending = partial(ending_deltas, plan=PLAN, endings=[FREED, BURNED])
    for delta in plan_upkeep(state, [PLAN], CLOCK_UNITS, ending):
        state = apply_delta(state, delta)
    for delta in ending_deltas(state, PLAN, [FREED, BURNED]):
        state = apply_delta(state, delta)
    return state


def test_a_death_ends_it_and_changes_places_people_and_standing() -> None:
    state = _played(_state())
    assert ended(state) == {}
    state.entities["lord"].attrs["dead"] = True
    state = _played(state)
    assert ended(state) == {PACK: FREED.text} and finished(state) == {PACK: state.turn}
    assert state.entities["maid"].attrs[LAST_PLACE] == "mill"
    assert state.entities["keep"].attrs["description"] == "An empty keep."
    assert group_score(state.entities["guild"].attrs) == 30
    assert standing(state.entities["reeve"].attrs) == 100  # the most there is
    assert standing(state.entities["maid"].attrs) is None  # never met the party


def test_the_plans_last_move_ends_it_another_way_and_spares_who_is_with_the_party() -> None:
    state = _played(_state(), day=4)
    assert ended(state) == {PACK: BURNED.text}
    assert state.entities["maid"].attrs["dead"] is True
    assert "dead" not in state.entities["reeve"].attrs


@pytest.mark.parametrize("jump", [False, True])
def test_an_early_end_comes_before_later_moves_when_days_pass_at_once(jump: bool) -> None:
    fire = Move("fire", 2, "keep", "The barn burns.", "Ashes.")
    raid = Move("raid", 4, "keep", "Riders kill the maid.", "A grave.", True, dies=("maid",))
    plan = Plan("A lord wants the vale.", (fire, raid), (), foe="lord")
    ending = partial(
        ending_deltas, plan=plan, endings=[Ending("ashes", When(moves=("fire",)), "All is ash.")]
    )
    state = _state()
    for day in [6] if jump else range(1, 7):
        state.turn += 1
        state.clock = (day - 1) * CLOCK_UNITS[-1].size
        for delta in plan_upkeep(state, [plan], CLOCK_UNITS, ending):
            state = apply_delta(state, delta)
        for delta in ending(state):
            state = apply_delta(state, delta)
    assert ended(state) == {PACK: "All is ash."}
    assert "dead" not in state.entities["maid"].attrs and done_moves(state) == {"fire"}


def test_a_death_comes_before_the_days_that_pass_after_it() -> None:
    state = _state()
    state.entities["maid"].attrs["dead"] = True
    lost = Ending("lost", When(dead=("maid",)), "The maid is dead.")
    ending = partial(ending_deltas, plan=PLAN, endings=[lost, BURNED])
    state.clock = 5 * CLOCK_UNITS[-1].size
    for delta in plan_upkeep(state, [PLAN], CLOCK_UNITS, ending):
        state = apply_delta(state, delta)
    assert ended(state) == {PACK: "The maid is dead."} and done_moves(state) == set()


def test_a_move_about_to_play_out_never_does_once_it_is_over() -> None:
    state = _played(_state(), day=3)
    assert "Happening now (storm)" in plan_brief(state, [PLAN], (), "")[0]
    sealed = Ending("sealed", When(at={"pc": "mill"}), "The gate is sealed.")
    for delta in ending_deltas(state, PLAN, [sealed]):
        state = apply_delta(state, delta)
    assert plan_brief(state, [PLAN], (), "") == ("", Offer())
    assert done_moves(state) == set() and ended(state) == {PACK: "The gate is sealed."}


def test_what_an_ending_costs_with_someone_can_be_made_good() -> None:
    state = _state()
    state.entities["reeve"].attrs[RELATIONSHIP] = {"score": 10, "lost": 5}
    hated = Ending("hated", When(at={"pc": "mill"}), "All is lost.", standing={"reeve": -30})
    for delta in ending_deltas(state, PLAN, [hated]):
        state = apply_delta(state, delta)
    assert state.entities["reeve"].attrs[RELATIONSHIP] == {"score": -20, "lost": 35}


def test_an_adventure_that_never_ran_in_this_campaign_has_no_end() -> None:
    state = _state()
    state.entities["lord"].attrs["dead"] = True
    theirs = Plan("A wolf wants the sheep.", (Move("w", 9, "mill", "It eats.", "Wool."),), ())
    state.campaign = {"plans": [replace(theirs, id="wolf").to_json()]}
    assert ending_deltas(state, PLAN, [FREED]) == []


def test_it_ends_once_and_no_second_way() -> None:
    state = _played(_state(), day=4)
    state.entities["lord"].attrs["dead"] = True
    assert ending_deltas(state, PLAN, [FREED, BURNED]) == []  # nor again on the same turn
    state = _played(state, day=5)
    assert ended(state) == {PACK: BURNED.text}
    assert STANDING not in state.entities["guild"].attrs


def test_the_next_adventure_is_made_up_once_the_end_is_told() -> None:
    state = _played(_state())
    assert not prep_due(state, PLAN, state.turn)
    state.entities["lord"].attrs["dead"] = True
    state = _played(state)
    assert not prep_due(state, PLAN, state.turn)
    assert prep_due(state, PLAN, state.turn + 1)


def test_a_plan_that_ended_before_in_no_listed_way_stays_as_it_ended() -> None:
    state = _state()
    state.turn = 5
    state.campaign = {"plan": {"done": ["storm"], "ended": {PACK: HEAD}, "finished": {PACK: 4}}}
    assert ending_deltas(state, PLAN, [BURNED]) == []


def test_the_task_that_ends_it_is_told_as_the_end_on_the_same_turn() -> None:
    usage, rules = Usage(0, 0, 0.0), with_rules_pack(RULES)
    task = {"id": "seal", "name": "Seal the gate", "roll": "agility", "successes": 1}
    intent = {"kind": "freeform", "task": "seal"}
    for seed in range(1, 40):
        state = _state()
        state.party = ["pc"]
        state.entities["pc"].attrs |= rules.new_character({"name": "Wren"})
        state.entities["mill"].attrs["tasks"] = [{**task, "done": "The gate is shut."}]
        said = [json.dumps(intent), "So it goes.", '{"deltas": []}']
        models = Providers(*(FakeProvider([Completion(text, usage)]) for text in said))
        pipeline = TurnPipeline(rules, models, MemoryStore(":memory:"), TurnPrompts.load(), "pc")
        pipeline.hidden_plan = PLAN
        pipeline.endings = (
            Ending("sealed", When(tasks=("seal",)), "The gate is sealed for good."),
        )
        after = pipeline.run("I seal it.", state, seed).state
        if after.entities["mill"].attrs["tasks"][0].get("status") == "done":
            break
        assert ended(after) == {}
    assert ended(after) == {PACK: "The gate is sealed for good."}
    assert "The gate is sealed for good." in str(models.narrator.calls[0].messages)


TOML = """
[[endings]]
id = "drowned"
on = { dead = ["boardwalk_cutpurse"] }
text = "The cutpurse is dead, and the traps are safe."
goes = { brenna_smith = "reedcross" }
places = { mereward = "A quiet marsh village where people sleep well again." }
standing = { osk_ferryman = 10, marsh_folk = 25 }

[[endings]]
id = "caught"
on = { moves = ["cutter_caught"] }
text = "The village caught the cutter without help."
dies = ["osk_ferryman"]

[[nations]]
id = "marsh_folk"
name = "The Marsh Folk"
adjective = "Marsh"
ports = ["reedcross"]
description = "Eel fishers."
goal = "Be left alone."
"""


def _data(tmp_path: Path, toml: str = TOML) -> Path:
    pack = shutil.copytree(SAMPLE, tmp_path / "data" / "settings" / "brackenreach")
    shutil.copytree(RULES, tmp_path / "data" / "rules" / "sample")
    with (pack / "setting.toml").open("a") as file:
        file.write(toml)
    return tmp_path / "data"


@pytest.mark.parametrize(("deaths", "how"), [(True, "traps are safe"), (False, "without help")])
def test_each_ending_is_told_once_in_a_campaign(tmp_path: Path, deaths: bool, how: str) -> None:
    data = _data(tmp_path)
    pack = data / "settings" / "brackenreach" / "setting.toml"
    pack.write_text(re.sub(r"^day = \d", "day = 1", pack.read_text(), flags=re.M))
    path, usage = tmp_path / "c.sqlite3", Usage(0, 0, 0.0)
    CampaignSession.create(
        path,
        "d20_dr",
        "Ann",
        1,
        providers_factory=fake_providers,
        setting_id="brackenreach",
        rules_pack="sample",
        data_dir=data,
    )

    def turn(report: dict[str, object], intent: str = '{"kind":"freeform"}') -> tuple:
        narrator = FakeProvider([Completion("So it goes.", usage)] * 3)
        said = json.dumps({"deltas": [], **report})

        def scripted(_text: str) -> Providers:
            return Providers(
                FakeProvider([Completion(intent, usage)] * 3),
                narrator,
                FakeProvider([Completion(said, usage)] * 3),
            )

        game = CampaignSession.open(path, providers_factory=scripted, data_dir=data)
        game.play_turn("I act.")
        return game, "\n".join(str(m) for call in narrator.calls for m in call.messages)

    turn({"scene": {"location": "reedcross", "came_along": [], "arrived": []}})
    if deaths:
        turn({"deaths": [{"id": "boardwalk_cutpurse", "cause": "He drowned."}]})
    rest = '{"kind":"rest","actor":"player","params":{"length":"long"}}'
    told = []
    for _ in range(6):
        game, sent = turn({}, rest)
        told.append(how in sent and "An adventure ended" in sent)
        if told[-2:] == [True, False]:
            break
    assert told.count(True) == 1 and told[-1] is False
    people = game._state.entities
    assert (people["osk_ferryman"].attrs.get("dead") is True) is not deaths
    assert group_score(people["marsh_folk"].attrs) == (25 if deaths else 0)


@pytest.mark.parametrize(
    ("good", "bad", "why"),
    [
        ('["boardwalk_cutpurse"]', '["nobody"]', "ending drowned on dead must list IDs"),
        ("on = { moves", "on = { luck", "ending caught on needs at least one of"),
        ('{ brenna_smith = "reedcross" }', '{ brenna_smith = "nowhere" }', "goes must give people"),
        ('dies = ["osk_ferryman"]', 'dies = ["mereward"]', "dies must name people"),
        ("{ mereward =", "{ osk_ferryman =", "places must give places"),
        ("marsh_folk = 25", "mereward = 25", "standing must give people or groups"),
        ("marsh_folk = 25", 'marsh_folk = "more"', "standing must give people or groups"),
        ('id = "caught"', 'id = "drowned"', "ending IDs must be unique"),
        ('text = "The village', 'told = "The village', "unknown fields told"),
        ("The village caught", "The village caught" + " and" * 60, "at most 60 words"),
    ],
)
def test_a_bad_ending_is_refused(tmp_path: Path, good: str, bad: str, why: str) -> None:
    assert good in TOML
    data = _data(tmp_path, TOML.replace(good, bad))
    with pytest.raises(SettingPackError, match=why):
        load_setting_pack(data / "settings" / "brackenreach")

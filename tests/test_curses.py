"""A setting's curse: the dead of a region rise at sunset until it is lifted (D-336)."""

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from aigm.core import Entity, GameState, apply_delta
from aigm.core.state import LAST_PLACE, WAS_HERO, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.curses import CURSE, RISEN_FROM, Curse, curse_deltas, death_notes, sunsets
from aigm.pipeline.extraction import HOME
from aigm.pipeline.intent import START_FOE
from aigm.pipeline.when import When
from aigm.rulesets.d20 import CLOCK_UNITS
from aigm.rulesets.d20_dr import with_rules_pack
from aigm.rulesets.d20_dr.sheet import DAY, HOUR, HURTS
from aigm.rulesets.simple_d6 import SimpleD6
from aigm.session import CampaignSession, fake_providers
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
RULES = SAMPLE.parents[1] / "rules" / "d20_dr-sample"
DR = with_rules_pack(RULES)
UNITS = DR.clock_units()
CURSE_ = Curse("vale", "ghoul", "The air clears.", {"lord": "crypt"}, When(dead=("witch",)))
DUSK = 12 * HOUR


def _state(where: str = "mill") -> GameState:
    state = GameState(scene=Scene(where, ["pc"]))
    state.add(Entity("vale", "place", {"name": "Vale", "scale": "region"}))
    for pid in ("mill", "crypt"):
        state.add(
            Entity(pid, "place", {"name": pid.title(), "scale": "location", "inside": "vale"})
        )
    state.add(Entity("far", "place", {"name": "Far", "scale": "location"}))
    for eid in ("pc", "miller", "lord", "witch"):
        state.add(Entity(eid, "character", {"name": f"The {eid}", LAST_PLACE: "mill"}))
    return state


def _on(state: GameState, clock: int, curse: Curse = CURSE_) -> tuple[GameState, list[str]]:
    """The curse as it stands at ``clock``."""
    state.clock = clock
    deltas, names = curse_deltas(state, curse, DR, UNITS, ["pc"])
    for delta in deltas:
        assert DR.validate_delta(delta, state.to_json()), delta
        state = apply_delta(state, delta)
    return state, names


def _killed(state: GameState, eid: str, clock: int, place: str = "mill") -> GameState:
    state.entities[eid].attrs |= {"dead": True, LAST_PLACE: place}
    state.clock = clock
    for delta in death_notes(state, CURSE_, DR, UNITS, ["pc"]):
        state = apply_delta(state, delta)
    return state


def test_the_sun_sets_at_the_first_dark_hour() -> None:
    assert [sunsets(c, UNITS) for c in (0, DUSK - 1, DUSK, DAY, DAY + DUSK)] == [0, 0, 1, 1, 2]
    assert sunsets(0, CLOCK_UNITS) == 0 and sunsets(3 * CLOCK_UNITS[-2].size, CLOCK_UNITS) == 1


def test_who_dies_there_gets_up_once_the_sun_has_set() -> None:
    state = _killed(_state(), "miller", 2 * HOUR)
    state, names = _on(state, DUSK - 1)
    assert names == [] and state.scene.present == ["pc"]
    state, names = _on(state, DUSK)
    assert names == ["The miller"] and state.scene.present == ["pc", "miller_risen"]
    foe = state.entities["miller_risen"].attrs
    assert (foe["name"], foe[START_FOE], foe[RISEN_FROM]) == ("The risen miller", "ghoul", "miller")
    body = state.entities["miller"].attrs
    assert body["dead"] is True and LAST_PLACE not in body  # gone from where it lay
    assert _on(state, 5 * DAY)[1] == []  # once only
    state = _killed(state, "miller_risen", 5 * DAY)
    assert _on(state, 9 * DAY)[1] == []  # killed twice is dead


def test_one_killed_in_a_fight_leaves_no_body_behind() -> None:
    state = _state()
    state.scene.present += ["miller", "lord"]  # where a fight leaves its dead
    del state.entities["miller"].attrs[LAST_PLACE]  # nothing but the scene says where
    for eid in ("miller", "lord"):
        state.entities[eid].attrs["dead"] = True
    for delta in death_notes(state, CURSE_, DR, UNITS, ["pc"]):
        state = apply_delta(state, delta)
    state, names = _on(state, DUSK)
    assert names == ["The miller"] and state.scene.present == ["pc", "miller_risen"]
    state = _killed(state, "miller", DUSK)  # the body is seen again after all
    assert _on(state, 9 * DAY)[1] == []


def test_a_death_after_dark_waits_for_the_next_sunset() -> None:
    state = _killed(_state(), "miller", DUSK + HOUR)
    assert _on(state, DAY + HOUR)[1] == []
    assert _on(state, DAY + DUSK)[1] == ["The miller"]


def test_a_body_waits_for_the_party_and_a_fight_is_fought_out() -> None:
    state = _killed(_state("crypt"), "miller", 0)
    state, names = _on(state, DUSK)
    assert names == [] and "miller_risen" not in state.entities
    state.scene.location, state.fight = "mill", {"round": 1}
    assert _on(state, DUSK)[1] == []
    state.fight = None
    assert _on(state, DUSK)[1] == ["The miller"]


def test_a_fallen_hero_stays_down_after_another_took_over() -> None:
    state = _state()
    for eid in ("miller", "lord"):  # once played, whoever the pack says they are
        state.entities[eid].attrs[WAS_HERO] = True
        state = _killed(state, eid, 0)
    assert (state.campaign or {}) == {} and _on(state, DAY)[1] == []


@pytest.mark.parametrize("key", ["foe_kind", START_FOE, "fights_as"])
def test_the_undead_and_the_dead_of_other_lands_stay_down(key: str) -> None:
    state = _state()
    state.entities["miller"].attrs[key] = "skeleton"
    state = _killed(state, "miller", 0)
    state.scene.location = "far"
    state = _killed(state, "lord", 0, "far")
    assert (state.campaign or {}) == {} and _on(state, DAY)[1] == []


def test_a_named_one_comes_back_whole_at_their_own_place() -> None:
    state = _state()
    hurt = {"bleeding": 3, "fled": True, "surrendered": True, "morale_tested": True}
    hurt |= {"out_until": 9 * DAY, "died_at": 1, "injuries": [{"ability": "agility"}]}
    hurt |= {k: 1 for k in HURTS if k not in hurt}
    state.entities["lord"].attrs |= {"hp": 0, "max_hp": 20, **hurt}
    state, names = _on(_killed(state, "lord", 0), DUSK)
    lord = state.entities["lord"].attrs
    assert (lord["dead"], lord["hp"]) == (False, 20) and not any(lord[k] for k in HURTS)
    assert lord[LAST_PLACE] == lord[HOME] == "crypt" and names == []
    assert state.scene.present == ["pc"]  # the party is at the mill
    state = _killed(state, "lord", DAY, "crypt")
    state.scene.location = "crypt"
    state, names = _on(state, DAY + DUSK)  # and again, now before their eyes
    assert names == ["The lord"] and state.scene.present == ["pc", "lord"]


def test_once_lifted_the_dead_stay_dead() -> None:
    state = _killed(_killed(_state(), "miller", 0), "lord", 0)
    state = _killed(state, "witch", HOUR)
    state, names = _on(state, DUSK)
    assert names == [] and state.campaign == {CURSE: {"lifted": 0}}
    assert _on(state, 9 * DAY)[1] == [] and state.entities["lord"].attrs["dead"] is True


def test_a_task_a_move_of_the_plan_or_someone_come_home_can_lift_it() -> None:
    for ends in (When(at={"lord": "crypt"}), When(moves=("m",)), When(tasks=("t",))):
        state, curse = _state(), Curse("vale", "x", "y", ends=ends)
        state.entities["crypt"].attrs["tasks"] = [{"id": "t"}]
        assert (_on(state, DAY, curse)[0].campaign or {}) == {}
        state.entities["crypt"].attrs["tasks"] = [{"id": "t", "status": "done"}]
        state.campaign = {"plan": {"done": ["m"]}}
        state.entities["lord"].attrs[LAST_PLACE] = "crypt"
        assert "lifted" in _on(state, DAY, curse)[0].campaign[CURSE]


def test_someone_with_the_party_is_where_the_party_is() -> None:
    curse = Curse("vale", "x", "y", ends=When(at={"lord": "crypt"}))
    state = _state()
    state.party = ["lord"]  # once one of the pack's people, now the hero
    state.entities["lord"].attrs[LAST_PLACE] = "crypt"  # and left as it was then
    assert (_on(state, 0, curse)[0].campaign or {}) == {}
    state.scene.location, state.entities["lord"].attrs[LAST_PLACE] = "crypt", "mill"
    assert "lifted" in _on(state, 0, curse)[0].campaign[CURSE]


def test_the_rite_that_ends_it_ends_it_on_the_same_turn() -> None:
    usage = Usage(0, 0, 0.0)
    rite = {"id": "rite", "name": "Say the rite", "roll": "agility", "successes": 1}
    intent = {"kind": "freeform", "task": "rite"}
    for seed in range(1, 40):
        state = _killed(_state(), "miller", 0)
        state.clock, state.party = DUSK, ["pc"]  # the miller would get up now
        state.entities["pc"].attrs |= DR.new_character({"name": "Wren"})
        state.entities["mill"].attrs["tasks"] = [{**rite, "done": "It is said."}]
        narrator = FakeProvider([Completion("So it goes.", usage)])
        intended = FakeProvider([Completion(json.dumps(intent), usage)])
        noted = FakeProvider([Completion('{"deltas": []}', usage)])
        models = Providers(intended, narrator, noted)
        pipeline = TurnPipeline(DR, models, MemoryStore(":memory:"), TurnPrompts.load(), "pc")
        pipeline.curse = Curse("vale", "ghoul", "The air clears.", ends=When(tasks=("rite",)))
        after = pipeline.run("I say the rite.", state, seed).state
        sent = str(narrator.calls[0].messages)
        if after.entities["mill"].attrs["tasks"][0].get("status") == "done":
            break
        assert "miller_risen" in after.entities and "The air clears" not in sent
    assert "lifted" in after.campaign[CURSE] and "The air clears" in sent
    assert "miller_risen" not in after.entities


def test_rules_that_raise_nobody_ignore_it() -> None:
    state = _killed(_state(), "miller", 0)
    state.clock = DAY
    assert curse_deltas(state, CURSE_, SimpleD6(), UNITS, ["pc"]) == ([], [])


TOML = """
[curse]
region = "mereward"
rises_as = "wolf"
lifted = "The fog tears open and stays open."
returns = { brenna_smith = "reedcross" }
ends = { dead = ["boardwalk_cutpurse"] }
"""


def _data(tmp_path: Path, toml: str = TOML) -> Path:
    pack = shutil.copytree(SAMPLE, tmp_path / "data" / "settings" / "brackenreach")
    shutil.copytree(RULES, tmp_path / "data" / "rules" / "sample")
    with (pack / "setting.toml").open("a") as file:
        file.write(toml)
    return tmp_path / "data"


def test_a_killed_man_gets_up_in_a_campaign_until_the_curse_ends(tmp_path: Path) -> None:
    data, path, usage = _data(tmp_path), tmp_path / "c.sqlite3", Usage(0, 0, 0.0)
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
    kill = '{"kind":"freeform"}'
    rest = '{"kind":"rest","actor":"player","params":{"length":"long"}}'

    def turn(intent: str, report: dict[str, object]) -> tuple[CampaignSession, str]:
        narrator = FakeProvider([Completion("So it goes.", usage)] * 3)
        report = {"deltas": [], **report}

        def scripted(_text: str) -> Providers:
            said = FakeProvider([Completion(json.dumps(report), usage)] * 3)
            return Providers(FakeProvider([Completion(intent, usage)] * 3), narrator, said)

        game = CampaignSession.open(path, providers_factory=scripted, data_dir=data)
        game.play_turn("I act.")
        return game, "\n".join(str(m) for call in narrator.calls for m in call.messages)

    here = {"location": "east_landing", "came_along": [], "arrived": ["osk_ferryman"]}
    turn(kill, {"scene": here})
    died = [{"id": "osk_ferryman", "cause": "A knife in the dark."}]
    game, _ = turn(kill, {"deaths": died})
    assert game._state.campaign[CURSE] == {"died": {"osk_ferryman": 0}}
    seen = []
    while "osk_ferryman_risen" not in game._state.entities and len(seen) < 4:
        game, sent = turn(rest, {})
        seen.append(sent)
    assert "the dead get up again: Osk" in seen[-1] and len(seen) in (1, 2)
    assert "osk_ferryman_risen" in game._state.scene.present
    game, sent = turn(kill, {"deaths": [{"id": "boardwalk_cutpurse", "cause": "He drowned."}]})
    game, sent = turn(kill, {})
    assert "The fog tears open" in sent
    assert "The fog tears open" not in turn(kill, {})[1]  # told once


def test_a_kill_in_a_fight_is_noted_with_the_press_that_did_it(tmp_path: Path) -> None:
    path = tmp_path / "c.sqlite3"
    given = {"providers_factory": fake_providers, "data_dir": _data(tmp_path)}
    CampaignSession.create(
        path, "d20_dr", "Ann", 2, setting_id="brackenreach", rules_pack="sample", **given
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["scene"] |= {"location": "east_landing", "present": ["player", "osk_ferryman"]}
        state["entities"]["osk_ferryman"] |= {"hp": 1, "max_hp": 1, "foe_kind": "wolf"}
        state["entities"]["player"] |= {"hp": 90, "max_hp": 90}
        state["fight"] = {"first": "pcs", "round": 1, "foes": ["osk_ferryman"]}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    game = CampaignSession.open(path, **given)
    for _ in range(30):
        game.press_turn("attack", "osk_ferryman")
        if game._state.entities["osk_ferryman"].attrs.get("dead"):
            break
        if game.telling_due():
            game.tell()
    # Before the fight is told, so a sunset that passes until then counts.
    assert game.telling_due() and game._state.campaign[CURSE] == {"died": {"osk_ferryman": 0}}
    again = CampaignSession.open(path, **given)
    assert again._state.campaign[CURSE] == {"died": {"osk_ferryman": 0}}


@pytest.mark.parametrize(
    ("good", "bad", "why"),
    [
        ('region = "mereward"', 'region = "osk_ferryman"', "region must be a place"),
        ('"reedcross" }', '"nowhere" }', "give people in the pack a place"),
        ('["boardwalk_cutpurse"]', '["nobody"]', "ends dead must list IDs"),
        ("ends = { dead", "ends = { luck", "at least one of dead, moves, tasks and at"),
        ('rises_as = "wolf"\n', "", "rises_as"),
        ("[curse]", "[curse]\nwho = 1", "with only"),
    ],
)
def test_a_bad_curse_is_refused(tmp_path: Path, good: str, bad: str, why: str) -> None:
    data = _data(tmp_path, TOML.replace(good, bad))
    with pytest.raises(SettingPackError, match=why):
        load_setting_pack(data / "settings" / "brackenreach")

"""Answering spells and magical attacks: dodge, shield and counter-spells (issue #418)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from aigm_d20 import D20, _Changes, answers, lasting, monsters, npc_combat
from aigm_d20 import fight as fights

from aigm import registry
from aigm.core.delta import FIGHT_TARGET
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, Pick, Resolution

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
WYRM = RS.pack.foes["bog-wyrm"]
COUNTER = "Break the flow"


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _witch(state: dict) -> dict:
    changes = _Changes(state)
    RS._copy_sheet(changes, "witch", "marsh-witch", RS.pack.foes["marsh-witch"])
    return {**state["entities"]["witch"], **changes["witch"]}


def _mage(**extra: object) -> dict:
    sheet = RS.new_character({"name": "Wren"})
    spells = [COUNTER, "Brine dart", "Spray shield"]
    return {
        **sheet,
        "kind": "character",
        "skills": {**sheet["skills"], "Tidecraft": 15},
        "spells": spells,
        "prepared": spells,
        "wp": 12,
        "max_wp": 12,
        **extra,
    }


def _state(fight: bool = True, **pc: object) -> dict:
    state: dict = {
        "scene": {"location": None, "present": ["pc", "witch"], "summary": ""},
        "entities": {"pc": _mage(**pc), "witch": {"kind": "character", "name": "Witch"}},
        "party": ["pc"],
        "clock": 0,
    }
    state["entities"]["witch"] = _witch(state)
    if fight:
        made = fights.join(None, ["pc", "witch"], ["pc"], Dice(1))
        state["fight"] = {**made, "cards": {"pc": 2, "witch": 1}, "distance": {"witch": 6}}
    return state


def _npc_cast(state: dict, dice: Dice, **params: object) -> Resolution:
    params = {"caster": "witch", "reason": "she hates trespassers", **params}
    return RS.resolve(Action("npc_cast", "pc", params), state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


NPC_CAST = Action("npc_cast", "pc", {"caster": "witch"})


def test_the_player_answers_an_npc_spell_before_it_lands() -> None:
    state = _state()
    result = _npc_cast(state, Scripted(5), spell="Brine dart", target="pc")
    assert answers.ANSWER in result.details and ("pc", "hp") not in _sets(result)
    first = RS.choices(NPC_CAST, result, state)
    assert [c.id for c in first] == [f"counter:pc:{COUNTER}", "let"]
    assert first[0].options == (("1", "Power 1"), ("2", "Power 2"), ("3", "Power 3"))
    after = RS.choose(NPC_CAST, result, Pick("let"), state, Scripted())
    second = {c.id: c for c in RS.choices(NPC_CAST, after, state)}
    assert list(second) == ["dodge", "parry", "take"]
    assert not second["parry"].enabled  # no shield
    # a dodge that works: no harm, and the dodge spends Wren's turn
    done = RS.choose(NPC_CAST, after, Pick("dodge"), state, Scripted(3))
    assert ("pc", "hp") not in _sets(done) and not RS.choices(NPC_CAST, done, state)
    assert done.details["spell_rows"][0]["defended"]
    fight = [d.value for d in done.deltas if d.target == FIGHT_TARGET][-1]
    assert "pc" in fight["reacted"]
    assert "out of the way" in RS.narration_brief(done)


def test_a_failed_dodge_or_take_lets_the_spell_land() -> None:
    state = _state()
    result = _npc_cast(state, Scripted(5), spell="Brine dart", target="pc")
    after = RS.choose(NPC_CAST, result, Pick("let"), state, Scripted())
    taken = RS.choose(NPC_CAST, after, Pick("take"), state, Scripted(4, 4))
    assert _sets(taken)[("pc", "hp")] < state["entities"]["pc"]["hp"]
    # going on without a pick settles one step, so whoever is aimed at is still asked
    first = RS.decline_choice(NPC_CAST, result, state, Scripted())
    assert first is not None
    assert [c.id for c in RS.choices(NPC_CAST, first, state)] == ["dodge", "parry", "take"]
    skipped = RS.decline_choice(NPC_CAST, first, state, Scripted(4, 4))
    assert skipped is not None and _sets(skipped)[("pc", "hp")] == _sets(taken)[("pc", "hp")]


def test_a_counter_spell_cuts_or_undoes_the_npc_spell() -> None:
    state = _state()
    result = _npc_cast(state, Scripted(5), spell="Brine dart", target="pc", power=2)
    pick = Pick(f"counter:pc:{COUNTER}", "1")
    weaker = RS.choose(NPC_CAST, result, pick, state, Scripted(3))
    assert weaker.details["spell"]["power"] == 1 and "weakens it" in weaker.summary
    assert _sets(weaker)[("pc", "wp")] == 12 - 2
    gone = RS.choose(NPC_CAST, result, Pick(f"counter:pc:{COUNTER}", "2"), state, Scripted(3))
    assert "unravels it" in gone.summary and "spell_rows" not in gone.details
    assert "unravels it before it lands" in RS.narration_brief(gone)
    assert not RS.choices(NPC_CAST, gone, state)
    failed = RS.choose(NPC_CAST, result, Pick(f"counter:pc:{COUNTER}", "2"), state, Scripted(19))
    assert failed.details["spell"]["power"] == 2  # the counter's roll failed
    assert [c.id for c in RS.choices(NPC_CAST, failed, state)][0] == "dodge"


def test_out_of_range_or_out_of_a_fight() -> None:
    state = _state()
    state["fight"]["distance"]["witch"] = 12  # beyond the counter's 10 m
    result = _npc_cast(state, Scripted(5), spell="Brine dart", target="pc")
    assert [c.id for c in RS.choices(NPC_CAST, result, state)][0] == "dodge"
    calm = _state(fight=False)
    result = _npc_cast(calm, Scripted(5), spell="Brine dart", target="pc")
    assert [c.id for c in RS.choices(NPC_CAST, result, calm)][-1] == "let"  # no dodging


def test_a_foe_counters_a_players_spell_on_the_gms_pick() -> None:
    state = _state()
    witch = state["entities"]["witch"]
    witch["spells"] = [*witch["spells"], COUNTER]
    witch["skills"] = {**witch["skills"], "Tidecraft": 15}
    cast = Action("cast", "pc", {"spell": "Brine dart", "target": "witch", "power": 1})
    turn = npc_combat.action_choice(RS, cast, state, None)
    assert turn is not None and (f"counter:{COUNTER}", f"Counter with {COUNTER}") in turn.targets
    picked = npc_combat.with_action_choice(cast, f"counter:{COUNTER}")
    result = RS.resolve(picked, state, Scripted(5, 3))
    assert "unravels it" in result.summary and not result.details.get("spell_rows")
    assert "works" not in RS.narration_brief(result)
    assert _sets(result)[("witch", "wp")] == witch["wp"] - 2


def _wyrm_state(**pc: object) -> dict:
    state = {
        "scene": {"location": None, "present": ["pc", "wyrm"], "summary": ""},
        "entities": {
            "pc": _mage(**pc),
            "wyrm": {
                "kind": "character",
                "name": "Wyrm",
                "foe_kind": "bog-wyrm",
                "creature": "monster",
                "hp": 30,
                "max_hp": 30,
            },
        },
        "party": ["pc"],
        "clock": 0,
    }
    state["fight"] = {
        **fights.join(None, ["pc", "wyrm"], ["pc"], Dice(1)),
        "cards": {"wyrm": 1, "pc": 2},
    }
    return state


def test_a_ward_or_a_counter_takes_dice_off_a_magical_monster_attack() -> None:
    bile, tail = WYRM.attacks[3], WYRM.attacks[0]
    assert bile.magic and not tail.magic
    warded = {lasting.LASTING: [{"spell": "Still mind", "effect": "ward", "power": 1}]}
    assert RS._monster_damage(bile, warded, Scripted(4), "Wyrm") == 0  # its one die is gone
    assert RS._monster_damage(tail, warded, Scripted(4, 3), "Wyrm") == 7  # not magical
    assert monsters.blow(RS, bile, {}, {}, Scripted(4), "Wyrm", False, fewer=1) == (0, 0)


def test_the_defence_pause_offers_a_counter_against_magic_only() -> None:
    action = Action("freeform", "pc", foes=(Foe("wyrm"),))
    seen = {}
    for seed in range(80):
        state = _wyrm_state()
        offered = RS.defence_choices(action, Resolution(True, ""), state, Dice(seed), "before")
        ids = {c.id: c for c in offered}
        seen[f"spell:{COUNTER}" in ids] = (seed, ids)
        if len(seen) == 2:
            break
    seed, ids = seen[True]
    assert ids["spell:Spray shield"].enabled and ids[f"spell:{COUNTER}"].enabled
    assert ids[f"spell:{COUNTER}"].options[-1] == ("3", "Power 3")
    rows = [{"choice": f"spell:{COUNTER}", "option": "1", "text": "", "phase": "before"}]
    picked = Resolution(True, "", [], {"picks": rows})
    state = _wyrm_state()
    done = RS.resolve_attacks(action, picked, state, Dice(seed), phase="before")
    assert done.details["attacks"][0]["damage"] == 0  # its one die is cut
    assert ["Spell", f"{COUNTER} cuts the power by 1"] in done.details["defence_slip"]
    assert f"spell:{COUNTER}" not in seen[False][1]


def test_a_protect_spell_with_levels_cuts_more(monkeypatch: pytest.MonkeyPatch) -> None:
    state = _state()
    spell = RS.pack.spells["Spray shield"]
    assert lasting.reaction_levels(RS, state["entities"]["pc"], "pc", spell, state)[1] == [1]
    monkeypatch.setitem(RS.pack.spells, "Spray shield", replace(spell, power=True))
    changes = _Changes(state)
    levels = lasting.reaction_levels(RS, changes["pc"], "pc", RS.pack.spells["Spray shield"], state)
    assert levels == ("", [1, 2, 3])
    done = lasting.react(RS, changes, "pc", "Spray shield", 2, Scripted(3, 5, 4), True)
    assert done["cut"] == 9 and changes["pc"]["wp"] == 12 - 4

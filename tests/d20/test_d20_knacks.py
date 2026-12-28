"""Animal companions and disguises kept by code (issue #417, D-112). Made-up sample data."""

from __future__ import annotations

import pytest
from test_d20_fight_abilities import RS, Scripted

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError, Resolution
from aigm.rulesets.d20 import knacks


def _state(*abilities: str, wp: int = 9) -> dict:
    pc = {
        "kind": "character",
        **RS.new_character({"name": "Wren"}),
        "kin": "marsh-folk",
        "wp": wp,
        "abilities": list(abilities),
    }
    otter = {"kind": "character", "name": "Otter", "creature": "animal", "hp": 4, "max_hp": 4}
    wyrm = {"kind": "character", "name": "Wyrm", "creature": "monster", "hp": 30}
    reeve = {"kind": "character", "name": "Reeve Hal", "kin": "marsh-folk", "skills": {}}
    stranger = {"kind": "character", "name": "Tall Ana", "kin": "hill-folk"}
    entities = {"pc": pc, "otter": otter, "wyrm": wyrm, "reeve": reeve, "ana": stranger}
    return {
        "scene": {"location": None, "present": list(entities), "summary": ""},
        "entities": entities,
        "party": ["pc"],
        "fight": None,
        "clock": 0,
    }


def _use(state: dict, name: str, dice: Dice | None = None, **params: object) -> Resolution:
    return RS.resolve(Action("ability", "pc", {"name": name, **params}), state, dice or Dice(1))


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def test_an_animal_here_becomes_a_companion_one_at_a_time() -> None:
    state = _state("Beast-friend")
    made = _use(state, "Beast-friend", target="otter")
    sets = _sets(made)
    assert sets[("otter", "companion")] is True and sets[("pc", "wp")] == 6
    assert sets[("otter", knacks.PET_OF)] == {"owner": "pc", "ability": "Beast-friend"}
    assert made.details["time_of_day"]  # a stretch passes
    with pytest.raises(IntentError, match="living animal"):
        _use(state, "Beast-friend", target="wyrm")
    state["entities"]["otter"].update(companion=True, pet_of=sets[("otter", knacks.PET_OF)])
    state["entities"]["hare"] = {"kind": "character", "name": "Hare", "creature": "animal"}
    state["scene"]["present"].append("hare")
    with pytest.raises(IntentError, match="already an animal companion"):
        _use(state, "Beast-friend", target="hare")


def test_sending_the_animal_in_costs_its_owner_wp() -> None:
    state = _state("Beast-friend", wp=4)
    state["entities"]["otter"].update(
        companion=True, pet_of={"owner": "pc", "ability": "Beast-friend"}, weapon="Fangs"
    )
    assert knacks.pay_command(RS, Action("attack", "otter"), state)[0].value == 1
    state["entities"]["pc"]["wp"] = 2
    with pytest.raises(IntentError, match="sending it in"):
        knacks.pay_command(RS, Action("attack", "otter"), state)


def test_a_disguise_copies_someone_of_ones_kin_until_seen_through() -> None:
    state = _state("Borrowed face")
    worn = _use(state, "Borrowed face", target="reeve")
    assert _sets(worn)[("pc", knacks.DISGUISE)] == {"as": "reeve", "ability": "Borrowed face"}
    with pytest.raises(IntentError, match="marsh-folk kin"):
        _use(state, "Borrowed face", target="ana")
    state["entities"]["pc"][knacks.DISGUISE] = {"as": "reeve", "ability": "Borrowed face"}
    look = {"target": "pc", "onlooker": "ana", "reason": "she knows the reeve well"}
    missed = RS.resolve(Action("see_through", "ana", look), state, Scripted(19))
    assert not missed.success and not missed.deltas
    caught = RS.resolve(Action("see_through", "ana", look), state, Scripted(1))
    assert caught.success and _sets(caught)[("pc", knacks.DISGUISE)] is None
    dropped = _use(state, "Borrowed face")
    assert _sets(dropped)[("pc", knacks.DISGUISE)] is None

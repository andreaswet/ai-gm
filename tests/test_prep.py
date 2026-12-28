"""The prep step writes the next adventure; two layers of threats (D-195, #762, #763)."""

from __future__ import annotations

from pathlib import Path

from aigm.core import Entity, GameState, Scene
from aigm.pipeline.plan import (
    ADVENTURE,
    Move,
    Plan,
    live_plans,
    written_plans,
)
from aigm.pipeline.prep import (
    FAILED,
    RETRY_TURNS,
    kinds_with,
    prep_deltas,
    prep_due,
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


def _move(days: int, place: str = "ford", what: str = "Hirelings block the ford.") -> dict:
    return {"in_days": days, "place": place, "what": what, "trace": "A rope bars the ford."}


def _threat(**extra: object) -> dict:
    return {
        "who": "A rival wants the mill.",
        "moves": [_move(2)],
        "head": _move(4, "mill", "The rival comes for the deed."),
        "clues": [{"place": "inn", "text": "A purse with the rival's mark."}],
        "kind": KIND,
        **extra,
    }


KIND = {"threat": "rival", "ruin": "livelihood", "site": "settlement", "role": "schemer"}
PROPOSAL = {
    "adventure": _threat(new_foe="Orla Venn", kind=KIND),
    "campaign": [
        {**_threat(), "who": "A cult wakes the old dam.", "head": _move(90, "mill")},
        {**_threat(), "who": "A lord taxes the vale.", "head": _move(120, "inn")},
    ],
    "secrets": ["The rival is the miller's sister.", "The deed is forged.", "The ford hides gold."],
    "opening": "A boy runs in: the ford is blocked!",
    "grows_from": [],
}


def _apply(state: GameState, deltas: list) -> GameState:
    for delta in deltas:
        if delta.op == "create":
            attrs = dict(delta.value)
            state.add(Entity(delta.target, attrs.pop("kind"), attrs))
        else:
            state.campaign = delta.value
    return state


def _prep(state: GameState, data: object, turn: int = 1) -> tuple[GameState, list]:
    deltas, bad = prep_deltas(data, state, None, ["pc"], 1, turn)
    return _apply(state, deltas), bad


def test_bad_proposals_are_refused_by_code_and_not_retried_every_turn() -> None:
    bad_move = {**_threat(kind=KIND), "moves": [_move(0)], "head": _move(4, "nowhere")}
    state, bad = _prep(_state(), {**PROPOSAL, "adventure": bad_move, "grows_from": ["ghost"]})
    reasons = " ".join(r for _, r in bad)
    assert "in_days must be" in reasons and "listed place" in reasons and "grows_from" in reasons
    assert not any(p.layer == ADVENTURE for p in live_plans(state, None))
    assert state.campaign[FAILED] == 1
    assert not prep_due(state, None, RETRY_TURNS)
    assert prep_due(state, None, RETRY_TURNS + 1)
    _, bad = _prep(_state(), {**PROPOSAL, "adventure": _threat(foe="nobody")})
    assert any("foe must be" in r for _, r in bad)
    _, bad = _prep(_state(), {**PROPOSAL, "adventure": {**_threat(), "head": _move(1)}})
    assert any("head comes after" in r for _, r in bad)


def test_a_running_pack_plan_keeps_the_prep_step_away() -> None:
    pack = Plan("The pack's rival.", (Move("end", 3, "mill", "It ends.", "Ash.", True),))
    state = _state()
    assert not prep_due(state, pack, 1)
    assert prep_due(state, None, 1)
    state.fight = {"round": 1}
    assert not prep_due(state, None, 1)


def test_ids_of_the_wrong_type_are_refused_not_raised() -> None:
    weird = {
        **_threat(foe=["x"], clues=[{"place": {"a": 1}, "text": "t"}]),
        "moves": [{**_move(2), "place": ["ford"]}, _move(3)],
    }
    proposal = {
        **PROPOSAL,
        "adventure": weird,
        "grows_from": [{"id": 1}],
        "more_moves": [{"threat": {"p": 1}, "moves": [], "head": _move(5)}],
    }
    state, bad = _prep(_state(), proposal)
    assert len(bad) == 5 and written_plans(state)[0].foe is None


def test_the_prep_step_is_told_recent_kinds_and_a_pack_may_add_words() -> None:
    state, _ = _prep(_state(), {**PROPOSAL, "campaign": []})
    from aigm.pipeline.prep import prep_slots

    slots = prep_slots(state, None, ["pc"], 1, "")
    assert (
        slots["recent_kinds"]
        == "- threat: rival, ruin: livelihood, site: settlement, role: schemer"
    )
    assert "kind: rival, livelihood" in slots["threats"]
    kinds = kinds_with({"site": ("sky ship",)})
    assert kinds["site"][-1] == "sky ship" and "ruin" in kinds["site"]
    proposal = {**PROPOSAL, "adventure": _threat(kind={**KIND, "site": "sky ship"})}
    deltas, bad = prep_deltas(proposal, _state(), None, ["pc"], 1, 1, kinds)
    assert bad == []


def test_a_pack_s_adventure_kinds_load(tmp_path: Path) -> None:
    from aigm.session.settings import SettingPackError, load_setting_pack

    folder = tmp_path / "vale"
    folder.mkdir()
    head = (
        'name = "Vale"\n[[places]]\nid = "mill"\nname = "Mill"\nscale = "location"\n'
        'description = "A mill."\n'
    )
    (folder / "setting.toml").write_text(head + '[adventure_kinds]\nsite = ["Sky Ship"]\n')
    assert load_setting_pack(folder).adventure_kinds == {"site": ("sky ship",)}
    (folder / "setting.toml").write_text(head + '[adventure_kinds]\nmood = ["grim"]\n')
    try:
        load_setting_pack(folder)
    except SettingPackError:
        pass
    else:
        raise AssertionError("an unknown list is refused")

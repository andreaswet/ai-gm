"""Monster Ferocity, monster defence, area attacks and the end of danger words for packs
with foe sheets (D-062, issue #217). Uses the made-up sample monster only."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from aigm_d20 import D20
from aigm_d20 import fight as fights
from aigm_d20.npc_combat import DefendedAttack
from aigm_d20.pack import load_rules_pack

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, Resolution, RulesPackError

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


class Scripted(Dice):
    def __init__(self, *results: int, seed: int = 0) -> None:
        super().__init__(seed)
        self._results = list(results)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _state(cards: dict, more: dict | None = None, pcs: tuple[str, ...] = ("pc",)) -> dict:
    entities = {
        p: {"kind": "character", **RS.new_character({"name": p.title()}), "hp": 30, "max_hp": 30}
        for p in pcs
    }
    entities["wyrm"] = {
        "kind": "character",
        "name": "Wyrm",
        "foe_kind": "bog-wyrm",
        "creature": "monster",
        "ferocity": 2,
        "hp": 30,
        "max_hp": 30,
    }
    fight = {
        "round": 1,
        "pcs": list(pcs),
        "fighters": [*pcs, "wyrm"],
        "joining": [],
        "cards": cards,
        "ferocity": {"wyrm": 2},
        **({"more": more} if more else {}),
    }
    return {
        "scene": {"location": None, "present": [*pcs, "wyrm"], "summary": ""},
        "entities": entities,
        "party": list(pcs),
        "fight": fight,
    }


def _fight(result: Resolution) -> dict:
    return [d.value for d in result.deltas if d.target == "@fight"][-1]


def test_a_ferocity_two_monster_draws_two_cards_each_round() -> None:
    fight = fights.join(None, ["pc", "wyrm"], ["pc"], Dice(4), ferocity={"wyrm": 2})
    mine = fights.all_cards(fight, "wyrm")
    assert len(mine) == 2 and mine == sorted(mine) and fight["cards"]["pc"] not in mine
    assert fight == fights.join(None, ["pc", "wyrm"], ["pc"], Dice(4), ferocity={"wyrm": 2})
    later = fights.next_round(fight, Dice(9))
    assert len(fights.all_cards(later, "wyrm")) == 2
    assert [e for _, e in fights.slots(later)].count("wyrm") == 2
    # Without Ferocity nothing changes: one card each, no extra keys.
    plain = fights.join(None, ["pc", "wyrm"], ["pc"], Dice(4))
    assert "more" not in plain and "ferocity" not in plain


def test_a_new_fight_deals_a_monster_its_ferocity() -> None:
    state = _state({})
    del state["fight"]
    action = Action("freeform", "pc", foes=(Foe("wyrm", None, "monster", "bog-wyrm"),))
    fight = _fight(RS.resolve_attacks(action, None, state, Dice(2), "before"))
    assert fight["ferocity"] == {"wyrm": 2}
    assert fights.next_round(fight, Dice(3))["more"]["wyrm"]  # every round, two cards


def test_a_monster_acts_on_each_card_before_the_character() -> None:
    state = _state({"wyrm": 1, "pc": 5}, {"wyrm": [3]})
    action = Action("freeform", "pc", foes=(Foe("wyrm"),))
    result = RS.resolve_attacks(action, None, state, Dice(5), "before")
    assert [a["name"] for a in result.details["attacks"]] == ["Wyrm", "Wyrm"]
    fight = _fight(result)
    assert "wyrm" in fight["acted"] and "more" not in fight
    assert result == RS.resolve_attacks(action, None, state, Dice(5), "before")  # replays


def test_a_monster_card_after_the_character_waits_its_turn() -> None:
    state = _state({"wyrm": 1, "pc": 5}, {"wyrm": [7]})
    action = Action("freeform", "pc", foes=(Foe("wyrm"),))
    first = RS.resolve_attacks(action, None, state, Dice(5), "before")
    assert len(first.details["attacks"]) == 1
    fight = _fight(first)
    assert fight["cards"]["wyrm"] == 7 and "wyrm" not in fight.get("acted", [])
    after = {**state, "fight": fight}
    hold = Action("hold", "pc", foes=(Foe("wyrm"),))
    second = RS.resolve_attacks(hold, Resolution(True, ""), after, Dice(6))
    assert len(second.details["attacks"]) == 1
    assert _fight(second)["round"] == 2  # both cards used: the round is over


def test_a_monster_defence_uses_one_card_and_the_last_ends_its_round() -> None:
    state = _state({"pc": 1, "wyrm": 6}, {"wyrm": [8]})
    state["entities"]["pc"]["weapon"] = "Club"
    attack = DefendedAttack("attack", "pc", {"target": "wyrm"}, (Foe("wyrm"),), (), "dodge")
    # The attack hits (1), the wyrm dodges (1): its card 6 is spent, 8 is left.
    result = RS.resolve(attack, state, Scripted(1, 1))
    fight = _fight(result)
    assert fight["cards"]["wyrm"] == 8 and "wyrm" not in fight.get("reacted", [])
    again = RS.resolve(attack, {**state, "fight": fight}, Scripted(1, 1))
    assert "wyrm" in _fight(again)["reacted"]


def test_waiting_with_a_monster_picks_which_of_its_cards() -> None:
    state = _state({"pc": 2, "wyrm": 5}, {"wyrm": [8]})
    options = RS._waitable(state, "pc")
    assert options == [json.dumps(["wyrm", 5]), json.dumps(["wyrm", 8])]
    panel = RS.panel("pc", state)
    assert panel is not None
    (wait,) = [b for b in panel.buttons if b.id == "wait"]
    assert dict(wait.options)[json.dumps(["wyrm", 8])] == "Wyrm, card 8"
    action = RS.press("pc", "wait", json.dumps(["wyrm", 8]), state)
    fight = RS.resolve(action, state, Dice(1)).deltas[0].value
    assert fight["cards"]["pc"] == 8
    assert fights.all_cards(fight, "wyrm") == [2, 5]
    # Named without a card, the monster's next later card is taken.
    plain = RS.resolve(Action("wait", "pc", {"with": "wyrm"}), state, Dice(1)).deltas[0].value
    assert plain["cards"]["pc"] == 5 and fights.all_cards(plain, "wyrm") == [2, 8]


def test_an_area_row_hits_everyone_the_gm_names() -> None:
    bile = 4  # the sample wyrm's area row
    state = _state({"wyrm": 1, "pc": 5, "bo": 6}, pcs=("pc", "bo"))
    state["entities"]["wyrm"]["ferocity"] = 1
    state["fight"].pop("ferocity")
    action = Action("freeform", "pc", foes=(Foe("wyrm"),))
    targets = {"targets": [{"foe": "wyrm", "target": "pc", "phase": "before"}]}
    start = Resolution(True, "", details=targets)
    turn = RS.foe_target(action, start, state, Scripted(bile, 2), "before")
    assert turn is not None and turn.question.startswith("Wyrm attacks Pc: ")
    assert "Bo" in turn.question and turn.targets[0][0] == "clear"

    def hit(answer: str) -> list[str]:
        picks = [*targets["targets"], {"foe": "wyrm", "target": answer, "phase": "before"}]
        done = Resolution(True, "", details={"targets": picks})
        result = RS.resolve_attacks(action, done, state, Scripted(bile, 2, 3), "before")
        return [a["target"] for a in result.details["attacks"]]

    assert hit("caught") == ["Pc", "Bo"]
    assert hit("clear") == ["Pc"]


def test_a_pack_of_only_monsters_is_refused(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    for kind in (
        "cutpurse",
        "poacher",
        "reeve",
        "marsh-witch",
        "marsh-hound",
        "barrow-bones",
        "eel-hound",
    ):
        text = text.replace(f"[foes.{kind}]", f"[unused.{kind}]")
    (tmp_path / "rules.toml").write_text(text)
    with pytest.raises(RulesPackError, match="isn't a monster"):
        load_rules_pack(tmp_path)


def test_a_pack_without_foe_sheets_still_uses_danger_words() -> None:
    rules = D20(replace(RS.pack, foes={}))
    state = _state({})
    del state["fight"]
    state["entities"]["brute"] = {"kind": "character", "name": "Brute"}
    state["scene"]["present"].append("brute")
    action = Action("freeform", "pc", foes=(Foe("brute", "weak"),))
    result = rules.resolve_attacks(action, None, state, Dice(1))
    assert any(d.target == "brute" and d.path == "danger" for d in result.deltas)

"""Treasure cards with a catch: traps, hidden contents, rolled grimoires (issue #593)."""

from __future__ import annotations

import copy
import shutil
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.dice import BACKGROUND, Dice, Roll
from aigm.ruleset import Action, IntentError, Resolution, StateDelta
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20.finds import GRIMOIRES, HIDDEN
from aigm.rulesets.d20.hoard import TRAPS, WARNED, draw_deltas, tell_deltas, trap_deltas
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"
BASE = registry.load("d20", SAMPLE)
assert isinstance(BASE, D20)
NAIL = '[[treasures]]\nid = "nail"\ntrap = { skill = "Evading", damage = "1d6" }\n'
DAGGER = '[[treasures]]\nid = "dagger"\nitem = "Sword"\n'
DAGGER += 'trap = { skill = "Evading", poisons = ["Adder venom", "Stiffroot"] }\n'
BOTTLE = '[[treasures]]\nid = "bottle"\nhidden = { name = "bottle", skill = "Mending" }\n'
BOTTLE += 'table = ["Healing draught", "Antidote", "Rope"]\n'
BOOK = '[[treasures]]\nid = "book"\nitem = "Grimoire"\n'
BOOK += 'grimoire = { ranks = [0, 1, 2], spells = "1d4" }\n'


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _rules(tmp_path: Path, cards: str) -> D20:
    folder = shutil.copytree(SAMPLE, tmp_path / "rules")
    path = folder / "rules.toml"
    path.write_text(path.read_text() + "\n" + cards)
    rules = copy.copy(BASE)
    rules.pack = load_rules_pack(folder)
    return rules


def _state() -> GameState:
    state = GameState(scene=Scene("vault", ["pc"]))
    state.add(Entity("vault", "place", {"name": "Vault", "scale": "area", "treasure": 1}))
    wren = {**BASE.new_character({"name": "Wren"}), "hp": 10, "max_hp": 10}
    state.add(Entity("pc", "character", wren))
    state.party = ["pc"]
    return state


def _apply(state: GameState, deltas: list[StateDelta]) -> GameState:
    for delta in deltas:
        state = apply_delta(state, delta)
    return state


def _warned(state: GameState) -> GameState:
    """The trap's tell was shown on an earlier turn (D-196)."""
    deltas, names = tell_deltas(state, ["pc"])
    assert names
    return _apply(state, deltas)


@pytest.mark.parametrize(
    ("card", "error"),
    [
        ('trap = { skill = "Juggling", damage = "1d6" }', "skill must be one"),
        ('trap = { skill = "Evading" }', "damage or a poison"),
        ('trap = { skill = "Evading", poisons = ["Moonshine"] }', "pack's poisons"),
        ('item = "Rope"\nhidden = { name = "coil", skill = "Mending" }', "on a card with a table"),
        ('item = "Book"\ngrimoire = { ranks = [-1], spells = 2 }', "grimoire has ranks"),
    ],
)
def test_a_card_with_a_bad_catch_is_refused(tmp_path: Path, card: str, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        _rules(tmp_path, f'[[treasures]]\nid = "bad"\n{card}\n')


def test_a_sprung_trap_hurts_through_armor_and_lays_nothing(tmp_path: Path) -> None:
    rules = _rules(tmp_path, NAIL)
    state = _apply(_state(), draw_deltas(_state(), rules, Dice(1)))
    assert state.entities["vault"].attrs.get("items") == {}
    assert state.entities["vault"].attrs[TRAPS] == [
        {"skill": "Evading", "damage": [1, 6], "item": None}
    ]
    # No strike without a sign: nothing springs before the tell, nor while it is left alone.
    assert trap_deltas(state, rules, Dice(1), ["pc"], ["something here"]) == ([], [], [])
    state = _warned(state)
    assert state.entities["vault"].attrs[TRAPS][0][WARNED] is True
    assert tell_deltas(state, ["pc"]) == ([], [])  # the tell is shown once
    assert trap_deltas(state, rules, Dice(1), ["pc"]) == ([], [], [])
    deltas, lines, rows = trap_deltas(state, rules, Scripted(20, 5), ["pc"], ["something here"])
    state = _apply(state, deltas)
    assert (rows[0]["id"], rows[0]["state"], rows[0]["line"]) == ("pc", "wounded", lines[0])
    assert state.entities["pc"].attrs["hp"] == 5  # all 5: armor doesn't help
    assert (
        "springs a hidden trap" in lines[0]
        and TRAPS not in state.entities["vault"].attrs
        or (state.entities["vault"].attrs[TRAPS] is None)
    )
    assert trap_deltas(state, rules, Dice(1), ["pc"], ["something here"]) == ([], [], [])


def test_a_dodged_trap_does_nothing(tmp_path: Path) -> None:
    rules = _rules(tmp_path, NAIL)
    state = _warned(_apply(_state(), draw_deltas(_state(), rules, Dice(1))))
    deltas, lines, _ = trap_deltas(state, rules, Scripted(1), ["pc"], ["something here"])
    assert "avoids" in lines[0]
    assert all(d.target == "vault" for d in deltas)


def test_a_poison_trap_poisons_with_a_rolled_poison(tmp_path: Path) -> None:
    rules = _rules(tmp_path, DAGGER)
    state = _apply(_state(), draw_deltas(_state(), rules, Dice(1)))
    assert state.entities["vault"].attrs["items"] == {"Sword": 1}
    state = _warned(state)
    assert trap_deltas(state, rules, Dice(1), ["pc"]) == ([], [], [])
    # Taking the sword springs it, whether or not the intent step said so.
    state.entities["vault"].attrs["items"] = {}
    deltas, lines, _ = trap_deltas(state, rules, Scripted(20, 1, 20, 1), ["pc"])
    state = _apply(state, deltas)
    assert "springs a trap on the Sword" in lines[0]
    assert state.entities["pc"].attrs["poisoned"]["kind"] == "lethal"


def _bottle(tmp_path: Path, pick: int) -> tuple[D20, dict]:
    rules = _rules(tmp_path, BOTTLE)
    state = _apply(_state(), draw_deltas(_state(), rules, Scripted(1, pick)))
    assert state.entities["vault"].attrs["items"] == {"unknown bottle": 1}
    state.entities["pc"].attrs.update(items={"unknown bottle": 1}, hp=2)
    return rules, state.to_json()


def test_a_hidden_find_is_told_by_a_roll(tmp_path: Path) -> None:
    rules, state = _bottle(tmp_path, 1)
    assert state["campaign"][HIDDEN]["unknown bottle"]["item"] == "Healing draught"
    known = rules.resolve(Action("identify", "pc", {"item": "unknown bottle"}), state, Scripted(1))
    sets = {(d.target, d.path): d.value for d in known.deltas}
    assert sets[("pc", "items")] == {"Healing draught": 1}
    assert sets[("@campaign", "")][HIDDEN] == {}


def test_a_failed_roll_gives_the_gms_secret_guess_once(tmp_path: Path) -> None:
    rules, state = _bottle(tmp_path, 1)
    guess = rules.resolve(
        Action("identify", "pc", {"item": "unknown bottle"}), state, Scripted(20, 3)
    )
    assert not guess.success and guess.summary.endswith("is Rope")
    state["campaign"] = next(d.value for d in guess.deltas if d.target == "@campaign")
    with pytest.raises(IntentError, match="already thinks"):
        rules.resolve(Action("identify", "pc", {"item": "unknown bottle"}), state, Dice(1))


def test_using_a_hidden_find_shows_what_it_is_and_uses_it(tmp_path: Path) -> None:
    rules, state = _bottle(tmp_path, 1)
    drunk = rules.resolve(Action("use_item", "pc", {"item": "unknown bottle"}), state, Dice(2))
    assert "it is Healing draught" in drunk.summary
    sets = {(d.target, d.path): d.value for d in drunk.deltas}
    assert sets[("pc", "items")] == {} and sets[("pc", "hp")] > 2


def test_a_grimoire_rolls_its_school_rank_and_spells(tmp_path: Path) -> None:
    rules = _rules(tmp_path, BOOK)
    # school 1 of Tidecraft, Emberlore, general; rank 2 of [0, 1, 2]; 2 spells
    state = _apply(_state(), draw_deltas(_state(), rules, Scripted(1, 1, 2, 2)))
    ((key, spells),) = state.campaign[GRIMOIRES].items()
    assert key == "Grimoire of Tidecraft" and len(spells) == 2
    assert all(rules.pack.spells[s].school == "Tidecraft" for s in spells)
    assert all(rules.pack.spells[s].rank == 1 and not rules.pack.spells[s].trick for s in spells)
    wren = state.entities["pc"].attrs
    wren.update(items={key: 1}, skills={**wren["skills"], "Tidecraft": 12}, marks=["Tidecraft"])
    other = next(
        n
        for n, s in rules.pack.spells.items()
        if s.school == "Tidecraft" and n not in spells and s.rank == 1 and not s.trick
    )
    with pytest.raises(IntentError, match="not in a grimoire"):
        rules.resolve(
            Action("learn_spell", "pc", {"spell": other, "source": "grimoire"}),
            state.to_json(),
            Dice(1),
        )


def test_the_table_roll_for_hidden_contents_stays_in_the_background(tmp_path: Path) -> None:
    rules, dice = _rules(tmp_path, BOTTLE), Scripted(1, 1)
    draw_deltas(_state(), rules, dice)
    (table,) = [r for r in dice.log if "treasure table" in r.label]
    assert table.label.startswith(BACKGROUND)


def test_a_grimoire_with_no_spells_still_limits_learning(tmp_path: Path) -> None:
    book = BOOK.replace("ranks = [0, 1, 2]", "ranks = [0, 1, 2, 5]")
    rules = _rules(tmp_path, book)
    state = _apply(_state(), draw_deltas(_state(), rules, Scripted(1, 1, 4, 2)))
    assert state.campaign[GRIMOIRES] == {"Grimoire of Tidecraft": []}


def test_the_outcome_tells_the_trap_and_the_status_counts_it(tmp_path: Path) -> None:
    # Issue #622: a trap's harm shows in the turn's outcome and the fight's status line.
    from aigm.rulesets.d20 import _tidy

    rules = _rules(tmp_path, NAIL)
    trap = {"id": "pc", "state": "wounded", "line": "Wren springs a hidden trap: 1 damage"}
    details = {"fight": [{"id": "pc", "name": "Wren", "state": "unhurt"}], "traps": [trap]}
    brief = rules.narration_brief(Resolution(True, "", [], details))
    assert "Wren springs a hidden trap: 1 damage." in brief and "Wren is wounded" in brief
    assert _tidy(["Ogre roars.", "All flee.."]) == "Ogre roars. All flee."


def test_a_trap_drawn_by_an_asked_table_shows_its_tell_then_springs_when_touched(
    tmp_path: Path,
) -> None:
    from aigm.llm import Completion, FakeProvider, Usage
    from aigm.memory import MemoryStore
    from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
    from aigm.pipeline.tables import Asked, Row, Table

    rules = _rules(tmp_path, NAIL)
    state = _state()
    state.entities["vault"].attrs["treasure"] = None
    state.add(Entity("deep", "place", {"name": "Deep", "scale": "region"}))
    state.entities["vault"].attrs["inside"] = "deep"
    usage = Usage(0, 0, 0.0)
    narrator = FakeProvider([Completion("A nail bites.", usage)])
    providers = Providers(
        FakeProvider([Completion('{"kind": "freeform", "table": "cache"}', usage)]),
        narrator,
        FakeProvider([Completion('{"deltas": []}', usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "pc")
        pipeline.tables = {"cache": Table((Row("A hidden cache", gives=(("treasure", 1),)),))}
        pipeline.asks = {"deep": (Asked("cache", "when the party searches"),)}
        result = pipeline.run("I search the vault.", state, 4)
        # The turn it is found, only its tell is shown.
        assert result.state.entities["vault"].attrs[TRAPS][0][WARNED] is True
        assert "traps" not in result.event.resolution.details
        assert "Show its tell" in narrator.calls[0].messages[-1]["content"]
        again = FakeProvider([Completion("A nail bites.", usage)])
        touch = '{"kind": "freeform", "touches_find": ["something here"]}'
        pipeline.providers = Providers(
            FakeProvider([Completion(touch, usage)]),
            again,
            FakeProvider([Completion('{"deltas": []}', usage)]),
        )
        result = pipeline.run("I dig through it.", result.state, 5)
    assert not result.state.entities["vault"].attrs.get(TRAPS)  # sprung, not left waiting
    assert "touches_find" in pipeline.providers.intent.calls[0].json_schema["properties"]
    assert "touches_find" in pipeline.providers.intent.calls[0].json_schema["required"]
    assert "code already rolled it" in again.calls[0].messages[-1]["content"]


def test_touching_one_warned_find_leaves_the_trap_on_another_waiting(tmp_path: Path) -> None:
    rules = _rules(tmp_path, NAIL)
    state = _state()
    trap = {"skill": "Evading", "damage": [1, 6], WARNED: True}
    state.entities["vault"].attrs[TRAPS] = [{**trap, "item": "Sword"}, {**trap, "item": "Dagger"}]
    state.entities["vault"].attrs["items"] = {"Sword": 1, "Dagger": 1}
    deltas, lines, _ = trap_deltas(state, rules, Scripted(1), ["pc"], ["Sword"])
    state = _apply(state, deltas)
    assert len(lines) == 1
    assert [t["item"] for t in state.entities["vault"].attrs[TRAPS]] == ["Dagger"]

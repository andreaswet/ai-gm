"""Fight presses are settled at once and the GM tells the round in one passage (D-253)."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_shared_rounds import _session

from aigm.core import Entity, Event, GameState, LLMCall
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.story import latest_story, story_due
from aigm.ruleset import Action, Resolution, StateDelta
from aigm.rulesets.telling import big_moment, round_over
from aigm.session import CampaignSession, TurnView, WaitingView, fake_providers
from aigm.web import create_app


class Models:
    """The fake models, counting calls and keeping what the narrator and extractor read."""

    def __init__(self, extracted: object = None) -> None:
        self.made: list[Providers] = []
        self.extracted = extracted or {"deltas": []}
        self.fails = False

    def __call__(self, line: str) -> Providers:
        usage = Usage(1, 1, 0.0)
        base = fake_providers(line)
        n = len(self.made) + 1
        said = [] if self.fails else [Completion(f"Passage {n}.", usage)]
        notes = FakeProvider([Completion(json.dumps(self.extracted), usage)])
        self.made.append(Providers(base.intent, FakeProvider(said), notes))
        return self.made[-1]

    def briefs(self) -> list[str]:
        return [c.messages[-1]["content"] for p in self.made for c in p.narrator.calls]

    def notes(self) -> int:
        return sum(len(p.extractor.calls) for p in self.made)


def _game(tmp_path: Path, models: Models, **orc: object) -> CampaignSession:
    """Three heroes against two orcs, in the middle of nothing yet (test_shared_rounds)."""
    session = _session(tmp_path)
    if orc:
        with sqlite3.connect(session.path) as db:
            (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
            state = json.loads(raw)
            for eid in ("orc", "orc2"):
                state["entities"][eid].update(orc)
            db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(
        session.path, providers_factory=models, data_dir=session.path.parent
    )


def _press(session: CampaignSession, button: str, option: str | None = None) -> TurnView:
    view = session.press_turn(button, option)
    while isinstance(view, WaitingView):
        view = session.choose(None)
    return view


def _events(session: CampaignSession) -> list[Event]:
    with MemoryStore(session.path) as store:
        return list(store.iter_events())


def test_a_round_of_four_presses_makes_one_narration_and_one_note_call(tmp_path: Path) -> None:
    models = Models()
    session = _game(tmp_path, models)
    views = []
    for button in ("crouch", "hold", "hold", "hold"):
        assert not session.telling_due()
        with pytest.raises(LookupError):
            session.tell()
        views.append(_press(session, button))
    assert models.briefs() == [] and models.notes() == 0
    assert all(v.pressed and v.result and not v.narration for v in views)
    assert any(v.rolls and v.cards for v in views)  # the dice show as they fall

    assert session.telling_due()
    health = [session._state.entities[pc].attrs["hp"] for pc in ("player", "pc2", "pc3")]
    view = session.tell()
    (brief,) = models.briefs()
    assert models.notes() == 1
    assert view.telling and view.narration and not view.player_input and not view.rolls
    after = [session._state.entities[pc].attrs["hp"] for pc in ("player", "pc2", "pc3")]
    assert after == health and session._state.fight["round"] == 2  # noqa: SLF001
    assert not session.telling_due()
    # Every press in the order it was made, with the foes' blows among them.
    rows = re.findall(r"^(\d)\. (\w+) \(\w+\) \(([^)]*)\): (.+)$", brief, re.MULTILINE)
    assert [(n, who) for n, who, _, _ in rows] == [
        ("1", "Bram"),
        ("2", "Bram"),
        ("3", "Wren"),
        ("4", "Cara"),
    ]
    assert "Orc" in rows[0][3] and "Early" in rows[1][3] + rows[2][3]
    assert "did not act" not in brief


def test_the_told_round_folds_its_presses_and_the_next_one_follows(tmp_path: Path) -> None:
    session = _game(tmp_path, Models())
    for _ in range(3):
        _press(session, "hold")
    session.tell()
    _press(session, "hold")
    told, open_press = session.latest_turns(3)
    assert [s.turn for s in told.steps] == [1, 2, 3] and told.turn == 4
    assert open_press.turn == 5 and open_press.result and not open_press.steps


def test_a_death_is_told_at_once_and_not_again_at_the_rounds_end(tmp_path: Path) -> None:
    models = Models()
    session = _game(tmp_path, models, hp=1, max_hp=30)  # with this seed the first attack kills
    _press(session, "attack", "orc2")
    assert session._state.entities["orc2"].attrs["hp"] == 0  # noqa: SLF001
    assert session._state.fight["round"] == 1 and session.telling_due()  # noqa: SLF001
    session.tell()
    assert re.search(r"^1\. Bram .*Early", models.briefs()[0], re.MULTILINE)
    for _ in range(5):
        if session.telling_due():
            break
        _press(session, "hold")
    session.tell()
    brief = models.briefs()[1].split("## Resolution brief")[1].split("## People here")[0]
    assert re.search(r"^1\. ", brief, re.MULTILINE) and "Bram hits" not in brief


def test_a_fight_that_ended_is_told_with_what_its_foes_were_there_for(tmp_path: Path) -> None:
    models = Models()
    session = _game(tmp_path, models, hp=1, max_hp=30, foe_purpose="They want the toll.")
    for _ in range(30):
        if not session.in_fight():
            break
        attack = next(b for b in session.panel().buttons if b.id == "attack")
        _press(session, *(("attack", attack.options[0][0]) if attack.enabled else ("hold",)))
        if session.telling_due():
            session.tell()
    assert not session.in_fight() and not session.telling_due()
    assert "They want the toll." in models.briefs()[-1]


def test_a_fight_left_mid_round_tells_everything_when_it_goes_on(tmp_path: Path) -> None:
    """Saved, reopened, then a typed action: the presses before it come first, once."""
    _press(_game(tmp_path, Models()), "hold")
    models = Models()
    path = tmp_path / "data" / "party.sqlite3"
    session = CampaignSession.open(path, providers_factory=models, data_dir=path.parent)
    _press(session, "hold")
    view = session.play_turn("I shout at the orcs")
    (brief,) = models.briefs()
    first, second = brief.index("1. Bram"), brief.index("2. Wren")
    assert first < second < brief.index("Then, this turn:")
    assert view.player_input == "I shout at the orcs" and view.narration
    _press(session, "hold") if not session.telling_due() else None
    if session.telling_due():
        session.tell()
        assert "Bram holds back" not in models.briefs()[-1].split("## Resolution brief")[1]


def test_undo_takes_back_the_telling_with_the_press_that_made_it_due(tmp_path: Path) -> None:
    session = _game(tmp_path, Models())
    for _ in range(2):
        _press(session, "hold")
    before = session._state.to_json()  # noqa: SLF001
    _press(session, "hold")
    session.tell()
    session.undo_turn(4)
    assert session._state.to_json() == before  # noqa: SLF001
    assert len(_events(session)) == 2 and not session.telling_due()
    _press(session, "hold")
    assert session.telling_due()
    session.tell()
    assert len(session.latest_turns(1)[0].steps) == 3


def test_a_failed_telling_keeps_the_presses(tmp_path: Path) -> None:
    models = Models()
    session = _game(tmp_path, models)
    for _ in range(3):
        _press(session, "hold")
    models.fails = True
    with pytest.raises(RuntimeError):
        session.tell()
    assert len(_events(session)) == 3 and session.telling_due()
    models.fails = False
    assert session.tell().narration


def test_a_told_round_replays(tmp_path: Path) -> None:
    session = _game(tmp_path, Models())
    for _ in range(3):
        _press(session, "hold")
    session.tell()
    with MemoryStore(session.path) as store:
        start = store.load_campaign()[3]
    state = start
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        for event in _events(session):
            again = replay(
                event,
                state,
                ruleset=session.ruleset,
                memory=scratch,
                prompts=TurnPrompts.load(),
                player_id="player",
                round_start=start,
            )
            assert again.event.to_json() == event.to_json()
            state = again.state
    assert state.to_json() == session._state.to_json()  # noqa: SLF001


def test_what_a_press_used_up_is_not_taken_again_by_the_telling(tmp_path: Path) -> None:
    """The passage says the potion was drunk; the rules took it already, two presses ago."""
    session = _game(tmp_path, Models())
    start = session._state  # noqa: SLF001
    hero = start.entities["pc2"]
    bram = Entity("pc2", "character", {**hero.attrs, "items": {"tonic": 2}})
    start = GameState(
        entities={**start.entities, "pc2": bram},
        scene=start.scene,
        party=start.party,
        fight=start.fight,
    )
    now = start.copy()
    now.entities["pc2"].attrs["items"] = {"tonic": 1}
    now.turn = 1
    drank = Resolution(True, "Bram drinks a tonic", [StateDelta("set", "pc2", "items.tonic", 1)])
    press = Event(1, 1, "Drink", Action("hold", "pc2"), drank)
    used = {"deltas": [], "items": [{"id": "pc2", "item": "tonic", "change": "used"}]}
    with MemoryStore(tmp_path / "s.sqlite3") as store:
        store.save_event(press)
        pipeline = TurnPipeline(
            session.ruleset, Models(used)(""), store, TurnPrompts.load(), "player"
        )
        pipeline.round_start = start
        result = pipeline.tell(now, 2)
    assert result.state.entities["pc2"].attrs["items"] == {"tonic": 1}


def test_the_story_so_far_is_due_when_its_turn_fell_on_a_press() -> None:
    assert story_due(5) and not story_due(6) and not story_due(0)
    assert story_due(7, untold=3) and not story_due(9, untold=3)
    with MemoryStore(":memory:") as store:
        calls = [LLMCall("narrator", "x"), LLMCall("summary", "They fought.")]
        store.save_event(Event(7, 1, narration="x", llm_calls=calls))
        store.save_event(Event(8, 1, narration="y"))
        assert latest_story(store, 8) == "They fought."


def test_the_play_page_asks_for_the_telling_and_shows_a_button_when_it_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    models = Models()
    session = _game(tmp_path, models)
    presses = [_press(session, "hold") for _ in range(3)]
    rolled = [str(t.turn) for t in presses if t.rolls]
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(session.path.parent))
    (session.path.parent / "campaigns").mkdir(exist_ok=True)
    app = create_app(providers_factory=models)
    with TestClient(app, base_url="https://testserver") as client:
        page = client.get("/login")
        token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
        client.post("/login", data={"password": "pw", "csrf": token})
        found = "/campaigns/party"
        page = client.get(found)
        token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
        assert 'id="tell"' in page.text and 'data-tell="3"' in page.text
        assert "holds back and watches." in page.text  # each press shows its result
        models.fails = True
        page = client.post(f"{found}/tell", data={"csrf": token, "after": "3"})
        assert page.status_code == 503 and "Your moves are saved" in page.text
        assert "data-tell=" not in page.text  # it never tries again by itself
        models.fails = False
        done = client.post(
            f"{found}/tell", data={"csrf": token, "after": "3"}, follow_redirects=False
        )
        assert done.headers["location"].endswith("#latest-turn")
        page = client.get(found)
        assert "Step by step (3)" in page.text and 'id="tell"' not in page.text
        assert "Yes, undo turns 3 and 4" in page.text
        # The told round's dice stay in the drawer, for the folded buttons.
        assert rolled and "No dice rolled yet." not in page.text
        assert re.findall(r'id="dice-turn-(\d+)"', page.text) == rolled[::-1]
        assert set(re.findall(r'class="dice-link"[^>]*data-dice-turn="(\d+)"', page.text)) == set(
            rolled
        )


def test_what_counts_as_a_big_moment() -> None:
    def world(**attrs: object) -> dict:
        return {"entities": {"x": attrs}, "fight": {"round": 1}}

    calm = world(hp=3)
    assert not big_moment(calm, world(hp=1)) and not round_over(calm, world(hp=1))
    assert big_moment(calm, world(hp=0)) and not big_moment(world(hp=0), world(hp=0))
    assert big_moment(calm, world(hp=3, dead=True))
    assert big_moment(calm, world(hp=3, surrendered=True))
    afloat = world(ship={"hp": 9, "broken": False})
    assert big_moment(afloat, world(ship={"hp": 9, "broken": True}))
    assert big_moment(afloat, world(ship={"hp": 0, "sunk": True}))
    assert not big_moment(afloat, world(ship={"hp": 2}))
    assert round_over(calm, {**calm, "fight": {"round": 2}})

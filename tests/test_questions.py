"""Questions to the GM, outside the story (D-223, #871)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from test_web import create_campaign, login, web_config  # noqa: F401 - the fixture

from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers
from aigm.pipeline.questions import question_slots, question_text
from aigm.session.campaign import _for_player
from aigm.web import create_app

ANSWER = "Reedcross lies about a day of walking north, across the river."


def test_a_line_starting_with_a_question_mark_is_a_question() -> None:
    assert question_text("? how far is Reedcross") == "how far is Reedcross"
    assert question_text("  ?what do I carry") == "what do I carry"
    assert question_text("I ask the miller how far it is?") is None


def test_the_answer_sees_names_but_never_minds_or_secrets() -> None:
    state = GameState(scene=Scene("mill", ["pc", "hob"]))
    pc = {"name": "Wren", "notes": "Wren is a spy.", "sheet": {"secret": "owes the reeve"}}
    state.add(Entity("pc", "character", pc))  # a companion taken over keeps these (#883)
    hob = {"name": "Hob", "label": "miller", "secrets": ["He cut the ropes."], "mind": "scared"}
    state.add(Entity("hob", "character", hob))
    state.add(Entity("mill", "place", {"name": "Mill"}))
    job = {"giver": "hob", "asked": "Mend the wheel.", "goal": "Mend the wheel"}
    job |= {"steps": [{"text": "Find a beam"}], "reward": "a sack of flour", "status": "accepted"}
    state.add(Entity("job-1", "job", job))
    slots = question_slots(
        state,
        ["pc"],
        "who cut the ropes?",
        shown=_for_player,
        carried="",
        map_text="",
        story="",
        recent=[],
    )
    assert "Hob (miller)" in slots["scene"] and "At Mill" in slots["scene"]
    assert "Wren" in slots["character"]
    assert "from Hob" in slots["jobs"] and "Reward promised: a sack of flour" in slots["jobs"]
    hidden = ("cut the ropes.", "scared", "a spy", "owes the reeve")
    assert all(h not in v for h in hidden for k, v in slots.items() if k != "question")


def test_a_question_is_answered_without_playing_a_turn(web_config: Path) -> None:  # noqa: F811
    asked: list[FakeProvider] = []

    def providers(text: str) -> Providers:
        usage = Usage(0, 0, 0.0)
        if text.startswith("how far"):
            asked.append(FakeProvider([Completion(ANSWER, usage)]))
            return Providers(asked[-1], FakeProvider(), FakeProvider())
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', usage)]),
            FakeProvider([Completion(f"You act: {text}", usage)]),
            FakeProvider([Completion('{"deltas":[]}', usage)]),
        )

    with TestClient(
        create_app(providers_factory=providers), base_url="https://testserver"
    ) as client:
        token = login(client)
        create_campaign(client, token)
        client.post("/campaigns/first/turn", data={"action": "I look around", "csrf": token})
        path = next(Path(web_config.parent / "campaigns").rglob("first.sqlite3"))
        with MemoryStore(path) as store:
            before = store.usage_totals().turns
        response = client.post(
            "/campaigns/first/turn", data={"action": "? how far is Reedcross", "csrf": token}
        )
        assert response.status_code == 200
        page = response.text
        with MemoryStore(path) as store:
            assert store.usage_totals().turns == before  # no turn written, no dice, no clock
        card = page.split('<aside class="asked"', 1)[1].split("</aside>", 1)[0]
        assert "You asked the GM" in card and "how far is Reedcross" in card and ANSWER in card
        prompt = asked[0].calls[0].messages[-1]["content"]
        assert "how far is Reedcross" in prompt and "You act: I look around" in prompt

        client.post("/campaigns/first/turn", data={"action": "I walk on", "csrf": token})
        assert (
            '<aside class="asked"' not in client.get("/campaigns/first").text
        )  # gone after a turn

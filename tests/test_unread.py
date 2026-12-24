"""Parts of the player's message that were not acted on (D-270, #988)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.unread import Overfull, marked, unread_brief, unread_parts
from aigm.session import CampaignSession, TurnView

SAID = 'I force the door, then climb the "old wall". Bo sings a song.'


def _parts(data: object, done: tuple = (("pc", "test"),)) -> list[str]:
    return unread_parts(data, SAID, done, ["pc", "bo"])


def test_reported_words_are_kept_only_when_the_player_wrote_them() -> None:
    assert _parts({"not_read": ['then climb the "old wall".']}) == ['then climb the "old wall']
    assert _parts({"not_read": ["burn the mill", 7, ""]}) == []
    assert _parts({"not_read": "climb"}) == [] and _parts("not json") == []


def test_a_message_fully_understood_leaves_nothing() -> None:
    assert _parts({"kind": "test"}) == []
    also = [{"actor": "bo", "kind": "test", "words": "Bo sings a song"}]
    assert _parts({"also": also}, (("pc", "test"), ("bo", "test"))) == []


def test_an_action_code_dropped_counts_too() -> None:
    row = {"actor": "bo", "kind": "test", "words": "Bo sings a song"}
    assert _parts({"also": [row]}) == ["Bo sings a song"]
    assert _parts({"also": [row], "not_read": ["Bo sings"]}) == ["Bo sings a song"]
    assert _parts({"also": [row], "not_read": ["Bo sings a song"]}) == ["Bo sings a song"]
    # A companion's order is answered in the story, and freeform is told as story.
    assert _parts({"also": [{**row, "actor": "ada"}, {**row, "kind": "freeform"}]}) == []


def test_at_most_three_and_nothing_adds_nothing() -> None:
    many = {"not_read": ["I force", "the door", "then climb", "old wall"]}
    assert len(_parts(many)) == 3
    assert unread_brief([], "$parts") == ""


def test_the_words_are_marked_where_they_stand() -> None:
    assert marked("I sit. I climb, the wall!", ["climb the wall"]) == (
        ("I sit. I ", False),
        ("climb, the wall", True),
        ("!", False),
    )
    assert marked("I sit.", []) == (("I sit.", False),)


def _asking(tmp_path: Path) -> tuple[CampaignSession, FakeProvider]:
    usage = Usage(0, 0, 0.0)
    reading = {
        "kind": "freeform",
        "plays": "I force the lock",
        "later_acts": ["climb the wall"],
        "not_read": ["zorp"],
    }
    intent = FakeProvider([Completion(json.dumps(reading), usage)] * 3)

    def providers(_: str) -> Providers:
        return Providers(
            intent,
            FakeProvider([Completion("The lock gives.", usage)]),
            FakeProvider([Completion('{"deltas":[]}', usage)]),
        )

    path = tmp_path / "c.db"
    return CampaignSession.create(path, "simple_d6", "Wren", 1, providers_factory=providers), intent


LINE = "I force the lock, climb the wall and zorp."


def test_several_acts_are_asked_about_before_anything_happens(tmp_path: Path) -> None:
    session, intent = _asking(tmp_path)
    asked = session.start_turn(LINE, ask=True)
    assert isinstance(asked, Overfull) and asked == session.overfull()
    assert (asked.plays, asked.later) == ("I force the lock", ("climb the wall",))
    assert session.latest() is None
    # Going on plays from the same reading, paid once.
    turn = session.start_turn(LINE)
    assert isinstance(turn, TurnView) and turn.unread == ("climb the wall", "zorp")
    assert len(intent.calls) == 1 and session.overfull() is None


def test_an_edited_line_is_read_again_and_a_part_not_made_out_asks_nothing(tmp_path: Path) -> None:
    session, intent = _asking(tmp_path)
    session.start_turn(LINE, ask=True)
    turn = session.start_turn("I force the lock and zorp.", ask=True)
    assert isinstance(turn, TurnView) and turn.unread == ("zorp",)
    assert len(intent.calls) == 2


def test_the_turn_shows_it_and_still_does_when_reopened(tmp_path: Path) -> None:
    usage = Usage(0, 0, 0.0)
    intent = json.dumps({"kind": "freeform", "not_read": ["climb the wall"]})
    narrator = FakeProvider([Completion("You wait.", usage)])

    def providers(_: str) -> Providers:
        return Providers(
            FakeProvider([Completion(intent, usage)]),
            narrator,
            FakeProvider([Completion('{"deltas":[]}', usage)]),
        )

    path = tmp_path / "c.db"
    CampaignSession.create(path, "simple_d6", "Wren", 1, providers_factory=providers)
    turn = CampaignSession.open(path, providers_factory=providers).play_turn(
        "I sit. I climb the wall."
    )
    assert turn.unread == ("climb the wall",)
    assert 'not played this turn: "climb the wall"' in narrator.calls[0].messages[-1]["content"]
    again = CampaignSession.open(path, providers_factory=providers).latest()
    assert again is not None and again.unread == ("climb the wall",)

"""The rooms of a site and the ways between them (D-339)."""

import json
import re
import shutil
from pathlib import Path

import pytest

from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.paths import TRAIL
from aigm.pipeline.rooms import Way, new_room, room_plan, site_of, wall_refusal, ways_brief
from aigm.rulesets.d20_dr import with_rules_pack
from aigm.session import CampaignSession, fake_providers
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
RULES = SAMPLE.parents[1] / "rules" / "d20_dr-sample"
KEEP = """
[[places]]
id = "keep"
name = "The Keep"
scale = "location"
inside = "mereward"
description = "A squat keep above the reeds."
position = { x = 50, y = 20 }
ways = [
  { ends = ["keep", "gate"], by = "the gate" },
  { ends = ["gate", "hall"], by = "an arch" },
  { ends = ["hall", "tower"], by = "a stair" },
  { ends = ["hall", "cellar"], by = "a trapdoor", after = "rugs" },
]

[[places]]
id = "gate"
name = "Gatehouse"
scale = "area"
description = "Bare stone."
inside = "keep"
position = { x = 10, y = 50 }

[[places]]
id = "hall"
name = "Great Hall"
scale = "area"
description = "Bare stone."
inside = "keep"
position = { x = 40, y = 50 }

[[places.tasks]]
id = "rugs"
name = "Look under the rugs"
roll = "presence"
successes = 1
done = "A trapdoor."

[[places]]
id = "tower"
name = "Tower Room"
scale = "area"
description = "Bare stone."
inside = "keep"
position = { x = 40, y = 20 }

[[places]]
id = "cellar"
name = "Wine Cellar"
scale = "area"
description = "Bare stone."
inside = "keep"
position = { x = 70, y = 80 }

[[encounters]]
region = "keep"
always = true
rows = [{ text = "A knight snores here." }]
"""
WAYS = (
    Way(("keep", "gate"), "the gate"),
    Way(("gate", "hall"), "an arch"),
    Way(("hall", "tower"), "a stair"),
    Way(("hall", "cellar"), "a trapdoor", "rugs"),
)
SITES = {"keep": WAYS}


def _state(at: str, *found: str, status: str = "open") -> GameState:
    state = GameState(scene=Scene(at, ["pc"]))
    state.add(Entity("town", "place", {"name": "Town", "scale": "location"}))
    state.add(Entity("keep", "place", {"name": "The Keep", "scale": "location"}))
    spots = {"gate": (10, 50), "hall": (40, 50), "tower": (40, 20), "cellar": (70, 80)}
    for room, (x, y) in spots.items():
        attrs = {"name": room.title(), "scale": "area", "inside": "keep"}
        state.add(Entity(room, "place", attrs | {"position": {"x": x, "y": y}}))
    state.entities["hall"].attrs["tasks"] = [{"id": "rugs", "status": status}]
    state.campaign = {TRAIL: list(found)}
    return state


def _shut(state: GameState, to: str) -> bool:
    return wall_refusal(state, state, SITES, to) is not None


def test_the_party_moves_only_along_ways_through_rooms_it_has_found() -> None:
    outside = _state("town")
    assert not _shut(outside, "keep") and not _shut(outside, "gate")
    assert _shut(outside, "hall") and _shut(outside, "tower")
    assert "no way they have found leads to Tower" in str(
        wall_refusal(outside, outside, SITES, "tower")
    )
    gate = _state("gate")
    assert not _shut(gate, "hall") and _shut(gate, "tower") and not _shut(gate, "town")
    # From a room deeper in they walk out, or back in, through the rooms between.
    tower = _state("tower", "gate", "hall")
    assert not _shut(tower, "town") and not _shut(tower, "gate")
    assert not _shut(_state("town", "gate", "hall"), "tower")
    assert _shut(_state("tower"), "town")  # nothing found between here and the gate


def test_a_hidden_way_opens_with_its_task_or_from_the_far_side() -> None:
    hall = _state("hall", "gate")
    assert _shut(hall, "cellar") and "trapdoor" not in ways_brief(hall, SITES, "Ways:")
    found = _state("hall", "gate", status="done")
    assert not _shut(found, "cellar")
    assert wall_refusal(hall, found, SITES, "cellar") is None  # done this very turn
    assert "- a trapdoor: to Cellar (cellar), not seen yet" in ways_brief(found, SITES, "Ways:")
    assert not _shut(_state("cellar"), "hall")


def test_the_models_are_told_the_ways_on_only_inside() -> None:
    brief = ways_brief(_state("gate"), SITES, "Ways:")
    assert brief == "\nWays:\n- the gate: to outside\n- an arch: to Hall (hall), not seen yet"
    assert ways_brief(_state("town"), SITES, "Ways:") == ""
    assert "the gate: to Gate (gate), not seen yet" in ways_brief(_state("keep"), SITES, "Ways:")


def test_a_room_is_new_once() -> None:
    state = _state("gate")
    assert new_room(state, SITES, "hall") and not new_room(state, SITES, "gate")
    assert not new_room(state, SITES, "keep") and not new_room(state, SITES, "town")


def test_the_plan_shows_nothing_the_party_has_not_found() -> None:
    state = _state("hall", "gate")
    assert site_of(state, SITES) == "keep" and site_of(_state("keep"), SITES) is None
    plan = room_plan(state, "keep", WAYS)
    assert [(r.id, r.here) for r in plan.rooms] == [("gate", False), ("hall", True)]
    assert plan.rooms[1].ways == (("an arch", "gate", "Gate"), ("a stair", None, ""))
    assert plan.rooms[0].ways[0] == ("the gate", None, "outside")
    assert plan.lines == ((10, 50, 40, 50),)
    assert plan.stubs == ((40, 50, 40, 27.5),)  # the start of the stair; no trapdoor


def _pack(tmp_path: Path, keep: str = KEEP) -> Path:
    pack = shutil.copytree(SAMPLE, tmp_path / "data" / "settings" / "brackenreach")
    shutil.copytree(RULES, tmp_path / "data" / "rules" / "sample")
    toml = pack / "setting.toml"
    toml.write_text(toml.read_text() + keep)
    return pack


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('["gate", "hall"]', '["gate", "reedcross"]', "ends must name two places of the site"),
        ('["gate", "hall"]', '["gate", "gate"]', "ends must name two places of the site"),
        ('by = "an arch"', 'by = "an arch", far = 1', "unknown fields far"),
        ('by = "an arch"', 'by = ""', "way 2 by"),
        ('after = "rugs"', 'after = "carpets"', "after must name a task in the site"),
        ('["keep", "gate"]', '["gate", "tower"]', "no way leads from outside to gate"),
        ("position = { x = 40, y = 20 }\n", "", "each room needs a position: tower"),
        ("x = 40, y = 20", "x = 45, y = 45", "drawn over each other: hall and tower"),
        ("x = 40, y = 20", "x = 40, y = 2", "too near the edge of the plan: tower"),
    ],
)
def test_bad_ways_are_refused(tmp_path: Path, old: str, new: str, problem: str) -> None:
    assert old in KEEP
    with pytest.raises(SettingPackError, match=re.escape(problem)):
        load_setting_pack(_pack(tmp_path, KEEP.replace(old, new, 1)))


class _Game:
    """A campaign whose player goes from place to place, with scripted models."""

    def __init__(self, tmp_path: Path, seed: int = 1) -> None:
        self.data, self.path = tmp_path / "data", tmp_path / f"{seed}.sqlite3"
        self.sent = ""
        CampaignSession.create(
            self.path,
            "d20_dr",
            "Ann",
            seed,
            providers_factory=fake_providers,
            setting_id="brackenreach",
            rules_pack="sample",
            data_dir=self.data,
        )

    def go(self, to: str) -> CampaignSession:
        usage = Usage(0, 0, 0.0)
        intent = json.dumps({"kind": "freeform", "goes_to": to, "foes": [], "surprise": []})
        report = json.dumps({"deltas": [], "scene": {"location": to, "came_along": []}})
        narrator = FakeProvider([Completion("They go.", usage)] * 3)
        reader = FakeProvider([Completion(intent, usage)] * 3)

        def scripted(_text: str) -> Providers:
            return Providers(reader, narrator, FakeProvider([Completion(report, usage)] * 3))

        game = CampaignSession.open(self.path, providers_factory=scripted, data_dir=self.data)
        game.play_turn("I walk on.")
        self.asked = "\n".join(str(m) for call in reader.calls for m in call.messages)
        self.sent = "\n".join(str(m) for call in narrator.calls for m in call.messages)
        return game


def test_a_campaign_keeps_to_the_ways_and_draws_the_rooms(tmp_path: Path) -> None:
    _pack(tmp_path)
    play = _Game(tmp_path)
    assert play.go("hall")._state.scene.location != "hall"  # through the wall
    game = play.go("gate")
    assert game._state.scene.location == "gate"
    view = game.map_view()
    assert view is not None and view.plan is not None
    assert (view.name, view.place, view.other) == ("The Keep", "keep", "Brackenreach")
    assert [r.name for r in view.plan.rooms] == ["Gatehouse"]
    around = game.map_view(whole=True)
    assert around is not None and around.around and around.other == "The Keep"
    assert "keep" in {p.id for p in around.points} and around.marker is not None
    assert not {"gate", "hall", "tower", "cellar"} & {p.id for p in around.points}
    assert play.go("tower")._state.scene.location == "gate"
    assert "- an arch: to Great Hall (hall), not seen yet" in play.asked
    play.go("hall")
    game = play.go("tower")
    assert game._state.scene.location == "tower"
    assert game._job_link(game._state, "cellar") == ("keep", True)  # not found yet
    assert game._job_link(game._state, "hall") == ("hall", False)
    again = CampaignSession.open(play.path, providers_factory=fake_providers, data_dir=play.data)
    assert again._state == game._state
    assert play.go("cellar")._state.scene.location == "tower"


def test_a_new_room_may_hold_someone_from_its_own_table(tmp_path: Path) -> None:
    _pack(tmp_path)
    met = []
    for seed in range(1, 25):
        play = _Game(tmp_path, seed)
        play.go("gate")
        met.append("A knight snores here." in play.sent)
        play.go("keep")
        play.go("gate")
        assert "A knight snores here." not in play.sent  # seen before
    assert 0 < sum(met) < 12


def test_a_failed_climb_hurts_by_the_rules() -> None:
    rules = with_rules_pack(RULES)
    pc = rules.new_character({"name": "Ann"})
    state = {"entities": {"pc": pc}, "party": ["pc"], "clock": 0, "fight": None}
    trap = {"skill": "toughness", "damage": [1, 2]}
    seen = set()
    for seed in range(20):
        result = rules.spring_trap(trap, "pc", state, Dice(seed))
        seen.add(result.success)
        assert ("damage" in result.summary) is not result.success
        assert bool(result.deltas) is not result.success
    assert seen == {True, False}

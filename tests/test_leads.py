"""A heard rumor's site is a lead the narrator and extractor see by name (D-177)."""

from aigm.core import Entity, GameState, Scene
from aigm.pipeline.extraction import extractor_entities
from aigm.pipeline.prepared import Rumor, lead_sites, leads_brief

RUMORS = (Rumor("orc", "Free the orc.", "path"), Rumor("shard", "Take the shard.", "maw"))


def _state(record: dict[str, object], at: str = "chapel") -> GameState:
    def place(name: str, scale: str, inside: str | None = None, **more: str) -> Entity:
        attrs: dict[str, object] = {"name": name, "scale": scale, **more}
        return Entity(
            name.lower().split()[-1], "place", {**attrs, "inside": inside} if inside else attrs
        )

    places = [
        place("The Plains", "region"),
        place("The Breach", "region"),
        place("The Chapel", "location", "plains"),
        place("The Vault", "location", "breach"),
        place("The Path", "location", "breach", description="A sloping corridor."),
        place("The Tomb", "area", "path"),
        place("The Maw", "location", "breach"),
    ]
    state = GameState(
        entities={p.id: p for p in places} | {"pc": Entity("pc", "character", {"name": "Ash"})},
        scene=Scene(location=at, present=["pc"]),
    )
    state.campaign = {"rumors": record}
    return state


IN_ORDER = {
    "order": ["orc", "shard"],
    "open": 1,
    "heard": [],
    "reached": [],
    "in_order": True,
    "done": [],
}


def test_a_heard_mission_is_a_lead_until_done() -> None:
    assert lead_sites(_state(IN_ORDER), RUMORS) == []
    heard = {**IN_ORDER, "heard": ["orc"]}
    assert lead_sites(_state(heard), RUMORS) == ["path"]
    assert lead_sites(_state({**heard, "reached": ["path"], "done": ["orc"]}), RUMORS) == []


def test_a_shuffled_rumor_is_a_lead_until_its_site_is_reached() -> None:
    record = {"order": ["orc", "shard"], "open": 2, "heard": ["shard"], "reached": []}
    assert lead_sites(_state(record), RUMORS) == ["maw"]
    assert lead_sites(_state({**record, "reached": ["maw"]}), RUMORS) == []


def test_the_brief_names_the_lead_with_its_description_until_the_party_is_there() -> None:
    state = _state({**IN_ORDER, "heard": ["orc"]})
    text = leads_brief(state, ["path"], "GUIDE")
    assert text == "\nGUIDE\n- The Path (path): A sloping corridor."
    assert leads_brief(_state({}, at="tomb"), ["path"], "GUIDE") == ""


def test_the_extractor_sees_the_lead_and_its_region() -> None:
    state = _state({**IN_ORDER, "heard": ["orc"]})
    assert "path" not in extractor_entities(state, found=[])  # far, so hidden before
    shown = extractor_entities(state, found=[], leads=["path"])
    assert shown["path"]["name"] == "The Path"
    assert shown["vault"] == "place: The Vault"
    assert shown["tomb"] == "place: The Tomb"
